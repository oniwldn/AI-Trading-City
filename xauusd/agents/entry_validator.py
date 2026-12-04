"""
AI Trading City
Entry Validator V3

Purpose:
- Validate whether the setup is actually ready for entry.
- Select a deterministic entry price.
- Build structural stop candidates.
- Select a conservative structural stop.
- Calculate 3R target.
- Provide a clear trade plan for the risk engine.

IMPORTANT:
- Simulation only.
- No broker orders.
- No live trading.
"""

from data.market_data import get_market_snapshot
from agents.setup_engine import build_setup


# ============================================================
# CONFIGURATION
# ============================================================

RISK_REWARD = 3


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

        target_price = entry_price + (
            risk_distance * RISK_REWARD
        )

        result["risk_distance"] = risk_distance
        result["risk_reward"] = f"1:{RISK_REWARD}"
        result["target_price"] = target_price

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

        target_price = entry_price - (
            risk_distance * RISK_REWARD
        )

        result["risk_distance"] = risk_distance
        result["risk_reward"] = f"1:{RISK_REWARD}"
        result["target_price"] = target_price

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
    print(f"Risk / Reward: {result.get('risk_reward')}")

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