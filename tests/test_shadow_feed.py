"""Feed-coverage robustness tests (22 Dec 2026 FEED_FAILURE gaps).

Covers: retry with backoff, subprocess-timeout retry (previously
raised past the retry loop), 429 single long-backoff retry, 401
fail-fast, error-tail diagnostics, parallel snapshot with
non-blocking optional context, evaluator retry-at-backoff cadence
and stale-feed logging fields.
"""

import json
import subprocess
import unittest
from datetime import datetime, timezone
from unittest import mock

from execution import shadow_feed
from execution.shadow_evaluator import ShadowEvaluator


def _proc(rc=0, stdout="{}", stderr=""):
    return subprocess.CompletedProcess(
        args=[], returncode=rc, stdout=stdout, stderr=stderr)


OK = _proc(stdout=json.dumps({"candles": [{"time": "t"}]}))
TRACE_504 = _proc(rc=1, stderr=(
    "Traceback (most recent call last):\n"
    '  File "urllib/request.py", line 1344, in do_open\n'
    "urllib.error.HTTPError: HTTP Error 504: Gateway Timeout\n"))
TRACE_429 = _proc(rc=1, stderr=(
    "urllib.error.HTTPError: HTTP Error 429: Too Many Requests\n"))
TRACE_401 = _proc(rc=1, stderr=(
    "urllib.error.HTTPError: HTTP Error 401: Unauthorized\n"))


class FetchCandlesTests(unittest.TestCase):
    def _run(self, side_effect, **kw):
        with mock.patch.object(
                shadow_feed.subprocess, "run",
                side_effect=side_effect) as run, \
                mock.patch.object(shadow_feed.time, "sleep") as sleep:
            try:
                result = shadow_feed._fetch_candles("M5", 3, **kw)
                return result, run, sleep, None
            except Exception as exc:  # noqa: BLE001 - asserted by caller
                return None, run, sleep, exc

    def test_retries_then_succeeds(self):
        result, run, sleep, exc = self._run([TRACE_504, TRACE_504, OK])
        self.assertIsNone(exc)
        self.assertEqual(len(result), 1)
        self.assertEqual(run.call_count, 3)
        self.assertEqual(sleep.call_count, 2)
        # Shorter timeout than the old 60s.
        self.assertEqual(run.call_args.kwargs["timeout"], 20)

    def test_subprocess_timeout_is_retryable(self):
        timeout = subprocess.TimeoutExpired(cmd="helper", timeout=20)
        result, run, _sleep, exc = self._run([timeout, OK])
        self.assertIsNone(exc)
        self.assertEqual(run.call_count, 2)

    def test_error_keeps_exception_tail(self):
        _r, run, _s, exc = self._run([TRACE_504] * 4)
        self.assertEqual(run.call_count, 4)
        self.assertIn("504", str(exc))
        self.assertIn("attempt 4", str(exc))

    def test_429_one_long_backoff_retry_only(self):
        _r, run, sleep, exc = self._run([TRACE_429, TRACE_429, OK])
        self.assertIsNotNone(exc)
        self.assertEqual(run.call_count, 2)
        sleep.assert_called_once_with(
            shadow_feed.RATE_LIMIT_BACKOFF_SECONDS)

    def test_407_proxy_auth_fails_fast(self):
        trace = _proc(rc=1, stderr=(
            "urllib.error.URLError: <urlopen error Tunnel "
            "connection failed: 407 Proxy Authentication Required>\n"))
        _r, run, sleep, exc = self._run([trace, OK])
        self.assertIsNotNone(exc)
        self.assertIn("407", str(exc))
        self.assertEqual(run.call_count, 1)
        sleep.assert_not_called()

    def test_401_fails_fast(self):
        _r, run, sleep, exc = self._run([TRACE_401, OK])
        self.assertIsNotNone(exc)
        self.assertEqual(run.call_count, 1)
        sleep.assert_not_called()


def _candle(ts):
    return {"raw_timestamp": ts, "bid_close": 100.0,
            "ask_close": 101.0, "utc_time": "t"}


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        shadow_feed._CACHE["snapshot"] = None
        shadow_feed._CACHE["fetched_at"] = None

    def test_optional_failure_never_blocks_core(self):
        def fake_fetch(granularity, count, instrument="NAS100_USD",
                       **kw):
            if instrument != "NAS100_USD":
                raise RuntimeError("optional down")
            return [{"time": "x"}]

        with mock.patch.object(shadow_feed, "_fetch_candles",
                               side_effect=fake_fetch), \
                mock.patch.object(shadow_feed, "normalise_candle",
                                  side_effect=lambda row: _candle(1)):
            snap = shadow_feed.get_nasdaq_snapshot()
        self.assertEqual(snap["spx500_5m"], [])
        self.assertIn("optional down", snap["spx500_error"])
        self.assertEqual(snap["dxy_components"], {})
        self.assertTrue(snap["feed_meta"]["parallel_core"])
        self.assertEqual(snap["current_price"]["bid"], 100.0)


class EvaluatorCadenceTests(unittest.TestCase):
    def _evaluator(self, fetchers, sleeps):
        import tempfile
        from pathlib import Path
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        state = Path(tmp.name) / "state.json"
        state.write_text(json.dumps({"shadow_on": True}))
        # Tue 22 Dec 2026 12:00 Brisbane = 02:00 UTC, in session.
        now = datetime(2026, 12, 22, 2, 0, tzinfo=timezone.utc)
        return ShadowEvaluator(
            log_path=Path(tmp.name) / "log.jsonl",
            interval_seconds=300, state_file=state,
            fetchers=fetchers,
            engine=lambda snap, ctx, cfg: {"audit_events": []},
            sleep=sleeps.append, now_fn=lambda: now)

    def test_failure_retries_at_backoff_not_interval(self):
        sleeps = []

        def boom():
            raise RuntimeError("504 tail")

        ev = self._evaluator({"nasdaq": boom}, sleeps)
        status = ev.run(max_iterations=2)
        self.assertEqual(status["status"], "FEED_FAILURE")
        # First wait is the 30s backoff, not the old max(300, 30).
        self.assertEqual(sleeps[0], 30)
        self.assertEqual(status["consecutive_feed_failures"], 2)
        self.assertTrue(status["feed_stale"])  # never had an OK poll
        self.assertIsNone(status["last_ok_age_seconds"])
        self.assertIn("504", status["last_feed_error"])
        self.assertIn("poll_duration_seconds", status)


if __name__ == "__main__":
    unittest.main()
