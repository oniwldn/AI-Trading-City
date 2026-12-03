"""
AI Trading City
War Council Telegram Alert V1

Connects:

Final Decision Engine
        ↓
War Council Alert
        ↓
Telegram
        ↓
User Phone

Simulation / notification only.

Does NOT place trades.
"""

from data.market_data import get_market_snapshot
from agents.final_decision import evaluate_final_decision

from agents.Notifications.telegram_alerts import (
    send_telegram_message,
)


# ============================================================
# TELEGRAM MESSAGE BUILDER
# ============================================================

def build_war_council_message(result):
    """
    Build a Telegram message from the FINAL decision.

    This function does not make any trading decisions.
    It only reports a decision that has already passed
    through the complete validation chain.
    """

    decision = result.get("final_decision")

    if decision != "TRADE_APPROVED":
        return None

    trend = result.get("trend_gate", {})
    setup = result.get("setup", {})
    entry = result.get("entry", {})
    risk = result.get("risk", {})
    trade_plan = result.get("trade_plan", {})

    direction = trade_plan.get("direction")
    market = trade_plan.get("market")

    entry_price = trade_plan.get("entry")
    stop_price = trade_plan.get("stop")
    target_price = trade_plan.get("target")

    risk_amount = trade_plan.get("risk_amount")
    actual_risk = trade_plan.get("actual_risk")
    position_size = trade_plan.get("position_size")

    setup_type = trade_plan.get("setup_type")
    setup_quality = trade_plan.get("setup_quality")
    risk_reward = trade_plan.get("risk_reward")

    trend_4h = trend.get("4H")
    trend_1h = trend.get("1H")
    trend_15m = trend.get("15M")

    stop_source = entry.get("structural_stop_source")

    message = f"""
🟢 WAR COUNCIL ALERT

🏰 AI TRADING CITY
THE CATHEDRAL

━━━━━━━━━━━━━━━━━━

MARKET

{market}
Direction: {direction}

━━━━━━━━━━━━━━━━━━

🔒 TREND ALIGNMENT GATE

4H: {trend_4h} ✅
1H: {trend_1h} ✅
15M: {trend_15m} ✅

ALL TIMEFRAMES ALIGNED

━━━━━━━━━━━━━━━━━━

⚔️ SETUP ENGINE

Setup: {setup_type}
Quality: {setup_quality}
Status: {setup.get("status")}

━━━━━━━━━━━━━━━━━━

🎯 ENTRY VALIDATOR

Entry: {entry_price}
Stop: {stop_price}
Target: {target_price}

Risk Distance: {entry.get("risk_distance")} points
Risk/Reward: {risk_reward}

Stop Source:
{stop_source}

Validation: {entry.get("validation_status")} ✅

━━━━━━━━━━━━━━━━━━

💰 RISK VAULT

Risk Allowed: ${risk_amount:,.2f}
Actual Risk: ${actual_risk:,.2f}
Position Size: {position_size:.2f} lots

Risk Validation: PASSED ✅

━━━━━━━━━━━━━━━━━━

👑 FINAL VERDICT

🟢 TRADE APPROVED

⚠️ MANUAL TRADE REQUIRED

The Cathedral does NOT execute trades automatically.

━━━━━━━━━━━━━━━━━━
"""

    return message.strip()


# ============================================================
# SEND WAR COUNCIL ALERT
# ============================================================

def send_war_council_alert(result):
    """
    Send the final approved trade decision to Telegram.

    Rejected trades produce no Telegram alert.
    """

    decision = result.get("final_decision")

    if decision != "TRADE_APPROVED":

        print()
        print("WAR COUNCIL ALERT")
        print("-" * 60)
        print("No Telegram alert sent.")
        print("Final decision:", decision)
        print("Reason:", result.get("reason"))
        print("-" * 60)

        return False

    message = build_war_council_message(result)

    if not message:

        print("Unable to build War Council Telegram message.")

        return False

    try:

        success = send_telegram_message(message)

    except Exception as error:

        print()
        print("TELEGRAM ERROR")
        print("-" * 60)
        print(str(error))
        print("-" * 60)

        return False

    if success:

        print()
        print("=" * 60)
        print("🏰 WAR COUNCIL TELEGRAM ALERT")
        print("=" * 60)
        print()
        print("Telegram notification sent successfully.")
        print()
        print("Check your phone.")
        print()
        print("=" * 60)

        return True

    print()
    print("=" * 60)
    print("TELEGRAM ALERT FAILED")
    print("=" * 60)

    return False


# ============================================================
# COMPLETE ALERT PIPELINE
# ============================================================

def run_war_council_alert():
    """
    Run the complete system and send a Telegram alert
    only when every mandatory condition passes.
    """

    print()
    print("=" * 60)
    print("AI TRADING CITY")
    print("WAR COUNCIL TELEGRAM PIPELINE")
    print("=" * 60)

    print()
    print("Running market analysis...")

    snapshot = get_market_snapshot()

    print("Running Final Decision Engine...")

    result = evaluate_final_decision(snapshot)

    print()
    print("Final Decision:")
    print(result.get("final_decision"))

    print()
    print("Reason:")
    print(result.get("reason"))

    print()

    return send_war_council_alert(result)


# ============================================================
# STANDALONE TEST
# ============================================================

if __name__ == "__main__":

    run_war_council_alert()