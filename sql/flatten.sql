SELECT event_date, try_cast(event_timestamp AS BIGINT) AS ts, event_name AS ev,
       user_pseudo_id AS uid, ga_session_id AS sid, device_category AS device,
       traffic_source AS src, traffic_medium AS med, ga_session_number AS sn,
       ecommerce_transaction_id AS tx, transaction_id AS alt_tx
FROM read_csv($filename, header=true, all_varchar=true, auto_detect=true)
