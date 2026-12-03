# NQ AI Trading System
# Trade Engine V1
#
# Simulation only.
# Does NOT place real MT5 trades.


# --------------------------------------------------
# IMPORT SYSTEM
# --------------------------------------------------

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RISK_FOLDER = PROJECT_ROOT / "risk"

sys.path.insert(0, str(RISK_FOLDER))


# --------------------------------------------------
# IMPORT OUR TRADING MODULES
# --------------------------------------------------

from risk_manager import calculate_risk

from position_sizer import (
    calculate_stop_distance,
    calculate_value_per_point,
    calculate_position_size,
    round_to_volume_step,
    validate_position_size,
    BROKER_SPEC
)


# --------------------------------------------------
# TRADE ENGINE
# --------------------------------------------------

def build_trade(
    account_balance,
    risk_percent,
    entry,
    stop,
    direction,
    risk_reward
):

    # Calculate maximum dollar risk

    risk_amount = calculate_risk(
        account_balance,
        risk_percent
    )


    # Calculate stop distance

    stop_distance = calculate_stop_distance(
        entry,
        stop
    )


    if stop_distance <= 0:
        raise ValueError(
            "Stop distance must be greater than zero."
        )


    # Calculate XAU/USD value per point

    value_per_point = calculate_value_per_point(
        BROKER_SPEC
    )


    # Calculate position size

    raw_position_size = calculate_position_size(
        account_balance,
        risk_percent,
        entry,
        stop,
        BROKER_SPEC
    )


    # Round to broker volume step

    position_size = round_to_volume_step(
        raw_position_size,
        BROKER_SPEC["volume_step"]
    )


    # Validate broker limits

    validate_position_size(
        position_size,
        BROKER_SPEC
    )


    # Calculate target

    if direction == "LONG":

        target = entry + (
            stop_distance * risk_reward
        )

    elif direction == "SHORT":

        target = entry - (
            stop_distance * risk_reward
        )

    else:

        raise ValueError(
            "Direction must be LONG or SHORT."
        )


    # Calculate breakeven

    if direction == "LONG":

        breakeven_price = entry + stop_distance

    else:

        breakeven_price = entry - stop_distance


    # Calculate trailing activation

    trailing_activation_r = 1.5

    if direction == "LONG":

        trailing_activation_price = (
            entry
            + (
                stop_distance
                * trailing_activation_r
            )
        )

    else:

        trailing_activation_price = (
            entry
            - (
                stop_distance
                * trailing_activation_r
            )
        )


    # Return complete trade

    return {
        "direction": direction,
        "entry": entry,
        "stop": stop,
        "target": target,
        "risk_amount": risk_amount,
        "risk_percent": risk_percent,
        "stop_distance": stop_distance,
        "value_per_point": value_per_point,
        "position_size": position_size,
        "breakeven_price": breakeven_price,
        "trailing_activation_price":
            trailing_activation_price
    }


# --------------------------------------------------
# TEST TRADE
# --------------------------------------------------

account_balance = 100000

risk_percent = 1

entry = 25000

stop = 24950

direction = "LONG"

risk_reward = 3


trade = build_trade(
    account_balance,
    risk_percent,
    entry,
    stop,
    direction,
    risk_reward
)


# --------------------------------------------------
# OUTPUT
# --------------------------------------------------

print("==========================================")
print("       NQ TRADE ENGINE V1")
print("==========================================")

print()

print("=== TRADE ===")

print(
    f"Direction: "
    f"{trade['direction']}"
)

print(
    f"Entry: "
    f"{trade['entry']}"
)

print(
    f"Stop: "
    f"{trade['stop']}"
)

print(
    f"Target: "
    f"{trade['target']}"
)

print()

print("=== RISK ===")

print(
    f"Risk Percentage: "
    f"{trade['risk_percent']}%"
)

print(
    f"Maximum Risk: "
    f"${trade['risk_amount']:,.2f}"
)

print(
    f"Stop Distance: "
    f"{trade['stop_distance']} points"
)

print()

print("=== POSITION ===")

print(
    f"Value Per Point: "
    f"${trade['value_per_point']:.2f}"
)

print(
    f"Position Size: "
    f"{trade['position_size']:.2f} lots"
)

print()

print("=== TRADE MANAGEMENT ===")

print(
    f"Breakeven Price: "
    f"{trade['breakeven_price']}"
)

print(
    f"Trailing Activation: "
    f"{trade['trailing_activation_price']}"
)

print()

print("==========================================")
print("       TRADE VALIDATION: PASSED")
print("==========================================")