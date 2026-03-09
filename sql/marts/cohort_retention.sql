-- sql/marts/cohort_retention.sql
-- =====================================================================================
-- Mart Model: Monthly User & Revenue Cohort Retention Analysis.
-- Demonstrates:
--   1. DATE_TRUNC() for monthly cohort acquisition definition
--   2. Self-joins between first-touch acquisition and subsequent monthly activity
--   3. Dual-layer retention: User Retention Rate AND Revenue Retention Rate
-- =====================================================================================

WITH first_touch AS (
    SELECT 
        user_pseudo_id, 
        MIN(DATE_TRUNC(event_time, MONTH)) AS cohort_month,
        SUM(CASE WHEN event_name = 'purchase' THEN COALESCE(event_value, 0) ELSE 0 END) AS m0_revenue
    FROM `your_project.analytics_staging.stg_ga4__events`
    GROUP BY 1
),

monthly_activity AS (
    SELECT 
        user_pseudo_id, 
        DATE_TRUNC(event_time, MONTH) AS activity_month,
        COUNT(DISTINCT session_id) AS active_sessions,
        SUM(CASE WHEN event_name = 'purchase' THEN COALESCE(event_value, 0) ELSE 0 END) AS monthly_revenue
    FROM `your_project.analytics_staging.stg_ga4__events`
    GROUP BY 1, 2
),

cohort_sizes AS (
    SELECT 
        cohort_month, 
        COUNT(DISTINCT user_pseudo_id) AS cohort_size,
        SUM(m0_revenue) AS cohort_initial_revenue
    FROM first_touch
    GROUP BY 1
)

SELECT 
    f.cohort_month,
    s.cohort_size,
    s.cohort_initial_revenue,
    DATE_DIFF(a.activity_month, f.cohort_month, MONTH) AS month_number,
    COUNT(DISTINCT a.user_pseudo_id) AS retained_users,
    SUM(a.monthly_revenue) AS retained_revenue,
    
    -- User retention rate
    SAFE_DIVIDE(COUNT(DISTINCT a.user_pseudo_id), s.cohort_size) AS user_retention_rate,
    
    -- Revenue retention rate (NDR proxy)
    SAFE_DIVIDE(SUM(a.monthly_revenue), NULLIF(s.cohort_initial_revenue, 0)) AS revenue_retention_rate

FROM first_touch f
INNER JOIN monthly_activity a 
    ON f.user_pseudo_id = a.user_pseudo_id
INNER JOIN cohort_sizes s 
    ON f.cohort_month = s.cohort_month
GROUP BY 1, 2, 3, 4
ORDER BY f.cohort_month ASC, month_number ASC;
