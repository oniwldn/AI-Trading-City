"""Offline tests for the Phase 3 backtest harness.

Covers the fill/cost model, metrics, news calendar, magnet-cache
key, and the no-lookahead property: truncating all candles after
a date must not change any decision made before that date.

Run with:
    python -m unittest tests.test_backtest
"""

import random
import unittest
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from backtest.news_events import high_impact_usd_events
from backtest.replay import (
    TowerData,
    check_exit,
    metrics,
    simulate,
)

BRISBANE = ZoneInfo("Australia/Brisbane")


def candle(bid_o, bid_h, bid_l, bid_c, spread=2.0):
    return {
        "bid_open": bid_o, "bid_high": bid_h,
        "bid_low": bid_l, "bid_close": bid_c,
        "ask_open": bid_o + spread, "ask_high": bid_h + spread,
        "ask_low": bid_l + spread, "ask_close": bid_c + spread,
    }


class FillModelTest(unittest.TestCase):
    def setUp(self):
        self.long = {
            "direction": "LONG", "entry": 100.0,
            "stop": 90.0, "target": 115.0, "risk_distance": 10.0,
        }
        self.short = {
            "direction": "SHORT", "entry": 100.0,
            "stop": 110.0, "target": 85.0, "risk_distance": 10.0,
        }

    def test_long_stop_and_target(self):
        self.assertEqual(
            check_exit(self.long, candle(99, 101, 89, 95)),
            (90.0, "STOP_HIT"),
        )
        self.assertEqual(
            check_exit(self.long, candle(110, 116, 108, 114)),
            (115.0, "TARGET_HIT"),
        )
        self.assertIsNone(check_exit(self.long, candle(100, 105, 95, 102)))

    def test_long_gap_fills_at_open(self):
        # Gaps through the stop: fill at the open, worse than -1R.
        self.assertEqual(
            check_exit(self.long, candle(85, 88, 84, 87)),
            (85.0, "STOP_HIT"),
        )
        self.assertEqual(
            check_exit(self.long, candle(120, 122, 118, 121)),
            (120.0, "TARGET_HIT"),
        )

    def test_both_touched_stop_first(self):
        self.assertEqual(
            check_exit(self.long, candle(100, 120, 80, 110)),
            (90.0, "STOP_HIT"),
        )
        self.assertEqual(
            check_exit(self.short, candle(98, 112, 78, 90)),
            (110.0, "STOP_HIT"),
        )

    def test_short_uses_ask_side(self):
        # Bid high 109 does not stop the short (ask high 111 does).
        self.assertEqual(
            check_exit(self.short, candle(100, 109, 99, 105)),
            (110.0, "STOP_HIT"),
        )
        # Bid low 84 -> ask low 86, above target 85: no exit.
        self.assertIsNone(check_exit(self.short, candle(95, 97, 84, 90)))
        # Bid low 82 -> ask low 84 <= target: target hit at 85.
        self.assertEqual(
            check_exit(self.short, candle(95, 97, 82, 90)),
            (85.0, "TARGET_HIT"),
        )


class MetricsTest(unittest.TestCase):
    def test_metrics_known_outcomes(self):
        base = datetime(2026, 1, 5, tzinfo=timezone.utc)
        trades = [
            {"outcome_r": r, "planned_rr": 1.5,
             "closed_at": base + timedelta(days=i)}
            for i, r in enumerate([1.5, -1.0, -1.0, 2.0, -1.0])
        ]
        result = metrics(trades, weeks=2.0)
        self.assertEqual(result["trades"], 5)
        self.assertEqual(result["wins"], 2)
        self.assertAlmostEqual(result["expectancy_r"], 0.1)
        self.assertAlmostEqual(result["total_r"], 0.5)
        self.assertAlmostEqual(result["profit_factor"], 3.5 / 3.0)
        self.assertAlmostEqual(result["max_drawdown_r"], 2.0)
        self.assertEqual(result["longest_losing_streak"], 2)
        self.assertAlmostEqual(result["trades_per_week"], 2.5)


class NewsCalendarTest(unittest.TestCase):
    def test_events(self):
        events = high_impact_usd_events()
        self.assertEqual(len(events), 24)
        by_title = {}
        for event in events:
            when = datetime.fromisoformat(event["when_utc"])
            by_title.setdefault(event["title"], []).append(
                when.astimezone(BRISBANE)
            )
        cpi_dec = by_title["CPI m/m"][-1]
        self.assertEqual(
            (cpi_dec.month, cpi_dec.day, cpi_dec.hour, cpi_dec.minute),
            (12, 10, 23, 30),
        )
        nfp_jul = [
            when for when in by_title["Non-Farm Employment Change"]
            if when.month == 7
        ][0]
        # 08:30 EDT = 22:30 Brisbane.
        self.assertEqual((nfp_jul.day, nfp_jul.hour, nfp_jul.minute), (2, 22, 30))


def synthetic_tower(days=150, seed=7, truncate_after=None):
    """Deterministic aggregated candles, no cache dependency."""
    rng = random.Random(seed)
    start = datetime(2026, 1, 5, tzinfo=timezone.utc)  # Monday
    price = 26000.0
    base = []  # 5M mid OHLC
    cursor = start
    end = start + timedelta(days=days)
    while cursor < end:
        if cursor.weekday() < 5:
            open_ = price
            drift = rng.gauss(0, 6)
            close = open_ + drift
            high = max(open_, close) + abs(rng.gauss(0, 3))
            low = min(open_, close) - abs(rng.gauss(0, 3))
            base.append((cursor, open_, high, low, close))
            price = close
        cursor += timedelta(minutes=5)
    if truncate_after is not None:
        base = [row for row in base if row[0] < truncate_after]

    def aggregate(minutes):
        buckets = {}
        for stamp, open_, high, low, close in base:
            epoch = int(stamp.timestamp())
            bucket = epoch - (epoch % (minutes * 60))
            key = datetime.fromtimestamp(bucket, tz=timezone.utc)
            if key not in buckets:
                buckets[key] = [open_, high, low, close]
            else:
                row = buckets[key]
                row[1] = max(row[1], high)
                row[2] = min(row[2], low)
                row[3] = close
        rows = []
        for stamp in sorted(buckets):
            open_, high, low, close = buckets[stamp]
            spread = 2.0
            rows.append({
                "time": stamp.isoformat(),
                "server_time": stamp.isoformat(),
                "utc_time": stamp.isoformat(),
                "brisbane_time": stamp.astimezone(BRISBANE).isoformat(),
                "open": open_, "high": high, "low": low, "close": close,
                "bid_open": open_ - spread / 2,
                "bid_high": high - spread / 2,
                "bid_low": low - spread / 2,
                "bid_close": close - spread / 2,
                "ask_open": open_ + spread / 2,
                "ask_high": high + spread / 2,
                "ask_low": low + spread / 2,
                "ask_close": close + spread / 2,
                "tick_volume": 100, "spread": 0, "real_volume": 100,
                "raw_timestamp": int(stamp.timestamp()),
                "complete": True,
                "_start_dt": stamp,
            })
        return rows

    tower = TowerData.__new__(TowerData)
    tower.name = "nasdaq"
    tower.meta = {
        "instrument": "NAS100_USD", "market": "US100",
        "symbol": "US100", "source": "synthetic",
    }
    tower.candles = {
        "Daily": aggregate(24 * 60),
        "4H": aggregate(240),
        "1H": aggregate(60),
        "M30": aggregate(30),
        "M15": aggregate(15),
        "5M": aggregate(5),
    }
    tower._starts = {
        tf: [c["_start_dt"] for c in rows]
        for tf, rows in tower.candles.items()
    }
    tower._magnet_cache = {}
    tower._indicator_cache = {}
    tower._zone_cache = {}
    return tower


class NoLookaheadTest(unittest.TestCase):
    def test_snapshot_contains_only_closed_candles(self):
        tower = synthetic_tower(days=60)
        now = datetime(2026, 2, 16, 2, 30, tzinfo=timezone.utc)
        snapshot = tower.build_snapshot(now)
        from backtest.replay import TF_MINUTES

        for timeframe, minutes in TF_MINUTES.items():
            for row in snapshot[timeframe]:
                self.assertLessEqual(
                    row["_start_dt"] + timedelta(minutes=minutes), now,
                    f"{timeframe} candle closes after eval time",
                )

    def test_truncation_does_not_change_past_decisions(self):
        start, end = date(2026, 3, 2), date(2026, 4, 24)
        truncate = datetime(2026, 4, 3, tzinfo=timezone.utc)
        full = simulate(
            synthetic_tower(), "blend", "realistic", start, end,
            news_events=[],
        )
        cut = simulate(
            synthetic_tower(truncate_after=truncate),
            "blend", "realistic", start, end, news_events=[],
        )
        def opened_before(result):
            return [
                (t["opened_at"], t["direction"], t["entry"],
                 t["stop"], t["target"])
                for t in result["trades"]
                if t["opened_at"] < truncate
            ]
        self.assertEqual(opened_before(full), opened_before(cut))
        # Evaluations before truncation see identical states.
        self.assertGreater(full["stats"]["evaluations"], 0)


class MagnetCacheKeyTest(unittest.TestCase):
    def test_key_changes_at_session_boundaries(self):
        tower = synthetic_tower(days=60)
        snapshot = {"Daily": [], "4H": []}
        morning = datetime(2026, 2, 16, 22, 0, tzinfo=timezone.utc)
        # 08:00 Brisbane next day vs 18:30 Brisbane same day.
        key_a = tower._magnet_cache_key(snapshot, morning)
        evening = datetime(2026, 2, 17, 8, 30, tzinfo=timezone.utc)
        key_b = tower._magnet_cache_key(snapshot, evening)
        self.assertNotEqual(key_a, key_b)


if __name__ == "__main__":
    unittest.main()
