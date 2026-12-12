"""Offline tests for R8 v2 plumbing (DOL map, shadow journal,
evaluator skeleton, held engine seam).

Dial-dependent sequence logic is held for the revised design
(Andy's provided-trade structure primary, 12 Dec 2026); these tests
cover only structure-agnostic plumbing.  No live feed, no demo-log
writes.  Run with:
    python -m unittest tests.test_r8v2_plumbing
"""

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from agents.dol_map import build_dol_map
from agents.r8v2_engine import evaluate_r8v2
from execution import shadow_journal
from execution.shadow_evaluator import ShadowEvaluator, read_hold_state

BRISBANE = ZoneInfo("Australia/Brisbane")
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=BRISBANE)  # Monday noon


def candle(start_brisbane, open_, high, low, close):
    return {
        "time": start_brisbane.astimezone(timezone.utc).isoformat(),
        "open": open_, "high": high, "low": low, "close": close,
        "bid_open": open_, "bid_high": high, "bid_low": low,
        "bid_close": close,
        "ask_open": open_ + 0.1, "ask_high": high + 0.1,
        "ask_low": low + 0.1, "ask_close": close + 0.1,
        "tick_volume": 100,
    }


def snapshot():
    # Daily: prior day PDH 112 / PDL 98, equilibrium 105.
    daily = []
    for i in range(10):
        day = datetime(2026, 12, 4 + i, 0, 0, tzinfo=BRISBANE)
        daily.append(candle(day, 104, 108, 100, 105))
    daily.append(candle(
        datetime(2026, 12, 13, 0, 0, tzinfo=BRISBANE), 104, 112, 98, 106))

    # 1H: swing high 115 (untapped), equal highs 114/114.05,
    # bullish FVG left near the end, price now ~105.
    one_hour = []
    base = NOW - timedelta(hours=40)
    pattern = [
        (104, 106, 103, 105), (105, 108, 104, 107), (107, 115, 106, 108),
        (108, 110, 105, 106), (106, 109, 104, 105), (105, 114, 104, 106),
        (106, 108, 103, 104), (104, 107, 102, 103), (103, 114.05, 102, 105),
        (105, 107, 103, 104), (104, 106, 102, 103), (103, 105, 101, 102),
        (102, 104, 100, 103), (103, 106, 102.5, 105.5),
        (105.5, 107, 104.8, 106),  # bullish FVG 104.0-104.8 (c1 high 104)
        (106, 106.5, 105.2, 105.4),
    ]
    for i, (o, h, l, c) in enumerate(pattern):
        one_hour.append(candle(base + timedelta(hours=i), o, h, l, c))
    # Pad older 1H candles so ATR/swing lookbacks are sane.
    pad = [candle(base - timedelta(hours=30 - i), 104, 105, 103, 104)
           for i in range(30)]
    one_hour = pad + one_hour

    four_hour = [
        candle(NOW - timedelta(hours=4 * (20 - i)), 104, 107, 102, 105)
        for i in range(20)
    ]

    # 5M Asia session today: low 100, high 110, now 105.
    five_min = []
    start = datetime(2026, 12, 14, 9, 0, tzinfo=BRISBANE)
    for i in range(36):
        t = start + timedelta(minutes=5 * i)
        if i == 6:
            five_min.append(candle(t, 102, 103, 100, 102))
        elif i == 24:
            five_min.append(candle(t, 108, 110, 107, 109))
        else:
            five_min.append(candle(t, 104, 106, 103, 105))
    fifteen = [
        candle(start + timedelta(minutes=15 * i), 104, 107, 102, 105)
        for i in range(12)
    ]
    return {
        "market": "US100", "symbol": "US100",
        "timestamp_utc": NOW.astimezone(timezone.utc).isoformat(),
        "current_price": {"bid": 105.0, "ask": 105.1, "spread": 0.1},
        "Daily": daily, "4H": four_hour, "1H": one_hour,
        "M15": fifteen, "15M": fifteen, "5M": five_min,
    }


class DolMapTests(unittest.TestCase):
    def setUp(self):
        self.dol = build_dol_map(snapshot(), now=NOW)
        self.labels = [lv["label"] for lv in self.dol["levels"]]

    def test_session_and_prev_day_levels(self):
        self.assertIn("ASIA HIGH (SO FAR)", self.labels)
        self.assertIn("ASIA LOW (SO FAR)", self.labels)
        self.assertIn("PDH", self.labels)
        self.assertIn("PDL", self.labels)
        self.assertIn("PD EQ", self.labels)
        asia_high = next(lv for lv in self.dol["levels"]
                         if lv["label"] == "ASIA HIGH (SO FAR)")
        self.assertEqual(asia_high["price"], 110)
        self.assertEqual(asia_high["priority"], 1)

    def test_nearest_dol_candidates(self):
        # Priority 1 first: Asia High 110 above, Asia Low 100 below
        # (PDH 112 / PDL 98 are farther priority-1 levels).
        self.assertEqual(self.dol["nearest_above"]["price"], 110)
        self.assertEqual(self.dol["nearest_below"]["price"], 100)

    def test_swing_and_eq_and_htf_fvg_marked(self):
        kinds = {lv["kind"] for lv in self.dol["levels"]}
        self.assertIn("SWING", kinds)
        self.assertIn("HTF_FVG", kinds)
        # EQH may or may not form depending on tolerance; if present
        # it must be priority 2 and untapped.
        for lv in self.dol["levels"]:
            if lv["kind"] == "EQ":
                self.assertEqual(lv["priority"], 2)
                self.assertTrue(lv["untapped"])

    def test_no_lookahead_future_candle_ignored(self):
        snap = snapshot()
        snap["5M"].append(candle(
            NOW + timedelta(minutes=30), 105, 130, 90, 120))
        dol = build_dol_map(snap, now=NOW)
        asia_high = next(lv for lv in dol["levels"]
                         if lv["label"] == "ASIA HIGH (SO FAR)")
        self.assertEqual(asia_high["price"], 110)

    def test_engine_no_setup_emits_no_plan(self):
        # v2.1 engine is built; this plumbing snapshot has no
        # completed sequence, so no shadow plan may be emitted.
        result = evaluate_r8v2(snapshot(), context={"now": NOW})
        self.assertIn(result["state"], ("WAITING", "AUDIT_ONLY", "NO_DATA"))
        self.assertIsNone(result["trade_plan"])


class ShadowJournalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = Path(self.tmp.name) / "shadow.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def _signal(self):
        return {
            "variant": "UNSET", "tower": "nasdaq", "direction": "LONG",
            "trigger_time": "2026-12-14T02:00:00+00:00",
            "opened_at": "2026-12-14T02:00:00+00:00",
            "entry": 105.0, "stop": 100.0, "target": 110.0,
            "dol_label": "ASIA HIGH", "dol_price": 112.0,
            "labels": ["SECOND_SWEEP", "ASIA_RANGE"],
        }

    def test_signal_dedupe_and_stop_width(self):
        record, created = shadow_journal.log_signal(self._signal(), self.log)
        self.assertTrue(created)
        self.assertEqual(record["stop_width_points"], 5.0)
        _again, created_again = shadow_journal.log_signal(
            self._signal(), self.log)
        self.assertFalse(created_again)
        self.assertEqual(len(shadow_journal.open_signals(self.log)), 1)

    def test_outcome_would_have_reached_dol_past_target(self):
        signal, _ = shadow_journal.log_signal(self._signal(), self.log)
        start = datetime(2026, 12, 14, 12, 5, tzinfo=BRISBANE)
        candles = [
            candle(start, 105, 108, 104, 107),
            candle(start + timedelta(minutes=5), 107, 111, 106, 110.5),
            candle(start + timedelta(minutes=10), 110.5, 112.5, 109, 112),
        ]
        outcome = shadow_journal.evaluate_shadow_outcome(signal, candles)
        self.assertEqual(outcome["close_reason"], "TARGET_HIT")
        self.assertAlmostEqual(outcome["outcome_r"], 0.95)
        self.assertTrue(outcome["would_have_reached_dol"])
        self.assertAlmostEqual(outcome["dol_distance_r"], 1.4)
        shadow_journal.log_outcome(outcome, self.log)
        summary = shadow_journal.summarise(self.log)
        bucket = summary["variants"]["UNSET"]
        self.assertEqual(bucket["closed"], 1)
        self.assertEqual(bucket["reached_dol_rate"], 1.0)
        self.assertIn("SECOND_SWEEP", bucket["labels"])
        self.assertEqual(summary["open"], 0)

    def test_outcome_stop_first_and_unresolved(self):
        signal = self._signal()
        start = datetime(2026, 12, 14, 12, 5, tzinfo=BRISBANE)
        both = [candle(start, 105, 113, 99, 106)]  # touches both
        outcome = shadow_journal.evaluate_shadow_outcome(signal, both)
        self.assertEqual(outcome["close_reason"], "STOP_HIT")
        self.assertFalse(outcome["would_have_reached_dol"])
        quiet = [candle(start, 105, 106, 104, 105)]
        self.assertIsNone(
            shadow_journal.evaluate_shadow_outcome(signal, quiet))


class EvaluatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.log = root / "shadow.jsonl"
        self.state = root / "watch.json"
        self.city = root / "city_state.json"
        self.state.write_text(json.dumps(
            {"city_on": False, "city_hold": True, "shadow_on": True}))
        self.city.write_text(json.dumps({"city_on": True}))

    def tearDown(self):
        self.tmp.cleanup()

    def _evaluator(self, **kwargs):
        kwargs.setdefault("log_path", self.log)
        kwargs.setdefault("state_file", self.state)
        kwargs.setdefault("city_state_file", self.city)
        kwargs.setdefault("now_fn", lambda: NOW)
        kwargs.setdefault("sleep", lambda _s: None)
        kwargs.setdefault("news_events_fn", lambda _now: [])
        return ShadowEvaluator(**kwargs)

    def test_shadow_gate_blocks_by_default(self):
        # shadow_on missing/false blocks even though it is distinct
        # from city_on/city_hold; Mordor state is irrelevant.
        self.state.write_text(json.dumps(
            {"city_on": True, "city_hold": False}))
        held, _reason = read_hold_state(self.state, self.city)
        self.assertTrue(held)
        evaluator = self._evaluator(
            fetchers={"nasdaq": lambda: snapshot()})
        self.assertEqual(evaluator.poll_once()["status"], "SHADOW_OFF")
        self.assertFalse(self.log.exists())

    def test_missing_state_fails_closed(self):
        held, _ = read_hold_state(
            Path(self.tmp.name) / "nope.json", self.city)
        self.assertTrue(held)

    def test_poll_logs_signal_once(self):
        plan = {
            "direction": "LONG", "entry": 105.0, "stop": 100.0,
            "target": 110.0,
            "trigger_time": "2026-12-14T02:00:00+00:00",
            "opened_at": "2026-12-14T02:00:00+00:00",
        }

        def engine(_snap, _ctx, _cfg):
            return {
                "state": "TRIGGERED", "direction": "LONG",
                "trade_plan": plan, "labels": ["ASIA_RANGE"],
                "dol": {"label": "ASIA HIGH", "price": 112.0},
                "origin": {"label": "ASIA LOW"},
                "invalid_reason": None,
            }

        evaluator = self._evaluator(
            fetchers={"nasdaq": lambda: snapshot()}, engine=engine)
        first = evaluator.poll_once()
        second = evaluator.poll_once()
        self.assertEqual(first["signals"], 1)
        self.assertEqual(second["signals"], 0)  # deduped
        records = shadow_journal.read_records(self.log)
        signals = [r for r in records if r["record_type"] == "signal"]
        self.assertEqual(len(signals), 1)
        self.assertEqual(signals[0]["dol_price"], 112.0)

    def test_feed_failure_backs_off(self):
        def boom():
            raise RuntimeError("504")

        evaluator = self._evaluator(fetchers={"nasdaq": boom})
        status = evaluator.poll_once()
        self.assertEqual(status["status"], "FEED_FAILURE")
        self.assertEqual(status["backoff_seconds"], 30)
        status = evaluator.poll_once()
        self.assertEqual(status["backoff_seconds"], 60)

    def test_out_of_session_idles(self):
        saturday = datetime(2026, 12, 12, 12, 0, tzinfo=BRISBANE)
        evaluator = self._evaluator(
            fetchers={"nasdaq": lambda: snapshot()},
            now_fn=lambda: saturday)
        self.assertEqual(
            evaluator.poll_once()["status"], "OUT_OF_SESSION")


if __name__ == "__main__":
    unittest.main()
