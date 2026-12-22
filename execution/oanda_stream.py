"""OANDA v20 pricing-stream client + tick candle builder.

Andy approved option 1 on 22 Dec 2026: fix the OANDA feed with the
streaming endpoint (up to 4 prices/sec) instead of buying a paid
feed; IBKR only once the city is proven profitable.

Transport: the registered custom.oanda connector helper
(``oanda.py stream``) holds the practice credential as a surrogate;
Sentinel swaps it only on registered hosts.  The stream host
(stream-fxpractice.oanda.com) must be registered on the connector
for the swap to happen -- until then the stream returns 401 and
this client logs it, backs off, and the evaluator keeps running on
REST snapshots (see feed_daemon).  No token ever appears here.

The candle builder turns PRICE ticks (bids/asks arrays) into the
same normalised candle dicts the REST snapshot produces
(backtest.fetch_history.normalise_candle shape), for M1/M5/M15/H1.
Heartbeats (type=HEARTBEAT, ~5s) update liveness only.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BRISBANE = ZoneInfo("Australia/Brisbane")
DEFAULT_HELPER = "~/workspace/custom-connectors/custom.oanda/bin/oanda.py"
GRANULARITY_SECONDS = {"M1": 60, "M5": 300, "M15": 900, "H1": 3600}
MAX_CANDLES = 1000


def _helper_path():
    return os.path.expanduser(os.environ.get("OANDA_HELPER", DEFAULT_HELPER))


def parse_tick_time(value):
    """RFC3339 (nanosecond) -> aware datetime, or None."""
    if not value:
        return None
    try:
        text = str(value).replace("Z", "+00:00")
        if "." in text:
            head, tail = text.split(".", 1)
            frac, _, tz = tail.partition("+")
            text = f"{head}.{frac[:6].ljust(6, '0')}+{tz or '00:00'}"
        dt = datetime.fromisoformat(text)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


class CandleBuilder:
    """Build normalised OHLC candles from bid/ask ticks."""

    def __init__(self, granularities=("M1", "M5", "M15", "H1")):
        self.granularities = tuple(granularities)
        self.candles = {g: {} for g in self.granularities}  # start->dict
        self.last_tick_at = None
        self.last_bid = None
        self.last_ask = None
        self.tick_count = 0
        self.heartbeat_count = 0
        self._lock = threading.Lock()

    def on_message(self, msg):
        """One stream JSON object. Returns True if it was a price."""
        if not isinstance(msg, dict):
            return False
        if msg.get("type") == "HEARTBEAT":
            with self._lock:
                self.heartbeat_count += 1
                self.last_tick_at = parse_tick_time(msg.get("time")) \
                    or self.last_tick_at
            return False
        bids, asks = msg.get("bids") or [], msg.get("asks") or []
        if not bids or not asks:
            return False
        try:
            bid = float(bids[0]["price"])
            ask = float(asks[0]["price"])
        except (KeyError, TypeError, ValueError):
            return False
        when = parse_tick_time(msg.get("time")) or datetime.now(timezone.utc)
        with self._lock:
            self.tick_count += 1
            self.last_tick_at = when
            self.last_bid, self.last_ask = bid, ask
            epoch = int(when.timestamp())
            for gran in self.granularities:
                span = GRANULARITY_SECONDS[gran]
                start = epoch - (epoch % span)
                bucket = self.candles[gran]
                candle = bucket.get(start)
                if candle is None:
                    candle = bucket[start] = {
                        "start": start,
                        "bid_o": bid, "bid_h": bid,
                        "bid_l": bid, "bid_c": bid,
                        "ask_o": ask, "ask_h": ask,
                        "ask_l": ask, "ask_c": ask,
                        "volume": 0,
                    }
                    if len(bucket) > MAX_CANDLES:
                        for old in sorted(bucket)[:len(bucket) - MAX_CANDLES]:
                            del bucket[old]
                candle["bid_h"] = max(candle["bid_h"], bid)
                candle["bid_l"] = min(candle["bid_l"], bid)
                candle["bid_c"] = bid
                candle["ask_h"] = max(candle["ask_h"], ask)
                candle["ask_l"] = min(candle["ask_l"], ask)
                candle["ask_c"] = ask
                candle["volume"] += 1
        return True

    def series(self, granularity, now=None):
        """Normalised candles (REST snapshot shape), oldest first."""
        now = now or datetime.now(timezone.utc)
        span = GRANULARITY_SECONDS[granularity]
        with self._lock:
            rows = [dict(self.candles[granularity][k])
                    for k in sorted(self.candles[granularity])]
        out = []
        for row in rows:
            start_dt = datetime.fromtimestamp(row["start"], timezone.utc)

            def mid(side):
                return (row[f"bid_{side}"] + row[f"ask_{side}"]) / 2.0

            out.append({
                "time": start_dt.isoformat(),
                "server_time": start_dt.isoformat(),
                "utc_time": start_dt.isoformat(),
                "brisbane_time": start_dt.astimezone(BRISBANE).isoformat(),
                "open": mid("o"), "high": mid("h"),
                "low": mid("l"), "close": mid("c"),
                "bid_open": row["bid_o"], "bid_high": row["bid_h"],
                "bid_low": row["bid_l"], "bid_close": row["bid_c"],
                "ask_open": row["ask_o"], "ask_high": row["ask_h"],
                "ask_low": row["ask_l"], "ask_close": row["ask_c"],
                "tick_volume": row["volume"],
                "spread": 0,
                "real_volume": row["volume"],
                "raw_timestamp": row["start"],
                "complete": row["start"] + span <= int(now.timestamp()),
                "_start_dt": start_dt,
                "source": "oanda_stream",
            })
        return out

    def state(self):
        with self._lock:
            return {
                "tick_count": self.tick_count,
                "heartbeat_count": self.heartbeat_count,
                "last_tick_at": (self.last_tick_at.isoformat()
                                 if self.last_tick_at else None),
                "last_bid": self.last_bid,
                "last_ask": self.last_ask,
            }


class PricingStream:
    """Persistent pricing-stream connection with reconnection.

    Runs the connector helper as a subprocess and reads its stdout
    line by line.  Reconnects with exponential backoff (5s doubling
    to 300s); a 401 (stream host not yet registered on the
    connector) backs off to the cap and keeps retrying slowly, so
    registering the host heals the feed without a restart.
    """

    def __init__(self, builder=None, account=None,
                 instruments="NAS100_USD", state_file=None,
                 log=print):
        self.builder = builder or CandleBuilder()
        self.account = account
        self.instruments = instruments
        self.state_file = Path(state_file) if state_file else None
        self.log = log
        self.connected = False
        self.last_error = None
        self.reconnects = 0
        self._stop = threading.Event()
        self._proc = None

    def _resolve_account(self):
        if self.account:
            return self.account
        proc = subprocess.run(
            [sys.executable, _helper_path(), "accounts"],
            capture_output=True, text=True, timeout=30)
        accounts = json.loads(proc.stdout).get("accounts") or []
        if not accounts:
            raise RuntimeError("no OANDA practice account visible")
        self.account = accounts[0]["id"]
        return self.account

    def _write_state(self):
        if not self.state_file:
            return
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "connected": self.connected,
            "reconnects": self.reconnects,
            "last_error": self.last_error,
            **self.builder.state(),
        }
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload), encoding="utf-8")
            tmp.replace(self.state_file)
        except OSError:
            pass

    def run_once(self, max_lines=None):
        """One connection. Returns lines read; raises on failure."""
        account = self._resolve_account()
        cmd = [sys.executable, _helper_path(), "stream",
               "--account", account,
               "--instruments", self.instruments]
        self._proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, bufsize=1)
        lines = 0
        try:
            for line in self._proc.stdout:
                if self._stop.is_set():
                    break
                line = line.strip()
                if not line:
                    continue
                lines += 1
                self.connected = True
                try:
                    self.builder.on_message(json.loads(line))
                except ValueError:
                    continue
                if lines % 20 == 0:
                    self._write_state()
                if max_lines and lines >= max_lines:
                    break
        finally:
            self.connected = False
            if self._proc.poll() is None:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
            stderr = ""
            try:
                stderr = (self._proc.stderr.read() or "")[-800:]
            except Exception:
                pass
            self._write_state()
        if lines == 0:
            raise RuntimeError(
                f"pricing stream closed with no data: {stderr.strip()}")
        return lines

    def run_forever(self):
        backoff = 5
        while not self._stop.is_set():
            try:
                self.run_once()
                backoff = 5
                self.last_error = None
            except Exception as exc:
                self.last_error = str(exc)[:400]
                self.log(f"oanda stream: {self.last_error} "
                         f"(retry in {backoff}s)")
                if "401" in self.last_error:
                    backoff = 300  # host unregistered; heal slowly
            self.reconnects += 1
            self._write_state()
            self._stop.wait(backoff)
            backoff = min(300, backoff * 2)

    def start_thread(self):
        thread = threading.Thread(
            target=self.run_forever, name="oanda-pricing-stream",
            daemon=True)
        thread.start()
        return thread

    def stop(self):
        self._stop.set()
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
