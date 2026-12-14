"""Offline tests for 13 Dec video blend (H16-H18, B2, C continuation).

Andy directed blending James's 51-min video within standing rules:
A/B signal generation unchanged, FVGs never targets, warnings
abstain (tags/labels, no new gates).  Run with:
    python -m unittest tests.test_r8v2_video_blend
"""

import unittest
from datetime import timedelta

from agents.dol_map import build_dol_map
from agents.r8v2_config import VARIANTS
from agents.r8v2_engine import evaluate_r8v2
from execution import shadow_journal
from tests.test_r8v2_engine import at, candle, scenario


def plan_for(snap, now, variant="V2.1-A"):
    result = evaluate_r8v2(
        snap, context={"now": now}, config=VARIANTS[variant])
    return result, result["trade_plan"]


class FactorBlendTests(unittest.TestCase):
    def test_h16_h17_h18_logged_and_ab_unchanged(self):
        snap, now = scenario()
        _, plan = plan_for(snap, now)
        self.assertIsNotNone(plan)
        # A entry/stop/target identical to pre-blend engine.
        self.assertAlmostEqual(plan["entry"], 26960.1)
        self.assertAlmostEqual(plan["stop"], 26900.0)
        self.assertAlmostEqual(plan["target"], 27120.0)
        metrics = plan["factor_metrics"]
        self.assertEqual(metrics["schema_version"], 12)
        stacked = metrics["stacked_dol"]
        self.assertGreaterEqual(stacked["stacked_count"], 1)
        self.assertIn("ASIA HIGH", stacked["stacked_labels"])
        self.assertIsNotNone(stacked["retracement_to_draw_ratio"])
        macro = metrics["macro_window"]
        self.assertEqual(macro["window"], "ASIA_EARLY")
        self.assertFalse(macro["in_macro_window"])
        premium = metrics["premium_discount"]
        self.assertEqual(premium["basis"], "ASIA_RANGE")
        self.assertEqual(premium["location"], "DISCOUNT")
        self.assertIn("DISCOUNT_ENTRY", plan["labels"])
        buckets = shadow_journal._factor_buckets(plan)
        self.assertIn(buckets["stacked_dol_count"], ("1", "2", "3+"))
        self.assertEqual(buckets["macro_window"], "ASIA_EARLY")
        self.assertEqual(buckets["in_macro_window"], "NON_MACRO")
        self.assertEqual(buckets["premium_discount"], "DISCOUNT")

    def test_opening_gaps_on_dol_map_context_only(self):
        snap, now = scenario()
        dol = build_dol_map(snap, now=now)
        labels = [lv["label"] for lv in dol["levels"]]
        self.assertTrue(any(l.startswith("NDOG") for l in labels))
        self.assertTrue(dol["opening_gaps"])
        for lv in dol["opening_gaps"]:
            self.assertEqual(lv["kind"], "OPENING_GAP")
        for key in ("nearest_above", "nearest_below"):
            if dol[key]:
                self.assertNotEqual(dol[key]["kind"], "OPENING_GAP")


class B2Tests(unittest.TestCase):
    def test_b2_same_entry_be_external_no_partial(self):
        snap, now = scenario()
        _, plan_a = plan_for(snap, now, "V2.1-A")
        _, plan_b = plan_for(snap, now, "V2.1-B")
        _, plan_b2 = plan_for(snap, now, "V2.1-B2")
        for plan in (plan_b, plan_b2):
            self.assertAlmostEqual(plan["entry"], plan_a["entry"])
            self.assertAlmostEqual(plan["stop"], plan_a["stop"])
            self.assertAlmostEqual(plan["target"], plan_a["target"])
        self.assertEqual(plan_b["partial_fraction"], 0.5)
        self.assertEqual(plan_b2["partial_fraction"], 0.0)
        self.assertEqual(plan_b2["be_mode"], "EXTERNAL_LEVEL")
        be = plan_b2["be_external_level"]
        self.assertIsNotNone(be)
        self.assertLess(plan_b2["entry"], be["price"])
        self.assertLess(be["price"], plan_b2["target"])

    def test_b2_outcome_be_at_external_level(self):
        signal = {
            "variant": "V2.1-B2", "direction": "LONG",
            "entry": 100.0, "stop": 90.0, "target": 130.0,
            "dol_price": 130.0, "be_mode": "EXTERNAL_LEVEL",
            "be_external_level": {"label": "X", "price": 110.0},
            "opened_at": at(10, 0).isoformat(),
        }
        candles = [
            candle(at(10, 5), 100, 112, 99, 111),   # reaches BE level
            candle(at(10, 10), 111, 115, 99, 100),  # back through entry
        ]
        outcome = shadow_journal.evaluate_shadow_outcome(signal, candles)
        self.assertTrue(outcome["be_external_taken"])
        self.assertEqual(outcome["close_reason"], "BE_STOP_HIT")
        self.assertAlmostEqual(outcome["gross_r"], 0.0)
        self.assertFalse(outcome["partial_taken"])


class ComparatorContinuationTests(unittest.TestCase):
    def test_sweep_optional_continuation(self):
        snap, _ = scenario()
        five = snap["5M"]
        five[-6:] = [
            candle(at(9, 40), 26980, 26990, 26975, 26982),
            candle(at(9, 45), 26982, 26995, 26978, 26990),
            candle(at(9, 50), 26990, 27035, 26988, 27030),
            candle(at(9, 55), 27030, 27040, 27005, 27035),
            candle(at(10, 0), 27035, 27038, 27000, 27020),
            candle(at(10, 5), 27020, 27050, 27018, 27045),
        ]
        snap["current_price"] = {"bid": 27045, "ask": 27045.1,
                                 "spread": 0.1}
        result, plan = plan_for(snap, at(10, 10), "V2.1-C")
        self.assertIsNotNone(plan, result["audit_events"])
        self.assertEqual(plan["origin_label"], "DISPLACEMENT_LEG")
        self.assertIn("CONTINUATION", plan["labels"])
        self.assertTrue(plan["sequence_audit"]["continuation"])
        self.assertFalse(plan["sequence_audit"]["sweep_required"])
        self.assertAlmostEqual(plan["planned_rr"], 1.0)

    def test_original_comparator_path_unchanged(self):
        snap, now = scenario(comparator=True)
        result, plan = plan_for(snap, now, "V2.1-C")
        self.assertIsNotNone(plan, result["audit_events"])
        self.assertNotIn("CONTINUATION", plan["labels"])


if __name__ == "__main__":
    unittest.main()
