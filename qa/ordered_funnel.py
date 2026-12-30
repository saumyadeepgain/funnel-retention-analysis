"""Strict, right-censoring-aware funnel audit over a local event CSV.

This is an additive QA reference, not a replacement for existing DuckDB views
or Cartscope's GA4 query. No remote calls or per-user identifiers in exports.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, TextIO

FIELDS = ("user_pseudo_id", "session_id", "event_time", "event_name", "device_category")
ACTIONS = ("view_item", "add_to_cart", "begin_checkout", "purchase")
STAGES = ("visitors", "carts", "checkouts", "purchases")
DEVICES = ("Mobile", "Desktop", "Tablet", "Other")
MAX_ROWS = 500_000


def parse_utc(value: str) -> datetime:
    """Require an explicit UTC offset and normalize to UTC, preserving microseconds."""
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError("Use a valid ISO-8601 timestamp with a UTC offset.") from exc
    if stamp.utcoffset() is None:
        raise ValueError("Timestamp must include a UTC offset.")
    return stamp.astimezone(timezone.utc)


def device_name(value: str) -> str:
    name = value.strip().lower()
    return {"mobile": "Mobile", "desktop": "Desktop", "tablet": "Tablet"}.get(name, "Other")


@dataclass(frozen=True)
class Event:
    uid: str
    session: str
    time: datetime
    action: str
    device: str


def load_events(stream: TextIO) -> tuple[list[Event], dict[str, int]]:
    reader = csv.DictReader(stream)
    names = reader.fieldnames or []
    if len(names) != len(set(names)) or not set(FIELDS).issubset(names):
        raise ValueError("CSV must contain each required header exactly once: " + ", ".join(FIELDS))
    events: set[Event] = set()
    qa = dict(input_rows=0, duplicate_rows=0, missing_identity_rows=0, unrelated_rows=0)
    for i, row in enumerate(reader, start=2):
        qa["input_rows"] += 1
        if qa["input_rows"] > MAX_ROWS:
            raise ValueError(f"Input exceeds {MAX_ROWS:,} rows; aggregate in the warehouse first.")
        if None in row or any(row.get(k) is None for k in FIELDS):
            raise ValueError(f"Malformed CSV at line {i}; use the exported header.")
        action = row["event_name"].strip()
        if action not in ACTIONS:
            qa["unrelated_rows"] += 1
            continue
        uid, session = row["user_pseudo_id"].strip(), row["session_id"].strip()
        if not uid or not session:
            qa["missing_identity_rows"] += 1
            continue
        try:
            time = parse_utc(row["event_time"].strip())
        except ValueError as exc:
            raise ValueError(f"Invalid timestamp at CSV line {i}: {exc}") from exc
        e = Event(uid, session, time, action, device_name(row["device_category"]))
        if e in events:
            qa["duplicate_rows"] += 1
        events.add(e)
    qa["unique_funnel_rows"] = len(events)
    return sorted(events, key=lambda e: (e.uid, e.time, e.session, e.action, e.device)), qa


def interval_text(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def audit(
    events: Iterable[Event],
    cohort_start: datetime,
    cohort_end: datetime,
    observation_end: datetime,
    horizon_hours: int = 24,
) -> dict:
    """Anchor one pseudonymous user at first view in [cohort_start, cohort_end).

    Count only mature anchors and strictly later, same-session stages within
    [anchor, anchor + horizon). Input must contain fully observed data through
    observation_end (exclusive); this cannot be inferred from event activity.
    """
    if any(d.utcoffset() is None for d in (cohort_start, cohort_end, observation_end)):
        raise ValueError("All interval endpoints must be timezone-aware.")
    cohort_start, cohort_end, observation_end = (
        d.astimezone(timezone.utc) for d in (cohort_start, cohort_end, observation_end)
    )
    if not cohort_start < cohort_end <= observation_end:
        raise ValueError("Require cohort_start < cohort_end <= observation_end.")
    if type(horizon_hours) is not int or not 1 <= horizon_hours <= 720:
        raise ValueError("Horizon must be an integer from 1 to 720 hours.")
    horizon = timedelta(hours=horizon_hours)
    per_user: dict[str, list[Event]] = defaultdict(list)
    qa = dict(
        rows_at_or_after_observation_end=0,
        users_without_enrolled_view=0,
        ambiguous_first_view_users=0,
        immature_first_view_users=0,
        mature_users=0,
        later_other_session_events=0,
        progression_events_tied_with_anchor=0,
        mature_users_with_later_other_session_event=0,
    )
    for event in set(events):
        if event.time >= observation_end:
            qa["rows_at_or_after_observation_end"] += 1
            continue
        per_user[event.uid].append(event)
    counts = {d: dict.fromkeys(STAGES, 0) for d in DEVICES}
    presence = {d: dict.fromkeys(STAGES, 0) for d in DEVICES}
    for rows in per_user.values():
        rows.sort(key=lambda e: (e.time, e.session, e.action, e.device))
        anchors = [e for e in rows if e.action == "view_item" and cohort_start <= e.time < cohort_end]
        if not anchors:
            qa["users_without_enrolled_view"] += 1
            continue
        anchor = anchors[0]
        ties = {(e.session, e.device) for e in anchors if e.time == anchor.time}
        if len(ties) > 1:
            qa["ambiguous_first_view_users"] += 1
            continue
        deadline = anchor.time + horizon
        if deadline > observation_end:
            qa["immature_first_view_users"] += 1
            continue

        qa["mature_users"] += 1
        device = anchor.device
        counts[device]["visitors"] += 1
        presence[device]["visitors"] += 1
        progression = [
            e for e in rows if e.action != "view_item" and anchor.time <= e.time < deadline
        ]
        other = [e for e in progression if e.session != anchor.session and e.time > anchor.time]
        qa["later_other_session_events"] += len(other)
        qa["mature_users_with_later_other_session_event"] += bool(other)
        qa["progression_events_tied_with_anchor"] += sum(
            e.time == anchor.time and e.session == anchor.session for e in progression
        )
        same = [
            e for e in progression if e.session == anchor.session and e.time > anchor.time
        ]
        # Presence flags can violate funnel order; use solely as QA diagnostics.
        for action, stage in zip(ACTIONS[1:], STAGES[1:]):
            if any(e.action == action for e in same):
                presence[device][stage] += 1
        previous = anchor.time
        for action, stage in zip(ACTIONS[1:], STAGES[1:]):
            match = next((e for e in same if e.action == action and e.time > previous), None)
            if match is None:
                break
            counts[device][stage] += 1
            previous = match.time
    all_counts = {s: sum(counts[d][s] for d in DEVICES) for s in STAGES}
    all_presence = {s: sum(presence[d][s] for d in DEVICES) for s in STAGES}
    return {
        "method": "First enrolled product view; distinct mature users; strict same-session sequence.",
        "cohort_start_inclusive": interval_text(cohort_start),
        "cohort_end_exclusive": interval_text(cohort_end),
        "observation_end_exclusive": interval_text(observation_end),
        "horizon_hours": horizon_hours,
        "counts": counts,
        "same_session_presence_only": presence,
        "presence_not_ordered": {d: {s: presence[d][s]-counts[d][s] for s in STAGES} for d in DEVICES},
        "total_ordered": all_counts,
        "cartscope_import_ready": all_counts["visitors"] > 0,
        "total_presence_only": all_presence,
        "qa": qa,
    }


def write_cartscope_csv(report: dict, stream: TextIO) -> None:
    writer = csv.DictWriter(stream, fieldnames=("device", *STAGES), lineterminator="\n")
    writer.writeheader()
    for device in DEVICES:
        row = report["counts"][device]
        if row["visitors"]:
            writer.writerow(dict(device=device, **row))


def write_report_html(report: dict, stream: TextIO, synthetic: bool = False) -> None:
    esc = lambda v: html.escape(str(v), quote=True)
    total = report["total_ordered"]
    qa = report["qa"]

    def rate(n: int, d: int) -> str:
        return f"{100 * n / d:.1f}%" if d else "—"

    total_cards = "".join(
        f"<article><span>{esc(stage.title())}</span><strong>{total[stage]:,}</strong></article>"
        for stage in STAGES
    )
    rows = "".join(
        "<tr>" + "".join(f"<td>{esc(v)}</td>" for v in (
            device, *(report["counts"][device][s] for s in STAGES),
            rate(report["counts"][device]["checkouts"], report["counts"][device]["carts"]),
        )) + "</tr>"
        for device in DEVICES if report["counts"][device]["visitors"]
    )
    comparison = "".join(
        f"<tr><td>{esc(stage.title())}</td><td>{report['total_presence_only'][stage]:,}</td>"
        f"<td>{total[stage]:,}</td><td>{report['total_presence_only'][stage]-total[stage]:,}</td></tr>"
        for stage in STAGES
    )
    names = {
        "ambiguous_first_view_users": "Ambiguous first-view users excluded",
        "immature_first_view_users": "Immature first-view users excluded",
        "later_other_session_events": "Later progression events in other sessions",
        "progression_events_tied_with_anchor": "Progression events tied with anchor",
        "duplicate_rows": "Duplicate normalized funnel rows",
        "missing_identity_rows": "Rows missing user or session",
        "rows_at_or_after_observation_end": "Rows outside observation end",
        "unrelated_rows": "Non-funnel rows skipped",
        "users_without_enrolled_view": "Users without eligible product view",
    }
    metrics = "".join(
        f"<li><span>{esc(label)}</span><b>{qa.get(key, 0):,}</b></li>"
        for key, label in names.items()
    )
    title = "Synthetic QA fixture · no live data" if synthetic else "Local event export · no data uploaded"
    stream.write(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Cartscope · Ordered funnel quality audit</title><style>
:root{{--ink:#172a2a;--mut:#526965;--green:#086958;--pale:#eff5f1;--line:#dce5e0}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--pale);color:var(--ink);font:15px/1.6 system-ui,sans-serif}}
main{{max-width:1040px;margin:auto;padding:36px 24px}}h1,h2,p{{margin:0}}h1{{font-size:clamp(24px,4vw,39px);line-height:1.2;letter-spacing:-1.4px}}h2{{font-size:19px;letter-spacing:-.25px}}
.hero{{padding:28px 30px;background:#123e39;color:white;border-radius:18px;margin:15px 0 18px}}
.hero p{{color:#cce7dd;margin-top:9px}}.label{{font-size:11px;text-transform:uppercase;letter-spacing:1.5px;font-weight:700}}
.grid{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:13px;margin:0 0 18px}}article,section{{background:white;border:1px solid var(--line);border-radius:14px;padding:20px}}
article span{{color:var(--mut);font-weight:600;font-size:13px}}article strong{{display:block;font-size:34px;letter-spacing:-1px;color:var(--green)}}
section{{margin:15px 0}}section p{{margin:8px 0;color:var(--mut)}}.table{{overflow:auto}}.table:focus-visible{{outline:3px solid var(--green);outline-offset:2px}}table{{border-collapse:collapse;width:100%;font-size:14px;min-width:420px}}th,td{{text-align:left;border-bottom:1px solid var(--line);padding:11px 8px}}th{{font-size:12px;color:var(--mut);background:#f4f7f5}}
li{{display:flex;justify-content:space-between;border-bottom:1px solid var(--line);padding:8px;gap:15px}}ul{{list-style:none;padding:0;margin:10px 0}}
.note{{border-left:4px solid var(--green);padding:9px 12px;background:#e7f4ed;color:#315a50}}footer{{font-size:12px;color:var(--mut);margin:18px 0}}
@media(max-width:640px){{main{{padding:18px 12px}}.hero{{padding:20px}}.grid{{grid-template-columns:1fr 1fr}}section{{padding:15px}}table{{min-width:420px}}}}
@media print{{body{{background:#fff}}main{{padding:0}}.table{{overflow:visible}}section{{break-inside:avoid}}}}
</style></head><body><main><div class="label">Cartscope · Instrumentation QA</div>
<div class="hero"><div class="label">{esc(title)}</div><h1>Does your funnel follow the customer journey?</h1><p>Measure mature, strictly ordered journeys before interpreting checkout friction.</p></div>
<div class="grid">{total_cards}</div>
<section><h2>Ordered, distinct-user cohort</h2><p>{esc(report['cohort_start_inclusive'])} to {esc(report['cohort_end_exclusive'])} (end exclusive). Fully observed through {esc(report['observation_end_exclusive'])}; {report['horizon_hours']} hour horizon.</p>
<div class="table" tabindex="0" role="region" aria-label="Ordered funnel by device"><table><thead><tr><th>Device</th><th>Visitors</th><th>Carts</th><th>Checkouts</th><th>Purchases</th><th>Cart → checkout</th></tr></thead><tbody>{rows or '<tr><td colspan="6">No mature eligible users. The header-only CSV is not importable into Cartscope.</td></tr>'}</tbody></table></div>
<p class="note">One first-view device per pseudonymous user. Strictly later events in the same user/session only. No product-item identity matching.</p></section>
<section><h2>Sequence integrity</h2><p>Unordered presence counts any qualifying same-session event after the anchor. Ordered counts require the preceding stage, at a strictly later timestamp. The difference is a tracking/sequence QA signal, not lost sales.</p>
<div class="table" tabindex="0" role="region" aria-label="Sequence integrity stage comparison"><table><thead><tr><th>Stage</th><th>Presence only</th><th>Strict ordered</th><th>Presence not ordered</th></tr></thead><tbody>{comparison}</tbody></table></div></section>
<section><h2>Diagnostics</h2><ul>{metrics}</ul><p>Exact duplicate normalized events are coalesced. Ambiguous first-view session/device ties and users whose full observation horizon is missing are excluded. Other-session progress is not credited.</p></section>
<footer>Local review tool. Exported aggregates suppress identifiers but not small cells; review disclosure controls before sharing. These measures do not prove causality, experiment uplift or production readiness. The 15,000-visitor simulated baseline is separate.</footer>
</main></body></html>""")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="Local event rows; no upload")
    parser.add_argument("--cohort-start", required=True, type=parse_utc)
    parser.add_argument("--cohort-end", required=True, type=parse_utc)
    parser.add_argument("--observation-end", required=True, type=parse_utc,
                        help="Exclusive verified source-coverage endpoint; not max event timestamp")
    parser.add_argument("--horizon-hours", type=int, default=24)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--synthetic", action="store_true", help="Label report as synthetic fixture")
    args = parser.parse_args(argv)
    try:
        with args.csv.open("r", encoding="utf-8-sig", newline="") as file:
            events, ingest = load_events(file)
        report = audit(events, args.cohort_start, args.cohort_end, args.observation_end, args.horizon_hours)
        report["qa"] = {**ingest, **report["qa"]}
        report["synthetic_fixture"] = args.synthetic
        args.out.mkdir(parents=True, exist_ok=True)
        with (args.out / "cartscope_ordered.csv").open("w", encoding="utf-8", newline="") as file:
            write_cartscope_csv(report, file)
        (args.out / "funnel_qa.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        with (args.out / "funnel_qa.html").open("w", encoding="utf-8") as file:
            write_report_html(report, file, args.synthetic)
    except (OSError, ValueError) as exc:
        print(f"Audit could not complete: {exc}", file=sys.stderr)
        return 2
    print("Wrote ordered aggregate CSV, QA JSON and local HTML report.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
