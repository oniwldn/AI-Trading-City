"""Feed daemon: shadow evaluator + OANDA pricing stream, one process.

Why this exists (22 Dec 2026): egress-proxy auth is session-bound.
The systemd evaluator's OANDA fetches fail 407 even with a freshly
regenerated shadow.env, while the same code works from an agent /
cron shell.  Andy approved option 1 (fix OANDA, streaming, no paid
feed; IBKR later once profitable).

So the evaluator runs here, launched from a proxy-valid shell
(setsid/nohup via shadow-service/run-feed-daemon.sh), polling every
60s in session instead of 300s, with the pricing-stream thread
maintaining tick candles + liveness beside it.  The 15-minute
sweep cron and the recovery hook watch the heartbeat file and
relaunch this daemon if it goes stale; the systemd unit is kept
only as a fallback shell and must not poll concurrently (journal
dedupe makes a double poll harmless, but coverage claims come
from this daemon's heartbeat/gap log).

Shadow only.  Mordor (city_on/city_hold) untouched.  No orders.
Gaps are logged to gaps.log for Saturday; no gap pings (Andy
15 Dec).
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from execution.oanda_stream import CandleBuilder, PricingStream
from execution.shadow_evaluator import ShadowEvaluator, in_session

BASE = (Path.home() / "workspace/goals/ai-trading-city-integration"
        / "hidden_files")
DEFAULT_HEARTBEAT = BASE / "shadow-service" / "feed-heartbeat.json"
DEFAULT_STREAM_STATE = BASE / "shadow-service" / "stream-state.json"
DEFAULT_GAPS_LOG = BASE / "shadow-service" / "gaps.log"
DEFAULT_LOCK = BASE / "shadow-service" / "feed-daemon.lock"
POLL_INTERVAL_SECONDS = 60
GAP_LOG_THRESHOLD_SECONDS = 180


def _write_json(path, payload):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


class FeedDaemon:
    def __init__(self, evaluator=None, stream=None,
                 heartbeat_file=DEFAULT_HEARTBEAT,
                 gaps_log=DEFAULT_GAPS_LOG,
                 interval=POLL_INTERVAL_SECONDS,
                 sleep=time.sleep,
                 now_fn=lambda: datetime.now(timezone.utc)):
        self.evaluator = evaluator or ShadowEvaluator(
            interval_seconds=interval)
        self.builder = CandleBuilder()
        self.stream = stream or PricingStream(
            builder=self.builder,
            state_file=DEFAULT_STREAM_STATE)
        self.heartbeat_file = Path(heartbeat_file)
        self.gaps_log = Path(gaps_log)
        self.interval = interval
        self.sleep = sleep
        self.now_fn = now_fn
        self._last_ok_at = None
        self._gap_open_since = None

    def _heartbeat(self, status, now=None):
        now = now or self.now_fn()
        _write_json(self.heartbeat_file, {
            "pid": os.getpid(),
            "updated_at": now.isoformat(),
            "in_session": in_session(now),
            "last_poll_status": status.get("status"),
            "last_ok_at": (self._last_ok_at.isoformat()
                           if self._last_ok_at else None),
            "stream_connected": self.stream.connected,
            "stream_last_error": self.stream.last_error,
            **self.builder.state(),
        })

    def _log_gap(self, start, end, reason):
        try:
            self.gaps_log.parent.mkdir(parents=True, exist_ok=True)
            with open(self.gaps_log, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({
                    "gap_start": start.isoformat(),
                    "gap_end": end.isoformat(),
                    "gap_seconds": round(
                        (end - start).total_seconds()),
                    "reason": reason,
                    "source": "feed_daemon",
                }) + "\n")
        except OSError:
            pass

    def poll_once(self):
        now = self.now_fn()
        status = self.evaluator.poll_once()
        if status.get("status") == "OK":
            if self._gap_open_since is not None:
                self._log_gap(self._gap_open_since, now,
                              "feed recovered")
                self._gap_open_since = None
            elif self._last_ok_at is not None and in_session(now):
                gap = (now - self._last_ok_at).total_seconds()
                if gap > GAP_LOG_THRESHOLD_SECONDS:
                    self._log_gap(self._last_ok_at, now,
                                  "poll cadence gap")
            self._last_ok_at = now
        elif status.get("status") == "FEED_FAILURE" \
                and self._gap_open_since is None:
            self._gap_open_since = self._last_ok_at or now
        self._heartbeat(status, now=now)
        return status

    def run(self, max_iterations=None):
        self.stream.start_thread()
        iterations = 0
        while max_iterations is None or iterations < max_iterations:
            started = time.monotonic()
            try:
                status = self.poll_once()
            except Exception as exc:  # daemon must survive poll bugs
                status = {"status": "FEED_FAILURE",
                          "last_feed_error": f"daemon poll raised: {exc}"}
                print(f"feed daemon: poll raised: {exc}", flush=True)
                self._heartbeat(status)
            print(f"{datetime.now(timezone.utc).isoformat()} "
                  f"feed daemon poll {json.dumps(status)}",
                  flush=True)
            iterations += 1
            if max_iterations is not None \
                    and iterations >= max_iterations:
                break
            if status.get("status") == "FEED_FAILURE":
                wait = min(60, status.get("backoff_seconds") or 30)
            elif status.get("status") in ("OUT_OF_SESSION",
                                          "SHADOW_OFF"):
                wait = 60
            else:
                wait = max(5, self.interval
                           - (time.monotonic() - started))
            self.sleep(wait)
        self.stream.stop()
        return {"status": "DONE"}


def acquire_lock(lock_file=DEFAULT_LOCK):
    """Single-instance lock; returns fd or None if already running."""
    lock_file = Path(lock_file)
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock_file, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    os.ftruncate(fd, 0)
    os.write(fd, str(os.getpid()).encode())
    return fd


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interval", type=int,
                        default=POLL_INTERVAL_SECONDS)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    lock_fd = acquire_lock()
    if lock_fd is None:
        print("feed daemon already running (lock held)", flush=True)
        return
    daemon = FeedDaemon(interval=args.interval)
    if args.once:
        daemon.stream.start_thread()
        print(json.dumps(daemon.poll_once()))
        daemon.stream.stop()
    else:
        daemon.run()


if __name__ == "__main__":
    main()
