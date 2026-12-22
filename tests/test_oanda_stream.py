"""OANDA pricing stream + feed daemon tests (22 Dec 2026).

No network: ticks are fabricated stream messages; the daemon test
injects a fake evaluator/stream.
"""

import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from execution.feed_daemon import FeedDaemon
from execution.oanda_stream import CandleBuilder, parse_tick_time


def tick(time, bid, ask):
    return {
        "type": "PRICE", "instrument": "NAS100_USD", "time": time,
        "bids": [{"price": str(bid), "liquidity": 1000000}],
        "asks": [{"price": str(ask), "liquidity": 1000000}],
    }


class TestCandleBuilder(unittest.TestCase):
    def test_ticks_build_m1_and_m5(self):
        builder = CandleBuilder()
        builder.on_message(tick("2026-12-22T11:30:10.123456789Z",
                                100.0, 102.0))
        builder.on_message(tick("2026-12-22T11:30:50Z", 104.0, 106.0))
        builder.on_message(tick("2026-12-22T11:31:05Z", 98.0, 100.0))
        m1 = builder.series(
            "M1", now=datetime(2026, 12, 22, 11, 32,
                               tzinfo=timezone.utc))
        self.assertEqual(len(m1), 2)
        self.assertEqual(m1[0]["bid_open"], 100.0)
        self.assertEqual(m1[0]["bid_high"], 104.0)
        self.assertEqual(m1[0]["bid_close"], 104.0)
        self.assertEqual(m1[0]["close"], 105.0)  # mid
        self.assertTrue(m1[0]["complete"])
        self.assertEqual(m1[0]["tick_volume"], 2)
        m5 = builder.series("M5")
        self.assertEqual(len(m5), 1)
        self.assertEqual(m5[0]["bid_low"], 98.0)

    def test_heartbeat_and_junk(self):
        builder = CandleBuilder()
        self.assertFalse(builder.on_message(
            {"type": "HEARTBEAT", "time": "2026-12-22T11:30:00Z"}))
        self.assertFalse(builder.on_message({"type": "PRICE"}))
        self.assertFalse(builder.on_message("nope"))
        self.assertEqual(builder.state()["heartbeat_count"], 1)
        self.assertEqual(builder.state()["tick_count"], 0)

    def test_parse_tick_time_nanoseconds(self):
        dt = parse_tick_time("2026-12-22T11:30:10.123456789Z")
        self.assertEqual(dt.microsecond, 123456)
        self.assertIsNone(parse_tick_time("junk"))


class FakeEvaluator:
    def __init__(self, statuses):
        self.statuses = list(statuses)

    def poll_once(self):
        return self.statuses.pop(0)


class FakeStream:
    connected = False
    last_error = "401 stream host unregistered"

    def start_thread(self):
        return None

    def stop(self):
        pass


class TestFeedDaemon(unittest.TestCase):
    def test_heartbeat_and_gap_log(self):
        with TemporaryDirectory() as tmp:
            heartbeat = Path(tmp) / "hb.json"
            gaps = Path(tmp) / "gaps.log"
            times = iter([
                datetime(2026, 12, 22, 1, 0, tzinfo=timezone.utc),
                datetime(2026, 12, 22, 1, 1, tzinfo=timezone.utc),
                datetime(2026, 12, 22, 1, 10, tzinfo=timezone.utc),
            ])
            daemon = FeedDaemon(
                evaluator=FakeEvaluator([
                    {"status": "OK"},
                    {"status": "FEED_FAILURE", "backoff_seconds": 30},
                    {"status": "OK"},
                ]),
                stream=FakeStream(),
                heartbeat_file=heartbeat, gaps_log=gaps,
                sleep=lambda s: None,
                now_fn=lambda: next(times))
            daemon.run(max_iterations=3)
            hb = json.loads(heartbeat.read_text())
            self.assertEqual(hb["last_poll_status"], "OK")
            self.assertIsNotNone(hb["last_ok_at"])
            rows = [json.loads(ln)
                    for ln in gaps.read_text().splitlines()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["gap_seconds"], 600)


if __name__ == "__main__":
    unittest.main()
