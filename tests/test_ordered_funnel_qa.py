"""Tests exercise the public CSV adapter and actual audit implementation."""
from __future__ import annotations

import csv
import io
import json
import random
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from qa.ordered_funnel import (
    Event, FIELDS, audit, load_events, main, parse_utc, write_cartscope_csv, write_report_html,
)


ROOT = Path(__file__).resolve().parents[1]
START = parse_utc("2026-01-01T00:00:00Z")
END = parse_utc("2026-01-03T00:00:00Z")


def event(uid, minute, action, session="s1", device="Mobile"):
    return Event(uid, session, START + timedelta(minutes=minute), action, device)


class OrderedFunnelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (ROOT / "qa/synthetic_events.csv").open(newline="", encoding="utf-8") as f:
            cls.events, cls.ingest = load_events(f)

    def run_audit(self, events, hours=24, end=END):
        return audit(events, START, END, end, hours)

    def test_adversarial_fixture_exact_counts(self):
        result = self.run_audit(self.events)
        self.assertEqual(result["total_ordered"], dict(visitors=9, carts=5, checkouts=4, purchases=2))
        self.assertEqual(result["total_presence_only"], dict(visitors=9, carts=5, checkouts=5, purchases=4))
        self.assertEqual(result["counts"]["Desktop"], dict(visitors=3, carts=1, checkouts=1, purchases=1))
        self.assertEqual(result["counts"]["Mobile"], dict(visitors=3, carts=2, checkouts=1, purchases=1))
        self.assertEqual(result["qa"]["immature_first_view_users"], 1)
        self.assertEqual(result["qa"]["ambiguous_first_view_users"], 1)
        self.assertEqual(result["qa"]["later_other_session_events"], 6)
        self.assertEqual(result["qa"]["progression_events_tied_with_anchor"], 1)
        self.assertEqual(result["qa"]["rows_at_or_after_observation_end"], 1)
        self.assertEqual(self.ingest, dict(input_rows=44, duplicate_rows=1, missing_identity_rows=2,
                                           unrelated_rows=1, unique_funnel_rows=40))

    def test_reversed_input_and_duplicate_events_do_not_change_counts(self):
        expected = self.run_audit(self.events)
        events = list(self.events) + [self.events[0]]
        random.Random(38).shuffle(events)
        self.assertEqual(self.run_audit(events), expected)

    def test_cross_session_not_credited_even_for_same_user(self):
        result = self.run_audit([event("a", 0, "view_item"), event("a", 1, "add_to_cart", "s2"),
                                 event("a", 2, "begin_checkout", "s2"), event("a", 3, "purchase", "s2")])
        self.assertEqual(result["total_ordered"], dict(visitors=1, carts=0, checkouts=0, purchases=0))
        self.assertEqual(result["qa"]["later_other_session_events"], 3)

    def test_same_session_id_for_different_users_is_not_joined(self):
        result = self.run_audit([event("a", 0, "view_item"), event("b", 1, "add_to_cart"),
                                 event("b", 2, "begin_checkout"), event("b", 3, "purchase")])
        self.assertEqual(result["total_ordered"], dict(visitors=1, carts=0, checkouts=0, purchases=0))

    def test_later_view_does_not_change_anchor_session_or_device(self):
        result = self.run_audit([event("a", 0, "view_item"), event("a", 1, "view_item", "s2", "Desktop"),
                                 event("a", 2, "add_to_cart", "s2", "Desktop")])
        self.assertEqual(result["counts"]["Mobile"]["visitors"], 1)
        self.assertEqual(result["counts"]["Desktop"]["visitors"], 0)
        self.assertEqual(result["total_ordered"]["carts"], 0)

    def test_out_of_order_purchase_stops_at_checkout(self):
        result = self.run_audit([event("a", 0, "view_item"), event("a", 1, "add_to_cart"),
                                 event("a", 2, "purchase"), event("a", 3, "begin_checkout")])
        self.assertEqual(result["total_ordered"]["purchases"], 0)
        self.assertEqual(result["total_presence_only"]["purchases"], 1)

    def test_equal_timestamp_rejected_but_later_event_can_complete_stage(self):
        before = [event("a", 0, "view_item"), event("a", 1, "add_to_cart"),
                  event("a", 1, "begin_checkout")]
        self.assertEqual(self.run_audit(before)["total_ordered"]["checkouts"], 0)
        after = before + [event("a", 2, "begin_checkout"), event("a", 3, "purchase")]
        self.assertEqual(self.run_audit(after)["total_ordered"]["purchases"], 1)

    def test_exact_horizon_end_excludes_event(self):
        r = self.run_audit([event("a", 0, "view_item"), event("a", 60, "add_to_cart")], hours=1)
        self.assertEqual(r["total_ordered"]["carts"], 0)

    def test_maturity_boundary_inclusive_observation_end_exclusive(self):
        mature = event("a", 24 * 60, "view_item")
        immature = event("b", 24 * 60 + 1, "view_item")
        r = self.run_audit([mature, immature, event("c", 48 * 60, "view_item")])
        self.assertEqual(r["total_ordered"]["visitors"], 1)
        self.assertEqual(r["qa"]["immature_first_view_users"], 1)
        self.assertEqual(r["qa"]["rows_at_or_after_observation_end"], 1)

    def test_explicit_observation_coverage_can_admit_earlier_immature_user(self):
        r = self.run_audit([event("b", 24 * 60 + 1, "view_item")], end=END+timedelta(days=1))
        self.assertEqual(r["total_ordered"]["visitors"], 1)
        self.assertEqual(r["qa"]["immature_first_view_users"], 0)

    def test_ambiguous_first_view_excluded(self):
        r = self.run_audit([event("a", 0, "view_item"), event("a", 0, "view_item", "s2"),
                            event("b", 0, "view_item"), event("b", 0, "view_item", device="Desktop")])
        self.assertEqual(r["qa"]["ambiguous_first_view_users"], 2)
        self.assertEqual(r["total_ordered"]["visitors"], 0)

    def test_cohort_boundary_is_half_open_and_first_enrolled_view_not_lifetime(self):
        events = [event("a", -1, "view_item"), event("a", 0, "view_item", "s2", "Desktop"),
                  event("b", 48 * 60, "view_item")]
        r = self.run_audit(events, end=END+timedelta(days=1))
        self.assertEqual(r["total_ordered"]["visitors"], 1)
        self.assertEqual(r["counts"]["Desktop"]["visitors"], 1)

    def test_earlier_wrong_stage_does_not_block_a_later_valid_chain(self):
        r = self.run_audit([event("a", -1, "purchase"), event("a", 0, "view_item"),
                            event("a", 1, "begin_checkout"), event("a", 2, "add_to_cart"),
                            event("a", 3, "begin_checkout"), event("a", 4, "purchase")])
        self.assertEqual(r["total_ordered"]["purchases"], 1)

    def test_header_and_datetime_input_validation(self):
        with self.assertRaises(ValueError):
            load_events(io.StringIO("wrong,header\n1,2\n"))
        with self.assertRaises(ValueError):
            load_events(io.StringIO(",".join(FIELDS) + "\na,s1,2026-01-01T00:00:00,view_item,Mobile\n"))
        with self.assertRaises(ValueError):
            load_events(io.StringIO(",".join(FIELDS) + "\na,bad\n"))
        self.assertEqual(parse_utc("2026-01-01T05:30:00+05:30"), START)

    def test_invalid_interval_and_horizon_rejected(self):
        with self.assertRaises(ValueError):
            audit([], END, START, END)
        with self.assertRaises(ValueError):
            audit([], START, END, START)
        for h in (0, 721, 1.5, True):
            with self.assertRaises(ValueError):
                self.run_audit([], h)

    def test_output_is_an_aggregate_with_monotonic_stages(self):
        report = self.run_audit(self.events)
        out = io.StringIO()
        write_cartscope_csv(report, out)
        rows = list(csv.DictReader(io.StringIO(out.getvalue())))
        self.assertEqual(rows[0].keys(), {"device", "visitors", "carts", "checkouts", "purchases"})
        self.assertTrue(report["cartscope_import_ready"])
        for row in rows:
            stages = [int(row[s]) for s in ("visitors", "carts", "checkouts", "purchases")]
            self.assertEqual(stages, sorted(stages, reverse=True))
        self.assertNotIn("fixture-", out.getvalue())
        self.assertNotIn("fixture-", json.dumps(report))
        html_report = io.StringIO()
        write_report_html(report, html_report, synthetic=True)
        self.assertNotIn("fixture-", html_report.getvalue())
        self.assertIn("no live data", html_report.getvalue())

    def test_empty_mature_cohort_has_header_and_clear_report(self):
        report = self.run_audit([event("a", 47 * 60, "view_item")])
        out = io.StringIO()
        write_cartscope_csv(report, out)
        self.assertEqual(len(out.getvalue().splitlines()), 1)
        self.assertFalse(report["cartscope_import_ready"])
        html_report = io.StringIO()
        write_report_html(report, html_report)
        self.assertIn("No mature eligible users", html_report.getvalue())

    def test_cli_writes_only_aggregate_outputs(self):
        with tempfile.TemporaryDirectory() as temp:
            code = main([str(ROOT/"qa/synthetic_events.csv"), "--cohort-start", START.isoformat(),
                         "--cohort-end", END.isoformat(), "--observation-end", END.isoformat(),
                         "--synthetic", "--out", temp])
            self.assertEqual(code, 0)
            self.assertEqual({p.name for p in Path(temp).iterdir()},
                             {"cartscope_ordered.csv", "funnel_qa.json", "funnel_qa.html"})
            for f in Path(temp).iterdir():
                self.assertNotIn("fixture-", f.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
