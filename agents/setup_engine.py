"""
============================================================
AI TRADING CITY
SETUP ENGINE V6.1
============================================================

LIVE NAS100 SETUP ANALYSIS ENGINE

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

from datetime import datetime, timedelta, timezone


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

MARKET = "NQ1!"

# NQ1! scale: original NAS100 buffers 25 / 10 points, correct
# again at ~24,800. Same relative size as before.
ZONE_BUFFER = 25
KEY_LEVEL_BUFFER = 10

REACTION_LOOKBACK = 12

MIN_CONFIRMATIONS = 2

# KEY-LEVEL PROXIMITY GUARD (Andy 2026-12-04, DEMO-003 teardown):
# a trend trade must not enter within this many points of a known
# opposing level (resistance above a long entry, support below a
# short entry) unless price has broken the level and retested it.
# 100 points catches both the London high (57 below the DEMO-003
# entry) and the confirmed double top (75 below it). Named constant
# so it is easy to tune. Gold tower uses 15 (same relative size).
KEY_LEVEL_GUARD_POINTS = 100

# POST-OPEN SETTLE WINDOW (Andy 2026-12-04): no new trade in the
# first 15 minutes after a session open (Asia 09:00, London 18:00,
# New York 00:30 Brisbane). The open is volatile; let it settle
# before judging what price will do.
SETTLE_WINDOW_MINUTES = 15

# REJECTION SETUP (Andy 2026-12-04): a level sweep only counts as
# a rejection if the sweep happened recently — the rejection candle
# must come within this many closed 15M candles of the sweep. A
# level swept hours ago and already rejected is not a fresh setup.
REJECTION_SWEEP_LOOKBACK = 4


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


def last_matching(
    items,
    item_type,
):
    """Return the FRESHEST (last) item of the given type.

    The detectors return signals oldest-first, so first_matching()
    returns the OLDEST signal in the window. Confirmations must be
    the freshest — a signal from 50 hours ago is not evidence for
    a trade being decided now (DEMO-003 teardown, 2026-12-04: the
    three confirmations behind DEMO-003 were from 1 Dec, ~51h old,
    while the fresh NY-open sweep was never selected).
    """

    if not items:
        return None

    if isinstance(
        items,
        dict,
    ):

        items = [items]

    result = None

    for item in items:

        if not isinstance(
            item,
            dict,
        ):

            continue

        if item.get("type") == item_type:

            result = item

    return result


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

    # Confirmations use the FRESHEST matching signal in the window
    # (last_matching), not the oldest (first_matching). The detectors
    # return signals oldest-first; picking the first match meant a
    # trade could be "confirmed" by a signal ~51 hours old while the
    # fresh trigger was ignored (DEMO-003, 2026-12-04).
    bullish_sweep = last_matching(
        liquidity,
        "BULLISH_SWEEP",
    )

    bearish_sweep = last_matching(
        liquidity,
        "BEARISH_SWEEP",
    )

    bullish_displacement = (
        last_matching(
            displacement,
            "BULLISH_DISPLACEMENT",
        )
    )

    bearish_displacement = (
        last_matching(
            displacement,
            "BEARISH_DISPLACEMENT",
        )
    )

    bullish_fvg = last_matching(
        fvgs,
        "BULLISH_FVG",
    )

    bearish_fvg = last_matching(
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
# TRADING KEY LEVELS + GUARD + REJECTION + SETTLE
# (Andy 2026-12-04, DEMO-003 teardown)
# ============================================================
#
# Key Zones was display-only: the setup engine never knew where
# price sat relative to the levels the dashboard already computed
# (killzone highs/lows, pivots, POC/VAH/VAL, PDH/PDL, double
# top/bottom). These helpers wire that display-side level data
# into the trading path — reusing it, never duplicating it — so
# the engine can (1) refuse to buy into resistance / sell into
# support, and (2) recognise a sweep-and-rejection of a level
# as a trade in its own right.

def _safe_analyze_indicators(
    snapshot,
    current_price,
):
    """execution.indicators for one snapshot, never raising.

    Returns the indicators dict, or {} if the module or the data
    is unavailable. The guard and the rejection setup then simply
    have fewer levels to work with — they never block trading
    because a display module failed.
    """

    try:

        import execution.indicators as _ind

        out = _ind.analyze_indicators(
            snapshot,
            current_price,
        )

        return out if isinstance(out, dict) else {}

    except Exception:

        return {}


def collect_trading_key_levels(
    snapshot,
    structure,
    current_price,
    indicators=None,
):
    """Flat list of the key levels the city already computes.

    Sources (all reused, nothing computed twice):
      - execution.indicators: killzone highs/lows, pivots,
        POC/VAH/VAL, PDH/PDL/PWH/PWL, double top/bottom levels.
      - this engine's own calculate_key_levels: session high/low
        and the 1H/4H swing highs/lows.
    Returns [{"name", "price", "kind"}]. Near-duplicates (the same
    level from two sources, e.g. PDH = NYPM killzone high) are
    collapsed to one entry.
    """

    levels = []

    def _add(name, price, kind):

        price = safe_float(price)

        if price is None:
            return

        levels.append(
            {
                "name": name,
                "price": price,
                "kind": kind,
            }
        )

    if indicators is None:

        indicators = _safe_analyze_indicators(
            snapshot,
            current_price,
        )

    for kz in indicators.get("killzones") or []:

        if not isinstance(kz, dict):
            continue

        _add(
            f"{kz.get('name', '')} KZ high",
            kz.get("high"),
            "KILLZONE",
        )

        _add(
            f"{kz.get('name', '')} KZ low",
            kz.get("low"),
            "KILLZONE",
        )

    for kl in indicators.get("key_levels") or []:

        if not isinstance(kl, dict):
            continue

        _add(
            kl.get("label", "Key level"),
            kl.get("price"),
            kl.get("kind", "KEY LEVEL"),
        )

    patterns = indicators.get("patterns") or {}

    for side, label in (
        ("top", "Double top"),
        ("bottom", "Double bottom"),
    ):

        pattern = patterns.get(side)

        if isinstance(pattern, dict):

            _add(
                label,
                pattern.get("level"),
                "DOUBLE PATTERN",
            )

    try:

        own = calculate_key_levels(
            snapshot.get("15M")
            or snapshot.get("M15")
            or [],
            structure.get("4H", {}),
            structure.get("1H", {}),
        ) or {}

        for key in (
            "SESSION_HIGH",
            "SESSION_LOW",
            "1H_HIGH",
            "1H_LOW",
            "4H_HIGH",
            "4H_LOW",
        ):

            entry = own.get(key)

            if not isinstance(entry, dict):
                continue

            if not entry.get("available", True):
                continue

            _add(
                key.replace("_", " ").title(),
                entry.get("price"),
                "SETUP ENGINE",
            )

    except Exception:

        pass

    deduped = []

    for lvl in levels:

        if any(
            abs(lvl["price"] - kept["price"]) < 0.5
            for kept in deduped
        ):
            continue

        deduped.append(lvl)

    return deduped


def _level_broken_and_retested(
    closed_candles,
    level_price,
    direction,
):
    """Break-and-retest exception for the key-level guard.

    LONG: price closed above the level at some point in the recent
    lookback AND the most recent closed candle also closed above
    it — the level has flipped from resistance to support, so
    buying the pullback to it is the trade, not a mistake.
    SHORT: mirror image (closes below the level).
    """

    if not closed_candles or level_price is None:
        return False

    recent = closed_candles[-REACTION_LOOKBACK:]

    closes = []

    for candle in recent:

        close = safe_float(candle.get("close"))

        if close is not None:
            closes.append(close)

    if not closes:
        return False

    if direction == "LONG":

        return (
            any(close > level_price for close in closes)
            and closes[-1] > level_price
        )

    return (
        any(close < level_price for close in closes)
        and closes[-1] < level_price
    )


def check_key_level_guard(
    levels,
    current_price,
    direction,
    closed_candles,
):
    """Key-level proximity guard (Andy 2026-12-04).

    A trend LONG must not enter within KEY_LEVEL_GUARD_POINTS
    below a known resistance level; a trend SHORT must not enter
    within the same distance above a known support level — unless
    price has already broken the level and retested it (see
    _level_broken_and_retested). Returns {"blocked", "level",
    "distance", "break_and_retest", "reason"}.

    The guard is a WAIT on setup formation, not a veto: it keeps
    the setup from forming, it never blocks a trade outright.
    The double-top/bottom soft-warning rule is untouched (still
    an abstention, never a hard block). The guard applies to the
    ordinary trend LONG/SHORT branches only — NOT to rejection
    setups, whose whole thesis is the level interaction (a sweep
    and a close back) and whose stop sits beyond the swept level.
    """

    result = {
        "blocked": False,
        "level": None,
        "distance": None,
        "break_and_retest": False,
        "reason": "No opposing level within guard range.",
    }

    if current_price is None or not levels:
        return result

    if direction == "LONG":

        above = [
            lvl for lvl in levels
            if lvl["price"] > current_price
        ]

        if not above:
            return result

        nearest = min(above, key=lambda lvl: lvl["price"])

        distance = nearest["price"] - current_price

    else:

        below = [
            lvl for lvl in levels
            if lvl["price"] < current_price
        ]

        if not below:
            return result

        nearest = max(below, key=lambda lvl: lvl["price"])

        distance = current_price - nearest["price"]

    result["level"] = nearest
    result["distance"] = round(distance, 2)

    if distance > KEY_LEVEL_GUARD_POINTS:
        return result

    if _level_broken_and_retested(
        closed_candles,
        nearest["price"],
        direction,
    ):

        result["break_and_retest"] = True

        result["reason"] = (
            f"{direction} entry {current_price} sits "
            f"{distance:.1f} points from {nearest['name']} "
            f"{nearest['price']}, but price has broken the "
            f"level and retested it — guard waived."
        )

        return result

    result["blocked"] = True

    side = "below" if direction == "LONG" else "above"

    result["reason"] = (
        f"{direction} entry {current_price} sits "
        f"{distance:.1f} points {side} {nearest['name']} "
        f"{nearest['price']} — waiting for a break-and-"
        f"retest or a pullback away from the level."
    )

    return result


def _closed_candles(
    candles_15m,
    snapshot,
):
    """15M candles with the in-progress bar removed.

    A rejection needs a CLOSED candle (a close back below/above a
    level is only a rejection once the bar closes). The last bar in
    the snapshot is in progress while its start + 15 min is after
    the snapshot time; if the snapshot time is missing, assume it
    is in progress and drop it (the safe choice).
    """

    if not candles_15m:
        return []

    now = None

    if isinstance(snapshot, dict):

        now = parse_candle_time(
            snapshot.get("timestamp_utc")
        )

    if now is None:
        return list(candles_15m[:-1])

    last_start = parse_candle_time(
        candles_15m[-1].get("time")
    )

    if last_start is None:
        return list(candles_15m[:-1])

    if now < last_start + timedelta(minutes=15):
        return list(candles_15m[:-1])

    return list(candles_15m)


def detect_rejection_setup(
    closed_candles,
    levels,
    confirmations,
    patterns,
):
    """Rejection-at-a-high/low setup (Andy 2026-12-04, DEMO-003).

    SHORT: price sweeps above a known high (killzone high, PDH,
    double-top level, VAH/POC, pivot), then the most recent CLOSED
    15M candle closes back below that level on a bearish
    displacement candle, with a fresh bearish FVG overhead.
    LONG: mirror image at a known low. All four conditions must
    be present, and the sweep must be recent (within
    REJECTION_SWEEP_LOOKBACK closed candles) — a level swept
    hours ago is not a fresh rejection.

    The setup is allowed even while 4H/1H structure is still
    bullish (SHORT) or bearish (LONG): the rejection IS the
    evidence the higher timeframes have not caught up with yet.
    A confirmed double bottom arguing against a new short (or a
    double top against a new long) is handled the same way the
    double top/bottom rule is handled everywhere else — as an
    abstention, not a block: the setup still forms but its
    quality is downgraded to GOOD and the opposing pattern is
    recorded on the setup.

    Returns a dict with direction, level, sweep extreme (the
    invalidation for the stop), rejection candle, displacement
    and FVG evidence, and the opposing pattern if any — or None.
    """

    if len(closed_candles) < 2 or not levels:
        return None

    latest = closed_candles[-1]

    latest_close = safe_float(latest.get("close"))
    latest_open = safe_float(latest.get("open"))

    if latest_close is None or latest_open is None:
        return None

    if latest_close < latest_open:
        direction = "SHORT"
    elif latest_close > latest_open:
        direction = "LONG"
    else:
        return None

    window = closed_candles[-REJECTION_SWEEP_LOOKBACK:]

    if direction == "SHORT":

        candidates = []

        for lvl in levels:

            if lvl["price"] <= latest_close:
                continue

            sweep_high = None

            for candle in window:

                high = safe_float(candle.get("high"))

                if high is not None and high > lvl["price"]:

                    sweep_high = (
                        high
                        if sweep_high is None
                        else max(sweep_high, high)
                    )

            if sweep_high is not None:
                candidates.append((lvl, sweep_high))

        if not candidates:
            return None

        level, sweep_extreme = max(
            candidates,
            key=lambda item: item[0]["price"],
        )

        fvg_type = "BEARISH_FVG"

    else:

        candidates = []

        for lvl in levels:

            if lvl["price"] >= latest_close:
                continue

            sweep_low = None

            for candle in window:

                low = safe_float(candle.get("low"))

                if low is not None and low < lvl["price"]:

                    sweep_low = (
                        low
                        if sweep_low is None
                        else min(sweep_low, low)
                    )

            if sweep_low is not None:
                candidates.append((lvl, sweep_low))

        if not candidates:
            return None

        level, sweep_extreme = min(
            candidates,
            key=lambda item: item[0]["price"],
        )

        fvg_type = "BULLISH_FVG"

    # Displacement must be ON the rejection candle itself.
    displacement = None

    for move in analyze_displacement(closed_candles):

        if not isinstance(move, dict):
            continue

        if (
            move.get("type")
            == (
                "BEARISH_DISPLACEMENT"
                if direction == "SHORT"
                else "BULLISH_DISPLACEMENT"
            )
            and move.get("candle") == len(closed_candles)
        ):

            displacement = move
            break

    if displacement is None:
        return None

    # FVG: the freshest FVG in the direction of the trade must sit
    # on the far side of price — bearish FVG overhead for a short,
    # bullish FVG underneath for a long. The freshest signal is
    # used (same rule as the confirmation fix); there was no fresh
    # bearish 15M FVG within 12 bars at the 12:15 rejection, only
    # the freshest overhead one, so no extra recency cap is put
    # on this leg — the sweep recency above is the freshness test.
    fvg = (confirmations or {}).get(
        "bearish_fvg" if direction == "SHORT" else "bullish_fvg"
    )

    if not isinstance(fvg, dict):
        return None

    if direction == "SHORT":

        fvg_low = safe_float(fvg.get("lower_bound"))

        if fvg_low is None or fvg_low <= latest_close:
            return None

    else:

        fvg_high = safe_float(fvg.get("upper_bound"))

        if fvg_high is None or fvg_high >= latest_close:
            return None

    # Opposing double pattern: abstention, not a block. A
    # confirmed double bottom argues against a new short (and a
    # double top against a new long) — the setup still forms,
    # but at GOOD quality instead of HIGH.
    opposing_pattern = None

    if isinstance(patterns, dict):

        opposing = patterns.get(
            "bottom" if direction == "SHORT" else "top"
        )

        if isinstance(opposing, dict) and opposing.get("level") is not None:

            if opposing.get("status") in ("FORMING", "CONFIRMED"):

                opposing_pattern = {
                    "kind": opposing.get("kind"),
                    "level": opposing.get("level"),
                    "status": opposing.get("status"),
                }

    return {
        "direction": direction,
        "setup_type": (
            "REJECTION_SHORT"
            if direction == "SHORT"
            else "REJECTION_LONG"
        ),
        "level_name": level["name"],
        "level_price": level["price"],
        "level_kind": level["kind"],
        "sweep_extreme": sweep_extreme,
        "rejection_close": latest_close,
        "rejection_time": latest.get("time"),
        "displacement": displacement,
        "fvg": fvg,
        "opposing_pattern": opposing_pattern,
    }


def check_settle_window(
    snapshot,
):
    """Post-open settle window (Andy 2026-12-04).

    Returns {"in_settle_window", "session", "minutes_since_open"}.
    True in the first SETTLE_WINDOW_MINUTES (15) after a session
    open (Asia 09:00, London 18:00, New York 00:30 Brisbane),
    using the city's existing session definitions. This is a
    timing pause in the deterministic chain only — the existing
    session-open extra-weight rule in the indicators/council is
    untouched.
    """

    result = {
        "in_settle_window": False,
        "session": None,
        "minutes_since_open": None,
    }

    try:

        import execution.indicators as _ind

        opens = _ind.SESSION_OPENS
        brisbane = _ind.BRISBANE

    except Exception:

        return result

    now_utc = None

    if isinstance(snapshot, dict):

        now_utc = parse_candle_time(
            snapshot.get("timestamp_utc")
        )

    if now_utc is None:

        now_utc = datetime.now(timezone.utc)

    now_bne = now_utc.astimezone(brisbane)

    latest = None

    for name, start_t in opens:

        for day_offset in (0, -1):

            day = now_bne.date() + timedelta(days=day_offset)

            start = datetime.combine(day, start_t, tzinfo=brisbane)

            if start <= now_bne and (
                latest is None or start > latest[1]
            ):

                latest = (name, start)

    if latest is None:
        return result

    minutes = (now_bne - latest[1]).total_seconds() / 60.0

    result["minutes_since_open"] = round(minutes, 1)
    result["session"] = latest[0]

    if minutes < SETTLE_WINDOW_MINUTES:
        result["in_settle_window"] = True

    return result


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
    # TRADING KEY LEVELS (display levels wired into trading)
    # ========================================================
    #
    # Andy 2026-12-04 (DEMO-003 teardown): Key Zones was
    # display-only. The levels the city already computes are
    # collected here once and reused by the key-level guard
    # and the rejection setup below.

    display_indicators = _safe_analyze_indicators(
        snapshot,
        current_price,
    )

    trading_levels = collect_trading_key_levels(
        snapshot,
        structure,
        current_price,
        display_indicators,
    )

    closed_candles = _closed_candles(
        candles_15m,
        snapshot,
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

    # Key-level guard verdict (LONG/SHORT branches), rejection
    # setup (fallback branch) and settle-window verdict — all
    # recorded on the result for the dashboard/diagnostics.
    key_level_guard = None
    rejection = None
    settle_window = check_settle_window(snapshot)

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

            # KEY-LEVEL PROXIMITY GUARD (Andy 2026-12-04): do not
            # buy into resistance. If the entry sits within
            # KEY_LEVEL_GUARD_POINTS below a known resistance level
            # (and price has not broken and retested it), the setup
            # stays WAITing instead of forming.
            key_level_guard = check_key_level_guard(
                trading_levels,
                current_price,
                "LONG",
                closed_candles,
            )

            if key_level_guard["blocked"]:

                status = (
                    "KEY_LEVEL_GUARD"
                )

                action = "WAIT"

                final_reason = key_level_guard["reason"]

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

            # KEY-LEVEL PROXIMITY GUARD (Andy 2026-12-04): do not
            # sell into support. Mirror of the long guard — if the
            # entry sits within KEY_LEVEL_GUARD_POINTS above a
            # known support level (and price has not broken and
            # retested it), the setup stays WAITing.
            key_level_guard = check_key_level_guard(
                trading_levels,
                current_price,
                "SHORT",
                closed_candles,
            )

            if key_level_guard["blocked"]:

                status = (
                    "KEY_LEVEL_GUARD"
                )

                action = "WAIT"

                final_reason = key_level_guard["reason"]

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
    # REJECTION-AT-A-HIGH/LOW (fallback — Andy 2026-12-04)
    # ========================================================
    #
    # If no ordinary trend setup formed, check for a sweep and
    # rejection of a known level. This is allowed even while the
    # higher timeframes are still aligned the other way — the
    # rejection is the evidence they have not caught up with yet.
    # It is a fallback, not an override: a trend setup that
    # formed above wins. The ordinary hard-gate results are left
    # as they are (the rejection path has its own four
    # conditions); the trend gate is bypassed for rejection
    # setups in evaluate_final_decision, not here.

    if action != "READY_FOR_ENTRY_VALIDATION":

        rejection = detect_rejection_setup(
            closed_candles,
            trading_levels,
            confirmations,
            display_indicators.get("patterns") or {},
        )

        if rejection is not None:

            direction = rejection["direction"]

            setup_type = rejection["setup_type"]

            setup_quality = (
                "GOOD"
                if rejection["opposing_pattern"] is not None
                else "HIGH"
            )

            status = (
                "POTENTIAL_LONG_ENTRY"
                if direction == "LONG"
                else "POTENTIAL_SHORT_ENTRY"
            )

            action = "READY_FOR_ENTRY_VALIDATION"

            selected_key_reaction = None

            fvg_side = (
                "overhead"
                if direction == "SHORT"
                else "underneath"
            )

            final_reason = (
                f"Rejection of {rejection['level_name']} "
                f"{rejection['level_price']} — sweep, close back, "
                f"{rejection['displacement']['strength']} "
                f"displacement, fresh "
                f"{rejection['fvg']['type']} {fvg_side}."
            )

    # ========================================================
    # POST-OPEN SETTLE WINDOW (Andy 2026-12-04)
    # ========================================================
    #
    # No NEW trade in the first 15 minutes after a session
    # open. This is a timing pause, not a directional veto: a
    # setup that would have formed (trend or rejection) stays
    # WAITing, with its would-be direction and type kept on the
    # result for diagnostics.

    if (
        action == "READY_FOR_ENTRY_VALIDATION"
        and settle_window.get("in_settle_window")
    ):

        status = "SESSION_OPEN_SETTLE"

        action = "WAIT"

        setup_quality = "BLOCKED"

        final_reason = (
            f"Within the first {SETTLE_WINDOW_MINUTES} minutes "
            f"after the {settle_window.get('session')} open — "
            f"waiting for the open to settle."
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

        # ----------------------------------------------------
        # KEY-LEVEL GUARD / REJECTION / SETTLE (2026-12-04)
        # ----------------------------------------------------

        "trading_key_levels":
            trading_levels,

        "key_level_guard":
            key_level_guard,

        "rejection":
            rejection,

        "settle_window":
            settle_window,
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
        "             NAS100 AI SETUP ENGINE V6.1"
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