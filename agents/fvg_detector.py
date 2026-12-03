# NQ AI Trading System
# FVG Detector V1
#
# Simulation only.
# Detects bullish and bearish Fair Value Gaps.
#
# Does NOT place trades.


import sys
from pathlib import Path


# ============================================================
# PATHS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_FOLDER = PROJECT_ROOT / "data"

sys.path.insert(0, str(DATA_FOLDER))


# ============================================================
# IMPORT
# ============================================================

from market_data import get_market_snapshot


# ============================================================
# FVG STRENGTH THRESHOLDS (price points)
# ============================================================
# Nasdaq defaults: 50 / 20 (original NAS100 scale at ~24,800).
# Gold tower: 7.4 / 3.0 (same relative size at ~$3,666).
# The combined app sets these per tower before running the engines.

FVG_STRONG_MIN = 50
FVG_MEDIUM_MIN = 20


# ============================================================
# FVG DETECTOR
# ============================================================

def detect_fvgs(candles):

    fvgs = []

    # We need three candles:
    #
    # Candle 1
    # Candle 2
    # Candle 3
    #
    # The gap between Candle 1 and Candle 3
    # creates the potential FVG.

    for i in range(2, len(candles)):

        candle_1 = candles[i - 2]
        candle_2 = candles[i - 1]
        candle_3 = candles[i]

        # ----------------------------------------------------
        # BULLISH FVG
        # ----------------------------------------------------
        #
        # Candle 3 LOW is above Candle 1 HIGH.
        #
        # Example:
        #
        # Candle 1 high = 24700
        # Candle 3 low  = 24720
        #
        # FVG = 24700 - 24720

        if candle_3["low"] > candle_1["high"]:

            fvgs.append({
                "type": "BULLISH_FVG",
                "candle": i + 1,
                "lower_bound": candle_1["high"],
                "upper_bound": candle_3["low"],
                "size": candle_3["low"] - candle_1["high"]
            })

        # ----------------------------------------------------
        # BEARISH FVG
        # ----------------------------------------------------
        #
        # Candle 3 HIGH is below Candle 1 LOW.

        elif candle_3["high"] < candle_1["low"]:

            fvgs.append({
                "type": "BEARISH_FVG",
                "candle": i + 1,
                "lower_bound": candle_3["high"],
                "upper_bound": candle_1["low"],
                "size": candle_1["low"] - candle_3["high"]
            })

    return fvgs


# ============================================================
# FVG STRENGTH
# ============================================================

def evaluate_fvg_strength(fvg):

    size = fvg["size"]

    # Scale thresholds (points): original NAS100 50 / 20, correct at
    # ~24,800. Gold uses 7.4 / 3.0 (same relative size at ~$3,666).
    # The combined app sets these per tower before running the engines.
    if size >= FVG_STRONG_MIN:
        return "STRONG"

    if size >= FVG_MEDIUM_MIN:
        return "MODERATE"

    return "SMALL"


# ============================================================
# ANALYZE FVGs
# ============================================================

def analyze_fvgs(candles):

    fvgs = detect_fvgs(candles)

    results = []

    for fvg in fvgs:

        result = fvg.copy()

        result["strength"] = evaluate_fvg_strength(fvg)

        results.append(result)

    return results


# ============================================================
# PRINT REPORT
# ============================================================

def print_report(results):

    print("==========================================")
    print("          NQ1! FVG DETECTOR V1")
    print("==========================================")

    if not results:

        print("No Fair Value Gaps detected.")

    else:

        for fvg in results:

            print("\n=== FAIR VALUE GAP ===")

            print(
                f"Type: "
                f"{fvg['type']}"
            )

            print(
                f"Candle: "
                f"{fvg['candle']}"
            )

            print(
                f"Lower Bound: "
                f"{fvg['lower_bound']}"
            )

            print(
                f"Upper Bound: "
                f"{fvg['upper_bound']}"
            )

            print(
                f"Size: "
                f"{fvg['size']}"
            )

            print(
                f"Strength: "
                f"{fvg['strength']}"
            )

    print("\n==========================================")


# ============================================================
# TEST
# ============================================================

if __name__ == "__main__":

    snapshot = get_market_snapshot()

    candles = snapshot["15M"]

    results = analyze_fvgs(candles)

    print_report(results)