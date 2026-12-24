"""Shadow summary publish mechanism (dashboard bridge).

Run with: python -m unittest tests.test_shadow_summary
"""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from execution import shadow_journal
from execution.shadow_summary import (
    SummaryPublisher, build_summary, publish_summary,
)

NOW = datetime(2026, 12, 14, 0, 0, tzinfo=timezone.utc)


def _seed(log):
    shadow_journal.log_signal({
        "signal_id": "s1", "variant": "V2.1-A", "direction": "LONG",
        "entry": 100.0, "stop": 90.0, "target": 130.0,
        "planned_rr": 3.0, "labels": ["SECOND_SWEEP"],
        "origin_label": "Asia Low", "dol_label": "Asia High",
        "dol_price": 130.0, "trigger_time": NOW.isoformat(),
    }, log, now=NOW)
    shadow_journal.log_outcome({
        "signal_id": "s1", "variant": "V2.1-A", "direction": "LONG",
        "outcome_r": 3.0, "would_have_reached_dol": True,
        "closed_at": NOW.isoformat(),
    }, log, now=NOW)
    shadow_journal.log_invalidation({
        "variant": "V2.1-A", "reason": "NO_1H_FVG_ZONE",
    }, log, now=NOW)


class ShadowSummaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = Path(self.tmp.name) / "shadow.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def test_build_summary_shape(self):
        _seed(self.log)
        summary = build_summary(self.log, last_poll_at=NOW.isoformat(),
                                poll_status="OK", now=NOW)
        self.assertEqual(summary["counts"], {
            "signals": 1, "outcomes": 1, "near_miss": 1, "open": 0})
        self.assertEqual(summary["variants"]["V2.1-A"]["wins"], 1)
        self.assertEqual(summary["variants"]["V2.1-A"]["win_rate"], 1.0)
        self.assertEqual(summary["variants"]["V2.1-B"]["signals"], 0)
        self.assertEqual(summary["near_miss_counts"],
                         {"NO_1H_FVG_ZONE": 1})
        self.assertEqual(summary["recent_signals"][0]["labels"],
                         ["SECOND_SWEEP"])
        json.dumps(summary)

    def test_build_summary_recent_sweeps_deduped(self):
        for variant in ("V2.1-A", "V2.1-B", "V2.1-B2"):
            shadow_journal.log_invalidation({
                "variant": variant, "reason": "SWEEP_FLAGGED",
                "direction": "SHORT", "origin_label": "ASIA HIGH",
                "origin_price": 26127.5,
                "trigger_time": NOW.isoformat(),
                "sweep_time": NOW.isoformat(),
            }, self.log, now=NOW)
        summary = build_summary(self.log, now=NOW)
        self.assertEqual(len(summary["recent_sweeps"]), 1)
        self.assertEqual(
            summary["recent_sweeps"][0]["origin_label"], "ASIA HIGH")
        self.assertEqual(
            summary["recent_sweeps"][0]["direction"], "SHORT")

    def test_build_summary_empty_journal(self):
        summary = build_summary(Path(self.tmp.name) / "missing.jsonl",
                                now=NOW)
        self.assertEqual(summary["counts"]["signals"], 0)
        self.assertEqual(set(summary["variants"]), {"V2.1-A", "V2.1-B", "V2.1-B2", "V2.1-C", "V2.1-D", "V2.1-E", "V2.1-F", "V2.1-G"})

    def test_publisher_publishes_every_poll(self):
        _seed(self.log)
        calls = []
        pub = SummaryPublisher(
            log_path=self.log,
            publish_fn=lambda s: calls.append(s) or (True, "ok"))
        self.assertTrue(pub.maybe_publish(now=NOW)[0])
        # v8 audit: price/bias/pending must not sit stale
        # when flat, so every poll publishes.
        self.assertTrue(
            pub.maybe_publish(now=NOW + timedelta(minutes=5))[0])
        self.assertTrue(
            pub.maybe_publish(now=NOW + timedelta(minutes=16))[0])
        shadow_journal.log_invalidation(
            {"variant": "V2.1-B", "reason": "ZONE_FAILED"}, self.log, now=NOW)
        self.assertTrue(
            pub.maybe_publish(now=NOW + timedelta(minutes=17))[0])
        self.assertEqual(len(calls), 4)

    def test_corrected_outcome_in_dashboard_stats(self):
        _seed(self.log)
        shadow_journal.append_record({
            "record_type": "outcome_correction",
            "signal_id": "s1", "variant": "V2.1-A",
            "corrected_outcome_r": -1.05,
            "corrected_exit_price": 90.0,
            "corrected_closed_at": NOW.isoformat(),
        }, self.log)
        summary = build_summary(self.log, now=NOW)
        st = summary["dashboard"]["variant_stats"]["V2.1-A"]
        self.assertEqual(st["closed"], 1)
        self.assertEqual(st["losses"], 1)
        self.assertEqual(st["total_r"], -1.05)
        self.assertEqual(
            summary["dashboard"]["equity_curves_aud"]["V2.1-A"][-1][1],
            49475.0)

    def test_publish_summary_put_with_sha(self):
        calls = []

        def runner(method, path, body=None):
            calls.append((method, path, body))
            if method == "get":
                return {"sha": "abc", "content": ""}
            return {"content": {"sha": "def"}}

        ok, _ = publish_summary({"counts": {}}, helper_runner=runner)
        self.assertTrue(ok)
        self.assertEqual(calls[1][0], "put")
        self.assertEqual(calls[1][2]["sha"], "abc")
        self.assertIn("shadow_summary", calls[1][1])


if __name__ == "__main__":
    unittest.main()


class LiveTickTests(unittest.TestCase):
    def test_build_live_tick_open_and_last_closed(self):
        from execution.shadow_summary import build_live_tick
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "shadow.jsonl"
            rows = [
                {"record_type": "signal", "signal_id": "SH-1",
                 "variant": "V2.1-A", "direction": "SHORT",
                 "entry": 26503.4, "stop": 26564.9,
                 "target": 26225.8, "planned_rr": 4.51,
                 "origin_label": "ASIA HIGH",
                 "trigger_time": "2026-12-17T03:03:00+00:00"},
                {"record_type": "signal", "signal_id": "SH-0",
                 "variant": "V2.1-B2", "direction": "LONG",
                 "entry": 26000.0, "stop": 25950.0,
                 "target": 26100.0},
                {"record_type": "outcome", "signal_id": "SH-0",
                 "outcome_r": -1.05,
                 "closed_at": "2026-12-17T00:20:00+00:00"},
            ]
            log.write_text("\n".join(json.dumps(r) for r in rows))
            tick = build_live_tick(
                log, live_price={"bid": 26480.0},
                now=datetime(2026, 12, 17, tzinfo=timezone.utc))
            self.assertEqual(len(tick["open_signals"]), 1)
            self.assertEqual(
                tick["open_signals"][0]["signal_id"], "SH-1")
            self.assertEqual(tick["live_price"]["bid"], 26480.0)
            self.assertEqual(
                tick["last_closed_signal"]["outcome_r"], -1.05)

    def test_live_tick_carries_clean_price_history(self):
        from execution.shadow_summary import build_live_tick
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "shadow.jsonl"
            log.write_text("")
            history = [[300, 27200.123], [60, 27190.0],
                        ["bad", 1], [120, None], [180, 27195.5]]
            tick = build_live_tick(log, price_history=history)
            self.assertEqual(
                tick["price_history"],
                [[60, 27190.0], [180, 27195.5], [300, 27200.12]])
            self.assertEqual(
                build_live_tick(log)["price_history"], [])

    def test_summary_carries_live_price(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "shadow.jsonl"
            log.write_text("")
            summary = build_summary(
                log, live_price={"bid": 26480.0, "ask": 26482.0})
            self.assertEqual(summary["live_price"]["bid"], 26480.0)
