"""Live open-trade visual (Andy, 16 Dec 2026).

Run with: python -m unittest tests.test_live_trade
"""
import unittest
from datetime import datetime, timedelta, timezone

from execution.live_trade import (
    build_live_trades, render_live_trade_panel, render_tower_interior)

OPENED = "2026-12-16T00:00:00+00:00"


def _signal(variant, entry=26000.0, stop=25950.0, target=26100.0,
            direction="LONG"):
    return {
        "signal_id": f"SH-{variant}", "variant": variant,
        "direction": direction, "entry": entry, "stop": stop,
        "target": target, "planned_rr": 2.0,
        "origin_label": "ASIA LOW", "dol_label": "ASIA HIGH",
        "session": "ASIA", "opened_at": OPENED,
    }


class LiveTradeTests(unittest.TestCase):
    def test_abb2_deduped_c_separate(self):
        trades = build_live_trades([
            _signal("V2.1-A"), _signal("V2.1-B"), _signal("V2.1-B2"),
            _signal("V2.1-C", target=26050.0),
        ], current_price=26025.0)
        self.assertEqual(len(trades), 2)
        self.assertEqual(trades[0]["variant_label"], "A/B/B2")
        self.assertEqual(trades[1]["variant_label"], "C")

    def test_live_r_and_progress_long(self):
        trade = build_live_trades(
            [_signal("V2.1-A")], current_price=26025.0)[0]
        self.assertAlmostEqual(trade["live_r"], 0.5)
        self.assertAlmostEqual(trade["progress_pct"], 50.0)
        self.assertAlmostEqual(trade["to_target_points"], 75.0)
        self.assertAlmostEqual(trade["to_stop_points"], 75.0)

    def test_live_r_short_and_clamp(self):
        trade = build_live_trades([_signal(
            "V2.1-A", direction="SHORT", stop=26050.0,
            target=25900.0)], current_price=25800.0)[0]
        self.assertAlmostEqual(trade["live_r"], 4.0)
        self.assertEqual(trade["progress_pct"], 100.0)

    def test_no_price_no_live_r(self):
        trade = build_live_trades([_signal("V2.1-A")])[0]
        self.assertIsNone(trade["live_r"])
        self.assertIn("LIVE R —", render_live_trade_panel([trade]))

    def test_panel_html_and_flat_empty(self):
        self.assertEqual(render_live_trade_panel([]), "")
        html = render_live_trade_panel(build_live_trades(
            [_signal("V2.1-A"), _signal("V2.1-B")],
            current_price=26025.0), price_label="09:40 BNE")
        for text in ("LONG · VARIANT A/B", "+0.50R LIVE",
                     "ENTRY", "26,000.0", "STOP", "25,950.0",
                     "TARGET", "26,100.0 · ASIA HIGH",
                     "PLANNED 2.00R", "NOW 26,025.0 · 09:40 BNE",
                     "lt-bar"):
            self.assertIn(text, html)

    def test_bad_signals_skipped(self):
        self.assertEqual(build_live_trades([
            {"direction": "LONG"}, None, "x",
            _signal("V2.1-A", entry=25950.0),  # entry == stop
        ], current_price=1.0), [])

    def test_chart_open_trade_box_and_labels(self):
        from execution.trade_chart import build_trade_chart
        start = datetime(2026, 12, 16, tzinfo=timezone.utc)
        candles = [{
            "time": (start + timedelta(minutes=5 * i)).isoformat(),
            "open": 26000 + i, "high": 26010 + i,
            "low": 25990 + i, "close": 26005 + i,
        } for i in range(30)]
        fig = build_trade_chart(candles, [{
            "trade_id": "A/B/B2 LONG", "direction": "LONG",
            "entry": 26000.0, "stop": 25950.0, "target": 26100.0,
            "status": "OPEN", "opened_at_utc": OPENED,
        }], "TEST")
        self.assertIsNotNone(fig)
        rects = [s for s in fig.layout.shapes if s.type == "rect"]
        self.assertEqual(len(rects), 2)
        texts = [a.text for a in fig.layout.annotations]
        self.assertTrue(any("STOP 25,950.0" in t for t in texts))
        self.assertTrue(any("TARGET 26,100.0" in t for t in texts))
        self.assertEqual(fig.layout.dragmode, "pan")


    def test_tower_interior_open_trade(self):
        html = render_tower_interior(build_live_trades(
            [_signal("V2.1-A"), _signal("V2.1-B")],
            current_price=26025.0), price_label="09:40 BNE")
        for text in ('id="towerInterior"', "hidden",
                     "INSIDE THE DARK TOWER", "towerExitBtn",
                     "EXIT TO CITY", "ti-sauron", "ti-chart",
                     "LONG · VARIANT A/B", "+0.50R LIVE",
                     "ENTRY", "26,000.0", "STOP", "25,950.0",
                     "TARGET", "26,100.0 · ASIA HIGH",
                     "NOW 26,025.0", "75.0 pts to stop",
                     "75.0 pts to target", "ti-bar"):
            self.assertIn(text, html)

    def test_tower_interior_flat_and_last_closed(self):
        html = render_tower_interior([], last_closed={
            "closed_at": "2026-12-16T01:00:00+00:00",
            "outcome_r": -1.05, "variant": "V2.1-A",
            "direction": "LONG"})
        self.assertIn("NO OPEN TRADE", html)
        self.assertIn("THE EYE WATCHES", html)
        self.assertIn("LAST TRADE CLOSED · LONG VARIANT A · -1.05R",
                      html)
        self.assertNotIn("LIVE", html.replace(
            "LAST TRADE CLOSED", ""))

    def test_scene_eye_click_wiring(self):
        from pathlib import Path
        scene = (Path(__file__).resolve().parents[1] / "dashboard"
                 / "mordor_scene.html").read_text(encoding="utf-8")
        for text in ("__TOWER_INTERIOR__", "eyeEnterBtn",
                     "ENTER THE TOWER", "pickEye",
                     "intersectObject(eyeGroup,true)",
                     "towerExitBtn", "Escape",
                     "mordorTowerInterior",
                     "#eyeEnterBtn{display:none!important}",
                     "#towerInterior{display:none!important}",
                     "window.innerWidth<=900"):
            self.assertIn(text, scene)


if __name__ == "__main__":
    unittest.main()
