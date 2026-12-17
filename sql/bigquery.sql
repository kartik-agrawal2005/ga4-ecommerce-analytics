-- Standard SQL. Export query results to CSV (all shards) and pass a glob to run.py.
SELECT event_date, event_timestamp, event_name, user_pseudo_id,
       (SELECT MAX(value.int_value) FROM UNNEST(event_params) WHERE key='ga_session_id') AS ga_session_id,
       device.category AS device_category, traffic_source.source AS traffic_source,
       traffic_source.medium AS traffic_medium,
       (SELECT MAX(value.int_value) FROM UNNEST(event_params) WHERE key='ga_session_number') AS ga_session_number,
       ecommerce.transaction_id AS ecommerce_transaction_id,
       (SELECT MAX(COALESCE(value.string_value, CAST(value.int_value AS STRING)))
        FROM UNNEST(event_params) WHERE key='transaction_id') AS transaction_id
FROM `bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`
WHERE _TABLE_SUFFIX BETWEEN '20201101' AND '20210131';
