# NQ AI Trading System
# AI Trading City Command Centre V5
#
# Simulation only.
# Does NOT place trades.

from data.market_data import get_market_snapshot
from agents.setup_engine import build_setup
from agents.entry_validator import validate_entry
from risk.trade_validator import validate_trade
from data.city_state import is_city_on
from execution.demo_trader import (
    record_demo_trade,
    update_demo_trades,
    demo_summary,
)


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
    # DISPLAY ADAPTER
    #
    # Setup Engine V6.1 returns directional keys
    # (bullish_sweep / bearish_sweep, etc.). This display
    # layer picks the side matching the current direction
    # under the older names used below. No trading logic.
    # --------------------------------------------------------

    if setup.get("direction") == "LONG":
        setup["liquidity_sweep"] = setup.get("bullish_sweep")
        setup["displacement"] = setup.get("bullish_displacement")
        setup["fvg"] = setup.get("bullish_fvg")
        setup["fvg_retest"] = setup.get("bullish_fvg_retest")
    elif setup.get("direction") == "SHORT":
        setup["liquidity_sweep"] = setup.get("bearish_sweep")
        setup["displacement"] = setup.get("bearish_displacement")
        setup["fvg"] = setup.get("bearish_fvg")
        setup["fvg_retest"] = setup.get("bearish_fvg_retest")
    else:
        setup["liquidity_sweep"] = None
        setup["displacement"] = None
        setup["fvg"] = None
        setup["fvg_retest"] = None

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
        f"15M: {setup['fifteen_minute_bias']} "
        f"({setup['fifteen_minute_confidence']})"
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
            f"Target (level-based): "
            f"{entry.get('target_price', 'N/A')} "
            f"({entry.get('target_source', '')})"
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

    # ========================================================
    # DEMO TRADING (PAPER)
    #
    # Simulation only. When the system validates a trade plan,
    # record it as a DEMO paper trade in data/demo_trades.csv
    # and check any open demo trades against the current price.
    # No real orders are ever placed.
    # ========================================================

    print("\n==========================================")
    print("        DEMO TRADING (PAPER)")
    print("==========================================")

    demo_price = setup.get("current_price")
    if isinstance(demo_price, dict):
        demo_price = demo_price.get("bid")

    # Master switch: only record a new demo trade while the city is
    # ON. update_demo_trades() below still runs while OFF, so any
    # trade already open closes out normally instead of stranding.
    city_on = is_city_on()
    print(
        "City switch: "
        + ("ON — MORDOR LIVE" if city_on else "OFF — MORDOR DORMANT (no new demo trades)")
    )

    if (
        city_on
        and entry["validation_status"] == "ENTRY_VALIDATED"
        and risk_result is not None
        and risk_result["valid"]
    ):
        demo_plan = {
            "direction": setup.get("direction"),
            "setup_type": setup.get("setup_type"),
            "setup_quality": setup.get("setup_quality"),
            "entry": entry["entry_price"],
            "stop": entry["stop_price"],
            "target": entry["target_price"],
            "risk_reward": entry.get("risk_reward", RISK_REWARD),
            "position_size": risk_result.get("position_size"),
            "risk_amount": risk_result.get("risk_amount"),
        }
        demo_id, demo_reason = record_demo_trade(
            demo_plan, source="SIMULATED"
        )
        if demo_id:
            print(f"Demo trade recorded: {demo_id}")
        else:
            print(f"Demo trade not recorded: {demo_reason}")
    elif not city_on:
        print("Demo trade: none (city is OFF — say 'fire up Mordor' to trade)")
    else:
        print("Demo trade: none (no validated trade plan)")

    if demo_price is not None:
        demo_closed = update_demo_trades(demo_price)
        for closed_trade in demo_closed:
            print(
                f"Demo trade {closed_trade['trade_id']} closed: "
                f"{closed_trade['status']} "
                f"({closed_trade['outcome_r']}R, "
                f"{closed_trade['close_reason']})"
            )

    # Andy-directed pending orders (2026-12-04, "tell the city
    # when to trade"): a pending order at a key level fills as a
    # paper trade the moment the live price touches the level.
    # Demo only — never a real order. Only while the city is ON.
    if city_on and isinstance(demo_price, (int, float)):
        try:
            from execution.pending_orders import check_pending_orders

            _po_filled = check_pending_orders(
                demo_price, symbol=None, log_path=None,
                demo_source="SIMULATED",
            )
            for _filled in _po_filled:
                if _filled.get("status") == "filled":
                    print(
                        f"Pending order "
                        f"{_filled['order'].get('id')} filled: "
                        f"{_filled['trade_id']}"
                    )
        except Exception as _po_exc:
            print(f"Pending orders check skipped: {_po_exc}")

    demo_stats = demo_summary(current_price=demo_price)
    print(
        f"Demo log: {demo_stats['total']} total · "
        f"{demo_stats['open']} open · "
        f"{demo_stats['wins']} wins · "
        f"{demo_stats['losses']} losses · "
        f"avg {demo_stats['avg_r']}R · "
        f"total {demo_stats['total_r']}R"
    )

    print("\n==========================================")
    print("      AI TRADING CITY ANALYSIS COMPLETE")
    print("==========================================")


# ============================================================
# RUN
# ============================================================

if __name__ == "__main__":

    run_command_centre()