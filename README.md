# Where does mobile checkout lose shoppers?

[Open Cartscope](https://saumyadeep-gain.onrender.com/cartscope.html) · [Launch Python dashboard](https://funnel-sgain.onrender.com) · [Project portfolio](https://saumyadeep-gain.onrender.com/)

For a store you manage, use [the GA4 export query](https://github.com/saumyadeepgain/feature-prioritization-engine/blob/main/web/ga4.sql) to get device counts in BigQuery. Import the result into Cartscope to compare steps and size a test. That export requires a strict event sequence. The walkthrough below counts users reaching each stage.

The hosted Python demo uses sample data and may take a minute or two to wake up.

**41.4% of mobile cart users started checkout, compared with 68.1% on desktop.** This SQL case study tracks 15,000 visitors through a simulated shop and follows each acquisition cohort over time.

[Dashboard](dashboard/app.py) · [DuckDB models](sql/data_engine.py) · [Analysis notebook](notebooks/funnel_retention_analysis.ipynb) · [Tests](tests)

![Conversion from product view to purchase for desktop and mobile users](images/device_funnel.png)

## Read the funnel

| Device | Visitors | Added to cart | Began checkout | Purchased | Cart → checkout |
| --- | ---: | ---: | ---: | ---: | ---: |
| Mobile | 9,025 | 5,598 | 2,320 | 1,054 | 41.4% |
| Desktop | 5,247 | 3,272 | 2,228 | 1,217 | 68.1% |
| Tablet | 728 | 433 | 245 | 104 | 56.6% |
| All devices | 15,000 | 9,303 | 4,793 | 2,375 | 51.5% |

The rows count distinct people who reached each stage during the sample period. Each simulated user has one device category. About 62% of mobile and desktop visitors added an item. The gap opens at checkout, where **3,278 mobile cart users** never started the next step.

The [generator](data/generate_sample_data.py) assigns different transition probabilities by device. The 102,028 events in the local sample illustrate how to diagnose a gap. They cannot tell us that shipping fees, form design or latency caused one in a real store.

**Proposed experiment.** Show the shipping estimate on the mobile cart page. Randomize by user at first eligible cart addition. Compare checkout starts within 24 hours and monitor purchases, revenue per eligible user and latency. Use measured traffic to size the experiment.

## Do the same users return?

![Share of each first-visit cohort active in subsequent calendar months](images/cohort_heatmap.png)

Each row groups people by first visit month. User retention divides active users by the original cohort size. [Revenue retention](images/revenue_retention_heatmap.png) divides that month’s purchase revenue by the same cohort’s first-month revenue. It can exceed 100%. A zero starting amount leaves the ratio undefined.

## Run locally

From the repository root, use a Python 3.11 or 3.12 virtual environment. The bundled [Parquet sample](data/ga4_sample_events.parquet) runs entirely in DuckDB.

```bash
python -m pip install -r requirements.txt
python -m pytest -q
python -m streamlit run dashboard/app.py
```

To reproduce the table, query the local views from a Python session in the repository root.

```python
from sql.data_engine import query

print(query("""
    SELECT device_category, COUNT(DISTINCT user_pseudo_id) AS visitors,
        COUNT(DISTINCT user_pseudo_id) FILTER (WHERE has_added_to_cart = 1) AS carts,
        COUNT(DISTINCT user_pseudo_id) FILTER (WHERE has_checkout = 1) AS checkouts,
        COUNT(DISTINCT user_pseudo_id) FILTER (WHERE has_purchased = 1) AS buyers
    FROM int_funnel_stages GROUP BY 1 ORDER BY visitors DESC
"""))
```

The [BigQuery staging SQL](sql/staging/stg_ga4__events.sql) and [mart templates](sql/marts) show a separate path for adapting a GA4 export. They require a cloud project and updated table names. The dashboard reads the local file only.


## Ordered funnel QA (optional)

The [ordered funnel QA add-on](qa/README.md) checks a separate same-session, strictly timestamp-ordered, mature cohort definition. It exports Cartscope-compatible aggregate CSV and reports duplicate, ambiguous, immature and cross-session events. The supplied fixture is synthetic; this does not change the historical sample figures or demonstrate store uplift.
