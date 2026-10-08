# NQ AI Trading System
# Entry Validator V2
#
# Determines whether a setup is ready for entry.
#
# Entry paths:
# - Liquidity sweep
# - Zone displacement
# - Zone confirmation
# - Optional FVG retest
#
# Simulation only.
# Does NOT place trades.


import sys
from pathlib import Path


# ============================================================
# PATHS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent
AGENTS_FOLDER = PROJECT_ROOT / "agents"
DATA_FOLDER = PROJECT_ROOT / "data"

sys.path.insert(0, str(AGENTS_FOLDER))
sys.path.insert(0, str(DATA_FOLDER))


# ============================================================
# IMPORTS
# ============================================================

from market_data import get_market_snapshot
from setup_engine import build_setup


# ============================================================
# SETTINGS
# ============================================================

RISK_REWARD = 3


# ============================================================
# ENTRY VALIDATOR
# ============================================================

def validate_entry(snapshot):

    setup = build_setup(snapshot)

    current_price = setup["current_price"]
    direction = setup["direction"]
    status = setup["status"]
    setup_type = setup["setup_type"]

    sweep = setup["liquidity_sweep"]
    displacement = setup["displacement"]
    fvg = setup["fvg"]
    retest = setup["fvg_retest"]

    active_zone = setup["active_zone"]

    entry_price = None
    stop_price = None
    target_price = None

    validation_status = "NOT_READY"
    reason = "Entry conditions not satisfied."

    # ========================================================
    # NO DIRECTION
    # ========================================================

    if direction == "NONE":

        reason = "No aligned trading direction."

    # ========================================================
    # WAITING FOR ZONE
    # ========================================================

    elif status == "WAITING_FOR_ZONE":

        reason = "Price is not currently interacting with a valid HTF zone."

    # ========================================================
    # INSUFFICIENT CONFIRMATION
    # ========================================================

    elif status == "INSUFFICIENT_CONFIRMATION":

        reason = "Price is at the HTF zone, but there is not enough confirmation."

    # ========================================================
    # SETUP NOT READY
    # ========================================================

    elif status != "POTENTIAL_LONG_ENTRY" and status != "POTENTIAL_SHORT_ENTRY":

        reason = "Setup is not ready for entry validation."

    # ========================================================
    # VALID LONG SETUP
    # ========================================================

    elif direction == "LONG":

        entry_price = current_price

        # ----------------------------------------------------
        # OPTIONAL FVG RETEST ENTRY
        #
        # If a valid retest exists, use the rejection close
        # as the entry.
        # ----------------------------------------------------

        if (
            setup_type == "FVG_RETEST"
            and retest is not None
            and retest["rejection"]
        ):

            entry_price = retest["close"]

            stop_price = fvg["lower_bound"]

            reason = (
                "Bullish FVG retest confirmed. "
                "Using retest rejection as entry."
            )

        # ----------------------------------------------------
        # LIQUIDITY SWEEP ENTRY
        #
        # Entry occurs after the sweep/reaction has already
        # confirmed direction.
        #
        # Stop goes below the sweep low.
        # ----------------------------------------------------

        elif (
            setup_type == "LIQUIDITY_SWEEP"
            and sweep is not None
        ):

            entry_price = current_price

            stop_price = sweep["sweep_price"]

            reason = (
                "Bullish liquidity sweep and reaction confirmed. "
                "Using current price as simulated entry."
            )

        # ----------------------------------------------------
        # ZONE DISPLACEMENT ENTRY
        #
        # Strong displacement from the active HTF zone.
        # Stop is placed below the demand zone.
        # ----------------------------------------------------

        elif (
            setup_type == "ZONE_DISPLACEMENT"
            and active_zone is not None
        ):

            entry_price = current_price

            stop_price = active_zone["zone"]["low"]

            reason = (
                "Bullish displacement confirmed from HTF demand. "
                "Using current price as simulated entry."
            )

        # ----------------------------------------------------
        # GENERAL ZONE CONFIRMATION
        # ----------------------------------------------------

        elif active_zone is not None:

            entry_price = current_price

            stop_price = active_zone["zone"]["low"]

            reason = (
                "Bullish zone reaction confirmed. "
                "Using current price as simulated entry."
            )

        else:

            entry_price = None
            stop_price = None

            reason = "No valid bullish entry structure found."

        # ----------------------------------------------------
        # VALIDATE LONG RISK
        # ----------------------------------------------------

        if entry_price is not None and stop_price is not None:

            risk_distance = entry_price - stop_price

            if risk_distance > 0:

                target_price = (
                    entry_price
                    + (risk_distance * RISK_REWARD)
                )

                validation_status = "ENTRY_VALIDATED"

            else:

                validation_status = "NOT_READY"

                reason = (
                    "Invalid long structure: "
                    "stop is not below entry."
                )

    # ========================================================
    # VALID SHORT SETUP
    # ========================================================

    elif direction == "SHORT":

        entry_price = current_price

        # ----------------------------------------------------
        # OPTIONAL FVG RETEST ENTRY
        # ----------------------------------------------------

        if (
            setup_type == "FVG_RETEST"
            and retest is not None
            and retest["rejection"]
        ):

            entry_price = retest["close"]

            stop_price = fvg["upper_bound"]

            reason = (
                "Bearish FVG retest confirmed. "
                "Using retest rejection as entry."
            )

        # ----------------------------------------------------
        # LIQUIDITY SWEEP ENTRY
        # ----------------------------------------------------

        elif (
            setup_type == "LIQUIDITY_SWEEP"
            and sweep is not None
        ):

            entry_price = current_price

            stop_price = sweep["sweep_price"]

            reason = (
                "Bearish liquidity sweep and reaction confirmed. "
                "Using current price as simulated entry."
            )

        # ----------------------------------------------------
        # ZONE DISPLACEMENT ENTRY
        # ----------------------------------------------------

        elif (
            setup_type == "ZONE_DISPLACEMENT"
            and active_zone is not None
        ):

            entry_price = current_price

            stop_price = active_zone["zone"]["high"]

            reason = (
                "Bearish displacement confirmed from HTF supply. "
                "Using current price as simulated entry."
            )

        # ----------------------------------------------------
        # GENERAL ZONE CONFIRMATION
        # ----------------------------------------------------

        elif active_zone is not None:

            entry_price = current_price

            stop_price = active_zone["zone"]["high"]

            reason = (
                "Bearish zone reaction confirmed. "
                "Using current price as simulated entry."
            )

        else:

            entry_price = None
            stop_price = None

            reason = "No valid bearish entry structure found."

        # ----------------------------------------------------
        # VALIDATE SHORT RISK
        # ----------------------------------------------------

        if entry_price is not None and stop_price is not None:

            risk_distance = stop_price - entry_price

            if risk_distance > 0:

                target_price = (
                    entry_price
                    - (risk_distance * RISK_REWARD)
                )

                validation_status = "ENTRY_VALIDATED"

            else:

                validation_status = "NOT_READY"

                reason = (
                    "Invalid short structure: "
                    "stop is not above entry."
                )

    # ========================================================
    # RETURN RESULT
    # ========================================================

    return {

        "market": setup["market"],

        "current_price": current_price,

        "direction": direction,

        "setup_type": setup_type,

        "setup_quality": setup["setup_quality"],

        "setup_status": status,

        "entry_price": entry_price,

        "stop_price": stop_price,

        "target_price": target_price,

        "risk_distance": (
            abs(entry_price - stop_price)
            if entry_price is not None
            and stop_price is not None
            else None
        ),

        "risk_reward": RISK_REWARD,

        "validation_status": validation_status,

        "reason": reason
    }


# ============================================================
# REPORT
# ============================================================

def print_report(result):

    print("==========================================")
    print("          NAS100 ENTRY VALIDATOR V2")
    print("==========================================")

    print(f"Market: {result['market']}")
    print(f"Current Price: {result['current_price']}")

    print("\n=== SETUP ===")

    print(f"Direction: {result['direction']}")
    print(f"Setup Type: {result['setup_type']}")
    print(f"Setup Quality: {result['setup_quality']}")
    print(f"Setup Status: {result['setup_status']}")

    print("\n=== ENTRY ===")

    if result["entry_price"] is not None:

        print(f"Entry: {result['entry_price']}")
        print(f"Stop: {result['stop_price']}")
        print(f"Target: {result['target_price']}")
        print(f"Risk Distance: {result['risk_distance']}")
        print(f"Risk / Reward: 1:{result['risk_reward']}")

    else:

        print("Entry: NOT READY")
        print("Stop: NOT READY")
        print("Target: NOT READY")

    print("\n=== VALIDATION ===")

    print(
        f"Validation: "
        f"{result['validation_status']}"
    )

    print(
        f"Reason: "
        f"{result['reason']}"
    )

    print("==========================================")


# ============================================================
# TEST
# ============================================================

if __name__ == "__main__":

    snapshot = get_market_snapshot()

    result = validate_entry(snapshot)

    print_report(result)