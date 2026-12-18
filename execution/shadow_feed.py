"""Nasdaq snapshot feed for the shadow evaluator via the OANDA helper.

The registered custom.oanda connection holds the practice
credential; the helper attaches a surrogate that Sentinel swaps on
approved requests.  No token ever appears here, in arguments, or in
logs.  This is the supported access path for a code-only service
process (the direct env-token feed in data/oanda_us100.py is for
the dashboard's Streamlit secrets).

Snapshot shape matches the live/backtest shape exactly (normaliser
shared with backtest.fetch_history).  60s in-process cache; one
retry on transient failure; failures raise so the evaluator backs
off.  Demo/paper only, practice host only.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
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


def _helper_path():
    return os.path.expanduser(os.environ.get("OANDA_HELPER", DEFAULT_HELPER))


def _fetch_candles(granularity, count, instrument="NAS100_USD"):
    cmd = [
        sys.executable, _helper_path(), "candles",
        "--instrument", instrument,
        "--granularity", granularity,
        "--price", "BA",
        "--count", str(count),
    ]
    last_error = None
    for attempt in (1, 2):
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=60)
        if proc.returncode == 0:
            try:
                return json.loads(proc.stdout).get("candles") or []
            except ValueError as exc:
                last_error = f"bad JSON: {exc}"
        else:
            last_error = f"rc={proc.returncode} {proc.stderr.strip()[:200]}"
        if attempt == 1:
            time.sleep(5)
    raise RuntimeError(f"OANDA helper fetch failed {granularity}: {last_error}")


def get_nasdaq_snapshot():
    """Complete US100 snapshot from OANDA practice via the helper."""
    now = datetime.now(timezone.utc)
    cached = _CACHE["snapshot"]
    if cached is not None and _CACHE["fetched_at"] is not None and \
            (now - _CACHE["fetched_at"]).total_seconds() < CACHE_TTL_SECONDS:
        return cached
    candles = {}
    for timeframe, (granularity, count) in GRANULARITIES.items():
        rows = _fetch_candles(granularity, count)
        # Includes the in-progress bar; the engine reads closed
        # candles only, exactly as live.
        parsed = [normalise_candle(row) for row in rows]
        parsed.sort(key=lambda c: c["raw_timestamp"])
        if not parsed:
            raise RuntimeError(f"no usable {timeframe} candles")
        candles[timeframe] = parsed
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
    try:
        rows = _fetch_candles("M5", 400, instrument="SPX500_USD")
        parsed = [normalise_candle(row) for row in rows]
        parsed.sort(key=lambda c: c["raw_timestamp"])
        snapshot["spx500_5m"] = parsed
        snapshot["spx500_source"] = "OANDA SPX500_USD practice (helper)"
        snapshot["spx500_error"] = None
    except Exception as exc:
        snapshot["spx500_5m"] = []
        snapshot["spx500_source"] = None
        snapshot["spx500_error"] = str(exc)[:200]
    # H13 inverse-bias context (Andy 17 Dec 18:56, logging only):
    # OANDA practice has no VIX or DXY instrument (verified
    # against the account instrument list, 121 instruments).
    # DXY is replicated synthetically from its six official
    # basket pairs/weights; failure never blocks the shadow.
    snapshot["dxy_components"] = {}
    snapshot["dxy_source"] = None
    snapshot["dxy_error"] = None
    try:
        for instrument in ("EUR_USD", "USD_JPY", "GBP_USD",
                           "USD_CAD", "USD_SEK", "USD_CHF"):
            rows = _fetch_candles("M5", 400, instrument=instrument)
            parsed = [normalise_candle(row) for row in rows]
            parsed.sort(key=lambda c: c["raw_timestamp"])
            snapshot["dxy_components"][instrument] = parsed
        snapshot["dxy_source"] = (
            "synthetic DXY from OANDA practice FX basket "
            "(official ICE weights)")
    except Exception as exc:
        snapshot["dxy_components"] = {}
        snapshot["dxy_error"] = str(exc)[:200]
    _CACHE["snapshot"] = snapshot
    _CACHE["fetched_at"] = now
    return snapshot


def get_latest_price_and_history(count=180, instrument="NAS100_USD"):
    """Latest bid/ask plus recent M1 bid closes for the lite chart.

    One helper call serves both the once-a-minute live tick price
    and the phone-lite line chart history (Andy, 18 Dec 2026).
    Returns (price_dict, [[epoch_seconds, bid_close], ...]).
    """
    rows = _fetch_candles("M1", count, instrument=instrument)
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
    rows = _fetch_candles("M1", 2, instrument=instrument)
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
