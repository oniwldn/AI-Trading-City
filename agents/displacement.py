# NQ AI Trading System
# Displacement Detector V1
#
# Simulation only.
# Detects strong bullish and bearish price displacement.

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_FOLDER = PROJECT_ROOT / "data"

sys.path.insert(0, str(DATA_FOLDER))

from market_data import get_market_snapshot


# ============================================================
# DISPLACEMENT DETECTION
# ============================================================

def detect_displacement(candles, lookback=3, body_ratio_min=0.60, body_expansion_min=1.50):
    """
    Detect strong directional candles.

    A candle qualifies as displacement when:

    1. Its body is relatively large compared with recent candles.
    2. The body represents a strong portion of the total range.
    3. The candle closes strongly in its direction.

    This is a first-pass model and will be refined later.
    """

    displacement = []

    for i in range(1, len(candles)):

        current = candles[i]

        current_open = current["open"]
        current_close = current["close"]
        current_high = current["high"]
        current_low = current["low"]

        current_range = current_high - current_low
        current_body = abs(current_close - current_open)

        if current_range <= 0:
            continue

        body_ratio = current_body / current_range

        # ----------------------------------------------------
        # RECENT AVERAGE BODY
        # ----------------------------------------------------

        start_index = max(0, i - lookback)

        previous_candles = candles[start_index:i]

        if not previous_candles:
            continue

        previous_bodies = []

        for candle in previous_candles:

            body = abs(
                candle["close"] - candle["open"]
            )

            previous_bodies.append(body)

        average_body = (
            sum(previous_bodies)
            / len(previous_bodies)
        )

        if average_body <= 0:
            continue

        body_expansion = current_body / average_body

        # ----------------------------------------------------
        # STRENGTH CONDITIONS
        # ----------------------------------------------------

        strong_body = body_ratio >= body_ratio_min
        expanded_body = body_expansion >= body_expansion_min

        # ----------------------------------------------------
        # BULLISH DISPLACEMENT
        # ----------------------------------------------------

        if (
            current_close > current_open
            and strong_body
            and expanded_body
        ):

            displacement.append({
                "type": "BULLISH_DISPLACEMENT",
                "candle": i + 1,
                "open": current_open,
                "close": current_close,
                "high": current_high,
                "low": current_low,
                "body": current_body,
                "range": current_range,
                "body_ratio": body_ratio,
                "body_expansion": body_expansion
            })

        # ----------------------------------------------------
        # BEARISH DISPLACEMENT
        # ----------------------------------------------------

        elif (
            current_close < current_open
            and strong_body
            and expanded_body
        ):

            displacement.append({
                "type": "BEARISH_DISPLACEMENT",
                "candle": i + 1,
                "open": current_open,
                "close": current_close,
                "high": current_high,
                "low": current_low,
                "body": current_body,
                "range": current_range,
                "body_ratio": body_ratio,
                "body_expansion": body_expansion
            })

    return displacement


# ============================================================
# STRENGTH CLASSIFICATION
# ============================================================

def classify_displacement(displacement):

    body_ratio = displacement["body_ratio"]
    body_expansion = displacement["body_expansion"]

    if (
        body_ratio >= 0.75
        and body_expansion >= 2.00
    ):
        return "VERY_STRONG"

    if (
        body_ratio >= 0.65
        and body_expansion >= 1.75
    ):
        return "STRONG"

    return "MODERATE"


# ============================================================
# FULL ANALYSIS
# ============================================================

def analyze_displacement(candles):

    raw_displacement = detect_displacement(candles)

    results = []

    for move in raw_displacement:

        result = move.copy()

        result["strength"] = classify_displacement(
            move
        )

        results.append(result)

    return results


# ============================================================
# PRINT REPORT
# ============================================================

def print_report(results):

    print("==========================================")
    print("      NAS100 DISPLACEMENT V1")
    print("==========================================")

    if not results:

        print("No displacement detected.")

    else:

        for move in results:

            print("\n=== DISPLACEMENT ===")

            print(
                f"Type: {move['type']}"
            )

            print(
                f"Candle: {move['candle']}"
            )

            print(
                f"Open: {move['open']}"
            )

            print(
                f"Close: {move['close']}"
            )

            print(
                f"High: {move['high']}"
            )

            print(
                f"Low: {move['low']}"
            )

            print(
                f"Body: {move['body']:.2f}"
            )

            print(
                f"Range: {move['range']:.2f}"
            )

            print(
                f"Body Ratio: {move['body_ratio']:.2%}"
            )

            print(
                f"Body Expansion: "
                f"{move['body_expansion']:.2f}x"
            )

            print(
                f"Strength: {move['strength']}"
            )

    print("\n==========================================")


# ============================================================
# TEST
# ============================================================

if __name__ == "__main__":

    snapshot = get_market_snapshot()

    candles = snapshot["15M"]

    results = analyze_displacement(candles)

    print_report(results)