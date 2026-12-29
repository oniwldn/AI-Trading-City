import unittest
from execution.chart_map import build_chart_map

def candle(t, o, h, l, c):
    return {"raw_timestamp": t, "open": o, "high": h, "low": l, "close": c}

class ChartMapTest(unittest.TestCase):
    def test_levels_fvg_ema(self):
        base = 1798200000
        m15 = [candle(base + i * 900, 100 + i, 102 + i, 99 + i, 101 + i)
               for i in range(20)]
        m15.append(candle(base + 20 * 900, 130, 132, 128, 131))
        snap = {"M15": m15, "Daily": [
            candle(base - 86400, 90, 120, 80, 110),
            candle(base, 110, 125, 105, 120)]}
        cm = build_chart_map(snap)
        labels = [l["label"] for l in cm["levels"]]
        self.assertIn("PDH", labels); self.assertIn("PD EQ", labels)
        self.assertEqual(len(cm["ema12"]), len(cm["candles"]))
        self.assertTrue(any(f["direction"] == "bullish" for f in cm["fvgs"]))
    def test_rollover_prior_session_not_daily(self):
        # Tue 29 Dec 2026 08:30 Brisbane; Daily[-2] still Monday
        # stale 28134.15/27803.20, prior 08-08 M15 session is
        # 27974.35/27620.65 (guardian finding).
        from datetime import datetime, timezone
        start = int(datetime(2026, 12, 28, 22, 0,
                             tzinfo=timezone.utc).timestamp())
        m15 = []
        for i in range(96):  # Mon 08:00 -> Tue 08:00 Brisbane
            hi = 27974.35 if i == 50 else 27900.0
            lo = 27620.65 if i == 60 else 27700.0
            m15.append(candle(start - 86400 + i * 900,
                              27800, hi, lo, 27850))
        m15.append(candle(start, 27960, 27970, 27950, 27962))
        snap = {"M15": m15, "Daily": [
            candle(start - 172800, 27900, 28134.15, 27803.20, 27953),
            candle(start - 86400, 27953, 27974.35, 27620.65, 27960)]}
        cm = build_chart_map(snap)
        lv = {l["label"]: l["price"] for l in cm["levels"]}
        self.assertEqual(lv["PDH"], 27974.35)
        self.assertEqual(lv["PDL"], 27620.65)
        self.assertEqual(lv["PD EQ"], 27797.5)
    def test_supplied_engine_levels_preferred(self):
        base = 1798200000
        m15 = [candle(base + i * 900, 100, 102, 99, 101)
               for i in range(20)]
        snap = {"M15": m15, "Daily": [
            candle(base - 86400, 90, 120, 80, 110),
            candle(base, 110, 125, 105, 120)]}
        cm = build_chart_map(snap, pd_levels={
            "pdh": 27974.35, "pdl": 27620.65, "pd_eq": 27797.5})
        lv = {l["label"]: l["price"] for l in cm["levels"]}
        self.assertEqual(lv["PDH"], 27974.35)
        self.assertEqual(lv["PD EQ"], 27797.5)
    def test_empty(self):
        self.assertIsNone(build_chart_map({}))

if __name__ == "__main__":
    unittest.main()
