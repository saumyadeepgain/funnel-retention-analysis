-- sql/staging/stg_ga4__events.sql
-- =====================================================================================
-- Staging Model: Cleans and flattens raw GA4 event data from BigQuery export.
-- Demonstrates:
--   1. UNNEST() on nested/repeated event_params records
--   2. Timestamp conversion from microseconds to human-readable timestamps
--   3. Parameter extraction (session_id, page_title, transaction value, load latency)
-- =====================================================================================

WITH raw_events AS (
    SELECT *
    FROM `bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`
),

flattened_events AS (
    SELECT
        event_date,
        TIMESTAMP_MICROS(event_timestamp) AS event_time,
        event_name,
        user_pseudo_id,
        user_id,
        device.category AS device_category,
        device.operating_system AS operating_system,
        traffic_source.name AS campaign_name,
        traffic_source.medium AS traffic_medium,
        traffic_source.source AS traffic_source,
        geo.country AS country,
        
        -- Extract nested event parameters via subquery UNNEST
        (SELECT value.int_value FROM UNNEST(event_params) WHERE key = 'ga_session_id') AS session_id,
        (SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'page_title') AS page_title,
        (SELECT COALESCE(value.double_value, CAST(value.int_value AS FLOAT64)) FROM UNNEST(event_params) WHERE key = 'value') AS event_value,
        (SELECT value.int_value FROM UNNEST(event_params) WHERE key = 'page_load_time_ms') AS page_load_time_ms

    FROM raw_events
)

SELECT *
FROM flattened_events
WHERE session_id IS NOT NULL;
