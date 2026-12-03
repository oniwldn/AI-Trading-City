"""
AI TRADING CITY
LOOK-AHEAD ENGINE V4.3

Purpose:
    Build future trade scenarios from historical price structure.

Architecture:
    Historical Zone
        ↓
    Historical Swing / Reaction Cluster
        ↓
    Proposed Limit Entry
        ↓
    Structural Invalidation
        ↓
    Stop-Loss Breathing Buffer
        ↓
    3R Objective
        ↓
    Next Meaningful Opposing Level
        ↓
    Take-Profit Breathing Buffer
        ↓
    Projected RR

IMPORTANT:
    This engine DOES NOT place live orders.
    This engine DOES NOT grant final trade permission.
    This engine prepares future scenarios only.

Trading philosophy:
    The City should look ahead rather than chase price.

    V4 upgrades the scenario map with precision reaction clustering and
    direction-aware zone states. Historical structure still determines the
    stop first; RR never moves the stop closer just to manufacture a better
    number.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
import math

from data.mt5_market_data import get_market_snapshot
from agents.key_level_engine import analyze_market as analyze_historical_map


# ============================================================
# CONFIGURATION
# ============================================================

ENGINE_NAME = "LOOK-AHEAD ENGINE V4.5"

MARKET = "XAU/USD"

HTF_TIMEFRAMES = ["Daily", "4H", "1H"]

SWING_TIMEFRAMES = ["Daily", "4H", "1H"]

PIVOT_LEFT = 2
PIVOT_RIGHT = 2

MAX_ZONE_CANDLES = 250

# XAU/USD scale (2026-12-03): NQ1! 3.0 points x 0.147781 = $0.44.
# ATR multiplier dominates anyway.
MIN_STOP_BUFFER_POINTS = 0.44

STOP_BUFFER_ATR_MULTIPLIER = 0.10

# XAU/USD scale (2026-12-03): NQ1! 2.0 points x 0.147781 = $0.30.
MIN_TP_BUFFER_POINTS = 0.30
TP_BUFFER_ATR_MULTIPLIER = 0.05

PREFERRED_RR = 3.0

MIN_ACCEPTABLE_RR = 2.5
MAX_PREFERRED_RR = 4.5

# Tighter than V3 to prevent broad pivot chaining.
PIVOT_CLUSTER_ATR_MULTIPLIER = 0.05

# Secondary protection against oversized reaction clusters.
MAX_REACTION_CLUSTER_SPAN_ATR_MULTIPLIER = 0.10

# Recent candles used to determine whether a zone has already
# been interacted with.
ZONE_INTERACTION_LOOKBACK = 20

MAX_SCENARIOS = 10

# Maximum distance allowed between current price and proposed
# limit entry, measured in the historical swing ATR. This keeps
# the Look-Ahead Engine focused on realistically reachable future
# areas rather than very distant historical levels.
MAX_ENTRY_DISTANCE_ATR = 6.0


# ============================================================
# GENERIC HELPERS
# ============================================================

def candle_value(
    candle: Dict[str, Any],
    key: str,
    default: Optional[float] = None,
) -> Optional[float]:

    aliases = {
        "open": ["open", "o"],
        "high": ["high", "h"],
        "low": ["low", "l"],
        "close": ["close", "c"],
        "time": ["time", "timestamp", "datetime"],
    }

    keys = aliases.get(key, [key])

    for candidate in keys:
        if candidate not in candle:
            continue

        value = candle[candidate]

        if value is None:
            continue

        if key == "time":
            return value

        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    return default


def safe_float(
    value: Any,
    default: float = 0.0,
) -> float:

    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def extract_current_price(snapshot: Dict[str, Any]) -> float:
    """Return the live bid price from supported MT5 snapshot formats."""

    if not isinstance(snapshot, dict):
        return 0.0

    # Preferred: top-level bid.
    value = safe_float(snapshot.get("bid"))
    if value > 0:
        return value

    # Existing MT5 snapshot format:
    # current_price = {"bid": ..., "ask": ...}
    current_price = snapshot.get("current_price")

    if isinstance(current_price, dict):
        value = safe_float(current_price.get("bid"))
        if value > 0:
            return value

        value = safe_float(current_price.get("price"))
        if value > 0:
            return value

        value = safe_float(current_price.get("value"))
        if value > 0:
            return value

    # Scalar current_price fallback.
    value = safe_float(current_price)
    if value > 0:
        return value

    # Final fallback: ask.
    value = safe_float(snapshot.get("ask"))
    if value > 0:
        return value

    return 0.0


def round_price(
    value: Optional[float],
) -> Optional[float]:

    if value is None:
        return None

    return round(float(value), 2)


def distance(
    a: float,
    b: float,
) -> float:

    return abs(float(a) - float(b))


def direction_from_side(
    side: str,
) -> str:

    return "LONG" if side.upper() == "LONG" else "SHORT"


def get_timeframe_data(
    historical_map: Dict[str, Any],
    timeframe: str,
) -> Dict[str, Any]:
    """Return timeframe data from supported historical-map schemas.

    The Key-Level Engine stores timeframe data under:
        historical_map["timeframes"][timeframe]

    Older Look-Ahead versions expected the timeframe keys directly under
    historical_map. Support both forms so the Look-Ahead Engine stays
    compatible with the actual Historical Map output.
    """
    if not isinstance(historical_map, dict):
        return {}

    direct = historical_map.get(timeframe)
    if isinstance(direct, dict):
        return direct

    timeframes = historical_map.get("timeframes")
    if isinstance(timeframes, dict):
        nested = timeframes.get(timeframe)
        if isinstance(nested, dict):
            return nested

    return {}


def get_zone_list(
    timeframe_data: Dict[str, Any],
    zone_type: str,
) -> List[Dict[str, Any]]:
    """Return historical zones using the current Key-Level Engine schema."""
    if not isinstance(timeframe_data, dict):
        return []

    if zone_type.lower() == "support":
        keys = ["support_zones", "support"]
    else:
        keys = ["resistance_zones", "resistance"]

    for key in keys:
        zones = timeframe_data.get(key)
        if isinstance(zones, list):
            return [zone for zone in zones if isinstance(zone, dict)]

    return []


def zone_metric(
    zone: Dict[str, Any],
    metric: str,
    default: float = 0.0,
) -> float:
    """Read historical-zone metrics across Key-Level Engine schemas."""
    aliases = {
        "importance": ["importance", "importance_score"],
        "touches": ["touches", "historical_touches"],
        "strong_reactions": ["strong_reactions"],
    }

    for key in aliases.get(metric, [metric]):
        if key in zone:
            try:
                return float(zone[key])
            except (TypeError, ValueError):
                continue

    return default


# ============================================================
# ATR
# ============================================================

def calculate_atr(
    candles: List[Dict[str, Any]],
    period: int = 14,
) -> float:

    if len(candles) < 2:
        return 0.0

    true_ranges: List[float] = []

    start = max(
        1,
        len(candles) - period,
    )

    for index in range(start, len(candles)):

        current = candles[index]
        previous = candles[index - 1]

        high = candle_value(
            current,
            "high",
        )

        low = candle_value(
            current,
            "low",
        )

        previous_close = candle_value(
            previous,
            "close",
        )

        if (
            high is None
            or low is None
            or previous_close is None
        ):
            continue

        tr = max(
            high - low,
            abs(high - previous_close),
            abs(low - previous_close),
        )

        true_ranges.append(tr)

    if not true_ranges:
        return 0.0

    return sum(true_ranges) / len(true_ranges)


# ============================================================
# PIVOT DETECTION
# ============================================================

def is_pivot_high(
    candles: List[Dict[str, Any]],
    index: int,
    left: int = PIVOT_LEFT,
    right: int = PIVOT_RIGHT,
) -> bool:

    if (
        index < left
        or index + right >= len(candles)
    ):
        return False

    current_high = candle_value(
        candles[index],
        "high",
    )

    if current_high is None:
        return False

    for offset in range(
        1,
        left + 1,
    ):

        value = candle_value(
            candles[index - offset],
            "high",
        )

        if (
            value is None
            or current_high <= value
        ):
            return False

    for offset in range(
        1,
        right + 1,
    ):

        value = candle_value(
            candles[index + offset],
            "high",
        )

        if (
            value is None
            or current_high <= value
        ):
            return False

    return True


def is_pivot_low(
    candles: List[Dict[str, Any]],
    index: int,
    left: int = PIVOT_LEFT,
    right: int = PIVOT_RIGHT,
) -> bool:

    if (
        index < left
        or index + right >= len(candles)
    ):
        return False

    current_low = candle_value(
        candles[index],
        "low",
    )

    if current_low is None:
        return False

    for offset in range(
        1,
        left + 1,
    ):

        value = candle_value(
            candles[index - offset],
            "low",
        )

        if (
            value is None
            or current_low >= value
        ):
            return False

    for offset in range(
        1,
        right + 1,
    ):

        value = candle_value(
            candles[index + offset],
            "low",
        )

        if (
            value is None
            or current_low >= value
        ):
            return False

    return True


# ============================================================
# HISTORICAL SWING EXTRACTION
# ============================================================

def get_zone_candles(
    snapshot: Dict[str, Any],
    timeframe: str,
) -> List[Dict[str, Any]]:

    candles = snapshot.get(
        timeframe,
        [],
    )

    if not isinstance(candles, list):
        return []

    cleaned = [
        candle
        for candle in candles
        if isinstance(candle, dict)
    ]

    if len(cleaned) > MAX_ZONE_CANDLES:
        cleaned = cleaned[
            -MAX_ZONE_CANDLES:
        ]

    return cleaned


def find_zone_pivots(
    candles: List[Dict[str, Any]],
    lower: float,
    upper: float,
) -> Dict[str, List[Dict[str, Any]]]:

    highs: List[Dict[str, Any]] = []
    lows: List[Dict[str, Any]] = []

    if len(candles) < (
        PIVOT_LEFT
        + PIVOT_RIGHT
        + 1
    ):
        return {
            "highs": highs,
            "lows": lows,
        }

    for index in range(
        len(candles)
    ):

        high = candle_value(
            candles[index],
            "high",
        )

        low = candle_value(
            candles[index],
            "low",
        )

        if high is None or low is None:
            continue

        if (
            lower <= high <= upper
            and is_pivot_high(
                candles,
                index,
            )
        ):

            highs.append(
                {
                    "index": index,
                    "price": high,
                    "time": candle_value(
                        candles[index],
                        "time",
                    ),
                }
            )

        if (
            lower <= low <= upper
            and is_pivot_low(
                candles,
                index,
            )
        ):

            lows.append(
                {
                    "index": index,
                    "price": low,
                    "time": candle_value(
                        candles[index],
                        "time",
                    ),
                }
            )

    return {
        "highs": highs,
        "lows": lows,
    }


# ============================================================
# PRECISION PIVOT CLUSTERING
# ============================================================

def cluster_prices(
    pivots: List[Dict[str, Any]],
    atr: float,
) -> List[Dict[str, Any]]:

    if not pivots:
        return []

    sorted_pivots = sorted(
        pivots,
        key=lambda item: item["price"],
    )

    adjacency_tolerance = max(
        MIN_STOP_BUFFER_POINTS,
        atr * PIVOT_CLUSTER_ATR_MULTIPLIER,
    )

    max_cluster_span = max(
        adjacency_tolerance,
        atr * MAX_REACTION_CLUSTER_SPAN_ATR_MULTIPLIER,
    )

    raw_clusters: List[
        List[Dict[str, Any]]
    ] = []

    for pivot in sorted_pivots:

        if not raw_clusters:
            raw_clusters.append(
                [pivot]
            )
            continue

        previous_cluster = raw_clusters[-1]

        previous_price = safe_float(
            previous_cluster[-1]["price"]
        )

        candidate_price = safe_float(
            pivot["price"]
        )

        current_lower = safe_float(
            previous_cluster[0]["price"]
        )

        adjacent_gap = abs(
            candidate_price
            - previous_price
        )

        candidate_span = (
            candidate_price
            - current_lower
        )

        if (
            adjacent_gap
            <= adjacency_tolerance
            and candidate_span
            <= max_cluster_span
        ):

            previous_cluster.append(
                pivot
            )

        else:

            raw_clusters.append(
                [pivot]
            )

    result: List[
        Dict[str, Any]
    ] = []

    for cluster_index, cluster in enumerate(
        raw_clusters,
        start=1,
    ):

        prices = [
            safe_float(
                item["price"]
            )
            for item in cluster
        ]

        lower = min(prices)
        upper = max(prices)

        centre = (
            sum(prices)
            / len(prices)
        )

        primary = min(
            cluster,
            key=lambda item: abs(
                safe_float(
                    item["price"]
                )
                - centre
            ),
        )

        recency = max(
            [
                safe_float(
                    item.get(
                        "index",
                        0,
                    )
                )
                for item in cluster
            ],
            default=0.0,
        )

        result.append(
            {
                "cluster_id":
                    f"C{cluster_index}",

                "lower":
                    lower,

                "upper":
                    upper,

                "centre":
                    centre,

                "range_points":
                    upper - lower,

                "primary_price":
                    centre,

                "primary_pivot_price":
                    safe_float(
                        primary["price"]
                    ),

                "touches":
                    len(cluster),

                "recency":
                    recency,

                "pivots":
                    cluster,
            }
        )

    result.sort(
        key=lambda cluster: (
            cluster["touches"],
            cluster["recency"],
            -cluster["range_points"],
        ),
        reverse=True,
    )

    return result

# ============================================================
# HISTORICAL SWING MAPPER
# ============================================================

def map_historical_swings(
    snapshot: Dict[str, Any],
    timeframe: str,
    zone: Dict[str, Any],
    side: str,
) -> Dict[str, Any]:

    candles = get_zone_candles(
        snapshot,
        timeframe,
    )

    lower = safe_float(
        zone.get("lower")
    )

    upper = safe_float(
        zone.get("upper")
    )

    if lower <= 0 or upper <= 0 or lower >= upper:
        return {
            "detected": False,
            "primary_price": None,
            "primary_cluster": None,
            "clusters": [],
            "pivot_count": 0,
            "touches": 0,
            "atr": 0.0,
            "reason":
                "Invalid historical zone.",
        }

    atr = calculate_atr(
        candles
    )

    pivots = find_zone_pivots(
        candles,
        lower,
        upper,
    )

    if side.upper() == "LONG":
        relevant_pivots = pivots["lows"]
    else:
        relevant_pivots = pivots["highs"]

    clusters = cluster_prices(
        relevant_pivots,
        atr,
    )

    if not clusters:

        fallback_price = (
            lower + upper
        ) / 2.0

        return {
            "detected": False,
            "primary_price":
                fallback_price,
            "primary_cluster": None,
            "clusters": [],
            "pivot_count": 0,
            "touches": 0,
            "atr": atr,
            "reason":
                "No qualifying historical pivots. "
                "Using historical zone centre.",
        }

    # --------------------------------------------------------
    # PRIMARY CLUSTER SELECTION
    #
    # Strength comes first.
    # If clusters are similarly strong, the one closest to
    # the historical zone centre is preferred.
    # --------------------------------------------------------

    zone_centre = (
        lower + upper
    ) / 2.0

    max_touches = max(
        cluster["touches"]
        for cluster in clusters
    )

    def primary_score(
        cluster: Dict[str, Any]
    ) -> Tuple[float, float, float]:

        touch_strength = (
            cluster["touches"]
            / max(
                1,
                max_touches
            )
        )

        centre_distance = abs(
            cluster["centre"]
            - zone_centre
        )

        return (
            touch_strength,
            -centre_distance,
            cluster["recency"],
        )

    primary_cluster = max(
        clusters,
        key=primary_score,
    )

    primary_price = safe_float(
        primary_cluster[
            "primary_pivot_price"
        ]
    )

    # --------------------------------------------------------
    # ADD STRENGTH RANKING
    # --------------------------------------------------------

    ranked_clusters = []

    for cluster in clusters:

        cluster_copy = dict(
            cluster
        )

        cluster_copy[
            "distance_to_zone_centre"
        ] = abs(
            cluster_copy["centre"]
            - zone_centre
        )

        cluster_copy[
            "strength_score"
        ] = (
            cluster_copy["touches"] * 10.0
            + cluster_copy["recency"] * 0.01
            - cluster_copy[
                "distance_to_zone_centre"
            ] * 0.001
        )

        ranked_clusters.append(
            cluster_copy
        )

    ranked_clusters.sort(
        key=lambda item: (
            item["touches"],
            item["recency"],
            -item[
                "distance_to_zone_centre"
            ],
        ),
        reverse=True,
    )

    return {
        "detected": True,

        "primary_price":
            primary_price,

        "primary_cluster":
            primary_cluster,

        "clusters":
            ranked_clusters,

        "pivot_count":
            len(relevant_pivots),

        "touches":
            primary_cluster["touches"],

        "atr":
            atr,

        "reason":
            "Historical reaction clusters detected.",
    }


# ============================================================
# ZONE INTERACTION DETECTION
# ============================================================

def candle_intersects_zone(
    candle: Dict[str, Any],
    lower: float,
    upper: float,
) -> bool:

    high = candle_value(
        candle,
        "high",
    )

    low = candle_value(
        candle,
        "low",
    )

    if high is None or low is None:
        return False

    return (
        high >= lower
        and low <= upper
    )


def zone_was_recently_interacted(
    candles: List[Dict[str, Any]],
    lower: float,
    upper: float,
    lookback: int = ZONE_INTERACTION_LOOKBACK,
) -> bool:

    if not candles:
        return False

    recent = candles[
        -lookback:
    ]

    for candle in recent:

        if candle_intersects_zone(
            candle,
            lower,
            upper,
        ):
            return True

    return False


# ============================================================
# DIRECTION-AWARE ZONE STATE ENGINE
# ============================================================

def determine_state(
    current_price: float,
    lower: float,
    upper: float,
    side: str,
    candles: Optional[
        List[Dict[str, Any]]
    ] = None,
) -> Dict[str, Any]:

    side = side.upper()

    width = max(
        upper - lower,
        MIN_STOP_BUFFER_POINTS,
    )

    candles = candles or []

    interacted = (
        zone_was_recently_interacted(
            candles,
            lower,
            upper,
        )
    )

    # ========================================================
    # LONG / SUPPORT
    # ========================================================

    if side == "LONG":

        # Price has broken underneath support.
        if current_price < lower:

            return {
                "state":
                    "INVALIDATED",

                "reason":
                    "Current price is below "
                    "the historical support zone."
            }

        # Price is currently inside support.
        if (
            lower
            <= current_price
            <= upper
        ):

            return {
                "state":
                    "ACTIVE",

                "reason":
                    "Current price is inside "
                    "the historical support zone."
            }

        # Price is above support.
        #
        # Price is above support. A previous interaction does NOT
        # invalidate the historical level. The Look-Ahead Engine
        # is specifically looking for future retests of structurally
        # valid historical zones. Recent interaction is therefore
        # informational only; structural failure is handled above.
        if current_price > upper:

            distance_from_zone = (
                current_price - upper
            )

            if distance_from_zone <= width:

                return {
                    "state":
                        "APPROACHING",

                    "reason":
                        "Price is above support and "
                        "within one zone width."
                }

            return {
                "state":
                    "FUTURE",

                "reason":
                    "Historical support remains below "
                    "current price as a future limit area."
            }

    # ========================================================
    # SHORT / RESISTANCE
    # ========================================================

    if side == "SHORT":

        # Price has broken above resistance.
        if current_price > upper:

            return {
                "state":
                    "INVALIDATED",

                "reason":
                    "Current price is above "
                    "the historical resistance zone."
            }

        # Price is currently inside resistance.
        if (
            lower
            <= current_price
            <= upper
        ):

            return {
                "state":
                    "ACTIVE",

                "reason":
                    "Current price is inside "
                    "the historical resistance zone."
            }

        # Price is below resistance. A previous interaction does NOT
        # invalidate the historical level. The zone remains a valid
        # future retest area until price breaks above it.
        if current_price < lower:

            distance_from_zone = (
                lower - current_price
            )

            if distance_from_zone <= width:

                return {
                    "state":
                        "APPROACHING",

                    "reason":
                        "Price is below resistance and "
                        "within one zone width."
                }

            return {
                "state":
                    "FUTURE",

                "reason":
                    "Historical resistance remains above "
                    "current price as a future limit area."
            }

    return {
        "state":
            "INVALIDATED",

        "reason":
            "Unable to establish a valid directional state."
    }


# ============================================================
# STOP-LOSS BUFFER
# ============================================================

def calculate_stop_buffer(
    atr: float,
) -> float:

    return max(
        MIN_STOP_BUFFER_POINTS,
        atr * STOP_BUFFER_ATR_MULTIPLIER,
    )


# ============================================================
# STRUCTURAL STOP
# ============================================================

def calculate_structural_stop(
    side: str,
    entry: float,
    zone: Dict[str, Any],
    swing_map: Dict[str, Any],
    snapshot: Dict[str, Any],
) -> Dict[str, Any]:

    side = side.upper()

    zone_lower = safe_float(
        zone.get("lower")
    )

    zone_upper = safe_float(
        zone.get("upper")
    )

    swing_cluster = (
        swing_map.get(
            "primary_cluster"
        )
    )

    atr = safe_float(
        swing_map.get(
            "atr",
            0.0,
        )
    )

    buffer = calculate_stop_buffer(
        atr
    )

    # --------------------------------------------------------
    # LONG
    #
    # Structural invalidation is below the deepest relevant
    # support structure.
    # --------------------------------------------------------

    if side == "LONG":

        structural_candidates = [
            zone_lower
        ]

        if swing_cluster:

            structural_candidates.append(
                safe_float(
                    swing_cluster.get(
                        "lower",
                        zone_lower,
                    )
                )
            )

        invalidation = min(
            structural_candidates
        )

        final_stop = (
            invalidation - buffer
        )

        # Safety check.
        if final_stop >= entry:

            final_stop = (
                entry
                - max(
                    buffer,
                    MIN_STOP_BUFFER_POINTS,
                )
            )

        return {
            "invalidation":
                invalidation,

            "buffer":
                buffer,

            "stop":
                final_stop,

            "atr":
                atr,

            "reason":
                "LONG stop placed beyond structural "
                "support invalidation with breathing room.",
        }

    # --------------------------------------------------------
    # SHORT
    #
    # Structural invalidation is above the highest relevant
    # resistance structure.
    # --------------------------------------------------------

    structural_candidates = [
        zone_upper
    ]

    if swing_cluster:

        structural_candidates.append(
            safe_float(
                swing_cluster.get(
                    "upper",
                    zone_upper,
                )
            )
        )

    invalidation = max(
        structural_candidates
    )

    final_stop = (
        invalidation + buffer
    )

    # Safety check.
    if final_stop <= entry:

        final_stop = (
            entry
            + max(
                buffer,
                MIN_STOP_BUFFER_POINTS,
            )
        )

    return {
        "invalidation":
            invalidation,

        "buffer":
            buffer,

        "stop":
            final_stop,

        "atr":
            atr,

        "reason":
            "SHORT stop placed beyond structural "
            "resistance invalidation with breathing room.",
    }


# ============================================================
# HISTORICAL OPPOSING LEVELS
# ============================================================

def collect_historical_levels(
    historical_map: Dict[str, Any],
    side: str,
) -> List[Dict[str, Any]]:

    side = side.upper()

    levels: List[
        Dict[str, Any]
    ] = []

    for timeframe in HTF_TIMEFRAMES:

        timeframe_data = get_timeframe_data(
            historical_map,
            timeframe,
        )

        if not isinstance(
            timeframe_data,
            dict,
        ):
            continue

        # ----------------------------------------------------
        # LONG:
        # We are buying support, therefore resistance is the
        # opposing level.
        # ----------------------------------------------------

        if side == "LONG":

            zones = get_zone_list(
                timeframe_data,
                "resistance",
            )

            zone_type = "RESISTANCE"

            for zone in zones:

                if not isinstance(
                    zone,
                    dict,
                ):
                    continue

                lower = safe_float(
                    zone.get("lower")
                )

                upper = safe_float(
                    zone.get("upper")
                )

                if (
                    lower <= 0
                    or upper <= 0
                    or lower >= upper
                ):
                    continue

                levels.append(
                    {
                        "timeframe":
                            timeframe,

                        "type":
                            zone_type,

                        "lower":
                            lower,

                        "upper":
                            upper,

                        "centre":
                            (
                                lower + upper
                            ) / 2.0,

                        # LONG TP should be before resistance.
                        "level":
                            upper,

                        "importance":
                            zone_metric(
                                zone,
                                "importance",
                            ),

                        "touches":
                            zone_metric(
                                zone,
                                "touches",
                            ),

                        "strong_reactions":
                            zone_metric(
                                zone,
                                "strong_reactions",
                            ),
                    }
                )

        # ----------------------------------------------------
        # SHORT:
        # We are selling resistance, therefore support is the
        # opposing level.
        # ----------------------------------------------------

        else:

            zones = get_zone_list(
                timeframe_data,
                "support",
            )

            zone_type = "SUPPORT"

            for zone in zones:

                if not isinstance(
                    zone,
                    dict,
                ):
                    continue

                lower = safe_float(
                    zone.get("lower")
                )

                upper = safe_float(
                    zone.get("upper")
                )

                if (
                    lower <= 0
                    or upper <= 0
                    or lower >= upper
                ):
                    continue

                levels.append(
                    {
                        "timeframe":
                            timeframe,

                        "type":
                            zone_type,

                        "lower":
                            lower,

                        "upper":
                            upper,

                        "centre":
                            (
                                lower + upper
                            ) / 2.0,

                        # SHORT TP should be before support.
                        "level":
                            lower,

                        "importance":
                            zone_metric(
                                zone,
                                "importance",
                            ),

                        "touches":
                            zone_metric(
                                zone,
                                "touches",
                            ),

                        "strong_reactions":
                            zone_metric(
                                zone,
                                "strong_reactions",
                            ),
                    }
                )

    return levels
# ============================================================
# CURRENT RANGE LEVELS
# ============================================================

def get_current_range_levels(
    snapshot: Dict[str, Any],
) -> List[Dict[str, Any]]:

    candles = get_zone_candles(
        snapshot,
        "5M",
    )

    if not candles:
        return []

    highs = [
        candle_value(
            candle,
            "high",
        )
        for candle in candles
    ]

    lows = [
        candle_value(
            candle,
            "low",
        )
        for candle in candles
    ]

    highs = [
        value
        for value in highs
        if value is not None
    ]

    lows = [
        value
        for value in lows
        if value is not None
    ]

    if not highs or not lows:
        return []

    return [
        {
            "timeframe":
                "5M",

            "type":
                "SESSION_PROXY_HIGH",

            "level":
                max(highs),

            "importance":
                0.0,

            "touches":
                0.0,

            "strong_reactions":
                0.0,
        },
        {
            "timeframe":
                "5M",

            "type":
                "SESSION_PROXY_LOW",

            "level":
                min(lows),

            "importance":
                0.0,

            "touches":
                0.0,

            "strong_reactions":
                0.0,
        },
    ]


# ============================================================
# HISTORICAL PIVOT TARGETS
# ============================================================

def collect_pivot_targets(
    snapshot: Dict[str, Any],
    side: str,
) -> List[Dict[str, Any]]:

    side = side.upper()

    targets: List[
        Dict[str, Any]
    ] = []

    # These are deliberately lower than the main historical
    # zone map. They are secondary target references.
    pivot_timeframes = [
        "4H",
        "1H",
        "M30",
        "M15",
    ]

    for timeframe in pivot_timeframes:

        candles = get_zone_candles(
            snapshot,
            timeframe,
        )

        if not candles:
            continue

        if len(candles) < (
            PIVOT_LEFT
            + PIVOT_RIGHT
            + 1
        ):
            continue

        for index in range(
            len(candles)
        ):

            # ------------------------------------------------
            # LONG:
            # Pivot highs become potential targets.
            # ------------------------------------------------

            if side == "LONG":

                if not is_pivot_high(
                    candles,
                    index,
                ):
                    continue

                price = candle_value(
                    candles[index],
                    "high",
                )

                if price is None:
                    continue

                targets.append(
                    {
                        "timeframe":
                            timeframe,

                        "type":
                            "HISTORICAL_PIVOT_HIGH",

                        "level":
                            price,

                        "importance":
                            0.0,

                        "touches":
                            1.0,

                        "strong_reactions":
                            0.0,
                    }
                )

            # ------------------------------------------------
            # SHORT:
            # Pivot lows become potential targets.
            # ------------------------------------------------

            else:

                if not is_pivot_low(
                    candles,
                    index,
                ):
                    continue

                price = candle_value(
                    candles[index],
                    "low",
                )

                if price is None:
                    continue

                targets.append(
                    {
                        "timeframe":
                            timeframe,

                        "type":
                            "HISTORICAL_PIVOT_LOW",

                        "level":
                            price,

                        "importance":
                            0.0,

                        "touches":
                            1.0,

                        "strong_reactions":
                            0.0,
                    }
                )

    return targets


# ============================================================
# TAKE-PROFIT BUFFER
# ============================================================

def calculate_target_buffer(
    atr: float,
) -> float:

    return max(
        MIN_TP_BUFFER_POINTS,
        atr * TP_BUFFER_ATR_MULTIPLIER,
    )


# ============================================================
# TARGET SELECTION
# ============================================================

def choose_target(
    side: str,
    entry: float,
    stop: float,
    historical_map: Dict[str, Any],
    snapshot: Dict[str, Any],
) -> Dict[str, Any]:

    side = side.upper()

    risk = abs(
        entry - stop
    )

    if risk <= 0:
        return {
            "valid": False,
            "target": None,
            "three_r_target": None,
            "opposing_level": None,
            "target_buffer": 0.0,
            "projected_rr": 0.0,
            "reason":
                "Invalid risk distance.",
        }

    # --------------------------------------------------------
    # Pure 3R mathematical objective.
    # --------------------------------------------------------

    if side == "LONG":

        three_r_target = (
            entry + (
                risk * PREFERRED_RR
            )
        )

    else:

        three_r_target = (
            entry - (
                risk * PREFERRED_RR
            )
        )

    # --------------------------------------------------------
    # Gather all potential opposing levels.
    # --------------------------------------------------------

    levels = []

    levels.extend(
        collect_historical_levels(
            historical_map,
            side,
        )
    )

    levels.extend(
        get_current_range_levels(
            snapshot
        )
    )

    levels.extend(
        collect_pivot_targets(
            snapshot,
            side,
        )
    )

    # --------------------------------------------------------
    # Keep only levels in the profitable direction.
    # --------------------------------------------------------

    directional_levels = []

    for level in levels:

        level_price = safe_float(
            level.get("level")
        )

        if level_price <= 0:
            continue

        if side == "LONG":

            if level_price <= entry:
                continue

        else:

            if level_price >= entry:
                continue

        directional_levels.append(
            level
        )

    # --------------------------------------------------------
    # Sort by distance from entry.
    #
    # We want the NEXT meaningful opposing level.
    # --------------------------------------------------------

    directional_levels.sort(
        key=lambda item: abs(
            safe_float(
                item.get("level")
            )
            - entry
        )
    )

    acceptable_candidates = []

    for level in directional_levels:

        level_price = safe_float(
            level.get("level")
        )

        timeframe = level.get(
            "timeframe",
            "UNKNOWN",
        )

        # ----------------------------------------------------
        # Use the relevant timeframe's candles to calculate
        # a local target buffer where possible.
        # ----------------------------------------------------

        level_candles = get_zone_candles(
            snapshot,
            timeframe,
        )

        local_atr = calculate_atr(
            level_candles
        )

        if local_atr <= 0:

            local_atr = (
                calculate_atr(
                    get_zone_candles(
                        snapshot,
                        "1H",
                    )
                )
            )

        target_buffer = (
            calculate_target_buffer(
                local_atr
            )
        )

        # ----------------------------------------------------
        # LONG:
        # TP must sit BEFORE resistance.
        # ----------------------------------------------------

        if side == "LONG":

            final_target = (
                level_price
                - target_buffer
            )

            if final_target <= entry:
                continue

            projected_rr = (
                final_target - entry
            ) / risk

        # ----------------------------------------------------
        # SHORT:
        # TP must sit BEFORE support.
        # ----------------------------------------------------

        else:

            final_target = (
                level_price
                + target_buffer
            )

            if final_target >= entry:
                continue

            projected_rr = (
                entry - final_target
            ) / risk

        acceptable = (
            MIN_ACCEPTABLE_RR
            <= projected_rr
            <= MAX_PREFERRED_RR
        )

        if acceptable:

            candidate = dict(level)

            candidate[
                "target"
            ] = final_target

            candidate[
                "target_buffer"
            ] = target_buffer

            candidate[
                "projected_rr"
            ] = projected_rr

            candidate[
                "atr"
            ] = local_atr

            acceptable_candidates.append(
                candidate
            )

    # --------------------------------------------------------
    # Preferred result:
    # closest meaningful opposing level that still allows
    # acceptable RR.
    # --------------------------------------------------------

    if acceptable_candidates:

        selected = acceptable_candidates[0]

        return {
            "valid":
                True,

            "target":
                selected["target"],

            "three_r_target":
                three_r_target,

            "opposing_level":
                selected,

            "target_buffer":
                selected[
                    "target_buffer"
                ],

            "projected_rr":
                selected[
                    "projected_rr"
                ],

            "reason":
                "Next meaningful opposing level "
                "allows acceptable RR. TP is buffered "
                "before the level.",
        }

    # --------------------------------------------------------
    # If there is an opposing level blocking the 3R objective,
    # do not invent a better RR.
    # --------------------------------------------------------

    closest_level = (
        directional_levels[0]
        if directional_levels
        else None
    )

    if closest_level:

        closest_price = safe_float(
            closest_level.get(
                "level"
            )
        )

        closest_timeframe = (
            closest_level.get(
                "timeframe",
                "UNKNOWN",
            )
        )

        closest_candles = (
            get_zone_candles(
                snapshot,
                closest_timeframe,
            )
        )

        closest_atr = calculate_atr(
            closest_candles
        )

        closest_buffer = (
            calculate_target_buffer(
                closest_atr
            )
        )

        if side == "LONG":

            closest_target = (
                closest_price
                - closest_buffer
            )

            blocks_three_r = (
                closest_target
                < three_r_target
            )

        else:

            closest_target = (
                closest_price
                + closest_buffer
            )

            blocks_three_r = (
                closest_target
                > three_r_target
            )

        if blocks_three_r:

            return {
                "valid":
                    False,

                "target":
                    None,

                "three_r_target":
                    three_r_target,

                "opposing_level":
                    closest_level,

                "target_buffer":
                    closest_buffer,

                "projected_rr":
                    0.0,

                "reason":
                    "Next meaningful opposing level "
                    "blocks the preferred 3R objective "
                    "without providing acceptable RR.",
            }

    # --------------------------------------------------------
    # No opposing level blocks 3R.
    #
    # Use the pure 3R objective.
    # --------------------------------------------------------

    return {
        "valid":
            True,

        "target":
            three_r_target,

        "three_r_target":
            three_r_target,

        "opposing_level":
            None,

        "target_buffer":
            0.0,

        "projected_rr":
            PREFERRED_RR,

        "reason":
            "No meaningful opposing level blocks "
            "the preferred 3R objective. Using 3R fallback.",
    }


# ============================================================
# HISTORICAL STRENGTH
# ============================================================

def calculate_historical_strength(
    zone: Dict[str, Any],
    swing_map: Dict[str, Any],
) -> Dict[str, float]:

    importance = zone_metric(
                                zone,
                                "importance",
                            )

    touches = zone_metric(
                                zone,
                                "touches",
                            )

    strong_reactions = zone_metric(
                                zone,
                                "strong_reactions",
                            )

    swing_touches = safe_float(
        swing_map.get(
            "touches",
            0.0,
        )
    )

    return {
        "importance":
            importance,

        "touches":
            touches,

        "strong_reactions":
            strong_reactions,

        "swing_touches":
            swing_touches,
    }


# ============================================================
# QUALITY SCORE
# ============================================================

def calculate_quality_score(
    zone: Dict[str, Any],
    swing_map: Dict[str, Any],
    target_map: Dict[str, Any],
) -> float:

    importance = zone_metric(
                                zone,
                                "importance",
                            )

    touches = zone_metric(
                                zone,
                                "touches",
                            )

    strong_reactions = zone_metric(
                                zone,
                                "strong_reactions",
                            )

    score = 0.0

    # Historical importance.
    score += min(
        importance * 0.45,
        45.0,
    )

    # Historical touches.
    score += min(
        touches * 2.0,
        20.0,
    )

    # Strong reactions.
    score += min(
        strong_reactions * 2.0,
        20.0,
    )

    # A detected reaction cluster is better than a pure
    # zone-centre fallback.
    if swing_map.get(
        "detected",
        False,
    ):
        score += 10.0

    # A valid target adds confidence.
    if target_map.get(
        "valid",
        False,
    ):
        score += 5.0

    return round(
        min(
            score,
            100.0,
        ),
        2,
    )


# ============================================================
# SCENARIO BUILDER
# ============================================================

def build_scenario(
    side: str,
    timeframe: str,
    zone: Dict[str, Any],
    snapshot: Dict[str, Any],
    historical_map: Dict[str, Any],
    current_price: float,
) -> Optional[Dict[str, Any]]:

    side = side.upper()

    lower = safe_float(
        zone.get("lower")
    )

    upper = safe_float(
        zone.get("upper")
    )

    if (
        lower <= 0
        or upper <= 0
        or lower >= upper
    ):
        return None

    candles = get_zone_candles(
        snapshot,
        timeframe,
    )

    # --------------------------------------------------------
    # Determine current scenario state.
    # --------------------------------------------------------

    state_result = determine_state(
        current_price=current_price,
        lower=lower,
        upper=upper,
        side=side,
        candles=candles,
    )

    state = state_result[
        "state"
    ]

    # --------------------------------------------------------
    # Look-Ahead Engine only prepares future opportunities.
    #
    # ACTIVE:
    #     price is already inside the zone.
    #
    # PASSED:
    #     setup has already interacted and moved away.
    #
    # INVALIDATED:
    #     structural zone has already failed.
    #
    # None of these should become future scenarios.
    # --------------------------------------------------------

    if state in {
        "ACTIVE",
        "PASSED",
        "INVALIDATED",
    }:
        return None

    # --------------------------------------------------------
    # Add timeframe to the zone so downstream logic retains
    # the source of the historical structure.
    # --------------------------------------------------------

    enriched_zone = dict(
        zone
    )

    enriched_zone[
        "_timeframe"
    ] = timeframe

    # --------------------------------------------------------
    # Historical reaction mapping.
    # --------------------------------------------------------

    swing_map = map_historical_swings(
        snapshot=snapshot,
        timeframe=timeframe,
        zone=enriched_zone,
        side=side,
    )

    # --------------------------------------------------------
    # A future scenario must be anchored to a real historical
    # reaction/swing. Never manufacture an entry from the zone
    # centre when no qualifying historical swing was detected.
    # --------------------------------------------------------

    swing_detected = bool(
        swing_map.get(
            "detected",
            False,
        )
    )

    primary_price = safe_float(
        swing_map.get(
            "primary_price"
        )
    )

    if not swing_detected or primary_price <= 0:
        return None

    proposed_entry = primary_price

    # --------------------------------------------------------
    # Ensure entry remains inside the historical zone.
    # --------------------------------------------------------

    proposed_entry = max(
        lower,
        min(
            proposed_entry,
            upper,
        )
    )

    # --------------------------------------------------------
    # Structural stop.
    # --------------------------------------------------------

    stop_map = calculate_structural_stop(
        side=side,
        entry=proposed_entry,
        zone=enriched_zone,
        swing_map=swing_map,
        snapshot=snapshot,
    )

    stop = safe_float(
        stop_map.get(
            "stop"
        )
    )

    risk_points = abs(
        proposed_entry
        - stop
    )

    if risk_points <= 0:
        return None

    # --------------------------------------------------------
    # Reject very distant historical opportunities.
    #
    # A historical zone can be structurally valid while still
    # being too far away to be useful as a near-future scenario.
    # Use the same swing ATR that describes the historical
    # reaction structure.
    # --------------------------------------------------------

    distance_to_entry = abs(
        current_price
        - proposed_entry
    )

    swing_atr = safe_float(
        swing_map.get(
            "atr",
            0.0,
        )
    )

    if swing_atr > 0:

        distance_in_atr = (
            distance_to_entry
            / swing_atr
        )

        if distance_in_atr > MAX_ENTRY_DISTANCE_ATR:
            return None

    # --------------------------------------------------------
    # Target engine.
    # --------------------------------------------------------

    target_map = choose_target(
        side=side,
        entry=proposed_entry,
        stop=stop,
        historical_map=historical_map,
        snapshot=snapshot,
    )

    # --------------------------------------------------------
    # A future scenario is only useful if the target engine
    # can actually produce a valid, acceptable objective.
    # Do not pass blocked 3R setups downstream as if they were
    # trade-ready opportunities.
    # --------------------------------------------------------

    if not target_map.get(
        "valid",
        False,
    ):
        return None

    quality_score = (
        calculate_quality_score(
            enriched_zone,
            swing_map,
            target_map,
        )
    )

    strength = (
        calculate_historical_strength(
            enriched_zone,
            swing_map,
        )
    )

    if swing_atr > 0:
        distance_in_atr = (
            distance_to_entry
            / swing_atr
        )
    else:
        distance_in_atr = 0.0

    primary_cluster = (
        swing_map.get(
            "primary_cluster"
        )
    )

    return {
        "direction":
            side,

        "timeframe":
            timeframe,

        "level_type":
            "SUPPORT"
            if side == "LONG"
            else "RESISTANCE",

        "state":
            state,

        "state_reason":
            state_result[
                "reason"
            ],

        "zone":
            {
                "lower":
                    round_price(
                        lower
                    ),

                "upper":
                    round_price(
                        upper
                    ),

                "centre":
                    round_price(
                        (
                            lower
                            + upper
                        ) / 2.0
                    ),

                "width":
                    round_price(
                        upper
                        - lower
                    ),
            },

        # ----------------------------------------------------
        # Historical reaction structure.
        # ----------------------------------------------------

        "historical_swing":
            {
                "detected":
                    swing_map.get(
                        "detected",
                        False,
                    ),

                "primary_price":
                    round_price(
                        swing_map.get(
                            "primary_price"
                        )
                    ),

                "primary_cluster":
                    primary_cluster,

                "clusters":
                    swing_map.get(
                        "clusters",
                        [],
                    ),

                "touches":
                    swing_map.get(
                        "touches",
                        0,
                    ),

                "pivot_count":
                    swing_map.get(
                        "pivot_count",
                        0,
                    ),

                "atr":
                    round_price(
                        swing_map.get(
                            "atr",
                            0.0,
                        )
                    ),

                "reason":
                    swing_map.get(
                        "reason",
                        "",
                    ),
            },

        # ----------------------------------------------------
        # Proposed limit entry.
        # ----------------------------------------------------

        "entry":
            round_price(
                proposed_entry
            ),

        "entry_type":
            "LIMIT",

        "distance_to_entry":
            round_price(
                distance_to_entry
            ),

        "distance_to_entry_atr":
            round(
                distance_in_atr,
                2,
            ),

        # ----------------------------------------------------
        # Structural stop.
        # ----------------------------------------------------

        "structural_invalidation":
            round_price(
                stop_map.get(
                    "invalidation"
                )
            ),

        "stop_buffer":
            round_price(
                stop_map.get(
                    "buffer"
                )
            ),

        "stop":
            round_price(
                stop
            ),

        "stop_reason":
            stop_map.get(
                "reason",
                "",
            ),

        "risk_points":
            round_price(
                risk_points
            ),

        # ----------------------------------------------------
        # Target.
        # ----------------------------------------------------

        "three_r_target":
            round_price(
                target_map.get(
                    "three_r_target"
                )
            ),

        "opposing_level":
            target_map.get(
                "opposing_level"
            ),

        "target_buffer":
            round_price(
                target_map.get(
                    "target_buffer",
                    0.0,
                )
            ),

        "target":
            round_price(
                target_map.get(
                    "target"
                )
            ),

        "projected_rr":
            round(
                safe_float(
                    target_map.get(
                        "projected_rr",
                        0.0,
                    )
                ),
                2,
            ),

        "target_valid":
            target_map.get(
                "valid",
                False,
            ),

        "target_reason":
            target_map.get(
                "reason",
                "",
            ),

        # ----------------------------------------------------
        # Historical strength.
        # ----------------------------------------------------

        "historical_strength":
            strength,

        # ----------------------------------------------------
        # Quality.
        # ----------------------------------------------------

        "quality_score":
            quality_score,

        # ----------------------------------------------------
        # Safety flags.
        # ----------------------------------------------------

        "live_order":
            False,

        "trade_permission":
            False,

        "execution_enabled":
            False,
    }


# ============================================================
# FUTURE SCENARIO DISCOVERY
# ============================================================

def discover_future_scenarios(
    snapshot: Dict[str, Any],
    historical_map: Dict[str, Any],
) -> List[Dict[str, Any]]:

    bid = extract_current_price(snapshot)

    if bid <= 0:
        return []

    scenarios: List[
        Dict[str, Any]
    ] = []

    for timeframe in HTF_TIMEFRAMES:

        timeframe_data = get_timeframe_data(
            historical_map,
            timeframe,
        )

        if not isinstance(
            timeframe_data,
            dict,
        ):
            continue

        # ====================================================
        # SUPPORT → LONG
        # ====================================================

        supports = get_zone_list(
            timeframe_data,
            "support",
        )

        for zone in supports:

            if not isinstance(
                zone,
                dict,
            ):
                continue

            scenario = build_scenario(
                side="LONG",
                timeframe=timeframe,
                zone=zone,
                snapshot=snapshot,
                historical_map=historical_map,
                current_price=bid,
            )

            if scenario:
                scenarios.append(
                    scenario
                )

        # ====================================================
        # RESISTANCE → SHORT
        # ====================================================

        resistances = get_zone_list(
            timeframe_data,
            "resistance",
        )

        for zone in resistances:

            if not isinstance(
                zone,
                dict,
            ):
                continue

            scenario = build_scenario(
                side="SHORT",
                timeframe=timeframe,
                zone=zone,
                snapshot=snapshot,
                historical_map=historical_map,
                current_price=bid,
            )

            if scenario:
                scenarios.append(
                    scenario
                )

    # --------------------------------------------------------
    # Highest-quality scenarios first.
    # --------------------------------------------------------

    scenarios.sort(
        key=lambda scenario: (
            safe_float(
                scenario.get(
                    "quality_score",
                    0.0,
                )
            ),

            safe_float(
                scenario.get(
                    "historical_strength",
                    {}
                ).get(
                    "importance",
                    0.0,
                )
            ),

            safe_float(
                scenario.get(
                    "historical_strength",
                    {}
                ).get(
                    "touches",
                    0.0,
                )
            ),
        ),
        reverse=True,
    )

    return scenarios[
        :MAX_SCENARIOS
    ]
# ============================================================
# REPORTING
# ============================================================

def print_scenario(
    scenario: Dict[str, Any],
    index: int,
) -> None:

    direction = scenario.get(
        "direction",
        "UNKNOWN",
    )

    timeframe = scenario.get(
        "timeframe",
        "UNKNOWN",
    )

    level_type = scenario.get(
        "level_type",
        "UNKNOWN",
    )

    state = scenario.get(
        "state",
        "UNKNOWN",
    )

    zone = scenario.get(
        "zone",
        {}
    )

    swing = scenario.get(
        "historical_swing",
        {}
    )

    primary_cluster = swing.get(
        "primary_cluster"
    )

    clusters = swing.get(
        "clusters",
        []
    )

    opposing = scenario.get(
        "opposing_level"
    )

    print()
    print("=" * 72)
    print(
        f"SCENARIO #{index}"
    )
    print("=" * 72)

    print(
        f"{direction} | "
        f"{timeframe} | "
        f"{level_type} | "
        f"STATE: {state}"
    )

    print(
        f"State reason: "
        f"{scenario.get('state_reason', '')}"
    )

    print()
    print("HISTORICAL ZONE")
    print(
        f"  Lower:       "
        f"{zone.get('lower')}"
    )
    print(
        f"  Upper:       "
        f"{zone.get('upper')}"
    )
    print(
        f"  Centre:      "
        f"{zone.get('centre')}"
    )
    print(
        f"  Width:       "
        f"{zone.get('width')}"
    )

    print()
    print("REACTION CLUSTERS")

    if clusters:

        for cluster in clusters:

            print(
                f"  {cluster.get('cluster_id', '?')}: "
                f"{round_price(cluster.get('lower'))}"
                f" - "
                f"{round_price(cluster.get('upper'))}"
                f" | "
                f"Touches: "
                f"{cluster.get('touches', 0)}"
                f" | "
                f"Primary: "
                f"{round_price(cluster.get('primary_pivot_price'))}"
            )

    else:

        print(
            "  No qualifying historical "
            "reaction clusters."
        )

    print()
    print("PRIMARY HISTORICAL SWING")

    print(
        f"  Detected:    "
        f"{swing.get('detected')}"
    )

    print(
        f"  Primary:     "
        f"{swing.get('primary_price')}"
    )

    if primary_cluster:

        print(
            f"  Cluster:     "
            f"{primary_cluster.get('cluster_id')}"
        )

        print(
            f"  Cluster low: "
            f"{round_price(primary_cluster.get('lower'))}"
        )

        print(
            f"  Cluster high:"
            f" "
            f"{round_price(primary_cluster.get('upper'))}"
        )

        print(
            f"  Touches:     "
            f"{primary_cluster.get('touches', 0)}"
        )

    print(
        f"  Pivot count: "
        f"{swing.get('pivot_count', 0)}"
    )

    print(
        f"  ATR:         "
        f"{swing.get('atr')}"
    )

    print()
    print("PROPOSED LIMIT ENTRY")

    print(
        f"  Entry:       "
        f"{scenario.get('entry')}"
    )

    print(
        f"  Distance:    "
        f"{scenario.get('distance_to_entry')}"
        f" points"
    )

    print(
        f"  Distance:    "
        f"{scenario.get('distance_to_entry_atr')}"
        f" ATR"
    )

    print()
    print("STRUCTURAL INVALIDATION")

    print(
        f"  Invalidation:"
        f" "
        f"{scenario.get('structural_invalidation')}"
    )

    print(
        f"  SL buffer:   "
        f"{scenario.get('stop_buffer')}"
    )

    print(
        f"  Final stop:  "
        f"{scenario.get('stop')}"
    )

    print(
        f"  Risk:        "
        f"{scenario.get('risk_points')}"
        f" points"
    )

    print(
        f"  Reason:      "
        f"{scenario.get('stop_reason', '')}"
    )

    print()
    print("TARGET ENGINE")

    print(
        f"  Pure 3R:     "
        f"{scenario.get('three_r_target')}"
    )

    if opposing:

        print(
            f"  Opposing:    "
            f"{opposing.get('timeframe', 'UNKNOWN')}"
            f" "
            f"{opposing.get('type', 'UNKNOWN')}"
        )

        print(
            f"  Level:       "
            f"{round_price(opposing.get('level'))}"
        )

        print(
            f"  Importance:  "
            f"{opposing.get('importance', 0.0)}"
        )

        print(
            f"  Touches:     "
            f"{opposing.get('touches', 0.0)}"
        )

    else:

        print(
            "  Opposing:    None"
        )

    print(
        f"  TP buffer:   "
        f"{scenario.get('target_buffer')}"
    )

    print(
        f"  Final TP:    "
        f"{scenario.get('target')}"
    )

    print(
        f"  Projected RR:"
        f" "
        f"{scenario.get('projected_rr')}:1"
    )

    print(
        f"  Target valid:"
        f" "
        f"{scenario.get('target_valid')}"
    )

    print(
        f"  Target logic:"
        f" "
        f"{scenario.get('target_reason', '')}"
    )

    print()
    print("HISTORICAL STRENGTH")

    strength = scenario.get(
        "historical_strength",
        {}
    )

    print(
        f"  Importance:  "
        f"{strength.get('importance', 0.0)}"
    )

    print(
        f"  Zone touches:"
        f" "
        f"{strength.get('touches', 0.0)}"
    )

    print(
        f"  Reactions:   "
        f"{strength.get('strong_reactions', 0.0)}"
    )

    print(
        f"  Swing touches:"
        f" "
        f"{strength.get('swing_touches', 0.0)}"
    )

    print()
    print(
        f"QUALITY SCORE: "
        f"{scenario.get('quality_score')}/100"
    )

    print()
    print(
        f"Live order:        "
        f"{scenario.get('live_order')}"
    )

    print(
        f"Trade permission:  "
        f"{scenario.get('trade_permission')}"
    )

    print(
        f"Execution enabled: "
        f"{scenario.get('execution_enabled')}"
    )


# ============================================================
# ENGINE REPORT
# ============================================================

def print_engine_report(
    result: Dict[str, Any],
) -> None:

    print()
    print("#" * 72)
    print(
        f"  {ENGINE_NAME}"
    )
    print("#" * 72)

    print()
    print(
        f"Market:        "
        f"{result.get('market', MARKET)}"
    )

    print(
        f"Current price: "
        f"{result.get('current_price')}"
    )

    print(
        f"Timestamp:     "
        f"{result.get('timestamp')}"
    )

    print()
    print("LOOK-AHEAD ARCHITECTURE")
    print(
        "  Historical Zone"
    )
    print(
        "      ↓"
    )
    print(
        "  Reaction Cluster"
    )
    print(
        "      ↓"
    )
    print(
        "  Primary Historical Swing"
    )
    print(
        "      ↓"
    )
    print(
        "  Proposed Limit Entry"
    )
    print(
        "      ↓"
    )
    print(
        "  Structural Invalidation"
    )
    print(
        "      ↓"
    )
    print(
        "  Stop-Loss Breathing Buffer"
    )
    print(
        "      ↓"
    )
    print(
        "  3R Objective"
    )
    print(
        "      ↓"
    )
    print(
        "  Next Meaningful Opposing Level"
    )
    print(
        "      ↓"
    )
    print(
        "  Take-Profit Breathing Buffer"
    )
    print(
        "      ↓"
    )
    print(
        "  Projected RR"
    )

    scenarios = result.get(
        "future_scenarios",
        []
    )

    print()
    print(
        f"Future scenarios: "
        f"{len(scenarios)}"
    )

    if not scenarios:

        print()
        print(
            "No valid future scenarios "
            "were generated."
        )

    else:

        for index, scenario in enumerate(
            scenarios,
            start=1,
        ):

            print_scenario(
                scenario,
                index,
            )

    print()
    print("#" * 72)
    print("ENGINE STATUS")
    print("#" * 72)

    print(
        f"Historical map available:"
        f" "
        f"{result.get('historical_map_available')}"
    )

    print(
        f"Scenarios generated:    "
        f"{len(scenarios)}"
    )

    print(
        f"Live orders:            "
        f"{result.get('live_order')}"
    )

    print(
        f"Trade permission:       "
        f"{result.get('trade_permission')}"
    )

    print(
        f"Execution enabled:      "
        f"{result.get('execution_enabled')}"
    )

    print()
    print(
        "IMPORTANT:"
    )

    print(
        "Look-Ahead Engine prepares "
        "future scenarios only."
    )

    print(
        "Final trade permission belongs "
        "to the War Council."
    )

    print(
        "4H / 1H / 15M trend alignment "
        "is NOT evaluated here."
    )

    print(
        "No live order can be placed "
        "by this engine."
    )

    print("#" * 72)


# ============================================================
# MAIN ANALYSIS FUNCTION
# ============================================================

def analyze_look_ahead(
    snapshot: Optional[
        Dict[str, Any]
    ] = None,
) -> Dict[str, Any]:

    # --------------------------------------------------------
    # Obtain market snapshot.
    # --------------------------------------------------------

    if snapshot is None:

        snapshot = get_market_snapshot()

    if not isinstance(
        snapshot,
        dict,
    ):

        raise TypeError(
            "Market snapshot must be a dictionary."
        )

    # --------------------------------------------------------
    # Historical market map.
    # --------------------------------------------------------

    historical_map = (
        analyze_historical_map(
            snapshot
        )
    )

    if not isinstance(
        historical_map,
        dict,
    ):

        historical_map = {}

    # --------------------------------------------------------
    # Current price.
    # --------------------------------------------------------

    current_price = extract_current_price(snapshot)

    # --------------------------------------------------------
    # Build future scenarios.
    # --------------------------------------------------------

    future_scenarios = (
        discover_future_scenarios(
            snapshot=snapshot,
            historical_map=historical_map,
        )
    )

    # --------------------------------------------------------
    # Final engine result.
    # --------------------------------------------------------

    result = {

        "engine":
            ENGINE_NAME,

        "market":
            MARKET,

        "timestamp":
            datetime.now(
                timezone.utc
            ).isoformat(),

        "current_price":
            round_price(
                current_price
            ),

        "historical_map_available":
            bool(
                historical_map
            ),

        "future_scenarios":
            future_scenarios,

        # ----------------------------------------------------
        # Safety flags.
        # ----------------------------------------------------

        "live_order":
            False,

        "trade_permission":
            False,

        "execution_enabled":
            False,
    }

    return result


# ============================================================
# STANDALONE TEST
# ============================================================

if __name__ == "__main__":

    print()
    print(
        "=" * 72
    )

    print(
        f"Starting {ENGINE_NAME}"
    )

    print(
        "=" * 72
    )

    try:

        snapshot = (
            get_market_snapshot()
        )

        result = (
            analyze_look_ahead(
                snapshot
            )
        )

        print_engine_report(
            result
        )

    except Exception as exc:

        print()
        print(
            "LOOK-AHEAD ENGINE ERROR"
        )

        print(
            f"Error type: "
            f"{type(exc).__name__}"
        )

        print(
            f"Error: "
            f"{exc}"
        )

        raise