"""Offline tests for the demo-log GitHub persist path.

Regression cover for the 2026-12-12 save loop: the live app
pushed identical demo_trades_xauusd.csv content every few
seconds (empty-diff commits) because push decisions read the
CDN-cached raw URL, verification kept seeing pre-push content,
and the dashboard retried on every render.

No network: _http_get_json/_http_put_json are faked in memory.
Run with:
    python -m unittest tests.test_github_log
"""

import base64
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from execution import github_log

HEADER = "trade_id,status,opened_at_utc\n"
ROW1 = "DEMO-001,CLOSED_LOSS,2026-12-11T00:00:00+00:00\n"
ROW2 = "DEMO-002,OPEN,2026-12-11T01:00:00+00:00\n"
REMOTE = "data/demo_trades_xauusd.csv"


class FakeGitHub:
    """In-memory Contents API: path -> [text, sha_counter]."""

    def __init__(self):
        self.files = {}
        self.puts = 0
        self.gets = 0
        self.get_status_override = None
        self.put_status_queue = []

    def seed(self, path, text):
        self.files[path] = [text, 1]

    def get_json(self, url, token=None, timeout=None):
        self.gets += 1
        if self.get_status_override is not None:
            return self.get_status_override, None
        path = url.split("/contents/", 1)[1].split("?", 1)[0]
        if path not in self.files:
            return 404, None
        text, counter = self.files[path]
        return 200, {
            "sha": f"sha{counter}",
            "content": base64.b64encode(
                text.encode("utf-8")
            ).decode("ascii"),
        }

    def put_json(self, url, payload, token, timeout=None):
        self.puts += 1
        if self.put_status_queue:
            status = self.put_status_queue.pop(0)
            if status not in (200, 201):
                return status, None
        path = url.split("/contents/", 1)[1].split("?", 1)[0]
        text = base64.b64decode(payload["content"]).decode("utf-8")
        counter = self.files.get(path, [None, 0])[1] + 1
        self.files[path] = [text, counter]
        return 200, {"content": {"sha": f"sha{counter}"}}


class PushLogTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeGitHub()
        github_log._LAST_PUSHED_HASH.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.local = Path(self.tmp.name) / "demo_trades_xauusd.csv"
        patchers = [
            mock.patch.object(
                github_log, "_http_get_json", self.fake.get_json
            ),
            mock.patch.object(
                github_log, "_http_put_json", self.fake.put_json
            ),
            mock.patch.object(github_log.time, "sleep", lambda s: None),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def write_local(self, text):
        self.local.write_text(text, encoding="utf-8")

    def push(self):
        return github_log.push_log_to_github(
            self.local, REMOTE, token="test-token"
        )

    def test_identical_content_never_puts(self):
        text = HEADER + ROW1
        self.write_local(text)
        self.fake.seed(REMOTE, text)
        ok, _ = self.push()
        self.assertTrue(ok)
        self.assertEqual(self.fake.puts, 0)

    def test_changed_content_puts_once_then_hash_guard(self):
        self.write_local(HEADER + ROW1 + ROW2)
        self.fake.seed(REMOTE, HEADER + ROW1)
        ok, detail = self.push()
        self.assertTrue(ok, detail)
        self.assertEqual(self.fake.puts, 1)
        self.assertIn("DEMO-002", self.fake.files[REMOTE][0])
        # Same content again (hook refire / dashboard retry):
        # hash guard returns success with no network at all.
        gets_before = self.fake.gets
        ok, _ = self.push()
        self.assertTrue(ok)
        self.assertEqual(self.fake.puts, 1)
        self.assertEqual(self.fake.gets, gets_before)

    def test_push_path_never_reads_raw_cdn(self):
        # The save loop came from CDN-cached raw reads; the push
        # path must decide and verify via the Contents API only.
        self.write_local(HEADER + ROW1 + ROW2)
        self.fake.seed(REMOTE, HEADER + ROW1)
        with mock.patch.object(
            github_log,
            "fetch_remote_csv",
            side_effect=AssertionError("raw CDN read in push path"),
        ):
            ok, detail = self.push()
        self.assertTrue(ok, detail)
        self.assertEqual(self.fake.puts, 1)

    def test_remote_read_failure_never_puts_blind(self):
        self.write_local(HEADER + ROW1 + ROW2)
        self.fake.seed(REMOTE, HEADER + ROW1)
        self.fake.get_status_override = 500
        ok, _ = self.push()
        self.assertFalse(ok)
        self.assertEqual(self.fake.puts, 0)

    def test_missing_remote_creates_file(self):
        self.write_local(HEADER + ROW1)
        ok, detail = self.push()
        self.assertTrue(ok, detail)
        self.assertEqual(self.fake.puts, 1)
        self.assertIn("DEMO-001", self.fake.files[REMOTE][0])

    def test_put_conflict_retries_with_fresh_read(self):
        self.write_local(HEADER + ROW1 + ROW2)
        self.fake.seed(REMOTE, HEADER + ROW1)
        self.fake.put_status_queue = [409]
        ok, detail = self.push()
        self.assertTrue(ok, detail)
        self.assertEqual(self.fake.puts, 2)

    def test_empty_local_refuses(self):
        self.write_local("")
        ok, _ = self.push()
        self.assertFalse(ok)
        self.assertEqual(self.fake.puts, 0)

    def test_generic_file_push_identical_and_changed(self):
        local = Path(self.tmp.name) / "pending_orders.json"
        local.write_text('{"orders": []}', encoding="utf-8")
        self.fake.seed("data/pending_orders.json", '{"orders": []}')
        ok, _ = github_log.push_file_to_github(
            local, "data/pending_orders.json", token="test-token"
        )
        self.assertTrue(ok)
        self.assertEqual(self.fake.puts, 0)
        local.write_text('{"orders": [1]}', encoding="utf-8")
        ok, detail = github_log.push_file_to_github(
            local, "data/pending_orders.json", token="test-token"
        )
        self.assertTrue(ok, detail)
        self.assertEqual(self.fake.puts, 1)


if __name__ == "__main__":
    unittest.main()
