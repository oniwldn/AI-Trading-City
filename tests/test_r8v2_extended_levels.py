"""Extended levels + trend target/runner (Andy 18 Dec 2026)."""
import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from agents.dol_map import build_dol_map
from agents.r8v2_engine import select_trend_target
from execution import shadow_journal

BRISBANE = ZoneInfo("Australia/Brisbane")


def candle(start, o, h, l, c):
    return {"time": start.astimezone(timezone.utc).isoformat(),
            "open": o, "high": h, "low": l, "close": c,
            "bid_open": o, "bid_high": h, "bid_low": l, "bid_close": c,
            "ask_open": o, "ask_high": h, "ask_low": l, "ask_close": c,
            "tick_volume": 100}


class ExtendedMapTests(unittest.TestCase):
    def test_pm_pq_ath_round_in_map(self):
        daily = []
        # Oct/Nov 2026 daily, prior month Nov high 27000 low 25000
        day = datetime(2026, 7, 1, tzinfo=BRISBANE)
        while day < datetime(2026, 12, 18, tzinfo=BRISBANE):
            h = 27000 if day.month == 11 and day.day == 10 else 26200
            l = 25000 if day.month == 11 and day.day == 11 else 25800
            daily.append(candle(day, 26000, h, l, 26100))
            day += timedelta(days=1)
        snap = {"Daily": daily, "current_price": {"bid": 26400}}
        dol = build_dol_map(
            snap, now=datetime(2026, 12, 18, 12, tzinfo=BRISBANE))
        labels = {lv["label"] for lv in dol["levels"]}
        self.assertIn("PMH", labels)
        self.assertIn("PML", labels)
        self.assertIn("PQH", labels)
        self.assertIn("ATH", labels)
        self.assertIn("ROUND 26,500", labels)
        pmh = next(lv for lv in dol["levels"] if lv["label"] == "PMH")
        self.assertEqual(pmh["price"], 27000)


class TrendSelectorTests(unittest.TestCase):
    def test_furthest_clearing_within_caps(self):
        cands = [("ASIA HIGH", 1010), ("ROUND 1,050", 1050),
                 ("PMH", 1090), ("ATH", 1200)]
        # width 25: RR 0.4 / 2.0 / 3.6 / 8.0(cap) -> PMH
        chosen = select_trend_target(cands, 1000, 25, 1, 2.0, 4.0,
                                     500, 1.0)
        self.assertEqual(chosen, ("PMH", 1090))

    def test_adr_cap_and_none(self):
        cands = [("PMH", 1090)]
        self.assertIsNone(select_trend_target(
            cands, 1000, 25, 1, 2.0, 4.0, 50, 1.0))
        self.assertIsNone(select_trend_target(
            [("ASIA HIGH", 1010)], 1000, 25, 1, 2.0, 4.0, 500, 1.0))


class TrendRunnerTests(unittest.TestCase):
    def _signal(self, variant="V2.1-A"):
        return {
            "variant": variant, "direction": "LONG",
            "entry": 100.0, "stop": 90.0, "target": 130.0,
            "dol_label": "PMH", "dol_price": 130.0,
            "nearest_level": {"label": "ASIA HIGH", "price": 110.0},
            "opened_at": "2026-12-17T01:00:00+10:00",
            "trend_runner": {
                "enabled": True,
                "levels": [{"label": "ASIA HIGH", "price": 110.0},
                           {"label": "ROUND", "price": 120.0},
                           {"label": "PMH", "price": 130.0}],
                "cap_time": "2026-12-18T09:00:00+10:00",
                "max_extensions": 6},
        }

    def test_runner_extends_and_trails(self):
        start = datetime(2026, 12, 17, 12, 0, tzinfo=BRISBANE)
        candles = [
            candle(start, 100, 111, 99, 110),       # reach 110 -> ext, BE
            candle(start + timedelta(minutes=5), 110, 121, 105, 120),
            # reach 120 -> ext, stop locks 110
            candle(start + timedelta(minutes=10), 120, 125, 109, 112),
            # trailed stop 110 hit
        ]
        out = shadow_journal.evaluate_shadow_outcome(
            self._signal(), candles)
        self.assertEqual(out["close_reason"], "TRAILED_STOP_HIT")
        self.assertEqual(out["runner_extensions"], 2)
        self.assertEqual(out["exit_price"], 110.0)
        types = [e["type"] for e in out["runner_events"]
                 if e["type"] != "PARTIAL_TAKEN"]
        self.assertEqual(types, ["TARGET_EXTENDED", "STOP_TRAILED",
                                 "TARGET_EXTENDED", "STOP_TRAILED"])
        # Partials: 50% at 110 (+1R), 25% of remaining at 120
        # (+2R), remainder 37.5% exits trailed stop 110 (+1R):
        # gross = .5 + .25 + .375 = 1.125R, outcome 1.075R.
        self.assertEqual(len(out["runner_partials"]), 2)
        self.assertAlmostEqual(out["outcome_r"], 1.075)

    def test_runner_day_end_cap(self):
        start = datetime(2026, 12, 18, 9, 0, tzinfo=BRISBANE)
        candles = [candle(start, 105, 106, 104, 105)]
        out = shadow_journal.evaluate_shadow_outcome(
            self._signal(), candles)
        self.assertEqual(out["close_reason"], "TREND_RUNNER_DAY_END")
        self.assertEqual(out["exit_price"], 105)

    def test_fvg_trail_inches_stop(self):
        start = datetime(2026, 12, 17, 12, 0, tzinfo=BRISBANE)
        candles = [
            candle(start, 100, 112, 99, 111),   # reach 110, BE
            candle(start + timedelta(minutes=5), 111, 116, 110, 115),
            candle(start + timedelta(minutes=10), 115, 118, 113, 117),
            # bullish FVG c1 high112 < c3 low113 -> anchor 102
            candle(start + timedelta(minutes=15), 117, 118, 101, 103),
            # pullback through trailed stop 102 (into FVG + buffer)
        ]
        out = shadow_journal.evaluate_shadow_outcome(
            self._signal(), candles)
        self.assertEqual(out["close_reason"], "TRAILED_STOP_HIT")
        self.assertEqual(out["exit_price"], 102.0)
        reasons = [e.get("reason") for e in out["runner_events"]]
        self.assertIn("FVG", reasons)

    def test_b2_variant_no_runner(self):
        start = datetime(2026, 12, 17, 12, 0, tzinfo=BRISBANE)
        candles = [candle(start, 100, 131, 99, 130)]
        out = shadow_journal.evaluate_shadow_outcome(
            self._signal("V2.1-B2"), candles)
        self.assertEqual(out["close_reason"], "TARGET_HIT")
        self.assertFalse(out["trend_runner"])


if __name__ == "__main__":
    unittest.main()


class TwoStageAsiaTests(unittest.TestCase):
    """Two-stage Asia entry + runner upgrade (Andy 18 Dec 11:47)."""

    def _signal(self):
        return {
            "variant": "V2.1-E", "direction": "LONG",
            "entry": 100.0, "stop": 90.0, "target": 110.6,
            "dol_label": "ASIA HIGH", "dol_price": 110.6,
            "nearest_level": {"label": "ASIA HIGH", "price": 110.6},
            "opened_at": "2026-12-17T11:10:00+10:00",
            "trend_runner": {
                "enabled": True, "two_stage": True,
                "two_stage_detail": {
                    "adr20": 100.0,
                    "session_open": "2026-12-17T09:00:00+10:00"},
                "levels": [{"label": "ASIA HIGH", "price": 110.6},
                           {"label": "ROUND", "price": 125.0}],
                "cap_time": "2026-12-18T09:00:00+10:00",
                "max_extensions": 6}}

    def test_not_confirmed_closes_remainder_at_nearest(self):
        start = datetime(2026, 12, 17, 11, 10, tzinfo=BRISBANE)
        candles = [candle(start, 100, 111, 99, 110)]
        out = shadow_journal.evaluate_shadow_outcome(
            self._signal(), candles)
        self.assertEqual(out["close_reason"], "RUNNER_NOT_CONFIRMED")
        self.assertTrue(out["two_stage"])
        self.assertFalse(out["runner_upgraded"])
        types = [e["type"] for e in out["runner_events"]]
        self.assertIn("RUNNER_NOT_CONFIRMED", types)
        # 50% partial + remainder both at 110.6 = +1.06R gross.
        self.assertAlmostEqual(out["gross_r"], 1.06, places=2)

    def test_confirmed_upgrades_and_rides(self):
        # Session from 09:00: steady climb, OR break, net >0.25ADR.
        candles = []
        price = 80.0
        for i in range(36):  # 09:00-11:55
            start = datetime(2026, 12, 17, 9, 0, tzinfo=BRISBANE) \
                + timedelta(minutes=5 * i)
            o = price; c = price + 1.0
            candles.append(candle(start, o, c + 0.2, o - 0.2, c))
            price = c
        candles.append(candle(
            datetime(2026, 12, 17, 12, 0, tzinfo=BRISBANE),
            116, 126, 115, 125))
        # price now 116; nearest 110.6 crossed during climb after
        # entry 11:10 (candle ~26, close ~106... reach at ~11:35)
        out = shadow_journal.evaluate_shadow_outcome(
            self._signal(), candles)
        self.assertIsNotNone(out)
        types = [e["type"] for e in out["runner_events"]]
        self.assertIn("RUNNER_UPGRADED", types)
        self.assertTrue(out["runner_upgraded"])
