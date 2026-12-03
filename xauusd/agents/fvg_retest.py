# XAU/USD AI Trading System
# FVG Retest Detector V1
#
# Simulation only.
# Detects whether price has returned to an identified FVG.
#
# Does NOT place trades.


import sys
from pathlib import Path


# ============================================================
# PATHS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent
AGENTS_FOLDER = PROJECT_ROOT / "agents"
DATA_FOLDER = PROJECT_ROOT / "data"

sys.path.insert(0, str(AGENTS_FOLDER))
sys.path.insert(0, str(DATA_FOLDER))


# ============================================================
# IMPORTS
# ============================================================

from market_data import get_market_snapshot
from fvg_detector import analyze_fvgs


# ============================================================
# FVG RETEST DETECTOR
# ============================================================

def detect_fvg_retest(fvg, candles):

    lower_bound = fvg["lower_bound"]
    upper_bound = fvg["upper_bound"]

    fvg_candle = fvg["candle"]

    retests = []

    # Start looking after the candle that created the FVG.
    for i in range(fvg_candle, len(candles)):

        candle = candles[i]

        candle_high = candle["high"]
        candle_low = candle["low"]
        candle_close = candle["close"]

        # ----------------------------------------------------
        # BULLISH FVG RETEST
        # ----------------------------------------------------

        if fvg["type"] == "BULLISH_FVG":

            # Price enters or touches the FVG.
            touched_fvg = (
                candle_low <= upper_bound
                and candle_high >= lower_bound
            )

            if touched_fvg:

                # Price closes back above the FVG.
                bullish_rejection = (
                    candle_close > upper_bound
                )

                retests.append({
                    "candle": i + 1,
                    "type": "BULLISH_FVG_RETEST",
                    "fvg_lower": lower_bound,
                    "fvg_upper": upper_bound,
                    "candle_low": candle_low,
                    "candle_high": candle_high,
                    "close": candle_close,
                    "rejection": bullish_rejection
                })

        # ----------------------------------------------------
        # BEARISH FVG RETEST
        # ----------------------------------------------------

        elif fvg["type"] == "BEARISH_FVG":

            touched_fvg = (
                candle_high >= lower_bound
                and candle_low <= upper_bound
            )

            if touched_fvg:

                bearish_rejection = (
                    candle_close < lower_bound
                )

                retests.append({
                    "candle": i + 1,
                    "type": "BEARISH_FVG_RETEST",
                    "fvg_lower": lower_bound,
                    "fvg_upper": upper_bound,
                    "candle_low": candle_low,
                    "candle_high": candle_high,
                    "close": candle_close,
                    "rejection": bearish_rejection
                })

    return retests


# ============================================================
# ANALYZE ALL FVG RETESTS
# ============================================================

def analyze_fvg_retests(candles):

    fvgs = analyze_fvgs(candles)

    results = []

    for fvg in fvgs:

        retests = detect_fvg_retest(
            fvg,
            candles
        )

        for retest in retests:

            result = retest.copy()

            result["fvg_strength"] = (
                fvg["strength"]
            )

            results.append(result)

    return results


# ============================================================
# PRINT REPORT
# ============================================================

def print_report(results, candles):

    print("==========================================")
    print("        XAU/USD FVG RETEST V1")
    print("==========================================")

    if not results:

        print("No FVG retests detected.")

    else:

        for retest in results:

            print("\n=== FVG RETEST ===")

            print(
                f"Type: "
                f"{retest['type']}"
            )

            print(
                f"Candle: "
                f"{retest['candle']}"
            )

            print(
                f"FVG Range: "
                f"{retest['fvg_lower']} - "
                f"{retest['fvg_upper']}"
            )

            print(
                f"Candle Low: "
                f"{retest['candle_low']}"
            )

            print(
                f"Candle High: "
                f"{retest['candle_high']}"
            )

            print(
                f"Close: "
                f"{retest['close']}"
            )

            print(
                f"FVG Strength: "
                f"{retest['fvg_strength']}"
            )

            print(
                f"Rejection Confirmed: "
                f"{retest['rejection']}"
            )

    print("\n==========================================")


# ============================================================
# TEST
# ============================================================

if __name__ == "__main__":

    snapshot = get_market_snapshot()

    candles = snapshot["15M"]

    results = analyze_fvg_retests(candles)

    print_report(results, candles)