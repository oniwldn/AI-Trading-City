"""Variant F FVG-at-key-level limit tests (Andy 21 Dec 2026).

Synthetic mirror of Andy's example: London Low 27993 inside a
big bearish 15M FVG (27980-28023), sell limit at London Low,
stop top of FVG +5, target next key level PDH 27877.
"""

import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from agents.r8v2_config import VARIANTS
from agents.r8v2_engine import evaluate_r8v2
from execution import shadow_journal
from execution.shadow_evaluator import daily_net_r

BRISBANE = ZoneInfo("Australia/Brisbane")
MONDAY = datetime(2026, 12, 21, tzinfo=BRISBANE)


def candle(start, open_, high, low, close):
    return {
        "time": start.astimezone(timezone.utc).isoformat(),
        "open": open_, "high": high, "low": low, "close": close,
        "bid_open": open_, "bid_high": high, "bid_low": low,
        "bid_close": close,
        "ask_open": open_ + 0.1, "ask_high": high + 0.1,
        "ask_low": low + 0.1, "ask_close": close + 0.1,
        "tick_volume": 100,
    }


def at(hour, minute=0):
    return MONDAY.replace(hour=hour, minute=minute)


def scenario(fill=True, expire_target=False, pd_eq_entry=False, pdh=27877, pdl=27600):
    daily = [candle(MONDAY - timedelta(days=10 - i), 27700, 27850,
                    27550, 27750) for i in range(10)]
    if pd_eq_entry:
        # PDH 28086 / PDL 27900 -> PD EQ 27993 inside the FVG.
        daily.append(candle(MONDAY - timedelta(days=1), 27950, 28086,
                            27900, 27960))
    else:
        daily.append(candle(MONDAY - timedelta(days=1), pdl + 10, pdh,
                            pdl, pdl + 20))  # PDH / PDL
    # Bearish-leaning HTF so compass does not block the short.
    one_hour = [candle(at(0) - timedelta(hours=30 - i),
                       28200 - i * 8, 28230 - i * 8,
                       28170 - i * 8, 28190 - i * 8) for i in range(30)]
    four_hour = [candle(at(0) - timedelta(hours=4 * (20 - i)),
                        28400 - i * 15, 28460 - i * 15,
                        28340 - i * 15, 28380 - i * 15)
                 for i in range(20)]
    fifteen = [candle(at(12) + timedelta(minutes=15 * i),
                      28060, 28090, 28010, 28050) for i in range(38)]
    # Bearish 15M FVG 27980-28023: c1 low 28023, c3 high 27980.
    fifteen += [
        candle(at(21, 30), 28060, 28080, 28023, 28040),
        candle(at(21, 45), 28040, 28045, 27960, 27970),
        candle(at(22, 0), 27970, 27980, 27945, 27955),
        candle(at(22, 15), 27955, 27975, 27940, 27960),
        candle(at(22, 30), 27960, 27985, 27945, 27970),
        candle(at(22, 45), 27970, 27990, 27950, 27965),
        candle(at(23, 0), 27965, 27985, 27945, 27960),
        candle(at(23, 15), 27960, 27980, 27940, 27955),
        candle(at(23, 30), 27955, 27996, 27950, 27990),
    ]
    five = []
    t = at(0, 30)
    while t < at(7, 0):
        five.append(candle(t, 28020, 28040, 28000, 28025))
        t += timedelta(minutes=5)
    t = at(9, 0)
    while t < at(18, 0):
        five.append(candle(t, 28080, 28100, 28040, 28070))
        t += timedelta(minutes=5)
    # London: low 27993 before displacement, then drop/excursion,
    # retrace fill at 27993 (23:35 candle high 27996).
    t = at(18, 0)
    while t < at(21, 30):
        low = 27993 if (t == at(20, 0) and not pd_eq_entry) else 28010
        five.append(candle(t, 28050, 28076, low, 28045))
        t += timedelta(minutes=5)
    five += [
        candle(at(21, 30), 28045, 28060, 28025, 28040),
        candle(at(21, 35), 28040, 28050, 28020, 28035),
        candle(at(21, 40), 28035, 28045, 28015, 28030),
        candle(at(21, 45), 28030, 28040, 27965, 27975),
        candle(at(21, 50), 27975, 27985, 27955, 27965),
        candle(at(21, 55), 27965, 27975, 27950, 27960),
        candle(at(22, 0), 27960, 27980, 27945, 27955),
        candle(at(22, 5), 27955, 27970, 27940, 27960),
    ]
    t = at(22, 10)
    while t < at(23, 35):
        five.append(candle(t, 27960, 27985, 27940, 27960))
        t += timedelta(minutes=5)
    if expire_target:
        five.append(candle(at(23, 35), 27960, 27970, 27590, 27610))
    elif fill:
        five.append(candle(at(23, 35), 27960, 27996, 27950, 27990))
    else:
        five.append(candle(at(23, 35), 27960, 27985, 27950, 27970))
    one_min = [candle(at(23, 30) + timedelta(minutes=i),
                      27960, 27985, 27950, 27970) for i in range(10)]
    snapshot = {
        "5M": five, "1M": one_min, "15M": fifteen,
        "1H": one_hour, "4H": four_hour, "Daily": daily,
        "current_price": {"bid": 27990, "ask": 27992, "spread": 2},
    }
    return snapshot, at(23, 45)


class VariantFTests(unittest.TestCase):
    def test_andy_example_fills_at_london_low(self):
        snap, now = scenario()
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-F"])
        plan = result["trade_plan"]
        self.assertIsNotNone(plan, result["audit_events"])
        self.assertEqual(plan["variant"], "V2.1-F")
        self.assertEqual(plan["direction"], "SHORT")
        self.assertEqual(plan["entry"], 27993)
        self.assertEqual(plan["origin_label"], "LONDON LOW")
        self.assertEqual(plan["stop"], 28023)  # exact FVG top, no buffer (Andy 22 Dec 09:43)
        self.assertEqual(plan["target"], 27600)  # PDL (Andy 22 Dec PD target, through near levels)
        self.assertIn("+variant-f-pd-target", plan["phase"])
        self.assertGreaterEqual(plan["planned_rr"], 2.0)
        self.assertIn("FVG_LIMIT", plan["labels"])
        self.assertIn("+variant-f-fvg-limit", plan["phase"])

    def test_pd_eq_is_f_entry_and_target_level(self):
        # Andy 22 Dec 00:12 "PD EQ also": PD EQ (27993) inside
        # the 15M FVG is the limit entry; target is next key
        # level below (PDL 27900). Phase-labelled.
        snap, now = scenario(pd_eq_entry=True)
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-F"])
        plan = result["trade_plan"]
        self.assertIsNotNone(plan, result["audit_events"])
        self.assertEqual(plan["entry"], 27993)
        self.assertEqual(plan["origin_label"], "PD EQ")
        self.assertEqual(plan["target"], 27900)
        self.assertIn("+variant-f-pd-eq", plan["phase"])

    def test_no_rr_floor_low_rr_fills(self):
        # Andy 22 Dec 2026 09:39: "F shouldn't have a 1:2 rule."
        # PDL 27938 -> target 55pts, stop width 30 -> RR 1.83 < 2;
        # must still fill at London Low. Phase-labelled.
        snap, now = scenario(pdh=28020, pdl=27938)
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-F"])
        plan = result["trade_plan"]
        self.assertIsNotNone(plan, result["audit_events"])
        self.assertEqual(plan["entry"], 27993)
        self.assertEqual(plan["target"], 27938)
        self.assertLess(plan["planned_rr"], 2.0)
        self.assertIn("+variant-f-no-rr-floor+variant-f-pd-target+session-bias-gate+session-bias-early-gate+london-inherits-asia-bias+variant-g-session-continuation", plan["phase"])
        self.assertTrue(plan["plus1r_lock_enabled"])

    def test_pd_target_nearest_fallback_when_pdl_passed(self):
        # PDL 28000 already above short entry: nearest level
        # below entry (27550 prior low) is target, PD-clean spec.
        snap, now = scenario(pdh=28100, pdl=28000)
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-F"])
        plan = result["trade_plan"]
        self.assertIsNotNone(plan, result["audit_events"])
        self.assertEqual(plan["target"], 27550)

    def test_rr_floor_removed_f_only(self):
        self.assertEqual(VARIANTS["V2.1-F"].min_planned_rr, 0.0)
        self.assertEqual(VARIANTS["V2.1-F"].short_min_planned_rr, 0.0)
        self.assertTrue(VARIANTS["V2.1-F"].counter_bias_rr_exempt)
        for name in ("V2.1-A", "V2.1-B", "V2.1-B2", "V2.1-D",
                     "V2.1-E"):
            self.assertEqual(VARIANTS[name].min_planned_rr, 2.0, name)
            self.assertFalse(
                VARIANTS[name].counter_bias_rr_exempt, name)

    def test_pending_when_no_retrace_fill(self):
        snap, now = scenario(fill=False)
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-F"])
        self.assertIsNone(result["trade_plan"])
        reasons = [e["reason"] for e in result["audit_events"]]
        self.assertIn("FVG_LIMIT_PENDING", reasons)

    def test_expires_if_target_before_fill(self):
        snap, now = scenario(expire_target=True)
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-F"])
        self.assertIsNone(result["trade_plan"])
        reasons = [e["reason"] for e in result["audit_events"]]
        self.assertIn("FVG_LIMIT_EXPIRED_TARGET", reasons)

    def test_freeze_isolation_a_to_e_unchanged(self):
        self.assertEqual(VARIANTS["V2.1-A"].entry_style, "RETRACE_1M")
        self.assertEqual(VARIANTS["V2.1-D"].entry_style, "CONTINUATION")
        self.assertEqual(VARIANTS["V2.1-E"].stop_anchor,
                         "RETRACE_EXTREME")
        self.assertEqual(VARIANTS["V2.1-F"].entry_style, "FVG_LIMIT")
        # F counts separately toward daily net; A basis untouched.
        rows = [
            {"record_type": "signal", "signal_id": "a1",
             "variant": "V2.1-A", "trigger_time": at(20).isoformat(),
             "direction": "SHORT", "entry": 27993, "target": 27877},
            {"record_type": "signal", "signal_id": "f1",
             "variant": "V2.1-F", "trigger_time": at(20).isoformat(),
             "direction": "SHORT", "entry": 27993, "target": 27877},
            {"record_type": "outcome", "signal_id": "a1",
             "variant": "V2.1-A", "outcome_r": -1.05,
             "closed_at": at(21).isoformat()},
            {"record_type": "outcome", "signal_id": "f1",
             "variant": "V2.1-F", "outcome_r": -1.05,
             "closed_at": at(21).isoformat()},
        ]
        self.assertEqual(daily_net_r(rows, at(22)), -2.10)

    def _signal(self):
        return {
            "signal_id": "f-test", "variant": "V2.1-F",
            "direction": "SHORT", "entry": 27993, "stop": 28028,
            "target": 27877, "dol_price": 27877,
            "opened_at": at(23, 40).isoformat(),
            "fvg_limit": {"trail_be_r": 1.0,
                          "trail_buffer_points": 10.0,
                          "trail_levels": []},
        }

    def test_trailing_no_trail_before_1r_then_be(self):
        # Drops 20pts (<1R=35), reverses through original stop:
        # full -1R-ish, no BE protection yet (not too scared).
        candles = [
            candle(at(23, 40), 27990, 27995, 27973, 27980),
            candle(at(23, 45), 27980, 28030, 27975, 28025),
        ]
        outcome = shadow_journal.evaluate_shadow_outcome(
            self._signal(), candles)
        self.assertEqual(outcome["close_reason"], "STOP_HIT")
        self.assertFalse(outcome["fvg_be_taken"])

    def test_trailing_be_at_1r_locks_breakeven(self):
        # Drops past +1R (27958), then reverses to entry: BE exit.
        candles = [
            candle(at(23, 40), 27990, 27995, 27950, 27960),
            candle(at(23, 45), 27960, 27996, 27955, 27990),
        ]
        outcome = shadow_journal.evaluate_shadow_outcome(
            self._signal(), candles)
        self.assertTrue(outcome["fvg_be_taken"])
        self.assertEqual(outcome["close_reason"], "BE_STOP_HIT")
        self.assertAlmostEqual(outcome["gross_r"], 0.0, places=6)

    def test_trailing_swing_tightens_only_and_locks_win(self):
        # Long mirror: +1R, 15M swing low forms, trail behind it,
        # reversal exits trailed stop in profit, never loosens.
        signal = {
            "signal_id": "f-long", "variant": "V2.1-F",
            "direction": "LONG", "entry": 1000, "stop": 965,
            "target": 1200, "dol_price": 1200,
            "opened_at": at(10).isoformat(),
            "fvg_limit": {"trail_be_r": 1.0,
                          "trail_buffer_points": 10.0,
                          "trail_levels": [
                              {"label": "PDH", "price": 1080}]},
        }
        candles = []
        # 15M buckets (3x5M): lows 990, 1005, 1020(swing), 1040, 1060
        lows = [1010, 1030, 1020, 1045, 1065]
        for b, low in enumerate(lows):
            for j in range(3):
                start = at(10) + timedelta(minutes=15 * b + 5 * j)
                candles.append(candle(
                    start, low + 30, low + 70, low, low + 50))
        candles.append(candle(at(11, 15), 1110, 1115, 1075, 1080))
        candles.append(candle(at(11, 20), 1080, 1085, 1065, 1070))
        outcome = shadow_journal.evaluate_shadow_outcome(
            signal, candles)
        self.assertIsNotNone(outcome)
        stops = [e["new_stop"] for e in outcome["fvg_trail_events"]]
        self.assertEqual(stops, sorted(stops))  # tightening only
        self.assertEqual(outcome["close_reason"], "TRAILED_STOP_HIT")
        self.assertGreater(outcome["gross_r"], 0)


if __name__ == "__main__":
    unittest.main()
