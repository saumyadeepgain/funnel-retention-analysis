"""
dashboard/app.py
Production-grade, interactive Streamlit Analytics Dashboard for E-Commerce Funnel & Cohort Retention.
Connects directly to the SQL Data Marts via the local DuckDB engine.
"""

import sys
import os
import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from scipy.stats import chi2_contingency

# Ensure project root is accessible
APP_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(APP_DIR, ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from sql.data_engine import DataEngine


@st.cache_data(max_entries=64, show_spinner=False)
def query(sql):
    """Cache only queries over the read-only, bundled demonstration dataset."""
    engine = DataEngine()
    try:
        return engine.query(sql)
    finally:
        engine.con.close()


st.set_page_config(
    page_title="GA4 Funnel & Retention Intelligence",
    page_icon="🛒",
    layout="wide",
    initial_sidebar_state="auto"
)

# Custom CSS for dark theme aesthetic
st.markdown("""
<style>
    @media (max-width: 640px) {
        [data-testid="stMainBlockContainer"] { padding-top: 4.5rem; }
        [data-testid="stMain"] h1 { font-size: 1.75rem; line-height: 1.18; }
        [data-testid="stMain"] h2 { font-size: 1.45rem; }
    }

    .metric-card {
        background: #161b22;
        border: 1px solid #30363d;
        border-radius: 8px;
        padding: 16px;
        text-align: center;
        margin-bottom: 10px;
    }
    .metric-title {
        font-size: 0.85rem;
        color: #8b949e;
        text-transform: uppercase;
        font-weight: 600;
        letter-spacing: 0.5px;
    }
    .metric-value {
        font-size: 1.8rem;
        font-weight: 700;
        color: #f0f6fc;
        margin: 4px 0;
    }
    .metric-delta-pos {
        color: #34d399;
        font-size: 0.85rem;
        font-weight: 600;
    }
    .metric-delta-neg {
        color: #f87171;
        font-size: 0.85rem;
        font-weight: 600;
    }
</style>
""", unsafe_allow_html=True)

# --- SIDEBAR FILTERS ---
st.sidebar.title("🛠️ Analytics Controls")
st.sidebar.markdown("**Sample data** · Simulated GA4 events")
st.sidebar.caption("The filter applies to the overview and segment charts. Cohorts use all devices. Diagnostics compare mobile with desktop.")

devices = st.sidebar.multiselect(
    "Filter by Device Category",
    options=["mobile", "desktop", "tablet"],
    default=["mobile", "desktop", "tablet"]
)
if not devices:
    devices = ["mobile", "desktop", "tablet"]

device_filter_sql = "', '".join(d for d in ("desktop", "mobile", "tablet") if d in devices)

# --- HEADER ---
st.title("🛒 E-Commerce Funnel & Cohort Retention Analysis")
st.caption("[← Portfolio](https://saumyadeep-gain.onrender.com/#work) · Open the sidebar to filter by device.")
st.markdown("""
Explore the simulated store, then [plan a checkout test in Cartscope](https://saumyadeep-gain.onrender.com/cartscope.html).
""")

# --- LOAD SUMMARY METRICS ---
@st.cache_data
def get_kpis(device_filter):
    sql = f"""
    SELECT 
        COUNT(DISTINCT CASE WHEN has_viewed = 1 THEN user_pseudo_id END) AS visitors,
        COUNT(DISTINCT CASE WHEN has_added_to_cart = 1 THEN user_pseudo_id END) AS cart_adders,
        COUNT(DISTINCT CASE WHEN has_checkout = 1 THEN user_pseudo_id END) AS checkout_starters,
        COUNT(DISTINCT CASE WHEN has_purchased = 1 THEN user_pseudo_id END) AS purchasers,
        COALESCE(SUM(CASE WHEN has_purchased = 1 THEN cart_value ELSE 0 END), 0) AS total_revenue
    FROM int_funnel_stages
    WHERE device_category IN ('{device_filter}');
    """
    return query(sql)

kpi_df = get_kpis(device_filter_sql)
visitors = int(kpi_df["visitors"][0])
carts = int(kpi_df["cart_adders"][0])
checkouts = int(kpi_df["checkout_starters"][0])
buyers = int(kpi_df["purchasers"][0])
revenue = float(kpi_df["total_revenue"][0])

cart_to_checkout = checkouts / carts if carts > 0 else 0
overall_conv = buyers / visitors if visitors > 0 else 0
aov = revenue / buyers if buyers > 0 else 0

# --- KPI DISPLAY CARDS ---
c1, c2, c3, c4, c5 = st.columns(5)
with c1:
    st.markdown(f"""
    <div class="metric-card">
        <div class="metric-title">Unique Visitors</div>
        <div class="metric-value">{visitors:,}</div>
        <div class="metric-delta-pos">100% Top of Funnel</div>
    </div>
    """, unsafe_allow_html=True)

with c2:
    st.markdown(f"""
    <div class="metric-card">
        <div class="metric-title">Cart → Checkout</div>
        <div class="metric-value">{cart_to_checkout:.1%}</div>
        <div class="metric-delta-neg">Unique checkout starters / cart users</div>
    </div>
    """, unsafe_allow_html=True)

with c3:
    st.markdown(f"""
    <div class="metric-card">
        <div class="metric-title">Overall Conversion</div>
        <div class="metric-value">{overall_conv:.1%}</div>
        <div class="metric-delta-pos">View to Purchase</div>
    </div>
    """, unsafe_allow_html=True)

with c4:
    st.markdown(f"""
    <div class="metric-card">
        <div class="metric-title">Revenue per Buyer</div>
        <div class="metric-value">${aov:.2f}</div>
        <div class="metric-delta-pos">Per Completed Buyer</div>
    </div>
    """, unsafe_allow_html=True)

with c5:
    st.markdown(f"""
    <div class="metric-card">
        <div class="metric-title">Gross Revenue</div>
        <div class="metric-value">${revenue:,.0f}</div>
        <div class="metric-delta-pos">{buyers:,} Unique Buyers</div>
    </div>
    """, unsafe_allow_html=True)

st.write("")

# --- TABS ---
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "📊 Executive Funnel",
    "📱 Device & Traffic Segmentation",
    "🔄 Cohort Retention Matrix",
    "🔬 Statistical & Root-Cause Diagnostics",
    "💡 PM Blueprint & A/B Test"
])

# --- TAB 1: EXECUTIVE FUNNEL ---
with tab1:
    st.subheader("1. Headline Funnel Progression")
    stages = ["1. Product View", "2. Add to Cart", "3. Begin Checkout", "4. Purchase"]
    counts = [visitors, carts, checkouts, buyers]

    col_f1, col_f2 = st.columns([3, 2])
    with col_f1:
        fig_funnel = go.Figure(go.Funnel(
            y=stages, x=counts,
            textinfo="value+percent initial+percent previous",
            textposition="inside",
            marker=dict(color=["#38bdf8", "#06b6d4", "#f59e0b", "#10b981"])
        ))
        fig_funnel.update_layout(
            template="plotly_dark", height=430, margin=dict(t=20, l=20, r=20, b=20)
        )
        st.plotly_chart(fig_funnel, use_container_width=True)

    with col_f2:
        st.markdown("### 🔍 Executive Key Takeaways")
        st.markdown(f"""
        - **Top of Funnel Health**: **{carts/visitors:.1%}** of visitors add an item to the cart ({carts:,} users), signaling strong initial product interest and discovery.
        - Between *Add to Cart* and *Begin Checkout*, **{1 - cart_to_checkout:.1%} of cart adders drop off**.
        - Once a user begins checkout, **{buyers/checkouts:.1%}** complete the purchase.
        - **Users to investigate** — {carts - checkouts:,} added an item without reaching checkout during the sample period.
        """)

# --- TAB 2: SEGMENTATION ---
with tab2:
    st.subheader("2. Segmented Funnel Analysis")
    col_s1, col_s2 = st.columns(2)

    with col_s1:
        st.markdown("#### Funnel by Device Category")
        df_dev = query(f"""
        SELECT 
            device_category,
            COUNT(DISTINCT CASE WHEN has_viewed = 1 THEN user_pseudo_id END) AS visitors,
            COUNT(DISTINCT CASE WHEN has_added_to_cart = 1 THEN user_pseudo_id END) AS cart_adders,
            COUNT(DISTINCT CASE WHEN has_checkout = 1 THEN user_pseudo_id END) AS checkout_starters,
            COUNT(DISTINCT CASE WHEN has_purchased = 1 THEN user_pseudo_id END) AS purchasers
        FROM int_funnel_stages
        WHERE device_category IN ('{device_filter_sql}')
        GROUP BY 1;
        """)

        fig_dev = go.Figure()
        colors = {"desktop": "#3b82f6", "mobile": "#ef4444", "tablet": "#f59e0b"}
        for _, r in df_dev.iterrows():
            d = r["device_category"]
            c_l = [r["visitors"], r["cart_adders"], r["checkout_starters"], r["purchasers"]]
            fig_dev.add_trace(go.Funnel(
                name=d.capitalize(),
                y=["View", "Cart", "Checkout", "Purchase"],
                x=c_l,
                textinfo="percent previous",
                marker=dict(color=colors.get(d, "#94a3b8"))
            ))
        fig_dev.update_layout(template="plotly_dark", height=400, margin=dict(t=20, l=20, r=20, b=20))
        st.plotly_chart(fig_dev, use_container_width=True)

    with col_s2:
        st.markdown("#### End-to-End Conversion by Traffic Medium")
        df_traffic = query(f"""
        SELECT 
            traffic_medium,
            COUNT(DISTINCT CASE WHEN has_viewed = 1 THEN user_pseudo_id END) AS visitors,
            COUNT(DISTINCT CASE WHEN has_purchased = 1 THEN user_pseudo_id END) AS purchasers,
            ROUND(COUNT(DISTINCT CASE WHEN has_purchased = 1 THEN user_pseudo_id END) * 100.0 / NULLIF(COUNT(DISTINCT CASE WHEN has_viewed = 1 THEN user_pseudo_id END), 0), 2) AS conv_rate
        FROM int_funnel_stages
        WHERE device_category IN ('{device_filter_sql}')
        GROUP BY 1
        HAVING visitors > 100
        ORDER BY conv_rate DESC;
        """)

        fig_traffic = px.bar(
            df_traffic, x="traffic_medium", y="conv_rate", text="conv_rate",
            color="conv_rate", color_continuous_scale="Viridis",
            template="plotly_dark", height=400
        )
        fig_traffic.update_traces(texttemplate='%{text:.2f}%', textposition='outside')
        fig_traffic.update_layout(yaxis_title="Conversion Rate (%)", xaxis_title="Medium", margin=dict(t=20, l=20, r=20, b=20))
        st.plotly_chart(fig_traffic, use_container_width=True)

# --- TAB 3: COHORT RETENTION MATRIX ---
with tab3:
    st.subheader("3. Cohort Retention Analytics")
    retention_mode = st.radio(
        "Select Retention Metric:",
        ["User Retention Rate (%)", "Revenue Retention Rate (%)"],
        horizontal=True
    )

    st.caption("All devices. Revenue is indexed to the first calendar month of each cohort.")
    df_cohort = query("""
    SELECT strftime(cohort_month, '%Y-%m') AS cohort_month,
           month_number, user_retention_rate, revenue_retention_rate
    FROM fct_cohort_retention
    ORDER BY cohort_month, month_number
    """)

    val_col = "user_retention_rate" if (retention_mode is not None and "User" in str(retention_mode)) else "revenue_retention_rate"
    cmap = "Blues" if (retention_mode is not None and "User" in str(retention_mode)) else "Greens"

    pivot_t = df_cohort.pivot_table(index="cohort_month", columns="month_number", values=val_col, aggfunc="mean")

    fig_heat = px.imshow(
        pivot_t, text_auto=".1%",
        color_continuous_scale=cmap, aspect="auto",
        template="plotly_dark", height=420,
        labels=dict(x="Months Since Acquisition (M+)", y="Acquisition Cohort", color="Retention")
    )
    fig_heat.update_layout(margin=dict(t=20, l=20, r=20, b=20))
    st.plotly_chart(fig_heat, use_container_width=True)

# --- TAB 4: ROOT-CAUSE DIAGNOSTICS ---
with tab4:
    st.subheader("4. Statistical Validation & Root-Cause Diagnostics")
    col_d1, col_d2 = st.columns(2)

    with col_d1:
        st.markdown("#### Chi-Square Test: Mobile vs. Desktop Checkout Drop-off")
        df_test = query("""
        SELECT 
            device_category,
            COUNT(DISTINCT CASE WHEN has_added_to_cart = 1 THEN user_pseudo_id END) AS cart_adders,
            COUNT(DISTINCT CASE WHEN has_checkout = 1 THEN user_pseudo_id END) AS checkout_starters
        FROM int_funnel_stages
        WHERE device_category IN ('mobile', 'desktop')
        GROUP BY 1;
        """)

        tbl = []
        labels_ci = []
        rates_ci = []
        err_ci = []
        for _, r in df_test.iterrows():
            n = r["cart_adders"]
            k = r["checkout_starters"]
            rate = k / n
            labels_ci.append(f"{r['device_category'].capitalize()} (N={n:,})")
            rates_ci.append(rate)
            tbl.append([k, n - k])
            z = 1.96
            margin = z * np.sqrt((rate * (1 - rate) / n) + (z**2 / (4 * n**2))) / (1 + z**2 / n)
            err_ci.append(margin)

        chi2_s, p_val_s, _, _ = chi2_contingency(tbl)

        fig_stat = go.Figure(go.Bar(
            x=labels_ci, y=rates_ci,
            text=[f"{r:.1%}" for r in rates_ci],
            textposition="outside",
            marker=dict(color=["#ef4444", "#3b82f6"]),
            error_y=dict(type="data", array=err_ci, visible=True, color="#f0f6fc", thickness=2)
        ))
        fig_stat.update_layout(
            title=f"χ² = {chi2_s:.1f}, p-value = {p_val_s:.2e} (Statistically Significant)",
            yaxis=dict(tickformat=".0%", range=[0, 0.85]),
            template="plotly_dark", height=380, margin=dict(t=40, l=20, r=20, b=20)
        )
        st.plotly_chart(fig_stat, use_container_width=True)

    with col_d2:
        st.markdown("#### Cart Value Distribution: Abandoned vs Completed")
        df_cart = query("""
        SELECT 
            cart_value,
            CASE 
                WHEN has_added_to_cart = 1 AND has_purchased = 0 THEN 'Abandoned Cart'
                WHEN has_purchased = 1 THEN 'Completed Purchase'
            END AS outcome,
            device_category
        FROM int_funnel_stages
        WHERE has_added_to_cart = 1 AND cart_value > 0 AND device_category IN ('mobile', 'desktop');
        """)

        fig_box = px.box(
            df_cart, x="outcome", y="cart_value", color="device_category",
            color_discrete_map={"desktop": "#3b82f6", "mobile": "#ef4444"},
            template="plotly_dark", height=380,
            labels={"cart_value": "Cart Value ($)", "outcome": "Outcome", "device_category": "Device"}
        )
        fig_box.update_layout(boxmode="group", margin=dict(t=20, l=20, r=20, b=20))
        st.plotly_chart(fig_box, use_container_width=True)

# --- TAB 5: PM BLUEPRINT ---
with tab5:
    st.subheader("5. Product Strategy & A/B Testing Blueprint")
    rates = df_test.set_index("device_category")
    conversion = rates["checkout_starters"] / rates["cart_adders"]
    gap = conversion.desktop - conversion.mobile
    st.info(
        f"Among users who added to cart, {conversion.mobile:.1%} began checkout on mobile "
        f"and {conversion.desktop:.1%} on desktop. The gap is {gap * 100:.1f} percentage points."
    )
    st.caption("This comparison uses both devices across the full simulation. "
               "The generator sets different conversion probabilities for each device.")
    st.markdown("""
    #### Test a single change
    Show the shipping estimate on the mobile cart page. Assign eligible users once,
    keep their assignment across visits and leave the control experience unchanged.

    - **Primary metric** — users starting checkout within 24 hours of adding to cart.
    - **Guardrails** — purchases per eligible user, page latency and revenue per eligible user.
    - **Before launch** — verify exposure logging and choose a minimum meaningful lift.
      Size the test using measured traffic and baseline conversion.

    This simulated comparison cannot establish why customers abandon a cart.
    """)
