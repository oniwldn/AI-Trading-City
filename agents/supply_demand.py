"""
AI Trading City — Supply / Demand zones + HTF FVG zones + armed plans
(Andy 2026-12-04).

Andy's spec, in his words: the city must understand supply and
demand zones so it knows which direction to look for, and it must
think ahead — pre-plan the trade at a key level and enter when
price hits that price range and level. No limit orders: the trade
is pre-decided at the level in advance and triggers when price
arrives at the zone.

What "understand supply/demand" means (Andy 2026-12-04 14:38):
  - zones are AREAS at the base of strong moves, not lines;
  - a fresh (untested) zone is strongest and gets weaker with
    each test;
  - a zone FLIPS roles when broken (supply becomes demand and
    vice versa);
  - the zone type sets the direction to look for
    (demand -> longs, supply -> shorts).

A zone is detected at the base of an impulsive move: a short
consolidation (up to 2 small candles) followed by a displacement
candle (the existing displacement detector — body >= 60% of the
range and >= 1.5x the recent average body). The zone is the price
range of the base candles. Tests and flips are tracked by scanning
the candles after the zone formed.

HTF FVG zones use the same Nephew_Sam_ fill rule as the Key Zones
dropdown (a zone fills only when a candle CLOSES through it; a
closed-through zone flips to an iFVG and stays listed with its
flipped role). They are the key level AREAS for 1H/4H; FVGs
confirm the STRENGTH of the move off the level.

Armed plans are the anticipation layer: the nearest key levels on
each side, with the direction the city would look for at each one
and the trigger (rejection off the level, or break + retest).
They are computed BEFORE price arrives — the plan is made ahead,
the trigger is price entering the zone.

Simulation only. Does NOT place trades.
"""

from agents.displacement import analyze_displacement
from agents.fvg_detector import analyze_fvgs


# ============================================================
# SETTINGS
# ============================================================

# How far back to look for zones (bars of the timeframe).
# 300 bars: ~12 days on 1H, the full 4H list on 4H. A zone
# lives until it is filled or broken — it must not expire just
# because the window slid past the candle that formed it (a
# 100-bar lookback dropped a 4-day-old 1H demand zone between
# the 00:41 and 11:15 replays on 4 Dec 2026).
ZONE_LOOKBACK_BARS = 300

# Most zones kept per timeframe (most recent first).
MAX_ZONES_PER_TF = 8

# A base is a consolidation: its range must be no more than this
# fraction of the impulse candle's range. Kept tight — a wide
# "base" is not a zone, it is just the recent range.
BASE_MAX_FRACTION = 0.5

# Base length: up to this many candles before the impulse.
BASE_MAX_BARS = 2

# A zone wider than this fraction of price is a range, not a
# zone — the base was not a real consolidation.
ZONE_MAX_WIDTH_FRACTION = 0.01

# A zone flips only when price CLOSES beyond its far side and the
# next candle also closes beyond it (the break holds).
FLIP_CONFIRM_CLOSES = 2

# Armed plans: nearest levels kept on each side of price.
ARMED_PER_SIDE = 2


# ============================================================
# HELPERS
# ============================================================

def safe_float(value, default=None):

    try:

        return float(value)

    except (TypeError, ValueError):

        return default


def _overlap_fraction(low_a, high_a, low_b, high_b):

    """Fraction of the smaller range covered by the overlap."""

    lo = max(low_a, low_b)
    hi = min(high_a, high_b)

    if hi <= lo:
        return 0.0

    span_a = high_a - low_a
    span_b = high_b - low_b

    span = min(span_a, span_b)

    if span <= 0:
        return 0.0

    return (hi - lo) / span


# ============================================================
# SUPPLY / DEMAND ZONE DETECTION
# ============================================================

def detect_supply_demand_zones(
    candles,
    timeframe,
    lookback=ZONE_LOOKBACK_BARS,
):
    """Detect supply/demand zones on one timeframe's candles.

    Returns a list of zones, most recent first, each::

        {
            "type": "DEMAND" | "SUPPLY",
            "low": float, "high": float,
            "timeframe": "1H" | "4H",
            "formed_index": int, "formed_time": str,
            "impulse_size": float,
            "tests": int, "fresh": bool,
            "flipped": bool, "flip_time": str | None,
        }

    Detection: a displacement candle (see agents.displacement)
    preceded by a short consolidation (the base). The zone is the
    base's price range. Tests and flips are tracked over the
    candles after the zone formed: a test is price entering the
    zone (a candle's range overlapping it, counted once per entry);
    a flip is two consecutive closes beyond the zone's far side,
    after which the zone swaps type, resets its tests to 0 and is
    re-labelled.
    """

    if not candles or len(candles) < 5:
        return []

    window = list(candles)[-lookback:]

    moves = analyze_displacement(window)

    zones = []

    for move in moves:

        idx = move.get("candle", 0) - 1

        if idx < 1 or idx >= len(window):
            continue

        base = window[max(0, idx - BASE_MAX_BARS):idx]

        if not base:
            continue

        base_low = min(
            safe_float(c.get("low"), 0.0) for c in base
        )

        base_high = max(
            safe_float(c.get("high"), 0.0) for c in base
        )

        base_range = base_high - base_low
        impulse_range = safe_float(move.get("range"), 0.0) or 0.0

        if impulse_range <= 0:
            continue

        if base_range > BASE_MAX_FRACTION * impulse_range:
            continue

        mid_price = (base_low + base_high) / 2.0

        if (
            mid_price > 0
            and base_range > ZONE_MAX_WIDTH_FRACTION * mid_price
        ):
            continue

        zone_type = (
            "DEMAND"
            if move.get("type") == "BULLISH_DISPLACEMENT"
            else "SUPPLY"
        )

        # Deduplicate: an overlapping zone of the same type already
        # kept means this impulse grew out of the same base.
        if any(
            z["type"] == zone_type
            and _overlap_fraction(
                z["low"], z["high"], base_low, base_high,
            ) > 0.5
            for z in zones
        ):
            continue

        zones.append(
            {
                "type": zone_type,
                "low": base_low,
                "high": base_high,
                "timeframe": timeframe,
                "formed_index": idx,
                "formed_time": window[idx].get("time"),
                "impulse_size": impulse_range,
                "tests": 0,
                "fresh": True,
                "flipped": False,
                "flip_time": None,
            }
        )

    for zone in zones:
        _track_zone(zone, window)

    zones.sort(key=lambda z: z["formed_index"], reverse=True)

    return zones[:MAX_ZONES_PER_TF]


def _track_zone(zone, window):
    """Count tests and detect flips over the candles after a zone
    formed. A test is one entry into the zone (consecutive candles
    inside it count once). A flip is FLIP_CONFIRM_CLOSES closes
    beyond the zone's far side in a row — the zone swaps type,
    resets its tests and is re-labelled."""

    start = zone["formed_index"] + 1

    in_zone = False
    beyond_run = 0

    for candle in window[start:]:

        low = safe_float(candle.get("low"))
        high = safe_float(candle.get("high"))
        close = safe_float(candle.get("close"))

        if low is None or high is None:
            continue

        zone_low = zone["low"]
        zone_high = zone["high"]

        if zone["type"] == "DEMAND":
            beyond = close is not None and close < zone_low
        else:
            beyond = close is not None and close > zone_high

        if beyond:
            beyond_run += 1
            in_zone = False

            if (
                beyond_run >= FLIP_CONFIRM_CLOSES
                and not zone["flipped"]
            ):
                zone["type"] = (
                    "SUPPLY"
                    if zone["type"] == "DEMAND"
                    else "DEMAND"
                )
                zone["flipped"] = True
                zone["flip_time"] = candle.get("time")
                zone["tests"] = 0
                zone["fresh"] = True
                beyond_run = 0

            continue

        beyond_run = 0

        overlaps = low <= zone_high and high >= zone_low

        if overlaps and not in_zone:
            zone["tests"] += 1
            in_zone = True
        elif not overlaps:
            in_zone = False

    zone["fresh"] = zone["tests"] == 0


# ============================================================
# HTF FVG ZONES (1H / 4H — the key level AREAS)
# ============================================================

def htf_fvg_zones(candles, timeframe, max_bars_back=100):
    """Nephew_Sam_-style FVG zones for one timeframe, same fill
    rule as the Key Zones dropdown: a zone is OPEN until a later
    candle CLOSES through its near edge (a wick touching it does
    NOT fill it). A closed-through zone flips to an iFVG and stays
    listed with its flipped role. A zone closed through its far
    edge afterwards is FILLED and dropped.

    Returns [{...fvg, "status": "OPEN"|"IFVG", "role":
    "SUPPORT"|"RESISTANCE", "timeframe": ...}], most recent
    first, at most 3 per timeframe (the same most-recent-3 the
    dropdown shows). Filled zones are never listed.
    """

    window = list(candles or [])[-max_bars_back:]

    zones = []

    for fvg in analyze_fvgs(window):

        lo = safe_float(fvg.get("lower_bound"))
        hi = safe_float(fvg.get("upper_bound"))

        if lo is None or hi is None:
            continue

        bullish = fvg.get("type") == "BULLISH_FVG"

        status = "OPEN"

        for c in window[fvg.get("candle", 0):]:

            close = safe_float(c.get("close")) if isinstance(c, dict) else None

            if close is None:
                continue

            if status == "OPEN":

                if bullish and close < lo:
                    status = "IFVG"
                elif not bullish and close > hi:
                    status = "IFVG"

            elif status == "IFVG":

                if bullish and close > hi:
                    status = "FILLED"
                    break
                elif not bullish and close < lo:
                    status = "FILLED"
                    break

        if status == "FILLED":
            continue

        role = (
            ("SUPPORT" if bullish else "RESISTANCE")
            if status == "OPEN"
            else ("RESISTANCE" if bullish else "SUPPORT")
        )

        zones.append(
            {
                **fvg,
                "status": status,
                "role": role,
                "timeframe": timeframe,
            }
        )

    zones.sort(key=lambda z: z.get("candle", 0), reverse=True)

    return zones[:3]


# ============================================================
# ARMED PLANS (anticipation — the trade, pre-decided)
# ============================================================

def compute_armed_plans(
    current_price,
    levels,
    zones,
    htf_zones,
    daily_bias,
    tolerance,
):
    """The nearest key levels on each side, with the direction the
    city would look for at each one and the trigger. Computed
    BEFORE price arrives — the plan is made ahead, the trigger is
    price entering the zone.

    A plan's direction comes from the level's nature: a demand
    zone or a support level -> LONG; a supply zone or a resistance
    level -> SHORT. A line level above price is resistance (SHORT
    side), below price is support (LONG side); POC follows the
    daily bias. Each plan names both entry modes — rejection off
    the level, or break + retest — because either can be the
    trigger at that level.

    Returns up to ARMED_PER_SIDE plans above and below price,
    each {name, price, low, high, kind, direction, trigger,
    distance, status, with_bias, tests, fresh, flipped}.
    """

    if current_price is None:
        return []

    bias_direction = (daily_bias or {}).get("direction")

    candidates = []

    for lvl in levels or []:

        price = safe_float(lvl.get("price"))

        if price is None:
            continue

        name = str(lvl.get("name") or "Level")

        if "POC" in name.upper():
            direction = bias_direction

            if direction not in ("LONG", "SHORT"):
                continue

        else:
            direction = (
                "SHORT" if price > current_price else "LONG"
            )

        candidates.append(
            {
                "name": name,
                "price": price,
                "low": None,
                "high": None,
                "kind": str(lvl.get("kind") or "LEVEL"),
                "direction": direction,
                "source": "LEVEL",
                "tests": None,
                "fresh": None,
                "flipped": None,
            }
        )

    for zone in zones or []:

        direction = (
            "LONG" if zone.get("type") == "DEMAND" else "SHORT"
        )

        mid = (zone["low"] + zone["high"]) / 2.0

        candidates.append(
            {
                "name": (
                    f"{zone.get('timeframe', '')} "
                    f"{str(zone.get('type', '')).title()} zone"
                ),
                "price": mid,
                "low": zone["low"],
                "high": zone["high"],
                "kind": "SUPPLY/DEMAND",
                "direction": direction,
                "source": "ZONE",
                "tests": zone.get("tests", 0),
                "fresh": zone.get("fresh", True),
                "flipped": zone.get("flipped", False),
            }
        )

    for fz in htf_zones or []:

        if fz.get("status") == "FILLED":
            continue

        direction = (
            "LONG" if fz.get("role") == "SUPPORT" else "SHORT"
        )

        lo = safe_float(fz.get("lower_bound"))
        hi = safe_float(fz.get("upper_bound"))

        if lo is None or hi is None:
            continue

        candidates.append(
            {
                "name": (
                    f"{fz.get('timeframe', '')} "
                    f"{'Bullish' if fz.get('type') == 'BULLISH_FVG' else 'Bearish'} "
                    f"FVG ({fz.get('status', '')})"
                ),
                "price": (lo + hi) / 2.0,
                "low": lo,
                "high": hi,
                "kind": "HTF FVG",
                "direction": direction,
                "source": "FVG",
                "tests": None,
                "fresh": fz.get("status") == "OPEN",
                "flipped": fz.get("status") == "IFVG",
            }
        )

    for plan in candidates:

        if plan["low"] is not None and plan["high"] is not None:

            if plan["low"] <= current_price <= plan["high"]:
                plan["distance"] = 0.0
            else:
                plan["distance"] = min(
                    abs(current_price - plan["low"]),
                    abs(current_price - plan["high"]),
                )

        else:
            plan["distance"] = abs(current_price - plan["price"])

        if plan["distance"] == 0.0:
            plan["status"] = "AT_ZONE"
        elif plan["distance"] <= tolerance:
            plan["status"] = "APPROACHING"
        else:
            plan["status"] = "ARMED"

        plan["trigger"] = "REJECTION or BREAK+RETEST"

        plan["with_bias"] = (
            None
            if bias_direction not in ("LONG", "SHORT")
            else plan["direction"] == bias_direction
        )

    above = sorted(
        (p for p in candidates if p["price"] > current_price),
        key=lambda p: p["price"],
    )[:ARMED_PER_SIDE]

    below = sorted(
        (p for p in candidates if p["price"] <= current_price),
        key=lambda p: p["price"],
        reverse=True,
    )[:ARMED_PER_SIDE]

    plans = sorted(
        above + below,
        key=lambda p: p["distance"],
    )

    return plans
