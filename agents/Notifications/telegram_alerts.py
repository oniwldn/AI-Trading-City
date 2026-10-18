import requests


# ============================================================
# AI TRADING CITY — TELEGRAM ALERT ENGINE V2
# ============================================================

BOT_TOKEN = "8672695859:AAGTTdLv7QA34wMcjelYuqf-7WKAhh0cY2k"


# ============================================================
# FIND CHAT ID AUTOMATICALLY
# ============================================================

def get_chat_id():
    """
    Automatically find the most recent Telegram chat
    that has messaged the bot.
    """

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates"

    try:
        response = requests.get(
            url,
            timeout=10,
        )

        data = response.json()

        if not data.get("ok"):
            print("Telegram API error:")
            print(data)
            return None

        updates = data.get("result", [])

        if not updates:
            print("No Telegram messages found.")
            print("Open Telegram and send a message to the bot first.")
            return None

        # Look through the newest updates first
        for update in reversed(updates):

            message = update.get("message")

            if message:
                chat = message.get("chat")

                if chat:
                    chat_id = chat.get("id")

                    if chat_id:
                        return chat_id

        print("Could not find a Telegram chat ID.")
        return None

    except Exception as error:
        print("Telegram connection error:")
        print(error)
        return None


# ============================================================
# SEND TELEGRAM MESSAGE
# ============================================================

def send_telegram_message(message):
    """
    Automatically find the chat ID and send a Telegram message.
    """

    chat_id = get_chat_id()

    if not chat_id:
        print("Cannot send message without a chat ID.")
        return False

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    payload = {
        "chat_id": chat_id,
        "text": message,
    }

    try:

        response = requests.post(
            url,
            json=payload,
            timeout=10,
        )

        data = response.json()

        if data.get("ok"):

            print("Telegram alert sent successfully.")

            return True

        print("Telegram error:")
        print(data)

        return False

    except Exception as error:

        print("Telegram connection error:")
        print(error)

        return False


# ============================================================
# SETUP DEVELOPING
# ============================================================

def setup_developing(
    market,
    direction,
    trend_4h,
    trend_1h,
    trend_5m,
):

    message = f"""
🟡 SETUP DEVELOPING

🏰 AI TRADING CITY
THE CATHEDRAL

Market: {market}
Direction: {direction}

TIMEFRAME ALIGNMENT

4H: {trend_4h}
1H: {trend_1h}
5M: {trend_5m}

STATUS

SETUP DEVELOPING

The market is being monitored.

No trade signal yet.

⚠️ Manual trade required.
"""

    return send_telegram_message(message.strip())


# ============================================================
# SETUP FORMING
# ============================================================

def setup_forming(
    market,
    direction,
    trend_4h,
    trend_1h,
    trend_5m,
    zone,
    liquidity_sweep,
    displacement,
    fvg,
):

    message = f"""
🟠 SETUP FORMING

🏰 AI TRADING CITY
THE CATHEDRAL

Market: {market}
Direction: {direction}

TIMEFRAME ALIGNMENT

4H: {trend_4h}
1H: {trend_1h}
5M: {trend_5m}

CONFIRMATIONS

Zone: {zone}
Liquidity Sweep: {liquidity_sweep}
Displacement: {displacement}
FVG: {fvg}

STATUS

SETUP FORMING

War Council analysis may be required.

⚠️ Manual trade required.
"""

    return send_telegram_message(message.strip())


# ============================================================
# WAR COUNCIL ALERT
# ============================================================

def war_council_alert(
    market,
    direction,
    trend_4h,
    trend_1h,
    trend_5m,
    zone,
    liquidity_sweep,
    displacement,
    fvg,
    entry,
    stop,
    target,
    risk_reward,
):

    message = f"""
🟢 WAR COUNCIL ALERT

🏰 AI TRADING CITY
THE CATHEDRAL

Market: {market}
Direction: {direction}

🔒 TREND ALIGNMENT GATE

4H: {trend_4h}
1H: {trend_1h}
5M: {trend_5m}

ALL TIMEFRAMES ALIGNED ✅

CONFIRMATIONS

Zone: {zone}
Liquidity Sweep: {liquidity_sweep}
Displacement: {displacement}
FVG: {fvg}

TRADE PLAN

Entry: {entry}
Stop: {stop}
Target: {target}
Risk/Reward: {risk_reward}

STATUS

WAR COUNCIL APPROVED

⚠️ MANUAL TRADE REQUIRED

The system does not execute trades automatically.
"""

    return send_telegram_message(message.strip())


# ============================================================
# INVALIDATED
# ============================================================

def invalidated(
    market,
    reason,
):

    message = f"""
🔴 SETUP INVALIDATED

🏰 AI TRADING CITY
THE CATHEDRAL

Market: {market}

REASON

{reason}

STATUS

NO TRADE

The War Council has rejected the setup.
"""

    return send_telegram_message(message.strip())


# ============================================================
# TEST
# ============================================================

if __name__ == "__main__":

    print("=" * 60)
    print("AI TRADING CITY — TELEGRAM ALERT ENGINE V2")
    print("=" * 60)

    print()
    print("Finding Telegram chat automatically...")
    print()

    chat_id = get_chat_id()

    if chat_id:

        print("Chat ID found successfully.")
        print()
        print("Sending test WAR COUNCIL alert...")
        print()

        war_council_alert(
            market="NAS100",
            direction="LONG",
            trend_4h="BULLISH",
            trend_1h="BULLISH",
            trend_5m="BULLISH",
            zone="1H DEMAND 24620 - 24800",
            liquidity_sweep="BULLISH — STRONG",
            displacement="BULLISH — VERY STRONG",
            fvg="BULLISH — 24690 - 24740",
            entry="24810",
            stop="24620",
            target="25380",
            risk_reward="1:3",
        )

    else:

        print("No chat ID could be found.")
        print()
        print("Open Telegram and send a message to")
        print("@ThecathedralwarcouncilBot")
        print("then run this script again.")

    print()
    print("=" * 60)
    print("TEST COMPLETE")
    print("=" * 60)