"""Variant G session-aligned displacement continuation tests.

Andy 22 Dec 2026 evening: city took one short on a waterfall
day.  G rides the staircase: strict 5M displacement close, no
sweep origin, session score >=3 in direction from 60m, stop
extreme +10, target PDH/PDL, RR>=1.5, +1R lock, daily stop
counted separately.
"""

import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from agents.r8v2_config import VARIANTS
from agents.r8v2_engine import evaluate_r8v2
from execution.shadow_evaluator import daily_net_r, guards_for_variant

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


def scenario(bearish_asia=True, pdl=27600):
    daily = [candle(MONDAY - timedelta(days=10 - i), 27700, 27850,
                    27550, 27750) for i in range(10)]
    daily.append(candle(MONDAY - timedelta(days=1), 28000, 28100,
                        pdl, 28050))  # PDH 28100 / PDL
    # Bullish HTF: compass reads long, G must still short
    # (compass logged, not gating -- session score is evidence).
    one_hour = [candle(at(0) - timedelta(hours=30 - i),
                       27600 + i * 8, 27630 + i * 8,
                       27570 + i * 8, 27610 + i * 8)
                for i in range(30)]
    four_hour = [candle(at(0) - timedelta(hours=4 * (20 - i)),
                        27200 + i * 15, 27260 + i * 15,
                        27140 + i * 15, 27220 + i * 15)
                 for i in range(20)]
    fifteen = []
    price = 28200.0
    for i in range(20):  # 08:00-13:00, Asia from 09:00
        start = at(8) + timedelta(minutes=15 * i)
        if bearish_asia and start >= at(9):
            fifteen.append(candle(start, price, price + 5,
                                  price - 35, price - 30))
            price -= 30
        else:
            fifteen.append(candle(start, 28000, 28020, 27980, 28005))
    five = []
    t = at(9)
    while t < at(12, 55):
        five.append(candle(t, 27840, 27848, 27832, 27836))
        t += timedelta(minutes=5)
    # Strict bearish displacement: body 40, range 45.
    five.append(candle(at(12, 55), 27830, 27835, 27788, 27790))
    five.append(candle(at(13, 0), 27790, 27798, 27782, 27794))
    one_min = [candle(at(13) + timedelta(minutes=i),
                      27790, 27798, 27782, 27794) for i in range(5)]
    snapshot = {
        "5M": five, "1M": one_min, "15M": fifteen,
        "1H": one_hour, "4H": four_hour, "Daily": daily,
        "current_price": {"bid": 27794, "ask": 27796, "spread": 2},
    }
    return snapshot, at(13, 5)


class VariantGTests(unittest.TestCase):
    def test_bearish_asia_staircase_short_fires(self):
        snap, now = scenario()
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-G"])
        plan = result["trade_plan"]
        self.assertIsNotNone(plan, result["audit_events"])
        self.assertEqual(plan["variant"], "V2.1-G")
        self.assertEqual(plan["direction"], "SHORT")
        self.assertEqual(plan["entry"], 27790)
        self.assertEqual(plan["stop"], 27845)  # extreme 27835 + 10
        self.assertEqual(plan["target"], 27600)  # PDL
        self.assertEqual(plan["dol_label"], "PDL")
        self.assertGreaterEqual(plan["planned_rr"], 1.5)
        self.assertTrue(plan["plus1r_lock_enabled"])
        self.assertIn("SESSION_CONTINUATION", plan["labels"])
        self.assertIn("+variant-g-session-continuation",
                      plan["phase"])
        self.assertLessEqual(plan["session_bias"]["score"], -3)

    def test_weak_session_score_blocks(self):
        snap, now = scenario(bearish_asia=False)
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-G"])
        self.assertIsNone(result["trade_plan"])
        reasons = [e["reason"] for e in result["audit_events"]]
        self.assertIn("SESSION_SCORE_TOO_WEAK", reasons)

    def test_rr_floor_blocks(self):
        snap, now = scenario(pdl=27750)  # RR 40/55 < 1.5
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-G"])
        self.assertIsNone(result["trade_plan"])
        reasons = [e["reason"] for e in result["audit_events"]]
        self.assertIn("SHORT_RR_BAR", reasons)

    def test_daily_stop_counts_separately(self):
        now = at(15)
        rows = [
            {"record_type": "signal", "signal_id": "g1",
             "variant": "V2.1-G", "direction": "SHORT",
             "entry": 27790, "target": 27600,
             "trigger_time": at(13).isoformat(),
             "opened_at": at(13).isoformat()},
            {"record_type": "outcome", "signal_id": "g1",
             "variant": "V2.1-G", "outcome_r": -3.15,
             "closed_at": at(14).isoformat()},
            {"record_type": "signal", "signal_id": "a1",
             "variant": "V2.1-A", "direction": "LONG",
             "entry": 27800, "target": 28000,
             "trigger_time": at(10).isoformat(),
             "opened_at": at(10).isoformat()},
            {"record_type": "outcome", "signal_id": "a1",
             "variant": "V2.1-A", "outcome_r": -1.05,
             "closed_at": at(11).isoformat()},
        ]
        self.assertEqual(daily_net_r(rows, now, variant="V2.1-G"),
                         -3.15)
        self.assertEqual(daily_net_r(rows, now, variant="V2.1-A"),
                         -1.05)
        self.assertEqual(
            guards_for_variant(rows, "V2.1-G", now)["daily_net_r"],
            -3.15)
        self.assertEqual(
            guards_for_variant(rows, "V2.1-A", now)["losses_today"],
            1)


if __name__ == "__main__":
    unittest.main()
