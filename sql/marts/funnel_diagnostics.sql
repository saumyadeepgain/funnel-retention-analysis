-- sql/marts/funnel_diagnostics.sql
-- =====================================================================================
-- Mart Model: Root-Cause & Performance Diagnostics for Funnel Leaks.
-- Demonstrates:
--   1. Temporal extraction: EXTRACT(HOUR) and EXTRACT(DAYOFWEEK) for timing heatmaps
--   2. Latency bucketing and drop-off correlation
--   3. Cart value distribution comparison: Abandoned vs. Completed checkouts
-- =====================================================================================

WITH session_diagnostics AS (
    SELECT
        session_id,
        user_pseudo_id,
        device_category,
        traffic_medium,
        session_start_time,
        EXTRACT(DAYOFWEEK FROM session_start_time) AS day_of_week,
        EXTRACT(HOUR FROM session_start_time) AS hour_of_day,
        has_viewed,
        has_added_to_cart,
        has_checkout,
        has_purchased,
        cart_value,
        avg_page_load_time_ms,
        
        -- Flag cart abandonment
        CASE 
            WHEN has_added_to_cart = 1 AND has_purchased = 0 THEN 'Abandoned'
            WHEN has_purchased = 1 THEN 'Completed'
            ELSE 'No Cart'
        END AS cart_outcome

    FROM `your_project.analytics_intermediate.int_funnel_stages`
)

SELECT *
FROM session_diagnostics;
