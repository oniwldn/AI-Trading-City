"""Offline tests for H8-H13 research factor logging (12 Dec amendment).

Logging only: signal generation must be identical with and without
the research context (SPX500 / news provenance).  Run with:
    python -m unittest tests.test_r8v2_research_factors
"""

import tempfile
import unittest
from datetime import timedelta, timezone
from pathlib import Path

from agents.r8v2_config import VARIANTS
from agents.r8v2_engine import evaluate_r8v2
from execution import shadow_journal
from tests.test_r8v2_engine import MONDAY, at, candle, scenario


def enriched():
    """Base long scenario + 300 prior daily candles + SPX500 5M."""
    snap, now = scenario()
    older = []
    for i in range(300):
        day = MONDAY - timedelta(days=301 - i)
        width = 100 + (i % 5) * 50          # ranges 100..300
        older.append(candle(day, 26850, 26850 + width / 2,
                            26850 - width / 2, 26850))
    snap["Daily"] = older + snap["Daily"]
    es = []
    t = at(9, 0)
    price = 6800.0
    while t <= at(10, 5):
        low = 6790.0 if t == at(9, 30) else price - 2
        if t == at(10, 0):                  # sweep + reclaim
            es.append(candle(t, 6805, 6810, 6785, 6808))
        else:
            es.append(candle(t, price, price + 3, low, price + 1))
        price += 1
        t += timedelta(minutes=5)
    snap["spx500_5m"] = es
    snap["spx500_source"] = "test"
    snap["spx500_error"] = None
    return snap, now


def plan_a(snap, now, **context):
    result = evaluate_r8v2(
        snap, context={"now": now, **context},
        config=VARIANTS["V2.1-A"])
    return result["trade_plan"]


class ResearchFactorTests(unittest.TestCase):
    def test_h8_to_h13_groups_logged(self):
        snap, now = enriched()
        news_when = now + timedelta(minutes=120)
        plan = plan_a(
            snap, now,
            news_events=[{
                "title": "CPI m/m", "country": "USD", "impact": "High",
                "when_utc": news_when.astimezone(timezone.utc).isoformat(),
            }],
            news_source="feed", news_stale=False)
        self.assertIsNotNone(plan)
        metrics = plan["factor_metrics"]
        self.assertEqual(metrics["schema_version"], 12)
        for group in ("cost_news", "range_budget",
                      "overnight_inventory", "daily_trend_regime",
                      "volatility_regime", "es_concordance"):
            self.assertIn(group, metrics)
        cost = metrics["cost_news"]
        self.assertIsNotNone(cost["spread_points"])
        self.assertIsNotNone(cost["spread_stop_ratio"])
        self.assertAlmostEqual(
            cost["minutes_to_nearest_high_impact_usd"], 120, delta=1)
        self.assertEqual(cost["nearest_news_title"], "CPI m/m")
        self.assertEqual(cost["news_calendar_source"], "feed")
        self.assertTrue(cost["cost_pass"])
        budget = metrics["range_budget"]
        self.assertEqual(budget["adr20_days"], 20)
        self.assertIsNotNone(budget["target_distance_adr20"])
        self.assertIsNotNone(budget["travelled_adr20"])
        self.assertIsNotNone(budget["range_budget_pass"])
        overnight = metrics["overnight_inventory"]
        self.assertEqual(overnight["prior_close"], 27080)
        self.assertIsNotNone(overnight["prior_close_location"])
        self.assertIn(overnight["day_type"],
                      ("INSIDE", "OUTSIDE", "OVERLAP"))
        self.assertIsNotNone(
            overnight["overnight_return_adr20_signed"])
        trend = metrics["daily_trend_regime"]
        self.assertEqual(trend["ma50_days"], 50)
        self.assertIsNotNone(trend["ma50_daily"])
        self.assertIsNotNone(trend["regime_agree"])
        vol = metrics["volatility_regime"]
        self.assertIn(vol["tercile"], ("LOW", "MID", "HIGH"))
        self.assertGreaterEqual(vol["distribution_points"], 250)
        es = metrics["es_concordance"]
        self.assertTrue(es["available"])
        self.assertTrue(es["sweep_reclaim_within_30m"])
        self.assertEqual(es["concordance"], "CONCORDANT")

    def test_signal_unchanged_by_research_context(self):
        base_snap, now = scenario()
        base = plan_a(base_snap, now)
        rich_snap, _ = enriched()
        rich = plan_a(rich_snap, now, news_source="feed")
        for field in ("direction", "entry", "stop", "target",
                      "planned_rr", "labels"):
            self.assertEqual(base[field], rich[field], field)

    def test_missing_es_and_short_daily_history_degrade_to_none(self):
        snap, now = scenario()          # 11 daily, no SPX500
        plan = plan_a(snap, now)
        metrics = plan["factor_metrics"]
        self.assertFalse(metrics["es_concordance"]["available"])
        self.assertIsNone(metrics["es_concordance"]["concordance"])
        self.assertIsNone(
            metrics["daily_trend_regime"]["ma50_daily"])
        self.assertIsNone(
            metrics["daily_trend_regime"]["regime_agree"])
        self.assertEqual(
            metrics["volatility_regime"]["daily_lookback_days"], 11)

    def test_near_miss_audit_carries_research_factors(self):
        snap, now = enriched()
        snap2, _ = scenario(with_zone=False)
        snap2["Daily"] = snap["Daily"]
        snap2["spx500_5m"] = snap["spx500_5m"]
        result = evaluate_r8v2(
            snap2, context={"now": now,
                            "guards": {"open_signal": True}},
            config=VARIANTS["V2.1-A"])
        self.assertIsNone(result["trade_plan"])
        self.assertTrue(result["audit_events"])
        for event in result["audit_events"]:
            self.assertIn("research_factors", event)
            self.assertIn("cost_news", event["research_factors"])
            self.assertIn("es_concordance",
                          event["research_factors"])

    def test_journal_buckets_include_h8_h13(self):
        snap, now = enriched()
        plan = plan_a(snap, now)
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "shadow.jsonl"
            record, created = shadow_journal.log_signal(
                {**plan, "tower": "nasdaq"}, log, now=now)
            self.assertTrue(created)
            shadow_journal.log_outcome({
                "signal_id": record["signal_id"],
                "variant": "V2.1-A", "tower": "nasdaq",
                "direction": "LONG", "outcome_r": 2.5,
                "would_have_reached_dol": True,
            }, log, now=now)
            factors = shadow_journal.summarise(
                log)["variants"]["V2.1-A"]["factors"]
            for key in ("spread_stop_ratio", "cost_pass",
                        "target_distance_adr20", "travelled_adr20",
                        "range_budget_pass",
                        "overnight_return_adr20_signed",
                        "prior_close_location", "prior_day_type",
                        "daily_trend_regime", "volatility_tercile",
                        "es_concordance", "es_sweep_reclaim"):
                self.assertIn(key, factors)


if __name__ == "__main__":
    unittest.main()
