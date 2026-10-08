# NQ AI Trading System
# AI Trading City Command Centre V5
#
# Simulation only.
# Does NOT place trades.

from data.market_data import get_market_snapshot
from agents.setup_engine import build_setup
from agents.entry_validator import validate_entry
from risk.trade_validator import validate_trade


# ============================================================
# SETTINGS
# ============================================================

ACCOUNT_BALANCE = 100000
RISK_PERCENT = 1
RISK_REWARD = 3


# ============================================================
# COMMAND CENTRE
# ============================================================

def run_command_centre():

    snapshot = get_market_snapshot()

    # --------------------------------------------------------
    # SETUP
    # --------------------------------------------------------

    setup = build_setup(snapshot)

    # --------------------------------------------------------
    # ENTRY
    # --------------------------------------------------------

    entry = validate_entry(snapshot)

    # ========================================================
    # HEADER
    # ========================================================

    print("==========================================")
    print("          AI TRADING CITY V5")
    print("==========================================")

    # ========================================================
    # MARKET
    # ========================================================

    print("\n==========================================")
    print("              MARKET STATUS")
    print("==========================================")

    print(f"Market: {setup['market']}")
    print(f"Current Price: {setup['current_price']}")

    # ========================================================
    # STRUCTURE
    # ========================================================

    print("\n=== MARKET STRUCTURE ===")

    print(
        f"4H: {setup['four_hour_bias']} "
        f"({setup['four_hour_confidence']})"
    )

    print(
        f"1H: {setup['one_hour_bias']} "
        f"({setup['one_hour_confidence']})"
    )

    print(
        f"5M: {setup['five_minute_bias']} "
        f"({setup['five_minute_confidence']})"
    )

    print(
        f"Overall Bias: "
        f"{setup['overall_bias']}"
    )

    # ========================================================
    # LIQUIDITY
    # ========================================================

    print("\n=== LIQUIDITY SWEEP ===")

    sweep = setup["liquidity_sweep"]

    if sweep:

        print("Status: CONFIRMED")
        print(f"Type: {sweep['type']}")
        print(f"Strength: {sweep['strength']}")
        print(f"Candle: {sweep['candle']}")
        print(f"Swept Level: {sweep['swept_level']}")
        print(f"Sweep Price: {sweep['sweep_price']}")

    else:

        print("Status: NOT CONFIRMED")

    # ========================================================
    # DISPLACEMENT
    # ========================================================

    print("\n=== DISPLACEMENT ===")

    displacement = setup["displacement"]

    if displacement:

        print("Status: CONFIRMED")
        print(f"Type: {displacement['type']}")
        print(f"Strength: {displacement['strength']}")
        print(f"Candle: {displacement['candle']}")
        print(f"Body: {displacement['body']} points")
        print(
            f"Expansion: "
            f"{displacement['body_expansion']:.2f}x"
        )

    else:

        print("Status: NOT CONFIRMED")

    # ========================================================
    # FVG
    # ========================================================

    print("\n=== FAIR VALUE GAP ===")

    fvg = setup["fvg"]

    if fvg:

        print("Status: CONFIRMED")
        print(f"Type: {fvg['type']}")
        print(
            f"Range: "
            f"{fvg['lower_bound']} - "
            f"{fvg['upper_bound']}"
        )
        print(f"Size: {fvg['size']} points")
        print(f"Strength: {fvg['strength']}")

    else:

        print("Status: NOT CONFIRMED")

    # ========================================================
    # FVG RETEST
    # ========================================================

    print("\n=== FVG RETEST ===")

    retest = setup["fvg_retest"]

    if retest:

        print("Status: CONFIRMED")
        print(f"Type: {retest['type']}")
        print(f"Candle: {retest['candle']}")
        print(f"Rejection: {retest['rejection']}")

    else:

        print("Status: NOT CONFIRMED")

    # ========================================================
    # SETUP DECISION
    # ========================================================

    print("\n==========================================")
    print("             SETUP DECISION")
    print("==========================================")

    print(f"Direction: {setup['direction']}")
    print(f"Status: {setup['status']}")
    print(f"Action: {setup['action']}")

    # ========================================================
    # ENTRY VALIDATION
    # ========================================================

    print("\n==========================================")
    print("             ENTRY VALIDATION")
    print("==========================================")

    print(
        f"Validation: "
        f"{entry['validation_status']}"
    )

    print(
        f"Reason: "
        f"{entry['reason']}"
    )

    if entry["entry_price"] is not None:

        print(f"Entry: {entry['entry_price']}")
        print(f"Stop: {entry['stop_price']}")
        print(f"Target: {entry['target_price']}")

        print(
            f"Risk Distance: "
            f"{entry['risk_distance']} points"
        )

        print(
            f"Risk/Reward: "
            f"1:{entry['risk_reward']}"
        )

    else:

        print("Entry: NOT READY")
        print("Stop: NOT READY")
        print("Target: NOT READY")

    # ========================================================
    # RISK ENGINE
    # ========================================================

    print("\n==========================================")
    print("               RISK ENGINE")
    print("==========================================")

    risk_result = None

    if entry["validation_status"] == "ENTRY_VALIDATED":

        risk_result = validate_trade(
            ACCOUNT_BALANCE,
            RISK_PERCENT,
            entry["entry_price"],
            entry["stop_price"],
            RISK_REWARD
        )

        print(f"Account Balance: ${ACCOUNT_BALANCE:,.2f}")
        print(f"Risk: {RISK_PERCENT}%")
        print(
            f"Maximum Risk: "
            f"${risk_result.get('risk_amount', 0):,.2f}"
        )

        print(
            f"Actual Risk: "
            f"${risk_result.get('actual_risk', 0):,.2f}"
        )

        print(
            f"Position Size: "
            f"{risk_result.get('position_size', 0):.2f} lots"
        )

        print(
            f"Stop Distance: "
            f"{risk_result.get('stop_distance', 0)} points"
        )

        print(
            f"3R Target: "
            f"{risk_result.get('target_price', 'N/A')}"
        )

        print(
            f"Risk Validation: "
            f"{'PASSED' if risk_result['valid'] else 'REJECTED'}"
        )

        print(
            f"Reason: "
            f"{risk_result['reason']}"
        )

    else:

        print("Status: NOT RUN")
        print("Reason: Entry has not been validated.")

    # ========================================================
    # FINAL SYSTEM DECISION
    # ========================================================

    print("\n==========================================")
    print("            SYSTEM DECISION")
    print("==========================================")

    if (
        entry["validation_status"] == "ENTRY_VALIDATED"
        and risk_result is not None
        and risk_result["valid"]
    ):

        print("STATUS: TRADE PLAN VALIDATED")
        print("ACTION: SIMULATION READY")

    else:

        print("STATUS: WAIT")
        print("ACTION: NO TRADE")

    print("\n==========================================")
    print("      AI TRADING CITY ANALYSIS COMPLETE")
    print("==========================================")


# ============================================================
# RUN
# ============================================================

if __name__ == "__main__":

    run_command_centre()