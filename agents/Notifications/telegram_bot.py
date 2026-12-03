import json
import os
import urllib.parse
import urllib.request


# ============================================================
# AI TRADING CITY
# TELEGRAM NOTIFICATION DIAGNOSTIC
# ============================================================

# Paste your CURRENT Telegram bot token between the quotes.
#
# IMPORTANT:
# Do not paste the token into ChatGPT, and do not paste it
# into this file — set it as the TELEGRAM_BOT_TOKEN
# environment variable instead. The old token that used to
# live here has been removed.
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")


def telegram_request(method, parameters=None):
    """Send a request to the Telegram Bot API."""

    if not BOT_TOKEN:
        print("ERROR: TELEGRAM_BOT_TOKEN environment variable is not set.")
        print("Set it before running; no token is stored in the code.")
        return None

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"

    try:
        if parameters:
            data = urllib.parse.urlencode(parameters).encode("utf-8")

            request = urllib.request.Request(
                url,
                data=data,
                method="POST",
            )
        else:
            request = urllib.request.Request(
                url,
                method="GET",
            )

        with urllib.request.urlopen(request, timeout=10) as response:
            response_text = response.read().decode("utf-8")

        return json.loads(response_text)

    except Exception as error:
        print()
        print(f"Telegram API error: {error}")
        print()
        return None


def show_bot_information():
    """Confirm that the bot token works without displaying the token."""

    print("Checking bot connection...")

    data = telegram_request("getMe")

    if not data:
        return False

    if not data.get("ok"):
        print()
        print("Telegram rejected the bot token.")
        print()
        return False

    bot = data.get("result", {})

    print()
    print("BOT CONNECTION: SUCCESS")
    print(f"Bot name: {bot.get('first_name', 'Unknown')}")
    print(f"Bot username: @{bot.get('username', 'Unknown')}")
    print()

    return True


def show_webhook_status():
    """Check whether the bot currently has a webhook configured."""

    print("Checking webhook status...")

    data = telegram_request("getWebhookInfo")

    if not data:
        return False

    if not data.get("ok"):
        print("Could not retrieve webhook information.")
        return False

    webhook = data.get("result", {})
    webhook_url = webhook.get("url", "")

    if webhook_url:
        print()
        print("WARNING: A webhook is currently configured.")
        print("Webhook URL exists, so Telegram may not provide")
        print("messages through getUpdates.")
        print()
        print("Webhook URL is intentionally NOT displayed.")
        print()
    else:
        print("Webhook status: NONE")
        print()

    return True


def get_updates():
    """Retrieve recent messages sent to the bot."""

    print("Requesting Telegram updates...")

    data = telegram_request("getUpdates")

    if not data:
        return None

    print()
    print("Telegram API status:", data.get("ok"))
    print("Number of updates received:", len(data.get("result", [])))
    print()

    return data


def find_chat_id(data):
    """Find the chat ID from a message sent to the bot."""

    if not data:
        return None

    if not data.get("ok"):
        print("Telegram returned an unsuccessful response.")
        print()
        return None

    updates = data.get("result", [])

    if not updates:
        return None

    for update in reversed(updates):

        message = update.get("message")

        if not message:
            continue

        chat = message.get("chat")

        if not chat:
            continue

        chat_id = chat.get("id")

        if chat_id is not None:
            return chat_id

    return None


def send_test_message(chat_id):
    """Send the first War Council test notification."""

    message = (
        "🏰 AI TRADING CITY\n\n"
        "Telegram communications established.\n\n"
        "⚔️ THE WAR COUNCIL IS ONLINE.\n\n"
        "This is a connection test only."
    )

    print("Sending War Council test notification...")

    data = telegram_request(
        "sendMessage",
        {
            "chat_id": chat_id,
            "text": message,
        },
    )

    if not data:
        return False

    return data.get("ok", False)


def main():

    print()
    print("=" * 60)
    print("AI TRADING CITY — TELEGRAM DIAGNOSTIC")
    print("=" * 60)
    print()

    # --------------------------------------------------------
    # TOKEN CHECK
    # --------------------------------------------------------

    if not BOT_TOKEN:
        print("ERROR: TELEGRAM_BOT_TOKEN environment variable is not set.")
        print()
        print(
            'Set TELEGRAM_BOT_TOKEN in your environment,'
        )
        print()
        print(
            'then run this script again.'
        )
        print()

        return

    # --------------------------------------------------------
    # BOT CONNECTION
    # --------------------------------------------------------

    if not show_bot_information():
        return

    # --------------------------------------------------------
    # WEBHOOK CHECK
    # --------------------------------------------------------

    show_webhook_status()

    # --------------------------------------------------------
    # GET TELEGRAM MESSAGES
    # --------------------------------------------------------

    data = get_updates()

    if not data:
        print("Could not retrieve Telegram updates.")
        return

    # --------------------------------------------------------
    # FIND CHAT
    # --------------------------------------------------------

    chat_id = find_chat_id(data)

    if chat_id is None:

        print("=" * 60)
        print("NO CHAT ID FOUND")
        print("=" * 60)
        print()
        print("Telegram is responding correctly, but the bot")
        print("did not return a message containing your Chat ID.")
        print()
        print("On your phone:")
        print()
        print("1. Open The Cathedral War Council bot.")
        print("2. Press Start.")
        print("3. Send a new message such as:")
        print()
        print("   TEST")
        print()
        print("4. Then run this script again.")
        print()
        print("No token or sensitive credentials were displayed.")
        print()

        return

    # --------------------------------------------------------
    # SUCCESS
    # --------------------------------------------------------

    print("=" * 60)
    print("CHAT ID FOUND")
    print("=" * 60)
    print()

    # We deliberately do NOT print the Chat ID.

    print("Your Telegram chat has been detected.")
    print()

    # --------------------------------------------------------
    # SEND TEST
    # --------------------------------------------------------

    success = send_test_message(chat_id)

    print()

    if success:

        print("=" * 60)
        print("SUCCESS")
        print("=" * 60)
        print()
        print("The War Council successfully sent a Telegram message.")
        print()
        print("Check your phone.")
        print()

    else:

        print("=" * 60)
        print("MESSAGE FAILED")
        print("=" * 60)
        print()
        print("Telegram was reached, but the test message failed.")
        print()

    print("=" * 60)
    print()


if __name__ == "__main__":
    main()