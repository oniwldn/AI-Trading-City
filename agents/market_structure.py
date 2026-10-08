# NQ AI Trading System
# Market Structure Engine V5
#
# Simulation only.
# Detects confirmed structure, developing structure,
# BOS and directional bias.

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_FOLDER = PROJECT_ROOT / "data"

sys.path.insert(0, str(DATA_FOLDER))

from market_data import get_market_snapshot


# ============================================================
# SWING DETECTION
# ============================================================

def find_swing_highs(candles):
    swing_highs = []

    for i in range(1, len(candles) - 1):

        previous_high = candles[i - 1]["high"]
        current_high = candles[i]["high"]
        next_high = candles[i + 1]["high"]

        if (
            current_high >= previous_high
            and current_high >= next_high
        ):
            swing_highs.append({
                "index": i,
                "candle": i + 1,
                "price": current_high
            })

    return swing_highs


def find_swing_lows(candles):
    swing_lows = []

    for i in range(1, len(candles) - 1):

        previous_low = candles[i - 1]["low"]
        current_low = candles[i]["low"]
        next_low = candles[i + 1]["low"]

        if (
            current_low <= previous_low
            and current_low <= next_low
        ):
            swing_lows.append({
                "index": i,
                "candle": i + 1,
                "price": current_low
            })

    return swing_lows


# ============================================================
# STRUCTURE CLASSIFICATION
# ============================================================

def classify_high_structure(swing_highs):

    if len(swing_highs) < 2:
        return "INSUFFICIENT_DATA"

    previous = swing_highs[-2]["price"]
    latest = swing_highs[-1]["price"]

    if latest > previous:
        return "HIGHER_HIGH"

    if latest < previous:
        return "LOWER_HIGH"

    return "EQUAL_HIGH"


def classify_low_structure(swing_lows):

    if len(swing_lows) < 2:
        return "INSUFFICIENT_DATA"

    previous = swing_lows[-2]["price"]
    latest = swing_lows[-1]["price"]

    if latest > previous:
        return "HIGHER_LOW"

    if latest < previous:
        return "LOWER_LOW"

    return "EQUAL_LOW"


# ============================================================
# DEVELOPING STRUCTURE
# ============================================================

def detect_developing_structure(
    candles,
    swing_highs,
    swing_lows
):

    current_price = candles[-1]["close"]

    developing_high = None
    developing_low = None

    # --------------------------------------------------------
    # DEVELOPING HIGH
    # --------------------------------------------------------

    if swing_highs:

        latest_high = swing_highs[-1]["price"]

        if current_price > latest_high:

            developing_high = {
                "type": "DEVELOPING_HIGHER_HIGH",
                "price": current_price
            }

    # --------------------------------------------------------
    # DEVELOPING LOW
    # --------------------------------------------------------

    if swing_lows:

        latest_low = swing_lows[-1]["price"]

        if current_price > latest_low:

            developing_low = {
                "type": "DEVELOPING_HIGHER_LOW",
                "price": current_price
            }

    return {
        "developing_high": developing_high,
        "developing_low": developing_low
    }


# ============================================================
# BOS
# ============================================================

def detect_bos(candles, swing_highs, swing_lows):

    current_price = candles[-1]["close"]

    if swing_highs:

        latest_high = swing_highs[-1]

        if current_price > latest_high["price"]:

            return {
                "type": "BULLISH_BOS",
                "level": latest_high["price"]
            }

    if swing_lows:

        latest_low = swing_lows[-1]

        if current_price < latest_low["price"]:

            return {
                "type": "BEARISH_BOS",
                "level": latest_low["price"]
            }

    return {
        "type": "NO_BOS",
        "level": None
    }


# ============================================================
# DIRECTIONAL BIAS
# ============================================================

def determine_directional_bias(
    high_structure,
    low_structure,
    bos,
    developing
):

    # --------------------------------------------------------
    # CONFIRMED BULLISH
    # --------------------------------------------------------

    if (
        high_structure == "HIGHER_HIGH"
        and low_structure == "HIGHER_LOW"
    ):
        return "BULLISH", "HIGH"

    # --------------------------------------------------------
    # CONFIRMED BEARISH
    # --------------------------------------------------------

    if (
        high_structure == "LOWER_HIGH"
        and low_structure == "LOWER_LOW"
    ):
        return "BEARISH", "HIGH"

    # --------------------------------------------------------
    # BULLISH BOS
    # --------------------------------------------------------

    if bos["type"] == "BULLISH_BOS":

        if (
            developing["developing_high"]
            or developing["developing_low"]
        ):
            return "BULLISH", "MEDIUM"

        return "BULLISH", "LOW"

    # --------------------------------------------------------
    # BEARISH BOS
    # --------------------------------------------------------

    if bos["type"] == "BEARISH_BOS":

        return "BEARISH", "MEDIUM"

    return "NEUTRAL", "LOW"


# ============================================================
# ZONE
# ============================================================

def identify_zone(candles):

    latest = candles[-1]

    if latest["close"] > latest["open"]:

        return {
            "type": "DEMAND",
            "low": latest["low"],
            "high": latest["high"]
        }

    if latest["close"] < latest["open"]:

        return {
            "type": "SUPPLY",
            "low": latest["low"],
            "high": latest["high"]
        }

    return {
        "type": "NEUTRAL",
        "low": latest["low"],
        "high": latest["high"]
    }


# ============================================================
# TIMEFRAME ANALYSIS
# ============================================================

def analyze_timeframe(candles):

    swing_highs = find_swing_highs(candles)
    swing_lows = find_swing_lows(candles)

    high_structure = classify_high_structure(
        swing_highs
    )

    low_structure = classify_low_structure(
        swing_lows
    )

    bos = detect_bos(
        candles,
        swing_highs,
        swing_lows
    )

    developing = detect_developing_structure(
        candles,
        swing_highs,
        swing_lows
    )

    bias, confidence = determine_directional_bias(
        high_structure,
        low_structure,
        bos,
        developing
    )

    return {
        "high_structure": high_structure,
        "low_structure": low_structure,
        "bos": bos,
        "developing": developing,
        "bias": bias,
        "confidence": confidence,
        "swing_highs": swing_highs,
        "swing_lows": swing_lows,
        "zone": identify_zone(candles)
    }


# ============================================================
# FULL MARKET ANALYSIS
# ============================================================

def analyze_market(snapshot):

    results = {}

    for timeframe in ["4H", "1H", "5M"]:

        results[timeframe] = analyze_timeframe(
            snapshot[timeframe]
        )

    higher_bias = results["4H"]["bias"]
    structure_bias = results["1H"]["bias"]

    # --------------------------------------------------------
    # OVERALL BIAS
    # --------------------------------------------------------

    if (
        higher_bias == "BULLISH"
        and structure_bias == "BULLISH"
    ):

        overall_bias = "BULLISH"

    elif (
        higher_bias == "BEARISH"
        and structure_bias == "BEARISH"
    ):

        overall_bias = "BEARISH"

    else:

        overall_bias = "MIXED"

    return {
        "market": snapshot["market"],
        "current_price": snapshot["5M"][-1]["close"],
        "timeframes": results,
        "overall_bias": overall_bias
    }


# ============================================================
# REPORT
# ============================================================

def print_report(analysis):

    print("==========================================")
    print("      NAS100 MARKET STRUCTURE V5")
    print("==========================================")

    print(
        f"Market: {analysis['market']}"
    )

    print(
        f"Current Price: "
        f"{analysis['current_price']}"
    )

    for timeframe in ["4H", "1H", "5M"]:

        result = analysis["timeframes"][timeframe]

        print(
            f"\n=== {timeframe} STRUCTURE ==="
        )

        print(
            f"High Structure: "
            f"{result['high_structure']}"
        )

        print(
            f"Low Structure: "
            f"{result['low_structure']}"
        )

        print(
            f"BOS: "
            f"{result['bos']['type']}"
        )

        if result["bos"]["level"] is not None:

            print(
                f"BOS Level: "
                f"{result['bos']['level']}"
            )

        print(
            f"Directional Bias: "
            f"{result['bias']}"
        )

        print(
            f"Confidence: "
            f"{result['confidence']}"
        )

        print("\nDeveloping Structure:")

        developing = result["developing"]

        if developing["developing_high"]:

            print(
                f"  {developing['developing_high']['type']} "
                f"@ {developing['developing_high']['price']}"
            )

        if developing["developing_low"]:

            print(
                f"  {developing['developing_low']['type']} "
                f"@ {developing['developing_low']['price']}"
            )

        if (
            not developing["developing_high"]
            and not developing["developing_low"]
        ):

            print("  None")

        print("\nSwing Highs:")

        if result["swing_highs"]:

            for swing in result["swing_highs"]:

                print(
                    f"  Candle {swing['candle']}: "
                    f"{swing['price']}"
                )

        else:

            print("  None detected")

        print("\nSwing Lows:")

        if result["swing_lows"]:

            for swing in result["swing_lows"]:

                print(
                    f"  Candle {swing['candle']}: "
                    f"{swing['price']}"
                )

        else:

            print("  None detected")

        zone = result["zone"]

        print("\nZone:")

        print(
            f"  {zone['type']} "
            f"{zone['low']} - {zone['high']}"
        )

    print("\n=== OVERALL MARKET BIAS ===")

    print(
        analysis["overall_bias"]
    )

    print("==========================================")


# ============================================================
# TEST
# ============================================================

if __name__ == "__main__":

    snapshot = get_market_snapshot()

    analysis = analyze_market(snapshot)

    print_report(analysis)