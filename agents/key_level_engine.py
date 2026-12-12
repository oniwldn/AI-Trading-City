"""
AI TRADING CITY
HISTORICAL KEY-LEVEL ENGINE V5

Purpose:
    Build a clean top-down historical price map.

Hierarchy:

    Daily
        Major historical areas

    4H
        Major structural zones

    1H
        Active/refined zones

    M30 / M15
        Reaction context

    5M
        Entry confirmation handled elsewhere

IMPORTANT:

    This engine does NOT give trade permission.

    Final trade permission remains controlled by:

        4H trend
        1H trend
        15M trend

    All three must agree.

V5 improvements:

    - Cleaner support/resistance separation
    - Overlapping zones are merged
    - Opposing zones are prevented from becoming
      unnecessarily huge
    - Historical reaction strength is preserved
    - Strong historical levels receive higher priority
    - Daily zones remain broader
    - 4H zones are tighter
    - 1H zones are more precise
    - M30/M15 remain reaction context only
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from statistics import mean
from typing import Any, Dict, List, Optional, Tuple

# The MT5 snapshot import is lazy (inside analyze_market / __main__):
# the combined OANDA app and the blend magnet map import this module
# for its clustering helpers and must not drag the MT5 feed in.


# ============================================================================
# CONFIGURATION
# ============================================================================

MARKET = "NQ1!"


TIMEFRAMES = {
    "Daily": {
        "role": "MAJOR HISTORICAL MAP",
        "left": 3,
        "right": 3,
        "cluster_atr": 0.45,
        "zone_width_atr": 0.18,
        "merge_atr": 0.30,
        "max_zones": 8,
    },

    "4H": {
        "role": "MAJOR STRUCTURE",
        "left": 2,
        "right": 2,
        "cluster_atr": 0.40,
        "zone_width_atr": 0.14,
        "merge_atr": 0.24,
        "max_zones": 8,
    },

    "1H": {
        "role": "ACTIVE REFINEMENT",
        "left": 2,
        "right": 2,
        "cluster_atr": 0.35,
        "zone_width_atr": 0.10,
        "merge_atr": 0.18,
        "max_zones": 10,
    },

    "M30": {
        "role": "REACTION CONTEXT",
        "left": 2,
        "right": 2,
        "cluster_atr": 0.30,
        "zone_width_atr": 0.08,
        "merge_atr": 0.15,
        "max_zones": 8,
    },

    "M15": {
        "role": "REACTION CONTEXT",
        "left": 2,
        "right": 2,
        "cluster_atr": 0.28,
        "zone_width_atr": 0.07,
        "merge_atr": 0.12,
        "max_zones": 8,
    },
}


# ============================================================================
# DATA STRUCTURES
# ============================================================================

@dataclass
class PricePoint:
    timeframe: str
    point_type: str
    price: float
    index: int
    timestamp: Any


@dataclass
class HistoricalZone:
    timeframe: str
    zone_type: str

    lower: float
    upper: float
    centre: float

    importance_score: float

    historical_touches: int
    strong_reactions: int

    strongest_reaction_atr: float
    average_reaction_atr: float

    first_seen_index: int
    last_seen_index: int

    distance_from_price: float
    distance_atr: float

    state: str
    currently_interacting: bool

    timeframe_role: str


# ============================================================================
# BASIC HELPERS
# ============================================================================

def safe_float(
    value: Any,
    default: float = 0.0,
) -> float:

    try:
        return float(value)

    except (TypeError, ValueError):

        return default


def candle_high(
    candle: Dict[str, Any],
) -> float:

    return safe_float(
        candle.get("high")
    )


def candle_low(
    candle: Dict[str, Any],
) -> float:

    return safe_float(
        candle.get("low")
    )


def candle_open(
    candle: Dict[str, Any],
) -> float:

    return safe_float(
        candle.get("open")
    )


def candle_close(
    candle: Dict[str, Any],
) -> float:

    return safe_float(
        candle.get("close")
    )


def candle_timestamp(
    candle: Dict[str, Any],
) -> Any:

    return candle.get("timestamp")


# ============================================================================
# CANDLE CLEANING
# ============================================================================

def clean_candles(
    candles: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:

    """
    Remove malformed candles.

    The newest MT5 candle is excluded because it may still
    be forming.
    """

    if not candles:

        return []

    cleaned = []

    for candle in candles:

        if not isinstance(candle, dict):

            continue

        high = candle_high(candle)
        low = candle_low(candle)
        open_price = candle_open(candle)
        close_price = candle_close(candle)

        if high <= 0 or low <= 0:

            continue

        if high < low:

            continue

        if open_price <= 0 or close_price <= 0:

            continue

        cleaned.append(candle)

    if len(cleaned) > 1:

        return cleaned[:-1]

    return cleaned


# ============================================================================
# ATR
# ============================================================================

def calculate_atr(
    candles: List[Dict[str, Any]],
    period: int = 14,
) -> float:

    if len(candles) < 2:

        return 0.0

    true_ranges = []

    for index in range(1, len(candles)):

        current = candles[index]
        previous = candles[index - 1]

        high = candle_high(current)
        low = candle_low(current)
        previous_close = candle_close(previous)

        true_range = max(
            high - low,
            abs(high - previous_close),
            abs(low - previous_close),
        )

        true_ranges.append(
            true_range
        )

    if not true_ranges:

        return 0.0

    return mean(
        true_ranges[-period:]
    )


# ============================================================================
# LOCAL SWINGS
# ============================================================================

def detect_local_highs(
    candles: List[Dict[str, Any]],
    left: int,
    right: int,
    timeframe: str,
) -> List[PricePoint]:

    points = []

    if len(candles) < left + right + 1:

        return points

    for index in range(
        left,
        len(candles) - right,
    ):

        current_high = candle_high(
            candles[index]
        )

        valid = True

        for offset in range(1, left + 1):

            if current_high <= candle_high(
                candles[index - offset]
            ):

                valid = False
                break

        if not valid:

            continue

        for offset in range(1, right + 1):

            if current_high < candle_high(
                candles[index + offset]
            ):

                valid = False
                break

        if valid:

            points.append(
                PricePoint(
                    timeframe=timeframe,
                    point_type="HIGH",
                    price=current_high,
                    index=index,
                    timestamp=candle_timestamp(
                        candles[index]
                    ),
                )
            )

    return points


def detect_local_lows(
    candles: List[Dict[str, Any]],
    left: int,
    right: int,
    timeframe: str,
) -> List[PricePoint]:

    points = []

    if len(candles) < left + right + 1:

        return points

    for index in range(
        left,
        len(candles) - right,
    ):

        current_low = candle_low(
            candles[index]
        )

        valid = True

        for offset in range(1, left + 1):

            if current_low >= candle_low(
                candles[index - offset]
            ):

                valid = False
                break

        if not valid:

            continue

        for offset in range(1, right + 1):

            if current_low > candle_low(
                candles[index + offset]
            ):

                valid = False
                break

        if valid:

            points.append(
                PricePoint(
                    timeframe=timeframe,
                    point_type="LOW",
                    price=current_low,
                    index=index,
                    timestamp=candle_timestamp(
                        candles[index]
                    ),
                )
            )

    return points


# ============================================================================
# REACTION MEASUREMENT
# ============================================================================

def measure_high_reaction(
    candles: List[Dict[str, Any]],
    index: int,
    price: float,
    atr: float,
    lookahead: int = 8,
) -> float:

    if atr <= 0:

        return 0.0

    end = min(
        len(candles),
        index + lookahead + 1,
    )

    if index + 1 >= end:

        return 0.0

    lows = []

    for i in range(
        index + 1,
        end,
    ):

        lows.append(
            candle_low(candles[i])
        )

    if not lows:

        return 0.0

    reaction = price - min(lows)

    if reaction <= 0:

        return 0.0

    return reaction / atr


def measure_low_reaction(
    candles: List[Dict[str, Any]],
    index: int,
    price: float,
    atr: float,
    lookahead: int = 8,
) -> float:

    if atr <= 0:

        return 0.0

    end = min(
        len(candles),
        index + lookahead + 1,
    )

    if index + 1 >= end:

        return 0.0

    highs = []

    for i in range(
        index + 1,
        end,
    ):

        highs.append(
            candle_high(candles[i])
        )

    if not highs:

        return 0.0

    reaction = max(highs) - price

    if reaction <= 0:

        return 0.0

    return reaction / atr


# ============================================================================
# CLUSTERING
# ============================================================================

def cluster_points(
    points: List[PricePoint],
    distance: float,
) -> List[List[PricePoint]]:

    if not points:

        return []

    points = sorted(
        points,
        key=lambda point: point.price,
    )

    clusters = []

    current = [
        points[0]
    ]

    for point in points[1:]:

        centre = mean(
            item.price
            for item in current
        )

        if abs(
            point.price - centre
        ) <= distance:

            current.append(
                point
            )

        else:

            clusters.append(
                current
            )

            current = [
                point
            ]

    clusters.append(
        current
    )

    return clusters


# ============================================================================
# IMPORTANCE
# ============================================================================

def calculate_importance(
    touches: int,
    strong_reactions: int,
    strongest_reaction: float,
    average_reaction: float,
    recency_factor: float,
) -> float:

    touch_score = min(
        touches * 4.0,
        30.0,
    )

    strong_score = min(
        strong_reactions * 4.0,
        28.0,
    )

    strongest_score = min(
        strongest_reaction * 5.0,
        22.0,
    )

    average_score = min(
        average_reaction * 4.0,
        12.0,
    )

    recency_score = min(
        recency_factor * 8.0,
        8.0,
    )

    return round(
        min(
            touch_score
            + strong_score
            + strongest_score
            + average_score
            + recency_score,
            100.0,
        ),
        2,
    )


# ============================================================================
# ZONE STATE
# ============================================================================

def determine_zone_state(
    current_price: float,
    lower: float,
    upper: float,
    atr: float,
) -> Tuple[str, bool]:

    if atr <= 0:

        return (
            "UNKNOWN",
            False,
        )

    interaction_buffer = atr * 0.12
    approach_distance = atr * 0.60

    if lower <= current_price <= upper:

        return (
            "INSIDE",
            True,
        )

    if current_price > upper:

        distance = (
            current_price - upper
        )

        if distance <= interaction_buffer:

            return (
                "REACTING_FROM",
                True,
            )

        if distance <= approach_distance:

            return (
                "APPROACHING",
                False,
            )

        return (
            "AWAY",
            False,
        )

    distance = (
        lower - current_price
    )

    if distance <= interaction_buffer:

        return (
            "REACTING_FROM",
            True,
        )

    if distance <= approach_distance:

        return (
            "APPROACHING",
            False,
        )

    return (
        "AWAY",
        False,
    )


# ============================================================================
# BUILD RAW ZONES
# ============================================================================

def build_raw_zones(
    timeframe: str,
    candles: List[Dict[str, Any]],
    current_price: float,
) -> Dict[str, List[HistoricalZone]]:

    config = TIMEFRAMES[timeframe]

    cleaned = clean_candles(
        candles
    )

    if len(cleaned) < 20:

        return {
            "resistance": [],
            "support": [],
        }

    atr = calculate_atr(
        cleaned
    )

    if atr <= 0:

        return {
            "resistance": [],
            "support": [],
        }

    highs = detect_local_highs(
        cleaned,
        config["left"],
        config["right"],
        timeframe,
    )

    lows = detect_local_lows(
        cleaned,
        config["left"],
        config["right"],
        timeframe,
    )

    high_clusters = cluster_points(
        highs,
        atr * config["cluster_atr"],
    )

    low_clusters = cluster_points(
        lows,
        atr * config["cluster_atr"],
    )

    resistance = []

    for cluster in high_clusters:

        prices = [
            point.price
            for point in cluster
        ]

        centre = mean(prices)

        width = max(
            atr * config["zone_width_atr"],
            (
                max(prices)
                - min(prices)
            ) / 2,
        )

        lower = centre - width
        upper = centre + width

        reactions = [
            measure_high_reaction(
                cleaned,
                point.index,
                point.price,
                atr,
            )
            for point in cluster
        ]

        strongest = (
            max(reactions)
            if reactions
            else 0.0
        )

        average = (
            mean(reactions)
            if reactions
            else 0.0
        )

        strong_count = sum(
            1
            for reaction in reactions
            if reaction >= 1.0
        )

        first_index = min(
            point.index
            for point in cluster
        )

        last_index = max(
            point.index
            for point in cluster
        )

        age = max(
            len(cleaned)
            - 1
            - last_index,
            0,
        )

        recency = 1.0 / (
            1.0
            + age / len(cleaned)
        )

        score = calculate_importance(
            len(cluster),
            strong_count,
            strongest,
            average,
            recency,
        )

        distance = abs(
            current_price
            - centre
        )

        distance_atr = (
            distance / atr
        )

        state, interacting = (
            determine_zone_state(
                current_price,
                lower,
                upper,
                atr,
            )
        )

        resistance.append(
            HistoricalZone(
                timeframe=timeframe,
                zone_type="RESISTANCE",
                lower=round(
                    lower,
                    2,
                ),
                upper=round(
                    upper,
                    2,
                ),
                centre=round(
                    centre,
                    2,
                ),
                importance_score=score,
                historical_touches=len(
                    cluster
                ),
                strong_reactions=strong_count,
                strongest_reaction_atr=round(
                    strongest,
                    2,
                ),
                average_reaction_atr=round(
                    average,
                    2,
                ),
                first_seen_index=first_index,
                last_seen_index=last_index,
                distance_from_price=round(
                    distance,
                    2,
                ),
                distance_atr=round(
                    distance_atr,
                    2,
                ),
                state=state,
                currently_interacting=interacting,
                timeframe_role=config[
                    "role"
                ],
            )
        )

    support = []

    for cluster in low_clusters:

        prices = [
            point.price
            for point in cluster
        ]

        centre = mean(prices)

        width = max(
            atr * config["zone_width_atr"],
            (
                max(prices)
                - min(prices)
            ) / 2,
        )

        lower = centre - width
        upper = centre + width

        reactions = [
            measure_low_reaction(
                cleaned,
                point.index,
                point.price,
                atr,
            )
            for point in cluster
        ]

        strongest = (
            max(reactions)
            if reactions
            else 0.0
        )

        average = (
            mean(reactions)
            if reactions
            else 0.0
        )

        strong_count = sum(
            1
            for reaction in reactions
            if reaction >= 1.0
        )

        first_index = min(
            point.index
            for point in cluster
        )

        last_index = max(
            point.index
            for point in cluster
        )

        age = max(
            len(cleaned)
            - 1
            - last_index,
            0,
        )

        recency = 1.0 / (
            1.0
            + age / len(cleaned)
        )

        score = calculate_importance(
            len(cluster),
            strong_count,
            strongest,
            average,
            recency,
        )

        distance = abs(
            current_price
            - centre
        )

        distance_atr = (
            distance / atr
        )

        state, interacting = (
            determine_zone_state(
                current_price,
                lower,
                upper,
                atr,
            )
        )

        support.append(
            HistoricalZone(
                timeframe=timeframe,
                zone_type="SUPPORT",
                lower=round(
                    lower,
                    2,
                ),
                upper=round(
                    upper,
                    2,
                ),
                centre=round(
                    centre,
                    2,
                ),
                importance_score=score,
                historical_touches=len(
                    cluster
                ),
                strong_reactions=strong_count,
                strongest_reaction_atr=round(
                    strongest,
                    2,
                ),
                average_reaction_atr=round(
                    average,
                    2,
                ),
                first_seen_index=first_index,
                last_seen_index=last_index,
                distance_from_price=round(
                    distance,
                    2,
                ),
                distance_atr=round(
                    distance_atr,
                    2,
                ),
                state=state,
                currently_interacting=interacting,
                timeframe_role=config[
                    "role"
                ],
            )
        )

    return {
        "resistance": resistance,
        "support": support,
    }


# ============================================================================
# ZONE MERGING
# ============================================================================

def zones_overlap(
    first: HistoricalZone,
    second: HistoricalZone,
) -> bool:

    return (
        first.lower <= second.upper
        and second.lower <= first.upper
    )


def merge_two_zones(
    first: HistoricalZone,
    second: HistoricalZone,
    current_price: float,
    atr: float,
) -> HistoricalZone:

    total_touches = (
        first.historical_touches
        + second.historical_touches
    )

    total_strong = (
        first.strong_reactions
        + second.strong_reactions
    )

    weighted_centre = (
        (
            first.centre
            * first.historical_touches
        )
        + (
            second.centre
            * second.historical_touches
        )
    ) / max(
        total_touches,
        1,
    )

    lower = min(
        first.lower,
        second.lower,
    )

    upper = max(
        first.upper,
        second.upper,
    )

    strongest = max(
        first.strongest_reaction_atr,
        second.strongest_reaction_atr,
    )

    average = (
        (
            first.average_reaction_atr
            * first.historical_touches
        )
        + (
            second.average_reaction_atr
            * second.historical_touches
        )
    ) / max(
        total_touches,
        1,
    )

    first_seen = min(
        first.first_seen_index,
        second.first_seen_index,
    )

    last_seen = max(
        first.last_seen_index,
        second.last_seen_index,
    )

    distance = abs(
        current_price
        - weighted_centre
    )

    distance_atr = (
        distance / atr
        if atr > 0
        else 0.0
    )

    score = min(
        max(
            first.importance_score,
            second.importance_score,
        )
        + min(
            total_touches * 1.5,
            10.0,
        ),
        100.0,
    )

    state, interacting = (
        determine_zone_state(
            current_price,
            lower,
            upper,
            atr,
        )
    )

    return HistoricalZone(
        timeframe=first.timeframe,
        zone_type=first.zone_type,
        lower=round(
            lower,
            2,
        ),
        upper=round(
            upper,
            2,
        ),
        centre=round(
            weighted_centre,
            2,
        ),
        importance_score=round(
            score,
            2,
        ),
        historical_touches=total_touches,
        strong_reactions=total_strong,
        strongest_reaction_atr=round(
            strongest,
            2,
        ),
        average_reaction_atr=round(
            average,
            2,
        ),
        first_seen_index=first_seen,
        last_seen_index=last_seen,
        distance_from_price=round(
            distance,
            2,
        ),
        distance_atr=round(
            distance_atr,
            2,
        ),
        state=state,
        currently_interacting=interacting,
        timeframe_role=first.timeframe_role,
    )


def merge_same_type_zones(
    zones: List[HistoricalZone],
    current_price: float,
    atr: float,
    merge_distance: float,
) -> List[HistoricalZone]:

    if not zones:

        return []

    working = sorted(
        zones,
        key=lambda zone: zone.centre,
    )

    changed = True

    while changed:

        changed = False

        merged = []

        i = 0

        while i < len(working):

            current = working[i]

            if i == len(working) - 1:

                merged.append(
                    current
                )

                i += 1

                continue

            next_zone = working[i + 1]

            centre_distance = abs(
                next_zone.centre
                - current.centre
            )

            should_merge = (
                zones_overlap(
                    current,
                    next_zone,
                )
                or centre_distance
                <= merge_distance
            )

            if should_merge:

                current = merge_two_zones(
                    current,
                    next_zone,
                    current_price,
                    atr,
                )

                changed = True

                i += 2

                merged.append(
                    current
                )

            else:

                merged.append(
                    current
                )

                i += 1

        working = sorted(
            merged,
            key=lambda zone: zone.centre,
        )

    return working


# ============================================================================
# REMOVE EXCESSIVELY BROAD ZONES
# ============================================================================

def cap_zone_width(
    zone: HistoricalZone,
    atr: float,
    max_width_atr: float,
    current_price: float,
) -> HistoricalZone:

    max_width = (
        atr * max_width_atr
    )

    current_width = (
        zone.upper
        - zone.lower
    )

    if current_width <= max_width:

        return zone

    half_width = (
        max_width / 2
    )

    lower = (
        zone.centre
        - half_width
    )

    upper = (
        zone.centre
        + half_width
    )

    distance = abs(
        current_price
        - zone.centre
    )

    distance_atr = (
        distance / atr
        if atr > 0
        else 0.0
    )

    state, interacting = (
        determine_zone_state(
            current_price,
            lower,
            upper,
            atr,
        )
    )

    return HistoricalZone(
        timeframe=zone.timeframe,
        zone_type=zone.zone_type,
        lower=round(
            lower,
            2,
        ),
        upper=round(
            upper,
            2,
        ),
        centre=zone.centre,
        importance_score=zone.importance_score,
        historical_touches=zone.historical_touches,
        strong_reactions=zone.strong_reactions,
        strongest_reaction_atr=zone.strongest_reaction_atr,
        average_reaction_atr=zone.average_reaction_atr,
        first_seen_index=zone.first_seen_index,
        last_seen_index=zone.last_seen_index,
        distance_from_price=round(
            distance,
            2,
        ),
        distance_atr=round(
            distance_atr,
            2,
        ),
        state=state,
        currently_interacting=interacting,
        timeframe_role=zone.timeframe_role,
    )


# ============================================================================
# FINALIZE ZONES
# ============================================================================

def finalize_zones(
    timeframe: str,
    raw_zones: Dict[str, List[HistoricalZone]],
    current_price: float,
    atr: float,
) -> Dict[str, List[HistoricalZone]]:

    config = TIMEFRAMES[timeframe]

    resistance = merge_same_type_zones(
        raw_zones["resistance"],
        current_price,
        atr,
        atr * config["merge_atr"],
    )

    support = merge_same_type_zones(
        raw_zones["support"],
        current_price,
        atr,
        atr * config["merge_atr"],
    )

    # Keep Daily broad, but do not allow opposing
    # zones to become enormous.
    max_width_atr = (
        0.60
        if timeframe == "Daily"
        else 0.45
        if timeframe == "4H"
        else 0.32
        if timeframe == "1H"
        else 0.25
    )

    resistance = [
        cap_zone_width(
            zone,
            atr,
            max_width_atr,
            current_price,
        )
        for zone in resistance
    ]

    support = [
        cap_zone_width(
            zone,
            atr,
            max_width_atr,
            current_price,
        )
        for zone in support
    ]

    resistance.sort(
        key=lambda zone: (
            zone.distance_from_price,
            -zone.importance_score,
        )
    )

    support.sort(
        key=lambda zone: (
            zone.distance_from_price,
            -zone.importance_score,
        )
    )

    return {
        "resistance": resistance[
            :config["max_zones"]
        ],
        "support": support[
            :config["max_zones"]
        ],
    }


# ============================================================================
# BUILD TIMEFRAME MAP
# ============================================================================

def analyze_timeframe(
    timeframe: str,
    candles: List[Dict[str, Any]],
    current_price: float,
) -> Dict[str, Any]:

    cleaned = clean_candles(
        candles
    )

    atr = calculate_atr(
        cleaned
    )

    raw = build_raw_zones(
        timeframe,
        candles,
        current_price,
    )

    zones = finalize_zones(
        timeframe,
        raw,
        current_price,
        atr,
    )

    nearest_resistance = (
        zones["resistance"][0]
        if zones["resistance"]
        else None
    )

    nearest_support = (
        zones["support"][0]
        if zones["support"]
        else None
    )

    return {
        "timeframe": timeframe,
        "role": TIMEFRAMES[timeframe]["role"],
        "atr": round(
            atr,
            2,
        ),
        "resistance_zones": [
            asdict(zone)
            for zone in zones[
                "resistance"
            ]
        ],
        "support_zones": [
            asdict(zone)
            for zone in zones[
                "support"
            ]
        ],
        "nearest_resistance": (
            asdict(
                nearest_resistance
            )
            if nearest_resistance
            else None
        ),
        "nearest_support": (
            asdict(
                nearest_support
            )
            if nearest_support
            else None
        ),
    }


# ============================================================================
# REACTION CONTEXT
# ============================================================================

def detect_recent_reaction(
    candles: List[Dict[str, Any]],
    zone: Dict[str, Any],
) -> Dict[str, Any]:

    cleaned = clean_candles(
        candles
    )

    if len(cleaned) < 3:

        return {
            "detected": False,
            "direction": None,
            "reason": "Not enough completed candles",
        }

    recent = cleaned[-6:]

    touched = False
    bullish = False
    bearish = False

    for candle in recent:

        high = candle_high(candle)
        low = candle_low(candle)
        open_price = candle_open(candle)
        close = candle_close(candle)

        overlaps = (
            high >= zone["lower"]
            and low <= zone["upper"]
        )

        if not overlaps:

            continue

        touched = True

        if zone["zone_type"] == "SUPPORT":

            if (
                close > open_price
                and close >= zone["centre"]
            ):

                bullish = True

        if zone["zone_type"] == "RESISTANCE":

            if (
                close < open_price
                and close <= zone["centre"]
            ):

                bearish = True

    if bullish:

        return {
            "detected": True,
            "direction": "BULLISH",
            "reason": (
                "Recent bullish reaction "
                "from historical support"
            ),
        }

    if bearish:

        return {
            "detected": True,
            "direction": "BEARISH",
            "reason": (
                "Recent bearish reaction "
                "from historical resistance"
            ),
        }

    if touched:

        return {
            "detected": True,
            "direction": "NEUTRAL",
            "reason": (
                "Price interacting with "
                "historical zone"
            ),
        }

    return {
        "detected": False,
        "direction": None,
        "reason": "No recent reaction",
    }


# ============================================================================
# BUILD FULL HISTORICAL MAP
# ============================================================================

def build_historical_map(
    snapshot: Dict[str, Any],
) -> Dict[str, Any]:

    current_price = safe_float(
        snapshot.get(
            "current_price",
            {},
        ).get("bid")
    )

    if current_price <= 0:

        raise ValueError(
            "Invalid current price."
        )

    timeframe_results = {}

    for timeframe in TIMEFRAMES:

        timeframe_results[
            timeframe
        ] = analyze_timeframe(
            timeframe,
            snapshot.get(
                timeframe,
                [],
            ),
            current_price,
        )

    # ---------------------------------------------------------
    # M30 / M15 AGAINST HIGHER-TIMEFRAME ZONES
    # ---------------------------------------------------------

    reactions = []

    for source_timeframe in [
        "Daily",
        "4H",
        "1H",
    ]:

        source = timeframe_results[
            source_timeframe
        ]

        candidates = []

        if source[
            "nearest_resistance"
        ]:

            candidates.append(
                source[
                    "nearest_resistance"
                ]
            )

        if source[
            "nearest_support"
        ]:

            candidates.append(
                source[
                    "nearest_support"
                ]
            )

        for zone in candidates:

            for reaction_tf in [
                "M30",
                "M15",
            ]:

                reaction = (
                    detect_recent_reaction(
                        snapshot.get(
                            reaction_tf,
                            [],
                        ),
                        zone,
                    )
                )

                reactions.append(
                    {
                        "source_timeframe":
                            source_timeframe,

                        "reaction_timeframe":
                            reaction_tf,

                        "zone_type":
                            zone["zone_type"],

                        "zone_lower":
                            zone["lower"],

                        "zone_upper":
                            zone["upper"],

                        "zone_centre":
                            zone["centre"],

                        "zone_importance":
                            zone[
                                "importance_score"
                            ],

                        "zone_state":
                            zone["state"],

                        "reaction":
                            reaction,
                    }
                )

    return {
        "market": snapshot.get(
            "market",
            MARKET,
        ),
        "symbol": snapshot.get(
            "symbol",
            "NAS100.a",
        ),
        "source": snapshot.get(
            "source",
            "Pepperstone MT5",
        ),
        "timestamp_utc": snapshot.get(
            "timestamp_utc"
        ),
        "current_price": current_price,
        "timeframes": timeframe_results,
        "lower_timeframe_reactions":
            reactions,
        "trade_permission":
            "NOT DECIDED BY KEY LEVEL ENGINE",
    }


# ============================================================================
# REPORTING
# ============================================================================

def print_zone(
    zone: Optional[Dict[str, Any]],
    title: str,
) -> None:

    if not zone:

        print(
            f"{title}: NONE"
        )

        return

    print(
        f"{title}: "
        f"{zone['lower']:.2f}-"
        f"{zone['upper']:.2f}"
    )

    print(
        f"  Centre: "
        f"{zone['centre']:.2f}"
    )

    print(
        f"  State: "
        f"{zone['state']}"
    )

    print(
        f"  Distance: "
        f"{zone['distance_from_price']:.2f} "
        f"({zone['distance_atr']:.2f} ATR)"
    )

    print(
        f"  Importance: "
        f"{zone['importance_score']:.2f}/100"
    )

    print(
        f"  Historical Touches: "
        f"{zone['historical_touches']}"
    )

    print(
        f"  Strong Reactions: "
        f"{zone['strong_reactions']}"
    )

    print(
        f"  Strongest Reaction: "
        f"{zone['strongest_reaction_atr']:.2f} ATR"
    )

    print(
        f"  Average Reaction: "
        f"{zone['average_reaction_atr']:.2f} ATR"
    )

    print(
        f"  Currently Interacting: "
        f"{zone['currently_interacting']}"
    )


def print_timeframe_report(
    timeframe: str,
    result: Dict[str, Any],
) -> None:

    print()
    print("=" * 72)

    print(
        f"{timeframe.upper()} "
        f"HISTORICAL PRICE MAP"
    )

    print("=" * 72)

    print(
        f"Role: "
        f"{result['role']}"
    )

    print(
        f"ATR: "
        f"{result['atr']:.2f}"
    )

    print()

    print_zone(
        result[
            "nearest_resistance"
        ],
        f"Nearest {timeframe} RESISTANCE",
    )

    print()

    print_zone(
        result[
            "nearest_support"
        ],
        f"Nearest {timeframe} SUPPORT",
    )

    print()

    print(
        f"Historical {timeframe} "
        f"Resistance Zones: "
        f"{len(result['resistance_zones'])}"
    )

    print(
        f"Historical {timeframe} "
        f"Support Zones: "
        f"{len(result['support_zones'])}"
    )


def print_reaction_context(
    reactions: List[Dict[str, Any]],
) -> None:

    print()
    print("=" * 72)
    print(
        "M30 / M15 REACTION CONTEXT"
    )
    print("=" * 72)

    for item in reactions:

        reaction = item[
            "reaction"
        ]

        print()

        print(
            f"{item['source_timeframe']} "
            f"{item['zone_type']} "
            f"-> "
            f"{item['reaction_timeframe']}"
        )

        print(
            f"Zone: "
            f"{item['zone_lower']:.2f}-"
            f"{item['zone_upper']:.2f}"
        )

        print(
            f"Centre: "
            f"{item['zone_centre']:.2f}"
        )

        print(
            f"Importance: "
            f"{item['zone_importance']:.2f}/100"
        )

        print(
            f"Zone State: "
            f"{item['zone_state']}"
        )

        print(
            f"Reaction Detected: "
            f"{reaction['detected']}"
        )

        print(
            f"Reaction Direction: "
            f"{reaction['direction']}"
        )

        print(
            f"Reason: "
            f"{reaction['reason']}"
        )


# ============================================================================
# PUBLIC API
# ============================================================================

def analyze_market(
    snapshot: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:

    if snapshot is None:

        from data.mt5_market_data import get_market_snapshot

        snapshot = get_market_snapshot()

    return build_historical_map(
        snapshot
    )


def print_historical_map(
    historical_map: Dict[str, Any],
) -> None:

    print()
    print("=" * 72)
    print(
        "AI TRADING CITY"
    )
    print(
        "HISTORICAL KEY-LEVEL ENGINE V5"
    )
    print("=" * 72)

    print()

    print(
        f"Market: "
        f"{historical_map['market']}"
    )

    print(
        f"Symbol: "
        f"{historical_map['symbol']}"
    )

    print(
        f"Source: "
        f"{historical_map['source']}"
    )

    print(
        f"Current Price: "
        f"{historical_map['current_price']:.2f}"
    )

    print()

    print(
        "TOP-DOWN MAP"
    )

    print(
        "Daily -> 4H -> 1H -> M30/M15 -> 5M"
    )

    print(
        "Daily = major historical map"
    )

    print(
        "4H = major structure"
    )

    print(
        "1H = active refinement"
    )

    print(
        "M30/M15 = reaction context"
    )

    print(
        "5M = entry confirmation"
    )

    for timeframe in [
        "Daily",
        "4H",
        "1H",
        "M30",
        "M15",
    ]:

        print_timeframe_report(
            timeframe,
            historical_map[
                "timeframes"
            ][timeframe],
        )

    print_reaction_context(
        historical_map[
            "lower_timeframe_reactions"
        ]
    )

    print()
    print("=" * 72)
    print(
        "TRADE PERMISSION"
    )
    print("=" * 72)

    print(
        "NOT DECIDED BY THIS ENGINE"
    )

    print(
        "Historical levels provide context only."
    )

    print(
        "The hard 4H + 1H + 15M trend gate "
        "remains separate."
    )

    print()
    print("=" * 72)
    print(
        "HISTORICAL KEY-LEVEL ENGINE V5 COMPLETE"
    )
    print("=" * 72)


# ============================================================================
# STANDALONE TEST
# ============================================================================

if __name__ == "__main__":

    from data.mt5_market_data import get_market_snapshot

    snapshot = get_market_snapshot()

    historical_map = analyze_market(
        snapshot
    )

    print_historical_map(
        historical_map
    )