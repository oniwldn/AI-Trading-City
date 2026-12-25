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
    def test_empty(self):
        self.assertIsNone(build_chart_map({}))

if __name__ == "__main__":
    unittest.main()
