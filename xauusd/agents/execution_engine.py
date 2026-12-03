"""
AI TRADING CITY
5M EXECUTION ENGINE V7.1
LOCAL STRUCTURE BREAK ENGINE

Purpose
-------
Build a trustworthy 5M execution sequence:

Historical HTF Level
        ↓
Liquidity Sweep
        ↓
Rejection
        ↓
Displacement
        ↓
LOCAL STRUCTURE BREAK
        ↓
BOS / CHoCH
        ↓
FVG from SAME displacement
        ↓
Optional FVG Retest
        ↓
5M Execution Confirmation
        ↓
FINAL TRADE GATE

IMPORTANT
---------
This engine does NOT place live orders.

Final trade permission remains outside this engine.

Hard gate:
    4H + 1H + 15M must agree (trend gate).
    5M is the entry-execution timeframe only.
"""


from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from data.mt5_market_data import get_market_snapshot


# ============================================================
# CONFIGURATION
# ============================================================

MARKET = "XAU/USD"
SYMBOL = "XAUUSD"

ATR_PERIOD = 14

PIVOT_LEFT = 2
PIVOT_RIGHT = 2

SEQUENCE_LOOKBACK = 35

# Maximum number of candles allowed between events
MAX_EVENT_GAP = 8

# Local structure window after displacement
STRUCTURE_WINDOW = 12

DISPLACEMENT_BODY_RATIO = 0.60
DISPLACEMENT_EXPANSION = 1.50

RR_MULTIPLE = 3.0


# ============================================================
# SAFE HELPERS
# ============================================================

def safe_float(
    value: Any,
    default: Optional[float] = None,
) -> Optional[float]:

    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def candle_value(
    candle: Dict[str, Any],
    key: str,
    default: Optional[float] = None,
) -> Optional[float]:

    value = candle.get(key)

    if value is None:
        return default

    return safe_float(
        value,
        default,
    )


def candle_time(
    candle: Dict[str, Any],
) -> str:

    return str(
        candle.get(
            "time",
            "UNKNOWN",
        )
    )


def valid_candle(
    candle: Dict[str, Any],
) -> bool:

    return all(
        candle_value(
            candle,
            key,
        ) is not None
        for key in (
            "open",
            "high",
            "low",
            "close",
        )
    )


def candle_range(
    candle: Dict[str, Any],
) -> float:

    high = candle_value(
        candle,
        "high",
        0.0,
    )

    low = candle_value(
        candle,
        "low",
        0.0,
    )

    return max(
        high - low,
        0.0,
    )


def candle_body(
    candle: Dict[str, Any],
) -> float:

    open_price = candle_value(
        candle,
        "open",
        0.0,
    )

    close_price = candle_value(
        candle,
        "close",
        0.0,
    )

    return abs(
        close_price - open_price
    )


def candle_direction(
    candle: Dict[str, Any],
) -> Optional[str]:

    open_price = candle_value(
        candle,
        "open",
    )

    close_price = candle_value(
        candle,
        "close",
    )

    if (
        open_price is None
        or close_price is None
    ):
        return None

    if close_price > open_price:
        return "BULLISH"

    if close_price < open_price:
        return "BEARISH"

    return None


def get_completed_candles(
    snapshot: Dict[str, Any],
    timeframe: str = "5M",
) -> List[Dict[str, Any]]:

    candles = snapshot.get(
        timeframe,
        [],
    )

    if not isinstance(
        candles,
        list,
    ):
        return []

    return [
        candle
        for candle in candles
        if isinstance(
            candle,
            dict,
        )
        and valid_candle(candle)
    ]


# ============================================================
# ATR
# ============================================================

def calculate_atr(
    candles: List[Dict[str, Any]],
    period: int = ATR_PERIOD,
) -> float:

    if len(candles) < period + 1:
        return 0.0

    true_ranges = []

    for index in range(
        1,
        len(candles),
    ):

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

        if None in (
            high,
            low,
            previous_close,
        ):
            continue

        true_range = max(
            high - low,
            abs(
                high - previous_close
            ),
            abs(
                low - previous_close
            ),
        )

        true_ranges.append(
            true_range
        )

    if len(true_ranges) < period:
        return 0.0

    return (
        sum(
            true_ranges[-period:]
        )
        / period
    )


# ============================================================
# PIVOT DETECTION
# ============================================================

def detect_pivots(
    candles: List[Dict[str, Any]],
) -> Tuple[
    List[Dict[str, Any]],
    List[Dict[str, Any]],
]:

    swing_highs = []
    swing_lows = []

    if len(candles) < (
        PIVOT_LEFT
        + PIVOT_RIGHT
        + 1
    ):

        return (
            swing_highs,
            swing_lows,
        )

    for index in range(
        PIVOT_LEFT,
        len(candles)
        - PIVOT_RIGHT,
    ):

        current = candles[index]

        high = candle_value(
            current,
            "high",
        )

        low = candle_value(
            current,
            "low",
        )

        if (
            high is None
            or low is None
        ):
            continue

        left_highs = [
            candle_value(
                candles[i],
                "high",
            )
            for i in range(
                index - PIVOT_LEFT,
                index,
            )
        ]

        right_highs = [
            candle_value(
                candles[i],
                "high",
            )
            for i in range(
                index + 1,
                index
                + PIVOT_RIGHT
                + 1,
            )
        ]

        left_lows = [
            candle_value(
                candles[i],
                "low",
            )
            for i in range(
                index - PIVOT_LEFT,
                index,
            )
        ]

        right_lows = [
            candle_value(
                candles[i],
                "low",
            )
            for i in range(
                index + 1,
                index
                + PIVOT_RIGHT
                + 1,
            )
        ]

        high_values = [
            value
            for value in (
                left_highs
                + right_highs
            )
            if value is not None
        ]

        low_values = [
            value
            for value in (
                left_lows
                + right_lows
            )
            if value is not None
        ]

        if (
            len(high_values)
            == PIVOT_LEFT
            + PIVOT_RIGHT
            and all(
                high > value
                for value in high_values
            )
        ):

            swing_highs.append(
                {
                    "index": index,
                    "price": high,
                    "time": candle_time(
                        current
                    ),
                }
            )

        if (
            len(low_values)
            == PIVOT_LEFT
            + PIVOT_RIGHT
            and all(
                low < value
                for value in low_values
            )
        ):

            swing_lows.append(
                {
                    "index": index,
                    "price": low,
                    "time": candle_time(
                        current
                    ),
                }
            )

    return (
        swing_highs,
        swing_lows,
    )


# ============================================================
# CURRENT STRUCTURE
# ============================================================

def classify_structure(
    swing_highs: List[Dict[str, Any]],
    swing_lows: List[Dict[str, Any]],
) -> Dict[str, Any]:

    latest_high = (
        swing_highs[-1]
        if swing_highs
        else None
    )

    latest_low = (
        swing_lows[-1]
        if swing_lows
        else None
    )

    if (
        len(swing_highs) < 2
        or len(swing_lows) < 2
    ):

        return {
            "bias": "NEUTRAL",
            "structure": "INSUFFICIENT_DATA",
            "latest_swing_high": latest_high,
            "latest_swing_low": latest_low,
        }

    previous_high = swing_highs[-2]["price"]
    current_high = swing_highs[-1]["price"]

    previous_low = swing_lows[-2]["price"]
    current_low = swing_lows[-1]["price"]

    if (
        current_high > previous_high
        and current_low > previous_low
    ):

        return {
            "bias": "BULLISH",
            "structure": "HH_HL",
            "latest_swing_high": latest_high,
            "latest_swing_low": latest_low,
        }

    if (
        current_high < previous_high
        and current_low < previous_low
    ):

        return {
            "bias": "BEARISH",
            "structure": "LH_LL",
            "latest_swing_high": latest_high,
            "latest_swing_low": latest_low,
        }

    return {
        "bias": "NEUTRAL",
        "structure": "RANGE",
        "latest_swing_high": latest_high,
        "latest_swing_low": latest_low,
    }


# ============================================================
# LIQUIDITY SWEEPS
# ============================================================

def detect_liquidity_sweeps(
    candles: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:

    events = []

    start = max(
        1,
        len(candles)
        - SEQUENCE_LOOKBACK,
    )

    for index in range(
        start,
        len(candles),
    ):

        current = candles[index]
        previous = candles[index - 1]

        current_high = candle_value(
            current,
            "high",
        )

        current_low = candle_value(
            current,
            "low",
        )

        current_close = candle_value(
            current,
            "close",
        )

        previous_high = candle_value(
            previous,
            "high",
        )

        previous_low = candle_value(
            previous,
            "low",
        )

        if None in (
            current_high,
            current_low,
            current_close,
            previous_high,
            previous_low,
        ):
            continue

        total_range = candle_range(
            current
        )

        if total_range <= 0:
            continue

        # ----------------------------------------------------
        # BULLISH SWEEP
        # ----------------------------------------------------

        if (
            current_low < previous_low
            and current_close > previous_low
        ):

            rejection_ratio = (
                current_close
                - current_low
            ) / total_range

            strength = (
                "STRONG"
                if rejection_ratio >= 0.45
                else "MODERATE"
            )

            events.append(
                {
                    "detected": True,
                    "direction": "BULLISH",
                    "strength": strength,
                    "index": index,
                    "swept_level": previous_low,
                    "price": current_low,
                    "rejection_ratio": rejection_ratio,
                    "time": candle_time(
                        current
                    ),
                }
            )

        # ----------------------------------------------------
        # BEARISH SWEEP
        # ----------------------------------------------------

        elif (
            current_high > previous_high
            and current_close < previous_high
        ):

            rejection_ratio = (
                current_high
                - current_close
            ) / total_range

            strength = (
                "STRONG"
                if rejection_ratio >= 0.45
                else "MODERATE"
            )

            events.append(
                {
                    "detected": True,
                    "direction": "BEARISH",
                    "strength": strength,
                    "index": index,
                    "swept_level": previous_high,
                    "price": current_high,
                    "rejection_ratio": rejection_ratio,
                    "time": candle_time(
                        current
                    ),
                }
            )

    return events


# ============================================================
# DISPLACEMENT
# ============================================================

def detect_displacements(
    candles: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:

    events = []

    start = max(
        1,
        len(candles)
        - SEQUENCE_LOOKBACK,
    )

    for index in range(
        start,
        len(candles),
    ):

        candle = candles[index]

        current_range = candle_range(
            candle
        )

        current_body = candle_body(
            candle
        )

        if current_range <= 0:
            continue

        body_ratio = (
            current_body
            / current_range
        )

        previous_ranges = []

        for previous_index in range(
            max(
                0,
                index - 10,
            ),
            index,
        ):

            previous_range = candle_range(
                candles[previous_index]
            )

            if previous_range > 0:
                previous_ranges.append(
                    previous_range
                )

        if not previous_ranges:
            continue

        average_range = (
            sum(previous_ranges)
            / len(previous_ranges)
        )

        if average_range <= 0:
            continue

        expansion = (
            current_range
            / average_range
        )

        if (
            body_ratio
            >= DISPLACEMENT_BODY_RATIO
            and expansion
            >= DISPLACEMENT_EXPANSION
        ):

            direction = candle_direction(
                candle
            )

            if direction is None:
                continue

            strength = (
                "VERY_STRONG"
                if expansion >= 2.0
                else "STRONG"
            )

            events.append(
                {
                    "detected": True,
                    "direction": direction,
                    "strength": strength,
                    "index": index,
                    "body_ratio": body_ratio,
                    "expansion": expansion,
                    "time": candle_time(
                        candle
                    ),
                }
            )

    return events


# ============================================================
# FVG
# ============================================================

def detect_fvgs(
    candles: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:

    events = []

    start = max(
        2,
        len(candles)
        - SEQUENCE_LOOKBACK,
    )

    for index in range(
        start,
        len(candles),
    ):

        first = candles[index - 2]
        third = candles[index]

        first_high = candle_value(
            first,
            "high",
        )

        first_low = candle_value(
            first,
            "low",
        )

        third_high = candle_value(
            third,
            "high",
        )

        third_low = candle_value(
            third,
            "low",
        )

        if None in (
            first_high,
            first_low,
            third_high,
            third_low,
        ):
            continue

        # Bullish FVG
        if third_low > first_high:

            events.append(
                {
                    "detected": True,
                    "direction": "BULLISH",
                    "index": index,
                    "lower": first_high,
                    "upper": third_low,
                    "time": candle_time(
                        third
                    ),
                }
            )

        # Bearish FVG
        elif third_high < first_low:

            events.append(
                {
                    "detected": True,
                    "direction": "BEARISH",
                    "index": index,
                    "lower": third_high,
                    "upper": first_low,
                    "time": candle_time(
                        third
                    ),
                }
            )

    return events


# ============================================================
# FVG RETEST
# ============================================================

def detect_fvg_retest(
    candles: List[Dict[str, Any]],
    fvg: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:

    if not fvg:
        return None

    lower = safe_float(
        fvg.get("lower")
    )

    upper = safe_float(
        fvg.get("upper")
    )

    fvg_index = fvg.get(
        "index"
    )

    if (
        lower is None
        or upper is None
        or fvg_index is None
    ):
        return None

    for index in range(
        fvg_index + 1,
        min(
            len(candles),
            fvg_index
            + MAX_EVENT_GAP
            + 1,
        ),
    ):

        candle = candles[index]

        high = candle_value(
            candle,
            "high",
        )

        low = candle_value(
            candle,
            "low",
        )

        close = candle_value(
            candle,
            "close",
        )

        if None in (
            high,
            low,
            close,
        ):
            continue

        overlaps = (
            high >= lower
            and low <= upper
        )

        if not overlaps:
            continue

        rejected = False

        if fvg["direction"] == "BULLISH":
            rejected = close > upper

        elif fvg["direction"] == "BEARISH":
            rejected = close < lower

        return {
            "detected": True,
            "direction": fvg["direction"],
            "index": index,
            "rejected": rejected,
            "time": candle_time(
                candle
            ),
        }

    return None


# ============================================================
# HISTORICAL KEY LEVEL REACTION
# ============================================================

def detect_key_level_reaction(
    candles: List[Dict[str, Any]],
    historical_map: Dict[str, Any],
) -> Dict[str, Any]:

    if not historical_map:
        return {
            "detected": False,
            "context_direction": None,
        }

    timeframes = historical_map.get(
        "timeframes",
        {},
    )

    candidates = []

    priority = {
        "Daily": 3,
        "4H": 2,
        "1H": 1,
    }

    for timeframe in (
        "Daily",
        "4H",
        "1H",
    ):

        timeframe_data = timeframes.get(
            timeframe,
            {},
        )

        for zone_type, zone_key in (
            (
                "RESISTANCE",
                "resistance_zones",
            ),
            (
                "SUPPORT",
                "support_zones",
            ),
        ):

            zones = timeframe_data.get(
                zone_key,
                [],
            )

            if not isinstance(
                zones,
                list,
            ):
                continue

            for zone in zones:

                lower = safe_float(
                    zone.get("lower")
                )

                upper = safe_float(
                    zone.get("upper")
                )

                if (
                    lower is None
                    or upper is None
                ):
                    continue

                importance = safe_float(
                    zone.get(
                        "importance_score"
                    ),
                    0.0,
                )

                for index in range(
                    max(
                        0,
                        len(candles)
                        - SEQUENCE_LOOKBACK,
                    ),
                    len(candles),
                ):

                    candle = candles[index]

                    high = candle_value(
                        candle,
                        "high",
                    )

                    low = candle_value(
                        candle,
                        "low",
                    )

                    close = candle_value(
                        candle,
                        "close",
                    )

                    if None in (
                        high,
                        low,
                        close,
                    ):
                        continue

                    reaction = False
                    direction = None

                    if zone_type == "RESISTANCE":

                        if (
                            high >= lower
                            and close < lower
                        ):

                            reaction = True
                            direction = "SHORT"

                    elif zone_type == "SUPPORT":

                        if (
                            low <= upper
                            and close > upper
                        ):

                            reaction = True
                            direction = "LONG"

                    if not reaction:
                        continue

                    score = min(
                        100,
                        int(
                            importance * 0.7
                            + priority[
                                timeframe
                            ] * 10
                        ),
                    )

                    candidates.append(
                        {
                            "detected": True,
                            "context_direction": direction,
                            "timeframe": timeframe,
                            "zone_type": zone_type,
                            "lower": lower,
                            "upper": upper,
                            "importance": importance,
                            "reaction_score": score,
                            "index": index,
                            "time": candle_time(
                                candle
                            ),
                        }
                    )

    if not candidates:

        return {
            "detected": False,
            "context_direction": None,
        }

    candidates.sort(
        key=lambda item: (
            priority.get(
                item["timeframe"],
                0,
            ),
            item["reaction_score"],
            item["index"],
        ),
        reverse=True,
    )

    return candidates[0]


# ============================================================
# FIND EVENT AFTER ANOTHER EVENT
# ============================================================

def find_event_after(
    events: List[Dict[str, Any]],
    start_index: int,
    direction: Optional[str] = None,
) -> Optional[Dict[str, Any]]:

    candidates = []

    for event in events:

        event_index = event.get(
            "index"
        )

        if event_index is None:
            continue

        if event_index <= start_index:
            continue

        if (
            event_index - start_index
            > MAX_EVENT_GAP
        ):
            continue

        if (
            direction is not None
            and event.get("direction")
            != direction
        ):
            continue

        candidates.append(
            event
        )

    if not candidates:
        return None

    return min(
        candidates,
        key=lambda event: event["index"],
    )


# ============================================================
# LOCAL STRUCTURE BREAK
# ============================================================

def detect_local_structure_break(
    candles: List[Dict[str, Any]],
    sweep: Dict[str, Any],
    displacement: Dict[str, Any],
    reaction_direction: str,
) -> Dict[str, Any]:

    """
    V7 CORE FUNCTION

    Instead of using the entire historical pivot map,
    build LOCAL structure around the current reaction.

    Sequence:

        Sweep
          ↓
        Displacement
          ↓
        local swing
          ↓
        break of local swing

    This prevents unrelated historical BOS events from
    being interpreted as confirmation.
    """

    sweep_index = sweep.get(
        "index"
    )

    displacement_index = displacement.get(
        "index"
    )

    if (
        sweep_index is None
        or displacement_index is None
    ):

        return {
            "detected": False,
            "direction": None,
            "type": None,
            "index": None,
            "broken_level": None,
            "reference_pivot_index": None,
            "reason": (
                "Missing sweep or displacement."
            ),
        }

    # --------------------------------------------------------
    # Structure must exist AFTER the sweep.
    # We inspect the candles between the sweep and the
    # displacement to establish the local reaction structure.
    # --------------------------------------------------------

    structure_start = sweep_index + 1

    structure_end = min(
        len(candles),
        displacement_index
        + STRUCTURE_WINDOW
        + 1,
    )

    local_candles = candles[
        structure_start:structure_end
    ]

    if len(local_candles) < 5:

        return {
            "detected": False,
            "direction": None,
            "type": None,
            "index": None,
            "broken_level": None,
            "reference_pivot_index": None,
            "reason": (
                "Not enough candles to "
                "establish local structure."
            ),
        }

    # --------------------------------------------------------
    # Find local pivots.
    # --------------------------------------------------------

    local_highs, local_lows = detect_pivots(
        local_candles
    )

    # Convert local indexes back into indexes
    # from the full candle array.

    for pivot in local_highs:

        pivot["index"] += structure_start

    for pivot in local_lows:

        pivot["index"] += structure_start

    # --------------------------------------------------------
    # If no local pivot exists, we can still establish
    # a micro-structure from the candles immediately after
    # the displacement.
    # --------------------------------------------------------

    if reaction_direction == "BULLISH":

        reference_high = None

        for pivot in local_highs:

            if (
                pivot["index"]
                <= displacement_index
            ):

                reference_high = pivot

        # If there isn't a confirmed pivot before the
        # displacement, use the highest candle immediately
        # before the displacement as a local reference.

        if reference_high is None:

            search_start = max(
                sweep_index + 1,
                displacement_index - 3,
            )

            # A sweep can be immediately followed by the
            # displacement candle. In that case there are no
            # candles in the fallback range. Never call max()
            # on an empty iterable.

            reference_indexes = list(
                range(
                    search_start,
                    displacement_index,
                )
            )

            if reference_indexes:

                reference_index = max(
                    reference_indexes,
                    key=lambda i: candle_value(
                        candles[i],
                        "high",
                        0.0,
                    ),
                )

                reference_high = {
                    "index": reference_index,
                    "price": candle_value(
                        candles[reference_index],
                        "high",
                        0.0,
                    ),
                    "time": candle_time(
                        candles[reference_index]
                    ),
                }

        # ----------------------------------------------------
        # Look for bullish break AFTER displacement.
        # ----------------------------------------------------

        if reference_high is None:

            return {
                "detected": False,
                "direction": None,
                "type": None,
                "index": None,
                "broken_level": None,
                "reference_pivot_index": None,
                "time": None,
                "reason": (
                    "No usable local reaction high was available "
                    "before displacement."
                ),
            }

        for index in range(
            displacement_index,
            structure_end,
        ):

            close = candle_value(
                candles[index],
                "close",
            )

            if (
                close is None
                or reference_high is None
            ):
                continue

            if (
                close
                > reference_high["price"]
            ):

                return {
                    "detected": True,
                    "direction": "BULLISH",
                    "type": "BOS",
                    "index": index,
                    "broken_level": reference_high[
                        "price"
                    ],
                    "reference_pivot_index": reference_high[
                        "index"
                    ],
                    "time": candle_time(
                        candles[index]
                    ),
                    "reason": (
                        "Price broke the local "
                        "reaction high after "
                        "bullish displacement."
                    ),
                }

    # --------------------------------------------------------
    # BEARISH LOCAL BREAK
    # --------------------------------------------------------

    if reaction_direction == "BEARISH":

        reference_low = None

        for pivot in local_lows:

            if (
                pivot["index"]
                <= displacement_index
            ):

                reference_low = pivot

        if reference_low is None:

            search_start = max(
                sweep_index + 1,
                displacement_index - 3,
            )

            # A sweep can be immediately followed by the
            # displacement candle. In that case there are no
            # candles in the fallback range. Never call min()
            # on an empty iterable.

            reference_indexes = list(
                range(
                    search_start,
                    displacement_index,
                )
            )

            if reference_indexes:

                reference_index = min(
                    reference_indexes,
                    key=lambda i: candle_value(
                        candles[i],
                        "low",
                        0.0,
                    ),
                )

                reference_low = {
                    "index": reference_index,
                    "price": candle_value(
                        candles[reference_index],
                        "low",
                        0.0,
                    ),
                    "time": candle_time(
                        candles[reference_index]
                    ),
                }

        # ----------------------------------------------------
        # Look for bearish break AFTER displacement.
        # ----------------------------------------------------

        if reference_low is None:

            return {
                "detected": False,
                "direction": None,
                "type": None,
                "index": None,
                "broken_level": None,
                "reference_pivot_index": None,
                "time": None,
                "reason": (
                    "No usable local reaction low was available "
                    "before displacement."
                ),
            }

        for index in range(
            displacement_index,
            structure_end,
        ):

            close = candle_value(
                candles[index],
                "close",
            )

            if (
                close is None
                or reference_low is None
            ):
                continue

            if (
                close
                < reference_low["price"]
            ):

                return {
                    "detected": True,
                    "direction": "BEARISH",
                    "type": "BOS",
                    "index": index,
                    "broken_level": reference_low[
                        "price"
                    ],
                    "reference_pivot_index": reference_low[
                        "index"
                    ],
                    "time": candle_time(
                        candles[index]
                    ),
                    "reason": (
                        "Price broke the local "
                        "reaction low after "
                        "bearish displacement."
                    ),
                }

    return {
        "detected": False,
        "direction": None,
        "type": None,
        "index": None,
        "broken_level": None,
        "reference_pivot_index": None,
        "time": None,
        "reason": (
            "No local structure break "
            "confirmed after displacement."
        ),
    }


# ============================================================
# BUILD EXECUTION EPISODE
# ============================================================

def build_execution_episode(
    candles: List[Dict[str, Any]],
    key_level: Dict[str, Any],
    sweeps: List[Dict[str, Any]],
    displacements: List[Dict[str, Any]],
    fvgs: List[Dict[str, Any]],
) -> Dict[str, Any]:

    if not key_level.get(
        "detected"
    ):

        return {
            "detected": False,
            "direction": None,
            "chronological": False,
            "valid": False,
            "events": [],
            "reason": (
                "No historical key-level "
                "reaction."
            ),
        }

    context_direction = key_level.get(
        "context_direction"
    )

    candidate_episodes = []

    # --------------------------------------------------------
    # Each sweep gets its OWN episode.
    # --------------------------------------------------------

    for sweep in sweeps:

        sweep_index = sweep.get(
            "index"
        )

        sweep_direction = sweep.get(
            "direction"
        )

        if sweep_index is None:
            continue

        # ----------------------------------------------------
        # Find displacement AFTER THIS SWEEP and in the
        # SAME direction.
        # ----------------------------------------------------

        displacement = find_event_after(
            displacements,
            sweep_index,
            sweep_direction,
        )

        if displacement is None:
            continue

        # ----------------------------------------------------
        # Find LOCAL structure break.
        # ----------------------------------------------------

        structure_break = (
            detect_local_structure_break(
                candles,
                sweep,
                displacement,
                sweep_direction,
            )
        )

        # ----------------------------------------------------
        # FVG must be AFTER displacement and SAME direction.
        # ----------------------------------------------------

        fvg = find_event_after(
            fvgs,
            displacement["index"],
            sweep_direction,
        )

        candidate_episodes.append(
            {
                "sweep": sweep,
                "displacement": displacement,
                "structure": structure_break,
                "fvg": fvg,
            }
        )

    if not candidate_episodes:

        return {
            "detected": True,
            "direction": None,
            "chronological": False,
            "valid": False,
            "events": [
                {
                    "name": "KEY_LEVEL",
                    "index": key_level.get(
                        "index"
                    ),
                    "direction": context_direction,
                }
            ],
            "reason": (
                "No coherent "
                "SWEEP -> DISPLACEMENT "
                "episode detected."
            ),
        }

    # --------------------------------------------------------
    # Prefer most recent coherent episode.
    # --------------------------------------------------------

    candidate_episodes.sort(
        key=lambda episode: (
            episode["sweep"]["index"],
            episode["displacement"]["index"],
        ),
        reverse=True,
    )

    selected = candidate_episodes[0]

    sweep = selected["sweep"]
    displacement = selected["displacement"]
    structure_break = selected["structure"]
    fvg = selected["fvg"]

    reaction_direction = sweep.get(
        "direction"
    )

    # --------------------------------------------------------
    # FVG RETEST
    # --------------------------------------------------------

    fvg_retest = None

    if fvg:

        fvg_retest = detect_fvg_retest(
            candles,
            fvg,
        )

    # --------------------------------------------------------
    # CHRONOLOGY
    # --------------------------------------------------------

    chronological = (
        sweep["index"]
        < displacement["index"]
    )

    if structure_break.get(
        "detected"
    ):

        chronological = (
            chronological
            and displacement["index"]
            <= structure_break["index"]
        )

    if fvg:

        chronological = (
            chronological
            and displacement["index"]
            <= fvg["index"]
        )

    if fvg_retest:

        chronological = (
            chronological
            and fvg["index"]
            < fvg_retest["index"]
        )

    # --------------------------------------------------------
    # VALID EXECUTION SEQUENCE
    #
    # FVG is OPTIONAL.
    # FVG retest is OPTIONAL.
    #
    # Required:
    #     Sweep
    #     Displacement
    #     Local structure break
    # --------------------------------------------------------

    valid = (
        chronological
        and structure_break.get(
            "detected"
        )
        and structure_break.get(
            "direction"
        )
        == reaction_direction
    )

    events = [
        {
            "name": "KEY_LEVEL",
            "index": key_level.get(
                "index"
            ),
            "direction": context_direction,
            "time": key_level.get(
                "time"
            ),
        },
        {
            "name": "SWEEP",
            "index": sweep.get(
                "index"
            ),
            "direction": sweep.get(
                "direction"
            ),
            "time": sweep.get(
                "time"
            ),
        },
        {
            "name": "DISPLACEMENT",
            "index": displacement.get(
                "index"
            ),
            "direction": displacement.get(
                "direction"
            ),
            "time": displacement.get(
                "time"
            ),
        },
    ]

    if structure_break.get(
        "detected"
    ):

        events.append(
            {
                "name": structure_break.get(
                    "type"
                ),
                "index": structure_break.get(
                    "index"
                ),
                "direction": structure_break.get(
                    "direction"
                ),
                "time": structure_break.get(
                    "time"
                ),
            }
        )

    if fvg:

        events.append(
            {
                "name": "FVG",
                "index": fvg.get(
                    "index"
                ),
                "direction": fvg.get(
                    "direction"
                ),
                "time": fvg.get(
                    "time"
                ),
            }
        )

    if fvg_retest:

        events.append(
            {
                "name": "FVG_RETEST",
                "index": fvg_retest.get(
                    "index"
                ),
                "direction": fvg_retest.get(
                    "direction"
                ),
                "time": fvg_retest.get(
                    "time"
                ),
            }
        )

    if valid:

        reason = (
            "LOCAL structure break confirmed "
            "after the same-direction sweep "
            "and displacement."
        )

    elif chronological:

        reason = (
            "Sweep and displacement formed "
            "chronologically, but the local "
            "structure break is not confirmed."
        )

    else:

        reason = (
            "Execution events are not forming "
            "a valid chronological sequence."
        )

    return {
        "detected": True,
        "direction": reaction_direction,
        "chronological": chronological,
        "valid": valid,
        "events": events,
        "sweep": sweep,
        "displacement": displacement,
        "structure": structure_break,
        "fvg": fvg,
        "fvg_retest": fvg_retest,
        "context_direction": context_direction,
        "reason": reason,
    }


# ============================================================
# SETUP STATE
# ============================================================

def determine_setup_state(
    context_direction: Optional[str],
    episode: Dict[str, Any],
) -> str:

    reaction_direction = episode.get(
        "direction"
    )

    if not reaction_direction:
        return "WAITING"

    if (
        context_direction
        and reaction_direction
        != context_direction
    ):

        if episode.get(
            "valid"
        ):

            return "REVERSING"

        return "CONFLICT"

    if episode.get(
        "valid"
    ):

        return "CONFIRMING"

    if (
        episode.get(
            "sweep"
        )
        or episode.get(
            "displacement"
        )
    ):

        return "FORMING"

    return "WAITING"


# ============================================================
# SCORE
# ============================================================

def calculate_score(
    key_level: Dict[str, Any],
    episode: Dict[str, Any],
    state: str,
) -> Tuple[
    int,
    List[str],
]:

    if state in (
        "CONFLICT",
        "REVERSING",
    ):

        return (
            0,
            [
                "Setup state is opposing "
                "or conflicting with HTF context."
            ],
        )

    score = 0
    reasons = []

    if key_level.get(
        "detected"
    ):

        score += 20

        reasons.append(
            "Historical key-level reaction."
        )

    if episode.get(
        "sweep"
    ):

        score += 20

        reasons.append(
            "Liquidity sweep confirmed."
        )

    if episode.get(
        "displacement"
    ):

        score += 20

        reasons.append(
            "Directional displacement confirmed."
        )

    if episode.get(
        "structure",
        {}
    ).get(
        "detected",
        False,
    ):

        score += 25

        reasons.append(
            "Local BOS / CHoCH confirmed."
        )

    if episode.get(
        "fvg"
    ):

        score += 10

        reasons.append(
            "Directional FVG created."
        )

    retest = episode.get(
        "fvg_retest"
    )

    if (
        retest
        and retest.get(
            "rejected"
        )
    ):

        score += 5

        reasons.append(
            "Optional FVG retest rejected."
        )

    return (
        min(
            score,
            100,
        ),
        reasons,
    )


# ============================================================
# TRADE LEVELS
# ============================================================

def calculate_trade_levels(
    current_price: float,
    direction: Optional[str],
    key_level: Dict[str, Any],
    episode: Dict[str, Any],
) -> Dict[str, Any]:

    if not direction:

        return {
            "entry": None,
            "stop": None,
            "target": None,
            "risk_distance": None,
            "rr": RR_MULTIPLE,
            "valid": False,
        }

    entry = current_price

    stop_candidates = []

    lower = safe_float(
        key_level.get(
            "lower"
        )
    )

    upper = safe_float(
        key_level.get(
            "upper"
        )
    )

    sweep = episode.get(
        "sweep"
    )

    structure = episode.get(
        "structure",
        {},
    )

    if direction == "LONG":

        if lower is not None:

            stop_candidates.append(
                lower
            )

        if sweep:

            sweep_price = safe_float(
                sweep.get(
                    "price"
                )
            )

            if sweep_price is not None:

                stop_candidates.append(
                    sweep_price
                )

        broken_level = safe_float(
            structure.get(
                "broken_level"
            )
        )

        if broken_level is not None:

            stop_candidates.append(
                broken_level
            )

        if not stop_candidates:

            return {
                "entry": entry,
                "stop": None,
                "target": None,
                "risk_distance": None,
                "rr": RR_MULTIPLE,
                "valid": False,
            }

        stop = min(
            stop_candidates
        )

        if stop >= entry:

            return {
                "entry": entry,
                "stop": None,
                "target": None,
                "risk_distance": None,
                "rr": RR_MULTIPLE,
                "valid": False,
            }

        risk_distance = (
            entry - stop
        )

        target = (
            entry
            + risk_distance
            * RR_MULTIPLE
        )

    else:

        if upper is not None:

            stop_candidates.append(
                upper
            )

        if sweep:

            sweep_price = safe_float(
                sweep.get(
                    "price"
                )
            )

            if sweep_price is not None:

                stop_candidates.append(
                    sweep_price
                )

        broken_level = safe_float(
            structure.get(
                "broken_level"
            )
        )

        if broken_level is not None:

            stop_candidates.append(
                broken_level
            )

        if not stop_candidates:

            return {
                "entry": entry,
                "stop": None,
                "target": None,
                "risk_distance": None,
                "rr": RR_MULTIPLE,
                "valid": False,
            }

        stop = max(
            stop_candidates
        )

        if stop <= entry:

            return {
                "entry": entry,
                "stop": None,
                "target": None,
                "risk_distance": None,
                "rr": RR_MULTIPLE,
                "valid": False,
            }

        risk_distance = (
            stop - entry
        )

        target = (
            entry
            - risk_distance
            * RR_MULTIPLE
        )

    return {
        "entry": entry,
        "stop": stop,
        "target": target,
        "risk_distance": risk_distance,
        "rr": RR_MULTIPLE,
        "valid": risk_distance > 0,
    }


# ============================================================
# MAIN ANALYSIS
# ============================================================

def analyze_execution(
    snapshot: Dict[str, Any],
    historical_map: Optional[
        Dict[str, Any]
    ] = None,
) -> Dict[str, Any]:

    candles = get_completed_candles(
        snapshot,
        "5M",
    )

    if len(candles) < 20:

        return {
            "market": MARKET,
            "symbol": SYMBOL,
            "error": (
                "Insufficient 5M candle data."
            ),
            "trade_permission": False,
            "live_order": False,
        }

    current_price = safe_float(
        snapshot
        .get(
            "current_price",
            {},
        )
        .get(
            "bid"
        ),
        candle_value(
            candles[-1],
            "close",
        ),
    )

    if current_price is None:

        current_price = candle_value(
            candles[-1],
            "close",
            0.0,
        )

    swing_highs, swing_lows = detect_pivots(
        candles
    )

    structure = classify_structure(
        swing_highs,
        swing_lows,
    )

    sweeps = detect_liquidity_sweeps(
        candles
    )

    displacements = detect_displacements(
        candles
    )

    fvgs = detect_fvgs(
        candles
    )

    key_level = detect_key_level_reaction(
        candles,
        historical_map or {},
    )

    episode = build_execution_episode(
        candles,
        key_level,
        sweeps,
        displacements,
        fvgs,
    )

    state = determine_setup_state(
        key_level.get(
            "context_direction"
        ),
        episode,
    )

    score, score_reasons = calculate_score(
        key_level,
        episode,
        state,
    )

    execution_direction = None

    if (
        episode.get(
            "valid"
        )
        and key_level.get(
            "context_direction"
        )
        == episode.get(
            "direction"
        )
    ):

        execution_direction = episode.get(
            "direction"
        )

    levels = calculate_trade_levels(
        current_price,
        execution_direction,
        key_level,
        episode,
    )

    return {
        "market": MARKET,
        "symbol": SYMBOL,
        "current_price": current_price,

        "structure": structure,

        "historical_key_level": key_level,

        "reaction_direction": episode.get(
            "direction"
        ),

        "execution_direction": execution_direction,

        "liquidity_sweeps": sweeps,

        "displacements": displacements,

        "fvgs": fvgs,

        "execution_episode": episode,

        "setup_state": state,

        "execution_score": score,

        "score_reasons": score_reasons,

        "trade_levels": levels,

        "trade_permission": False,

        "live_order": False,
    }


# ============================================================
# REPORT
# ============================================================

def print_execution_report(
    result: Dict[str, Any],
) -> None:

    print()

    print("=" * 72)

    print(
        "      AI TRADING CITY - "
        "5M EXECUTION ENGINE V7.0"
    )

    print(
        "      LOCAL STRUCTURE BREAK ENGINE"
    )

    print("=" * 72)

    print()

    print("MARKET")

    print("-" * 72)

    print(
        f"Market:        "
        f"{result.get('market')}"
    )

    print(
        f"Symbol:        "
        f"{result.get('symbol')}"
    )

    print(
        f"Current Price: "
        f"{result.get('current_price')}"
    )

    # ========================================================
    # STRUCTURE
    # ========================================================

    structure = result.get(
        "structure",
        {},
    )

    print()

    print("5M STRUCTURE")

    print("-" * 72)

    print(
        f"Bias:              "
        f"{structure.get('bias')}"
    )

    print(
        f"Structure:         "
        f"{structure.get('structure')}"
    )

    latest_high = structure.get(
        "latest_swing_high"
    )

    latest_low = structure.get(
        "latest_swing_low"
    )

    print(
        "Latest swing high: "
        f"{latest_high.get('price') if latest_high else None}"
    )

    print(
        "Latest swing low:  "
        f"{latest_low.get('price') if latest_low else None}"
    )

    # ========================================================
    # KEY LEVEL
    # ========================================================

    key_level = result.get(
        "historical_key_level",
        {},
    )

    print()

    print("HISTORICAL KEY LEVEL")

    print("-" * 72)

    print(
        f"Detected:          "
        f"{key_level.get('detected', False)}"
    )

    print(
        f"Context direction: "
        f"{key_level.get('context_direction')}"
    )

    print(
        f"Timeframe:         "
        f"{key_level.get('timeframe')}"
    )

    print(
        f"Zone type:         "
        f"{key_level.get('zone_type')}"
    )

    print(
        f"Zone:              "
        f"{key_level.get('lower')} - "
        f"{key_level.get('upper')}"
    )

    print(
        f"Importance:        "
        f"{key_level.get('importance')}"
    )

    print(
        f"Reaction score:    "
        f"{key_level.get('reaction_score')}/100"
    )

    # ========================================================
    # PRICE ACTION
    # ========================================================

    print()

    print("5M PRICE ACTION")

    print("-" * 72)

    print(
        f"Reaction direction: "
        f"{result.get('reaction_direction')}"
    )

    print(
        f"Execution direction: "
        f"{result.get('execution_direction')}"
    )

    # ========================================================
    # EXECUTION EPISODE
    # ========================================================

    episode = result.get(
        "execution_episode",
        {},
    )

    print()

    print("EVENT-LINKED EXECUTION EPISODE")

    print("-" * 72)

    print(
        f"Detected:          "
        f"{episode.get('detected')}"
    )

    print(
        f"Direction:         "
        f"{episode.get('direction')}"
    )

    print(
        f"Chronological:     "
        f"{episode.get('chronological')}"
    )

    print(
        f"Sequence valid:    "
        f"{episode.get('valid')}"
    )

    print(
        f"Reason:            "
        f"{episode.get('reason')}"
    )

    print()

    print("EVENT CHAIN:")

    for event in episode.get(
        "events",
        [],
    ):

        index = event.get(
            "index"
        )

        direction = event.get(
            "direction"
        )

        time = event.get(
            "time"
        )

        print(
            f"  {event.get('name')}"
            f" -> {direction}"
            f" | candle {index}"
            f" | {time}"
        )

    # ========================================================
    # SWEEP
    # ========================================================

    sweep = episode.get(
        "sweep"
    )

    print()

    print("LIQUIDITY SWEEP")

    print("-" * 72)

    if sweep:

        print(
            "Detected:          True"
        )

        print(
            f"Direction:         "
            f"{sweep.get('direction')}"
        )

        print(
            f"Strength:          "
            f"{sweep.get('strength')}"
        )

        print(
            f"Swept level:       "
            f"{sweep.get('swept_level')}"
        )

        print(
            f"Time:              "
            f"{sweep.get('time')}"
        )

    else:

        print(
            "Detected:          False"
        )

    # ========================================================
    # DISPLACEMENT
    # ========================================================

    displacement = episode.get(
        "displacement"
    )

    print()

    print("DISPLACEMENT")

    print("-" * 72)

    if displacement:

        print(
            "Detected:          True"
        )

        print(
            f"Direction:         "
            f"{displacement.get('direction')}"
        )

        print(
            f"Strength:          "
            f"{displacement.get('strength')}"
        )

        print(
            f"Body ratio:        "
            f"{displacement.get('body_ratio'):.2f}"
        )

        print(
            f"Expansion:         "
            f"{displacement.get('expansion'):.2f}"
        )

        print(
            f"Time:              "
            f"{displacement.get('time')}"
        )

    else:

        print(
            "Detected:          False"
        )

    # ========================================================
    # LOCAL STRUCTURE
    # ========================================================

    local_structure = episode.get(
        "structure",
        {},
    )

    print()

    print("LOCAL STRUCTURE BREAK")

    print("-" * 72)

    print(
        f"Detected:          "
        f"{local_structure.get('detected', False)}"
    )

    print(
        f"Direction:         "
        f"{local_structure.get('direction')}"
    )

    print(
        f"Type:              "
        f"{local_structure.get('type')}"
    )

    print(
        f"Broken level:      "
        f"{local_structure.get('broken_level')}"
    )

    print(
        f"Reference pivot:   "
        f"{local_structure.get('reference_pivot_index')}"
    )

    print(
        f"Time:              "
        f"{local_structure.get('time')}"
    )

    print(
        f"Reason:            "
        f"{local_structure.get('reason')}"
    )

    # ========================================================
    # FVG
    # ========================================================

    fvg = episode.get(
        "fvg"
    )

    print()

    print("FVG")

    print("-" * 72)

    if fvg:

        print(
            "Detected:          True"
        )

        print(
            f"Direction:         "
            f"{fvg.get('direction')}"
        )

        print(
            f"Zone:              "
            f"{fvg.get('lower')} - "
            f"{fvg.get('upper')}"
        )

        print(
            f"Time:              "
            f"{fvg.get('time')}"
        )

    else:

        print(
            "Detected:          False"
        )

    # ========================================================
    # FVG RETEST
    # ========================================================

    retest = episode.get(
        "fvg_retest"
    )

    print()

    print("FVG RETEST")

    print("-" * 72)

    if retest:

        print(
            "Detected:          True"
        )

        print(
            f"Direction:         "
            f"{retest.get('direction')}"
        )

        print(
            f"Rejected:          "
            f"{retest.get('rejected')}"
        )

        print(
            f"Time:              "
            f"{retest.get('time')}"
        )

    else:

        print(
            "Detected:          False"
        )

    # ========================================================
    # VERDICT
    # ========================================================

    print()

    print("SETUP VERDICT")

    print("-" * 72)

    state = result.get(
        "setup_state"
    )

    print(
        f"State: {state}"
    )

    if state == "CONFIRMING":

        print(
            "  + HTF context and 5M reaction agree."
        )

        print(
            "  + Sweep -> displacement -> "
            "LOCAL structure break confirmed."
        )

    elif state == "REVERSING":

        print(
            "  + 5M has completed an opposing "
            "reaction sequence."
        )

        print(
            "  + This may represent a genuine "
            "structure reversal."
        )

    elif state == "FORMING":

        print(
            "  + Reaction is developing."
        )

        print(
            "  + Waiting for LOCAL structure break."
        )

    elif state == "CONFLICT":

        print(
            "  + Directional evidence conflicts."
        )

        print(
            "  + No trade-ready sequence."
        )

    else:

        print(
            "  + No confirmed execution sequence."
        )

    # ========================================================
    # SCORE
    # ========================================================

    print()

    print("EXECUTION SCORE")

    print("-" * 72)

    print(
        f"Score: "
        f"{result.get('execution_score')}/100"
    )

    for reason in result.get(
        "score_reasons",
        [],
    ):

        print(
            f"  + {reason}"
        )

    # ========================================================
    # TRADE LEVELS
    # ========================================================

    levels = result.get(
        "trade_levels",
        {},
    )

    print()

    print("PROPOSED TRADE LEVELS")

    print("-" * 72)

    print(
        f"Entry:             "
        f"{levels.get('entry')}"
    )

    print(
        f"Stop:              "
        f"{levels.get('stop')}"
    )

    print(
        f"Target:            "
        f"{levels.get('target')}"
    )

    print(
        f"Risk distance:     "
        f"{levels.get('risk_distance')}"
    )

    print(
        f"RR:                "
        f"1:{levels.get('rr')}"
    )

    print(
        f"Levels valid:      "
        f"{levels.get('valid')}"
    )

    # ========================================================
    # FINAL GATE
    # ========================================================

    print()

    print("FINAL TRADE GATE")

    print("-" * 72)

    print(
        "Trade permission:  "
        "NOT DECIDED BY THIS ENGINE"
    )

    print(
        "Hard gate:"
    )

    print(
        "  4H + 1H + 15M must agree (trend gate); 5M is entry timing only."
    )

    print()

    print(
        "Live order:        NONE"
    )

    print()

    print("=" * 72)

    print(
        "5M EXECUTION ENGINE V7.0 COMPLETE"
    )

    print("=" * 72)


# ============================================================
# STANDALONE TEST
# ============================================================

if __name__ == "__main__":

    snapshot = get_market_snapshot()

    try:

        from agents.key_level_engine import (
            analyze_market,
        )

        historical_map = analyze_market(
            snapshot
        )

    except Exception as error:

        print()

        print(
            "WARNING: Historical key-level "
            "engine could not be loaded:"
        )

        print(
            error
        )

        historical_map = {}

    result = analyze_execution(
        snapshot,
        historical_map,
    )

    print_execution_report(
        result
    )