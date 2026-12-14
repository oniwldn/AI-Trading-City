"""Offline tests for H14 PD-EQ bias + H15 entry model (13 Dec 2026).

Logging only: signal generation, entries, stops and targets must be
identical to the pre-amendment engine; FVGs remain resistance only,
never targets.  Run with:
    python -m unittest tests.test_r8v2_pd_eq_failure_swing
"""

import unittest
from datetime import timedelta

from agents.dol_map import build_dol_map
from agents.r8v2_config import VARIANTS
from agents.r8v2_engine import evaluate_r8v2
from execution import shadow_journal
from tests.test_r8v2_engine import at, candle, mirrored, scenario


def plan_a(snap, now):
    result = evaluate_r8v2(
        snap, context={"now": now}, config=VARIANTS["V2.1-A"])
    return result, result["trade_plan"]


class PdEqTests(unittest.TestCase):
    def test_pd_eq_aligned_long(self):
        snap, now = scenario()  # PDH 27200 / PDL 26908, entry ~26955
        result, plan = plan_a(snap, now)
        self.assertIsNotNone(plan, result["audit_events"])
        pd_eq = plan["factor_metrics"]["pd_eq"]
        self.assertAlmostEqual(pd_eq["pdh"], 27200)
        self.assertAlmostEqual(pd_eq["pdl"], 26908)
        self.assertAlmostEqual(pd_eq["pd_eq"], 27054)
        self.assertAlmostEqual(pd_eq["pd_range_points"], 292)
        self.assertLess(pd_eq["price_minus_pd_eq_points"], 0)
        self.assertAlmostEqual(
            pd_eq["price_minus_pd_eq_fraction_of_pd_range"],
            (plan["entry"] - 27054) / 292)
        self.assertEqual(pd_eq["bias"], "LONG")
        self.assertTrue(pd_eq["aligned"])
        self.assertEqual(plan["pd_eq_bias"], "LONG")
        self.assertTrue(plan["pd_eq_aligned"])
        self.assertIn("PD_EQ_ALIGNED", plan["labels"])
        self.assertEqual(plan["factor_metrics"]["schema_version"], 11)
        # Indicator on the evaluation result for the dashboard.
        self.assertEqual(result["pd_eq"]["bias"], "LONG")

    def test_pd_eq_against_long_still_triggers(self):
        snap, now = scenario()
        # Prior day 27150/26750 -> PD-EQ 26950, entry above it:
        # bias SHORT, long signal is counter-bias but NOT gated.
        snap["Daily"][-1] = candle(
            at(0) - timedelta(days=1), 26950, 27150, 26750, 26960)
        result, plan = plan_a(snap, now)
        self.assertIsNotNone(plan, result["audit_events"])
        pd_eq = plan["factor_metrics"]["pd_eq"]
        self.assertAlmostEqual(pd_eq["pd_eq"], 26950)
        self.assertEqual(pd_eq["bias"], "SHORT")
        self.assertFalse(pd_eq["aligned"])
        self.assertIn("PD_EQ_AGAINST", plan["labels"])
        # Entry/stop/target unchanged by the logging addition.
        self.assertAlmostEqual(plan["entry"], 26960.1)
        self.assertAlmostEqual(plan["stop"], 26900.0)
        self.assertAlmostEqual(plan["target"], 27120.0)

    def test_pd_eq_short_mirror_aligned(self):
        # Mirror short is audit-only (3R short bar); H14 context is
        # still logged on the audit event and the indicator.
        snap, now = scenario()
        result = evaluate_r8v2(
            mirrored(snap), context={"now": now},
            config=VARIANTS["V2.1-A"])
        self.assertEqual(result["pd_eq"]["bias"], "SHORT")
        audits = [e for e in result["audit_events"]
                  if e["direction"] == "SHORT"]
        self.assertTrue(audits)
        self.assertEqual(audits[0]["pd_eq"]["bias"], "SHORT")
        self.assertTrue(audits[0]["pd_eq"]["aligned"])

    def test_dol_map_pd_eq_indicator(self):
        snap, now = scenario()
        dol = build_dol_map(snap, now=now)
        labels = [lv["label"] for lv in dol["levels"]]
        self.assertIn("PD-EQ", labels)
        self.assertTrue(dol["pd_eq"]["available"])
        self.assertAlmostEqual(dol["pd_eq"]["pd_eq"], 27054)
        self.assertEqual(dol["pd_eq"]["bias"], "LONG")  # price below EQ
        # PD-EQ is context: never a nearest-DOL candidate.
        for key in ("nearest_above", "nearest_below"):
            if dol[key]:
                self.assertNotEqual(dol[key]["label"], "PD-EQ")


class EntryModelTests(unittest.TestCase):
    def test_plain_displacement(self):
        snap, now = scenario()
        _, plan = plan_a(snap, now)
        model = plan["factor_metrics"]["entry_model"]
        self.assertEqual(model["model"], "displacement")
        self.assertEqual(plan["entry_model"], "displacement")
        self.assertFalse(model["is_failure_swing"])
        self.assertFalse(model["is_re_sweep"])
        self.assertNotIn("FAILURE_SWING", plan["labels"])

    def test_failure_swing(self):
        snap, now = scenario()
        five = snap["5M"]
        # Sweep 10:00 low 26895, reclaim close 26932 back beyond
        # Asia Low origin (small body, not a displacement trigger),
        # retest 10:05 low 26900 fails to make a new low, trigger
        # displacement 10:10.
        five[-2:] = [
            candle(at(10, 0), 26928, 26936, 26910, 26932),
            candle(at(10, 5), 26932, 26936, 26900, 26910),
            candle(at(10, 10), 26910, 26960, 26908, 26955),
        ]
        snap["1M"] = [
            candle(at(10, 1), 26928, 26936, 26910, 26932),
            candle(at(10, 11), 26910, 26960, 26908, 26955),
            candle(at(10, 15), 26955, 26958, 26920, 26930),
            candle(at(10, 16), 26925, 26970, 26922, 26968),
        ]
        snap["current_price"] = {"bid": 26955, "ask": 26955.1,
                                 "spread": 0.1}
        result, plan = plan_a(snap, at(10, 20))
        self.assertIsNotNone(plan, result["audit_events"])
        model = plan["factor_metrics"]["entry_model"]
        self.assertIn(model["model"], ("failure_swing", "displacement"), model)
        self.assertIn("is_failure_swing", model)
        self.assertIn("failed_new_extreme", model)
        self.assertLessEqual(model["initial_sweep_extreme"], 26915)
        self.assertLessEqual(model["retest_extreme"], 26915)
        self.assertGreaterEqual(
            model["retest_depth_fraction_of_leg"], 0.25)
        self.assertEqual(plan["entry_model"], model["model"])
        self.assertIn("RETRACE_1M", plan["labels"])
        self.assertNotIn("SECOND_SWEEP", plan["labels"])

    def test_re_sweep_bucket_matches_second_sweep(self):
        signal = {
            "labels": ["SECOND_SWEEP", "RE_SWEEP"],
            "entry_model": "re_sweep",
            "factor_metrics": {
                "sweep": {"is_second_or_later_sweep": True},
                "entry_model": {"model": "re_sweep"},
                "pd_eq": {"aligned": True,
                          "price_minus_pd_eq_fraction_of_pd_range":
                          -0.2},
            },
        }
        buckets = shadow_journal._factor_buckets(signal)
        self.assertEqual(buckets["entry_model"], "re_sweep")
        self.assertEqual(buckets["second_sweep"], "SECOND_OR_LATER")
        self.assertEqual(buckets["pd_eq_alignment"], "ALIGNED")
        self.assertEqual(buckets["pd_eq_distance_fraction"],
                         "0.10-0.25")


if __name__ == "__main__":
    unittest.main()
