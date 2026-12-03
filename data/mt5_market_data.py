from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

try:
    # MetaTrader5 is Windows-only. On machines without it
    # (e.g. Linux), importing this module must still work so
    # the simulated path and the dashboard's market-closed mode
    # can run; live data simply stays unavailable.
    import MetaTrader5 as mt5
except ImportError:  # pragma: no cover - non-Windows
    mt5 = None


# ============================================================
# AI TRADING CITY
# LIVE MT5 MARKET DATA
# V4 - TOP-DOWN TIMEFRAME DATA
#
# DAILY = HISTORICAL LEVELS / CONTEXT ONLY
# 4H + 1H + 5M = EXISTING TRADE GATE TIMEFRAMES
# M30 + M15 = REACTION / STRUCTURE CONTEXT
# ============================================================

MARKET = "NAS100"
SYMBOL = "NAS100.a"
SOURCE = "Pepperstone MT5"


# ============================================================
# HISTORICAL DATA DEPTH
# ============================================================

CANDLE_COUNTS = {
    "Daily": 300,
    "4H": 300,
    "1H": 500,
    "M30": 200,
    "M15": 200,
    "5M": 100,
}


TIMEFRAMES = (
    {
        "Daily": mt5.TIMEFRAME_D1,
        "4H": mt5.TIMEFRAME_H4,
        "1H": mt5.TIMEFRAME_H1,
        "M30": mt5.TIMEFRAME_M30,
        "M15": mt5.TIMEFRAME_M15,
        "5M": mt5.TIMEFRAME_M5,
    }
    if mt5 is not None
    else {}
)


# ============================================================
# MT5 CONNECTION
# ============================================================

def connect_mt5():
    """Connect to the currently open MT5 terminal."""

    if mt5 is None:
        print("MT5 NOT AVAILABLE")
        print("MetaTrader5 is Windows-only and is not installed here.")
        print("Live data is unavailable; use the simulated path instead.")
        return False

    if not mt5.initialize():
        print("MT5 CONNECTION FAILED")
        print("Error:", mt5.last_error())
        return False

    return True


# ============================================================
# SYMBOL PREPARATION
# ============================================================

def prepare_symbol():
    """Make sure the NAS100 symbol is available to Python."""

    symbol_info = mt5.symbol_info(SYMBOL)

    if symbol_info is None:
        print(f"SYMBOL NOT FOUND: {SYMBOL}")
        print("Error:", mt5.last_error())
        return False

    if not symbol_info.visible:

        if not mt5.symbol_select(SYMBOL, True):
            print(f"FAILED TO SELECT SYMBOL: {SYMBOL}")
            print("Error:", mt5.last_error())
            return False

    return True


# ============================================================
# TIME NORMALIZATION
# ============================================================

def get_server_offset():
    """
    Determine the MT5 server's current offset from UTC.

    Pepperstone's MT5 timestamps are being returned by the
    Python API using the broker/server clock.
    """

    tick = mt5.symbol_info_tick(SYMBOL)

    if tick is None:
        print("WARNING: Could not determine MT5 server offset.")
        print("Using UTC as fallback.")
        return timedelta(0)

    system_utc = datetime.now(timezone.utc)

    server_timestamp = int(tick.time)

    server_time_as_utc = datetime.fromtimestamp(
        server_timestamp,
        tz=timezone.utc,
    )

    difference = system_utc - server_time_as_utc

    offset_hours = round(
        difference.total_seconds() / 3600
    )

    if offset_hours < -12 or offset_hours > 14:
        print(
            "WARNING: MT5 server time offset looks invalid:",
            offset_hours,
        )

        return timedelta(0)

    return timedelta(hours=-offset_hours)


def normalize_mt5_timestamp(timestamp):
    """
    Convert an MT5 server timestamp into:

        - raw server time
        - UTC
        - Brisbane time
    """

    server_offset = get_server_offset()

    raw_server_time = datetime.fromtimestamp(
        timestamp,
        tz=timezone.utc,
    )

    utc_time = raw_server_time - server_offset

    brisbane_time = utc_time.astimezone(
        ZoneInfo("Australia/Brisbane")
    )

    return {
        "server": raw_server_time,
        "utc": utc_time,
        "brisbane": brisbane_time,
    }


# ============================================================
# CURRENT PRICE
# ============================================================

def get_current_price():
    """Return the current NAS100 bid/ask information."""

    tick = mt5.symbol_info_tick(SYMBOL)

    if tick is None:
        print("FAILED TO GET CURRENT PRICE")
        print("Error:", mt5.last_error())
        return None

    times = normalize_mt5_timestamp(
        int(tick.time)
    )

    return {
        "bid": float(tick.bid),
        "ask": float(tick.ask),
        "spread": float(tick.ask - tick.bid),
        "server_time": times["server"].isoformat(),
        "utc_time": times["utc"].isoformat(),
        "brisbane_time": times["brisbane"].isoformat(),
        "raw_timestamp": int(tick.time),
    }


# ============================================================
# CANDLE DATA
# ============================================================

def get_candles(timeframe, count):
    """
    Retrieve candles from MT5.

    copy_rates_from_pos() returns bars ordered from older
    to newer in the Python array.

    Therefore:

        rates[0]  = oldest returned candle
        rates[-1] = newest/current candle
    """

    rates = mt5.copy_rates_from_pos(
        SYMBOL,
        timeframe,
        0,
        count,
    )

    if rates is None or len(rates) == 0:

        print(
            f"FAILED TO GET CANDLES FOR {timeframe}"
        )

        print(
            "Error:",
            mt5.last_error()
        )

        return []

    candles = []

    for rate in rates:

        raw_timestamp = int(
            rate["time"]
        )

        times = normalize_mt5_timestamp(
            raw_timestamp
        )

        candle = {

            "time": times["utc"].isoformat(),

            "server_time":
                times["server"].isoformat(),

            "utc_time":
                times["utc"].isoformat(),

            "brisbane_time":
                times["brisbane"].isoformat(),

            "open":
                float(rate["open"]),

            "high":
                float(rate["high"]),

            "low":
                float(rate["low"]),

            "close":
                float(rate["close"]),

            "tick_volume":
                int(rate["tick_volume"]),

            "spread":
                int(rate["spread"]),

            "real_volume":
                int(rate["real_volume"]),

            "raw_timestamp":
                raw_timestamp,
        }

        candles.append(
            candle
        )

    return candles


# ============================================================
# MARKET SNAPSHOT
# ============================================================

def get_market_snapshot():
    """
    Build the complete live market snapshot used by
    The Cathedral.

    TIMEFRAME PURPOSES
    ------------------

    Daily:
        Historical levels and long-term context ONLY.

    4H:
        Major structure and trade-gate trend.

    1H:
        Refined structure and trade-gate trend.

    M30:
        Developing reaction / structure context.

    M15:
        Developing reaction / structure context.

    5M:
        Entry confirmation and trade-gate trend.

    IMPORTANT:

        Daily, M30 and M15 do NOT grant trade permission.

        The existing hard trend gate remains:

            4H + 1H + 5M
    """

    if not connect_mt5():
        return None

    try:

        if not prepare_symbol():
            return None

        current_price = get_current_price()

        if current_price is None:
            return None

        candles = {}

        for timeframe_name, timeframe_value in TIMEFRAMES.items():

            candles[timeframe_name] = get_candles(
                timeframe_value,
                CANDLE_COUNTS[timeframe_name],
            )

        # Make sure every timeframe returned data.

        for timeframe_name in TIMEFRAMES:

            if not candles[timeframe_name]:

                print(
                    f"NO DATA AVAILABLE FOR {timeframe_name}"
                )

                return None

        snapshot = {

            "market":
                MARKET,

            "symbol":
                SYMBOL,

            "source":
                SOURCE,

            "timestamp_utc":
                datetime.now(
                    timezone.utc
                ).isoformat(),

            "current_price":
                current_price,

            # ------------------------------------------------
            # TOP-DOWN TIMEFRAME DATA
            # ------------------------------------------------

            "Daily":
                candles["Daily"],

            "4H":
                candles["4H"],

            "1H":
                candles["1H"],

            "M30":
                candles["M30"],

            "M15":
                candles["M15"],

            # City condition timeframe alias (Andy 2026-12-03:
            # 15M replaces 5M as a required condition).
            "15M":
                candles["M15"],

            "5M":
                candles["5M"],
        }

        return snapshot

    finally:

        mt5.shutdown()


# ============================================================
# DISPLAY
# ============================================================

def print_snapshot(snapshot):
    """Print a readable live market snapshot."""

    if snapshot is None:

        print(
            "NO MARKET SNAPSHOT AVAILABLE"
        )

        return

    print(
        "=" * 72
    )

    print(
        "AI TRADING CITY - LIVE MT5 MARKET DATA V4"
    )

    print(
        "TOP-DOWN TIMEFRAME DATA"
    )

    print(
        "=" * 72
    )

    print()

    print("MARKET")
    print("-" * 72)

    print(
        "Market: ",
        snapshot["market"]
    )

    print(
        "Symbol: ",
        snapshot["symbol"]
    )

    print(
        "Source: ",
        snapshot["source"]
    )

    print()

    print(
        "TIMEFRAME PURPOSE"
    )

    print("-" * 72)

    print(
        "Daily:   HISTORICAL LEVELS / CONTEXT ONLY"
    )

    print(
        "4H:      STRUCTURE + TRADE GATE"
    )

    print(
        "1H:      STRUCTURE + TRADE GATE"
    )

    print(
        "M30:     REACTION / STRUCTURE CONTEXT"
    )

    print(
        "M15:     REACTION / STRUCTURE CONTEXT"
    )

    print(
        "5M:      ENTRY CONFIRMATION + TRADE GATE"
    )

    print()

    print(
        "SYSTEM TIME"
    )

    print("-" * 72)

    print(
        "UTC:",
        snapshot["timestamp_utc"]
    )

    print()

    print(
        "CURRENT PRICE"
    )

    print("-" * 72)

    price = snapshot["current_price"]

    print(
        "Bid:    ",
        price["bid"]
    )

    print(
        "Ask:    ",
        price["ask"]
    )

    print(
        "Spread: ",
        price["spread"]
    )

    print()

    print(
        "CURRENT TICK TIME"
    )

    print("-" * 72)

    print(
        "MT5 Server:",
        price["server_time"]
    )

    print(
        "UTC:       ",
        price["utc_time"]
    )

    print(
        "Brisbane:  ",
        price["brisbane_time"]
    )

    print()

    print(
        "HISTORICAL DATA DEPTH"
    )

    print("-" * 72)

    for timeframe_name in [
        "Daily",
        "4H",
        "1H",
        "M30",
        "M15",
        "5M",
    ]:

        loaded = len(
            snapshot[timeframe_name]
        )

        target = CANDLE_COUNTS[
            timeframe_name
        ]

        print(
            f"{timeframe_name:>5} candles loaded: "
            f"{loaded} / {target}"
        )

    print()

    print(
        "LATEST CANDLES"
    )

    print("-" * 72)

    for timeframe_name in [
        "Daily",
        "4H",
        "1H",
        "M30",
        "M15",
        "5M",
    ]:

        candles = snapshot[
            timeframe_name
        ]

        latest = candles[-1]

        print()

        print(
            f"{timeframe_name} CURRENT CANDLE"
        )

        print(
            "Brisbane:",
            latest["brisbane_time"]
        )

        print(
            "Open:    ",
            latest["open"]
        )

        print(
            "High:    ",
            latest["high"]
        )

        print(
            "Low:     ",
            latest["low"]
        )

        print(
            "Close:   ",
            latest["close"]
        )

    print()

    print(
        "=" * 72
    )

    print(
        "MARKET DATA V4 COMPLETE"
    )

    print(
        "=" * 72
    )


# ============================================================
# STANDALONE TEST
# ============================================================

if __name__ == "__main__":

    snapshot = get_market_snapshot()

    print_snapshot(snapshot)