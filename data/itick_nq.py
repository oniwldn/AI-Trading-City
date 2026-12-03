# AI Trading City — iTick NQ1! market feed
#
# Cloud market-data feed for NQ1! — the continuous front-month
# E-mini Nasdaq 100 futures contract (CME, TradingView symbol
# NQ1!), so the city can run 24/7 on Linux with NO PC and NO MT5
# terminal, and trade through Asia and London as well as New York.
#
# Why iTick, why not Twelve Data: Twelve Data was tested live on
# 2026-12-03 with Andy's real key — NQ, NQ-1 and NQ1! all return
# HTTP 404 on /quote and /time_series, and symbol_search finds no
# NQ futures instrument at all. Twelve Data does not carry NQ
# futures. iTick (itick.org) lists NQ on CME with real-time quotes
# and OHLCV k-line bars on a free plan ($0, time-limited, personal
# use). OANDA US100 CFD was the agreed fallback and was NOT used,
# because a genuine NQ1! route exists via iTick.
#
# API: iTick REST (docs.itick.org), token in the "token" header.
#   GET https://api.itick.org/future/quote?region=US&code=NQ
#       -> {"code":0, "data":{"s":"NQ","ld":27451.5,"o":...,"h":...,
#          "l":...,"t":<ms>,"v":...,"tu":...,"ch":...,"chp":...}}
#   GET https://api.itick.org/future/kline?region=US&code=NQ
#       &kType=<2|3|4|5|8>&limit=<n>
#       -> {"code":0, "data":[{"t":<ms>,"o":..,"h":..,"l":..,"c":..,
#          "v":..,"tu":..}, ...]}
#   kType: 1=1min, 2=5min, 3=15min, 4=30min, 5=1h, 8=1day,
#   9=1week, 10=1month. There is NO 4H kType, so 4H is aggregated
#   from 1H bars, and 15M/30M are aggregated from 5M bars.
#
# Auth: ITICK_API_KEY environment variable (free token from
# itick.org signup). No key is ever hardcoded here. Without a key
# this module returns None and the dashboard runs in its existing
# market-closed mode. The token is sent ONLY as the "token" header.
#
# Symbol: ITICK_CODE (default "NQ"), region ITICK_REGION ("US").
# The city's display symbol is NQ1! — the continuous contract the
# code NQ represents on iTick (front-month, auto-rolling).
#
# Snapshot shape: identical to data/mt5_market_data.get_market_snapshot()
# (market, symbol, source, timestamp_utc, current_price{bid,ask,spread},
# Daily/4H/1H/M30/M15/5M candle lists, oldest first) so the setup /
# entry / risk / War Council engines do not change.
#
# Limits the code is honest about:
#   * iTick futures /quote has NO bid/ask fields — only the latest
#     price ("ld"). current_price.bid is that latest price; ask =
#     bid + 0.5 and spread = 0.5 (NQ tick is 0.25 pts; ~0.5 pts is a
#     typical spread), flagged with "spread_estimated": True.
#     Nothing here invents a live spread.
#   * Free plan: 5 REST calls/minute, time-limited. One snapshot
#     refresh costs 4 calls (quote + 5M + 1H + Daily kline).
#     A 5-minute cache keeps a refresh inside the limit; the
#     dashboard must not call this more often than the cache allows.
#   * 4H candles are aggregated from 1H bars and 15M/30M from 5M
#     bars, so their history is shorter than the old Twelve Data
#     feed (4H ~125 bars from 500 1H bars; 15M ~200 bars from 1200
#     5M bars). The engines use recent structure, so this is fine.
#   * Real-time vs delayed: iTick's NQ page and free-plan FAQ say
#     real-time quotes and k-line are included on the free plan.
#     Tested live 2026-12-03 on the free host api-free.itick.org:
#     /future/quote works and is REAL-TIME (NQ $27,480.75, timestamp
#     07:39 UTC = the minute of the call), but /future/kline returns
#     EMPTY data for NQ and for the specific contract NQZ26, all
#     kTypes (1/2/5/8) and limits up to 500. So on the free plan
#     iTick is quote-only. Candle history therefore comes from
#     Yahoo Finance chart API (NQ=F, E-mini Nasdaq 100 futures,
#     public, no key) — tested live 2026-12-03: 1m/5m/15m/30m/60m/
#     1d all return full bars, last bar ~10 min behind real time
#     (Yahoo futures are ~10-min delayed). The hybrid is labelled
#     in every snapshot so the dashboard never hides the delay.
#   * No prices are ever invented: any fetch returning no data
#     makes the whole snapshot None (market-closed mode).

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

BASE_URL = os.environ.get("ITICK_BASE_URL", "https://api-free.itick.org")
DEFAULT_CODE = os.environ.get("ITICK_CODE", "NQ")
DEFAULT_REGION = os.environ.get("ITICK_REGION", "US")

MARKET = "NQ1!"
SYMBOL = "NQ1!"
SOURCE_NAME = "iTick NQ1!"

# iTick kType per city timeframe. 4H has no kType — aggregated
# from 1H. 15M/30M aggregated from 5M (see _aggregate()).
# (kType, limit): limits chosen to give useful history while
# staying inside the free plan.
KTYPES = {
    "Daily": (8, 300),
    "1H": (5, 500),
    "5M": (2, 1200),
}

# Estimated spread in points (iTick /quote has no bid/ask).
# NQ tick is 0.25 pts; ~0.5 pts is a typical spread.
ESTIMATED_SPREAD = 0.5

# Snapshot cache: 5 minutes. The free plan allows 5 REST calls
# per minute and one refresh costs 4, so the cache is what keeps
# the city inside the limit.
CACHE_TTL_SECONDS = 300

BRISBANE = ZoneInfo("Australia/Brisbane")

_CACHE = {"snapshot": None, "fetched_at": None}

# Yahoo Finance chart API (public, no key) — candle-history fallback
# for NQ=F, the E-mini Nasdaq 100 futures contract. iTick's free
# host returns empty /future/kline data, so this is what supplies
# the OHLCV bars. Yahoo futures are ~10-min delayed; the snapshot
# always records the measured delay in `candle_delay_minutes`.
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/NQ=F"
YAHOO_SERIES = {
    "Daily": ("1d", "6mo"),
    "1H": ("60m", "1mo"),
    "5M": ("5m", "5d"),
}


# ============================================================
# FETCH + PARSE
# ============================================================

def _headers(api_key):
    return {"accept": "application/json", "token": api_key}


def _get(api_key, path, params):
    """One iTick GET. Returns the parsed JSON dict or None."""
    try:
        response = requests.get(
            f"{BASE_URL}{path}",
            params=params,
            headers=_headers(api_key),
            timeout=20,
        )
    except requests.RequestException as exc:
        print(f"ITICK REQUEST FAILED ({path}): {exc}")
        return None

    if response.status_code == 429:
        print(
            "ITICK RATE LIMITED (HTTP 429) — "
            "free plan is 5 REST calls/min. "
            "Serving cached data if any; otherwise market-closed mode."
        )
        return None

    try:
        payload = response.json()
    except ValueError:
        print(
            f"ITICK BAD RESPONSE ({path}): "
            f"HTTP {response.status_code}, not JSON."
        )
        return None

    if not isinstance(payload, dict) or payload.get("code") != 0:
        print(
            f"ITICK ERROR ({path}): "
            f"{payload.get('msg') if isinstance(payload, dict) else payload}"
        )
        return None
    return payload


def _fetch_kline(api_key, ktype, limit):
    """One /future/kline call. Returns the data list or None."""
    payload = _get(
        api_key,
        "/future/kline",
        {
            "region": os.environ.get("ITICK_REGION", DEFAULT_REGION),
            "code": os.environ.get("ITICK_CODE", DEFAULT_CODE),
            "kType": ktype,
            "limit": limit,
        },
    )
    if payload is None:
        return None
    data = payload.get("data")
    if not data:
        print(f"ITICK NO DATA (kType {ktype})")
        return None
    return data


def _parse_candle(raw):
    """One iTick kline row -> the city's candle dict."""
    try:
        ms = int(raw["t"])
        utc_time = datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
        open_ = float(raw["o"])
        high = float(raw["h"])
        low = float(raw["l"])
        close = float(raw["c"])
    except (KeyError, TypeError, ValueError):
        return None

    volume_raw = raw.get("v")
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


def _parse_kline(rows):
    """Kline rows (any order) -> candles, oldest first."""
    parsed = [c for c in (_parse_candle(r) for r in rows) if c]
    parsed.sort(key=lambda c: c["raw_timestamp"])
    return parsed


def _fetch_yahoo(interval, range_):
    """One Yahoo Finance chart call for NQ=F. Returns candle list or None."""
    try:
        response = requests.get(
            YAHOO_URL,
            params={"range": range_, "interval": interval, "includePrePost": "false"},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=20,
        )
    except requests.RequestException as exc:
        print(f"YAHOO REQUEST FAILED ({interval}): {exc}")
        return None
    if response.status_code != 200:
        print(f"YAHOO HTTP {response.status_code} ({interval})")
        return None
    try:
        payload = response.json()
    except ValueError:
        print(f"YAHOO BAD RESPONSE ({interval}): not JSON")
        return None
    try:
        result = payload["chart"]["result"][0]
        timestamps = result["timestamp"]
        quote = result["indicators"]["quote"][0]
    except (KeyError, TypeError, IndexError):
        print(f"YAHOO NO DATA ({interval}): {payload.get('chart', {}).get('error')}")
        return None
    candles = []
    for i, ts in enumerate(timestamps):
        try:
            close = quote["close"][i]
            if close is None:
                continue
            utc_time = datetime.fromtimestamp(int(ts), tz=timezone.utc)
            candles.append({
                "time": utc_time.isoformat(),
                "server_time": utc_time.isoformat(),
                "utc_time": utc_time.isoformat(),
                "brisbane_time": utc_time.astimezone(BRISBANE).isoformat(),
                "open": float(quote["open"][i]),
                "high": float(quote["high"][i]),
                "low": float(quote["low"][i]),
                "close": float(close),
                "tick_volume": int(quote["volume"][i] or 0),
                "spread": 0,
                "real_volume": int(quote["volume"][i] or 0),
                "raw_timestamp": int(ts),
            })
        except (KeyError, TypeError, ValueError, IndexError):
            continue
    candles.sort(key=lambda c: c["raw_timestamp"])
    return candles or None


def _fetch_yahoo_all():
    """All three base Yahoo series. Returns dict or None."""
    raw = {}
    for name, (interval, range_) in YAHOO_SERIES.items():
        candles = _fetch_yahoo(interval, range_)
        if not candles:
            print(f"YAHOO NO USABLE CANDLES ({name})")
            return None
        raw[name] = candles
    return raw


def _aggregate(candles, minutes):
    """
    Aggregate finer candles into coarser ones (e.g. 5M -> 15M).
    Buckets align to UTC boundaries. Returns oldest-first candles.
    """
    if not candles:
        return []
    bucket_seconds = minutes * 60
    grouped = {}
    order = []
    for candle in candles:
        bucket = (candle["raw_timestamp"] // bucket_seconds) * bucket_seconds
        if bucket not in grouped:
            grouped[bucket] = {
                "time": datetime.fromtimestamp(
                    bucket, tz=timezone.utc
                ).isoformat(),
                "server_time": datetime.fromtimestamp(
                    bucket, tz=timezone.utc
                ).isoformat(),
                "utc_time": datetime.fromtimestamp(
                    bucket, tz=timezone.utc
                ).isoformat(),
                "brisbane_time": datetime.fromtimestamp(
                    bucket, tz=timezone.utc
                )
                .astimezone(BRISBANE)
                .isoformat(),
                "open": candle["open"],
                "high": candle["high"],
                "low": candle["low"],
                "close": candle["close"],
                "tick_volume": candle["tick_volume"],
                "spread": 0,
                "real_volume": candle["real_volume"],
                "raw_timestamp": bucket,
            }
            order.append(bucket)
        else:
            bar = grouped[bucket]
            bar["high"] = max(bar["high"], candle["high"])
            bar["low"] = min(bar["low"], candle["low"])
            bar["close"] = candle["close"]
            bar["tick_volume"] += candle["tick_volume"]
            bar["real_volume"] += candle["real_volume"]
    return [grouped[b] for b in sorted(order)]


# ============================================================
# MARKET SNAPSHOT
# ============================================================

def get_market_snapshot():
    """
    Build the complete NQ1! snapshot from iTick, in the exact
    shape the engines expect (same as the MT5 feed).

    Returns the snapshot dict, or None when no live data is
    available (no key, API error, rate limit, or a timeframe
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

    api_key = os.environ.get("ITICK_API_KEY")
    if not api_key:
        print("ITICK NOT CONFIGURED")
        print("Set ITICK_API_KEY (free token from itick.org signup).")
        print("Market-closed mode until a key is set.")
        return cached

    # 1) Latest price (also the bid; ask/spread are estimated —
    #    iTick /quote carries no bid/ask fields).
    quote = _get(
        api_key,
        "/future/quote",
        {
            "region": os.environ.get("ITICK_REGION", DEFAULT_REGION),
            "code": os.environ.get("ITICK_CODE", DEFAULT_CODE),
        },
    )
    if quote is None:
        return cached
    quote_data = quote.get("data") or {}
    try:
        latest = float(quote_data["ld"])
        quote_ms = int(quote_data["t"])
        quote_time = datetime.fromtimestamp(quote_ms / 1000, tz=timezone.utc)
    except (KeyError, TypeError, ValueError):
        print("ITICK QUOTE HAS NO USABLE PRICE")
        return cached

    # 2) Klines: 5M, 1H, Daily direct; 15M/30M from 5M, 4H from 1H.
    # iTick free host returns empty kline data (tested live
    # 2026-12-03, NQ and NQZ26, all kTypes) — so try iTick first,
    # then fall back to Yahoo NQ=F candles (~10-min delayed).
    raw = {}
    candle_source = "itick"
    itick_ok = True
    for name, (ktype, limit) in KTYPES.items():
        rows = _fetch_kline(api_key, ktype, limit)
        if not rows:
            itick_ok = False
            break
        raw[name] = _parse_kline(rows)
        if not raw[name]:
            print(f"ITICK NO USABLE CANDLES ({name})")
            itick_ok = False
            break
    if not itick_ok:
        print("ITICK KLINE EMPTY — using Yahoo NQ=F candles (~10-min delayed).")
        raw = _fetch_yahoo_all()
        if raw is None:
            return cached
        candle_source = "yahoo"

    candle_delay_minutes = None
    if raw["5M"]:
        candle_delay_minutes = round(
            (now - datetime.fromtimestamp(raw["5M"][-1]["raw_timestamp"], tz=timezone.utc)).total_seconds() / 60, 1
        )

    candles = {
        "Daily": raw["Daily"],
        "4H": _aggregate(raw["1H"], 240),
        "1H": raw["1H"],
        "M30": _aggregate(raw["5M"], 30),
        "M15": _aggregate(raw["5M"], 15),
        "5M": raw["5M"],
    }

    if candle_source == "yahoo":
        source_label = (
            f"{SOURCE_NAME} quote (real-time) + Yahoo NQ=F candles "
            f"(~{candle_delay_minutes}-min delayed)"
        )
    else:
        source_label = f"{SOURCE_NAME} (E-mini Nasdaq 100 continuous)"

    snapshot = {
        "market": MARKET,
        "symbol": SYMBOL,
        "source": source_label,
        "candle_source": candle_source,
        "candle_delay_minutes": candle_delay_minutes,
        "quote_source": "itick",
        "timestamp_utc": now.isoformat(),
        "current_price": {
            "bid": latest,
            "ask": latest + ESTIMATED_SPREAD,
            "spread": ESTIMATED_SPREAD,
            "spread_estimated": True,
            "server_time": quote_time.isoformat(),
            "utc_time": quote_time.isoformat(),
            "brisbane_time": quote_time.astimezone(BRISBANE).isoformat(),
            "raw_timestamp": int(quote_time.timestamp()),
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
            bars = snapshot[timeframe_name]
            print(
                f"{timeframe_name:>5} candles: {len(bars)} "
                f"(latest close {bars[-1]['close']} "
                f"@ {bars[-1]['brisbane_time']})"
            )
