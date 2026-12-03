# XAU/USD AI Trading System
# Liquidity Memory V3
#
# Historical reaction-zone memory with lifecycle tracking.
#
# Zone lifecycle:
# ACTIVE -> RETESTED -> REACTED
# ACTIVE -> RETESTED -> BROKEN
#
# Simulation only.
# Does NOT place trades.


# ============================================================
# SETTINGS
# ============================================================

ZONE_TOLERANCE = 40

MIN_REACTIONS = 1

MAX_ZONES = 5

BREAK_BUFFER = 10


# ============================================================
# CANDLE HELPERS
# ============================================================

def candle_body(candle):
    return abs(candle["close"] - candle["open"])


def candle_range(candle):
    return candle["high"] - candle["low"]


def bullish_candle(candle):
    return candle["close"] > candle["open"]


def bearish_candle(candle):
    return candle["close"] < candle["open"]


# ============================================================
# REJECTION DETECTION
# ============================================================

def detect_bullish_rejection(candle):

    current_range = candle_range(candle)

    if current_range <= 0:
        return False

    lower_wick = (
        min(candle["open"], candle["close"])
        - candle["low"]
    )

    wick_ratio = lower_wick / current_range

    return (
        wick_ratio >= 0.35
        and bullish_candle(candle)
    )


def detect_bearish_rejection(candle):

    current_range = candle_range(candle)

    if current_range <= 0:
        return False

    upper_wick = (
        candle["high"]
        - max(candle["open"], candle["close"])
    )

    wick_ratio = upper_wick / current_range

    return (
        wick_ratio >= 0.35
        and bearish_candle(candle)
    )


# ============================================================
# LIQUIDITY SWEEP DETECTION
# ============================================================

def detect_bullish_sweep(candles, index):

    if index <= 0:
        return False

    current = candles[index]
    previous = candles[index - 1]

    return (
        current["low"] < previous["low"]
        and current["close"] > previous["low"]
    )


def detect_bearish_sweep(candles, index):

    if index <= 0:
        return False

    current = candles[index]
    previous = candles[index - 1]

    return (
        current["high"] > previous["high"]
        and current["close"] < previous["high"]
    )


# ============================================================
# DISPLACEMENT DETECTION
# ============================================================

def detect_bullish_displacement(candles, index):

    if index <= 0:
        return False

    current = candles[index]

    current_range = candle_range(current)

    if current_range <= 0:
        return False

    body = candle_body(current)

    body_ratio = body / current_range

    if not bullish_candle(current):
        return False

    previous_ranges = []

    start = max(0, index - 3)

    for i in range(start, index):

        previous_range = candle_range(
            candles[i]
        )

        if previous_range > 0:
            previous_ranges.append(
                previous_range
            )

    if not previous_ranges:
        return body_ratio >= 0.65

    average_range = (
        sum(previous_ranges)
        / len(previous_ranges)
    )

    expansion = current_range / average_range

    return (
        body_ratio >= 0.65
        and expansion >= 1.5
    )


def detect_bearish_displacement(candles, index):

    if index <= 0:
        return False

    current = candles[index]

    current_range = candle_range(current)

    if current_range <= 0:
        return False

    body = candle_body(current)

    body_ratio = body / current_range

    if not bearish_candle(current):
        return False

    previous_ranges = []

    start = max(0, index - 3)

    for i in range(start, index):

        previous_range = candle_range(
            candles[i]
        )

        if previous_range > 0:
            previous_ranges.append(
                previous_range
            )

    if not previous_ranges:
        return body_ratio >= 0.65

    average_range = (
        sum(previous_ranges)
        / len(previous_ranges)
    )

    expansion = current_range / average_range

    return (
        body_ratio >= 0.65
        and expansion >= 1.5
    )


# ============================================================
# BUILD HISTORICAL REACTION POINTS
# ============================================================

def build_reaction_points(candles):

    reaction_points = []

    historical_limit = len(candles) - 1

    for i in range(1, historical_limit):

        candle = candles[i]

        # ----------------------------------------------------
        # BULLISH / DEMAND REACTION
        # ----------------------------------------------------

        bullish_rejection = (
            detect_bullish_rejection(candle)
        )

        bullish_sweep = (
            detect_bullish_sweep(
                candles,
                i
            )
        )

        bullish_displacement = (
            detect_bullish_displacement(
                candles,
                i
            )
        )

        if (
            bullish_rejection
            or bullish_sweep
            or bullish_displacement
        ):

            reaction_strength = 1

            if bullish_rejection:
                reaction_strength += 1

            if bullish_sweep:
                reaction_strength += 2

            if bullish_displacement:
                reaction_strength += 2

            reaction_points.append({

                "type": "DEMAND",

                "price": candle["low"],

                "candle": i + 1,

                "reaction_strength":
                    reaction_strength,

                "rejection":
                    bullish_rejection,

                "sweep":
                    bullish_sweep,

                "displacement":
                    bullish_displacement
            })

        # ----------------------------------------------------
        # BEARISH / SUPPLY REACTION
        # ----------------------------------------------------

        bearish_rejection = (
            detect_bearish_rejection(candle)
        )

        bearish_sweep = (
            detect_bearish_sweep(
                candles,
                i
            )
        )

        bearish_displacement = (
            detect_bearish_displacement(
                candles,
                i
            )
        )

        if (
            bearish_rejection
            or bearish_sweep
            or bearish_displacement
        ):

            reaction_strength = 1

            if bearish_rejection:
                reaction_strength += 1

            if bearish_sweep:
                reaction_strength += 2

            if bearish_displacement:
                reaction_strength += 2

            reaction_points.append({

                "type": "SUPPLY",

                "price": candle["high"],

                "candle": i + 1,

                "reaction_strength":
                    reaction_strength,

                "rejection":
                    bearish_rejection,

                "sweep":
                    bearish_sweep,

                "displacement":
                    bearish_displacement
            })

    return reaction_points


# ============================================================
# CLUSTER REACTION AREAS
# ============================================================

def cluster_reaction_zones(
    reaction_points,
    zone_type
):

    zones = []

    relevant_points = [
        point
        for point in reaction_points
        if point["type"] == zone_type
    ]

    for point in relevant_points:

        price = point["price"]

        matched_zone = None

        for zone in zones:

            if (
                abs(
                    price
                    - zone["center"]
                )
                <= ZONE_TOLERANCE
            ):

                matched_zone = zone
                break

        # ----------------------------------------------------
        # ADD TO EXISTING ZONE
        # ----------------------------------------------------

        if matched_zone is not None:

            matched_zone["prices"].append(
                price
            )

            matched_zone["candles"].append(
                point["candle"]
            )

            matched_zone["reaction_strengths"].append(
                point["reaction_strength"]
            )

            if point["rejection"]:
                matched_zone["rejections"] += 1

            if point["sweep"]:
                matched_zone["sweeps"] += 1

            if point["displacement"]:
                matched_zone["displacements"] += 1

            matched_zone["center"] = (
                sum(
                    matched_zone["prices"]
                )
                / len(
                    matched_zone["prices"]
                )
            )

            matched_zone["low"] = min(
                matched_zone["prices"]
            )

            matched_zone["high"] = max(
                matched_zone["prices"]
            )

            matched_zone["reactions"] += 1

            matched_zone["last_candle"] = max(
                matched_zone["last_candle"],
                point["candle"]
            )

        # ----------------------------------------------------
        # CREATE NEW ZONE
        # ----------------------------------------------------

        else:

            zones.append({

                "type": zone_type,

                "center": price,

                "low": price,

                "high": price,

                "prices": [price],

                "candles": [
                    point["candle"]
                ],

                "reaction_strengths": [
                    point["reaction_strength"]
                ],

                "reactions": 1,

                "rejections": (
                    1
                    if point["rejection"]
                    else 0
                ),

                "sweeps": (
                    1
                    if point["sweep"]
                    else 0
                ),

                "displacements": (
                    1
                    if point["displacement"]
                    else 0
                ),

                "last_candle":
                    point["candle"]
            })

    return zones


# ============================================================
# ZONE LIFECYCLE
# ============================================================

def analyze_zone_lifecycle(
    candles,
    zone
):

    status = "ACTIVE"

    retests = 0
    successful_reactions = 0

    broken = False

    last_interaction = None

    # --------------------------------------------------------
    # Only inspect candles after the zone was established.
    # --------------------------------------------------------

    start_candle = max(
        zone["candles"]
    )

    for i in range(
        start_candle,
        len(candles)
    ):

        candle = candles[i]

        zone_low = zone["low"]
        zone_high = zone["high"]

        # ----------------------------------------------------
        # Does this candle interact with the zone?
        # ----------------------------------------------------

        touched = (
            candle["low"] <= zone_high
            and candle["high"] >= zone_low
        )

        if not touched:
            continue

        # Avoid counting the original reaction candles.
        if i + 1 <= start_candle:
            continue

        retests += 1

        last_interaction = i + 1

        # ----------------------------------------------------
        # DEMAND
        # ----------------------------------------------------

        if zone["type"] == "DEMAND":

            broke_zone = (
                candle["close"]
                < zone_low - BREAK_BUFFER
            )

            reacted = (
                candle["close"] > zone_high
                or detect_bullish_rejection(
                    candle
                )
                or detect_bullish_sweep(
                    candles,
                    i
                )
            )

            if broke_zone:

                broken = True
                status = "BROKEN"

            elif reacted:

                successful_reactions += 1

                status = "REACTED"

            else:

                status = "RETESTED"

        # ----------------------------------------------------
        # SUPPLY
        # ----------------------------------------------------

        elif zone["type"] == "SUPPLY":

            broke_zone = (
                candle["close"]
                > zone_high + BREAK_BUFFER
            )

            reacted = (
                candle["close"] < zone_low
                or detect_bearish_rejection(
                    candle
                )
                or detect_bearish_sweep(
                    candles,
                    i
                )
            )

            if broke_zone:

                broken = True
                status = "BROKEN"

            elif reacted:

                successful_reactions += 1

                status = "REACTED"

            else:

                status = "RETESTED"

    # --------------------------------------------------------
    # Final state
    # --------------------------------------------------------

    if broken:

        status = "BROKEN"

    elif successful_reactions > 0:

        status = "REACTED"

    elif retests > 0:

        status = "RETESTED"

    else:

        status = "ACTIVE"

    return {
        "status": status,
        "retests": retests,
        "successful_reactions":
            successful_reactions,
        "broken": broken,
        "last_interaction":
            last_interaction
    }


# ============================================================
# SCORE ZONE
# ============================================================

def score_zone(
    zone,
    lifecycle,
    total_candles
):

    reactions = zone["reactions"]

    reaction_score = reactions * 2

    rejection_score = (
        zone["rejections"]
        * 1
    )

    sweep_score = (
        zone["sweeps"]
        * 3
    )

    displacement_score = (
        zone["displacements"]
        * 3
    )

    retest_score = (
        lifecycle["successful_reactions"]
        * 2
    )

    recency_score = 0

    if total_candles > 0:

        recency_ratio = (
            zone["last_candle"]
            / total_candles
        )

        if recency_ratio >= 0.75:
            recency_score = 3

        elif recency_ratio >= 0.50:
            recency_score = 2

        else:
            recency_score = 1

    total_score = (
        reaction_score
        + rejection_score
        + sweep_score
        + displacement_score
        + retest_score
        + recency_score
    )

    # Broken zones should not remain high quality.
    if lifecycle["broken"]:

        strength = "BROKEN"

    elif total_score >= 15:

        strength = "VERY_STRONG"

    elif total_score >= 10:

        strength = "STRONG"

    elif total_score >= 6:

        strength = "MODERATE"

    else:

        strength = "WEAK"

    return {
        "score": total_score,
        "strength": strength
    }


# ============================================================
# BUILD ZONES
# ============================================================

def build_zones(
    candles,
    zone_type
):

    reaction_points = (
        build_reaction_points(
            candles
        )
    )

    zones = cluster_reaction_zones(
        reaction_points,
        zone_type
    )

    results = []

    for zone in zones:

        if (
            zone["reactions"]
            < MIN_REACTIONS
        ):
            continue

        lifecycle = (
            analyze_zone_lifecycle(
                candles,
                zone
            )
        )

        score = score_zone(
            zone,
            lifecycle,
            len(candles)
        )

        results.append({

            "type":
                zone["type"],

            "low":
                zone["low"],

            "high":
                zone["high"],

            "center":
                round(
                    zone["center"],
                    2
                ),

            "reactions":
                zone["reactions"],

            "rejections":
                zone["rejections"],

            "sweeps":
                zone["sweeps"],

            "displacements":
                zone["displacements"],

            "retests":
                lifecycle["retests"],

            "successful_reactions":
                lifecycle[
                    "successful_reactions"
                ],

            "status":
                lifecycle["status"],

            "broken":
                lifecycle["broken"],

            "last_interaction":
                lifecycle[
                    "last_interaction"
                ],

            "strength":
                score["strength"],

            "score":
                score["score"],

            "reaction_candles":
                zone["candles"],

            "reaction_prices":
                zone["prices"]
        })

    results.sort(
        key=lambda zone: (
            zone["score"],
            zone["reactions"]
        ),
        reverse=True
    )

    return results[:MAX_ZONES]


# ============================================================
# ANALYZE TIMEFRAME
# ============================================================

def analyze_liquidity_memory(
    candles
):

    return {

        "demand_zones":
            build_zones(
                candles,
                "DEMAND"
            ),

        "supply_zones":
            build_zones(
                candles,
                "SUPPLY"
            )
    }


# ============================================================
# ANALYZE MARKET
# ============================================================

def analyze_market_liquidity(
    snapshot
):

    result = {}

    for timeframe in [
        "4H",
        "1H",
        "15M"
    ]:

        result[timeframe] = (
            analyze_liquidity_memory(
                snapshot[timeframe]
            )
        )

    return result


# ============================================================
# PRINT REPORT
# ============================================================

def print_report(result):

    print("==========================================")
    print("        XAU/USD LIQUIDITY MEMORY V3")
    print("==========================================")

    for timeframe in [
        "4H",
        "1H",
        "15M"
    ]:

        print(
            f"\n=== {timeframe} ==="
        )

        demand = (
            result[timeframe]
            ["demand_zones"]
        )

        supply = (
            result[timeframe]
            ["supply_zones"]
        )

        # ----------------------------------------------------
        # DEMAND
        # ----------------------------------------------------

        print("\nDEMAND ZONES")

        if demand:

            for number, zone in enumerate(
                demand,
                start=1
            ):

                print(
                    f"{number}. "
                    f"{zone['low']} - "
                    f"{zone['high']} | "
                    f"Center: "
                    f"{zone['center']} | "
                    f"Reactions: "
                    f"{zone['reactions']} | "
                    f"Retests: "
                    f"{zone['retests']} | "
                    f"Successful: "
                    f"{zone['successful_reactions']} | "
                    f"Status: "
                    f"{zone['status']} | "
                    f"Score: "
                    f"{zone['score']} | "
                    f"Strength: "
                    f"{zone['strength']}"
                )

        else:

            print(
                "No historical demand zones found."
            )

        # ----------------------------------------------------
        # SUPPLY
        # ----------------------------------------------------

        print("\nSUPPLY ZONES")

        if supply:

            for number, zone in enumerate(
                supply,
                start=1
            ):

                print(
                    f"{number}. "
                    f"{zone['low']} - "
                    f"{zone['high']} | "
                    f"Center: "
                    f"{zone['center']} | "
                    f"Reactions: "
                    f"{zone['reactions']} | "
                    f"Retests: "
                    f"{zone['retests']} | "
                    f"Successful: "
                    f"{zone['successful_reactions']} | "
                    f"Status: "
                    f"{zone['status']} | "
                    f"Score: "
                    f"{zone['score']} | "
                    f"Strength: "
                    f"{zone['strength']}"
                )

        else:

            print(
                "No historical supply zones found."
            )

    print(
        "\n=========================================="
    )


# ============================================================
# TEST
# ============================================================

if __name__ == "__main__":

    import sys
    from pathlib import Path

    PROJECT_ROOT = (
        Path(__file__).resolve().parent.parent
    )

    sys.path.insert(
        0,
        str(PROJECT_ROOT)
    )

    from data.market_data import (
        get_market_snapshot
    )

    snapshot = (
        get_market_snapshot()
    )

    result = (
        analyze_market_liquidity(
            snapshot
        )
    )

    print_report(result)