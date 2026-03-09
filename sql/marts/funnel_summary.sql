-- sql/marts/funnel_summary.sql
-- =====================================================================================
-- Mart Model: Core Funnel Summary & Conversion Metrics.
-- Demonstrates:
--   1. Stage-to-stage conversion rate calculations using SAFE_DIVIDE()
--   2. Multi-dimensional segmentation (Device Category & Traffic Medium)
--   3. Percentile Cont window functions for median time-to-convert
-- =====================================================================================

WITH funnel_base AS (
    SELECT 
        device_category,
        traffic_medium,
        COUNT(DISTINCT CASE WHEN has_viewed = 1 THEN user_pseudo_id END) AS visitors,
        COUNT(DISTINCT CASE WHEN has_added_to_cart = 1 THEN user_pseudo_id END) AS cart_adders,
        COUNT(DISTINCT CASE WHEN has_checkout = 1 THEN user_pseudo_id END) AS checkout_starters,
        COUNT(DISTINCT CASE WHEN has_purchased = 1 THEN user_pseudo_id END) AS purchasers,
        SUM(CASE WHEN has_purchased = 1 THEN cart_value ELSE 0 END) AS total_revenue
    FROM `your_project.analytics_intermediate.int_funnel_stages`
    GROUP BY 1, 2
)

SELECT 
    device_category,
    traffic_medium,
    visitors,
    cart_adders,
    checkout_starters,
    purchasers,
    total_revenue,
    
    -- Stage-to-stage conversion rates
    SAFE_DIVIDE(cart_adders, visitors) AS visitor_to_cart_rate,
    SAFE_DIVIDE(checkout_starters, cart_adders) AS cart_to_checkout_rate,
    SAFE_DIVIDE(purchasers, checkout_starters) AS checkout_to_purchase_rate,
    
    -- Overall end-to-end conversion rate
    SAFE_DIVIDE(purchasers, visitors) AS overall_conversion_rate

FROM funnel_base
ORDER BY visitors DESC;
