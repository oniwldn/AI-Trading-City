"""Offline tests for pure-R8 v2.1 engine, variants and shadow gate.

Synthetic Nasdaq-scale scenario: Asia Low / PDL sweep into an
unfilled 1H FVG, 5M displacement trigger, tight stop, Asia High
target.  No live feed, no demo-log writes.  Run with:
    python -m unittest tests.test_r8v2_engine
"""

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from dataclasses import replace

from agents.r8v2_config import VARIANTS
from agents.r8v2_engine import evaluate_r8v2
from execution import shadow_journal
from execution.shadow_evaluator import (
    ShadowEvaluator, daily_net_r, guards_for_variant, in_session,
    losses_today, trading_day_window,
    read_shadow_state)

BRISBANE = ZoneInfo("Australia/Brisbane")
MONDAY = datetime(2026, 12, 14, tzinfo=BRISBANE)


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


def scenario(sweep_low=26915, trigger_hour=10, trigger_minute=5,
             with_zone=True, comparator=False):
    """Asia-range long sequence; trigger is the last 5M candle."""
    daily = [candle(MONDAY - timedelta(days=10 - i), 27000, 27100, 26950,
                    27020) for i in range(10)]
    daily.append(candle(MONDAY - timedelta(days=1), 27050, 27200, 26908,
                        27080))  # PDH 27200 / PDL 26908

    one_hour = [candle(at(0) - timedelta(hours=30 - i), 26950, 26980,
                       26920, 26955) for i in range(24)]
    if with_zone:
        # Bullish 1H FVG 26910-26940 (midpoint 26925), formed 09:00.
        one_hour += [
            candle(at(6), 26880, 26910, 26800, 26895),
            candle(at(7), 26895, 27080, 26890, 26960),
            candle(at(8), 26960, 27100, 26940, 26970),
        ]
    else:
        one_hour += [
            candle(at(6), 26950, 26980, 26920, 26955),
            candle(at(7), 26955, 26985, 26925, 26960),
            candle(at(8), 26960, 26990, 26930, 26970),
        ]
    for hour in range(9, trigger_hour):
        one_hour.append(candle(at(hour), 26970, 27130, 26945, 27000))

    four_hour = [candle(at(0) - timedelta(hours=4 * (20 - i)), 26980,
                        27060, 26900, 27000) for i in range(20)]
    fifteen = [candle(at(0) - timedelta(minutes=15 * (40 - i)), 26970,
                      26990, 26950, 26975) for i in range(40)]

    five = []
    # New York session flat (NYAM/NYPM/RTH lows ~26960).
    t = at(0, 30)
    while t < at(7, 0):
        five.append(candle(t, 26980, 26990, 26960, 26982))
        t += timedelta(minutes=5)
    # Asia: high 27120 early, drift down, low 26930 before sweep.
    five.append(candle(at(9, 0), 27080, 27120, 27050, 27090))
    t = at(9, 5)
    price = 27080
    while t < at(trigger_hour, trigger_minute) - timedelta(minutes=10):
        nxt = max(26945, price - 12)
        low = 26930 if t == at(9, 50) else nxt - 8
        five.append(candle(t, price, price + 6, low, nxt))
        price = nxt
        t += timedelta(minutes=5)
    sweep_t = at(trigger_hour, trigger_minute) - timedelta(minutes=5)
    if comparator:
        # Sweep, displacement, 5M FVG, retrace, trigger (see test).
        five[-4:] = [
            candle(sweep_t - timedelta(minutes=15), 26945, 26955, 26938,
                   26942),
            candle(sweep_t - timedelta(minutes=10), 26940, 26948, 26932,
                   26944),
            candle(sweep_t - timedelta(minutes=5), 26944, 26952, 26936,
                   26940),
            candle(sweep_t, 26940, 26920 + 28, sweep_low, 26915),
        ]
        # Fix sweep candle high to 26920 for the FVG geometry.
        five[-1] = candle(sweep_t, 26918, 26920, sweep_low, 26915)
        five.append(candle(at(trigger_hour, trigger_minute),
                           26915, 26975, 26912, 26970))   # displacement
        five.append(candle(at(trigger_hour, trigger_minute)
                           + timedelta(minutes=5),
                           26970, 26980, 26945, 26960))   # FVG 26920-26945
        five.append(candle(at(trigger_hour, trigger_minute)
                           + timedelta(minutes=10),
                           26960, 26965, 26938, 26950))   # retrace >=25%
        five.append(candle(at(trigger_hour, trigger_minute)
                           + timedelta(minutes=15),
                           26950, 26990, 26948, 26985))   # trigger
        now = at(trigger_hour, trigger_minute) + timedelta(minutes=20)
        current = 26985
    else:
        # Sweep-reversal shape: sweep Asia Low, enter on the
        # displacement/reversal candle close.
        trig = at(trigger_hour, trigger_minute)
        five.append(candle(trig - timedelta(minutes=10),
                           26940, 26942, sweep_low, 26935))   # sweep
        five.append(candle(trig - timedelta(minutes=5),
                           26935, 26965, 26932, 26960))       # displacement
        five.append(candle(trig, 26960, 26995, 26943, 26975))  # leg/retrace
        now = trig + timedelta(minutes=5)
        current = 26975
    trig = at(trigger_hour, trigger_minute)
    one_min = [
        candle(trig - timedelta(minutes=9), 26940, 26942, sweep_low, 26935),
        candle(trig - timedelta(minutes=4), 26935, 26965, 26932, 26960),
        candle(trig - timedelta(minutes=3), 26960, 26995, 26958, 26990),
        candle(trig - timedelta(minutes=2), 26955, 26992, 26945, 26950),
        candle(trig - timedelta(minutes=1), 26950, 26955, 26946, 26952),
        candle(trig, 26930, 26962, 26928, 26960),  # 1m reversal trigger
    ]
    snapshot = {
        "market": "US100", "symbol": "US100",
        "timestamp_utc": now.astimezone(timezone.utc).isoformat(),
        "current_price": {"bid": current, "ask": current + 0.1,
                          "spread": 0.1},
        "Daily": daily, "4H": four_hour, "1H": one_hour,
        "15M": fifteen, "5M": five, "1M": one_min,
    }
    return snapshot, now


def mirrored(snapshot):
    """Price-mirror a snapshot around 27000 (long -> short)."""
    def flip(c):
        o, h, l, cl = (54000 - c["open"], 54000 - c["low"],
                       54000 - c["high"], 54000 - c["close"])
        start = datetime.fromisoformat(c["time"])
        return candle(start, o, h, l, cl)
    out = dict(snapshot)
    for tf in ("Daily", "4H", "1H", "15M", "5M", "1M"):
        out[tf] = [flip(c) for c in snapshot[tf]]
    bid = 54000 - snapshot["current_price"]["ask"]
    out["current_price"] = {"bid": bid, "ask": bid + 0.1, "spread": 0.1}
    return out


class AndyVariantTests(unittest.TestCase):
    def test_variant_a_triggers(self):
        snap, now = scenario()
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-A"])
        self.assertEqual(result["state"], "TRIGGERED", result["audit_events"])
        plan = result["trade_plan"]
        self.assertEqual(plan["direction"], "LONG")
        self.assertEqual(plan["origin_label"], "ASIA LOW")
        self.assertAlmostEqual(plan["entry"], 26960.1)
        self.assertAlmostEqual(plan["stop"], 26900.0)  # sweep extreme - 5
        self.assertAlmostEqual(plan["target"], 27120.0)  # Asia High
        self.assertGreaterEqual(plan["planned_rr"], 2.0)
        self.assertIn("ASIA_RANGE", plan["labels"])
        self.assertIn("HTF_FVG", plan["labels"])
        self.assertEqual(plan["partial_fraction"], 0.0)

    def test_trigger_timing_dials_loosened(self):
        # Andy 14 Dec 23:59: entry must trigger before price moves
        # beyond the stop point (Asia Low grind, STOP_TOO_WIDE x64).
        cfg = VARIANTS["V2.1-A"]
        self.assertEqual(cfg.displacement_body_ratio, 0.50)
        self.assertEqual(cfg.displacement_body_expansion, 1.20)
        self.assertEqual(cfg.retrace_leg_min_points, 15.0)
        self.assertEqual(cfg.andy_retrace_min_fraction, 0.20)
        self.assertEqual(cfg.trigger_body_ratio, 0.50)
        self.assertEqual(cfg.trigger_body_expansion, 1.00)
        self.assertEqual(cfg.sweep_min_depth_points, 5.0)
        self.assertTrue(cfg.displacement_required)
        self.assertEqual(cfg.stop_cap_points, 80.0)

    def test_variant_b_same_entries_with_management(self):
        snap, now = scenario()
        a = evaluate_r8v2(snap, context={"now": now},
                          config=VARIANTS["V2.1-A"])["trade_plan"]
        b = evaluate_r8v2(snap, context={"now": now},
                          config=VARIANTS["V2.1-B"])["trade_plan"]
        self.assertEqual((a["entry"], a["stop"], a["target"]),
                         (b["entry"], b["stop"], b["target"]))
        self.assertEqual(b["partial_fraction"], 0.5)
        self.assertEqual(b["partial_r"], 2.0)
        self.assertEqual(b["be_after_r"], 2.0)

    def test_factor_metrics_logged_for_hypotheses(self):
        snap, now = scenario()
        plan = evaluate_r8v2(
            snap, context={"now": now},
            config=VARIANTS["V2.1-A"])["trade_plan"]
        metrics = plan["factor_metrics"]
        self.assertEqual(metrics["schema_version"], 13)
        trigger = metrics["displacement"]["trigger"]
        self.assertAlmostEqual(trigger["body_ratio"], 15 / 52)
        self.assertIsNotNone(trigger["expansion_multiple"])
        self.assertEqual(
            metrics["displacement"]["sweep_to_trigger_candles"], 2)
        context = metrics["direction_context"]
        self.assertIn(context["combined_agreement"],
                      ("AGREE", "AGAINST", "NEUTRAL"))
        self.assertIn("ema20", context["trend_1h"])
        self.assertIn("ema50", context["trend_4h"])
        self.assertAlmostEqual(
            metrics["entry_precision"]["entry_distance_points"], 30.1)
        self.assertEqual(metrics["stop"]["width_bucket"], "60-80")
        self.assertFalse(metrics["sweep"]["is_second_or_later_sweep"])
        self.assertEqual(
            metrics["session_timing"]["hour_bucket"], "10:00")
        self.assertEqual(metrics["zone"]["timeframe"], "1H")
        self.assertAlmostEqual(metrics["zone"]["size_points"], 30.0)
        self.assertIn("fresh_before_sweep", metrics["zone"])
        # Logging only: the frozen plan itself is unchanged.
        self.assertAlmostEqual(plan["entry"], 26960.1)
        self.assertAlmostEqual(plan["stop"], 26900.0)
        self.assertAlmostEqual(plan["target"], 27120.0)

    def test_comparator_factor_metrics_logged(self):
        snap, now = scenario(comparator=True)
        plan = evaluate_r8v2(
            snap, context={"now": now},
            config=VARIANTS["V2.1-C"])["trade_plan"]
        metrics = plan["factor_metrics"]
        self.assertEqual(metrics["zone"]["timeframe"], "5M")
        self.assertIsNotNone(
            metrics["displacement"]["confirmation"]["expansion_multiple"])
        self.assertEqual(
            metrics["session_timing"]["phase"], "ASIA")

    def test_no_origin_zone_still_triggers_continuation(self):
        # Phase 2 continuation: origin zone is logging-only.
        snap, now = scenario(with_zone=False)
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-A"])
        plan = result["trade_plan"]
        self.assertIsNotNone(plan)
        self.assertIn("CONTINUATION", plan["labels"])
        self.assertIn("ORIGIN_ZONE_NONE", plan["labels"])
        reasons = [e["reason"] for e in result["audit_events"]]
        self.assertIn("SWEEP_FLAGGED", reasons)

    def test_origin_zone_grade_logged(self):
        # Unfilled 15M FVG overlapping origin -> H7 grade 15M,
        # entry at the sweep regardless.
        snap, now = scenario(with_zone=False)
        snap["15M"] = snap["15M"] + [
            candle(at(8, 0), 26880, 26910, 26800, 26895),
            candle(at(8, 15), 26895, 27080, 26890, 26960),
            candle(at(8, 30), 26960, 27100, 26940, 26970),
        ]
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-A"])
        plan = result["trade_plan"]
        self.assertIsNotNone(plan)
        self.assertEqual(
            plan["factor_metrics"]["origin_zone_grade"], "15M")
        self.assertIn("ORIGIN_ZONE_15M", plan["labels"])
        self.assertEqual(
            plan["factor_metrics"]["zone"]["zone_grade"], "15M")

    def test_stop_cap_blocks(self):
        # Sweep peak +15 stop beyond 80pt cap blocks.
        snap, now = scenario(sweep_low=26800)
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-A"])
        self.assertIsNone(result["trade_plan"])
        reasons = [e["reason"] for e in result["audit_events"]]
        self.assertIn("STOP_TOO_WIDE", reasons)

    def test_no_short_cap(self):
        # Andy 17 Dec 2026: one-short-per-day cap removed.
        for name in ("V2.1-A", "V2.1-B", "V2.1-B2"):
            self.assertGreaterEqual(VARIANTS[name].max_shorts_per_day, 999)

    def test_no_cooldown_no_flip(self):
        # Andy 17 Dec 2026: inherited cooldown + no-flip removed.
        # G exception (22 Dec evening): 30m cooldown is part of
        # its backtested spec, own tower only.
        for name in VARIANTS:
            self.assertEqual(VARIANTS[name].cooldown_minutes,
                             30 if name == "V2.1-G" else 0)
            self.assertFalse(VARIANTS[name].no_flip_enabled)
        snap, now = scenario()
        # Entry 5 minutes ago (inside old 60-min cooldown) and the
        # origin traded opposite direction today: neither may block.
        result = evaluate_r8v2(
            snap, context={"now": now, "guards": {
                "last_entry_time": (now - timedelta(minutes=5)).isoformat(),
                "flipped_origins": [(26908.0, "SHORT"), (26915.0, "SHORT")]}},
            config=VARIANTS["V2.1-A"])
        self.assertIsNotNone(result["trade_plan"], result["audit_events"])
        reasons = [e["reason"] for e in result["audit_events"]]
        self.assertNotIn("COOLDOWN", reasons)
        self.assertNotIn("NO_FLIP", reasons)

    def test_london_entry_phase2(self):
        # Phase 2 (Andy, 14 Dec 2026): A/B/B2 enter in London too.
        snap, now = scenario(trigger_hour=18, trigger_minute=35)
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-A"])
        self.assertIsNotNone(result["trade_plan"])
        self.assertEqual(result["trade_plan"]["phase"],
                         "phase2-continuation-2026-12-14+ny-a-plus+trigger-timing+no-short-cap+max2losses+no-cooldown-noflip+variant-d-continuation+bias-compass+vwap-daytype-logging+daily-net-stop-3r+variant-e-tight-stop+extended-levels-trend-target+two-stage-asia-runner+ny-paused+holiday-london-pause+variant-f-fvg-limit+variant-f-pd-eq+plus1r-stop-lock+plus1r-lock-adef+variant-f-no-rr-floor+variant-f-pd-target+session-bias-gate+session-bias-early-gate+london-inherits-asia-bias+variant-g-session-continuation")
        reasons = [e["reason"] for e in result["audit_events"]]
        self.assertNotIn("LONDON_WOULD_BE", reasons)

    def test_settle_gap_no_entries(self):
        # 17:00-18:00 Brisbane settle gap: no A/B/B2 entries.
        snap, now = scenario(trigger_hour=17, trigger_minute=30)
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-A"])
        self.assertIsNone(result["trade_plan"])
        reasons = [e["reason"] for e in result["audit_events"]]
        self.assertIn("OUT_OF_SESSION", reasons)
        for event in result["audit_events"]:
            self.assertEqual(event["phase"],
                             "phase2-continuation-2026-12-14+ny-a-plus+trigger-timing+no-short-cap+max2losses+no-cooldown-noflip+variant-d-continuation+bias-compass+vwap-daytype-logging+daily-net-stop-3r+variant-e-tight-stop+extended-levels-trend-target+two-stage-asia-runner+ny-paused+holiday-london-pause+variant-f-fvg-limit+variant-f-pd-eq+plus1r-stop-lock+plus1r-lock-adef+variant-f-no-rr-floor+variant-f-pd-target+session-bias-gate+session-bias-early-gate+london-inherits-asia-bias+variant-g-session-continuation")

    def _shifted_to_ny(self, snap, now, hours=15):
        """Move only the sweep/trigger sequence to Tue 01:05
        Brisbane (NY); Monday Asia/London history stays put so
        Asia High/Low origins are the real Monday levels."""
        out = dict(snap)
        def shifted(rows):
            return [candle(datetime.fromisoformat(c["time"])
                           + timedelta(hours=hours),
                           c["open"], c["high"], c["low"], c["close"])
                    for c in rows]
        out["5M"] = snap["5M"][:-3] + shifted(snap["5M"][-3:])
        out["1M"] = shifted(snap["1M"])
        return out, now + timedelta(hours=hours)

    def test_ny_a_plus_entry(self):
        # NY A+ (Andy 14 Dec 23:56): zone present + RR>=2.5 = A+.
        # Entries paused by default 19 Dec; unpaused config proves
        # the A+ path still works when Andy re-enables it.
        snap, now = scenario(with_zone=True)
        snap, now = self._shifted_to_ny(snap, now)
        result = evaluate_r8v2(
            snap, context={"now": now},
            config=replace(VARIANTS["V2.1-A"],
                           ny_entries_paused=False))
        plan = result["trade_plan"]
        self.assertIsNotNone(plan, result["audit_events"])
        self.assertIn("NY_A_PLUS", plan["labels"])
        self.assertTrue(plan["ny_a_plus"]["is_a_plus"])
        self.assertGreaterEqual(plan["ny_a_plus"]["score"], 2)
        self.assertTrue(
            plan["ny_a_plus"]["criteria"]["origin_zone_present"])
        self.assertTrue(
            plan["ny_a_plus"]["criteria"]["planned_rr_ge_2_5"])

    def test_ny_not_a_plus_audited_no_signal(self):
        # No origin zone: at most RR criterion -> NY_NOT_A_PLUS
        # (unpaused config; paused default audits NY_PAUSED).
        snap, now = scenario(with_zone=False)
        snap, now = self._shifted_to_ny(snap, now)
        result = evaluate_r8v2(
            snap, context={"now": now},
            config=replace(VARIANTS["V2.1-A"],
                           ny_entries_paused=False))
        self.assertIsNone(result["trade_plan"])
        events = [e for e in result["audit_events"]
                  if e["reason"] == "NY_NOT_A_PLUS"]
        self.assertTrue(events, result["audit_events"])
        self.assertFalse(events[0]["ny_a_plus"]["is_a_plus"])
        self.assertIn("criteria", events[0]["ny_a_plus"])

    def test_ny_paused_audited_with_plan_levels(self):
        # Andy 19 Dec 2026: NY entries paused, logging kept.
        # Even an A+ setup audits NY_PAUSED, no signal.
        snap, now = scenario(with_zone=True)
        snap, now = self._shifted_to_ny(snap, now)
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-A"])
        self.assertIsNone(result["trade_plan"])
        events = [e for e in result["audit_events"]
                  if e["reason"] == "NY_PAUSED"]
        self.assertTrue(events, result["audit_events"])
        self.assertTrue(events[0]["ny_a_plus"]["is_a_plus"])
        for key in ("entry", "stop", "target", "planned_rr"):
            self.assertIsNotNone(events[0].get(key), key)
        self.assertIn("+ny-paused+holiday-london-pause", events[0]["phase"])

    def test_holiday_london_paused_audited_with_plan_levels(self):
        # Andy 20 Dec 2026 pre-freeze: Thu 24 & 31 Dec London
        # sessions paused, HOLIDAY_PAUSED logging, no signal.
        # Shift whole scenario to Thu 24 Dec 18:05 Brisbane.
        snap, now = scenario(with_zone=True)
        delta = timedelta(days=10, hours=8)
        def shifted(rows):
            return [candle(datetime.fromisoformat(c["time"]) + delta,
                           c["open"], c["high"], c["low"], c["close"])
                    for c in rows]
        snap = {k: (shifted(v) if isinstance(v, list) else v)
                for k, v in snap.items()}
        result = evaluate_r8v2(
            snap, context={"now": now + delta},
            config=VARIANTS["V2.1-A"])
        self.assertIsNone(result["trade_plan"], result["audit_events"])
        events = [e for e in result["audit_events"]
                  if e["reason"] == "HOLIDAY_PAUSED"]
        self.assertTrue(events, result["audit_events"])
        for key in ("entry", "stop", "target", "planned_rr"):
            self.assertIsNotNone(events[0].get(key), key)
        self.assertTrue(
            events[0]["phase"].endswith("+holiday-london-pause+variant-f-fvg-limit+variant-f-pd-eq+plus1r-stop-lock+plus1r-lock-adef+variant-f-no-rr-floor+variant-f-pd-target+session-bias-gate+session-bias-early-gate+london-inherits-asia-bias+variant-g-session-continuation"))
        # Same setup a week earlier (Thu 17 Dec London) is not
        # holiday-paused: no HOLIDAY_PAUSED audit.
        delta2 = timedelta(days=3, hours=8)
        snap2, now2 = scenario(with_zone=True)
        def shifted2(rows):
            return [candle(datetime.fromisoformat(c["time"]) + delta2,
                           c["open"], c["high"], c["low"], c["close"])
                    for c in rows]
        snap2 = {k: (shifted2(v) if isinstance(v, list) else v)
                 for k, v in snap2.items()}
        result2 = evaluate_r8v2(
            snap2, context={"now": now2 + delta2},
            config=VARIANTS["V2.1-A"])
        self.assertFalse(
            [e for e in result2["audit_events"]
             if e["reason"] == "HOLIDAY_PAUSED"],
            result2["audit_events"])

    def test_ny_settle_and_polling_window(self):
        # 00:30-00:45 settle: no entries; polling covers NY window.
        snap, now = scenario(with_zone=True)
        snap, now = self._shifted_to_ny(snap, now, hours=14.5)
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-A"])
        self.assertIsNone(result["trade_plan"])
        tue_1am = datetime(2026, 12, 15, 1, 0, tzinfo=BRISBANE)
        mon_1am = datetime(2026, 12, 14, 1, 0, tzinfo=BRISBANE)
        sat_1am = datetime(2026, 12, 19, 1, 0, tzinfo=BRISBANE)
        self.assertTrue(in_session(tue_1am))
        self.assertTrue(in_session(sat_1am))
        self.assertFalse(in_session(mon_1am))


    def test_short_mirror_higher_bar(self):
        snap, now = scenario()
        result = evaluate_r8v2(
            mirrored(snap), context={"now": now},
            config=VARIANTS["V2.1-A"])
        # Mirrored 1m-retrace short clears the 2.0R bar.
        plan = result["trade_plan"]
        self.assertIsNotNone(plan)
        self.assertEqual(plan["direction"], "SHORT")
        self.assertGreaterEqual(plan["planned_rr"], 2.0)

    def test_guards_block(self):
        snap, now = scenario()
        result = evaluate_r8v2(
            snap, context={"now": now, "guards": {"open_signal": True}},
            config=VARIANTS["V2.1-A"])
        self.assertIsNone(result["trade_plan"])
        reasons = [e["reason"] for e in result["audit_events"]]
        self.assertIn("OPEN_SIGNAL", reasons)

    def test_daily_net_stop_blocks_unlimited_trades(self):
        # Andy 18 Dec 2026 10:01: net -3R daily stop (09:00-09:00
        # Brisbane, wins offset) replaces max-2-losses; 4-loss
        # sanity backstop.  Trade count alone never blocks.
        for name in VARIANTS:
            self.assertGreaterEqual(VARIANTS[name].max_trades_per_day, 999)
            self.assertEqual(VARIANTS[name].max_losses_per_day, 4)
            self.assertEqual(VARIANTS[name].daily_net_stop_r, -3.0)
        snap, now = scenario()
        # Two losses but net above -3 (wins offset): still trades.
        result = evaluate_r8v2(
            snap, context={"now": now, "guards": {
                "opened_today": 9, "losses_today": 2,
                "daily_net_r": -2.10}},
            config=VARIANTS["V2.1-A"])
        self.assertIsNotNone(result["trade_plan"], result["audit_events"])
        # Net at -3: blocked, audit carries plan levels.
        result = evaluate_r8v2(
            snap, context={"now": now, "guards": {
                "opened_today": 9, "losses_today": 3,
                "daily_net_r": -3.15}},
            config=VARIANTS["V2.1-A"])
        self.assertIsNone(result["trade_plan"])
        blocked = [e for e in result["audit_events"]
                   if e["reason"] == "DAILY_NET_STOP"]
        self.assertTrue(blocked)
        self.assertIsNotNone(blocked[0].get("entry"))
        self.assertIsNotNone(blocked[0].get("stop"))
        self.assertIsNotNone(blocked[0].get("target"))
        # 4-loss backstop blocks even if net somehow above -3.
        result = evaluate_r8v2(
            snap, context={"now": now, "guards": {
                "opened_today": 9, "losses_today": 4,
                "daily_net_r": -1.0}},
            config=VARIANTS["V2.1-A"])
        self.assertIsNone(result["trade_plan"])
        reasons = [e["reason"] for e in result["audit_events"]]
        self.assertIn("MAX_LOSSES_DAY", reasons)

    def test_daily_net_r_dedupes_and_offsets(self):
        # A/B/B2 shared entry counts once on A basis; C/D separate;
        # wins offset; 09:00-09:00 trading day (00:20 London loss
        # belongs to prior trading day).
        now = at(20, 0)  # Monday 20:00 Brisbane
        def sig(sid, variant, entry, target, trig):
            return {"record_type": "signal", "signal_id": sid,
                    "variant": variant, "direction": "SHORT",
                    "entry": entry, "stop": entry + 35, "target": target,
                    "trigger_time": trig, "opened_at": trig}
        def out(sid, variant, r, closed):
            return {"record_type": "outcome", "signal_id": sid,
                    "variant": variant, "outcome_r": r, "closed_at": closed}
        t1 = at(10, 0).astimezone(timezone.utc).isoformat()
        t2 = at(12, 0).astimezone(timezone.utc).isoformat()
        rows = [
            sig("a1", "V2.1-A", 26100.4, 25719.05, t1),
            sig("b1", "V2.1-B", 26100.4, 25719.05, t1),
            sig("b21", "V2.1-B2", 26100.4, 25719.05, t1),
            out("a1", "V2.1-A", -1.05, t1),
            out("b1", "V2.1-B", -1.05, t1),
            out("b21", "V2.1-B2", -0.05, t1),
            sig("c1", "V2.1-C", 26100.4, 26065.4, t1),
            out("c1", "V2.1-C", 0.95, t2),
            sig("d1", "V2.1-D", 26200, 26500, t2),
            out("d1", "V2.1-D", -1.05, t2),
        ]
        self.assertAlmostEqual(daily_net_r(rows, now), -1.15)
        self.assertEqual(
            guards_for_variant(rows, "V2.1-A", now)["daily_net_r"], -1.15)
        # 00:20 same calendar day = prior trading day, excluded;
        # prior evening 20:00 = prior trading day too.
        early = at(0, 20).astimezone(timezone.utc).isoformat()
        rows += [sig("a0", "V2.1-A", 25800, 26000, early),
                 out("a0", "V2.1-A", -1.05, early)]
        self.assertAlmostEqual(daily_net_r(rows, now), -1.15)
        # But at 02:00 (NY), that 00:20 loss is same trading day.
        self.assertAlmostEqual(
            daily_net_r(rows, at(2, 0)), -1.05)
        start, end = trading_day_window(now)
        self.assertEqual((start.hour, end.hour), (9, 9))

    def test_losses_today_dedupes_variants(self):
        # A/B/B2 same entry = one loss (B2 breakeven beside A/B stop
        # still counts once); C separate entry = second loss; a win
        # and a lone breakeven do not count; yesterday does not count.
        now = at(20, 0)
        def sig(sid, variant, entry, target, trig):
            return {"record_type": "signal", "signal_id": sid,
                    "variant": variant, "direction": "SHORT",
                    "entry": entry, "stop": entry + 35, "target": target,
                    "trigger_time": trig, "opened_at": trig}
        def out(sid, variant, r, closed):
            return {"record_type": "outcome", "signal_id": sid,
                    "variant": variant, "outcome_r": r, "closed_at": closed}
        t1 = at(10, 0).astimezone(timezone.utc).isoformat()
        t2 = at(12, 0).astimezone(timezone.utc).isoformat()
        rows = [
            sig("a1", "V2.1-A", 26100.4, 25719.05, t1),
            sig("b1", "V2.1-B", 26100.4, 25719.05, t1),
            sig("b21", "V2.1-B2", 26100.4, 25719.05, t1),
            out("a1", "V2.1-A", -1.05, t1),
            out("b1", "V2.1-B", -1.05, t1),
            out("b21", "V2.1-B2", -0.05, t1),
        ]
        self.assertEqual(losses_today(rows, now), 1)
        # One loss + wins: still 1, guards carry it for every variant.
        rows += [sig("a2", "V2.1-A", 26000, 26200, t2),
                 out("a2", "V2.1-A", 2.36, t2),
                 sig("b22", "V2.1-B2", 25900, 26100, t2),
                 out("b22", "V2.1-B2", -0.11, t2)]
        self.assertEqual(losses_today(rows, now), 1)
        self.assertEqual(
            guards_for_variant(rows, "V2.1-C", now)["losses_today"], 1)
        # C separate losing entry = second loss.
        rows += [sig("c1", "V2.1-C", 26100.4, 26065.4, t1),
                 out("c1", "V2.1-C", -1.05, t2)]
        self.assertEqual(losses_today(rows, now), 2)
        # Yesterday's loss does not count today.
        y = (at(10, 0) - timedelta(days=1)).astimezone(
            timezone.utc).isoformat()
        rows += [sig("a0", "V2.1-A", 25800, 26000, y),
                 out("a0", "V2.1-A", -1.05, y)]
        self.assertEqual(losses_today(rows, now), 2)

    def test_news_sitout(self):
        snap, now = scenario()
        events = [{"title": "CPI m/m", "country": "USD", "impact": "High",
                   "when_utc": now.astimezone(timezone.utc).isoformat()}]
        result = evaluate_r8v2(
            snap, context={"now": now, "news_events": events},
            config=VARIANTS["V2.1-A"])
        self.assertIsNone(result["trade_plan"])
        reasons = [e["reason"] for e in result["audit_events"]]
        self.assertIn("NEWS_SITOUT", reasons)


class ComparatorTests(unittest.TestCase):
    def test_variant_c_fixed_1r(self):
        snap, now = scenario(comparator=True)
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-C"])
        self.assertEqual(result["state"], "TRIGGERED", result["audit_events"])
        plan = result["trade_plan"]
        self.assertEqual(plan["variant"], "V2.1-C")
        self.assertAlmostEqual(plan["planned_rr"], 1.0)
        self.assertGreaterEqual(
            abs(plan["dol_price"] - plan["entry"]),
            1.2 * plan["stop_width_points"])



class VariantDContinuationTests(unittest.TestCase):
    """Variant D (Andy 17 Dec 2026): strict displacement-close
    continuation entry, no retrace wait, 5th variant."""

    def _d_scenario(self):
        snap, now = scenario()
        # Real ADR20 ~850pts; synthetic daily ranges are tiny, so
        # widen them or the 0.25xADR leg cap blocks by construction.
        snap["Daily"] = [
            candle(datetime.fromisoformat(c["time"]), c["open"],
                   c["high"] + 400, c["low"] - 400, c["close"])
            for c in snap["Daily"]]
        return snap, now

    def test_variant_d_triggers_on_displacement_close(self):
        snap, now = self._d_scenario()
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-D"])
        plan = result["trade_plan"]
        self.assertIsNotNone(plan, result["audit_events"])
        self.assertEqual(plan["variant"], "V2.1-D")
        self.assertEqual(plan["direction"], "LONG")
        self.assertEqual(plan["entry_model"], "continuation_displacement")
        self.assertIn("CONTINUATION_TRIGGER", plan["labels"])
        self.assertIn("NO_RETRACE", plan["labels"])
        self.assertTrue(plan["phase"].endswith("+variant-d-continuation+bias-compass+vwap-daytype-logging+daily-net-stop-3r+variant-e-tight-stop+extended-levels-trend-target+two-stage-asia-runner+ny-paused+holiday-london-pause+variant-f-fvg-limit+variant-f-pd-eq+plus1r-stop-lock+plus1r-lock-adef+variant-f-no-rr-floor+variant-f-pd-target+session-bias-gate+session-bias-early-gate+london-inherits-asia-bias+variant-g-session-continuation"))
        # Entry at strict displacement close; stop beyond its
        # extreme +10 (26932-10), target next key level Asia High.
        self.assertAlmostEqual(plan["entry"], 26960.1)
        self.assertAlmostEqual(plan["stop"], 26922.0)
        self.assertAlmostEqual(plan["target"], 27120.0)
        self.assertGreaterEqual(plan["planned_rr"], 2.0)
        cont = plan["factor_metrics"]["continuation"]
        self.assertGreaterEqual(cont["body_ratio"], 0.65)
        self.assertGreaterEqual(cont["expansion_multiple"], 1.8)
        self.assertGreaterEqual(cont["close_location_fraction"], 0.8)

    def test_variant_d_weak_candle_no_trigger(self):
        snap, now = self._d_scenario()
        trig = at(10, 5)
        snap["5M"][-2] = candle(trig - timedelta(minutes=5),
                                26935, 26950, 26932, 26945)
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-D"])
        self.assertIsNone(result["trade_plan"])

    def test_variant_d_retrace_excluded(self):
        snap, now = self._d_scenario()
        trig = at(10, 5)
        snap["5M"][-3:] = [
            candle(trig - timedelta(minutes=15),
                   26940, 26942, 26915, 26935),   # sweep
            candle(trig - timedelta(minutes=10),
                   26935, 26995, 26932, 26975),   # leg up
            candle(trig - timedelta(minutes=5),
                   26975, 26980, 26965, 26970),   # >=20% retrace
        ]
        snap["5M"].append(candle(trig, 26965, 27000, 26962, 26995))
        result = evaluate_r8v2(
            snap, context={"now": now + timedelta(minutes=5)},
            config=VARIANTS["V2.1-D"])
        self.assertIsNone(result["trade_plan"], result["audit_events"])
        reasons = [e["reason"] for e in result["audit_events"]]
        self.assertIn("CONTINUATION_RETRACED", reasons)

    def test_variant_d_rr_floor_blocks(self):
        snap, now = self._d_scenario()
        for i, c in enumerate(snap["5M"]):
            if c["high"] > 27020:  # cap Asia High -> nearer target
                snap["5M"][i] = candle(
                    datetime.fromisoformat(c["time"]),
                    min(c["open"], 27010), 27020,
                    min(c["low"], 26990), min(c["close"], 27010))
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-D"])
        self.assertIsNone(result["trade_plan"])
        events = [e for e in result["audit_events"]
                  if e["reason"] == "RR_FLOOR"]
        self.assertTrue(events, result["audit_events"])
        self.assertLess(events[0]["planned_rr"], 2.0)
        self.assertIsNotNone(events[0].get("entry"))

    def test_variant_d_ny_a_plus_gate(self):
        snap, now = self._d_scenario()
        def shifted(rows):
            return [candle(datetime.fromisoformat(c["time"])
                           + timedelta(hours=15),
                           c["open"], c["high"], c["low"], c["close"])
                    for c in rows]
        snap["5M"] = snap["5M"][:-3] + shifted(snap["5M"][-3:])
        snap["1M"] = shifted(snap["1M"])
        result = evaluate_r8v2(
            snap, context={"now": now + timedelta(hours=15)},
            config=replace(VARIANTS["V2.1-D"],
                           ny_entries_paused=False))
        plan = result["trade_plan"]
        self.assertIsNotNone(plan, result["audit_events"])
        self.assertIn("NY_A_PLUS", plan["labels"])
        self.assertTrue(plan["ny_a_plus"]["is_a_plus"])

    def test_variant_d_loss_counts_toward_city_stop(self):
        # D is a different entry event: its loss counts separately
        # in losses_today / daily net (Andy 17-18 Dec).
        now = at(20, 0)
        t1 = at(10, 0).astimezone(timezone.utc).isoformat()
        rows = [
            {"record_type": "signal", "signal_id": "d1",
             "variant": "V2.1-D", "direction": "LONG", "entry": 26960.1,
             "stop": 26922.0, "target": 27120.0,
             "trigger_time": t1, "opened_at": t1},
            {"record_type": "outcome", "signal_id": "d1",
             "variant": "V2.1-D", "outcome_r": -1.05, "closed_at": t1},
        ]
        self.assertEqual(losses_today(rows, now), 1)
        self.assertEqual(
            guards_for_variant(rows, "V2.1-A", now)["losses_today"], 1)
        self.assertEqual(
            guards_for_variant(rows, "V2.1-D", now)["losses_today"], 1)


class BiasCompassTests(unittest.TestCase):
    """Bias compass (Andy 17 Dec 2026 18:48, voice): bias points
    the city at a direction, not a hard gate.  Aligned/neutral
    unchanged; counter-bias (combined 1H/4H AGAINST) needs
    RR>=3.0 plus second sweep / stacked DOL>=3 / BOS-confirmed,
    else BIAS_COUNTER_WEAK audit with plan levels.  C unchanged.
    """

    def _bearish_htf(self, snap):
        """Flip 1H+4H to a clear downtrend (wide ranges so ATR
        based caps/targets are undisturbed)."""
        out = dict(snap)
        for tf in ("1H", "4H"):
            rows = []
            for i, c in enumerate(snap[tf]):
                close = 27500 - 8 * i
                rows.append(candle(
                    datetime.fromisoformat(c["time"]),
                    close + 5, close + 120, close - 120, close))
            out[tf] = rows
        return out

    def test_counter_bias_weak_blocked_and_logged(self):
        # Scenario long is RR 2.66, stacked 1, no BOS, no second
        # sweep: against a bearish combined trend it is weak.
        snap, now = scenario()
        result = evaluate_r8v2(
            self._bearish_htf(snap), context={"now": now},
            config=VARIANTS["V2.1-A"])
        self.assertIsNone(result["trade_plan"], result["audit_events"])
        events = [e for e in result["audit_events"]
                  if e["reason"] == "BIAS_COUNTER_WEAK"]
        self.assertTrue(events, result["audit_events"])
        event = events[0]
        # Plan levels recorded so Saturday can score the block.
        self.assertAlmostEqual(event["entry"], 26960.1)
        self.assertAlmostEqual(event["stop"], 26900.0)
        self.assertAlmostEqual(event["target"], 27120.0)
        self.assertLess(event["planned_rr"], 3.0)
        compass = event["bias_compass"]
        self.assertEqual(compass["verdict"], "COUNTER_WEAK")
        self.assertEqual(compass["combined_agreement"], "AGAINST")
        self.assertEqual(compass["combined_trend"], "BEARISH")
        self.assertFalse(compass["criteria"]["planned_rr_ge_3"])
        self.assertTrue(event["phase"].endswith("+bias-compass+vwap-daytype-logging+daily-net-stop-3r+variant-e-tight-stop+extended-levels-trend-target+two-stage-asia-runner+ny-paused+holiday-london-pause+variant-f-fvg-limit+variant-f-pd-eq+plus1r-stop-lock+plus1r-lock-adef+variant-f-no-rr-floor+variant-f-pd-target+session-bias-gate+session-bias-early-gate+london-inherits-asia-bias+variant-g-session-continuation"))

    def test_counter_bias_strong_allowed(self):
        # Same counter-bias long, but Asia High / PDH / prior-week
        # high stack at the target and RR clears 3.0: dive allowed.
        snap, now = scenario()
        snap = self._bearish_htf(snap)
        snap["5M"] = [
            candle(datetime.fromisoformat(c["time"]), c["open"],
                   27180, c["low"], c["close"])
            if c["high"] == 27120 else c
            for c in snap["5M"]]
        daily = list(snap["Daily"])
        for idx, high in ((-1, 27184), (-3, 27186)):
            c = daily[idx]
            daily[idx] = candle(
                datetime.fromisoformat(c["time"]), c["open"], high,
                c["low"], c["close"])
        snap["Daily"] = daily
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-A"])
        plan = result["trade_plan"]
        self.assertIsNotNone(plan, result["audit_events"])
        self.assertGreaterEqual(plan["planned_rr"], 3.0)
        self.assertIn("BIAS_COUNTER_STRONG", plan["labels"])
        self.assertEqual(
            plan["bias_compass"]["verdict"], "COUNTER_STRONG")
        self.assertTrue(
            plan["bias_compass"]["criteria"]["stacked_dol_ge3"])

    def test_bias_aligned_unchanged(self):
        # Default scenario: combined trend bullish, long agrees;
        # RR 2.66 (< 3.0) still triggers exactly as before.
        snap, now = scenario()
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-A"])
        plan = result["trade_plan"]
        self.assertIsNotNone(plan, result["audit_events"])
        self.assertLess(plan["planned_rr"], 3.0)
        self.assertEqual(plan["bias_compass"]["verdict"], "ALIGNED")
        reasons = [e["reason"] for e in result["audit_events"]]
        self.assertNotIn("BIAS_COUNTER_WEAK", reasons)

    def test_comparator_c_unchanged_counter_bias(self):
        # C stays pure R8: counter-bias comparator long (RR 1.0)
        # still triggers, no compass applied.
        snap, now = scenario(comparator=True)
        result = evaluate_r8v2(
            self._bearish_htf(snap), context={"now": now},
            config=VARIANTS["V2.1-C"])
        plan = result["trade_plan"]
        self.assertIsNotNone(plan, result["audit_events"])
        self.assertEqual(plan["variant"], "V2.1-C")
        self.assertIsNone(plan["bias_compass"])
        reasons = [e["reason"] for e in result["audit_events"]]
        self.assertNotIn("BIAS_COUNTER_WEAK", reasons)

class VwapDaytypeTests(unittest.TestCase):
    """VWAP + day-type + structure bias (Andy 17 Dec 18:53):
    logging only, H2 sub-fields, never gates."""

    def test_vwap_daytype_fields_on_plan_and_audit(self):
        snap, now = scenario()
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-A"])
        plan = result["trade_plan"]
        self.assertIsNotNone(plan, result["audit_events"])
        # Logging only: frozen plan unchanged.
        self.assertAlmostEqual(plan["entry"], 26960.1)
        vd = plan["factor_metrics"]["direction_context"]["vwap_daytype"]
        self.assertTrue(vd["available"])
        self.assertEqual(vd["session"], "ASIA")
        daily = vd["vwap"]["daily"]
        self.assertTrue(daily["available"])
        self.assertEqual(daily["method"], "TICK_VOLUME")
        self.assertGreater(daily["bars"], 4)
        self.assertAlmostEqual(
            daily["price_minus_vwap_points"],
            plan["entry"] - daily["vwap"])
        self.assertIn(daily["position"], ("ABOVE", "BELOW", "AT"))
        self.assertIsNotNone(daily["pct_closes_above_vwap"])
        self.assertIn("slope_30m_points", daily)
        self.assertTrue(vd["vwap"]["session"]["available"])
        self.assertIn(vd["day_type"]["label"],
                      ("TREND_UP", "TREND_DOWN", "RANGE", "NEUTRAL"))
        self.assertIn("directional_efficiency", vd["day_type"])
        self.assertIn(vd["daily_bias"]["bias"],
                      ("LONG", "SHORT", "NEUTRAL"))
        self.assertIn("votes", vd["daily_bias"])
        self.assertIn(vd["structure_bias"]["combined"],
                      ("BULLISH", "BEARISH", "CONFLICT", "NEUTRAL"))
        self.assertIn("high_sequence",
                      vd["structure_bias"]["trend_1h"])
        self.assertTrue(
            plan["phase"].endswith("+vwap-daytype-logging+daily-net-stop-3r+variant-e-tight-stop+extended-levels-trend-target+two-stage-asia-runner+ny-paused+holiday-london-pause+variant-f-fvg-limit+variant-f-pd-eq+plus1r-stop-lock+plus1r-lock-adef+variant-f-no-rr-floor+variant-f-pd-target+session-bias-gate+session-bias-early-gate+london-inherits-asia-bias+variant-g-session-continuation"))
        # Audit events carry it too (sweep flags scoreable).
        self.assertTrue(result["audit_events"])
        for event in result["audit_events"]:
            self.assertIn("vwap_daytype", event)
            self.assertTrue(event["vwap_daytype"]["available"])

    def test_trend_day_and_structure_bias(self):
        # Steady Asia grind up all session: trend day + bullish
        # structure should be labelled, entry still fires.
        snap, now = scenario(trigger_hour=14, trigger_minute=5)
        five = []
        t = at(0, 30)
        while t < at(7, 0):
            five.append(candle(t, 26480, 26490, 26460, 26482))
            t += timedelta(minutes=5)
        price = 26500.0
        t = at(9, 0)
        while t < at(13, 50):
            five.append(candle(t, price, price + 18, price - 4,
                               price + 14))
            price += 14
            t += timedelta(minutes=5)
        # Sweep Asia Low (session low ~26496) then displacement.
        five.append(candle(at(13, 50), price, price + 6, 26490,
                           price - 10))
        five.append(candle(at(13, 55), price - 10, price + 40,
                           price - 14, price + 30))
        five.append(candle(at(14, 5), price + 30, price + 60,
                           price + 8, price + 40))
        snap["5M"] = five
        snap["1M"] = [
            candle(at(13, 56), price - 10, price + 40, price - 14,
                   price + 30),
            candle(at(14, 3), price + 30, price + 60, price + 28,
                   price + 55),
            candle(at(14, 4), price + 40, price + 58, price + 15,
                   price + 20),
            candle(at(14, 5), price + 5, price + 45, price + 3,
                   price + 35),
        ]
        # 1H HH/HL staircase.
        # Rising zigzag: fractal swing highs/lows step up (HH/HL).
        snap["1H"] = []
        for i in range(30):
            base = 26000 + 40 * (i // 5) + (0, 30, 60, 30, 0)[i % 5]
            snap["1H"].append(candle(
                at(0) - timedelta(hours=30 - i),
                base, base + 10, base - 10, base))
        snap["current_price"] = {
            "bid": price + 40, "ask": price + 40.1, "spread": 0.1}
        result = evaluate_r8v2(
            snap, context={"now": at(14, 10)},
            config=VARIANTS["V2.1-A"])
        events = result["audit_events"]
        self.assertTrue(events, result)
        vd = events[0]["vwap_daytype"]
        self.assertEqual(vd["day_type"]["label"], "TREND_UP", vd)
        self.assertEqual(vd["daily_bias"]["bias"], "LONG", vd)
        self.assertEqual(
            vd["structure_bias"]["trend_1h"]["bias"], "BULLISH", vd)
        self.assertEqual(
            vd["structure_bias"]["trend_1h"]["high_sequence"], "HH")
        self.assertEqual(
            vd["structure_bias"]["trend_1h"]["low_sequence"], "HL")
        self.assertEqual(vd["vwap"]["daily"]["position"], "ABOVE")

    def test_news_manual_comments_and_stale(self):
        from execution.news_calendar import (
            get_high_impact_events, load_manual_events)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            (root / "data" / "news_events.csv").write_text(
                "title,country,date,time,impact,forecast,previous\n"
                "# CPI m/m,USD,2026-12-10,13:30,High,0.3%,0.2%\n"
                "Core PCE Price Index m/m,USD,2026-12-23,13:30,"
                "High,0.3%,0.3%\n")
            events = load_manual_events(root)
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["title"],
                             "Core PCE Price Index m/m")
            result = get_high_impact_events(
                root, now=datetime(2026, 12, 17, 9, 0,
                                   tzinfo=timezone.utc))
            # Feed unreachable in tests or manual: either way the
            # commented CPI example must never appear.
            titles = [e["title"] for e in result["events"]]
            self.assertNotIn("# CPI m/m", titles)
            # All-past manual file reads stale.
            (root / "data" / "news_events.csv").write_text(
                "title,country,date,time,impact,forecast,previous\n"
                "CPI m/m,USD,2026-12-10,13:30,High,0.3%,0.2%\n")
            import execution.news_calendar as nc
            original = nc.fetch_calendar_xml
            nc.fetch_calendar_xml = lambda *a, **k: None
            nc._CACHE.update(
                {"events": [], "fetched_at": 0.0,
                 "source": "unavailable"})
            try:
                result = get_high_impact_events(
                    root, now=datetime(2026, 12, 17, 9, 0,
                                       tzinfo=timezone.utc))
            finally:
                nc.fetch_calendar_xml = original
                nc._CACHE.update(
                    {"events": [], "fetched_at": 0.0,
                     "source": "unavailable"})
            self.assertEqual(result["source"], "manual")
            self.assertTrue(result["stale"])


    def test_inverse_bias_synthetic_dxy(self):
        # No VIX/DXY instrument on OANDA practice: DXY replicated
        # from basket, VIX honestly unavailable + ES vol proxy.
        snap, now = scenario()
        components = {}
        bases = {"EUR_USD": 1.07, "USD_JPY": 162.0, "GBP_USD": 1.27,
                 "USD_CAD": 1.44, "USD_SEK": 10.6, "USD_CHF": 0.87}
        for instrument, base in bases.items():
            rows = []
            t = at(0, 30)
            i = 0
            while t <= at(10, 5):
                # EUR/GBP fall, USD pairs rise: DXY up all session.
                drift = (-0.0001 if instrument in
                         ("EUR_USD", "GBP_USD") else 0.0001) * base * i
                price = base + drift
                rows.append(candle(t, price, price * 1.0001,
                                   price * 0.9999, price))
                t += timedelta(minutes=5)
                i += 1
            components[instrument] = rows
        snap["dxy_components"] = components
        snap["dxy_source"] = "synthetic test"
        snap["spx500_5m"] = [
            candle(at(0, 30) + timedelta(minutes=5 * i),
                   6000 + i, 6005 + i, 5995 + i, 6002 + i)
            for i in range(120)]
        result = evaluate_r8v2(
            snap, context={"now": now}, config=VARIANTS["V2.1-A"])
        plan = result["trade_plan"]
        self.assertIsNotNone(plan, result["audit_events"])
        inverse = plan["factor_metrics"]["es_concordance"]["inverse_bias"]
        self.assertFalse(inverse["vix"]["available"])
        self.assertTrue(inverse["vix"]["proxy_available"])
        dxy = inverse["dxy"]
        self.assertTrue(dxy["available"], dxy)
        self.assertTrue(dxy["synthetic"])
        self.assertEqual(dxy["session_direction"], "UP", dxy)
        self.assertEqual(dxy["implied_nasdaq_bias"], "SHORT")
        self.assertFalse(dxy["agree_with_direction"])  # long entry
        self.assertIn("DXY_AGAINST", plan["labels"])
        # Logging only: plan unchanged.
        self.assertAlmostEqual(plan["entry"], 26960.1)


class JournalManagementTests(unittest.TestCase):
    def test_partial_and_breakeven_outcome(self):
        signal = {
            "variant": "V2.1-B", "tower": "nasdaq", "direction": "LONG",
            "opened_at": "2026-12-14T00:00:00+00:00",
            "entry": 100.0, "stop": 90.0, "target": 130.0,
            "dol_price": 130.0, "partial_fraction": 0.5,
            "partial_r": 2.0, "be_after_r": 2.0,
        }
        start = datetime(2026, 12, 14, 10, 5, tzinfo=BRISBANE)
        candles = [
            candle(start, 100, 121, 99, 118),               # +2R partial
            candle(start + timedelta(minutes=5), 118, 119, 99, 105),
        ]                                                   # BE stop
        outcome = shadow_journal.evaluate_shadow_outcome(signal, candles)
        self.assertTrue(outcome["partial_taken"])
        self.assertEqual(outcome["close_reason"], "BE_STOP_HIT")
        # 0.5 x +2R partial + 0.5 x 0R runner - 0.05 slippage.
        self.assertAlmostEqual(outcome["outcome_r"], 0.95)

    def test_factor_metrics_survive_journal_and_summary(self):
        snap, now = scenario()
        plan = evaluate_r8v2(
            snap, context={"now": now},
            config=VARIANTS["V2.1-A"])["trade_plan"]
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "shadow.jsonl"
            record, created = shadow_journal.log_signal(
                {**plan, "tower": "nasdaq"}, log, now=now)
            self.assertTrue(created)
            self.assertEqual(
                record["factor_metrics"]["schema_version"], 13)
            shadow_journal.log_outcome({
                "signal_id": record["signal_id"],
                "variant": "V2.1-A", "tower": "nasdaq",
                "direction": "LONG", "outcome_r": 2.5,
                "would_have_reached_dol": True,
            }, log, now=now)
            summary = shadow_journal.summarise(log)
            factors = summary["variants"]["V2.1-A"]["factors"]
            self.assertEqual(
                factors["stop_width"]["60-80"]["closed"], 1)
            self.assertEqual(
                factors["session_hour"]["10:00"]["wins"], 1)
            self.assertIn("displacement_expansion", factors)
            self.assertIn("direction_context", factors)
            self.assertIn("zone_freshness", factors)

    def test_invalidation_dedupe(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "shadow.jsonl"
            event = {"variant": "V2.1-A", "tower": "nasdaq",
                     "direction": "LONG", "reason": "NO_FVG_ZONE",
                     "origin_label": "ASIA LOW", "origin_price": 26930,
                     "sweep_time": "2026-12-14T00:00:00+00:00",
                     "trigger_time": "2026-12-14T00:05:00+00:00"}
            _r, created = shadow_journal.log_invalidation(event, log)
            _r, again = shadow_journal.log_invalidation(event, log)
            self.assertTrue(created)
            self.assertFalse(again)
            self.assertEqual(len(shadow_journal.read_records(log)), 1)


class ShadowGateTests(unittest.TestCase):
    def _evaluator(self, root, state):
        state_file = root / "watch.json"
        state_file.write_text(json.dumps(state))
        snap, now = scenario()

        def engine(_snap, _ctx, config):
            return {"state": "WAITING", "trade_plan": None,
                    "audit_events": [], "labels": []}

        return ShadowEvaluator(
            log_path=root / "shadow.jsonl", state_file=state_file,
            fetchers={"nasdaq": lambda: snap}, engine=engine,
            now_fn=lambda: now, sleep=lambda _s: None,
            news_events_fn=lambda _now: [])

    def test_shadow_on_runs_despite_city_hold(self):
        with tempfile.TemporaryDirectory() as tmp:
            evaluator = self._evaluator(
                Path(tmp),
                {"city_on": False, "city_hold": True, "shadow_on": True})
            self.assertEqual(evaluator.poll_once()["status"], "OK")

    def test_shadow_off_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            evaluator = self._evaluator(
                root, {"city_on": True, "city_hold": False})
            self.assertEqual(evaluator.poll_once()["status"], "SHADOW_OFF")
            on, _reason = read_shadow_state(root / "watch.json")
            self.assertFalse(on)


if __name__ == "__main__":
    unittest.main()


class VariantETightStopTests(unittest.TestCase):
    """Variant E (Andy 18 Dec 2026 10:12): A entries, stop beyond
    retrace extreme +10 instead of sweep peak +15."""

    def test_variant_e_tighter_stop_same_entry(self):
        snap, now = scenario()
        a = evaluate_r8v2(snap, context={"now": now},
                          config=VARIANTS["V2.1-A"])["trade_plan"]
        e = evaluate_r8v2(snap, context={"now": now},
                          config=VARIANTS["V2.1-E"])["trade_plan"]
        self.assertIsNotNone(a); self.assertIsNotNone(e)
        self.assertEqual(e["variant"], "V2.1-E")
        self.assertAlmostEqual(e["entry"], a["entry"])
        self.assertAlmostEqual(e["target"], a["target"])
        self.assertLess(e["stop_width_points"], a["stop_width_points"])
        self.assertGreater(e["planned_rr"], a["planned_rr"])
        self.assertIn("TIGHT_STOP", e["labels"])
        self.assertTrue(e["phase"].endswith("+variant-e-tight-stop+extended-levels-trend-target+two-stage-asia-runner+ny-paused+holiday-london-pause+variant-f-fvg-limit+variant-f-pd-eq+plus1r-stop-lock+plus1r-lock-adef+variant-f-no-rr-floor+variant-f-pd-target+session-bias-gate+session-bias-early-gate+london-inherits-asia-bias+variant-g-session-continuation"))

    def test_variant_e_counts_once_with_a_in_net(self):
        now = at(20, 0)
        t1 = at(10, 0).astimezone(timezone.utc).isoformat()
        rows = []
        for vid, var, stop in (("a1", "V2.1-A", 26900.0),
                               ("e1", "V2.1-E", 26940.0)):
            rows.append({"record_type": "signal", "signal_id": vid,
                         "variant": var, "direction": "LONG",
                         "entry": 26960.0, "stop": stop,
                         "target": 27120.0, "trigger_time": t1,
                         "opened_at": t1})
            rows.append({"record_type": "outcome", "signal_id": vid,
                         "variant": var, "outcome_r": -1.05,
                         "closed_at": t1})
        from execution.shadow_evaluator import daily_net_r
        self.assertEqual(daily_net_r(rows, now), -1.05)
        self.assertEqual(losses_today(rows, now), 1)


class SessionBiasEarlyGateTests(unittest.TestCase):
    """Early layer (Andy 22 Dec 2026 evening): from 60m a strong
    session read (|score|>=4) blocks counter entries; weak 2-3
    vote reads (opening-sweep fake) stay ungated until 120m."""

    def _bias(self, n_candles, step=-30.0):
        from agents.r8v2_engine import _Engine
        eng = _Engine.__new__(_Engine)
        eng.config = VARIANTS["V2.1-A"]
        start = MONDAY.replace(hour=9, minute=0)
        cs = []
        price = 28000.0
        for i in range(n_candles):
            o = price
            c = price + step
            cs.append({"_start": start + timedelta(minutes=15 * i),
                       "open": o, "high": max(o, c) + 2,
                       "low": min(o, c) - 2, "close": c,
                       "tick_volume": 100})
            price = c
        eng.c15 = cs
        eng.trigger = {"_start": cs[-1]["_start"]}
        eng.trigger_local = cs[-1]["_start"]
        eng.session_day = MONDAY.date()
        eng._structure_bias = lambda candles, sign: {"bias": "BEARISH"}
        return eng._session_bias(+1)  # long into bearish session

    def test_strong_read_early_gate_active_60_to_120(self):
        sb = self._bias(6)  # last candle 10:15, 75m in
        self.assertLessEqual(sb["score"], -4, sb)
        self.assertEqual(sb["verdict"], "COUNTER")
        self.assertTrue(sb["early_gate_active"], sb)
        self.assertFalse(sb["gate_active"], sb)

    def test_strong_read_before_60_not_gated(self):
        sb = self._bias(4)  # 09:45, 45m in
        self.assertFalse(sb["early_gate_active"], sb)
        self.assertFalse(sb["gate_active"], sb)

    def test_weak_read_early_not_gated(self):
        sb = self._bias(6, step=-6.0)  # slow drift, weak score
        self.assertGreater(sb["score"], -4, sb)
        self.assertFalse(sb["early_gate_active"], sb)

    def test_after_120_normal_gate_not_early(self):
        sb = self._bias(10)  # 11:15, 135m in
        self.assertTrue(sb["gate_active"], sb)
        self.assertFalse(sb["early_gate_active"], sb)


class LondonInheritsAsiaBiasTests(unittest.TestCase):
    """London inherits Asia (Andy 22 Dec 2026 evening): strong
    Asia final score gates counter-Asia London entries for the
    first 60m (SESSION_BIAS_COUNTER_INHERITED); decayed carry
    logged only; London own early/120m gates unchanged."""

    def _bias(self, sign=+1, asia_step=-30.0, london_candles=2,
              london_step=+5.0, trigger_minute=None):
        from agents.r8v2_engine import _Engine
        eng = _Engine.__new__(_Engine)
        eng.config = VARIANTS["V2.1-A"]
        cs = []
        price = 29000.0
        start = MONDAY.replace(hour=9, minute=0)
        for i in range(36):  # Asia 09:00-17:45
            o, c = price, price + asia_step
            cs.append({"_start": start + timedelta(minutes=15 * i),
                       "open": o, "high": max(o, c) + 2,
                       "low": min(o, c) - 2, "close": c,
                       "tick_volume": 100})
            price = c
        london_start = MONDAY.replace(hour=18, minute=0)
        for i in range(london_candles):
            o, c = price, price + london_step
            cs.append({"_start": london_start
                       + timedelta(minutes=15 * i),
                       "open": o, "high": max(o, c) + 2,
                       "low": min(o, c) - 2, "close": c,
                       "tick_volume": 100})
            price = c
        eng.c15 = cs
        last = cs[-1]["_start"]
        eng.trigger = {"_start": last}
        # trigger_local is the 5m trigger close; default 5m
        # after the last 15m candle start.
        eng.trigger_local = last + timedelta(
            minutes=5 if trigger_minute is None else trigger_minute)
        eng.session_day = MONDAY.date()
        eng._structure_bias = lambda candles, sign: {
            "bias": "BEARISH" if asia_step < 0 else "BULLISH"}
        return eng._session_bias(sign)

    def test_strong_asia_gates_counter_london_first_hour(self):
        sb = self._bias(sign=+1)  # long vs bearish Asia, ~20m in
        self.assertLessEqual(sb["asia_final_score"], -4, sb)
        self.assertEqual(sb["inherited_verdict"], "COUNTER")
        self.assertTrue(sb["inherited_gate_active"], sb)
        self.assertLess(sb["inherited_carry"], 0, sb)
        self.assertIsNotNone(sb["effective_score"], sb)

    def test_aligned_london_not_inherited_counter(self):
        sb = self._bias(sign=-1)  # short with bearish Asia
        self.assertEqual(sb["inherited_verdict"], "ALIGNED")
        self.assertTrue(sb["inherited_gate_active"], sb)

    def test_inherited_gate_ends_at_60m(self):
        # Last London candle 19:00 start, trigger close 19:05:
        # 65m in, inherited gate off, own gates decide.
        sb = self._bias(sign=+1, london_candles=5)
        self.assertGreaterEqual(sb["minutes"], 60, sb)
        self.assertFalse(sb["inherited_gate_active"], sb)
        self.assertLessEqual(sb["asia_final_score"], -4, sb)

    def test_weak_asia_does_not_gate(self):
        sb = self._bias(sign=+1, asia_step=-0.5)  # drift, weak
        self.assertGreater(sb["asia_final_score"], -4, sb)
        self.assertFalse(sb["inherited_gate_active"], sb)

    def test_inherited_gate_before_london_own_read_forms(self):
        # One London 15m candle: own read unavailable (<2), but
        # Asia final is known and the inherited gate applies.
        sb = self._bias(sign=+1, london_candles=1)
        self.assertTrue(sb["inherited_gate_active"], sb)
        self.assertEqual(sb["inherited_verdict"], "COUNTER")
        self.assertEqual(sb["effective_score"],
                         sb["inherited_carry"])

    def test_carry_decays_with_london_minutes(self):
        early = self._bias(sign=+1, london_candles=2)
        late = self._bias(sign=+1, london_candles=9)  # ~20:05
        self.assertLess(abs(late["inherited_carry"]),
                        abs(early["inherited_carry"]))

    def test_after_midnight_london_start_is_session_day_1800(self):
        from agents.r8v2_engine import _Engine
        eng = _Engine.__new__(_Engine)
        eng.config = VARIANTS["V2.1-A"]
        cs = []
        price = 29000.0
        start = MONDAY.replace(hour=9, minute=0)
        for i in range(36 + 24):  # Asia + London to 23:45
            o, c = price, price - 10.0
            cs.append({"_start": start + timedelta(minutes=15 * i),
                       "open": o, "high": max(o, c) + 2,
                       "low": min(o, c) - 2, "close": c,
                       "tick_volume": 100})
            price = c
        eng.c15 = cs
        eng.trigger = {"_start": MONDAY.replace(hour=23, minute=55)}
        eng.trigger_local = (MONDAY + timedelta(days=1)).replace(
            hour=0, minute=10)
        eng.session_day = MONDAY.date()  # prior Asia/London day
        eng._structure_bias = lambda candles, sign: {
            "bias": "BEARISH"}
        sb = eng._session_bias(+1)
        self.assertEqual(sb["session"], "LONDON", sb)
        self.assertAlmostEqual(sb["minutes"], 370.0, delta=1.0)
        self.assertTrue(sb["gate_active"], sb)
        self.assertFalse(sb["inherited_gate_active"], sb)
