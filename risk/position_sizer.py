# NQ AI Trading System
# Position Sizer V4
#
# Simulation only.
# Does NOT place trades.
#
# NQ1! demo specification (retargeted from QQQ 2026-12-03):
# 1 unit = $1 per point move in NQ1! (CFD-style price units).
# Minimum volume: 0.01 units. Maximum volume: 500 units.
# Volume step: 0.01 units. At ~24,800, 1% risk ($1,000) on a
# 50-point stop needs ~20 units, well inside the cap.
#
# NOTE: these are DEMO price units, not futures contracts
# (1 NQ contract = $20/point). Real execution route is a
# Stage 2 decision. R outcomes in the demo log are unaffected
# by position size.
#
# Broker specification is currently a simulation assumption.
# Verify against the live execution route before any live trading.


# ============================================================
# BROKER SPECIFICATION
# ============================================================

BROKER_SPEC = {
    "contract_size": 1.00,
    "min_volume": 0.01,
    "max_volume": 500.00,
    "volume_step": 0.01
}


# ============================================================
# RISK CALCULATIONS
# ============================================================

def calculate_risk_amount(account_balance, risk_percent):

    return account_balance * (risk_percent / 100)


def calculate_stop_distance(entry, stop):

    return abs(entry - stop)


def calculate_value_per_point(spec):

    return spec["contract_size"]


# ============================================================
# POSITION SIZE
# ============================================================

def calculate_position_size(
    account_balance,
    risk_percent,
    entry,
    stop,
    spec
):

    risk_amount = calculate_risk_amount(
        account_balance,
        risk_percent
    )

    stop_distance = calculate_stop_distance(
        entry,
        stop
    )

    if stop_distance <= 0:

        raise ValueError(
            "Stop distance must be greater than zero."
        )

    value_per_point = calculate_value_per_point(
        spec
    )

    position_size = (
        risk_amount
        / (stop_distance * value_per_point)
    )

    return position_size


# ============================================================
# VOLUME ROUNDING
# ============================================================

def round_to_volume_step(volume, step):

    return int(volume / step) * step


# ============================================================
# TARGET CALCULATION
# ============================================================

def calculate_target(
    entry,
    stop,
    direction,
    risk_reward
):

    stop_distance = calculate_stop_distance(
        entry,
        stop
    )

    if direction == "LONG":

        return entry + (
            stop_distance * risk_reward
        )

    elif direction == "SHORT":

        return entry - (
            stop_distance * risk_reward
        )

    else:

        raise ValueError(
            "Direction must be LONG or SHORT."
        )


# ============================================================
# POSITION VALIDATION
# ============================================================

def validate_position_size(
    position_size,
    spec
):

    if position_size < spec["min_volume"]:

        raise ValueError(
            "Calculated position size is below "
            "the broker minimum volume."
        )

    if position_size > spec["max_volume"]:

        raise ValueError(
            "Calculated position size exceeds "
            "the broker maximum volume."
        )

    return True


# ============================================================
# TEST
# ============================================================

if __name__ == "__main__":

    account_balance = 100000
    risk_percent = 1

    entry = 25000
    stop = 24950

    direction = "LONG"
    risk_reward = 3

    risk_amount = calculate_risk_amount(
        account_balance,
        risk_percent
    )

    stop_distance = calculate_stop_distance(
        entry,
        stop
    )

    value_per_point = calculate_value_per_point(
        BROKER_SPEC
    )

    raw_position_size = calculate_position_size(
        account_balance,
        risk_percent,
        entry,
        stop,
        BROKER_SPEC
    )

    position_size = round_to_volume_step(
        raw_position_size,
        BROKER_SPEC["volume_step"]
    )

    validate_position_size(
        position_size,
        BROKER_SPEC
    )

    target = calculate_target(
        entry,
        stop,
        direction,
        risk_reward
    )

    print("=== NQ1! POSITION SIZER V4 ===")

    print()
    print("=== ACCOUNT & RISK ===")

    print(
        f"Account Balance: "
        f"${account_balance:,.2f}"
    )

    print(
        f"Risk Percentage: "
        f"{risk_percent}%"
    )

    print(
        f"Maximum Risk: "
        f"${risk_amount:,.2f}"
    )

    print()
    print("=== TRADE ===")

    print(f"Direction: {direction}")
    print(f"Entry: {entry}")
    print(f"Stop: {stop}")

    print(
        f"Stop Distance: "
        f"{stop_distance} points"
    )

    print()
    print("=== BROKER SPEC ===")

    print(
        f"Contract Size: "
        f"{BROKER_SPEC['contract_size']}"
    )

    print(
        f"Value Per Point: "
        f"${value_per_point:.2f} "
        f"per point / lot"
    )

    print(
        f"Minimum Volume: "
        f"{BROKER_SPEC['min_volume']}"
    )

    print(
        f"Maximum Volume: "
        f"{BROKER_SPEC['max_volume']}"
    )

    print(
        f"Volume Step: "
        f"{BROKER_SPEC['volume_step']}"
    )

    print()
    print("=== POSITION SIZE ===")

    print(
        f"Raw Position Size: "
        f"{raw_position_size:.4f} lots"
    )

    print(
        f"Final Position Size: "
        f"{position_size:.2f} lots"
    )

    print()
    print("=== TARGET ===")

    print(
        f"Risk/Reward: "
        f"1:{risk_reward}"
    )

    print(
        f"Target: "
        f"{target}"
    )

    print()
    print("Position size validation: PASSED")