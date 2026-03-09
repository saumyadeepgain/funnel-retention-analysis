-- sql/intermediate/int_sessions.sql
-- =====================================================================================
-- Intermediate Model: Session-level aggregation and sequential ordering.
-- Demonstrates:
--   1. Window functions: ROW_NUMBER() to index user session sequences
--   2. Session duration calculation (MIN and MAX event timestamps)
--   3. First-touch attribution per session (ANY_VALUE / FIRST_VALUE)
-- =====================================================================================

WITH events AS (
    SELECT * 
    FROM `your_project.analytics_staging.stg_ga4__events`
),

session_aggregates AS (
    SELECT
        user_pseudo_id,
        session_id,
        MIN(event_time) AS session_start_time,
        MAX(event_time) AS session_end_time,
        TIMESTAMP_DIFF(MAX(event_time), MIN(event_time), SECOND) AS session_duration_seconds,
        ANY_VALUE(device_category) AS device_category,
        ANY_VALUE(operating_system) AS operating_system,
        ANY_VALUE(traffic_medium) AS traffic_medium,
        ANY_VALUE(traffic_source) AS traffic_source,
        COUNT(event_name) AS total_events,
        
        -- Window function: assign 1-based session index per user
        ROW_NUMBER() OVER (
            PARTITION BY user_pseudo_id 
            ORDER BY MIN(event_time) ASC
        ) AS session_sequence_number

    FROM events
    GROUP BY user_pseudo_id, session_id
)

SELECT * 
FROM session_aggregates;
