"""
AI Trading City
Entry Validator V3

Purpose:
- Validate whether the setup is actually ready for entry.
- Select a deterministic entry price.
- Build structural stop candidates.
- Select a conservative structural stop.
- Calculate a level-based target: the next key level in the
  direction of the trade (Andy 2026-12-04). The old mechanical
  3R target survives only as a documented fallback when no key
  level lies in the trade's direction within a sane distance.
- Provide a clear trade plan for the risk engine.

IMPORTANT:
- Simulation only.
- No broker orders.
- No live trading.
"""

from data.market_data import get_market_snapshot
from agents.setup_engine import build_setup, KEY_LEVEL_GUARD_POINTS


# ============================================================
# CONFIGURATION
# ============================================================

RISK_REWARD = 3  # fallback only (see select_level_target)

# Level-based target (Andy 2026-12-04): the take-profit is the
# next SIGNIFICANT key level in the direction of the trade, not
# a mechanical 3R. Significant levels only (Andy 2026-12-04):
# supply/demand zones, swing highs/lows, session/daily/weekly
# extremes, double patterns. FVGs are resistance areas only —
# never a destination to aim at — and pivots / POC-VAH-VAL are
# waypoints, not destinations, so none of them are targets.
# If the nearest significant level in the trade's direction is
# farther than this, it is not a sane take-profit for a demo
# trade held over hours — fall back to the old 3R target. 10x
# the city's own "near a level" scale
# (KEY_LEVEL_GUARD_POINTS): 1000 pts Nasdaq, 150 pts gold.
# Covers Andy's ideal level-to-level trade
# (short 27,656 -> 26,964 = 692 pts).
TARGET_FALLBACK_MAX_POINTS = 10 * KEY_LEVEL_GUARD_POINTS

# Minimum target distance (Andy 2026-12-04): a level must sit
# at least this far from entry to be a target, so a level 1-2
# pts from entry can never be one. 0.5x the guard distance:
# 50 pts Nasdaq, 7.5 pts gold — half the city's own "near a
# level" scale, and well above 15M noise.
TARGET_MIN_DISTANCE_POINTS = 0.5 * KEY_LEVEL_GUARD_POINTS


# ============================================================
# HELPERS
# ============================================================

def safe_float(value):
    """Convert a value to float safely."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def add_candidate(candidates, name, price):
    """Add a valid stop candidate to the candidate list."""
    price = safe_float(price)

    if price is not None:
        candidates.append({
            "name": name,
            "price": price
        })


def select_long_stop(entry_price, candidates):
    """
    Select the most conservative valid structural stop for a long.

    For a long trade, every valid stop must be BELOW entry.

    The lowest valid structural level is selected because it gives
    the trade the most room before structural invalidation.
    """

    valid = [
        candidate
        for candidate in candidates
        if candidate["price"] < entry_price
    ]

    if not valid:
        return None

    selected = min(valid, key=lambda candidate: candidate["price"])

    return selected


def select_short_stop(entry_price, candidates):
    """
    Select the most conservative valid structural stop for a short.

    For a short trade, every valid stop must be ABOVE entry.

    The highest valid structural level is selected because it gives
    the trade the most room before structural invalidation.
    """

    valid = [
        candidate
        for candidate in candidates
        if candidate["price"] > entry_price
    ]

    if not valid:
        return None

    selected = max(valid, key=lambda candidate: candidate["price"])

    return selected


def _is_live_session_extreme(level, distance):
    """True when the level is a killzone extreme from the session
    still in progress AND price is sitting on it (within guard
    distance). A live extreme is not a take-profit destination —
    it is where price already is. A completed session's extreme
    is a fixed level and stays a candidate."""

    return (
        level.get("kind") == "KILLZONE"
        and level.get("status") == "IN SESSION"
        and distance <= KEY_LEVEL_GUARD_POINTS
    )


def select_level_target(direction, entry_price, setup):
    """Next SIGNIFICANT key level in the direction of the trade
    (Andy 2026-12-04).

    Returns (distance, price, name) of the nearest significant
    level beyond entry, or None when no significant level lies
    in the trade's direction. Candidates are all reused from the
    setup result — nothing is computed here:
      - line levels from setup["trading_key_levels"], significant
        kinds only: killzone session extremes, previous day/week
        highs/lows, double patterns, session and 1H/4H swing
        highs/lows. Pivots and POC/VAH/VAL are waypoints, not
        destinations, and are excluded.
      - supply/demand zones: a LONG targets the nearest SUPPLY
        zone (near edge = zone low); a SHORT the nearest DEMAND
        zone (near edge = zone high)
    FVGs are resistance areas only (Andy 2026-12-04) — never a
    destination to aim at, so they are not targets in either
    direction. They keep their existing roles elsewhere
    (rejection strength confirmation etc.).
    A level must sit at least TARGET_MIN_DISTANCE_POINTS from
    entry to be a target. The near edge is the target: it is the
    first price where the level starts to matter, and the trade
    is done when price reaches it — it does not need to run
    through the whole zone.
    """

    candidates = []

    def _add(distance, price, name):

        if distance is None or price is None:
            return

        # Minimum target distance: a level closer than this is
        # noise, not a destination.
        if distance < TARGET_MIN_DISTANCE_POINTS:
            return

        candidates.append((distance, price, name))

    if direction == "LONG":

        for lvl in setup.get("trading_key_levels") or []:

            price = safe_float(lvl.get("price"))

            if price is None:
                continue

            # Significant levels only: pivots and POC/VAH/VAL
            # are waypoints, not destinations.
            if lvl.get("kind") in ("PIVOT", "VOLUME PROFILE"):
                continue

            if price > entry_price:

                if _is_live_session_extreme(lvl, price - entry_price):
                    continue

                _add(
                    price - entry_price,
                    price,
                    str(lvl.get("name", "Key level")),
                )

        for zone in setup.get("supply_demand_zones") or []:

            if zone.get("type") != "SUPPLY":
                continue

            edge = safe_float(zone.get("low"))

            if edge is not None and edge > entry_price:
                _add(
                    edge - entry_price,
                    edge,
                    f"{zone.get('timeframe', '')} Supply zone",
                )

        # No FVG targets: FVGs are resistance areas only, never
        # a destination to aim at (Andy 2026-12-04).

    elif direction == "SHORT":

        for lvl in setup.get("trading_key_levels") or []:

            price = safe_float(lvl.get("price"))

            if price is None:
                continue

            # Significant levels only: pivots and POC/VAH/VAL
            # are waypoints, not destinations.
            if lvl.get("kind") in ("PIVOT", "VOLUME PROFILE"):
                continue

            if price < entry_price:

                if _is_live_session_extreme(lvl, entry_price - price):
                    continue

                _add(
                    entry_price - price,
                    price,
                    str(lvl.get("name", "Key level")),
                )

        for zone in setup.get("supply_demand_zones") or []:

            if zone.get("type") != "DEMAND":
                continue

            edge = safe_float(zone.get("high"))

            if edge is not None and edge < entry_price:
                _add(
                    entry_price - edge,
                    edge,
                    f"{zone.get('timeframe', '')} Demand zone",
                )

        # No FVG targets: FVGs are resistance areas only, never
        # a destination to aim at (Andy 2026-12-04).

    if not candidates:
        return None

    candidates.sort(key=lambda candidate: candidate[0])

    return candidates[0]


def level_target_or_fallback(direction, entry_price, risk_distance, setup):
    """Target for a validated entry: next key level, else 3R.

    Returns (target_price, target_source, is_fallback). The
    fallback fires when there is no key level in the trade's
    direction, or the nearest one is farther than
    TARGET_FALLBACK_MAX_POINTS. No minimum-R gate is applied
    here (Andy 2026-12-04): a late entry honestly produces a
    poor level-based R, and that is reported, not hidden.
    """

    found = select_level_target(direction, entry_price, setup)

    if found is not None and found[0] <= TARGET_FALLBACK_MAX_POINTS:

        distance, price, name = found

        return price, name, False

    if direction == "LONG":

        target = entry_price + (risk_distance * RISK_REWARD)

    else:

        target = entry_price - (risk_distance * RISK_REWARD)

    return (
        target,
        (
            "3R fallback — no significant level within "
            f"{TARGET_FALLBACK_MAX_POINTS} pts"
        ),
        True,
    )


def validate_blend_entry(
    direction,
    entry_price,
    sweep_extreme,
    target_price,
    atr_15m,
    atr_1h,
    spread=0.0,
    min_stop_buffer=10.0,
    min_r=1.5,
    stop_buffer_atr_15m=0.10,
    stop_buffer_spread_multiple=2.0,
    min_stop_width_atr_15m=0.25,
    max_stop_width_atr_1h=1.0,
):
    """Validate one blended-strategy entry (design 12 Dec 2026).

    One stop anchor only: beyond the sweep extreme plus
    max(0.10 x ATR(15M), 2 x spread, tower minimum).  A stop closer
    than 0.25 x ATR(15M) is widened to that width; a stop wider
    than 1.0 x ATR(1H) rejects the setup instead of being tightened.
    The target is the near edge of the nearest opposing magnet and
    must offer at least ``min_r`` — there is deliberately no
    mechanical fallback and no skipping to a farther magnet.
    """
    direction = str(direction or "").upper()
    entry = safe_float(entry_price)
    extreme = safe_float(sweep_extreme)
    target = safe_float(target_price)
    atr_15m = safe_float(atr_15m)
    atr_1h = safe_float(atr_1h)
    spread = safe_float(spread) or 0.0

    result = {
        "valid": False,
        "validation_status": "ENTRY_REJECTED",
        "direction": direction,
        "entry_price": entry,
        "stop_price": None,
        "target_price": target,
        "risk_distance": None,
        "reward_distance": None,
        "risk_reward": None,
        "stop_buffer": None,
        "reason": "",
    }
    if direction not in ("LONG", "SHORT"):
        result["reason"] = "Blend entry has no LONG/SHORT direction."
        return result
    if None in (entry, extreme, target):
        result["reason"] = "Blend entry is missing entry, sweep extreme or target magnet."
        return result
    if not atr_15m or atr_15m <= 0 or not atr_1h or atr_1h <= 0:
        result["reason"] = "Blend entry needs ATR(15M) and ATR(1H) for stop sizing."
        return result
    if direction == "LONG" and not (extreme < entry < target):
        result["reason"] = "Long blend levels are not ordered sweep < entry < target."
        return result
    if direction == "SHORT" and not (target < entry < extreme):
        result["reason"] = "Short blend levels are not ordered target < entry < sweep."
        return result

    buffer = max(
        stop_buffer_atr_15m * atr_15m,
        stop_buffer_spread_multiple * max(0.0, spread),
        float(min_stop_buffer or 0.0),
    )
    if direction == "LONG":
        stop = extreme - buffer
        min_width = min_stop_width_atr_15m * atr_15m
        if entry - stop < min_width:
            stop = entry - min_width
        risk = entry - stop
        reward = target - entry
    else:
        stop = extreme + buffer
        min_width = min_stop_width_atr_15m * atr_15m
        if stop - entry < min_width:
            stop = entry + min_width
        risk = stop - entry
        reward = entry - target

    result.update(
        {
            "stop_price": stop,
            "risk_distance": risk,
            "reward_distance": reward,
            "risk_reward": (reward / risk if risk > 0 else None),
            "stop_buffer": buffer,
        }
    )
    max_width = max_stop_width_atr_1h * atr_1h
    if risk > max_width:
        result["reason"] = (
            f"Stop width {risk:.2f} exceeds the {max_width:.2f} cap "
            "(1.0 x ATR(1H)) — setup skipped, stop not tightened."
        )
        return result
    if result["risk_reward"] is None or result["risk_reward"] < min_r:
        result["reason"] = (
            f"Nearest magnet offers {result['risk_reward']:.2f}R, below the "
            f"{min_r:.2f}R floor — no trade and no skipping to a farther magnet."
            if result["risk_reward"] is not None
            else "Nearest magnet offers no measurable reward."
        )
        return result

    result["valid"] = True
    result["validation_status"] = "ENTRY_VALIDATED"
    result["reason"] = (
        f"Blend entry validated: stop beyond sweep extreme, target at nearest "
        f"magnet, {result['risk_reward']:.2f}R."
    )
    return result


# ============================================================
# ENTRY VALIDATION
# ============================================================

def validate_entry(snapshot):
    """
    Validate the current setup and construct a simulated trade plan.

    Entry paths:

    1. LIQUIDITY_SWEEP
       - Entry after confirmed sweep/reaction.
       - Stop uses the sweep extreme and relevant HTF structure.

    2. FVG_RETEST
       - Entry at confirmed FVG retest rejection close.
       - Stop uses FVG structural invalidation and HTF structure.

    3. ZONE_DISPLACEMENT
       - Entry after displacement from the active zone.
       - Stop uses active zone structural invalidation.

    4. ZONE_CONFIRMATION
       - Entry after confirmation from the active zone.
       - Stop uses active zone structural invalidation.

    5. REJECTION_SHORT / REJECTION_LONG (Andy 2026-12-04)
       - Entry after a sweep of a known level and a close back
         on a displacement candle, with an FVG in the trade's
         direction. Allowed even while 4H/1H are aligned the
         other way.
       - Stop uses the sweep extreme above/below the level.

    6. BREAK_RETEST_LONG / BREAK_RETEST_SHORT (Andy 2026-12-04)
       - Entry after price breaks past a held level, retests it
         and holds it, on a displacement candle with an FVG in
         the break direction. Trades WITH the daily bias.
       - Stop uses the retested level.

    FVG retest remains OPTIONAL.
    """

    setup = build_setup(snapshot)

    # --------------------------------------------------------
    # Basic setup information
    # --------------------------------------------------------

    market = setup.get("market")
    current_price = safe_float(setup.get("current_price"))

    direction = setup.get("direction")
    setup_type = setup.get("setup_type")
    setup_quality = setup.get("setup_quality")
    setup_status = setup.get("status")

    sweep = setup.get("liquidity_sweep")
    displacement = setup.get("displacement")
    fvg = setup.get("fvg")
    fvg_retest = setup.get("fvg_retest")
    active_zone = setup.get("active_zone")
    rejection = setup.get("rejection")
    break_retest = setup.get("break_retest")

    # --------------------------------------------------------
    # Base result
    # --------------------------------------------------------

    result = {
        "market": market,
        "current_price": current_price,
        "direction": direction,
        "setup_type": setup_type,
        "setup_quality": setup_quality,
        "setup_status": setup_status,

        "entry_price": None,
        "stop_price": None,
        "target_price": None,
        "target_source": None,
        "target_fallback_3r": False,

        "risk_distance": None,
        "risk_reward": None,

        "validation_status": "NOT_VALIDATED",
        "reason": "",

        # V3 additions
        "entry_reference": None,
        "stop_reference": None,
        "stop_candidates": [],
        "structural_stop_price": None,
        "structural_stop_source": None,
    }

    # ========================================================
    # BASIC VALIDATION
    # ========================================================

    if direction not in ("LONG", "SHORT"):
        result["reason"] = "No aligned trade direction was produced by the setup engine."
        return result

    if current_price is None:
        result["reason"] = "Current market price is unavailable."
        return result

    if setup_status == "WAITING_FOR_ZONE":
        result["reason"] = "Price is not interacting with a valid higher-timeframe zone."
        return result

    if setup_status == "INSUFFICIENT_CONFIRMATION":
        result["reason"] = "The setup does not have enough confirmation."
        return result

    if setup_status != "POTENTIAL_LONG_ENTRY" and setup_status != "POTENTIAL_SHORT_ENTRY":
        result["reason"] = "Setup is not currently in an entry-ready state."
        return result

    # ========================================================
    # LONG SETUP
    # ========================================================

    if direction == "LONG":

        entry_price = current_price
        entry_reference = "Current market price after confirmation"

        stop_candidates = []

        # ----------------------------------------------------
        # Liquidity sweep structural level
        # ----------------------------------------------------

        if isinstance(sweep, dict):

            sweep_price = sweep.get("sweep_price")

            add_candidate(
                stop_candidates,
                "Liquidity sweep low",
                sweep_price
            )

        # ----------------------------------------------------
        # FVG structural level
        # ----------------------------------------------------

        if isinstance(fvg, dict):

            fvg_lower = fvg.get("lower_bound")

            add_candidate(
                stop_candidates,
                "Bullish FVG lower boundary",
                fvg_lower
            )

        # ----------------------------------------------------
        # FVG retest structural level
        # ----------------------------------------------------

        if isinstance(fvg_retest, dict):

            retest_fvg_lower = fvg_retest.get("fvg_lower")

            add_candidate(
                stop_candidates,
                "Bullish FVG retest lower boundary",
                retest_fvg_lower
            )

        # ----------------------------------------------------
        # Active HTF zone structural level
        # ----------------------------------------------------

        if isinstance(active_zone, dict):

            zone = active_zone.get("zone")

            if isinstance(zone, dict):

                zone_low = zone.get("low")

                add_candidate(
                    stop_candidates,
                    f"Active {active_zone.get('timeframe', 'HTF')} demand low",
                    zone_low
                )

        # ----------------------------------------------------
        # Rejection sweep structural level (Andy 2026-12-04)
        # ----------------------------------------------------
        # For a rejection long, the sweep low below the rejected
        # level is the invalidation: if price takes it out, the
        # rejection failed.

        if isinstance(rejection, dict):

            add_candidate(
                stop_candidates,
                "Rejection sweep low",
                rejection.get("sweep_extreme")
            )

        # ----------------------------------------------------
        # Break-and-retest structural level (Andy 2026-12-04)
        # ----------------------------------------------------
        # For a break-retest long, the retested level is the
        # invalidation: if price closes back below it, the
        # retest failed.

        if isinstance(break_retest, dict):

            add_candidate(
                stop_candidates,
                "Break-retest level",
                break_retest.get("level_price")
            )

        # ----------------------------------------------------
        # Select conservative structural stop
        # ----------------------------------------------------

        selected_stop = select_long_stop(
            entry_price,
            stop_candidates
        )

        result["entry_price"] = entry_price
        result["entry_reference"] = entry_reference
        result["stop_candidates"] = stop_candidates

        if selected_stop is None:

            result["reason"] = (
                "No valid structural stop could be placed below "
                "the simulated long entry."
            )

            return result

        stop_price = selected_stop["price"]

        result["stop_price"] = stop_price
        result["structural_stop_price"] = stop_price
        result["structural_stop_source"] = selected_stop["name"]
        result["stop_reference"] = selected_stop["name"]

        risk_distance = entry_price - stop_price

        if risk_distance <= 0:

            result["reason"] = (
                "Long trade has invalid risk distance. "
                "Stop must be below entry."
            )

            return result

        target_price, target_source, target_is_fallback = (
            level_target_or_fallback(
                "LONG",
                entry_price,
                risk_distance,
                setup,
            )
        )

        reward_distance = abs(target_price - entry_price)

        result["risk_distance"] = risk_distance
        result["risk_reward"] = round(reward_distance / risk_distance, 2)
        result["target_price"] = target_price
        result["target_source"] = target_source
        result["target_fallback_3r"] = target_is_fallback

        result["validation_status"] = "ENTRY_VALIDATED"

        if setup_type == "FVG_RETEST":
            result["reason"] = (
                "Bullish FVG retest confirmed. "
                "Entry validated using structural invalidation."
            )

        elif setup_type == "LIQUIDITY_SWEEP":
            result["reason"] = (
                "Bullish liquidity sweep and reaction confirmed. "
                "Entry validated using the most conservative "
                "available structural stop."
            )

        elif setup_type == "ZONE_DISPLACEMENT":
            result["reason"] = (
                "Bullish zone displacement confirmed. "
                "Entry validated using structural zone invalidation."
            )

        elif setup_type == "REJECTION_LONG":
            result["reason"] = (
                "Bullish rejection of a key low confirmed. "
                "Entry validated using the rejection sweep low "
                "as structural invalidation."
            )

        elif setup_type == "BREAK_RETEST_LONG":
            result["reason"] = (
                "Bullish break-and-retest of a key level "
                "confirmed. Entry validated using the retested "
                "level as structural invalidation."
            )

        else:
            result["reason"] = (
                "Bullish zone confirmation validated using "
                "structural invalidation."
            )

        return result

    # ========================================================
    # SHORT SETUP
    # ========================================================

    if direction == "SHORT":

        entry_price = current_price
        entry_reference = "Current market price after confirmation"

        stop_candidates = []

        # ----------------------------------------------------
        # Liquidity sweep structural level
        # ----------------------------------------------------

        if isinstance(sweep, dict):

            sweep_price = sweep.get("sweep_price")

            add_candidate(
                stop_candidates,
                "Liquidity sweep high",
                sweep_price
            )

        # ----------------------------------------------------
        # FVG structural level
        # ----------------------------------------------------

        if isinstance(fvg, dict):

            fvg_upper = fvg.get("upper_bound")

            add_candidate(
                stop_candidates,
                "Bearish FVG upper boundary",
                fvg_upper
            )

        # ----------------------------------------------------
        # FVG retest structural level
        # ----------------------------------------------------

        if isinstance(fvg_retest, dict):

            retest_fvg_upper = fvg_retest.get("fvg_upper")

            add_candidate(
                stop_candidates,
                "Bearish FVG retest upper boundary",
                retest_fvg_upper
            )

        # ----------------------------------------------------
        # Active HTF zone structural level
        # ----------------------------------------------------

        if isinstance(active_zone, dict):

            zone = active_zone.get("zone")

            if isinstance(zone, dict):

                zone_high = zone.get("high")

                add_candidate(
                    stop_candidates,
                    f"Active {active_zone.get('timeframe', 'HTF')} supply high",
                    zone_high
                )

        # ----------------------------------------------------
        # Rejection sweep structural level (Andy 2026-12-04)
        # ----------------------------------------------------
        # For a rejection short, the sweep high above the rejected
        # level is the invalidation: if price takes it out, the
        # rejection failed.

        if isinstance(rejection, dict):

            add_candidate(
                stop_candidates,
                "Rejection sweep high",
                rejection.get("sweep_extreme")
            )

        # ----------------------------------------------------
        # Break-and-retest structural level (Andy 2026-12-04)
        # ----------------------------------------------------
        # For a break-retest short, the retested level is the
        # invalidation: if price closes back above it, the
        # retest failed.

        if isinstance(break_retest, dict):

            add_candidate(
                stop_candidates,
                "Break-retest level",
                break_retest.get("level_price")
            )

        # ----------------------------------------------------
        # Select conservative structural stop
        # ----------------------------------------------------

        selected_stop = select_short_stop(
            entry_price,
            stop_candidates
        )

        result["entry_price"] = entry_price
        result["entry_reference"] = entry_reference
        result["stop_candidates"] = stop_candidates

        if selected_stop is None:

            result["reason"] = (
                "No valid structural stop could be placed above "
                "the simulated short entry."
            )

            return result

        stop_price = selected_stop["price"]

        result["stop_price"] = stop_price
        result["structural_stop_price"] = stop_price
        result["structural_stop_source"] = selected_stop["name"]
        result["stop_reference"] = selected_stop["name"]

        risk_distance = stop_price - entry_price

        if risk_distance <= 0:

            result["reason"] = (
                "Short trade has invalid risk distance. "
                "Stop must be above entry."
            )

            return result

        target_price, target_source, target_is_fallback = (
            level_target_or_fallback(
                "SHORT",
                entry_price,
                risk_distance,
                setup,
            )
        )

        reward_distance = abs(target_price - entry_price)

        result["risk_distance"] = risk_distance
        result["risk_reward"] = round(reward_distance / risk_distance, 2)
        result["target_price"] = target_price
        result["target_source"] = target_source
        result["target_fallback_3r"] = target_is_fallback

        result["validation_status"] = "ENTRY_VALIDATED"

        if setup_type == "FVG_RETEST":
            result["reason"] = (
                "Bearish FVG retest confirmed. "
                "Entry validated using structural invalidation."
            )

        elif setup_type == "LIQUIDITY_SWEEP":
            result["reason"] = (
                "Bearish liquidity sweep and reaction confirmed. "
                "Entry validated using the most conservative "
                "available structural stop."
            )

        elif setup_type == "ZONE_DISPLACEMENT":
            result["reason"] = (
                "Bearish zone displacement confirmed. "
                "Entry validated using structural zone invalidation."
            )

        elif setup_type == "REJECTION_SHORT":
            result["reason"] = (
                "Bearish rejection of a key high confirmed. "
                "Entry validated using the rejection sweep high "
                "as structural invalidation."
            )

        elif setup_type == "BREAK_RETEST_SHORT":
            result["reason"] = (
                "Bearish break-and-retest of a key level "
                "confirmed. Entry validated using the retested "
                "level as structural invalidation."
            )

        else:
            result["reason"] = (
                "Bearish zone confirmation validated using "
                "structural invalidation."
            )

        return result


# ============================================================
# REPORT
# ============================================================

def print_entry_validation(result):
    """Print a readable entry validation report."""

    print("\n" + "=" * 60)
    print("AI TRADING CITY - ENTRY VALIDATOR V3")
    print("=" * 60)

    print(f"Market: {result.get('market')}")
    print(f"Current Price: {result.get('current_price')}")

    print(f"Direction: {result.get('direction')}")
    print(f"Setup Type: {result.get('setup_type')}")
    print(f"Setup Quality: {result.get('setup_quality')}")
    print(f"Setup Status: {result.get('setup_status')}")

    print("-" * 60)

    print(f"Entry: {result.get('entry_price')}")
    print(f"Entry Reference: {result.get('entry_reference')}")

    print("\nSTOP CANDIDATES:")

    candidates = result.get("stop_candidates", [])

    if candidates:

        for candidate in candidates:

            print(
                f"  {candidate['name']}: "
                f"{candidate['price']}"
            )

    else:
        print("  None")

    print("\nSELECTED STRUCTURAL STOP:")
    print(f"  Price: {result.get('structural_stop_price')}")
    print(f"  Source: {result.get('structural_stop_source')}")

    print("-" * 60)

    print(f"Risk Distance: {result.get('risk_distance')}")
    print(f"Target: {result.get('target_price')}")
    print(f"Target Source: {result.get('target_source')}")
    print(f"Risk / Reward: 1:{result.get('risk_reward')}")

    print("-" * 60)

    print(
        f"Validation: "
        f"{result.get('validation_status')}"
    )

    print(f"Reason: {result.get('reason')}")

    print("=" * 60)


# ============================================================
# STANDALONE TEST
# ============================================================

if __name__ == "__main__":

    snapshot = get_market_snapshot()

    result = validate_entry(snapshot)

    print_entry_validation(result)