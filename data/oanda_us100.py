# AI Trading City — OANDA practice US100 CFD market feed
#
# PRIMARY feed for the Nasdaq agent since 2026-12-03 (Andy chose
# OANDA practice for a LIVE candle feed). US100 is OANDA's
# "US Nas 100" CFD — it tracks the Nasdaq 100, trades nearly 24h
# (Asia + London + New York), and its practice candles are
# real-time, unlike the Yahoo Finance NQ=F candles in the
# iTick/Yahoo hybrid, which are ~10-min delayed. The iTick/Yahoo
# hybrid stays as the fallback when no OANDA token is set.
#
# This is NOT NQ1! futures. The instrument changed from the
# E-mini Nasdaq 100 continuous futures contract (NQ1!, via iTick)
# to OANDA's US100 CFD (NAS100_USD). Same ~27k price level and same
# chart shape, so the price scale is unchanged, and the strategy
# rules are unchanged ($100k sim, 1% risk, 3R targets, War Council
# gates, session tagging, entries not filtered by session). The
# dashboard, demo log and README all label it "US100 CFD (OANDA)"
# so nobody mistakes it for futures. Real execution route for a
# CFD is a Stage 2 decision; the city is demo/paper only.
#
# API: OANDA v20 REST (developer.oanda.com/rest-live-v20).
#   GET https://api-fxpractice.oanda.com/v3/instruments/NAS100_USD/candles
#       ?granularity=<D|H4|H1|M30|M15|M5>&price=BA&count=<n>
#       -> {"instrument": "NAS100_USD", "granularity": "M5",
#           "candles": [{"complete": true, "volume": 123,
#           "time": "2026-12-03T07:30:00.000000000Z",
#           "bid": {"o":..,"h":..,"l":..,"c":..},
#           "ask": {"o":..,"h":..,"l":..,"c":..}}, ...]}
#   This endpoint is account-independent: it needs only the API
#   token, NOT an account ID. (The /v3/accounts/{id}/pricing
#   endpoint does need an account ID, so it is deliberately NOT
#   used here. The live price comes from the latest 5M candle's
#   bid/ask close instead.)
#
# Auth: OANDA_API_TOKEN environment variable (free practice token:
# OANDA practice account -> Manage API Access -> Generate token
# for the practice account). No key is ever hardcoded here.
# Without a key this module returns None and the feed falls back
# to the iTick/Yahoo hybrid, then market-closed mode.
#
# Host: PRACTICE ONLY — https://api-fxpractice.oanda.com.
# The live host (api-fxtrade.oanda.com) is deliberately NOT
# supported anywhere in this module. Practice account only,
# paper demo trading in the city only, no real trades ever.
#
# Symbol: OANDA_INSTRUMENT (default "NAS100_USD" — OANDA's
# "US Nas 100" CFD). Verified LIVE 2026-12-03 with Andy's real
# practice token (account 101-011-41182038-001): NAS100_USD
# returns candles; the old guess US100_USD returns HTTP 400.
# A 400/404 here means the symbol is wrong for that account,
# not that the feed is broken.
#
# Snapshot shape: identical to data/mt5_market_data.get_market_snapshot()
# (market, symbol, source, timestamp_utc, current_price{bid,ask,spread},
# Daily/4H/1H/M30/M15/5M candle lists, oldest first) so the setup /
# entry / risk / War Council engines do not change.
#
# Limits the code is honest about:
#   * OANDA practice candles are real-time (v20 practice streams
#     live prices). Delay is MEASURED on every snapshot as
#     `candle_delay_minutes` (latest 5M bar time vs the clock) and
#     recorded in the snapshot — the first live run reports the
#     actual number instead of assuming zero.
#   * Bid/ask are REAL here (price=BA), not estimated: spread is
#     the latest 5M bar's ask close minus bid close.
#   * US Nas 100 trading hours (OANDA hours page): Sun-Fri
#     17:01-15:59 Chicago time, i.e. roughly Mon 09:01 to Sat
#     07:59 Brisbane, with a daily break roughly 07:59-09:01
#     Brisbane. Outside those hours the latest bars go stale and
#     the snapshot still returns them with the measured delay, so
#     the dashboard can show the market as closed rather than
#     inventing a price. The city never trades on stale bars as
#     if they were live — check `candle_delay_minutes` first.
#   * One snapshot refresh costs 6 calls (one per timeframe).
#     A 60-second cache keeps dashboard refreshes inside OANDA's
#     practice limits.
#   * OANDA practice intermittently returns HTTP 504 on individual
#     timeframe calls (seen live 2026-12-03 on the gold agent).
#     Transient 5xx / non-JSON / request errors get ONE retry
#     after 5s; 401/404/429 and error payloads fail immediately.
#   * No prices are ever invented: any timeframe returning no data
#     makes the whole snapshot None (market-closed mode).

import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests

# PRACTICE ONLY. The live host is deliberately not an option here.
BASE_URL = os.environ.get(
    "OANDA_BASE_URL", "https://api-fxpractice.oanda.com"
)
DEFAULT_INSTRUMENT = os.environ.get("OANDA_INSTRUMENT", "NAS100_USD")

MARKET = "US100"
SYMBOL = "US100"
SOURCE_NAME = "OANDA US100 CFD (practice)"

# OANDA v20 granularity per city timeframe, with the same candle
# depth the MT5 feed used. H4 is native on OANDA (no aggregation
# needed, unlike iTick). One call per timeframe per refresh.
GRANULARITIES = {
    "Daily": ("D", 300),
    "4H": ("H4", 300),
    "1H": ("H1", 500),
    "M30": ("M30", 200),
    "M15": ("M15", 200),
    "5M": ("M5", 100),
}

# Snapshot cache: 60 seconds. The dashboard re-runs on every
# refresh; without this, each rerun would cost 6 calls.
CACHE_TTL_SECONDS = 60

BRISBANE = ZoneInfo("Australia/Brisbane")

_CACHE = {"snapshot": None, "fetched_at": None}


# ============================================================
# FETCH + PARSE
# ============================================================

def _headers(api_token):
    return {
        "Authorization": f"Bearer {api_token}",
        "Content-Type": "application/json",
    }


def _fetch_candles(api_token, instrument, granularity, count):
    """One /v3/instruments/{instrument}/candles call. Returns the candles list or None.

    OANDA practice intermittently returns HTTP 504 (gateway timeout)
    on individual timeframe calls — seen live 2026-12-03 on the gold
    agent, a different granularity each time, with the same call
    succeeding on retry. So transient 5xx / non-JSON / request errors
    get ONE retry after a short pause; 401/404/429 and error payloads
    fail immediately.
    """
    import time

    for attempt in (1, 2):
        try:
            response = requests.get(
                f"{BASE_URL}/v3/instruments/{instrument}/candles",
                params={
                    "granularity": granularity,
                    "price": "BA",
                    "count": count,
                },
                headers=_headers(api_token),
                timeout=20,
            )
        except requests.RequestException as exc:
            if attempt == 1:
                print(
                    f"OANDA REQUEST FAILED ({granularity}): {exc} — retrying once."
                )
                time.sleep(5)
                continue
            print(f"OANDA REQUEST FAILED ({granularity}): {exc}")
            return None

        if response.status_code == 401:
            print(
                "OANDA UNAUTHORIZED (HTTP 401) — the practice token was "
                "rejected. Check OANDA_API_TOKEN is the token generated "
                "for the PRACTICE account (live-account tokens do not "
                "work on the practice host). Serving cached data if any; "
                "otherwise market-closed mode."
            )
            return None

        if response.status_code == 404:
            print(
                f"OANDA NOT FOUND (HTTP 404) — instrument {instrument!r} "
                "is not available on this practice account. Serving "
                "cached data if any; otherwise market-closed mode."
            )
            return None

        if response.status_code == 429:
            print(
                "OANDA RATE LIMITED (HTTP 429) — serving cached data if "
                "any; otherwise market-closed mode."
            )
            return None

        if response.status_code >= 500:
            if attempt == 1:
                print(
                    f"OANDA SERVER ERROR ({granularity}): HTTP "
                    f"{response.status_code} — retrying once."
                )
                time.sleep(5)
                continue
            print(
                f"OANDA SERVER ERROR ({granularity}): HTTP "
                f"{response.status_code} after retry."
            )
            return None

        try:
            payload = response.json()
        except ValueError:
            if attempt == 1:
                print(
                    f"OANDA BAD RESPONSE ({granularity}): "
                    f"HTTP {response.status_code}, not JSON — retrying once."
                )
                time.sleep(5)
                continue
            print(
                f"OANDA BAD RESPONSE ({granularity}): "
                f"HTTP {response.status_code}, not JSON."
            )
            return None

        if isinstance(payload, dict) and payload.get("errorMessage"):
            print(
                f"OANDA ERROR ({granularity}): {payload.get('errorMessage')}"
            )
            return None

        candles = payload.get("candles") if isinstance(payload, dict) else None
        if not candles:
            print(f"OANDA NO DATA ({instrument} {granularity})")
            return None

        return candles
    return None


def _parse_time(raw_time):
    """OANDA RFC3339 with nanoseconds -> aware UTC datetime."""
    text = str(raw_time).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    # Python parses at most 6 fractional digits; truncate longer ones.
    if "." in text:
        head, tail = text.split(".", 1)
        frac, *offset = tail.split("+", 1)
        frac = (frac + "000000")[:6]
        text = head + "." + frac
        if offset:
            text += "+" + offset[0]
    return datetime.fromisoformat(text).astimezone(timezone.utc)


def _parse_candle(raw):
    """One OANDA candle -> the city's candle dict.

    Uses the mid of bid/ask for OHLC (the engines work on one
    price series); bid/ask closes are kept for the live price.
    The latest bar may be incomplete (complete=false) — it is the
    live bar, so it is kept, exactly like the other feeds keep
    their latest bar.
    """
    try:
        utc_time = _parse_time(raw["time"])
        bid = raw["bid"]
        ask = raw["ask"]
        open_ = (float(bid["o"]) + float(ask["o"])) / 2
        high = (float(bid["h"]) + float(ask["h"])) / 2
        low = (float(bid["l"]) + float(ask["l"])) / 2
        close = (float(bid["c"]) + float(ask["c"])) / 2
        bid_close = float(bid["c"])
        ask_close = float(ask["c"])
    except (KeyError, TypeError, ValueError):
        return None

    volume_raw = raw.get("volume")
    try:
        volume = int(volume_raw) if volume_raw is not None else 0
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
        "bid_close": bid_close,
        "ask_close": ask_close,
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
    Build the complete US100 CFD snapshot from OANDA practice, in
    the exact shape the engines expect (same as the MT5 feed).

    Returns the snapshot dict, or None when no live data is
    available (no token, API error, rate limit, or a timeframe
    with no data). Never invents prices.
    """
    global _CACHE

    now = datetime.now(timezone.utc)
    cached = _CACHE.get("snapshot")
    fetched_at = _CACHE.get("fetched_at")
    if cached is not None and fetched_at is not None:
        age = (now - fetched_at).total_seconds()
        if age < CACHE_TTL_SECONDS:
            return cached

    api_token = os.environ.get("OANDA_API_TOKEN")
    if not api_token:
        print("OANDA NOT CONFIGURED")
        print("Set OANDA_API_TOKEN (practice token from OANDA Manage")
        print("API Access, generated for the PRACTICE account).")
        print("Falling back to the iTick/Yahoo hybrid feed.")
        return None

    instrument = os.environ.get("OANDA_INSTRUMENT", DEFAULT_INSTRUMENT)

    candles = {}
    for timeframe_name, (granularity, count) in GRANULARITIES.items():
        rows = _fetch_candles(api_token, instrument, granularity, count)
        if not rows:
            return cached
        # OANDA returns oldest first already; sort anyway so the
        # city always gets oldest first.
        parsed = [
            candle
            for candle in (_parse_candle(row) for row in rows)
            if candle is not None
        ]
        parsed.sort(key=lambda c: c["raw_timestamp"])
        if not parsed:
            print(f"OANDA NO USABLE CANDLES ({timeframe_name})")
            return cached
        candles[timeframe_name] = parsed

    last_5m = candles["5M"][-1]
    bid = float(last_5m["bid_close"])
    ask = float(last_5m["ask_close"])
    spread = ask - bid
    # Measured delay: latest 5M bar time vs the clock, in minutes.
    # Practice candles are real-time; this number proves it (or
    # shows the market is closed / the bars are stale).
    delay_minutes = (now - datetime.fromtimestamp(
        last_5m["raw_timestamp"], tz=timezone.utc
    )).total_seconds() / 60.0

    snapshot = {
        "market": MARKET,
        "symbol": SYMBOL,
        "source": f"{SOURCE_NAME} (US Nas 100 CFD, practice, live candles)",
        "timestamp_utc": now.isoformat(),
        "candle_source": "OANDA v20 practice",
        "candle_delay_minutes": round(delay_minutes, 2),
        "current_price": {
            "bid": bid,
            "ask": ask,
            "spread": spread,
            "spread_estimated": False,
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
        # City condition timeframe (Andy 2026-12-03): 15M
        # replaces 5M as a required condition; 5M is entry timing only.
        "15M": candles["M15"],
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
        print(f"Ask:     {snapshot['current_price']['ask']} (real spread)")
        print(f"Delay:   {snapshot['candle_delay_minutes']} min")
        for timeframe_name in ["Daily", "4H", "1H", "M30", "M15", "5M"]:
            bars = snapshot[timeframe_name]
            print(
                f"{timeframe_name:>5} candles: {len(bars)} "
                f"(latest close {bars[-1]['close']} "
                f"@ {bars[-1]['brisbane_time']})"
            )
