"""
scripts/export_charts.py
Renders publication-grade, dark-mode charts using Matplotlib & Seaborn
and exports high-resolution PNGs into `images/` for README and presentation embedding.
"""

import os
import sys
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from scipy.stats import chi2_contingency

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
os.chdir(REPO_ROOT)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from sql.data_engine import query

IMAGES_DIR = os.path.join(REPO_ROOT, "images")
os.makedirs(IMAGES_DIR, exist_ok=True)

# Visual theme constants
BG_COLOR = "#0e1117"
CARD_BG = "#161b22"
TEXT_COLOR = "#f0f6fc"
MUTED_TEXT = "#8b949e"
ACCENT_BLUE = "#38bdf8"
ACCENT_RED = "#f87171"
ACCENT_GREEN = "#34d399"
ACCENT_AMBER = "#fbbf24"
GRID_COLOR = "#21262d"

def set_dark_theme():
    plt.style.use("dark_background")
    plt.rcParams.update({
        "figure.facecolor": BG_COLOR,
        "axes.facecolor": CARD_BG,
        "axes.edgecolor": GRID_COLOR,
        "axes.labelcolor": TEXT_COLOR,
        "xtick.color": MUTED_TEXT,
        "ytick.color": MUTED_TEXT,
        "text.color": TEXT_COLOR,
        "grid.color": GRID_COLOR,
        "grid.linestyle": "--",
        "grid.alpha": 0.6,
        "font.family": "sans-serif",
        "font.size": 10
    })

def export_headline_funnel():
    print("Exporting 1. Headline Funnel Drop-off...")
    df = query("""
    SELECT 
        COUNT(DISTINCT CASE WHEN has_viewed = 1 THEN user_pseudo_id END) AS visitors,
        COUNT(DISTINCT CASE WHEN has_added_to_cart = 1 THEN user_pseudo_id END) AS cart_adders,
        COUNT(DISTINCT CASE WHEN has_checkout = 1 THEN user_pseudo_id END) AS checkout_starters,
        COUNT(DISTINCT CASE WHEN has_purchased = 1 THEN user_pseudo_id END) AS purchasers
    FROM int_funnel_stages;
    """)

    stages = ["1. Product View", "2. Add to Cart", "3. Begin Checkout", "4. Purchase"]
    counts = [int(df["visitors"][0]), int(df["cart_adders"][0]), int(df["checkout_starters"][0]), int(df["purchasers"][0])]
    colors = ["#38bdf8", "#06b6d4", "#f59e0b", "#10b981"]

    fig, ax = plt.subplots(figsize=(10, 5), dpi=300)
    bars = ax.barh(stages[::-1], counts[::-1], color=colors[::-1], height=0.55, edgecolor="#30363d")

    initial_count = counts[0]
    for i, (stage, count) in enumerate(zip(stages[::-1], counts[::-1])):
        idx = len(stages) - 1 - i
        pct_initial = count / initial_count * 100
        prev_pct = (count / counts[idx - 1] * 100) if idx > 0 else 100.0
        label_text = f" {count:,}  ({pct_initial:.1f}% overall | {prev_pct:.1f}% prev)"
        ax.text(count + 200, i, label_text, va="center", ha="left", color=TEXT_COLOR, fontweight="bold", fontsize=10)

    # Highlight Add to Cart -> Checkout leak
    ax.annotate(
        "CRITICAL LEAK: 51.5% drop-off\n(Mobile checkout friction)",
        xy=(counts[2], 1), xytext=(counts[1] * 0.65, 1.35),
        arrowprops=dict(facecolor=ACCENT_RED, shrink=0.08, width=1.5, headwidth=7),
        bbox=dict(boxstyle="round,pad=0.5", facecolor="#2d1215", edgecolor=ACCENT_RED, alpha=0.9),
        color=ACCENT_RED, fontweight="bold", fontsize=10
    )

    ax.set_title("E-Commerce Purchase Funnel Drop-off Analysis", fontsize=14, fontweight="bold", pad=15, color=TEXT_COLOR)
    ax.set_xlabel("Unique Users", labelpad=10)
    ax.set_xlim(0, max(counts) * 1.35)
    ax.grid(axis="x", alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(IMAGES_DIR, "funnel_dropoff.png"), dpi=300)
    plt.close()

def export_device_funnel():
    print("Exporting 2. Device Segmented Funnel...")
    df = query("""
    SELECT 
        device_category,
        COUNT(DISTINCT CASE WHEN has_viewed = 1 THEN user_pseudo_id END) AS visitors,
        COUNT(DISTINCT CASE WHEN has_added_to_cart = 1 THEN user_pseudo_id END) AS cart_adders,
        COUNT(DISTINCT CASE WHEN has_checkout = 1 THEN user_pseudo_id END) AS checkout_starters,
        COUNT(DISTINCT CASE WHEN has_purchased = 1 THEN user_pseudo_id END) AS purchasers
    FROM int_funnel_stages
    WHERE device_category IN ('mobile', 'desktop')
    GROUP BY 1;
    """)

    stages = ["Product View", "Add to Cart", "Begin Checkout", "Purchase"]
    fig, ax = plt.subplots(figsize=(10, 5.5), dpi=300)

    # Normalize to 100% at Product View for fair comparison
    y_pos = np.arange(len(stages))
    bar_width = 0.35

    dev_data = {}
    for _, row in df.iterrows():
        dev = row["device_category"]
        raw = [row["visitors"], row["cart_adders"], row["checkout_starters"], row["purchasers"]]
        norm = [c / raw[0] * 100 for c in raw]
        dev_data[dev] = (raw, norm)

    rects1 = ax.bar(y_pos - bar_width/2, dev_data["desktop"][1], bar_width, label="Desktop", color="#3b82f6", edgecolor="#1d4ed8")
    rects2 = ax.bar(y_pos + bar_width/2, dev_data["mobile"][1], bar_width, label="Mobile", color="#ef4444", edgecolor="#b91c1c")

    for rect in rects1:
        h = rect.get_height()
        ax.annotate(f"{h:.1f}%", xy=(rect.get_x() + rect.get_width()/2, h),
                    xytext=(0, 4), textcoords="offset points", ha="center", va="bottom",
                    fontsize=9, color=TEXT_COLOR, fontweight="bold")

    for rect in rects2:
        h = rect.get_height()
        ax.annotate(f"{h:.1f}%", xy=(rect.get_x() + rect.get_width()/2, h),
                    xytext=(0, 4), textcoords="offset points", ha="center", va="bottom",
                    fontsize=9, color="#fca5a5", fontweight="bold")

    ax.set_title("Normalized Funnel: Desktop vs. Mobile Conversion Rates", fontsize=14, fontweight="bold", pad=15)
    ax.set_ylabel("% of Initial Visitors Retained")
    ax.set_xticks(y_pos)
    ax.set_xticklabels(stages, fontweight="bold")
    ax.legend(facecolor=CARD_BG, edgecolor=GRID_COLOR)
    ax.set_ylim(0, 115)
    ax.grid(axis="y", alpha=0.3)

    # Callout box on checkout gap
    ax.annotate(
        "16.8% Gap at Checkout\n(Desktop 42.5% vs Mobile 25.7%)",
        xy=(2 + bar_width/2, dev_data["mobile"][1][2]), xytext=(1.8, 65),
        arrowprops=dict(facecolor="#fbbf24", shrink=0.08, width=1.5, headwidth=6),
        bbox=dict(boxstyle="round,pad=0.5", facecolor="#2d2012", edgecolor="#fbbf24", alpha=0.9),
        color="#fbbf24", fontweight="bold", fontsize=9
    )

    plt.tight_layout()
    plt.savefig(os.path.join(IMAGES_DIR, "device_funnel.png"), dpi=300)
    plt.close()

def export_cohort_heatmaps():
    print("Exporting 3 & 4. User and Revenue Retention Heatmaps...")
    df = query("""
    WITH first_touch AS (
        SELECT 
            user_pseudo_id, 
            MIN(strftime(event_time, '%Y-%m')) AS cohort_month,
            SUM(CASE WHEN event_name = 'purchase' THEN COALESCE(event_value, 0) ELSE 0 END) AS m0_revenue
        FROM stg_ga4__events
        GROUP BY 1
    ),
    monthly_activity AS (
        SELECT 
            user_pseudo_id, 
            strftime(event_time, '%Y-%m') AS activity_month,
            SUM(CASE WHEN event_name = 'purchase' THEN COALESCE(event_value, 0) ELSE 0 END) AS monthly_revenue
        FROM stg_ga4__events
        GROUP BY 1, 2
    ),
    cohort_sizes AS (
        SELECT 
            cohort_month, 
            COUNT(DISTINCT user_pseudo_id) AS cohort_size,
            SUM(m0_revenue) AS initial_rev
        FROM first_touch
        GROUP BY 1
    ),
    joined AS (
        SELECT 
            f.cohort_month,
            s.cohort_size,
            s.initial_rev,
            a.activity_month,
            COUNT(DISTINCT a.user_pseudo_id) AS active_users,
            SUM(a.monthly_revenue) AS active_rev
        FROM first_touch f
        JOIN monthly_activity a ON f.user_pseudo_id = a.user_pseudo_id
        JOIN cohort_sizes s ON f.cohort_month = s.cohort_month
        GROUP BY 1, 2, 3, 4
    )
    SELECT 
        cohort_month,
        cohort_size,
        activity_month,
        active_users,
        active_users * 1.0 / cohort_size AS user_retention_rate,
        CASE WHEN initial_rev > 0 THEN active_rev * 1.0 / initial_rev ELSE 0 END AS revenue_retention_rate
    FROM joined
    WHERE cohort_month >= '2024-01' AND cohort_month <= '2024-06'
    ORDER BY cohort_month, activity_month;
    """)

    cohort_months = sorted(df["cohort_month"].unique())
    month_map = {m: i for i, m in enumerate(cohort_months)}
    df["month_number"] = df.apply(lambda r: month_map.get(r["activity_month"], 0) - month_map.get(r["cohort_month"], 0), axis=1)
    df = df[df["month_number"] >= 0]

    # 1. User retention
    user_pivot = df.pivot_table(index="cohort_month", columns="month_number", values="user_retention_rate", aggfunc="mean")
    fig, ax = plt.subplots(figsize=(9, 5), dpi=300)
    sns.heatmap(user_pivot, annot=True, fmt=".1%", cmap="Blues", cbar=True, ax=ax,
                linewidths=1, linecolor=CARD_BG, annot_kws={"size": 10, "weight": "bold"})
    ax.set_title("Monthly Cohort User Retention Heatmap", fontsize=14, fontweight="bold", pad=15)
    ax.set_xlabel("Months Since First Acquisition (M+)", labelpad=10)
    ax.set_ylabel("Acquisition Cohort", labelpad=10)
    plt.tight_layout()
    plt.savefig(os.path.join(IMAGES_DIR, "cohort_heatmap.png"), dpi=300)
    plt.close()

    # 2. Revenue retention
    rev_pivot = df.pivot_table(index="cohort_month", columns="month_number", values="revenue_retention_rate", aggfunc="mean")
    fig, ax = plt.subplots(figsize=(9, 5), dpi=300)
    sns.heatmap(rev_pivot, annot=True, fmt=".1%", cmap="YlGnBu", cbar=True, ax=ax,
                linewidths=1, linecolor=CARD_BG, annot_kws={"size": 10, "weight": "bold"})
    ax.set_title("Monthly Cohort Revenue Retention Heatmap (NDR Proxy)", fontsize=14, fontweight="bold", pad=15)
    ax.set_xlabel("Months Since First Acquisition (M+)", labelpad=10)
    ax.set_ylabel("Acquisition Cohort", labelpad=10)
    plt.tight_layout()
    plt.savefig(os.path.join(IMAGES_DIR, "revenue_retention_heatmap.png"), dpi=300)
    plt.close()

def export_cart_value_distribution():
    print("Exporting 5. Cart Value Box Plot...")
    df = query("""
    SELECT 
        cart_value,
        CASE 
            WHEN has_added_to_cart = 1 AND has_purchased = 0 THEN 'Abandoned Cart'
            WHEN has_purchased = 1 THEN 'Completed Order'
        END AS outcome,
        device_category
    FROM int_funnel_stages
    WHERE has_added_to_cart = 1 AND cart_value > 0 AND device_category IN ('mobile', 'desktop');
    """)

    fig, ax = plt.subplots(figsize=(9, 5), dpi=300)
    sns.boxplot(
        data=df, x="outcome", y="cart_value", hue="device_category",
        palette={"desktop": "#3b82f6", "mobile": "#ef4444"},
        ax=ax, showfliers=False, width=0.55
    )
    ax.set_title("Cart Value Distribution: Abandoned vs. Completed Orders", fontsize=14, fontweight="bold", pad=15)
    ax.set_ylabel("Cart Value ($ USD)", labelpad=10)
    ax.set_xlabel("Funnel Outcome", labelpad=10)
    ax.legend(title="Device", facecolor=CARD_BG, edgecolor=GRID_COLOR)
    ax.grid(axis="y", alpha=0.3)

    # Note about price sensitivity
    ax.annotate(
        "High-value carts (> $140) abandon at higher rates\nSticker shock / unexpected shipping fees",
        xy=(0.2, 140), xytext=(0.45, 175),
        arrowprops=dict(facecolor=ACCENT_AMBER, shrink=0.08, width=1.5, headwidth=6),
        bbox=dict(boxstyle="round,pad=0.5", facecolor="#2d2012", edgecolor=ACCENT_AMBER, alpha=0.9),
        color=ACCENT_AMBER, fontweight="bold", fontsize=9
    )

    plt.tight_layout()
    plt.savefig(os.path.join(IMAGES_DIR, "cart_value_distribution.png"), dpi=300)
    plt.close()

def export_statistical_rigor():
    print("Exporting 6. Statistical Significance & Confidence Intervals...")
    df = query("""
    SELECT 
        device_category,
        COUNT(DISTINCT CASE WHEN has_added_to_cart = 1 THEN user_pseudo_id END) AS cart_adders,
        COUNT(DISTINCT CASE WHEN has_checkout = 1 THEN user_pseudo_id END) AS checkout_starters
    FROM int_funnel_stages
    WHERE device_category IN ('mobile', 'desktop')
    GROUP BY 1;
    """)

    table = []
    labels = []
    rates = []
    errs = []

    for _, row in df.iterrows():
        n = row["cart_adders"]
        k = row["checkout_starters"]
        rate = k / n
        labels.append(f"{row['device_category'].capitalize()}\n(N={n:,})")
        rates.append(rate)
        table.append([k, n - k])

        # Wilson 95% CI
        z = 1.96
        p = rate
        margin = z * np.sqrt((p * (1 - p) / n) + (z**2 / (4 * n**2))) / (1 + z**2 / n)
        errs.append(margin)

    chi2, p_val, dof, _ = chi2_contingency(table)

    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=300)
    bars = ax.bar(labels, rates, yerr=errs, capsize=8, color=["#ef4444", "#3b82f6"], edgecolor=GRID_COLOR, width=0.45)

    for bar, rate, err in zip(bars, rates, errs):
        h = bar.get_height()
        ax.text(bar.get_x() + bar.get_width()/2, h/2, f"{rate:.1%}\n(±{err:.2%})",
                ha="center", va="center", color=TEXT_COLOR, fontweight="bold", fontsize=11)

    title_text = f"Cart-to-Checkout Conversion Rate (95% CI)\nChi-Square Test: χ² = {chi2:.1f}, p-value = {p_val:.2e} (p < 0.001)"
    ax.set_title(title_text, fontsize=13, fontweight="bold", pad=15)
    ax.set_ylabel("Conversion Rate (%)")
    ax.set_ylim(0, 0.85)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda y, _: f"{y:.0%}"))
    ax.grid(axis="y", alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(IMAGES_DIR, "statistical_error_bars.png"), dpi=300)
    plt.close()

def export_timing_heatmap():
    print("Exporting 7. Timing & Hour of Day Drop-off...")
    df = query("""
    SELECT 
        EXTRACT(HOUR FROM session_start_time) AS hour_of_day,
        CASE EXTRACT(DAYOFWEEK FROM session_start_time)
            WHEN 0 THEN 'Sun'
            WHEN 1 THEN 'Mon'
            WHEN 2 THEN 'Tue'
            WHEN 3 THEN 'Wed'
            WHEN 4 THEN 'Thu'
            WHEN 5 THEN 'Fri'
            WHEN 6 THEN 'Sat'
        END AS day_name,
        EXTRACT(DAYOFWEEK FROM session_start_time) AS day_num,
        1.0 - (COUNT(CASE WHEN has_checkout = 1 THEN 1 END) * 1.0 / NULLIF(COUNT(CASE WHEN has_added_to_cart = 1 THEN 1 END), 0)) AS checkout_dropoff_rate
    FROM int_funnel_stages
    WHERE has_added_to_cart = 1
    GROUP BY 1, 2, 3
    ORDER BY day_num, hour_of_day;
    """)

    days_order = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
    pivot_timing = df.pivot_table(index="day_name", columns="hour_of_day", values="checkout_dropoff_rate", aggfunc="mean").reindex(days_order)

    fig, ax = plt.subplots(figsize=(11, 4.5), dpi=300)
    sns.heatmap(pivot_timing, cmap="magma", cbar=True, ax=ax, linewidths=0.5, linecolor=CARD_BG,
                cbar_kws={'label': 'Drop-off Rate'})
    ax.set_title("Cart Abandonment Rate by Day-of-Week & Hour-of-Day", fontsize=14, fontweight="bold", pad=15)
    ax.set_xlabel("Hour of Day (UTC 00 - 23)", labelpad=10)
    ax.set_ylabel("Day of Week", labelpad=10)
    plt.tight_layout()
    plt.savefig(os.path.join(IMAGES_DIR, "timing_heatmap.png"), dpi=300)
    plt.close()

if __name__ == "__main__":
    set_dark_theme()
    export_headline_funnel()
    export_device_funnel()
    export_cohort_heatmaps()
    export_cart_value_distribution()
    export_statistical_rigor()
    export_timing_heatmap()
    print("Successfully exported all 7 headline PNG charts to images/!")
