"""
AI TRADING CITY
M30 / M15 REACTION & STRUCTURE ENGINE V3.0

Purpose:
    Connect the Historical Price Zone Engine to the M30/M15
    reaction and structure analysis.

Architecture:

    DAILY
       ↓
    4H HISTORICAL LEVEL
       ↓
    1H HISTORICAL LEVEL
       ↓
    M30 REACTION / STRUCTURE
       ↓
    M15 REACTION / STRUCTURE
       ↓
    5M ENTRY CONFIRMATION

Important:
    This engine DOES NOT give final trade permission.

    Final hard trading gate remains:

        4H + 1H + 5M
        ALL MUST AGREE

M30/M15 are contextual reaction and structure confirmation.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple
from statistics import mean
from datetime import datetime


# ---------------------------------------------------------------------------
# IMPORT LIVE MARKET DATA
# ---------------------------------------------------------------------------

from data.mt5_market_data import get_market_snapshot


# ---------------------------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------------------------

MARKET = "XAU/USD"
SYMBOL = "XAUUSD"

REACTION_LOOKBACK = 12
STRUCTURE_LOOKBACK = 80
PIVOT_LEFT = 2
PIVOT_RIGHT = 2

DISPLACEMENT_BODY_RATIO = 0.60
DISPLACEMENT_EXPANSION = 1.50

HTF_TIMEFRAMES = ["Daily", "4H", "1H"]
LOWER_TIMEFRAMES = ["M30", "M15"]


# ---------------------------------------------------------------------------
# BASIC HELPERS
# ---------------------------------------------------------------------------

def safe_float(value: Any) -> Optional[float]:
    """Safely convert a value to float."""
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def candle_value(candle: Dict[str, Any], key: str) -> Optional[float]:
    """Read a candle OHLC value."""
    if not isinstance(candle, dict):
        return None

    return safe_float(candle.get(key))


def candle_time(candle: Dict[str, Any]) -> Any:
    """Return candle timestamp if available."""
    if not isinstance(candle, dict):
        return None

    return candle.get("time")


def valid_candle(candle: Dict[str, Any]) -> bool:
    """Check that a candle contains usable OHLC data."""
    if not isinstance(candle, dict):
        return False

    return all(
        candle_value(candle, key) is not None
        for key in ("open", "high", "low", "close")
    )


def completed_candles(candles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Remove malformed candles.

    The MT5 data engine already removes the forming candle where appropriate,
    so this function intentionally does not attempt to guess completion time.
    """
    if not isinstance(candles, list):
        return []

    return [c for c in candles if valid_candle(c)]


# ---------------------------------------------------------------------------
# ATR
# ---------------------------------------------------------------------------

def calculate_atr(
    candles: List[Dict[str, Any]],
    period: int = 14,
) -> float:
    """Calculate a simple ATR."""
    if len(candles) < 2:
        return 0.0

    true_ranges = []

    for i in range(1, len(candles)):
        current = candles[i]
        previous = candles[i - 1]

        high = candle_value(current, "high")
        low = candle_value(current, "low")
        previous_close = candle_value(previous, "close")

        if high is None or low is None or previous_close is None:
            continue

        tr = max(
            high - low,
            abs(high - previous_close),
            abs(low - previous_close),
        )

        true_ranges.append(tr)

    if not true_ranges:
        return 0.0

    return mean(true_ranges[-period:])


# ---------------------------------------------------------------------------
# PIVOT DETECTION
# ---------------------------------------------------------------------------

def detect_pivots(
    candles: List[Dict[str, Any]],
    left: int = PIVOT_LEFT,
    right: int = PIVOT_RIGHT,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Detect confirmed swing highs and lows.

    A pivot is confirmed only after 'right' candles exist to its right.
    """

    swing_highs = []
    swing_lows = []

    if len(candles) < left + right + 1:
        return swing_highs, swing_lows

    for i in range(left, len(candles) - right):

        current_high = candle_value(candles[i], "high")
        current_low = candle_value(candles[i], "low")

        if current_high is None or current_low is None:
            continue

        left_highs = [
            candle_value(candles[j], "high")
            for j in range(i - left, i)
        ]

        right_highs = [
            candle_value(candles[j], "high")
            for j in range(i + 1, i + right + 1)
        ]

        left_lows = [
            candle_value(candles[j], "low")
            for j in range(i - left, i)
        ]

        right_lows = [
            candle_value(candles[j], "low")
            for j in range(i + 1, i + right + 1)
        ]

        if (
            all(v is not None for v in left_highs + right_highs)
            and current_high >= max(left_highs)
            and current_high >= max(right_highs)
        ):
            swing_highs.append(
                {
                    "index": i,
                    "price": current_high,
                    "time": candle_time(candles[i]),
                }
            )

        if (
            all(v is not None for v in left_lows + right_lows)
            and current_low <= min(left_lows)
            and current_low <= min(right_lows)
        ):
            swing_lows.append(
                {
                    "index": i,
                    "price": current_low,
                    "time": candle_time(candles[i]),
                }
            )

    return swing_highs, swing_lows


# ---------------------------------------------------------------------------
# STRUCTURE CLASSIFICATION
# ---------------------------------------------------------------------------

def classify_structure(
    swing_highs: List[Dict[str, Any]],
    swing_lows: List[Dict[str, Any]],
) -> Dict[str, Any]:

    if len(swing_highs) < 2 or len(swing_lows) < 2:
        return {
            "bias": "NEUTRAL",
            "structure": "DEVELOPING",
        }

    previous_high = swing_highs[-2]["price"]
    latest_high = swing_highs[-1]["price"]

    previous_low = swing_lows[-2]["price"]
    latest_low = swing_lows[-1]["price"]

    higher_high = latest_high > previous_high
    higher_low = latest_low > previous_low

    lower_high = latest_high < previous_high
    lower_low = latest_low < previous_low

    if higher_high and higher_low:
        return {
            "bias": "BULLISH",
            "structure": "HH_HL",
        }

    if lower_high and lower_low:
        return {
            "bias": "BEARISH",
            "structure": "LH_LL",
        }

    if higher_high or higher_low:
        return {
            "bias": "BULLISH",
            "structure": "DEVELOPING_BULLISH",
        }

    if lower_high or lower_low:
        return {
            "bias": "BEARISH",
            "structure": "DEVELOPING_BEARISH",
        }

    return {
        "bias": "NEUTRAL",
        "structure": "RANGE",
    }


# ---------------------------------------------------------------------------
# BOS / CHoCH
# ---------------------------------------------------------------------------

def detect_structure_change(
    candles: List[Dict[str, Any]],
    swing_highs: List[Dict[str, Any]],
    swing_lows: List[Dict[str, Any]],
) -> Dict[str, Any]:

    result = {
        "bos": None,
        "choch": None,
        "broken_level": None,
        "direction": None,
    }

    if len(candles) < 3:
        return result

    latest_close = candle_value(candles[-1], "close")

    if latest_close is None:
        return result

    previous_structure = classify_structure(
        swing_highs[:-1],
        swing_lows[:-1],
    )

    current_structure = classify_structure(
        swing_highs,
        swing_lows,
    )

    previous_bias = previous_structure["bias"]
    current_bias = current_structure["bias"]

    if swing_highs:
        latest_swing_high = swing_highs[-1]["price"]

        if latest_close > latest_swing_high:
            result["broken_level"] = latest_swing_high
            result["direction"] = "BULLISH"

            if previous_bias == "BEARISH":
                result["choch"] = "BULLISH"
            else:
                result["bos"] = "BULLISH"

            return result

    if swing_lows:
        latest_swing_low = swing_lows[-1]["price"]

        if latest_close < latest_swing_low:
            result["broken_level"] = latest_swing_low
            result["direction"] = "BEARISH"

            if previous_bias == "BULLISH":
                result["choch"] = "BEARISH"
            else:
                result["bos"] = "BEARISH"

            return result

    return result


# ---------------------------------------------------------------------------
# LIQUIDITY SWEEP
# ---------------------------------------------------------------------------

def detect_liquidity_sweep(
    candles: List[Dict[str, Any]],
) -> Dict[str, Any]:

    if len(candles) < 2:
        return {
            "detected": False,
            "direction": None,
            "strength": "NONE",
        }

    current = candles[-1]
    previous = candles[-2]

    current_high = candle_value(current, "high")
    current_low = candle_value(current, "low")
    current_close = candle_value(current, "close")

    previous_high = candle_value(previous, "high")
    previous_low = candle_value(previous, "low")

    if None in (
        current_high,
        current_low,
        current_close,
        previous_high,
        previous_low,
    ):
        return {
            "detected": False,
            "direction": None,
            "strength": "NONE",
        }

    candle_range = current_high - current_low

    if candle_range <= 0:
        return {
            "detected": False,
            "direction": None,
            "strength": "NONE",
        }

    # Bullish liquidity sweep:
    # price takes previous low then closes back above it.
    if current_low < previous_low and current_close > previous_low:

        rejection = current_close - current_low
        ratio = rejection / candle_range

        if ratio >= 0.65:
            strength = "STRONG"
        elif ratio >= 0.45:
            strength = "MODERATE"
        else:
            strength = "WEAK"

        return {
            "detected": True,
            "direction": "BULLISH",
            "strength": strength,
            "rejection_ratio": round(ratio, 3),
        }

    # Bearish liquidity sweep:
    # price takes previous high then closes back below it.
    if current_high > previous_high and current_close < previous_high:

        rejection = current_high - current_close
        ratio = rejection / candle_range

        if ratio >= 0.65:
            strength = "STRONG"
        elif ratio >= 0.45:
            strength = "MODERATE"
        else:
            strength = "WEAK"

        return {
            "detected": True,
            "direction": "BEARISH",
            "strength": strength,
            "rejection_ratio": round(ratio, 3),
        }

    return {
        "detected": False,
        "direction": None,
        "strength": "NONE",
    }


# ---------------------------------------------------------------------------
# DISPLACEMENT
# ---------------------------------------------------------------------------

def detect_displacement(
    candles: List[Dict[str, Any]],
) -> Dict[str, Any]:

    if len(candles) < 6:
        return {
            "detected": False,
            "direction": None,
            "strength": "NONE",
        }

    current = candles[-1]

    open_price = candle_value(current, "open")
    high = candle_value(current, "high")
    low = candle_value(current, "low")
    close = candle_value(current, "close")

    if None in (open_price, high, low, close):
        return {
            "detected": False,
            "direction": None,
            "strength": "NONE",
        }

    candle_range = high - low
    body = abs(close - open_price)

    if candle_range <= 0:
        return {
            "detected": False,
            "direction": None,
            "strength": "NONE",
        }

    body_ratio = body / candle_range

    recent_ranges = []

    for candle in candles[-6:-1]:
        c_high = candle_value(candle, "high")
        c_low = candle_value(candle, "low")

        if c_high is not None and c_low is not None:
            recent_ranges.append(c_high - c_low)

    if not recent_ranges:
        return {
            "detected": False,
            "direction": None,
            "strength": "NONE",
        }

    average_range = mean(recent_ranges)

    expansion = candle_range / average_range if average_range > 0 else 0

    detected = (
        body_ratio >= DISPLACEMENT_BODY_RATIO
        and expansion >= DISPLACEMENT_EXPANSION
    )

    if not detected:
        return {
            "detected": False,
            "direction": None,
            "strength": "NONE",
            "body_ratio": round(body_ratio, 3),
            "expansion": round(expansion, 3),
        }

    direction = "BULLISH" if close > open_price else "BEARISH"

    if body_ratio >= 0.75 and expansion >= 2.0:
        strength = "VERY_STRONG"
    elif body_ratio >= 0.68 and expansion >= 1.75:
        strength = "STRONG"
    else:
        strength = "MODERATE"

    return {
        "detected": True,
        "direction": direction,
        "strength": strength,
        "body_ratio": round(body_ratio, 3),
        "expansion": round(expansion, 3),
    }


# ---------------------------------------------------------------------------
# ZONE EXTRACTION
# ---------------------------------------------------------------------------

def normalise_zone(
    zone: Dict[str, Any],
    source_timeframe: str,
    zone_type: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Convert the Historical Price Zone Engine's zone schema into the
    structure required by this engine.

    IMPORTANT:
        Historical Price Zone Engine uses:

            lower
            upper

        NOT:

            low
            high
    """

    if not isinstance(zone, dict):
        return None

    lower = safe_float(zone.get("lower"))
    upper = safe_float(zone.get("upper"))
    centre = safe_float(zone.get("centre"))

    if lower is None or upper is None:
        return None

    if upper < lower:
        lower, upper = upper, lower

    if centre is None:
        centre = (lower + upper) / 2

    detected_type = zone_type or zone.get("zone_type")

    if detected_type is None:
        return None

    detected_type = str(detected_type).upper()

    if detected_type not in ("SUPPORT", "RESISTANCE"):
        return None

    return {
        "source_timeframe": source_timeframe,
        "zone_type": detected_type,
        "lower": lower,
        "upper": upper,
        "centre": centre,
        "importance": safe_float(zone.get("importance_score")) or 0.0,
        "historical_touches": int(
            safe_float(zone.get("historical_touches")) or 0
        ),
        "strong_reactions": int(
            safe_float(zone.get("strong_reactions")) or 0
        ),
        "strongest_reaction_atr": (
            safe_float(zone.get("strongest_reaction_atr")) or 0.0
        ),
        "average_reaction_atr": (
            safe_float(zone.get("average_reaction_atr")) or 0.0
        ),
        "state": zone.get("state"),
        "currently_interacting": bool(
            zone.get("currently_interacting", False)
        ),
        "distance_atr": safe_float(zone.get("distance_atr")),
        "distance_from_price": safe_float(
            zone.get("distance_from_price")
        ),
    }


def extract_historical_zones(
    historical_map: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """
    Extract Daily / 4H / 1H zones from the ACTUAL V5 Historical Price
    Zone Engine schema.

    Actual structure:

        result["timeframes"]["Daily"]["resistance_zones"]
        result["timeframes"]["Daily"]["support_zones"]

        result["timeframes"]["4H"]["resistance_zones"]
        result["timeframes"]["4H"]["support_zones"]

        result["timeframes"]["1H"]["resistance_zones"]
        result["timeframes"]["1H"]["support_zones"]
    """

    zones: List[Dict[str, Any]] = []

    if not isinstance(historical_map, dict):
        return zones

    timeframes = historical_map.get("timeframes")

    if not isinstance(timeframes, dict):
        return zones

    for timeframe in HTF_TIMEFRAMES:

        timeframe_data = timeframes.get(timeframe)

        if not isinstance(timeframe_data, dict):
            continue

        resistance_zones = timeframe_data.get("resistance_zones", [])
        support_zones = timeframe_data.get("support_zones", [])

        if isinstance(resistance_zones, list):
            for zone in resistance_zones:
                normalised = normalise_zone(
                    zone,
                    timeframe,
                    "RESISTANCE",
                )

                if normalised:
                    zones.append(normalised)

        if isinstance(support_zones, list):
            for zone in support_zones:
                normalised = normalise_zone(
                    zone,
                    timeframe,
                    "SUPPORT",
                )

                if normalised:
                    zones.append(normalised)

    return zones


# ---------------------------------------------------------------------------
# HISTORICAL MAP LOADER
# ---------------------------------------------------------------------------

def load_historical_map(
    snapshot: Dict[str, Any],
) -> Dict[str, Any]:

    try:
        from agents.key_level_engine import analyze_market

        result = analyze_market(snapshot)

        if isinstance(result, dict):
            return result

    except Exception as exc:
        return {
            "available": False,
            "error": str(exc),
        }

    return {
        "available": False,
        "error": "Historical Price Zone Engine returned no dictionary.",
    }


# ---------------------------------------------------------------------------
# ZONE INTERACTION
# ---------------------------------------------------------------------------

def candle_interacts_with_zone(
    candle: Dict[str, Any],
    zone: Dict[str, Any],
) -> bool:

    high = candle_value(candle, "high")
    low = candle_value(candle, "low")

    lower = safe_float(zone.get("lower"))
    upper = safe_float(zone.get("upper"))

    if None in (high, low, lower, upper):
        return False

    return high >= lower and low <= upper


def recent_zone_reaction(
    candles: List[Dict[str, Any]],
    zone: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Determine whether recent M30/M15 candles are reacting from a
    historical HTF zone.
    """

    if not candles:
        return {
            "detected": False,
            "direction": None,
            "reason": "No candles available",
        }

    recent = candles[-REACTION_LOOKBACK:]

    lower = safe_float(zone.get("lower"))
    upper = safe_float(zone.get("upper"))
    zone_type = zone.get("zone_type")

    if None in (lower, upper):
        return {
            "detected": False,
            "direction": None,
            "reason": "Invalid zone",
        }

    interacting = [
        candle
        for candle in recent
        if candle_interacts_with_zone(candle, zone)
    ]

    if not interacting:
        return {
            "detected": False,
            "direction": None,
            "reason": "No recent reaction",
        }

    bullish_count = 0
    bearish_count = 0

    for candle in interacting:
        open_price = candle_value(candle, "open")
        close = candle_value(candle, "close")

        if open_price is None or close is None:
            continue

        if close > open_price:
            bullish_count += 1
        elif close < open_price:
            bearish_count += 1

    # Resistance should ideally produce bearish reaction.
    if zone_type == "RESISTANCE":

        if bearish_count > bullish_count:
            return {
                "detected": True,
                "direction": "BEARISH",
                "reason": "Recent bearish reaction from historical resistance",
                "interacting_candles": len(interacting),
                "bullish_candles": bullish_count,
                "bearish_candles": bearish_count,
            }

        return {
            "detected": True,
            "direction": "NEUTRAL",
            "reason": "Price interacting with historical zone",
            "interacting_candles": len(interacting),
            "bullish_candles": bullish_count,
            "bearish_candles": bearish_count,
        }

    # Support should ideally produce bullish reaction.
    if zone_type == "SUPPORT":

        if bullish_count > bearish_count:
            return {
                "detected": True,
                "direction": "BULLISH",
                "reason": "Recent bullish reaction from historical support",
                "interacting_candles": len(interacting),
                "bullish_candles": bullish_count,
                "bearish_candles": bearish_count,
            }

        return {
            "detected": True,
            "direction": "NEUTRAL",
            "reason": "Price interacting with historical zone",
            "interacting_candles": len(interacting),
            "bullish_candles": bullish_count,
            "bearish_candles": bearish_count,
        }

    return {
        "detected": False,
        "direction": None,
        "reason": "Unknown zone type",
    }


# ---------------------------------------------------------------------------
# REACTION STRENGTH
# ---------------------------------------------------------------------------

def score_reaction(
    reaction: Dict[str, Any],
    structure: Dict[str, Any],
    structure_change: Dict[str, Any],
    sweep: Dict[str, Any],
    displacement: Dict[str, Any],
    zone: Optional[Dict[str, Any]],
) -> int:

    score = 0

    if not reaction.get("detected"):
        return 0

    if reaction.get("direction") in ("BULLISH", "BEARISH"):
        score += 20
    elif reaction.get("direction") == "NEUTRAL":
        score += 10

    if structure.get("bias") in ("BULLISH", "BEARISH"):
        score += 10

    if structure_change.get("bos"):
        score += 20

    if structure_change.get("choch"):
        score += 20

    if sweep.get("detected"):
        score += 15

    if sweep.get("strength") == "STRONG":
        score += 5

    if displacement.get("detected"):
        score += 15

    if displacement.get("strength") in ("STRONG", "VERY_STRONG"):
        score += 5

    if zone:
        importance = zone.get("importance", 0.0)

        if importance >= 75:
            score += 10
        elif importance >= 50:
            score += 5

    return min(score, 100)


def reaction_strength_label(score: int) -> str:

    if score >= 80:
        return "VERY STRONG"

    if score >= 65:
        return "STRONG"

    if score >= 45:
        return "MODERATE"

    if score > 0:
        return "WEAK"

    return "NONE"


# ---------------------------------------------------------------------------
# TIMEFRAME ANALYSIS
# ---------------------------------------------------------------------------

def analyse_lower_timeframe(
    timeframe: str,
    candles: List[Dict[str, Any]],
    historical_zones: List[Dict[str, Any]],
) -> Dict[str, Any]:

    candles = completed_candles(candles)

    if len(candles) > STRUCTURE_LOOKBACK:
        structure_candles = candles[-STRUCTURE_LOOKBACK:]
    else:
        structure_candles = candles

    atr = calculate_atr(structure_candles)

    swing_highs, swing_lows = detect_pivots(structure_candles)

    structure = classify_structure(
        swing_highs,
        swing_lows,
    )

    structure_change = detect_structure_change(
        structure_candles,
        swing_highs,
        swing_lows,
    )

    sweep = detect_liquidity_sweep(structure_candles)

    displacement = detect_displacement(structure_candles)

    # ---------------------------------------------------------------
    # Test all historical HTF zones.
    # ---------------------------------------------------------------

    zone_reactions = []

    for zone in historical_zones:

        reaction = recent_zone_reaction(
            structure_candles,
            zone,
        )

        if not reaction.get("detected"):
            continue

        score = score_reaction(
            reaction,
            structure,
            structure_change,
            sweep,
            displacement,
            zone,
        )

        zone_reactions.append(
            {
                "zone": zone,
                "reaction": reaction,
                "score": score,
            }
        )

    # Best reaction:
    # first by reaction score, then HTF importance.
    zone_reactions.sort(
        key=lambda item: (
            item["score"],
            item["zone"].get("importance", 0.0),
        ),
        reverse=True,
    )

    best_reaction = (
        zone_reactions[0]
        if zone_reactions
        else None
    )

    if best_reaction:

        best_zone = best_reaction["zone"]
        best_reaction_data = best_reaction["reaction"]

        reaction_score = best_reaction["score"]

        historical_reaction = {
            "detected": True,
            "direction": best_reaction_data.get("direction"),
            "reason": best_reaction_data.get("reason"),
            "source_timeframe": best_zone.get("source_timeframe"),
            "zone_type": best_zone.get("zone_type"),
            "zone_lower": best_zone.get("lower"),
            "zone_upper": best_zone.get("upper"),
            "zone_centre": best_zone.get("centre"),
            "zone_importance": best_zone.get("importance"),
            "zone_state": best_zone.get("state"),
            "score": reaction_score,
        }

    else:

        historical_reaction = {
            "detected": False,
            "direction": None,
            "reason": "No recent reaction",
            "source_timeframe": None,
            "zone_type": None,
            "zone_lower": None,
            "zone_upper": None,
            "zone_centre": None,
            "zone_importance": None,
            "zone_state": None,
            "score": 0,
        }

    return {
        "timeframe": timeframe,
        "atr": atr,
        "bias": structure.get("bias"),
        "structure": structure.get("structure"),
        "swing_highs": swing_highs,
        "swing_lows": swing_lows,
        "latest_swing_high": (
            swing_highs[-1]["price"]
            if swing_highs
            else None
        ),
        "latest_swing_low": (
            swing_lows[-1]["price"]
            if swing_lows
            else None
        ),
        "bos": structure_change.get("bos"),
        "choch": structure_change.get("choch"),
        "broken_level": structure_change.get("broken_level"),
        "liquidity_sweep": sweep,
        "displacement": displacement,
        "historical_reaction": historical_reaction,
        "all_zone_reactions": zone_reactions,
        "reaction_score": reaction_score
        if best_reaction
        else 0,
        "reaction_strength": reaction_strength_label(
            reaction_score
            if best_reaction
            else 0
        ),
    }


# ---------------------------------------------------------------------------
# M30 / M15 ALIGNMENT
# ---------------------------------------------------------------------------

def compare_m30_m15(
    m30: Dict[str, Any],
    m15: Dict[str, Any],
) -> Dict[str, Any]:

    m30_bias = m30.get("bias")
    m15_bias = m15.get("bias")

    if (
        m30_bias in ("BULLISH", "BEARISH")
        and m30_bias == m15_bias
    ):
        return {
            "aligned": True,
            "direction": m30_bias,
            "status": "ALIGNED",
            "reason": "M30 and M15 structure agree",
        }

    if (
        m30_bias in ("BULLISH", "BEARISH")
        and m15_bias in ("BULLISH", "BEARISH")
    ):
        return {
            "aligned": False,
            "direction": None,
            "status": "MIXED",
            "reason": "M30 and M15 structure disagree",
        }

    return {
        "aligned": False,
        "direction": None,
        "status": "DEVELOPING",
        "reason": "M30/M15 structure is not fully directional",
    }


# ---------------------------------------------------------------------------
# BEST HTF REACTION
# ---------------------------------------------------------------------------

def select_best_htf_reaction(
    m30: Dict[str, Any],
    m15: Dict[str, Any],
) -> Optional[Dict[str, Any]]:

    candidates = []

    for timeframe_result in (m30, m15):

        reaction = timeframe_result.get(
            "historical_reaction",
            {},
        )

        if not reaction.get("detected"):
            continue

        candidates.append(
            {
                "reaction_timeframe": timeframe_result.get(
                    "timeframe"
                ),
                **reaction,
            }
        )

    if not candidates:
        return None

    candidates.sort(
        key=lambda item: (
            item.get("score", 0),
            item.get("zone_importance") or 0,
        ),
        reverse=True,
    )

    return candidates[0]


# ---------------------------------------------------------------------------
# OVERALL REACTION STATE
# ---------------------------------------------------------------------------

def determine_overall_reaction_state(
    m30: Dict[str, Any],
    m15: Dict[str, Any],
    alignment: Dict[str, Any],
    best_reaction: Optional[Dict[str, Any]],
) -> str:

    if not best_reaction:
        return "NO_HTF_REACTION"

    if alignment.get("aligned"):

        if best_reaction.get("direction") == alignment.get(
            "direction"
        ):
            if best_reaction.get("score", 0) >= 65:
                return "ALIGNED_STRONG_REACTION"

            return "ALIGNED_REACTION"

        return "ALIGNED_CONFLICTING_REACTION"

    return "HTF_REACTION_M15_M30_MIXED"


# ---------------------------------------------------------------------------
# MAIN ANALYSIS
# ---------------------------------------------------------------------------

def analyze_market(
    snapshot: Dict[str, Any],
) -> Dict[str, Any]:

    current_price = None

    if isinstance(snapshot, dict):

        price_data = snapshot.get("current_price")

        if isinstance(price_data, dict):
            current_price = safe_float(
                price_data.get("bid")
            )

        else:
            current_price = safe_float(
                price_data
            )

    # ---------------------------------------------------------------
    # Historical Price Zone Engine
    # ---------------------------------------------------------------

    historical_map = load_historical_map(snapshot)

    historical_available = bool(
        historical_map
        and historical_map.get("timeframes")
    )

    historical_zones = extract_historical_zones(
        historical_map
    )

    # ---------------------------------------------------------------
    # M30
    # ---------------------------------------------------------------

    m30_candles = snapshot.get("M30", [])

    m30 = analyse_lower_timeframe(
        "M30",
        m30_candles,
        historical_zones,
    )

    # ---------------------------------------------------------------
    # M15
    # ---------------------------------------------------------------

    m15_candles = snapshot.get("M15", [])

    m15 = analyse_lower_timeframe(
        "M15",
        m15_candles,
        historical_zones,
    )

    # ---------------------------------------------------------------
    # M30 / M15 alignment
    # ---------------------------------------------------------------

    alignment = compare_m30_m15(
        m30,
        m15,
    )

    # ---------------------------------------------------------------
    # Best historical reaction
    # ---------------------------------------------------------------

    best_reaction = select_best_htf_reaction(
        m30,
        m15,
    )

    overall_state = determine_overall_reaction_state(
        m30,
        m15,
        alignment,
        best_reaction,
    )

    return {
        "market": snapshot.get("market", MARKET),
        "symbol": snapshot.get("symbol", SYMBOL),
        "current_price": current_price,

        "historical_price_map": {
            "available": historical_available,
            "source": "agents.key_level_engine.analyze_market",
            "htf_zone_count": len(historical_zones),
            "zones": historical_zones,
        },

        "M30": m30,
        "M15": m15,

        "M30_M15_alignment": alignment,

        "best_htf_reaction": best_reaction,

        "overall_reaction_state": overall_state,

        "trade_permission": {
            "decided": False,
            "reason": (
                "Trade permission is NOT decided by this engine. "
                "Hard gate remains 4H + 1H + 15M alignment."
            ),
        },
    }


# ---------------------------------------------------------------------------
# REPORT HELPERS
# ---------------------------------------------------------------------------

def print_zone_summary(
    zones: List[Dict[str, Any]],
) -> None:

    if not zones:
        print("No HTF zones extracted.")
        return

    grouped = {
        "Daily": [],
        "4H": [],
        "1H": [],
    }

    for zone in zones:

        timeframe = zone.get("source_timeframe")

        if timeframe in grouped:
            grouped[timeframe].append(zone)

    for timeframe in ("Daily", "4H", "1H"):

        timeframe_zones = grouped[timeframe]

        resistance = [
            z for z in timeframe_zones
            if z.get("zone_type") == "RESISTANCE"
        ]

        support = [
            z for z in timeframe_zones
            if z.get("zone_type") == "SUPPORT"
        ]

        print(
            f"  {timeframe}: "
            f"{len(resistance)} resistance / "
            f"{len(support)} support"
        )


def print_timeframe_report(
    result: Dict[str, Any],
    timeframe: str,
) -> None:

    data = result.get(timeframe, {})

    print()
    print("=" * 72)
    print(f"{timeframe} STRUCTURE")
    print("=" * 72)

    print(f"Bias:                 {data.get('bias')}")
    print(f"Structure:            {data.get('structure')}")
    print(
        f"Latest swing high:    "
        f"{data.get('latest_swing_high')}"
    )
    print(
        f"Latest swing low:     "
        f"{data.get('latest_swing_low')}"
    )
    print(f"BOS:                  {data.get('bos')}")
    print(f"CHoCH:                {data.get('choch')}")

    sweep = data.get("liquidity_sweep", {})

    print()
    print("LIQUIDITY SWEEP")
    print(
        f"Detected:             "
        f"{sweep.get('detected')}"
    )
    print(
        f"Direction:            "
        f"{sweep.get('direction')}"
    )
    print(
        f"Strength:             "
        f"{sweep.get('strength')}"
    )

    displacement = data.get(
        "displacement",
        {},
    )

    print()
    print("DISPLACEMENT")
    print(
        f"Detected:             "
        f"{displacement.get('detected')}"
    )
    print(
        f"Direction:            "
        f"{displacement.get('direction')}"
    )
    print(
        f"Strength:             "
        f"{displacement.get('strength')}"
    )

    reaction = data.get(
        "historical_reaction",
        {},
    )

    print()
    print("HISTORICAL HTF REACTION")
    print(
        f"Detected:             "
        f"{reaction.get('detected')}"
    )
    print(
        f"Direction:            "
        f"{reaction.get('direction')}"
    )
    print(
        f"Source timeframe:     "
        f"{reaction.get('source_timeframe')}"
    )
    print(
        f"Zone type:            "
        f"{reaction.get('zone_type')}"
    )
    print(
        f"Zone:                 "
        f"{reaction.get('zone_lower')} - "
        f"{reaction.get('zone_upper')}"
    )
    print(
        f"Zone importance:     "
        f"{reaction.get('zone_importance')}"
    )
    print(
        f"Reaction score:       "
        f"{reaction.get('score')}/100"
    )
    print(
        f"Reaction strength:     "
        f"{data.get('reaction_strength')}"
    )
    print(
        f"Reason:               "
        f"{reaction.get('reason')}"
    )


# ---------------------------------------------------------------------------
# STANDALONE REPORT
# ---------------------------------------------------------------------------

def print_report(
    result: Dict[str, Any],
) -> None:

    print()
    print("=" * 72)
    print(
        "      AI TRADING CITY - M30 / M15 "
        "REACTION & STRUCTURE ENGINE V3.0"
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

    historical = result.get(
        "historical_price_map",
        {},
    )

    print()
    print("HISTORICAL PRICE MAP")
    print("-" * 72)
    print(
        f"Available:     "
        f"{historical.get('available')}"
    )
    print(
        f"Source:        "
        f"{historical.get('source')}"
    )
    print(
        f"HTF Zones:     "
        f"{historical.get('htf_zone_count')}"
    )

    if historical.get("available"):
        print()
        print("ZONE SUMMARY")
        print("-" * 72)

        print_zone_summary(
            historical.get("zones", [])
        )

    print_timeframe_report(
        result,
        "M30",
    )

    print_timeframe_report(
        result,
        "M15",
    )

    alignment = result.get(
        "M30_M15_alignment",
        {},
    )

    print()
    print("=" * 72)
    print("M30 / M15 ALIGNMENT")
    print("=" * 72)

    print(
        f"Status:       "
        f"{alignment.get('status')}"
    )
    print(
        f"Aligned:      "
        f"{alignment.get('aligned')}"
    )
    print(
        f"Direction:    "
        f"{alignment.get('direction')}"
    )
    print(
        f"Reason:       "
        f"{alignment.get('reason')}"
    )

    print()
    print("=" * 72)
    print("BEST HTF REACTION")
    print("=" * 72)

    best = result.get(
        "best_htf_reaction"
    )

    if best:

        print(
            f"Timeframe:    "
            f"{best.get('reaction_timeframe')}"
        )
        print(
            f"Source:       "
            f"{best.get('source_timeframe')}"
        )
        print(
            f"Type:         "
            f"{best.get('zone_type')}"
        )
        print(
            f"Zone:         "
            f"{best.get('zone_lower')} - "
            f"{best.get('zone_upper')}"
        )
        print(
            f"Importance:   "
            f"{best.get('zone_importance')}"
        )
        print(
            f"Direction:    "
            f"{best.get('direction')}"
        )
        print(
            f"Score:        "
            f"{best.get('score')}/100"
        )
        print(
            f"Reason:       "
            f"{best.get('reason')}"
        )

    else:

        print(
            "No meaningful HTF reaction detected."
        )

    print()
    print("=" * 72)
    print("OVERALL REACTION STATE")
    print("=" * 72)

    print(
        result.get(
            "overall_reaction_state"
        )
    )

    print()
    print("=" * 72)
    print("TRADE PERMISSION")
    print("=" * 72)

    print(
        "NOT DECIDED BY THIS ENGINE"
    )

    print()
    print(
        "Hard gate remains:"
    )
    print(
        "4H + 1H + 15M must agree."
    )

    print()
    print("=" * 72)
    print(
        "REACTION & STRUCTURE ENGINE V3.0 COMPLETE"
    )
    print("=" * 72)


# ---------------------------------------------------------------------------
# STANDALONE TEST
# ---------------------------------------------------------------------------

if __name__ == "__main__":

    try:

        snapshot = get_market_snapshot()

        result = analyze_market(
            snapshot
        )

        print_report(
            result
        )

    except Exception as exc:

        print()
        print("=" * 72)
        print("REACTION & STRUCTURE ENGINE ERROR")
        print("=" * 72)
        print(str(exc))
        print()