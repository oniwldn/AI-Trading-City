"""
============================================================
AI TRADING CITY
SETUP ENGINE V6.1
============================================================

LIVE XAU/USD SETUP ANALYSIS ENGINE

ARCHITECTURE

    LIVE MT5 DATA
        ↓
    MARKET STRUCTURE
        ↓
    TREND ANALYSIS
        ↓
    SUPPLY / DEMAND
        ↓
    KEY LEVELS
        ↓
    LIQUIDITY
        ↓
    DISPLACEMENT
        ↓
    FVG
        ↓
    FVG RETEST (OPTIONAL)
        ↓
    DIAGNOSTIC ANALYSIS
        ↓
    HARD GATES
        ↓
    FINAL DECISION

HARD TRADE CONDITIONS

1. 4H + 1H + 15M trends MUST agree.
2. Price MUST interact with a valid HTF zone.
3. Price MUST react from a required key level.
4. Minimum confirmation requirement MUST be met.
5. FVG retest is OPTIONAL.
6. No trade is allowed if a hard gate fails.

KEY LEVELS

- Session High
- Session Low
- 1H High
- 1H Low
- 4H High
- 4H Low

IMPORTANT

This engine analyses all available evidence first.

The final decision is made only after the hard gates
have been evaluated.

Simulation / analysis only.
Does NOT place trades.
============================================================
"""

from datetime import datetime, timezone


# ============================================================
# LIVE DATA
# ============================================================

from data.mt5_market_data import get_market_snapshot


# ============================================================
# AGENTS
# ============================================================

from agents.market_structure import analyze_market

from agents.trend_alignment import (
    check_trend_alignment,
    trade_permission,
)

from agents.liquidity_sweep import analyze_liquidity
from agents.displacement import analyze_displacement
from agents.fvg_detector import analyze_fvgs
from agents.fvg_retest import analyze_fvg_retests


# ============================================================
# SETTINGS
# ============================================================

MARKET = "XAU/USD"

# XAU/USD scale (2026-12-03): NQ1! buffers 25 / 10 points x 0.147781
# (3666.16/24810) = 3.7 / 1.5 dollars. Strategy rules unchanged. Same relative size as before.
ZONE_BUFFER = 3.7
KEY_LEVEL_BUFFER = 1.5

REACTION_LOOKBACK = 12

MIN_CONFIRMATIONS = 2


# ============================================================
# SAFE HELPERS
# ============================================================

def safe_float(value, default=None):

    try:

        if value is None:
            return default

        return float(value)

    except (TypeError, ValueError):

        return default


def parse_candle_time(value):

    if isinstance(value, datetime):

        if value.tzinfo is None:

            return value.replace(
                tzinfo=timezone.utc
            )

        return value

    if isinstance(value, (int, float)):

        try:

            return datetime.fromtimestamp(
                value,
                tz=timezone.utc,
            )

        except (
            ValueError,
            OSError,
            OverflowError,
        ):

            return None

    if isinstance(value, str):

        try:

            text = value.strip()

            if text.endswith("Z"):

                text = (
                    text[:-1]
                    + "+00:00"
                )

            dt = datetime.fromisoformat(
                text
            )

            if dt.tzinfo is None:

                dt = dt.replace(
                    tzinfo=timezone.utc
                )

            return dt

        except ValueError:

            return None

    return None


def candle_value(
    candle,
    key,
    default=None,
):

    if not isinstance(
        candle,
        dict,
    ):

        return default

    return safe_float(
        candle.get(key),
        default,
    )


def first_matching(
    items,
    item_type,
):

    if not items:
        return None

    if isinstance(
        items,
        dict,
    ):

        items = [items]

    for item in items:

        if not isinstance(
            item,
            dict,
        ):

            continue

        if item.get("type") == item_type:

            return item

    return None


def get_bias(timeframe):

    if not isinstance(
        timeframe,
        dict,
    ):

        return None

    return timeframe.get(
        "bias"
    )


def get_confidence(timeframe):

    if not isinstance(
        timeframe,
        dict,
    ):

        return "UNKNOWN"

    return timeframe.get(
        "confidence",
        "UNKNOWN",
    )


# ============================================================
# SWING LEVEL HELPERS
# ============================================================

def get_latest_swing_high(
    timeframe,
):

    if not isinstance(
        timeframe,
        dict,
    ):

        return None

    swings = timeframe.get(
        "swing_highs",
        [],
    )

    if not isinstance(
        swings,
        list,
    ):

        return None

    valid = []

    for swing in swings:

        if not isinstance(
            swing,
            dict,
        ):

            continue

        price = safe_float(
            swing.get("price")
        )

        if price is None:
            continue

        index = swing.get(
            "index",
            -1,
        )

        valid.append(
            (
                index,
                price,
            )
        )

    if not valid:
        return None

    valid.sort(
        key=lambda item:
            item[0]
    )

    return valid[-1][1]


def get_latest_swing_low(
    timeframe,
):

    if not isinstance(
        timeframe,
        dict,
    ):

        return None

    swings = timeframe.get(
        "swing_lows",
        [],
    )

    if not isinstance(
        swings,
        list,
    ):

        return None

    valid = []

    for swing in swings:

        if not isinstance(
            swing,
            dict,
        ):

            continue

        price = safe_float(
            swing.get("price")
        )

        if price is None:
            continue

        index = swing.get(
            "index",
            -1,
        )

        valid.append(
            (
                index,
                price,
            )
        )

    if not valid:
        return None

    valid.sort(
        key=lambda item:
            item[0]
    )

    return valid[-1][1]


# ============================================================
# ZONE HELPERS
# ============================================================

def price_interacting_with_zone(
    price,
    zone,
    buffer=ZONE_BUFFER,
):

    if price is None:
        return False

    if not isinstance(
        zone,
        dict,
    ):

        return False

    low = safe_float(
        zone.get("low")
    )

    high = safe_float(
        zone.get("high")
    )

    if low is None or high is None:

        return False

    return (
        low - buffer
        <= price
        <= high + buffer
    )


def find_active_htf_zone(
    current_price,
    four_hour_zone,
    one_hour_zone,
):

    # Prefer the more precise 1H zone.

    if price_interacting_with_zone(
        current_price,
        one_hour_zone,
    ):

        return {
            "timeframe": "1H",
            "zone": one_hour_zone,
        }

    if price_interacting_with_zone(
        current_price,
        four_hour_zone,
    ):

        return {
            "timeframe": "4H",
            "zone": four_hour_zone,
        }

    return None


# ============================================================
# SESSION HELPERS
# ============================================================

def get_session_name(dt):

    if dt is None:
        return "UNKNOWN"

    hour = dt.hour

    if 0 <= hour < 8:
        return "ASIA"

    if 8 <= hour < 13:
        return "LONDON"

    if 13 <= hour < 21:
        return "NEW_YORK"

    return "OFF"


def get_current_session_candles(
    candles,
):

    if not candles:
        return []

    dated = []

    for candle in candles:

        if not isinstance(
            candle,
            dict,
        ):

            continue

        dt = parse_candle_time(
            candle.get("time")
        )

        if dt is not None:

            dated.append(
                (
                    dt,
                    candle,
                )
            )

    if not dated:
        return []

    latest_dt = dated[-1][0]

    session_name = get_session_name(
        latest_dt
    )

    if session_name == "UNKNOWN":
        return []

    result = []

    for dt, candle in dated:

        if (
            dt.date()
            == latest_dt.date()
            and get_session_name(dt)
            == session_name
        ):

            result.append(candle)

    return result


def calculate_session_levels(
    candles,
):

    session_candles = (
        get_current_session_candles(
            candles
        )
    )

    if not session_candles:

        return {
            "session": "UNKNOWN",
            "high": None,
            "low": None,
            "available": False,
        }

    highs = []
    lows = []

    for candle in session_candles:

        high = candle_value(
            candle,
            "high",
        )

        low = candle_value(
            candle,
            "low",
        )

        if high is not None:
            highs.append(high)

        if low is not None:
            lows.append(low)

    if not highs or not lows:

        return {
            "session": "UNKNOWN",
            "high": None,
            "low": None,
            "available": False,
        }

    latest_dt = parse_candle_time(
        session_candles[-1].get(
            "time"
        )
    )

    return {
        "session":
            get_session_name(
                latest_dt
            ),

        "high":
            max(highs),

        "low":
            min(lows),

        "available":
            True,
    }


# ============================================================
# KEY LEVELS
# ============================================================

def calculate_key_levels(
    candles,
    four_hour,
    one_hour,
):

    session = (
        calculate_session_levels(
            candles
        )
    )

    one_hour_high = (
        get_latest_swing_high(
            one_hour
        )
    )

    one_hour_low = (
        get_latest_swing_low(
            one_hour
        )
    )

    four_hour_high = (
        get_latest_swing_high(
            four_hour
        )
    )

    four_hour_low = (
        get_latest_swing_low(
            four_hour
        )
    )

    return {

        "SESSION_HIGH": {
            "price":
                session["high"],
            "available":
                session["available"],
            "source":
                "CURRENT_SESSION",
        },

        "SESSION_LOW": {
            "price":
                session["low"],
            "available":
                session["available"],
            "source":
                "CURRENT_SESSION",
        },

        "1H_HIGH": {
            "price":
                one_hour_high,
            "available":
                one_hour_high is not None,
            "source":
                "1H_SWING",
        },

        "1H_LOW": {
            "price":
                one_hour_low,
            "available":
                one_hour_low is not None,
            "source":
                "1H_SWING",
        },

        "4H_HIGH": {
            "price":
                four_hour_high,
            "available":
                four_hour_high is not None,
            "source":
                "4H_SWING",
        },

        "4H_LOW": {
            "price":
                four_hour_low,
            "available":
                four_hour_low is not None,
            "source":
                "4H_SWING",
        },
    }


# ============================================================
# KEY LEVEL REACTION
# ============================================================

def check_key_level_reaction(
    candles,
    levels,
    direction,
):

    result = {

        "confirmed":
            False,

        "direction":
            direction,

        "level_name":
            None,

        "level_price":
            None,

        "reaction":
            None,

        "sweep":
            False,

        "close_distance":
            None,

        "candle_index":
            None,

        "time":
            None,

        "reason":
            "NO_REACTION_DATA",

        "nearest_level":
            None,

        "nearest_distance":
            None,
    }

    if not candles:
        return result

    if not levels:
        return result

    # Do not use the newest candle because it may still
    # be forming.

    if len(candles) > 1:

        closed_candles = (
            candles[:-1]
        )

    else:

        closed_candles = candles

    recent = (
        closed_candles[
            -REACTION_LOOKBACK:
        ]
    )

    if not recent:
        return result

    # --------------------------------------------------------
    # Directional levels
    # --------------------------------------------------------

    if direction == "LONG":

        relevant_names = [
            "SESSION_LOW",
            "1H_LOW",
            "4H_LOW",
        ]

    elif direction == "SHORT":

        relevant_names = [
            "SESSION_HIGH",
            "1H_HIGH",
            "4H_HIGH",
        ]

    else:

        result["reason"] = (
            "NO_DIRECTION"
        )

        return result

    available_levels = []

    for name in relevant_names:

        level = levels.get(
            name
        )

        if not isinstance(
            level,
            dict,
        ):

            continue

        price = safe_float(
            level.get("price")
        )

        if price is None:
            continue

        available_levels.append(
            (
                name,
                price,
            )
        )

    if not available_levels:

        result["reason"] = (
            "KEY_LEVEL_PRICES_UNAVAILABLE"
        )

        return result

    # --------------------------------------------------------
    # Find nearest level
    # --------------------------------------------------------

    latest_close = candle_value(
        recent[-1],
        "close",
    )

    if latest_close is not None:

        nearest = min(
            available_levels,
            key=lambda item:
                abs(
                    latest_close
                    - item[1]
                ),
        )

        result[
            "nearest_level"
        ] = nearest[0]

        result[
            "nearest_distance"
        ] = abs(
            latest_close
            - nearest[1]
        )

    # --------------------------------------------------------
    # Scan completed candles
    # --------------------------------------------------------

    reactions = []

    for index, candle in enumerate(
        recent
    ):

        high = candle_value(
            candle,
            "high",
        )

        low = candle_value(
            candle,
            "low",
        )

        open_price = candle_value(
            candle,
            "open",
        )

        close = candle_value(
            candle,
            "close",
        )

        if (
            high is None
            or low is None
            or open_price is None
            or close is None
        ):

            continue

        previous_close = None

        if index > 0:

            previous_close = candle_value(
                recent[
                    index - 1
                ],
                "close",
            )

        for (
            level_name,
            level_price,
        ) in available_levels:

            # =================================================
            # LONG REACTION
            # =================================================

            if direction == "LONG":

                touched = (
                    low
                    <= level_price
                    + KEY_LEVEL_BUFFER
                )

                closed_back_above = (
                    close
                    > level_price
                )

                bullish_candle = (
                    close
                    > open_price
                )

                previous_at_or_below = (
                    previous_close is None
                    or previous_close
                    <= level_price
                )

                if (
                    touched
                    and closed_back_above
                    and bullish_candle
                    and previous_at_or_below
                ):

                    reactions.append(
                        {
                            "index":
                                index,

                            "level_name":
                                level_name,

                            "level_price":
                                level_price,

                            "reaction":
                                "BULLISH_REJECTION",

                            "sweep":
                                low
                                < level_price,

                            "close_distance":
                                abs(
                                    close
                                    - level_price
                                ),

                            "time":
                                candle.get(
                                    "time"
                                ),
                        }
                    )

            # =================================================
            # SHORT REACTION
            # =================================================

            elif direction == "SHORT":

                touched = (
                    high
                    >= level_price
                    - KEY_LEVEL_BUFFER
                )

                closed_back_below = (
                    close
                    < level_price
                )

                bearish_candle = (
                    close
                    < open_price
                )

                previous_at_or_above = (
                    previous_close is None
                    or previous_close
                    >= level_price
                )

                if (
                    touched
                    and closed_back_below
                    and bearish_candle
                    and previous_at_or_above
                ):

                    reactions.append(
                        {
                            "index":
                                index,

                            "level_name":
                                level_name,

                            "level_price":
                                level_price,

                            "reaction":
                                "BEARISH_REJECTION",

                            "sweep":
                                high
                                > level_price,

                            "close_distance":
                                abs(
                                    close
                                    - level_price
                                ),

                            "time":
                                candle.get(
                                    "time"
                                ),
                        }
                    )

    # --------------------------------------------------------
    # Use newest reaction
    # --------------------------------------------------------

    if reactions:

        reaction = reactions[-1]

        result.update(
            {
                "confirmed":
                    True,

                "level_name":
                    reaction[
                        "level_name"
                    ],

                "level_price":
                    reaction[
                        "level_price"
                    ],

                "reaction":
                    reaction[
                        "reaction"
                    ],

                "sweep":
                    reaction[
                        "sweep"
                    ],

                "close_distance":
                    reaction[
                        "close_distance"
                    ],

                "candle_index":
                    reaction[
                        "index"
                    ],

                "time":
                    reaction[
                        "time"
                    ],

                "reason":
                    "CONFIRMED_KEY_LEVEL_REACTION",
            }
        )

        return result

    result["reason"] = (
        "NO_CONFIRMED_REACTION"
    )

    return result


# ============================================================
# CONFIRMATION ANALYSIS
# ============================================================

def get_confirmation_details(
    candles,
):

    liquidity = analyze_liquidity(
        candles
    )

    displacement = (
        analyze_displacement(
            candles
        )
    )

    fvgs = analyze_fvgs(
        candles
    )

    retests = analyze_fvg_retests(
        candles
    )

    bullish_sweep = first_matching(
        liquidity,
        "BULLISH_SWEEP",
    )

    bearish_sweep = first_matching(
        liquidity,
        "BEARISH_SWEEP",
    )

    bullish_displacement = (
        first_matching(
            displacement,
            "BULLISH_DISPLACEMENT",
        )
    )

    bearish_displacement = (
        first_matching(
            displacement,
            "BEARISH_DISPLACEMENT",
        )
    )

    bullish_fvg = first_matching(
        fvgs,
        "BULLISH_FVG",
    )

    bearish_fvg = first_matching(
        fvgs,
        "BEARISH_FVG",
    )

    bullish_retest = None
    bearish_retest = None

    if retests:

        if isinstance(
            retests,
            dict,
        ):

            retests = [retests]

        for retest in retests:

            if not isinstance(
                retest,
                dict,
            ):

                continue

            retest_type = retest.get(
                "type"
            )

            if (
                retest_type
                == "BULLISH_FVG_RETEST"
            ):

                bullish_retest = retest

            elif (
                retest_type
                == "BEARISH_FVG_RETEST"
            ):

                bearish_retest = retest

    bullish_retest_confirmed = (
        bullish_retest is not None
        and bool(
            bullish_retest.get(
                "rejection",
                False,
            )
        )
    )

    bearish_retest_confirmed = (
        bearish_retest is not None
        and bool(
            bearish_retest.get(
                "rejection",
                False,
            )
        )
    )

    bullish_confirmations = sum(
        [
            bullish_sweep is not None,
            bullish_displacement
            is not None,
            bullish_fvg is not None,
        ]
    )

    bearish_confirmations = sum(
        [
            bearish_sweep is not None,
            bearish_displacement
            is not None,
            bearish_fvg is not None,
        ]
    )

    return {

        "liquidity":
            liquidity,

        "displacement":
            displacement,

        "fvgs":
            fvgs,

        "retests":
            retests,

        "bullish_sweep":
            bullish_sweep,

        "bearish_sweep":
            bearish_sweep,

        "bullish_displacement":
            bullish_displacement,

        "bearish_displacement":
            bearish_displacement,

        "bullish_fvg":
            bullish_fvg,

        "bearish_fvg":
            bearish_fvg,

        "bullish_retest":
            bullish_retest,

        "bearish_retest":
            bearish_retest,

        "bullish_retest_confirmed":
            bullish_retest_confirmed,

        "bearish_retest_confirmed":
            bearish_retest_confirmed,

        "bullish_confirmations":
            bullish_confirmations,

        "bearish_confirmations":
            bearish_confirmations,
    }


# ============================================================
# MAIN SETUP ENGINE
# ============================================================

def build_setup(
    snapshot,
):

    # ========================================================
    # MARKET STRUCTURE
    # ========================================================

    structure = analyze_market(
        snapshot
    )

    # IMPORTANT:
    #
    # market_structure.py returns:
    #
    # structure["4H"]
    # structure["1H"]
    # structure["15M"]
    #
    # NOT:
    #
    # structure["timeframes"]["4H"]
    #
    # --------------------------------------------------------

    four_hour = structure.get(
        "4H",
        {},
    )

    one_hour = structure.get(
        "1H",
        {},
    )

    fifteen_minute = structure.get(
        "15M",
        {},
    )

    # ========================================================
    # TRENDS
    # ========================================================

    four_hour_bias = get_bias(
        four_hour
    )

    one_hour_bias = get_bias(
        one_hour
    )

    fifteen_minute_bias = get_bias(
        fifteen_minute
    )

    four_hour_confidence = (
        get_confidence(
            four_hour
        )
    )

    one_hour_confidence = (
        get_confidence(
            one_hour
        )
    )

    fifteen_minute_confidence = (
        get_confidence(
            fifteen_minute
        )
    )

    # ========================================================
    # TREND ALIGNMENT
    # ========================================================

    alignment = check_trend_alignment(
        four_hour_bias,
        one_hour_bias,
        fifteen_minute_bias,
    )

    trend_aligned = bool(
        alignment.get(
            "aligned",
            False,
        )
    )

    trend_direction = (
        alignment.get(
            "direction"
        )
    )

    # IMPORTANT:
    #
    # trade_permission() expects THREE
    # trend arguments.
    #
    permission = trade_permission(
        four_hour_bias,
        one_hour_bias,
        fifteen_minute_bias,
    )

    # ========================================================
    # CURRENT PRICE
    # ========================================================

    current_price = structure.get(
        "current_price"
    )

    current_price = safe_float(
        current_price
    )

    if current_price is None:

        current_data = snapshot.get(
            "current_price",
            {},
        )

        if isinstance(
            current_data,
            dict,
        ):

            current_price = safe_float(
                current_data.get(
                    "bid"
                )
            )

    # ========================================================
    # ZONES
    # ========================================================

    four_hour_zone = (
        four_hour.get(
            "zone"
        )
    )

    one_hour_zone = (
        one_hour.get(
            "zone"
        )
    )

    fifteen_minute_zone = (
        fifteen_minute.get(
            "zone"
        )
    )

    active_zone = find_active_htf_zone(
        current_price,
        four_hour_zone,
        one_hour_zone,
    )

    zone_confirmed = (
        active_zone is not None
    )

    # ========================================================
    # DIRECTIONAL ZONE CONFIRMATION
    # ========================================================

    bullish_zone_confirmed = False
    bearish_zone_confirmed = False

    if (
        four_hour_zone
        and isinstance(
            four_hour_zone,
            dict,
        )
    ):

        if (
            four_hour_zone.get("type")
            == "DEMAND"
            and price_interacting_with_zone(
                current_price,
                four_hour_zone,
            )
        ):

            bullish_zone_confirmed = True

        if (
            four_hour_zone.get("type")
            == "SUPPLY"
            and price_interacting_with_zone(
                current_price,
                four_hour_zone,
            )
        ):

            bearish_zone_confirmed = True

    if (
        one_hour_zone
        and isinstance(
            one_hour_zone,
            dict,
        )
    ):

        if (
            one_hour_zone.get("type")
            == "DEMAND"
            and price_interacting_with_zone(
                current_price,
                one_hour_zone,
            )
        ):

            bullish_zone_confirmed = True

        if (
            one_hour_zone.get("type")
            == "SUPPLY"
            and price_interacting_with_zone(
                current_price,
                one_hour_zone,
            )
        ):

            bearish_zone_confirmed = True

    # ========================================================
    # 15M CANDLES
    # ========================================================

    # 15M condition candles (Andy 2026-12-03: 15M replaces 5M as
    # the required condition timeframe; 5M is entry timing only).
    # Falls back to the raw M15 key for feeds without the 15M alias.
    candles_15m = snapshot.get("15M") or snapshot.get("M15") or []

    # ========================================================
    # KEY LEVELS
    # ========================================================

    key_levels = calculate_key_levels(
        candles_15m,
        four_hour,
        one_hour,
    )

    # ========================================================
    # KEY LEVEL REACTIONS
    # ========================================================

    bullish_key_reaction = (
        check_key_level_reaction(
            candles_15m,
            key_levels,
            "LONG",
        )
    )

    bearish_key_reaction = (
        check_key_level_reaction(
            candles_15m,
            key_levels,
            "SHORT",
        )
    )

    # ========================================================
    # CONFIRMATIONS
    # ========================================================

    confirmations = (
        get_confirmation_details(
            candles_15m
        )
    )

    bullish_sweep = (
        confirmations[
            "bullish_sweep"
        ]
    )

    bearish_sweep = (
        confirmations[
            "bearish_sweep"
        ]
    )

    bullish_displacement = (
        confirmations[
            "bullish_displacement"
        ]
    )

    bearish_displacement = (
        confirmations[
            "bearish_displacement"
        ]
    )

    bullish_fvg = (
        confirmations[
            "bullish_fvg"
        ]
    )

    bearish_fvg = (
        confirmations[
            "bearish_fvg"
        ]
    )

    bullish_retest = (
        confirmations[
            "bullish_retest"
        ]
    )

    bearish_retest = (
        confirmations[
            "bearish_retest"
        ]
    )

    bullish_retest_confirmed = (
        confirmations[
            "bullish_retest_confirmed"
        ]
    )

    bearish_retest_confirmed = (
        confirmations[
            "bearish_retest_confirmed"
        ]
    )

    bullish_confirmations = (
        confirmations[
            "bullish_confirmations"
        ]
    )

    bearish_confirmations = (
        confirmations[
            "bearish_confirmations"
        ]
    )

    # ========================================================
    # HARD GATES
    # ========================================================

    final_gate_results = {

        "trend_alignment":
            trend_aligned,

        "zone":
            False,

        "key_level":
            False,

        "confirmation":
            False,
    }

    direction = "NONE"
    setup_type = "NONE"
    setup_quality = "BLOCKED"

    status = "NO_SETUP"
    action = "WAIT"

    final_reason = (
        "No complete setup."
    )

    selected_key_reaction = None

    # ========================================================
    # TREND FAILED
    # ========================================================

    if not trend_aligned:

        status = (
            "TREND_ALIGNMENT_FAILED"
        )

        action = "NO_TRADE"

        setup_quality = "BLOCKED"

        final_reason = (
            "4H, 1H and 15M trends do not "
            "all agree."
        )

    # ========================================================
    # LONG
    # ========================================================

    elif trend_direction == "LONG":

        direction = "LONG"

        selected_key_reaction = (
            bullish_key_reaction
        )

        final_gate_results[
            "zone"
        ] = bullish_zone_confirmed

        final_gate_results[
            "key_level"
        ] = bullish_key_reaction[
            "confirmed"
        ]

        final_gate_results[
            "confirmation"
        ] = (
            bullish_confirmations
            >= MIN_CONFIRMATIONS
        )

        if not bullish_zone_confirmed:

            status = (
                "WAITING_FOR_ZONE"
            )

            action = "WAIT"

            final_reason = (
                "Bullish trend alignment "
                "exists, but price is not "
                "at a valid demand zone."
            )

        elif not bullish_key_reaction[
            "confirmed"
        ]:

            status = (
                "KEY_LEVEL_REACTION_REQUIRED"
            )

            action = "WAIT"

            final_reason = (
                "Bullish setup has not "
                "reacted from a required "
                "LOW key level."
            )

        elif (
            bullish_confirmations
            < MIN_CONFIRMATIONS
        ):

            status = (
                "INSUFFICIENT_CONFIRMATION"
            )

            action = "WAIT"

            final_reason = (
                "Bullish setup does not "
                "have enough confirmations."
            )

        else:

            status = (
                "POTENTIAL_LONG_ENTRY"
            )

            action = (
                "READY_FOR_ENTRY_VALIDATION"
            )

            if (
                bullish_retest_confirmed
            ):

                setup_type = (
                    "FVG_RETEST"
                )

                setup_quality = "HIGH"

            elif (
                bullish_sweep
                is not None
                and bullish_displacement
                is not None
            ):

                setup_type = (
                    "LIQUIDITY_SWEEP"
                )

                setup_quality = "HIGH"

            elif (
                bullish_displacement
                is not None
            ):

                setup_type = (
                    "ZONE_DISPLACEMENT"
                )

                setup_quality = "GOOD"

            else:

                setup_type = (
                    "ZONE_CONFIRMATION"
                )

                setup_quality = "GOOD"

            final_reason = (
                "All hard trading gates "
                "passed."
            )

    # ========================================================
    # SHORT
    # ========================================================

    elif trend_direction == "SHORT":

        direction = "SHORT"

        selected_key_reaction = (
            bearish_key_reaction
        )

        final_gate_results[
            "zone"
        ] = bearish_zone_confirmed

        final_gate_results[
            "key_level"
        ] = bearish_key_reaction[
            "confirmed"
        ]

        final_gate_results[
            "confirmation"
        ] = (
            bearish_confirmations
            >= MIN_CONFIRMATIONS
        )

        if not bearish_zone_confirmed:

            status = (
                "WAITING_FOR_ZONE"
            )

            action = "WAIT"

            final_reason = (
                "Bearish trend alignment "
                "exists, but price is not "
                "at a valid supply zone."
            )

        elif not bearish_key_reaction[
            "confirmed"
        ]:

            status = (
                "KEY_LEVEL_REACTION_REQUIRED"
            )

            action = "WAIT"

            final_reason = (
                "Bearish setup has not "
                "reacted from a required "
                "HIGH key level."
            )

        elif (
            bearish_confirmations
            < MIN_CONFIRMATIONS
        ):

            status = (
                "INSUFFICIENT_CONFIRMATION"
            )

            action = "WAIT"

            final_reason = (
                "Bearish setup does not "
                "have enough confirmations."
            )

        else:

            status = (
                "POTENTIAL_SHORT_ENTRY"
            )

            action = (
                "READY_FOR_ENTRY_VALIDATION"
            )

            if (
                bearish_retest_confirmed
            ):

                setup_type = (
                    "FVG_RETEST"
                )

                setup_quality = "HIGH"

            elif (
                bearish_sweep
                is not None
                and bearish_displacement
                is not None
            ):

                setup_type = (
                    "LIQUIDITY_SWEEP"
                )

                setup_quality = "HIGH"

            elif (
                bearish_displacement
                is not None
            ):

                setup_type = (
                    "ZONE_DISPLACEMENT"
                )

                setup_quality = "GOOD"

            else:

                setup_type = (
                    "ZONE_CONFIRMATION"
                )

                setup_quality = "GOOD"

            final_reason = (
                "All hard trading gates "
                "passed."
            )

    # ========================================================
    # NO VALID DIRECTION
    # ========================================================

    else:

        direction = "NONE"

        status = (
            "NO_ALIGNED_SETUP"
        )

        action = "NO_TRADE"

        setup_quality = "BLOCKED"

        final_reason = (
            "Trend direction is unavailable "
            "or neutral."
        )

    # ========================================================
    # ALL GATES
    # ========================================================

    all_hard_gates_passed = (
        final_gate_results[
            "trend_alignment"
        ]
        and final_gate_results[
            "zone"
        ]
        and final_gate_results[
            "key_level"
        ]
        and final_gate_results[
            "confirmation"
        ]
    )

    # ========================================================
    # RETURN
    # ========================================================

    return {

        "market":
            snapshot.get(
                "market",
                MARKET,
            ),

        "current_price":
            current_price,

        "timestamp_utc":
            snapshot.get(
                "timestamp_utc"
            ),

        # ----------------------------------------------------
        # TREND
        # ----------------------------------------------------

        "overall_bias":
            structure.get(
                "overall_bias"
            ),

        "four_hour_bias":
            four_hour_bias,

        "four_hour_confidence":
            four_hour_confidence,

        "one_hour_bias":
            one_hour_bias,

        "one_hour_confidence":
            one_hour_confidence,

        "fifteen_minute_bias":
            fifteen_minute_bias,

        "fifteen_minute_confidence":
            fifteen_minute_confidence,

        "trend_aligned":
            trend_aligned,

        "trend_direction":
            trend_direction,

        "trade_permission":
            permission,

        "alignment":
            alignment,

        # ----------------------------------------------------
        # ZONES
        # ----------------------------------------------------

        "four_hour_zone":
            four_hour_zone,

        "one_hour_zone":
            one_hour_zone,

        "fifteen_minute_zone":
            fifteen_minute_zone,

        "active_zone":
            active_zone,

        "zone_confirmed":
            zone_confirmed,

        "bullish_zone_confirmed":
            bullish_zone_confirmed,

        "bearish_zone_confirmed":
            bearish_zone_confirmed,

        # ----------------------------------------------------
        # KEY LEVELS
        # ----------------------------------------------------

        "key_levels":
            key_levels,

        "bullish_key_reaction":
            bullish_key_reaction,

        "bearish_key_reaction":
            bearish_key_reaction,

        "selected_key_reaction":
            selected_key_reaction,

        # ----------------------------------------------------
        # LIQUIDITY
        # ----------------------------------------------------

        "bullish_sweep":
            bullish_sweep,

        "bearish_sweep":
            bearish_sweep,

        # ----------------------------------------------------
        # DISPLACEMENT
        # ----------------------------------------------------

        "bullish_displacement":
            bullish_displacement,

        "bearish_displacement":
            bearish_displacement,

        # ----------------------------------------------------
        # FVG
        # ----------------------------------------------------

        "bullish_fvg":
            bullish_fvg,

        "bearish_fvg":
            bearish_fvg,

        # ----------------------------------------------------
        # RETEST
        # ----------------------------------------------------

        "bullish_fvg_retest":
            bullish_retest,

        "bearish_fvg_retest":
            bearish_retest,

        "fvg_retest_confirmed":
            (
                bullish_retest_confirmed
                if trend_direction
                == "LONG"
                else
                bearish_retest_confirmed
                if trend_direction
                == "SHORT"
                else False
            ),

        # ----------------------------------------------------
        # CONFIRMATIONS
        # ----------------------------------------------------

        "bullish_confirmations":
            bullish_confirmations,

        "bearish_confirmations":
            bearish_confirmations,

        "minimum_confirmations":
            MIN_CONFIRMATIONS,

        # ----------------------------------------------------
        # HARD GATES
        # ----------------------------------------------------

        "final_gate_results":
            final_gate_results,

        "all_hard_gates_passed":
            all_hard_gates_passed,

        "final_reason":
            final_reason,

        # ----------------------------------------------------
        # FINAL
        # ----------------------------------------------------

        "direction":
            direction,

        "setup_type":
            setup_type,

        "setup_quality":
            setup_quality,

        "status":
            status,

        "action":
            action,
    }


# ============================================================
# REPORT
# ============================================================

def print_report(
    result,
):

    print()

    print("=" * 58)

    print(
        "             XAU/USD AI SETUP ENGINE V6.1"
    )

    print("=" * 58)

    print(
        f"Market: "
        f"{result['market']}"
    )

    print(
        f"Current Price: "
        f"{result['current_price']}"
    )

    # ========================================================
    # TREND
    # ========================================================

    print()
    print("=== TREND ANALYSIS ===")

    print(
        f"4H: "
        f"{result['four_hour_bias']} "
        f"({result['four_hour_confidence']})"
    )

    print(
        f"1H: "
        f"{result['one_hour_bias']} "
        f"({result['one_hour_confidence']})"
    )

    print(
        f"15M: "
        f"{result['fifteen_minute_bias']} "
        f"({result['fifteen_minute_confidence']})"
    )

    print(
        "Trend Alignment: "
        f"{'PASS' if result['trend_aligned'] else 'FAILED'}"
    )

    print(
        f"Trend Direction: "
        f"{result['trend_direction']}"
    )

    print(
        f"Trade Permission: "
        f"{result['trade_permission']}"
    )

    # ========================================================
    # ZONES
    # ========================================================

    print()
    print("=== SUPPLY / DEMAND ZONES ===")

    print(
        f"4H Zone: "
        f"{result['four_hour_zone']}"
    )

    print(
        f"1H Zone: "
        f"{result['one_hour_zone']}"
    )

    print(
        f"15M Zone: "
        f"{result['fifteen_minute_zone']}"
    )

    active_zone = result[
        "active_zone"
    ]

    if active_zone:

        print(
            f"Active Zone: "
            f"{active_zone['timeframe']}"
        )

        zone = active_zone[
            "zone"
        ]

        print(
            f"Zone Type: "
            f"{zone.get('type')}"
        )

        print(
            f"Zone Range: "
            f"{zone.get('low')} "
            f"- "
            f"{zone.get('high')}"
        )

    else:

        print(
            "Active Zone: NONE"
        )

    print(
        f"Zone Confirmed: "
        f"{result['zone_confirmed']}"
    )

    # ========================================================
    # KEY LEVELS
    # ========================================================

    print()
    print("=== KEY LEVELS ===")

    for name, level in result[
        "key_levels"
    ].items():

        price = level.get(
            "price"
        )

        if price is None:

            print(
                f"{name}: UNAVAILABLE"
            )

        else:

            print(
                f"{name}: {price}"
            )

    # ========================================================
    # KEY LEVEL REACTION
    # ========================================================

    print()
    print("=== KEY LEVEL REACTION ===")

    bullish_reaction = result[
        "bullish_key_reaction"
    ]

    bearish_reaction = result[
        "bearish_key_reaction"
    ]

    print(
        "LONG REACTION: "
        f"{'CONFIRMED' if bullish_reaction['confirmed'] else 'NOT CONFIRMED'}"
    )

    if bullish_reaction[
        "confirmed"
    ]:

        print(
            f"  Level: "
            f"{bullish_reaction['level_name']}"
        )

        print(
            f"  Price: "
            f"{bullish_reaction['level_price']}"
        )

        print(
            f"  Reaction: "
            f"{bullish_reaction['reaction']}"
        )

        print(
            f"  Sweep: "
            f"{bullish_reaction['sweep']}"
        )

    else:

        print(
            f"  Nearest Level: "
            f"{bullish_reaction['nearest_level']}"
        )

        print(
            f"  Distance: "
            f"{bullish_reaction['nearest_distance']}"
        )

        print(
            f"  Reason: "
            f"{bullish_reaction['reason']}"
        )

    print()

    print(
        "SHORT REACTION: "
        f"{'CONFIRMED' if bearish_reaction['confirmed'] else 'NOT CONFIRMED'}"
    )

    if bearish_reaction[
        "confirmed"
    ]:

        print(
            f"  Level: "
            f"{bearish_reaction['level_name']}"
        )

        print(
            f"  Price: "
            f"{bearish_reaction['level_price']}"
        )

        print(
            f"  Reaction: "
            f"{bearish_reaction['reaction']}"
        )

        print(
            f"  Sweep: "
            f"{bearish_reaction['sweep']}"
        )

    else:

        print(
            f"  Nearest Level: "
            f"{bearish_reaction['nearest_level']}"
        )

        print(
            f"  Distance: "
            f"{bearish_reaction['nearest_distance']}"
        )

        print(
            f"  Reason: "
            f"{bearish_reaction['reason']}"
        )

    # ========================================================
    # LIQUIDITY
    # ========================================================

    print()
    print("=== LIQUIDITY SWEEP ===")

    liquidity = None

    if result[
        "trend_direction"
    ] == "LONG":

        liquidity = result[
            "bullish_sweep"
        ]

    elif result[
        "trend_direction"
    ] == "SHORT":

        liquidity = result[
            "bearish_sweep"
        ]

    if liquidity:

        print(
            f"Type: "
            f"{liquidity.get('type')}"
        )

        print(
            f"Strength: "
            f"{liquidity.get('strength')}"
        )

    else:

        print(
            "No directional sweep selected."
        )

    # ========================================================
    # DISPLACEMENT
    # ========================================================

    print()
    print("=== DISPLACEMENT ===")

    displacement = None

    if result[
        "trend_direction"
    ] == "LONG":

        displacement = result[
            "bullish_displacement"
        ]

    elif result[
        "trend_direction"
    ] == "SHORT":

        displacement = result[
            "bearish_displacement"
        ]

    if displacement:

        print(
            f"Type: "
            f"{displacement.get('type')}"
        )

        print(
            f"Strength: "
            f"{displacement.get('strength')}"
        )

    else:

        print(
            "No directional displacement selected."
        )

    # ========================================================
    # FVG
    # ========================================================

    print()
    print("=== FVG ===")

    fvg = None

    if result[
        "trend_direction"
    ] == "LONG":

        fvg = result[
            "bullish_fvg"
        ]

    elif result[
        "trend_direction"
    ] == "SHORT":

        fvg = result[
            "bearish_fvg"
        ]

    if fvg:

        print(
            f"Type: "
            f"{fvg.get('type')}"
        )

        print(
            f"Strength: "
            f"{fvg.get('strength')}"
        )

    else:

        print(
            "No directional FVG selected."
        )

    # ========================================================
    # FVG RETEST
    # ========================================================

    print()
    print("=== FVG RETEST ===")

    retest = None

    if result[
        "trend_direction"
    ] == "LONG":

        retest = result[
            "bullish_fvg_retest"
        ]

    elif result[
        "trend_direction"
    ] == "SHORT":

        retest = result[
            "bearish_fvg_retest"
        ]

    if retest:

        print(
            f"Type: "
            f"{retest.get('type')}"
        )

        print(
            f"Rejection: "
            f"{retest.get('rejection')}"
        )

        print(
            "Role: OPTIONAL"
        )

    else:

        print(
            "No retest confirmed."
        )

        print(
            "Role: OPTIONAL - NOT REQUIRED"
        )

    # ========================================================
    # CONFIRMATIONS
    # ========================================================

    print()
    print("=== CONFIRMATION ANALYSIS ===")

    print(
        f"Bullish Confirmations: "
        f"{result['bullish_confirmations']}"
    )

    print(
        f"Bearish Confirmations: "
        f"{result['bearish_confirmations']}"
    )

    print(
        f"Minimum Required: "
        f"{result['minimum_confirmations']}"
    )

    # ========================================================
    # HARD GATES
    # ========================================================

    print()
    print("=== FINAL HARD GATES ===")

    gates = result[
        "final_gate_results"
    ]

    print(
        f"Trend Alignment: "
        f"{'PASS' if gates['trend_alignment'] else 'FAIL'}"
    )

    print(
        f"Supply/Demand Zone: "
        f"{'PASS' if gates['zone'] else 'FAIL'}"
    )

    print(
        f"Key Level Reaction: "
        f"{'PASS' if gates['key_level'] else 'FAIL'}"
    )

    print(
        f"Confirmation: "
        f"{'PASS' if gates['confirmation'] else 'FAIL'}"
    )

    print(
        f"ALL HARD GATES: "
        f"{'PASS' if result['all_hard_gates_passed'] else 'FAIL'}"
    )

    # ========================================================
    # FINAL
    # ========================================================

    print()
    print("=" * 58)

    print(
        "                  FINAL DECISION"
    )

    print("=" * 58)

    print(
        f"Direction: "
        f"{result['direction']}"
    )

    print(
        f"Setup Type: "
        f"{result['setup_type']}"
    )

    print(
        f"Setup Quality: "
        f"{result['setup_quality']}"
    )

    print(
        f"Status: "
        f"{result['status']}"
    )

    print(
        f"Action: "
        f"{result['action']}"
    )

    print()

    print(
        f"Reason: "
        f"{result['final_reason']}"
    )

    print("=" * 58)


# ============================================================
# STANDALONE TEST
# ============================================================

if __name__ == "__main__":

    snapshot = (
        get_market_snapshot()
    )

    if snapshot is None:

        # No live MT5 data (e.g. Linux, or MT5 not running).
        # Fall back to the fixed simulated snapshot so the
        # standalone test still exercises the setup engine.
        print()
        print("LIVE MT5 SNAPSHOT UNAVAILABLE")
        print("Using simulated snapshot instead.")

        from data.market_data import (
            get_market_snapshot as get_simulated_snapshot,
        )

        snapshot = get_simulated_snapshot()

    result = build_setup(
        snapshot
    )

    print_report(
        result
    )