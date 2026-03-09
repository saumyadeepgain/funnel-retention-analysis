-- sql/intermediate/int_funnel_stages.sql
-- =====================================================================================
-- Intermediate Model: Funnel stage flagging and stage transition durations.
-- Demonstrates:
--   1. Conditional Aggregation: CASE WHEN inside MAX() for boolean stage flags
--   2. Time-between-stages: Computes elapsed seconds between View, Cart, Checkout, Purchase
--   3. Diagnostic metrics: Cart value capture and average page load time per session
-- =====================================================================================

WITH events AS (
    SELECT * 
    FROM `your_project.analytics_staging.stg_ga4__events`
),

funnel_flags AS (
    SELECT
        user_pseudo_id,
        session_id,
        
        -- Boolean flags for stage reached in session
        MAX(CASE WHEN event_name IN ('page_view', 'view_item') THEN 1 ELSE 0 END) AS has_viewed,
        MAX(CASE WHEN event_name = 'add_to_cart' THEN 1 ELSE 0 END) AS has_added_to_cart,
        MAX(CASE WHEN event_name = 'begin_checkout' THEN 1 ELSE 0 END) AS has_checkout,
        MAX(CASE WHEN event_name = 'purchase' THEN 1 ELSE 0 END) AS has_purchased,
        
        -- First occurrence timestamp per stage
        MIN(CASE WHEN event_name IN ('page_view', 'view_item') THEN event_time END) AS first_view_time,
        MIN(CASE WHEN event_name = 'add_to_cart' THEN event_time END) AS first_cart_time,
        MIN(CASE WHEN event_name = 'begin_checkout' THEN event_time END) AS first_checkout_time,
        MIN(CASE WHEN event_name = 'purchase' THEN event_time END) AS first_purchase_time,
        
        -- Diagnostic metrics
        MAX(event_value) AS cart_value,
        AVG(page_load_time_ms) AS avg_page_load_time_ms

    FROM events
    GROUP BY user_pseudo_id, session_id
),

stage_transitions AS (
    SELECT
        f.*,
        s.device_category,
        s.traffic_medium,
        s.traffic_source,
        s.session_start_time,
        
        -- Elapsed seconds between consecutive stages
        TIMESTAMP_DIFF(first_cart_time, first_view_time, SECOND) AS seconds_view_to_cart,
        TIMESTAMP_DIFF(first_checkout_time, first_cart_time, SECOND) AS seconds_cart_to_checkout,
        TIMESTAMP_DIFF(first_purchase_time, first_checkout_time, SECOND) AS seconds_checkout_to_purchase,
        TIMESTAMP_DIFF(first_purchase_time, first_view_time, SECOND) AS total_seconds_to_convert

    FROM funnel_flags f
    INNER JOIN `your_project.analytics_intermediate.int_sessions` s
        ON f.user_pseudo_id = s.user_pseudo_id AND f.session_id = s.session_id
)

SELECT * 
FROM stage_transitions;
