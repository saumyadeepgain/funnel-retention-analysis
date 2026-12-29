# Ordered funnel QA add-on

**Target repository:** [funnel-retention-analysis](https://github.com/saumyadeepgain/funnel-retention-analysis), add `qa/` and `tests/test_ordered_funnel_qa.py` without changing the existing DuckDB views, dashboard, notebook, generated data or README results. The exported CSV follows [Cartscope’s existing input format](https://github.com/saumyadeepgain/feature-prioritization-engine/blob/main/CARTSCOPE.md); the original Cartscope web app stays intact.

## Why this add-on exists

The local funnel dashboard’s `int_funnel_stages` tracks **presence flags** for each session: a cart, checkout or purchase anywhere in that session. The portfolio README correctly describes distinct users reaching each stage in the **15,000-visitor simulated dataset**. Cartscope’s current `web/ga4.sql` uses strict timestamp progression for each pseudonymous user across its whole selected reporting window, and its documentation notes that end-of-window visitors have less follow-up.

These are useful but different definitions. Before inspecting checkout friction, a product analyst may additionally want to quantify sequence anomalies and exclude right-censored journeys while preventing cross-session merges. This offline QA exercise adds that **third, explicitly separate** measurement. It does not invalidate or replace the historical metrics, reproduce the 15,000-visitor sample, or claim any measured store uplift.

## What it measures

1. **Enrollment:** take each pseudonymous user's earliest observed `view_item` inside the chosen half-open cohort range. This is an enrolled view, not necessarily the lifetime first visit. It is a user cohort, not a session count.
2. **Device:** use the device on this anchor only, mapped to Mobile/Desktop/Tablet/Other. If multiple different sessions or normalized devices share the earliest view timestamp, exclude the user and increment the ambiguity diagnostic.
3. **Maturity:** require `anchor_time + horizon <= observation_end`. The observation end is the exclusive **verified data coverage endpoint**, not the largest observed event timestamp. Right-censored users are excluded.
4. **Sequence:** within the anchor's **user and session**, choose the earliest strictly later timestamp for each stage: view item → add to cart → begin checkout → purchase. Each stage must precede its successor. The horizon is half-open; an event at the exact horizon end cannot count. Earlier invalid events do not stop a later valid chain. Timestamp ties cannot progress a stage.
5. **QA cross-check:** on the same mature cohort/window/session, count presence of each post-anchor stage regardless of order. The difference between presence and ordered counts is a sequence/tracking diagnostic, **not lost sales** or causal proof.
6. **Other sessions and anomalies:** expose counts of later progression events in other sessions, progression events tied with the anchor, ambiguous anchors, immature anchors, missing identifiers and normalized duplicate rows.

The input adapter normalizes timezone-aware timestamps to UTC, preserves microseconds, coalesces exact normalized duplicate funnel events, drops unrelated event types and missing user/session IDs, and rejects invalid relevant timestamps/malformed rows. Missing/unknown device values map to Other. The maximum local input is 500,000 rows.

## Run a reproducible synthetic example

Python 3.10+; standard library only. From the repo root:

```sh
python -m unittest discover -s tests -p test_ordered_funnel_qa.py -v
python -m qa.ordered_funnel qa/synthetic_events.csv --cohort-start 2026-01-01T00:00:00Z --cohort-end 2026-01-03T00:00:00Z --observation-end 2026-01-03T00:00:00Z --horizon-hours 24 --synthetic --out qa/example_output
```

Use a fresh output folder for every run: the CLI replaces its three named report files if they already exist. Open [the generated QA report](example_output/funnel_qa.html) in a browser. The entire report is static and local. The included [JSON](example_output/funnel_qa.json) documents the cohort assumptions, counts and diagnostics.

**Observed on the deliberately adversarial synthetic fixture only:**

| Metric | Same-session presence only | Mature ordered |
| --- | ---: | ---: |
| Visitors | 9 | 9 |
| Carts | 5 | 5 |
| Checkouts | 5 | 4 |
| Purchases | 4 | 2 |

The fixture contains 44 rows. One immature user, one ambiguous first-view user, two missing-identity rows, one normalized duplicate and six later progression events in other sessions demonstrate the exclusions. The example deliberately uses tiny counts to test correctness, not inference.

Import [cartscope_ordered.csv](example_output/cartscope_ordered.csv) into the existing Cartscope **Import CSV** control. It follows its established header:

```csv
device,visitors,carts,checkouts,purchases
Mobile,3,2,1,1
Desktop,3,1,1,1
Tablet,2,1,1,0
Other,1,1,1,0
```

Tested with the existing `web/analysis.js` consumer: four rows accepted and totals equal 9/5/4/2. If there are no mature eligible users the CSV contains only the header, the JSON flag `cartscope_import_ready` is false and the HTML report explains why the file cannot yet be imported.

## Prepare your own authorized event export

Use only authorized, consented local exports with verified data coverage. No external connector or project credentials are required. This implementation only reads a local CSV with the following named columns:

| Field | Meaning |
| --- | --- |
| `user_pseudo_id` | Stable pseudonymous browser/app ID; not a verified person |
| `session_id` | Session identifier scoped to the user |
| `event_time` | ISO-8601 time with explicit UTC offset (or Z), microseconds supported |
| `event_name` | `view_item`, `add_to_cart`, `begin_checkout`, `purchase` |
| `device_category` | GA4-like device category |

Do not export account names, email addresses or unrelated event payloads. Set the cohort range, horizon and known coverage endpoint based on the source, not the dataset's largest timestamp. The JSON, HTML and aggregate CSV **never include raw IDs**. Small cells are not privacy-anonymized; apply appropriate disclosure suppression before sharing aggregate output. Treat local raw event CSVs as private and leave them out of Git.

## What this does not validate

- GA4 stitching across devices, browsers or consent changes.
- Item identity (a later purchase may concern a different product), parallel carts or transaction-ID deduplication beyond exact normalized event duplicates.
- Correctness of the tracking instrumentation, complete data ingestion or actual source coverage. The operator must verify those.
- Causes of funnel differences, statistical significance, rollout safety or real purchase lift.
- The existing historical retention heatmap’s maturity or cohort definitions. This add-on audits the funnel only.

No cloud query, user account connection, additional package installation or real-data analysis was performed to produce this artifact.
