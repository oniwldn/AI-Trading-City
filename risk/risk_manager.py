# NQ AI Trading System
# Risk Manager V2
#
# Calculates maximum risk and potential profit.
#
# Simulation only.


# ============================================================
# RISK CALCULATOR
# ============================================================

def calculate_risk(account_balance, risk_percent):
    """
    Calculate the maximum dollar amount allowed to be risked.
    """

    risk_amount = account_balance * (risk_percent / 100)

    return risk_amount


# ============================================================
# TARGET CALCULATOR
# ============================================================

def calculate_target(risk_amount, risk_reward):
    """
    Calculate the potential profit at the chosen
    risk/reward ratio.
    """

    target_profit = risk_amount * risk_reward

    return target_profit


# ============================================================
# TEST
# ============================================================

if __name__ == "__main__":

    account_balance = 100000
    risk_percent = 1
    risk_reward = 3

    risk = calculate_risk(
        account_balance,
        risk_percent
    )

    target = calculate_target(
        risk,
        risk_reward
    )

    print("=== NQ RISK MANAGER ===")
    print(
        f"Account balance: "
        f"${account_balance:,.2f}"
    )

    print(
        f"Risk percentage: "
        f"{risk_percent}%"
    )

    print(
        f"Maximum risk: "
        f"${risk:,.2f}"
    )

    print(
        f"Risk/Reward: "
        f"1:{risk_reward}"
    )

    print(
        f"Potential target: "
        f"${target:,.2f}"
    )