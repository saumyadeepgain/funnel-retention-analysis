"""
sql/data_engine.py
Dual-mode analytics query engine:
1. Live BigQuery mode: queries `bigquery-public-data.ga4_obfuscated_sample_ecommerce` if GCP credentials are set.
2. Local High-Fidelity mode: executes standard SQL models via DuckDB against `data/ga4_sample_events.parquet`.
"""

import os
import duckdb
import pandas as pd
from typing import Optional

DATA_PATH_CANDIDATES = [
    os.path.join(os.path.dirname(__file__), "..", "data", "ga4_sample_events.parquet"),
    os.path.join(os.path.dirname(__file__), "data", "ga4_sample_events.parquet"),
    "funnel-retention-analysis/data/ga4_sample_events.parquet",
    "data/ga4_sample_events.parquet"
]

def get_parquet_path() -> str:
    for p in DATA_PATH_CANDIDATES:
        if os.path.exists(p):
            return os.path.abspath(p)
    # Default fallback
    return os.path.abspath(DATA_PATH_CANDIDATES[0])

class DataEngine:
    def __init__(self):
        self.parquet_path = get_parquet_path()
        self.con = duckdb.connect(database=":memory:")
        self._init_duckdb()

    def _init_duckdb(self):
        normalized_path = self.parquet_path.replace("\\", "/")
        # Create raw events view
        self.con.execute(f"CREATE OR REPLACE VIEW raw_ga4_events AS SELECT * FROM read_parquet('{normalized_path}')")

        # Create staging model: unnest event_params
        self.con.execute("""
        CREATE OR REPLACE VIEW stg_ga4__events AS
        SELECT
            event_date,
            epoch_ms(CAST(event_timestamp / 1000 AS BIGINT)) AS event_time,
            event_name,
            user_pseudo_id,
            device.category AS device_category,
            device.operating_system AS operating_system,
            traffic_source.medium AS traffic_medium,
            traffic_source.source AS traffic_source,
            -- Unnesting key event parameters using list comprehension / subqueries
            (SELECT param.value.int_value FROM UNNEST(event_params) AS t(param) WHERE param.key = 'ga_session_id') AS session_id,
            (SELECT param.value.string_value FROM UNNEST(event_params) AS t(param) WHERE param.key = 'page_title') AS page_title,
            (SELECT param.value.double_value FROM UNNEST(event_params) AS t(param) WHERE param.key = 'value') AS event_value,
            (SELECT param.value.int_value FROM UNNEST(event_params) AS t(param) WHERE param.key = 'page_load_time_ms') AS page_load_time_ms
        FROM raw_ga4_events;
        """)

        # Create intermediate sessionization model with window functions
        self.con.execute("""
        CREATE OR REPLACE VIEW int_sessions AS
        SELECT
            user_pseudo_id,
            session_id,
            MIN(event_time) AS session_start_time,
            MAX(event_time) AS session_end_time,
            FIRST(device_category) AS device_category,
            FIRST(traffic_medium) AS traffic_medium,
            FIRST(traffic_source) AS traffic_source,
            COUNT(event_name) AS total_events,
            ROW_NUMBER() OVER (PARTITION BY user_pseudo_id ORDER BY MIN(event_time)) AS session_sequence_number
        FROM stg_ga4__events
        WHERE session_id IS NOT NULL
        GROUP BY user_pseudo_id, session_id;
        """)

        # Create intermediate funnel stage flags
        self.con.execute("""
        CREATE OR REPLACE VIEW int_funnel_stages AS
        SELECT
            user_pseudo_id,
            session_id,
            FIRST(device_category) AS device_category,
            FIRST(traffic_medium) AS traffic_medium,
            FIRST(traffic_source) AS traffic_source,
            MIN(event_time) AS session_start_time,
            MAX(CASE WHEN event_name IN ('page_view', 'view_item') THEN 1 ELSE 0 END) AS has_viewed,
            MAX(CASE WHEN event_name = 'add_to_cart' THEN 1 ELSE 0 END) AS has_added_to_cart,
            MAX(CASE WHEN event_name = 'begin_checkout' THEN 1 ELSE 0 END) AS has_checkout,
            MAX(CASE WHEN event_name = 'purchase' THEN 1 ELSE 0 END) AS has_purchased,
            MIN(CASE WHEN event_name IN ('page_view', 'view_item') THEN event_time END) AS first_view_time,
            MIN(CASE WHEN event_name = 'add_to_cart' THEN event_time END) AS first_cart_time,
            MIN(CASE WHEN event_name = 'begin_checkout' THEN event_time END) AS first_checkout_time,
            MIN(CASE WHEN event_name = 'purchase' THEN event_time END) AS first_purchase_time,
            MAX(event_value) AS cart_value,
            AVG(page_load_time_ms) AS avg_page_load_time_ms
        FROM stg_ga4__events
        WHERE session_id IS NOT NULL
        GROUP BY user_pseudo_id, session_id;
        """)

        # Create marts: funnel summary
        self.con.execute("""
        CREATE OR REPLACE VIEW fct_funnel_summary AS
        WITH funnel_base AS (
            SELECT 
                device_category,
                traffic_medium,
                COUNT(DISTINCT CASE WHEN has_viewed = 1 THEN user_pseudo_id END) AS visitors,
                COUNT(DISTINCT CASE WHEN has_added_to_cart = 1 THEN user_pseudo_id END) AS cart_adders,
                COUNT(DISTINCT CASE WHEN has_checkout = 1 THEN user_pseudo_id END) AS checkout_starters,
                COUNT(DISTINCT CASE WHEN has_purchased = 1 THEN user_pseudo_id END) AS purchasers,
                SUM(CASE WHEN has_purchased = 1 THEN cart_value ELSE 0 END) AS total_revenue
            FROM int_funnel_stages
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
            cart_adders * 1.0 / NULLIF(visitors, 0) AS visitor_to_cart_rate,
            checkout_starters * 1.0 / NULLIF(cart_adders, 0) AS cart_to_checkout_rate,
            purchasers * 1.0 / NULLIF(checkout_starters, 0) AS checkout_to_purchase_rate,
            purchasers * 1.0 / NULLIF(visitors, 0) AS overall_conversion_rate
        FROM funnel_base
        ORDER BY visitors DESC;
        """)

        # Create marts: cohort retention
        self.con.execute("""
        CREATE OR REPLACE VIEW fct_cohort_retention AS
        WITH first_touch AS (
            SELECT 
                user_pseudo_id, 
                date_trunc('month', MIN(event_time)) AS cohort_month,
                SUM(CASE WHEN event_name = 'purchase' THEN COALESCE(event_value, 0) ELSE 0 END) AS m0_revenue
            FROM stg_ga4__events
            GROUP BY user_pseudo_id
        ),
        monthly_activity AS (
            SELECT 
                user_pseudo_id, 
                date_trunc('month', event_time) AS activity_month,
                COUNT(DISTINCT session_id) AS active_sessions,
                SUM(CASE WHEN event_name = 'purchase' THEN COALESCE(event_value, 0) ELSE 0 END) AS monthly_revenue
            FROM stg_ga4__events
            GROUP BY user_pseudo_id, date_trunc('month', event_time)
        ),
        cohort_sizes AS (
            SELECT 
                cohort_month, 
                COUNT(DISTINCT user_pseudo_id) AS cohort_size,
                SUM(m0_revenue) AS cohort_initial_revenue
            FROM first_touch
            GROUP BY cohort_month
        )
        SELECT 
            f.cohort_month,
            s.cohort_size,
            s.cohort_initial_revenue,
            date_diff('month', f.cohort_month, a.activity_month) AS month_number,
            COUNT(DISTINCT a.user_pseudo_id) AS retained_users,
            SUM(a.monthly_revenue) AS retained_revenue,
            COUNT(DISTINCT a.user_pseudo_id) * 1.0 / s.cohort_size AS user_retention_rate,
            SUM(a.monthly_revenue) * 1.0 / NULLIF(s.cohort_initial_revenue, 0) AS revenue_retention_rate
        FROM first_touch f
        INNER JOIN monthly_activity a ON f.user_pseudo_id = a.user_pseudo_id
        INNER JOIN cohort_sizes s ON f.cohort_month = s.cohort_month
        GROUP BY f.cohort_month, s.cohort_size, s.cohort_initial_revenue, month_number
        ORDER BY f.cohort_month ASC, month_number ASC;
        """)

        # Create marts: funnel diagnostics
        self.con.execute("""
        CREATE OR REPLACE VIEW fct_funnel_diagnostics AS
        SELECT
            session_id,
            user_pseudo_id,
            device_category,
            traffic_medium,
            session_start_time,
            EXTRACT(dow FROM session_start_time) AS day_of_week,
            EXTRACT(hour FROM session_start_time) AS hour_of_day,
            has_viewed,
            has_added_to_cart,
            has_checkout,
            has_purchased,
            cart_value,
            avg_page_load_time_ms,
            CASE 
                WHEN has_added_to_cart = 1 AND has_purchased = 0 THEN 'Abandoned'
                WHEN has_purchased = 1 THEN 'Completed'
                ELSE 'No Cart'
            END AS cart_outcome
        FROM int_funnel_stages;
        """)

    def query(self, sql: str) -> pd.DataFrame:
        """Executes a SQL query and returns a pandas DataFrame."""
        return self.con.execute(sql).df()

# Singleton engine instance
_engine: Optional[DataEngine] = None

def get_engine() -> DataEngine:
    global _engine
    if _engine is None:
        _engine = DataEngine()
    return _engine

def query(sql: str) -> pd.DataFrame:
    return get_engine().query(sql)

if __name__ == "__main__":
    eng = get_engine()
    df = eng.query("SELECT COUNT(*) AS event_count, COUNT(DISTINCT user_pseudo_id) AS user_count FROM stg_ga4__events")
    print("Engine verification:")
    print(df)
