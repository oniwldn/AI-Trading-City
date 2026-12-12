"""Paged OANDA history fetcher + candle cache for the backtest.

Fetches bid/ask candles (price=BA, same parameters as the live
feed in data/oanda_us100.py / data/oanda_xauusd.py, so candle
boundaries match live exactly) through the custom.oanda helper,
which holds the credential — no token ever appears here.

OANDA caps one request at 5,000 candles, so history is paged in
from/to windows sized to stay under the cap, then cached as JSON
outside the public repo (default cache dir is passed in; the
runner points it at the goal's hidden_files/backtest-cache).
Reruns read the cache and never re-fetch unless --force.

Usage:
    python -m backtest.fetch_history --cache-dir <dir> [--force]
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BRISBANE = ZoneInfo("Australia/Brisbane")

INSTRUMENTS = ("NAS100_USD", "XAU_USD")

# City timeframe name -> (OANDA granularity, live snapshot depth).
TIMEFRAMES = {
    "Daily": ("D", 300),
    "4H": ("H4", 300),
    "1H": ("H1", 500),
    "M30": ("M30", 200),
    "M15": ("M15", 300),
    "5M": ("M5", 200),
}

GRANULARITY_MINUTES = {
    "D": 24 * 60,
    "H4": 4 * 60,
    "H1": 60,
    "M30": 30,
    "M15": 15,
    "M5": 5,
}

# Fetch windows.  The backtest window is 15 Dec 2025 - 11 Dec 2026;
# history before it is warmup so the first evaluation already has
# the full live snapshot depths (Daily 300 reaches back ~14
# months; 4H 300 ~50 days; intraday depths a few weeks).
FETCH_FROM = {
    "D": datetime(2024, 9, 1, tzinfo=timezone.utc),
    "H4": datetime(2025, 8, 1, tzinfo=timezone.utc),
    "H1": datetime(2025, 8, 1, tzinfo=timezone.utc),
    "M30": datetime(2025, 8, 1, tzinfo=timezone.utc),
    "M15": datetime(2025, 8, 1, tzinfo=timezone.utc),
    "M5": datetime(2025, 8, 1, tzinfo=timezone.utc),
}
FETCH_TO = datetime(2026, 12, 12, tzinfo=timezone.utc)

# Page sizes in days, each comfortably under 5,000 candles
# (markets trade ~23h/day, 5 days/week).
PAGE_DAYS = {"D": 900, "H4": 400, "H1": 144, "M30": 72, "M15": 36, "M5": 12}

DEFAULT_HELPER = "~/workspace/custom-connectors/custom.oanda/bin/oanda.py"


def parse_oanda_time(raw):
    """OANDA RFC3339 (nanoseconds) -> aware UTC datetime."""
    text = str(raw).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    if "." in text:
        head, tail = text.split(".", 1)
        frac, *offset = tail.split("+", 1)
        text = head + "." + (frac + "000000")[:6]
        if offset:
            text += "+" + offset[0]
    return datetime.fromisoformat(text).astimezone(timezone.utc)


def _helper_path():
    return os.path.expanduser(
        os.environ.get("OANDA_HELPER", DEFAULT_HELPER)
    )


def _fetch_page(instrument, granularity, start, end):
    """One helper call; retry once on transient failure (504s)."""
    cmd = [
        sys.executable,
        _helper_path(),
        "candles",
        "--instrument", instrument,
        "--granularity", granularity,
        "--price", "BA",
        "--from", start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "--to", end.strftime("%Y-%m-%dT%H:%M:%SZ"),
    ]
    last_error = None
    for attempt in (1, 2):
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode == 0:
            try:
                payload = json.loads(proc.stdout)
                return payload.get("candles") or []
            except ValueError as exc:
                last_error = f"bad JSON: {exc}"
        else:
            last_error = (
                f"rc={proc.returncode} {proc.stderr.strip()[:200]}"
            )
        if attempt == 1:
            time.sleep(5)
    raise RuntimeError(
        f"fetch failed {instrument} {granularity} "
        f"{start.date()}..{end.date()}: {last_error}"
    )


def cache_path(cache_dir, instrument, granularity):
    return Path(cache_dir) / f"{instrument}_{granularity}.json"


def fetch_series(cache_dir, instrument, granularity, force=False):
    """Fetch (or load cached) raw candles for one series."""
    path = cache_path(cache_dir, instrument, granularity)
    if path.exists() and not force:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data["candles"]

    start = FETCH_FROM[granularity]
    page = timedelta(days=PAGE_DAYS[granularity])
    by_time = {}
    cursor = start
    pages = 0
    while cursor < FETCH_TO:
        end = min(cursor + page, FETCH_TO)
        for candle in _fetch_page(instrument, granularity, cursor, end):
            by_time[candle["time"]] = candle
        pages += 1
        cursor = end
        time.sleep(0.2)  # stay well under practice rate limits

    candles = [by_time[key] for key in sorted(by_time)]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "instrument": instrument,
                "granularity": granularity,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "from": start.isoformat(),
                "to": FETCH_TO.isoformat(),
                "pages": pages,
                "candles": candles,
            }
        ),
        encoding="utf-8",
    )
    return candles


def load_series(cache_dir, instrument, granularity):
    path = cache_path(cache_dir, instrument, granularity)
    if not path.exists():
        raise FileNotFoundError(
            f"missing cache {path} — run backtest.fetch_history first"
        )
    return json.loads(path.read_text(encoding="utf-8"))["candles"]


def normalise_candle(raw):
    """Raw OANDA BA candle -> city candle dict + bid/ask OHLC.

    Mid OHLC matches data/oanda_us100._parse_candle exactly, so
    engines see the same series live and in replay.  Bid/ask OHLC
    is kept alongside for honest fill modelling.
    """
    utc_time = parse_oanda_time(raw["time"])
    bid, ask = raw["bid"], raw["ask"]

    def mid(key):
        return (float(bid[key]) + float(ask[key])) / 2.0

    volume = raw.get("volume") or 0
    return {
        "time": utc_time.isoformat(),
        "server_time": utc_time.isoformat(),
        "utc_time": utc_time.isoformat(),
        "brisbane_time": utc_time.astimezone(BRISBANE).isoformat(),
        "open": mid("o"),
        "high": mid("h"),
        "low": mid("l"),
        "close": mid("c"),
        "bid_open": float(bid["o"]),
        "bid_high": float(bid["h"]),
        "bid_low": float(bid["l"]),
        "bid_close": float(bid["c"]),
        "ask_open": float(ask["o"]),
        "ask_high": float(ask["h"]),
        "ask_low": float(ask["l"]),
        "ask_close": float(ask["c"]),
        "tick_volume": int(volume),
        "spread": 0,
        "real_volume": int(volume),
        "raw_timestamp": int(utc_time.timestamp()),
        "complete": bool(raw.get("complete", True)),
        "_start_dt": utc_time,
    }


def load_tower(cache_dir, instrument):
    """{timeframe_name: [normalised candles oldest first]}."""
    tower = {}
    for timeframe, (granularity, _depth) in TIMEFRAMES.items():
        raw = load_series(cache_dir, instrument, granularity)
        candles = [normalise_candle(c) for c in raw]
        candles.sort(key=lambda c: c["_start_dt"])
        tower[timeframe] = candles
    return tower


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache-dir", required=True)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    for instrument in INSTRUMENTS:
        for timeframe, (granularity, _depth) in TIMEFRAMES.items():
            candles = fetch_series(
                args.cache_dir, instrument, granularity,
                force=args.force,
            )
            spreads = [
                float(c["ask"]["c"]) - float(c["bid"]["c"])
                for c in candles
                if c.get("complete")
            ]
            print(
                f"{instrument} {granularity}: {len(candles)} candles "
                f"{candles[0]['time'][:10]} .. {candles[-1]['time'][:10]} "
                f"median close spread "
                f"{statistics.median(spreads):.3f}"
            )


if __name__ == "__main__":
    main()
