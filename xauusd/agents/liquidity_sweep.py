# XAU/USD AI Trading System
# Liquidity Sweep Detector V1
#
# Simulation only.
# Detects potential bullish and bearish liquidity sweeps.

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_FOLDER = PROJECT_ROOT / "data"

sys.path.insert(0, str(DATA_FOLDER))

from market_data import get_market_snapshot


# ============================================================
# LIQUIDITY SWEEP DETECTION
# ============================================================

def detect_liquidity_sweeps(candles):
    """
    Detect potential liquidity sweeps.

    Bullish sweep:
        - Price trades below a previous low
        - Price then closes back above that previous low

    Bearish sweep:
        - Price trades above a previous high
        - Price then closes back below that previous high

    This is a first-pass detector.
    """

    sweeps = []

    for i in range(1, len(candles)):

        current = candles[i]

        previous_candle = candles[i - 1]

        previous_high = previous_candle["high"]
        previous_low = previous_candle["low"]

        current_high = current["high"]
        current_low = current["low"]
        current_close = current["close"]

        # ----------------------------------------------------
        # BULLISH LIQUIDITY SWEEP
        # ----------------------------------------------------

        if (
            current_low < previous_low
            and current_close > previous_low
        ):

            sweeps.append({
                "type": "BULLISH_SWEEP",
                "candle": i + 1,
                "swept_level": previous_low,
                "sweep_price": current_low,
                "close": current_close
            })

        # ----------------------------------------------------
        # BEARISH LIQUIDITY SWEEP
        # ----------------------------------------------------

        elif (
            current_high > previous_high
            and current_close < previous_high
        ):

            sweeps.append({
                "type": "BEARISH_SWEEP",
                "candle": i + 1,
                "swept_level": previous_high,
                "sweep_price": current_high,
                "close": current_close
            })

    return sweeps


# ============================================================
# SWEEP STRENGTH
# ============================================================

def evaluate_sweep_strength(sweep, candles):

    candle_index = sweep["candle"] - 1

    candle = candles[candle_index]

    candle_range = candle["high"] - candle["low"]

    if candle_range <= 0:
        return "WEAK"

    if sweep["type"] == "BULLISH_SWEEP":

        rejection_distance = (
            candle["close"] - candle["low"]
        )

    else:

        rejection_distance = (
            candle["high"] - candle["close"]
        )

    rejection_ratio = rejection_distance / candle_range

    if rejection_ratio >= 0.60:
        return "STRONG"

    if rejection_ratio >= 0.40:
        return "MODERATE"

    return "WEAK"


# ============================================================
# FULL ANALYSIS
# ============================================================

def analyze_liquidity(candles):

    sweeps = detect_liquidity_sweeps(candles)

    results = []

    for sweep in sweeps:

        strength = evaluate_sweep_strength(
            sweep,
            candles
        )

        result = sweep.copy()

        result["strength"] = strength

        results.append(result)

    return results


# ============================================================
# PRINT REPORT
# ============================================================

def print_report(results):

    print("==========================================")
    print("      XAU/USD LIQUIDITY SWEEP V1")
    print("==========================================")

    if not results:

        print("No liquidity sweeps detected.")

    else:

        for sweep in results:

            print("\n=== LIQUIDITY SWEEP ===")

            print(
                f"Type: {sweep['type']}"
            )

            print(
                f"Candle: {sweep['candle']}"
            )

            print(
                f"Swept Level: {sweep['swept_level']}"
            )

            print(
                f"Sweep Price: {sweep['sweep_price']}"
            )

            print(
                f"Close: {sweep['close']}"
            )

            print(
                f"Strength: {sweep['strength']}"
            )

    print("\n==========================================")


# ============================================================
# TEST
# ============================================================

if __name__ == "__main__":

    snapshot = get_market_snapshot()

    candles = snapshot["15M"]

    results = analyze_liquidity(candles)

    print_report(results)