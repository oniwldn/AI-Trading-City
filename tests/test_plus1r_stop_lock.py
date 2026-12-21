""" +1R stop-lock tests (Andy 22 Dec 2026 00:19; allocation
01:49 keeps lock on A/D/E/F, off B/B2/C).

Rule: first 5M candle CLOSE past +1R locks stop AT +1R from the
next candle; wick past +1R does not arm; floor only (runner/F
may tighten past it, never loosen); B/B2/C never arm and keep
pre-lock management; pre-deploy closes never arm retroactively.
"""

import unittest
from datetime import datetime, timedelta, timezone

from execution import shadow_journal

T0 = datetime(2026, 12, 22, 0, 0, tzinfo=timezone.utc)


def candle(i, open_, high, low, close, base=T0):
    start = base + timedelta(minutes=5 * i)
    return {"time": start.isoformat(), "open": open_, "high": high,
            "low": low, "close": close,
            "bid_open": open_, "bid_high": high, "bid_low": low,
            "bid_close": close, "ask_open": open_, "ask_high": high,
            "ask_low": low, "ask_close": close, "tick_volume": 100}


def signal(**kw):
    base = {"signal_id": "SH-test", "variant": "V2.1-A",
            "direction": "LONG", "entry": 100.0, "stop": 90.0,
            "target": 130.0,
            "trigger_time": T0.isoformat(),
            "plus1r_lock_from": T0.isoformat()}
    base.update(kw)
    return base


class Plus1RLockTest(unittest.TestCase):
    def test_long_close_past_1r_locks_at_1r(self):
        out = shadow_journal.evaluate_shadow_outcome(signal(), [
            candle(0, 100, 112, 99, 111),    # close past +1R=110
            candle(1, 111, 112, 109, 110.5),  # pullback into lock
        ])
        self.assertEqual(out["close_reason"], "PLUS1R_LOCK_HIT")
        self.assertEqual(out["exit_price"], 110.0)
        self.assertAlmostEqual(out["gross_r"], 1.0)
        self.assertAlmostEqual(out["outcome_r"], 0.95)
        self.assertTrue(out["plus1r_lock_armed"])

    def test_wick_only_does_not_arm(self):
        out = shadow_journal.evaluate_shadow_outcome(signal(), [
            candle(0, 100, 115, 99, 105),  # wick past, close inside
            candle(1, 105, 106, 89, 92),   # original stop
        ])
        self.assertEqual(out["close_reason"], "STOP_HIT")
        self.assertFalse(out["plus1r_lock_armed"])
        self.assertAlmostEqual(out["outcome_r"], -1.05)

    def test_short_mirror(self):
        out = shadow_journal.evaluate_shadow_outcome(
            signal(direction="SHORT", stop=110.0, target=70.0), [
                candle(0, 100, 101, 88, 89),   # close past +1R=90
                candle(1, 89, 91, 88, 90.5),   # retrace into lock
            ])
        self.assertEqual(out["close_reason"], "PLUS1R_LOCK_HIT")
        self.assertEqual(out["exit_price"], 90.0)
        self.assertAlmostEqual(out["outcome_r"], 0.95)

    def test_b_no_lock_partial_be_management_unchanged(self):
        # Allocation: lock hurt B (+4.24 -> +0.66 backtest), off.
        out = shadow_journal.evaluate_shadow_outcome(
            signal(variant="V2.1-B", partial_fraction=0.5,
                   partial_r=2.0, be_after_r=2.0), [
                candle(0, 100, 112, 99, 111),   # close past +1R
                candle(1, 111, 121, 110.5, 119),  # partial+BE trigger
                candle(2, 119, 120, 99, 105),   # runner stops at BE
            ])
        self.assertFalse(out["plus1r_lock_enabled"])
        self.assertFalse(out["plus1r_lock_armed"])
        self.assertTrue(out["partial_taken"])
        self.assertEqual(out["close_reason"], "BE_STOP_HIT")
        self.assertEqual(out["exit_price"], 100.0)
        self.assertAlmostEqual(out["gross_r"], 1.0)  # .5*2R + .5*0

    def test_b2_no_lock_external_be_management_unchanged(self):
        # Allocation: lock clipped B2 runners (+8.00 -> -9.23), off.
        out = shadow_journal.evaluate_shadow_outcome(
            signal(variant="V2.1-B2", be_mode="EXTERNAL_LEVEL",
                   be_external_level={"price": 115.0}), [
                candle(0, 100, 112, 99, 111),   # close past +1R
                candle(1, 111, 116, 110.5, 112),  # B2 BE trigger
                candle(2, 112, 113, 99, 105),   # stops at BE, not lock
            ])
        self.assertFalse(out["plus1r_lock_enabled"])
        self.assertFalse(out["plus1r_lock_armed"])
        self.assertTrue(out["be_external_taken"])
        self.assertEqual(out["close_reason"], "BE_STOP_HIT")
        self.assertEqual(out["exit_price"], 100.0)
        self.assertAlmostEqual(out["outcome_r"], -0.05)

    def test_runner_extension_never_loosens_lock(self):
        out = shadow_journal.evaluate_shadow_outcome(
            signal(target=140.0,
                   nearest_level={"price": 120.0},
                   trend_runner={"enabled": True, "levels": [
                       {"price": 120.0, "label": "L1"},
                       {"price": 140.0, "label": "L2"}]}), [
                candle(0, 100, 112, 99, 111),   # arm lock 110
                candle(1, 111, 121, 110.5, 119),  # partial, extend
                candle(2, 119, 120, 109, 112),
            ])
        self.assertEqual(out["exit_price"], 110.0)
        self.assertAlmostEqual(out["gross_r"], 1.5)

    def test_f_trail_floor_is_plus1r_once_armed(self):
        out = shadow_journal.evaluate_shadow_outcome(
            signal(variant="V2.1-F",
                   fvg_limit={"trail_be_r": 1.0,
                              "trail_buffer_points": 10.0,
                              "trail_levels": [{"price": 115.0,
                                                "label": "PDH"}]}), [
                candle(0, 100, 112, 99, 111),   # F BE + lock arm 110
                candle(1, 111, 116, 110.5, 112),  # anchor 105 < floor
                candle(2, 112, 113, 109, 110.5),
            ])
        self.assertEqual(out["close_reason"], "PLUS1R_LOCK_HIT")
        self.assertEqual(out["exit_price"], 110.0)

    def test_c_fixed_1to1_target_exits_first(self):
        out = shadow_journal.evaluate_shadow_outcome(
            signal(variant="V2.1-C", target=110.0), [
                candle(0, 100, 111, 99, 110.5),
            ])
        self.assertEqual(out["close_reason"], "TARGET_HIT")
        self.assertEqual(out["exit_price"], 110.0)
        self.assertAlmostEqual(out["outcome_r"], 0.95)

    def test_lock_arms_for_adef_only(self):
        for variant in ("V2.1-A", "V2.1-D", "V2.1-E", "V2.1-F"):
            out = shadow_journal.evaluate_shadow_outcome(
                signal(variant=variant), [
                    candle(0, 100, 112, 99, 111),
                    candle(1, 111, 112, 109, 110.5)])
            self.assertTrue(out["plus1r_lock_enabled"], variant)
            self.assertEqual(out["close_reason"],
                             "PLUS1R_LOCK_HIT", variant)
        for variant in ("V2.1-B", "V2.1-B2", "V2.1-C"):
            out = shadow_journal.evaluate_shadow_outcome(
                signal(variant=variant), [
                    candle(0, 100, 112, 99, 111),
                    candle(1, 111, 112, 89, 92)])
            self.assertFalse(out["plus1r_lock_enabled"], variant)
            self.assertFalse(out["plus1r_lock_armed"], variant)
            self.assertEqual(out["close_reason"], "STOP_HIT", variant)

    def test_config_allocation_flags(self):
        from agents.r8v2_config import VARIANTS
        for variant in ("V2.1-A", "V2.1-D", "V2.1-E", "V2.1-F"):
            self.assertTrue(
                VARIANTS[variant].plus1r_lock_enabled, variant)
        for variant in ("V2.1-B", "V2.1-B2", "V2.1-C"):
            self.assertFalse(
                VARIANTS[variant].plus1r_lock_enabled, variant)

    def test_explicit_flag_overrides_variant_default(self):
        out = shadow_journal.evaluate_shadow_outcome(
            signal(variant="V2.1-B", plus1r_lock_enabled=True), [
                candle(0, 100, 112, 99, 111),
                candle(1, 111, 112, 109, 110.5)])
        self.assertEqual(out["close_reason"], "PLUS1R_LOCK_HIT")

    def test_pre_deploy_close_does_not_arm_retroactively(self):
        # No override: default effective 21 Dec 14:20 UTC.
        sig = signal(trigger_time="2026-12-21T10:00:00+00:00")
        del sig["plus1r_lock_from"]
        base = datetime(2026, 12, 21, 13, 0, tzinfo=timezone.utc)
        out = shadow_journal.evaluate_shadow_outcome(sig, [
            candle(0, 100, 112, 99, 111, base=base),  # pre-deploy
            candle(1, 111, 112, 89, 92, base=base),
        ])
        self.assertEqual(out["close_reason"], "STOP_HIT")
        self.assertFalse(out["plus1r_lock_armed"])

    def test_open_trade_arms_on_post_deploy_close(self):
        sig = signal(trigger_time="2026-12-21T10:00:00+00:00")
        del sig["plus1r_lock_from"]
        base = datetime(2026, 12, 21, 14, 15, tzinfo=timezone.utc)
        out = shadow_journal.evaluate_shadow_outcome(sig, [
            candle(0, 100, 112, 99, 111, base=base),   # 14:15 pre
            candle(1, 111, 112, 110.5, 111, base=base),  # 14:20 arms
            candle(2, 111, 112, 109, 110.5, base=base),
        ])
        self.assertEqual(out["close_reason"], "PLUS1R_LOCK_HIT")
        self.assertEqual(out["exit_price"], 110.0)


if __name__ == "__main__":
    unittest.main()
