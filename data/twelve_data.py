# AI Trading City — Twelve Data market feed
#
# FALLBACK feed for QQQ (Invesco QQQ Trust, Nasdaq 100 ETF).
# Primary feed since 2026-12-03 is iTick NQ1! (data/itick_nq.py).
# Twelve Data is kept as the fallback when no iTick key is set.
# NOTE: Twelve Data does NOT carry NQ futures — NQ, NQ-1 and NQ1!
# all return HTTP 404 on /quote and /time_series (tested live
# 2026-12-03 with Andy's real key), and symbol_search finds no NQ
# futures instrument. Its "US100" is a European ETF and "NDX" is
# a German company, so neither is the Nasdaq 100 either.
#
# API: Twelve Data time_series (REST, JSON, no SDK needed).
#   GET https://api.twelvedata.com/time_series
#       ?symbol=QQQ&interval=5min&outputsize=100&timezone=UTC&apikey=...
#
# Auth: TWELVE_DATA_API_KEY environment variable. No key is ever
# hardcoded here. Without a key this module returns None and the
# dashboard runs in its existing market-closed mode.
#
# Symbol: TWELVE_DATA_SYMBOL (default "QQQ" — Invesco QQQ Trust, the
# Nasdaq 100 ETF Andy chose 2026-12-03. NOTE: Twelve Data's "US100"
# is NOT the Nasdaq 100 — it is a European ETF — and "NDX" is a German
# company, so neither is a valid fallback. If Twelve Data rejects QQQ
# on a given plan, the API's exact error is printed and None is
# returned.
#
# Snapshot shape: identical to data/mt5_market_data.get_market_snapshot()
# (market, symbol, source, timestamp_utc, current_price{bid,ask,spread},
# Daily/4H/1H/M30/M15/5M candle lists, oldest first) so the setup /
# entry / risk / War Council engines do not change.
#
# Limits the code is honest about:
#   * Twelve Data time_series has NO bid/ask. current_price.bid is the
#     last closed 5M candle close; ask = bid + 0.01 and spread = 0.01
#     (QQQ's typical 1-cent spread), flagged with "spread_estimated":
#     True. Nothing here invents a live spread.
#   * Free (Basic) plan: 8 credits/min, 800/day. One snapshot refresh
#     costs 6 credits (one per timeframe). A 5-minute cache plus a
#     ~750-credit daily guard keeps a full US session inside the free
#     allowance. Real-time vs delayed on the free tier: QQQ is a US
#     ETF, and Twelve Data's Basic (free) pricing lists
#     "real-time US equities and ETFs", so QQQ should be real-time on
#     the free tier — unlike the US100 index, which is not listed and
#     appears to need Grow ($29/mo). The first live run with Andy's
#     key confirms it by comparing candle timestamps to market hours.
#   * No prices are ever invented: any timeframe returning no data
#     makes the whole snapshot None (market-closed mode).

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

BASE_URL = os.environ.get(
    "TWELVE_DATA_BASE_URL", "https://api.twelvedata.com"
)
DEFAULT_SYMBOL = os.environ.get("TWELVE_DATA_SYMBOL", "QQQ")

MARKET = "QQQ"
SOURCE_NAME = "Twelve Data"

# Twelve Data interval per city timeframe, with the same candle
# depth the MT5 feed used. One credit per timeframe per refresh.
INTERVALS = {
    "Daily": ("1day", 300),
    "4H": ("4h", 300),
    "1H": ("1h", 500),
    "M30": ("30min", 200),
    "M15": ("15min", 200),
    "5M": ("5min", 100),
}

# Estimated spread in dollars (Twelve Data has no bid/ask). QQQ
# typically trades on a 1-cent spread; 0.01 is used, flagged with
# "spread_estimated": True. Nothing here invents a live spread.
ESTIMATED_SPREAD = 0.01

# Snapshot cache: 5 minutes. The dashboard re-runs on every refresh;
# without this, each rerun would burn 6 credits.
CACHE_TTL_SECONDS = 300

# Free-plan daily guard (Basic = 800 credits/day). Stop fetching at
# ~750 so a stray loop cannot burn the whole allowance.
DAILY_CREDIT_CAP = 750
CREDITS_PER_SNAPSHOT = len(INTERVALS)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
USAGE_PATH = PROJECT_ROOT / "data" / "twelve_data_usage.json"

BRISBANE = ZoneInfo("Australia/Brisbane")

_CACHE = {"snapshot": None, "fetched_at": None}


# ============================================================
# DAILY CREDIT GUARD
# ============================================================

def _usage_today():
    """Return credits used so far today (UTC), from the state file."""
    try:
        if USAGE_PATH.exists():
            state = json.loads(USAGE_PATH.read_text(encoding="utf-8"))
            if state.get("date") == datetime.now(timezone.utc).date().isoformat():
                return int(state.get("credits", 0))
    except (ValueError, OSError, KeyError, TypeError):
        pass
    return 0


def _record_usage(credits):
    """Add `credits` to today's running total (best effort)."""
    try:
        USAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
        today = datetime.now(timezone.utc).date().isoformat()
        total = _usage_today() + credits
        USAGE_PATH.write_text(
            json.dumps({"date": today, "credits": total}),
            encoding="utf-8",
        )
    except OSError:
        pass


# ============================================================
# FETCH + PARSE
# ============================================================

def _fetch_series(api_key, symbol, interval, outputsize):
    """One time_series call. Returns the values list or None."""
    try:
        response = requests.get(
            f"{BASE_URL}/time_series",
            params={
                "symbol": symbol,
                "interval": interval,
                "outputsize": outputsize,
                "timezone": "UTC",
                "apikey": api_key,
            },
            timeout=20,
        )
    except requests.RequestException as exc:
        print(f"TWELVE DATA REQUEST FAILED ({interval}): {exc}")
        return None

    if response.status_code == 429:
        print(
            "TWELVE DATA RATE LIMITED (HTTP 429) — "
            "free plan is 8 credits/min, 800/day. "
            "Serving cached data if any; otherwise market-closed mode."
        )
        return None

    try:
        payload = response.json()
    except ValueError:
        print(
            f"TWELVE DATA BAD RESPONSE ({interval}): "
            f"HTTP {response.status_code}, not JSON."
        )
        return None

    if isinstance(payload, dict) and payload.get("status") == "error":
        print(
            "TWELVE DATA ERROR "
            f"({symbol} {interval}): {payload.get('message')}"
        )
        return None

    values = payload.get("values") if isinstance(payload, dict) else None
    if not values:
        print(f"TWELVE DATA NO DATA ({symbol} {interval})")
        return None

    return values


def _parse_candle(raw):
    """One Twelve Data values row -> the city's candle dict."""
    try:
        # Intraday: "2026-12-03 15:30:00". Daily: date only ("2026-12-02").
        raw_time = str(raw["datetime"])
        try:
            utc_time = datetime.strptime(
                raw_time, "%Y-%m-%d %H:%M:%S"
            ).replace(tzinfo=timezone.utc)
        except ValueError:
            utc_time = datetime.strptime(
                raw_time, "%Y-%m-%d"
            ).replace(tzinfo=timezone.utc)
        open_ = float(raw["open"])
        high = float(raw["high"])
        low = float(raw["low"])
        close = float(raw["close"])
    except (KeyError, TypeError, ValueError):
        return None

    volume_raw = raw.get("volume")
    try:
        volume = int(float(volume_raw)) if volume_raw is not None else 0
    except (TypeError, ValueError):
        volume = 0

    return {
        "time": utc_time.isoformat(),
        "server_time": utc_time.isoformat(),
        "utc_time": utc_time.isoformat(),
        "brisbane_time": utc_time.astimezone(BRISBANE).isoformat(),
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "tick_volume": volume,
        "spread": 0,
        "real_volume": volume,
        "raw_timestamp": int(utc_time.timestamp()),
    }


# ============================================================
# MARKET SNAPSHOT
# ============================================================

def get_market_snapshot():
    """
    Build the complete QQQ snapshot from Twelve Data, in the exact
    shape the engines expect (same as the MT5 feed).

    Returns the snapshot dict, or None when no live data is available
    (no key, API error, rate limit, or a timeframe with no data).
    Never invents prices.
    """
    global _CACHE

    now = datetime.now(timezone.utc)
    cached = _CACHE.get("snapshot")
    fetched_at = _CACHE.get("fetched_at")
    if cached is not None and fetched_at is not None:
        age = (now - fetched_at).total_seconds()
        if age < CACHE_TTL_SECONDS:
            return cached

    api_key = os.environ.get("TWELVE_DATA_API_KEY")
    if not api_key:
        print("TWELVE DATA NOT CONFIGURED")
        print("Set TWELVE_DATA_API_KEY (see .env.example).")
        print("Market-closed mode until a key is set.")
        return cached

    symbol = os.environ.get("TWELVE_DATA_SYMBOL", DEFAULT_SYMBOL)

    if _usage_today() + CREDITS_PER_SNAPSHOT > DAILY_CREDIT_CAP:
        print(
            "TWELVE DATA DAILY CREDIT GUARD — "
            f"~{DAILY_CREDIT_CAP} credits used today, pausing fetches. "
            "Serving cached data if any; otherwise market-closed mode."
        )
        return cached

    candles = {}
    for timeframe_name, (interval, count) in INTERVALS.items():
        values = _fetch_series(api_key, symbol, interval, count)
        if not values:
            return cached
        # Twelve Data returns newest first; the city wants oldest first.
        parsed = [
            candle
            for candle in (_parse_candle(row) for row in reversed(values))
            if candle is not None
        ]
        if not parsed:
            print(f"TWELVE DATA NO USABLE CANDLES ({timeframe_name})")
            return cached
        candles[timeframe_name] = parsed

    _record_usage(CREDITS_PER_SNAPSHOT)

    last_5m = candles["5M"][-1]
    bid = float(last_5m["close"])

    snapshot = {
        "market": MARKET,
        "symbol": symbol,
        "source": f"{SOURCE_NAME} {symbol}",
        "timestamp_utc": now.isoformat(),
        "current_price": {
            "bid": bid,
            "ask": bid + ESTIMATED_SPREAD,
            "spread": ESTIMATED_SPREAD,
            "spread_estimated": True,
            "server_time": last_5m["utc_time"],
            "utc_time": last_5m["utc_time"],
            "brisbane_time": last_5m["brisbane_time"],
            "raw_timestamp": last_5m["raw_timestamp"],
        },
        "Daily": candles["Daily"],
        "4H": candles["4H"],
        "1H": candles["1H"],
        "M30": candles["M30"],
        "M15": candles["M15"],
        "5M": candles["5M"],
    }

    _CACHE = {"snapshot": snapshot, "fetched_at": now}
    return snapshot


def clear_cache():
    """Drop the in-memory snapshot (tests / forced refresh)."""
    global _CACHE
    _CACHE = {"snapshot": None, "fetched_at": None}


# ============================================================
# STANDALONE TEST
# ============================================================

if __name__ == "__main__":
    snapshot = get_market_snapshot()
    if snapshot is None:
        print("NO MARKET SNAPSHOT AVAILABLE")
    else:
        print(f"Market:  {snapshot['market']}")
        print(f"Symbol:  {snapshot['symbol']}")
        print(f"Source:  {snapshot['source']}")
        print(f"Bid:     {snapshot['current_price']['bid']}")
        print(f"Ask:     {snapshot['current_price']['ask']} (estimated spread)")
        for timeframe_name in ["Daily", "4H", "1H", "M30", "M15", "5M"]:
            candles = snapshot[timeframe_name]
            print(
                f"{timeframe_name:>5} candles: {len(candles)} "
                f"(latest close {candles[-1]['close']} "
                f"@ {candles[-1]['brisbane_time']})"
            )
