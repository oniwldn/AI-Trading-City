"""Nasdaq snapshot feed for the shadow evaluator via the OANDA helper.

The registered custom.oanda connection holds the practice
credential; the helper attaches a surrogate that Sentinel swaps on
approved requests.  No token ever appears here, in arguments, or in
logs.  This is the supported access path for a code-only service
process (the direct env-token feed in data/oanda_us100.py is for
the dashboard's Streamlit secrets).

Snapshot shape matches the live/backtest shape exactly (normaliser
shared with backtest.fetch_history).  60s in-process cache.

Feed robustness (22 Dec 2026, after FEED_FAILURE gaps of 43m/1h46m/
2h08m that day): the six core granularities are fetched in parallel
(was 13 sequential helper calls, so stacked 30s helper timeouts
could stretch one poll past 12 minutes), each with up to 4 attempts,
a 20s subprocess timeout (was 60s) and exponential backoff with
jitter.  A subprocess timeout is retryable (it previously raised
straight past the retry loop).  HTTP 429 gets one long-backoff
retry only; 401/403/407 fail fast (auth does not heal in seconds;
407 egress-proxy auth under systemd was the 22 Dec root cause —
the same env file works from an agent shell, so proxy auth is
session-bound and the recovery cron now polls directly when the
feed is stale).
Errors keep the TAIL of the helper's stderr — the old head-200
truncation cut off the actual exception, so the 22 Dec failures
were undiagnosable from the log.  Logging-only context (SPX500,
synthetic DXY) is fetched in parallel with a short timeout and one
retry, and still never blocks the Nasdaq snapshot.  No fallback
instrument is substituted: Twelve Data here is QQQ-only (different
price scale/hours) and iTick NQ errored on test 22 Dec — mixing
either into NAS100_USD levels would corrupt the journal.
Demo/paper only, practice host only.
"""

from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from backtest.fetch_history import normalise_candle

DEFAULT_HELPER = "~/workspace/custom-connectors/custom.oanda/bin/oanda.py"
GRANULARITIES = {
    "Daily": ("D", 300),
    "4H": ("H4", 300),
    "1H": ("H1", 500),
    "M15": ("M15", 300),
    "5M": ("M5", 400),
    "1M": ("M1", 900),
}
CACHE_TTL_SECONDS = 60
_CACHE = {"snapshot": None, "fetched_at": None}
# Core fetch: 4 attempts x 20s timeout + 2/5/12s backoff bounds one
# granularity at ~100s worst case; parallel across granularities.
CORE_ATTEMPTS = 4
CORE_TIMEOUT_SECONDS = 20
CORE_BACKOFF_SECONDS = (2, 5, 12)
# Logging-only context must never eat the poll: 2 x 12s + 3s.
OPTIONAL_ATTEMPTS = 2
OPTIONAL_TIMEOUT_SECONDS = 12
OPTIONAL_BACKOFF_SECONDS = (3,)
RATE_LIMIT_BACKOFF_SECONDS = 20
_HTTP_CODE = re.compile(r"(?:HTTP Error|Tunnel connection failed:) (\d{3})")


def _helper_path():
    return os.path.expanduser(os.environ.get("OANDA_HELPER", DEFAULT_HELPER))


def _error_tail(text, limit=400):
    """Last lines of a traceback: where the exception actually is."""
    lines = [ln.strip() for ln in (text or "").strip().splitlines()
             if ln.strip()]
    return " | ".join(lines[-3:])[-limit:] if lines else "no stderr"


def _fetch_candles(granularity, count, instrument="NAS100_USD",
                   attempts=CORE_ATTEMPTS,
                   timeout=CORE_TIMEOUT_SECONDS,
                   backoff=CORE_BACKOFF_SECONDS):
    cmd = [
        sys.executable, _helper_path(), "candles",
        "--instrument", instrument,
        "--granularity", granularity,
        "--price", "BA",
        "--count", str(count),
    ]
    last_error = None
    for attempt in range(1, attempts + 1):
        wait = None
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=timeout)
        except subprocess.TimeoutExpired:
            last_error = f"timeout after {timeout}s (attempt {attempt})"
        except OSError as exc:
            last_error = f"spawn failed: {exc} (attempt {attempt})"
        else:
            if proc.returncode == 0:
                try:
                    return json.loads(proc.stdout).get("candles") or []
                except ValueError as exc:
                    last_error = f"bad JSON: {exc} (attempt {attempt})"
            else:
                tail = _error_tail(proc.stderr)
                last_error = f"rc={proc.returncode} {tail} (attempt {attempt})"
                match = _HTTP_CODE.search(proc.stderr or "")
                code = int(match.group(1)) if match else None
                if code in (401, 403, 407):
                    # 407 = egress-proxy auth (the actual 22 Dec
                    # root cause under systemd): cannot heal
                    # inside one poll, fail fast and let the
                    # recovery cron poll from a proxy-valid shell.
                    break
                if code == 429:
                    if attempt >= 2:
                        break  # rate limited: stop, evaluator backs off
                    wait = RATE_LIMIT_BACKOFF_SECONDS
        if attempt < attempts:
            if wait is None:
                idx = min(attempt - 1, len(backoff) - 1)
                wait = backoff[idx] + random.uniform(0, 1)
            time.sleep(wait)
    raise RuntimeError(
        f"OANDA helper fetch failed {instrument} {granularity}: "
        f"{last_error}")


def get_nasdaq_snapshot():
    """Complete US100 snapshot from OANDA practice via the helper."""
    now = datetime.now(timezone.utc)
    cached = _CACHE["snapshot"]
    if cached is not None and _CACHE["fetched_at"] is not None and \
            (now - _CACHE["fetched_at"]).total_seconds() < CACHE_TTL_SECONDS:
        return cached
    fetch_started = time.monotonic()
    candles = {}
    # Parallel core fetch: one slow granularity no longer queues
    # behind five others (22 Dec coverage fix).
    with ThreadPoolExecutor(max_workers=len(GRANULARITIES)) as pool:
        futures = {
            timeframe: pool.submit(_fetch_candles, granularity, count)
            for timeframe, (granularity, count) in GRANULARITIES.items()
        }
        for timeframe, future in futures.items():
            rows = future.result()  # raises -> evaluator backs off
            # Includes the in-progress bar; the engine reads closed
            # candles only, exactly as live.
            parsed = [normalise_candle(row) for row in rows]
            parsed.sort(key=lambda c: c["raw_timestamp"])
            if not parsed:
                raise RuntimeError(f"no usable {timeframe} candles")
            candles[timeframe] = parsed
    core_fetch_seconds = round(time.monotonic() - fetch_started, 2)
    last = candles["5M"][-1]
    snapshot = {
        "market": "US100", "symbol": "US100",
        "source": "OANDA US100 CFD (practice, via custom.oanda helper)",
        "timestamp_utc": now.isoformat(),
        "candle_source": "OANDA v20 practice",
        "current_price": {
            "bid": last["bid_close"], "ask": last["ask_close"],
            "spread": last["ask_close"] - last["bid_close"],
            "spread_estimated": False,
            "utc_time": last["utc_time"],
            "raw_timestamp": last["raw_timestamp"],
        },
        "Daily": candles["Daily"], "4H": candles["4H"],
        "1H": candles["1H"], "M15": candles["M15"],
        "15M": candles["M15"], "5M": candles["5M"],
        "1M": candles["1M"],
    }
    # H13 ES concordance context (logging only): SPX500 5M via the
    # same helper.  Failure never blocks the Nasdaq shadow — the
    # engine logs es_concordance.available=false with the error.
    optional = {"attempts": OPTIONAL_ATTEMPTS,
                "timeout": OPTIONAL_TIMEOUT_SECONDS,
                "backoff": OPTIONAL_BACKOFF_SECONDS}
    try:
        rows = _fetch_candles("M5", 400, instrument="SPX500_USD",
                              **optional)
        parsed = [normalise_candle(row) for row in rows]
        parsed.sort(key=lambda c: c["raw_timestamp"])
        snapshot["spx500_5m"] = parsed
        snapshot["spx500_source"] = "OANDA SPX500_USD practice (helper)"
        snapshot["spx500_error"] = None
    except Exception as exc:
        snapshot["spx500_5m"] = []
        snapshot["spx500_source"] = None
        snapshot["spx500_error"] = str(exc)[:400]
    # H13 inverse-bias context (Andy 17 Dec 18:56, logging only):
    # OANDA practice has no VIX or DXY instrument (verified
    # against the account instrument list, 121 instruments).
    # DXY is replicated synthetically from its six official
    # basket pairs/weights; failure never blocks the shadow.
    snapshot["dxy_components"] = {}
    snapshot["dxy_source"] = None
    snapshot["dxy_error"] = None
    try:
        dxy_instruments = ("EUR_USD", "USD_JPY", "GBP_USD",
                           "USD_CAD", "USD_SEK", "USD_CHF")
        with ThreadPoolExecutor(max_workers=len(dxy_instruments)) as pool:
            futures = {
                instrument: pool.submit(
                    _fetch_candles, "M5", 400,
                    instrument=instrument, **optional)
                for instrument in dxy_instruments
            }
            for instrument, future in futures.items():
                rows = future.result()
                parsed = [normalise_candle(row) for row in rows]
                parsed.sort(key=lambda c: c["raw_timestamp"])
                snapshot["dxy_components"][instrument] = parsed
        snapshot["dxy_source"] = (
            "synthetic DXY from OANDA practice FX basket "
            "(official ICE weights)")
    except Exception as exc:
        snapshot["dxy_components"] = {}
        snapshot["dxy_error"] = str(exc)[:400]
    snapshot["feed_meta"] = {
        "core_fetch_seconds": core_fetch_seconds,
        "total_fetch_seconds": round(
            time.monotonic() - fetch_started, 2),
        "parallel_core": True,
    }
    _CACHE["snapshot"] = snapshot
    _CACHE["fetched_at"] = now
    return snapshot


def get_latest_price_and_history(count=180, instrument="NAS100_USD"):
    """Latest bid/ask plus recent M1 bid closes for the lite chart.

    One helper call serves both the once-a-minute live tick price
    and the phone-lite line chart history (Andy, 18 Dec 2026).
    Returns (price_dict, [[epoch_seconds, bid_close], ...]).
    """
    rows = _fetch_candles("M1", count, instrument=instrument,
                          attempts=2, timeout=12, backoff=(3,))
    parsed = [normalise_candle(row) for row in rows]
    parsed.sort(key=lambda c: c["raw_timestamp"])
    if not parsed:
        raise RuntimeError("no usable M1 candles for latest price")
    last = parsed[-1]
    price = {
        "bid": last["bid_close"],
        "ask": last["ask_close"],
        "spread": last["ask_close"] - last["bid_close"],
        "utc_time": last["utc_time"],
        "raw_timestamp": last["raw_timestamp"],
        "source": "OANDA US100 CFD (practice, via custom.oanda helper)",
    }
    history = [[c["raw_timestamp"], round(c["bid_close"], 2)]
               for c in parsed]
    return price, history


def get_latest_price(instrument="NAS100_USD"):
    """Latest bid/ask from the in-progress 1M candle (lightweight).

    Used by the evaluator's once-a-minute live-tick publish while a
    shadow trade is open, so the dashboard banner/tower can update
    without a page refresh.  Same helper/surrogate path; no token.
    """
    rows = _fetch_candles("M1", 2, instrument=instrument,
                          attempts=2, timeout=12, backoff=(3,))
    parsed = [normalise_candle(row) for row in rows]
    parsed.sort(key=lambda c: c["raw_timestamp"])
    if not parsed:
        raise RuntimeError("no usable M1 candles for latest price")
    last = parsed[-1]
    return {
        "bid": last["bid_close"],
        "ask": last["ask_close"],
        "spread": last["ask_close"] - last["bid_close"],
        "utc_time": last["utc_time"],
        "raw_timestamp": last["raw_timestamp"],
        "source": "OANDA US100 CFD (practice, via custom.oanda helper)",
    }
