"""Offline synthetic tests for the blend magnet map + state machine.

No live feed, no demo-log writes.  Run with:
    python -m unittest tests.test_blend
"""

import os
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from agents.blend_config import DEFAULT_BLEND_CONFIG
from agents.blend_engine import evaluate_blend
from agents.entry_validator import validate_blend_entry
from agents.final_decision import evaluate_final_decision, get_strategy
from agents.magnets import build_magnet_map

BRISBANE = ZoneInfo("Australia/Brisbane")
CONFIG = replace(
    DEFAULT_BLEND_CONFIG,
    min_stop_buffer_nasdaq=0.5,
    min_stop_buffer_gold=0.5,
)


def candle(start_brisbane, open_, high, low, close):
    return {
        "time": start_brisbane.astimezone(timezone.utc).isoformat(),
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "tick_volume": 100,
    }


def magnet(centre, lower, upper, timeframe="4H", touches=3, label="4H pivot"):
    return {
        "id": f"{timeframe}:{centre}",
        "label": label,
        "centre": centre,
        "lower": lower,
        "upper": upper,
        "timeframe": timeframe,
        "timeframes": [timeframe],
        "touches": touches,
        "importance": 70.0,
        "structural": False,
        "structural_labels": [],
        "side": "BELOW",
        "distance": 0.0,
        "rank": 1,
    }


def long_snapshot(start_hour=9, start_minute=0, bid=104.4, ask=104.5):
    """A complete long sequence ending 15:00 Brisbane (default)."""
    base = datetime(2026, 12, 14, start_hour, start_minute, tzinfo=BRISBANE)
    candles_15m = []
    for i in range(20):
        candles_15m.append(
            candle(base + timedelta(minutes=15 * i), 102.0, 103.0, 100.0, 102.5)
        )
    # Sweep through origin far edge (99) and close back above 101.
    candles_15m.append(candle(base + timedelta(minutes=300), 102.0, 102.5, 98.5, 101.5))
    # 15M displacement away.
    candles_15m.append(candle(base + timedelta(minutes=315), 101.5, 106.0, 101.4, 105.8))
    # Third candle leaves bullish FVG 102.5-104.5.
    candles_15m.append(candle(base + timedelta(minutes=330), 105.8, 107.0, 104.5, 106.5))
    # Retracement at least 25% into the gap, FVG holds.
    candles_15m.append(candle(base + timedelta(minutes=345), 106.0, 106.2, 103.8, 104.8))

    candles_5m = []
    for i in range(30):
        start = base + timedelta(minutes=5 * i)
        candles_5m.append(candle(start, 103.0, 103.4, 102.8, 103.2))
    trigger_start = base + timedelta(minutes=350)
    candles_5m.append(candle(trigger_start, 103.2, 104.6, 103.1, 104.4))

    candles_1h = [
        candle(base - timedelta(hours=30 - i), 100.0, 105.0, 95.0, 101.0)
        for i in range(30)
    ]
    now = base + timedelta(minutes=360)
    snapshot = {
        "market": "US100",
        "symbol": "US100",
        "timestamp_utc": now.astimezone(timezone.utc).isoformat(),
        "current_price": {"bid": bid, "ask": ask, "spread": ask - bid},
        "Daily": candles_1h,
        "4H": candles_1h,
        "1H": candles_1h,
        "15M": candles_15m,
        "M15": candles_15m,
        "5M": candles_5m,
    }
    return snapshot, now


def long_context(now, target_lower=119.0, **overrides):
    origin = magnet(100.0, 99.0, 101.0)
    target = magnet(120.0, target_lower, target_lower + 2.0)
    target["side"] = "ABOVE"
    context = {
        "now": now,
        "bias": {
            "direction": "LONG",
            "confidence": "HIGH",
            "4H": {"direction": "LONG"},
            "1H": {"direction": "LONG"},
            "reason": "4H and 1H both read LONG.",
        },
        "magnet_map": {"magnets": [origin, target], "above": [target], "below": [origin]},
        "demo_rows": [],
        "news_events": [],
        "supply_demand_zones": [],
        "indicators": {},
    }
    context.update(overrides)
    return context


def mirror(snapshot):
    """Mirror prices around 110 to turn the long case into a short."""
    out = dict(snapshot)
    for key in ("Daily", "4H", "1H", "15M", "M15", "5M"):
        rows = []
        for row in snapshot[key]:
            rows.append(
                {
                    **row,
                    "open": 220.0 - row["open"],
                    "high": 220.0 - row["low"],
                    "low": 220.0 - row["high"],
                    "close": 220.0 - row["close"],
                }
            )
        out[key] = rows
    bid = 220.0 - snapshot["current_price"]["ask"]
    ask = 220.0 - snapshot["current_price"]["bid"]
    out["current_price"] = {"bid": bid, "ask": ask, "spread": ask - bid}
    return out


class MagnetTests(unittest.TestCase):
    def test_pivot_needs_two_separated_touches(self):
        base = datetime(2026, 10, 1, 0, 0, tzinfo=BRISBANE)
        daily = []
        for i in range(40):
            high = 110.0 if i == 5 else 110.2 if i == 15 else 102.0
            daily.append(candle(base + timedelta(days=i), 100.0, high, 98.0, 100.5))
        now = base + timedelta(days=40, hours=10)
        snapshot = {
            "current_price": {"bid": 90.0, "ask": 90.1, "spread": 0.1},
            "timestamp_utc": now.astimezone(timezone.utc).isoformat(),
            "Daily": daily,
            "4H": [],
            "15M": [],
        }
        result = build_magnet_map(snapshot, now=now, config=CONFIG)
        pivots = [m for m in result["magnets"] if m["timeframe"] == "Daily"]
        self.assertTrue(any(abs(m["centre"] - 110.1) < 0.01 and m["touches"] == 2 for m in pivots))

    def test_close_touches_do_not_count_twice(self):
        base = datetime(2026, 10, 1, 0, 0, tzinfo=BRISBANE)
        daily = []
        for i in range(40):
            high = 110.0 if i in (5, 8) else 102.0
            daily.append(candle(base + timedelta(days=i), 100.0, high, 98.0, 100.5))
        now = base + timedelta(days=40, hours=10)
        snapshot = {
            "current_price": {"bid": 90.0, "ask": 90.1, "spread": 0.1},
            "timestamp_utc": now.astimezone(timezone.utc).isoformat(),
            "Daily": daily,
            "4H": [],
            "15M": [],
        }
        result = build_magnet_map(snapshot, now=now, config=CONFIG)
        self.assertFalse(
            any(m["timeframe"] == "Daily" and abs(m["centre"] - 110.0) < 1 for m in result["magnets"])
        )

    def test_structural_levels_and_completed_session(self):
        # Monday 14 Dec 2026 10:00 Brisbane; prior day/week and the
        # completed Sunday-night New York session are structural.
        now = datetime(2026, 12, 14, 10, 0, tzinfo=BRISBANE)
        daily = []
        for offset in range(14, 0, -1):
            day = now - timedelta(days=offset)
            daily.append(candle(day.replace(hour=0, minute=0), 100.0, 112.0, 88.0, 101.0))
        candles_15m = [
            candle(datetime(2026, 12, 14, 1, 0, tzinfo=BRISBANE), 100.0, 108.0, 92.0, 101.0),
            candle(datetime(2026, 12, 14, 2, 0, tzinfo=BRISBANE), 101.0, 107.0, 93.0, 100.0),
        ]
        snapshot = {
            "current_price": {"bid": 100.0, "ask": 100.1, "spread": 0.1},
            "timestamp_utc": now.astimezone(timezone.utc).isoformat(),
            "Daily": daily,
            "4H": [],
            "15M": candles_15m,
        }
        result = build_magnet_map(snapshot, now=now, config=CONFIG)
        labels = {
            label
            for item in result["magnets"]
            for label in item.get("structural_labels") or []
        }
        self.assertTrue({"PDH", "PDL", "PWH", "PWL", "NEW YORK HIGH", "NEW YORK LOW"} <= labels)


class BlendSequenceTests(unittest.TestCase):
    def test_long_happy_path_triggers(self):
        snapshot, now = long_snapshot()
        result = evaluate_blend(snapshot, context=long_context(now), config=CONFIG)
        self.assertEqual(result["state"], "TRIGGERED", result["reason"])
        self.assertIsNotNone(result["trade_plan"])
        self.assertEqual(result["trade_plan"]["setup_type"], "BLEND_LONG")
        self.assertGreaterEqual(result["risk_reward"], 1.5)
        self.assertLess(result["stop"], 98.5)
        self.assertEqual(result["target"], 119.0)

    def test_short_happy_path_triggers(self):
        snapshot, now = long_snapshot()
        snapshot = mirror(snapshot)
        origin = magnet(120.0, 119.0, 121.0)
        origin["side"] = "ABOVE"
        target = magnet(100.0, 99.0, 101.0)
        context = long_context(
            now,
            bias={
                "direction": "SHORT",
                "confidence": "HIGH",
                "4H": {"direction": "SHORT"},
                "1H": {"direction": "SHORT"},
                "reason": "4H and 1H both read SHORT.",
            },
            magnet_map={"magnets": [target, origin], "above": [origin], "below": [target]},
        )
        result = evaluate_blend(snapshot, context=context, config=CONFIG)
        self.assertEqual(result["state"], "TRIGGERED", result["reason"])
        self.assertEqual(result["trade_plan"]["setup_type"], "BLEND_SHORT")
        self.assertGreater(result["stop"], 121.5)
        self.assertEqual(result["target"], 101.0)

    def test_no_bias_sits_out(self):
        snapshot, now = long_snapshot()
        context = long_context(
            now,
            bias={"direction": "NEUTRAL", "confidence": "LOW", "reason": "No agreement."},
        )
        result = evaluate_blend(snapshot, context=context, config=CONFIG)
        self.assertEqual(result["state"], "NO_BIAS")
        self.assertIsNone(result["trade_plan"])

    def test_armed_without_sweep(self):
        snapshot, now = long_snapshot()
        snapshot["15M"] = snapshot["15M"][:20]
        snapshot["M15"] = snapshot["15M"]
        result = evaluate_blend(snapshot, context=long_context(now), config=CONFIG)
        self.assertEqual(result["state"], "ARMED")

    def test_swept_then_displacement_timeout(self):
        snapshot, now = long_snapshot()
        base = datetime(2026, 12, 14, 9, 0, tzinfo=BRISBANE)
        quiet = [
            candle(base + timedelta(minutes=315 + 15 * i), 101.5, 102.5, 100.5, 101.8)
            for i in range(5)
        ]
        snapshot["15M"] = snapshot["15M"][:21] + quiet
        snapshot["M15"] = snapshot["15M"]
        later = now + timedelta(minutes=45)
        result = evaluate_blend(snapshot, context=long_context(later), config=CONFIG)
        self.assertEqual(result["state"], "INVALID")
        self.assertIn("displacement", result["invalid_reason"].lower())

    def test_fvg_close_through_invalidates(self):
        snapshot, now = long_snapshot()
        base = datetime(2026, 12, 14, 9, 0, tzinfo=BRISBANE)
        snapshot["15M"][-1] = candle(
            base + timedelta(minutes=345), 106.0, 106.2, 101.5, 102.0
        )
        snapshot["M15"] = snapshot["15M"]
        result = evaluate_blend(snapshot, context=long_context(now), config=CONFIG)
        self.assertEqual(result["state"], "INVALID")
        self.assertIn("FVG", result["invalid_reason"])

    def test_stale_trigger_is_missed_not_chased(self):
        snapshot, now = long_snapshot()
        later = now + timedelta(minutes=31)
        result = evaluate_blend(snapshot, context=long_context(later), config=CONFIG)
        self.assertEqual(result["state"], "INVALID")
        self.assertTrue(result["missed"])
        self.assertIn("stale", result["invalid_reason"].lower())

    def test_chased_trigger_is_missed(self):
        snapshot, now = long_snapshot(bid=110.0, ask=110.1)
        result = evaluate_blend(snapshot, context=long_context(now), config=CONFIG)
        self.assertEqual(result["state"], "INVALID")
        self.assertTrue(result["missed"])
        self.assertIn("run", result["invalid_reason"].lower())

    def test_min_r_floor_rejects_without_skipping(self):
        snapshot, now = long_snapshot()
        result = evaluate_blend(
            snapshot, context=long_context(now, target_lower=110.0), config=CONFIG
        )
        self.assertEqual(result["state"], "INVALID")
        self.assertIn("floor", result["invalid_reason"].lower())

    def test_daily_cap_and_cooldown(self):
        snapshot, now = long_snapshot()
        rows = [
            {
                "trade_id": f"DEMO-00{i}",
                "status": "CLOSED_LOSS",
                "direction": "LONG",
                "entry": 90.0,
                "stop": 85.0,
                "target": 95.0,
                "outcome_r": -1.0,
                "close_reason": "STOP_HIT",
                "opened_at_utc": (now - timedelta(hours=3 - i)).astimezone(timezone.utc).isoformat(),
                "closed_at_utc": (now - timedelta(hours=2)).astimezone(timezone.utc).isoformat(),
            }
            for i in (1, 2)
        ]
        result = evaluate_blend(
            snapshot, context=long_context(now, demo_rows=rows), config=CONFIG
        )
        self.assertEqual(result["state"], "CAPPED")

        rows = rows[:1]
        rows[0]["closed_at_utc"] = (now - timedelta(minutes=30)).astimezone(timezone.utc).isoformat()
        result = evaluate_blend(
            snapshot, context=long_context(now, demo_rows=rows), config=CONFIG
        )
        self.assertEqual(result["state"], "COOLDOWN")

    def test_no_flip_and_recycled_target_guards(self):
        snapshot, now = long_snapshot()
        base_row = {
            "trade_id": "DEMO-001",
            "status": "CLOSED_LOSS",
            "outcome_r": -1.0,
            "close_reason": "STOP_HIT",
            "opened_at_utc": (now - timedelta(hours=3)).astimezone(timezone.utc).isoformat(),
            "closed_at_utc": (now - timedelta(hours=2)).astimezone(timezone.utc).isoformat(),
        }
        flip = [{**base_row, "direction": "SHORT", "entry": 101.0, "stop": 102.0, "target": 90.0}]
        result = evaluate_blend(
            snapshot, context=long_context(now, demo_rows=flip), config=CONFIG
        )
        self.assertEqual(result["state"], "INVALID")
        self.assertIn("opposite", result["invalid_reason"].lower())

        recycled = [{**base_row, "direction": "LONG", "entry": 104.0, "stop": 98.0, "target": 119.0}]
        result = evaluate_blend(
            snapshot, context=long_context(now, demo_rows=recycled), config=CONFIG
        )
        self.assertEqual(result["state"], "INVALID")
        self.assertIn("Recycled", result["invalid_reason"])

    def test_news_pause_holds_trigger(self):
        snapshot, now = long_snapshot()
        events = [
            {
                "title": "CPI m/m",
                "country": "USD",
                "impact": "High",
                "when_utc": now + timedelta(minutes=10),
            }
        ]
        result = evaluate_blend(
            snapshot, context=long_context(now, news_events=events), config=CONFIG
        )
        self.assertEqual(result["state"], "TRIGGERED")
        self.assertIsNone(result["trade_plan"])
        self.assertIn("News sit-out", result["reason"])

    def test_settle_window_holds_entry(self):
        # Sequence shifted to end 18:10 Brisbane, inside the London
        # settle window (entries from 18:15): trigger holds, no plan.
        snapshot, now = long_snapshot(start_hour=12, start_minute=10)
        result = evaluate_blend(snapshot, context=long_context(now), config=CONFIG)
        self.assertEqual(result["state"], "TRIGGERED", result["reason"])
        self.assertIsNone(result["trade_plan"])
        self.assertIn("entry windows", result["reason"])


class RelaxationGateTests(unittest.TestCase):
    """Dev-study gates: all default off / neutral."""

    def test_bias_modes(self):
        snapshot, now = long_snapshot()
        disagree = {
            "direction": "NEUTRAL", "confidence": "LOW",
            "4H": {"direction": "LONG"}, "1H": {"direction": "SHORT"},
            "reason": "4H and 1H do not agree.",
        }
        result = evaluate_blend(
            snapshot, context=long_context(now, bias=disagree), config=CONFIG
        )
        self.assertEqual(result["state"], "NO_BIAS")
        for mode in ("4h", "either"):
            result = evaluate_blend(
                snapshot, context=long_context(now, bias=disagree),
                config=replace(CONFIG, bias_mode=mode),
            )
            self.assertEqual(result["state"], "TRIGGERED", (mode, result["reason"]))

        weak_1h = {
            "direction": "LONG", "confidence": "LOW",
            "4H": {"direction": "NEUTRAL"}, "1H": {"direction": "LONG"},
            "reason": "1H only.",
        }
        result = evaluate_blend(
            snapshot, context=long_context(now, bias=weak_1h),
            config=replace(CONFIG, bias_mode="4h"),
        )
        self.assertEqual(result["state"], "NO_BIAS")
        result = evaluate_blend(
            snapshot, context=long_context(now, bias=weak_1h),
            config=replace(CONFIG, bias_mode="either"),
        )
        self.assertEqual(result["state"], "TRIGGERED", result["reason"])

    def test_5m_displacement_gate(self):
        snapshot, now = long_snapshot()
        base = datetime(2026, 12, 14, 9, 0, tzinfo=BRISBANE)
        # Replace the 15M displacement with a quiet candle; the
        # leg still leaves a 15M FVG (102.5-103.8).
        snapshot["15M"][21] = candle(
            base + timedelta(minutes=315), 101.5, 102.5, 100.5, 101.8
        )
        snapshot["15M"][23] = candle(
            base + timedelta(minutes=345), 106.0, 106.2, 103.2, 104.8
        )
        snapshot["M15"] = snapshot["15M"]
        snapshot["5M"] = snapshot["5M"] + [
            candle(base + timedelta(minutes=320), 101.5, 105.0, 101.4, 104.8)
        ]
        result = evaluate_blend(snapshot, context=long_context(now), config=CONFIG)
        self.assertNotEqual(result["state"], "TRIGGERED")
        result = evaluate_blend(
            snapshot, context=long_context(now),
            config=replace(CONFIG, allow_5m_displacement=True),
        )
        self.assertEqual(result["state"], "TRIGGERED", result["reason"])
        self.assertEqual(result["displacement"].get("timeframe"), "5M")

    def test_fvg_close_through_tolerance_gate(self):
        snapshot, now = long_snapshot()
        base = datetime(2026, 12, 14, 9, 0, tzinfo=BRISBANE)
        snapshot["15M"][-1] = candle(
            base + timedelta(minutes=345), 106.0, 106.2, 101.5, 102.0
        )
        snapshot["M15"] = snapshot["15M"]
        result = evaluate_blend(snapshot, context=long_context(now), config=CONFIG)
        self.assertEqual(result["state"], "INVALID")
        result = evaluate_blend(
            snapshot, context=long_context(now),
            config=replace(CONFIG, fvg_close_through_tolerance_atr_15m=10.0),
        )
        self.assertNotEqual(result["state"], "INVALID", result["reason"])


class EntryValidatorTests(unittest.TestCase):
    def test_stop_buffer_min_width_and_max_width(self):
        result = validate_blend_entry(
            "LONG", 100.0, 99.8, 110.0, atr_15m=4.0, atr_1h=20.0,
            spread=0.1, min_stop_buffer=0.5,
        )
        self.assertTrue(result["valid"], result["reason"])
        # Anchored stop would be 99.3 (0.7 wide); min width 1.0 wins.
        self.assertAlmostEqual(result["stop_price"], 99.0)

        wide = validate_blend_entry(
            "LONG", 100.0, 80.0, 140.0, atr_15m=4.0, atr_1h=10.0,
            spread=0.1, min_stop_buffer=0.5,
        )
        self.assertFalse(wide["valid"])
        self.assertIn("cap", wide["reason"].lower())


class StrategyFlagTests(unittest.TestCase):
    def test_legacy_is_default_and_blend_approves(self):
        self.assertEqual(get_strategy(), "legacy" if not os.environ.get("STRATEGY") else get_strategy())
        self.assertEqual(get_strategy("blend"), "blend")
        self.assertEqual(get_strategy("anything-else"), "legacy")

        snapshot, now = long_snapshot()
        # evaluate_final_decision uses default config (Nasdaq buffer
        # 10) — widen ATR(1H) and the target so the plan clears the
        # stop-width cap and the 1.5R floor.
        base = datetime(2026, 12, 14, 9, 0, tzinfo=BRISBANE)
        snapshot["1H"] = [
            candle(base - timedelta(hours=30 - i), 100.0, 120.0, 80.0, 101.0)
            for i in range(30)
        ]
        context = long_context(now, target_lower=130.0)
        decision = evaluate_final_decision(snapshot, strategy="blend", context=context)
        self.assertEqual(decision["final_decision"], "TRADE_APPROVED", decision["reason"])
        self.assertEqual(decision["trade_plan"]["setup_type"], "BLEND_LONG")
        self.assertEqual(decision["strategy"], "blend")


if __name__ == "__main__":
    unittest.main()
