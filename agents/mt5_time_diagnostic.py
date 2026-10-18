from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import MetaTrader5 as mt5


SYMBOL = "NAS100.a"


def connect_mt5():
    """Connect to the already-open MT5 terminal."""
    if not mt5.initialize():
        print("MT5 CONNECTION FAILED")
        print("Error:", mt5.last_error())
        return False

    print("MT5 CONNECTION SUCCESSFUL")
    return True


def timestamp_to_times(timestamp):
    """Convert an MT5 Unix timestamp into UTC and Brisbane time."""
    utc_time = datetime.fromtimestamp(timestamp, tz=timezone.utc)
    brisbane_time = utc_time.astimezone(
        ZoneInfo("Australia/Brisbane")
    )

    return utc_time, brisbane_time


def main():
    print("=" * 70)
    print("AI TRADING CITY - MT5 TIME DIAGNOSTIC")
    print("=" * 70)

    if not connect_mt5():
        return

    try:
        # ---------------------------------------------------------
        # 1. Python computer time
        # ---------------------------------------------------------
        system_utc = datetime.now(timezone.utc)

        system_brisbane = system_utc.astimezone(
            ZoneInfo("Australia/Brisbane")
        )

        print("\nPYTHON COMPUTER TIME")
        print("-" * 70)
        print("UTC:      ", system_utc.isoformat())
        print("Brisbane: ", system_brisbane.isoformat())

        # ---------------------------------------------------------
        # 2. Get MT5 tick
        # ---------------------------------------------------------
        tick = mt5.symbol_info_tick(SYMBOL)

        if tick is None:
            print("\nFAILED TO GET MT5 TICK")
            print("Error:", mt5.last_error())
            return

        print("\nMT5 CURRENT TICK")
        print("-" * 70)

        print("Symbol:   ", SYMBOL)
        print("Bid:      ", tick.bid)
        print("Ask:      ", tick.ask)

        # Raw Unix timestamp
        raw_tick_time = tick.time

        print("Raw time: ", raw_tick_time)

        # Convert timestamp
        tick_utc, tick_brisbane = timestamp_to_times(
            raw_tick_time
        )

        print("UTC:      ", tick_utc.isoformat())
        print("Brisbane: ", tick_brisbane.isoformat())

        # Difference between computer UTC and MT5 tick time
        tick_difference = system_utc - tick_utc

        print(
            "Difference from computer UTC:",
            tick_difference
        )

        # ---------------------------------------------------------
        # 3. Get current M5 candle
        # ---------------------------------------------------------
        rates = mt5.copy_rates_from_pos(
            SYMBOL,
            mt5.TIMEFRAME_M5,
            0,
            3
        )

        if rates is None or len(rates) == 0:
            print("\nFAILED TO GET M5 CANDLES")
            print("Error:", mt5.last_error())
            return

        print("\nCURRENT M5 CANDLES")
        print("-" * 70)

        # Show newest three candles
        for index, candle in enumerate(rates):

            candle_raw_time = int(candle["time"])

            candle_utc, candle_brisbane = timestamp_to_times(
                candle_raw_time
            )

            print(f"\nCandle {index}")
            print("Raw timestamp:", candle_raw_time)
            print("UTC:          ", candle_utc.isoformat())
            print("Brisbane:     ", candle_brisbane.isoformat())
            print("Open:         ", candle["open"])
            print("High:         ", candle["high"])
            print("Low:          ", candle["low"])
            print("Close:        ", candle["close"])

        # ---------------------------------------------------------
        # 4. Check which candle is current
        # ---------------------------------------------------------
        newest = rates[0]

        newest_raw_time = int(newest["time"])

        newest_utc, newest_brisbane = timestamp_to_times(
            newest_raw_time
        )

        print("\nCURRENT CANDLE SUMMARY")
        print("-" * 70)
        print("Current M5 candle UTC:      ", newest_utc)
        print("Current M5 candle Brisbane: ", newest_brisbane)
        print("Current bid:                ", tick.bid)
        print("Current ask:                ", tick.ask)

        # ---------------------------------------------------------
        # 5. Raw timestamp interpretation
        # ---------------------------------------------------------
        print("\nTIMESTAMP CHECK")
        print("-" * 70)

        print(
            "If MT5 timestamps are UTC, the chart's current candle "
            "should correspond to:"
        )

        print(
            "UTC:",
            newest_utc.strftime("%Y-%m-%d %H:%M:%S")
        )

        print(
            "Brisbane:",
            newest_brisbane.strftime("%Y-%m-%d %H:%M:%S")
        )

        print("\nCompare this directly with the MT5 chart clock.")

        print("\n" + "=" * 70)
        print("DIAGNOSTIC COMPLETE")
        print("=" * 70)

    finally:
        mt5.shutdown()


if __name__ == "__main__":
    main()