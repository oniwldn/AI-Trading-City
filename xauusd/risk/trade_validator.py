# NQ AI Trading System
# Trade Validator V3
#
# Connects entry information to the existing risk engine
# and the XAU/USD price-unit position-sizing model (see position_sizer).
#
# Simulation only.
# Does NOT place trades.

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RISK_FOLDER = PROJECT_ROOT / "risk"

sys.path.insert(0, str(RISK_FOLDER))

from risk_manager import calculate_risk
from position_sizer import (
    calculate_position_size,
    calculate_target,
    validate_position_size,
    BROKER_SPEC
)


# --------------------------------------------------
# TRADE VALIDATION
# --------------------------------------------------

def validate_trade(
    account_balance,
    risk_percent,
    entry_price,
    stop_price,
    risk_reward=3
):

    # Basic checks
    if account_balance <= 0:
        return {
            "valid": False,
            "reason": "Invalid account balance."
        }

    if risk_percent <= 0:
        return {
            "valid": False,
            "reason": "Risk percentage must be greater than zero."
        }

    if entry_price <= 0 or stop_price <= 0:
        return {
            "valid": False,
            "reason": "Entry and stop must be positive."
        }

    if entry_price > stop_price:
        direction = "LONG"

    elif entry_price < stop_price:
        direction = "SHORT"

    else:
        return {
            "valid": False,
            "reason": "Entry and stop cannot be identical."
        }


    # --------------------------------------------------
    # RISK
    # --------------------------------------------------

    risk_amount = calculate_risk(
        account_balance,
        risk_percent
    )


    # --------------------------------------------------
    # POSITION SIZE
    # --------------------------------------------------

    position_size = calculate_position_size(
        account_balance,
        risk_percent,
        entry_price,
        stop_price,
        BROKER_SPEC
    )


    # Round to broker volume step
    volume_step = BROKER_SPEC["volume_step"]

    position_size = (
        int(position_size / volume_step)
        * volume_step
    )


    # Validate broker limits
    try:

        validate_position_size(
            position_size,
            BROKER_SPEC
        )

    except ValueError as error:

        return {
            "valid": False,
            "reason": str(error),
            "direction": direction,
            "risk_amount": risk_amount,
            "position_size": position_size
        }


    # --------------------------------------------------
    # STOP DISTANCE
    # --------------------------------------------------

    stop_distance = abs(
        entry_price - stop_price
    )


    # --------------------------------------------------
    # ACTUAL RISK
    # --------------------------------------------------

    value_per_point = BROKER_SPEC["contract_size"]

    actual_risk = (
        position_size
        * stop_distance
        * value_per_point
    )


    # --------------------------------------------------
    # RISK CHECK
    # --------------------------------------------------

    if actual_risk > risk_amount:

        return {
            "valid": False,
            "reason": "Calculated position size exceeds maximum risk.",
            "direction": direction,
            "risk_amount": risk_amount,
            "actual_risk": actual_risk,
            "position_size": position_size,
            "stop_distance": stop_distance
        }


    # --------------------------------------------------
    # TARGET
    # --------------------------------------------------

    target_price = calculate_target(
        entry_price,
        stop_price,
        direction,
        risk_reward
    )


    # --------------------------------------------------
    # PASSED
    # --------------------------------------------------

    return {
        "valid": True,
        "reason": "Trade passed risk validation.",
        "direction": direction,
        "risk_amount": risk_amount,
        "actual_risk": actual_risk,
        "position_size": position_size,
        "stop_distance": stop_distance,
        "target_price": target_price
    }


# --------------------------------------------------
# TEST
# --------------------------------------------------

if __name__ == "__main__":

    print("==========================================")
    print("          TRADE VALIDATOR V3")
    print("==========================================")


    account_balance = 100000

    risk_percent = 1

    entry_price = 25000

    stop_price = 24950

    risk_reward = 3


    result = validate_trade(
        account_balance,
        risk_percent,
        entry_price,
        stop_price,
        risk_reward
    )


    print()

    print(f"Direction: {result.get('direction', 'N/A')}")

    print(
        f"Risk allowed: "
        f"${result.get('risk_amount', 0):,.2f}"
    )

    print(
        f"Actual risk: "
        f"${result.get('actual_risk', 0):,.2f}"
    )

    print(
        f"Stop distance: "
        f"{result.get('stop_distance', 0)} points"
    )

    print(
        f"Position size: "
        f"{result.get('position_size', 0):.2f} lots"
    )

    print(
        f"Target: "
        f"{result.get('target_price', 0)}"
    )

    print()

    print(
        f"VALIDATION: "
        f"{'PASSED' if result['valid'] else 'REJECTED'}"
    )

    print(
        f"Reason: "
        f"{result['reason']}"
    )

    print("==========================================")