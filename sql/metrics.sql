-- All timestamps are UTC microseconds. Reject invalid keys and impossible dates.
CREATE TEMP TABLE base AS
SELECT uid, sid, ts, ev, CAST(to_timestamp(ts / 1000000.0) AS DATE) AS day,
       coalesce(device,'unknown') AS device,
       CASE WHEN src='google' AND med='organic' THEN 'Google organic'
            WHEN src='google' AND med='cpc' THEN 'Google CPC'
            WHEN src='(direct)' THEN 'Direct'
            WHEN src='shop.googlemerchandisestore.com' THEN 'Self-referral'
            ELSE 'Other / masked' END AS channel,
       coalesce(nullif(nullif(trim(tx),'(not set)'),''),
                nullif(nullif(trim(alt_tx),'(not set)'),'')) AS order_id
FROM raw_events
WHERE nullif(trim(uid),'') IS NOT NULL AND nullif(trim(sid),'') IS NOT NULL
      AND ts >= 1604188800000000 AND ts < 1612137600000000;

-- Keep the earliest known order per pseudonymous user. Unknown IDs still
-- indicate conversion, but cannot establish a distinct repeat order.
CREATE TEMP TABLE orders AS
SELECT uid, sid, ts, day, order_id FROM base WHERE ev='purchase'
QUALIFY row_number() OVER (PARTITION BY uid, order_id, IF(order_id IS NULL,ts,NULL)
                            ORDER BY ts,sid)=1;

CREATE TEMP TABLE sessions AS
WITH starts AS (
 SELECT uid, sid, min(ts) AS start_ts,
        first(device ORDER BY ts,device) AS device,
        first(channel ORDER BY ts,channel) AS channel,
        min(ts) FILTER (WHERE ev='view_item') AS viewed
 FROM base GROUP BY uid,sid
), carts AS (
 SELECT s.uid,s.sid,min(b.ts) AS carted
 FROM starts s JOIN base b USING(uid,sid)
 WHERE b.ev='add_to_cart' AND b.ts>s.viewed GROUP BY s.uid,s.sid
), checkouts AS (
 SELECT c.uid,c.sid,min(b.ts) AS checked
 FROM carts c JOIN base b USING(uid,sid)
 WHERE b.ev='begin_checkout' AND b.ts>c.carted GROUP BY c.uid,c.sid
), completions AS (
 SELECT c.uid,c.sid,min(o.ts) AS bought
 FROM checkouts c JOIN orders o USING(uid,sid)
 WHERE o.ts>c.checked GROUP BY c.uid,c.sid
), buyers AS (SELECT DISTINCT uid,sid,1 AS any_purchase FROM orders)
SELECT s.*,carted,checked,bought,coalesce(any_purchase,0) AS purchased,
       CASE WHEN row_number() OVER (PARTITION BY uid ORDER BY start_ts,sid)=1
            THEN 'First observed' ELSE 'Returning' END AS audience
FROM starts s LEFT JOIN carts USING(uid,sid) LEFT JOIN checkouts USING(uid,sid)
LEFT JOIN completions USING(uid,sid) LEFT JOIN buyers USING(uid,sid);

CREATE TEMP TABLE funnel AS
SELECT device,channel,audience,count(*) AS visits,count(viewed) AS views,
       count(carted) AS carts,count(checked) AS checkouts,count(bought) AS completions,
       sum(purchased)::BIGINT AS purchases
FROM sessions GROUP BY ALL ORDER BY ALL;

-- First observed purchase anchors the cohort. Compare only complete Monday-Sunday weeks.
CREATE TEMP TABLE cohorts AS
WITH customers AS (
 SELECT uid,date_trunc('week',min(day))::date AS cohort FROM orders GROUP BY uid
), activity AS (
 SELECT DISTINCT uid,date_trunc('week',day) AS wk FROM base WHERE ev='page_view'
), repeat_orders AS (
 SELECT DISTINCT uid,date_trunc('week',day) AS wk FROM orders WHERE order_id IS NOT NULL
), grid AS (
 SELECT uid,cohort,n AS age,cohort+(7*n)::int AS wk
 FROM customers CROSS JOIN range(1,5) ages(n)
 WHERE cohort>=DATE '2020-11-01' AND cohort+(7*n)::int+6<=DATE '2021-01-31'
)
SELECT g.cohort,g.age,count(*) AS buyers,count(a.uid) AS visitors,count(r.uid) AS repeaters
FROM grid g LEFT JOIN activity a USING(uid,wk) LEFT JOIN repeat_orders r USING(uid,wk)
GROUP BY ALL ORDER BY ALL;

-- Sensitivity check. Never use the inclusive counts as proven event order.
CREATE TEMP TABLE sensitivity AS
WITH cart AS (
 SELECT s.uid,s.sid,min(b.ts) AS tc FROM sessions s JOIN base b USING(uid,sid)
 WHERE ev='add_to_cart' AND b.ts>=s.viewed GROUP BY ALL
), checkout AS (
 SELECT s.uid,s.sid,min(b.ts) AS th FROM cart s JOIN base b USING(uid,sid)
 WHERE ev='begin_checkout' AND b.ts>=tc GROUP BY ALL
)
SELECT count(DISTINCT (uid,sid)) AS inclusive_completions
FROM checkout JOIN orders USING(uid,sid) WHERE ts>=th;

CREATE TEMP TABLE planning AS
SELECT count(*) AS users_exposed, count(carted) AS users_carted
FROM (SELECT * FROM sessions WHERE viewed IS NOT NULL
      QUALIFY row_number() OVER (PARTITION BY uid ORDER BY viewed,sid)=1);
