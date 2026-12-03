"""
AI TRADING CITY
MARKET STRUCTURE ENGINE V6.3 - LIVE MT5

Purpose:
    Analyse live 4H, 1H and 15M market structure and feed the
    Trend Alignment Gate.

Data source:
    Pepperstone MT5 demo
    Symbol: NQ1! (iTick cloud feed); QQQ via Twelve Data fallback; NAS100.a on MT5 only

Hard trading condition:
    4H + 1H + 15M must all agree before trade permission
    can be granted.

Safety:
    Analysis only.
    No broker orders are placed by this module.
"""


from data.mt5_market_data import get_market_snapshot

from agents.trend_alignment import (
    check_trend_alignment,
    trade_permission,
)


MARKET = "NQ1!"


# ============================================================
# SWING DETECTION
# ============================================================

def detect_swing_highs(candles):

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
                "price": current_high,
            })

    return swing_highs


def detect_swing_lows(candles):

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
                "price": current_low,
            })

    return swing_lows


# ============================================================
# STRUCTURE CLASSIFICATION
# ============================================================

def classify_high_structure(swing_highs):

    if len(swing_highs) < 2:
        return "INSUFFICIENT_DATA"

    previous_high = swing_highs[-2]["price"]
    latest_high = swing_highs[-1]["price"]

    if latest_high > previous_high:
        return "HIGHER_HIGH"

    if latest_high < previous_high:
        return "LOWER_HIGH"

    return "EQUAL_HIGH"


def classify_low_structure(swing_lows):

    if len(swing_lows) < 2:
        return "INSUFFICIENT_DATA"

    previous_low = swing_lows[-2]["price"]
    latest_low = swing_lows[-1]["price"]

    if latest_low > previous_low:
        return "HIGHER_LOW"

    if latest_low < previous_low:
        return "LOWER_LOW"

    return "EQUAL_LOW"


# ============================================================
# DEVELOPING STRUCTURE
# ============================================================

def detect_developing_structure(
    candles,
    swing_highs,
    swing_lows,
):

    developing = []

    if not candles:
        return developing

    latest = candles[-1]

    latest_high = latest["high"]
    latest_low = latest["low"]

    if swing_highs:

        last_confirmed_high = swing_highs[-1]["price"]

        if latest_high > last_confirmed_high:

            developing.append({
                "type": "DEVELOPING_HIGHER_HIGH",
                "price": latest_high,
            })

        elif latest_high < last_confirmed_high:

            developing.append({
                "type": "DEVELOPING_LOWER_HIGH",
                "price": latest_high,
            })

    if swing_lows:

        last_confirmed_low = swing_lows[-1]["price"]

        if latest_low > last_confirmed_low:

            developing.append({
                "type": "DEVELOPING_HIGHER_LOW",
                "price": latest_low,
            })

        elif latest_low < last_confirmed_low:

            developing.append({
                "type": "DEVELOPING_LOWER_LOW",
                "price": latest_low,
            })

    return developing


# ============================================================
# BREAK OF STRUCTURE
# ============================================================

def detect_bos(
    candles,
    swing_highs,
    swing_lows,
):

    if not candles:

        return {
            "type": "NONE",
            "level": None,
        }

    current_close = candles[-1]["close"]

    latest_swing_high = None
    latest_swing_low = None

    if swing_highs:
        latest_swing_high = swing_highs[-1]["price"]

    if swing_lows:
        latest_swing_low = swing_lows[-1]["price"]

    if (
        latest_swing_high is not None
        and current_close > latest_swing_high
    ):

        return {
            "type": "BULLISH_BOS",
            "level": latest_swing_high,
        }

    if (
        latest_swing_low is not None
        and current_close < latest_swing_low
    ):

        return {
            "type": "BEARISH_BOS",
            "level": latest_swing_low,
        }

    return {
        "type": "NONE",
        "level": None,
    }


# ============================================================
# DIRECTIONAL BIAS
# ============================================================

def determine_directional_bias(
    high_structure,
    low_structure,
    bos,
    developing,
):

    if (
        high_structure == "HIGHER_HIGH"
        and low_structure == "HIGHER_LOW"
    ):

        return {
            "bias": "BULLISH",
            "confidence": "HIGH",
        }

    if (
        high_structure == "LOWER_HIGH"
        and low_structure == "LOWER_LOW"
    ):

        return {
            "bias": "BEARISH",
            "confidence": "HIGH",
        }

    if bos["type"] == "BULLISH_BOS":

        return {
            "bias": "BULLISH",
            "confidence": "MEDIUM" if developing else "LOW",
        }

    if bos["type"] == "BEARISH_BOS":

        return {
            "bias": "BEARISH",
            "confidence": "MEDIUM" if developing else "LOW",
        }

    if high_structure == "HIGHER_HIGH":

        return {
            "bias": "BULLISH",
            "confidence": "LOW",
        }

    if low_structure == "HIGHER_LOW":

        return {
            "bias": "BULLISH",
            "confidence": "LOW",
        }

    if high_structure == "LOWER_HIGH":

        return {
            "bias": "BEARISH",
            "confidence": "LOW",
        }

    if low_structure == "LOWER_LOW":

        return {
            "bias": "BEARISH",
            "confidence": "LOW",
        }

    return {
        "bias": "NEUTRAL",
        "confidence": "LOW",
    }


# ============================================================
# ZONE IDENTIFICATION
# ============================================================

def identify_zone(candles, bias):

    if not candles:

        return {
            "type": "NONE",
            "low": None,
            "high": None,
        }

    latest = candles[-1]

    candle_low = latest["low"]
    candle_high = latest["high"]

    if bias == "BULLISH":

        return {
            "type": "DEMAND",
            "low": candle_low,
            "high": candle_high,
        }

    if bias == "BEARISH":

        return {
            "type": "SUPPLY",
            "low": candle_low,
            "high": candle_high,
        }

    return {
        "type": "NONE",
        "low": None,
        "high": None,
    }


# ============================================================
# TIMEFRAME ANALYSIS
# ============================================================

def _condition_candles(snapshot):
    """15M condition candles (Andy 2026-12-03: 15M replaces 5M as
    the required condition timeframe; 5M is entry timing only).
    Falls back to the raw M15 key for feeds that do not add the
    15M alias."""
    return snapshot.get("15M") or snapshot.get("M15") or []


def analyze_timeframe(candles):

    swing_highs = detect_swing_highs(candles)

    swing_lows = detect_swing_lows(candles)

    high_structure = classify_high_structure(
        swing_highs
    )

    low_structure = classify_low_structure(
        swing_lows
    )

    developing = detect_developing_structure(
        candles,
        swing_highs,
        swing_lows,
    )

    bos = detect_bos(
        candles,
        swing_highs,
        swing_lows,
    )

    directional_bias = determine_directional_bias(
        high_structure,
        low_structure,
        bos,
        developing,
    )

    zone = identify_zone(
        candles,
        directional_bias["bias"],
    )

    return {
        "high_structure": high_structure,
        "low_structure": low_structure,
        "bos": bos,
        "developing": developing,
        "bias": directional_bias["bias"],
        "confidence": directional_bias["confidence"],
        "swing_highs": swing_highs,
        "swing_lows": swing_lows,
        "zone": zone,
    }


# ============================================================
# TREND ALIGNMENT GATE
# ============================================================

def analyze_trend_alignment(results):

    trend_4h = results["4H"]["bias"]
    trend_1h = results["1H"]["bias"]
    trend_15m = results["15M"]["bias"]

    alignment = check_trend_alignment(
        trend_4h,
        trend_1h,
        trend_15m,
    )

    permission = trade_permission(
        trend_4h,
        trend_1h,
        trend_15m,
    )

    return {
        "4H": trend_4h,
        "1H": trend_1h,
        "15M": trend_15m,
        "alignment": alignment,
        "permission": permission,
    }


# ============================================================
# COMPLETE MARKET ANALYSIS
# ============================================================

def analyze_market(snapshot):

    four_hour = analyze_timeframe(
        snapshot["4H"]
    )

    one_hour = analyze_timeframe(
        snapshot["1H"]
    )

    fifteen_minute = analyze_timeframe(
        _condition_candles(snapshot)
    )

    # --------------------------------------------------------
    # LIVE CURRENT PRICE
    #
    # The MT5 data engine provides the live bid/ask separately.
    # Use the live BID as the current market reference price.
    # --------------------------------------------------------

    current_price = snapshot["current_price"]["bid"]

    results = {
        "market": snapshot["market"],
        "symbol": snapshot.get("symbol", "NAS100.a"),
        "source": snapshot.get(
            "source",
            "Pepperstone MT5"
        ),

        "current_price": current_price,

        "current_bid": snapshot["current_price"]["bid"],
        "current_ask": snapshot["current_price"]["ask"],
        "spread": snapshot["current_price"]["spread"],

        "timestamp_utc": snapshot.get(
            "timestamp_utc"
        ),

        "4H": four_hour,
        "1H": one_hour,
        "15M": fifteen_minute,
    }

    biases = [
        four_hour["bias"],
        one_hour["bias"],
        fifteen_minute["bias"],
    ]

    if biases.count("BULLISH") >= 2:

        overall_bias = "BULLISH"

    elif biases.count("BEARISH") >= 2:

        overall_bias = "BEARISH"

    else:

        overall_bias = "NEUTRAL"

    results["overall_bias"] = overall_bias

    # --------------------------------------------------------
    # HARD TREND ALIGNMENT GATE
    #
    # ALL THREE TIMEFRAMES MUST AGREE.
    #
    # 4H bullish + 1H bullish + 15M bullish = LONG permission
    # 4H bearish + 1H bearish + 15M bearish = SHORT permission
    # Anything else = NO TRADE
    # --------------------------------------------------------

    trend_alignment = analyze_trend_alignment(
        results
    )

    results["trend_alignment"] = trend_alignment

    return results


# ============================================================
# PRINT REPORT
# ============================================================

def print_report(results):

    print()
    print("=" * 52)
    print("       NQ1! MARKET STRUCTURE V6.3")
    print("             LIVE MT5 FEED")
    print("=" * 52)

    print(
        f"Market: {results['market']}"
    )

    print(
        f"Symbol: {results['symbol']}"
    )

    print(
        f"Source: {results['source']}"
    )

    print(
        f"Current Price: {results['current_price']}"
    )

    print(
        f"Bid: {results['current_bid']}"
    )

    print(
        f"Ask: {results['current_ask']}"
    )

    print(
        f"Spread: {results['spread']}"
    )

    print(
        f"Data Timestamp UTC: "
        f"{results['timestamp_utc']}"
    )

    for timeframe in ["4H", "1H", "15M"]:

        data = results[timeframe]

        print()
        print(
            f"=== {timeframe} STRUCTURE ==="
        )

        print(
            f"High Structure: "
            f"{data['high_structure']}"
        )

        print(
            f"Low Structure: "
            f"{data['low_structure']}"
        )

        print(
            f"BOS: "
            f"{data['bos']['type']}"
        )

        print(
            f"BOS Level: "
            f"{data['bos']['level']}"
        )

        print(
            f"Directional Bias: "
            f"{data['bias']}"
        )

        print(
            f"Confidence: "
            f"{data['confidence']}"
        )

        print()
        print("Developing Structure:")

        if data["developing"]:

            for item in data["developing"]:

                print(
                    f"  {item['type']} "
                    f"@ {item['price']}"
                )

        else:

            print("  None detected")

        print()
        print("Swing Highs:")

        if data["swing_highs"]:

            for swing in data["swing_highs"]:

                print(
                    f"  Candle {swing['index']}: "
                    f"{swing['price']}"
                )

        else:

            print("  None detected")

        print()
        print("Swing Lows:")

        if data["swing_lows"]:

            for swing in data["swing_lows"]:

                print(
                    f"  Candle {swing['index']}: "
                    f"{swing['price']}"
                )

        else:

            print("  None detected")

        print()
        print("Zone:")

        zone = data["zone"]

        if zone["type"] != "NONE":

            print(
                f"  {zone['type']} "
                f"{zone['low']} - {zone['high']}"
            )

        else:

            print("  NONE")

    print()
    print("=== OVERALL MARKET BIAS ===")
    print(results["overall_bias"])

    # ========================================================
    # TREND ALIGNMENT
    # ========================================================

    alignment = results["trend_alignment"]

    print()
    print("=" * 52)
    print("       TREND ALIGNMENT GATE")
    print("=" * 52)

    print(
        f"4H TREND: "
        f"{alignment['4H']}"
    )

    print(
        f"1H TREND: "
        f"{alignment['1H']}"
    )

    print(
        f"15M TREND: "
        f"{alignment['15M']}"
    )

    if alignment["alignment"]["aligned"]:

        alignment_status = "PASS"

    else:

        alignment_status = "FAILED"

    print(
        f"ALIGNMENT: "
        f"{alignment_status}"
    )

    print(
        f"DIRECTION: "
        f"{alignment['alignment']['direction']}"
    )

    print(
        f"TRADE PERMISSION: "
        f"{alignment['permission']}"
    )

    print()

    # ========================================================
    # HARD GATE
    # ========================================================

    if alignment["permission"] == "TRADE_ALLOWED":

        print(
            "HARD GATE: "
            "TRADE CONDITIONS MAY PROCEED"
        )

    else:

        print(
            "HARD GATE: "
            "NO TRADE"
        )

    print("=" * 52)


# ============================================================
# STANDALONE TEST
# ============================================================

if __name__ == "__main__":

    snapshot = get_market_snapshot()

    if snapshot is None:

        # No live MT5 data (e.g. Linux, or MT5 not running).
        # Fall back to the fixed simulated snapshot so the
        # standalone test still exercises market structure.
        print()
        print("LIVE MT5 SNAPSHOT UNAVAILABLE")
        print("Using simulated snapshot instead.")

        from data.market_data import (
            get_market_snapshot as get_simulated_snapshot,
        )

        snapshot = get_simulated_snapshot()

    results = analyze_market(
        snapshot
    )

    print_report(
        results
    )