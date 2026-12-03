"""
AI Trading City
TradingView Webhook Receiver V2

Receives TradingView webhook messages locally.

IMPORTANT:
- This does NOT place trades.
- This does NOT send broker orders.
- Execution remains DISABLED.
- Requests must contain the correct secret path.
"""

import os
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from datetime import datetime


HOST = "127.0.0.1"
PORT = 8000

# ============================================================
# WEBHOOK SECURITY
# ============================================================

WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET")


# ============================================================
# WEBHOOK HANDLER
# ============================================================

class TradingViewWebhookHandler(BaseHTTPRequestHandler):

    def do_POST(self):
        """Receive a TradingView webhook."""

        # ----------------------------------------------------
        # SECURITY CHECK
        # ----------------------------------------------------

        if not WEBHOOK_SECRET:
            print("ERROR: WEBHOOK_SECRET environment variable is not set.")
            print("Set it before running; no secret is stored in the code.")
            self.send_response(503)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"status": "error", "reason": "webhook secret not configured", "execution": "DISABLED"}).encode("utf-8"))
            return

        expected_path = f"/webhook/{WEBHOOK_SECRET}"

        if self.path != expected_path:
            print()
            print("=" * 70)
            print("🚫 UNAUTHORIZED WEBHOOK REQUEST")
            print("=" * 70)
            print()
            print("Received path:", self.path)
            print()
            print("Request rejected.")
            print()
            print("=" * 70)
            print()

            self.send_response(404)
            self.send_header("Content-Type", "application/json")
            self.end_headers()

            response = {
                "status": "rejected",
                "reason": "invalid webhook path",
                "execution": "DISABLED"
            }

            self.wfile.write(json.dumps(response).encode("utf-8"))
            return

        # ----------------------------------------------------
        # READ REQUEST
        # ----------------------------------------------------

        try:
            content_length = int(
                self.headers.get("Content-Length", 0)
            )

            body = self.rfile.read(content_length)

            timestamp = datetime.now().strftime(
                "%Y-%m-%d %H:%M:%S"
            )

            print()
            print("=" * 70)
            print("🏰 AI TRADING CITY")
            print("TRADINGVIEW WEBHOOK RECEIVED")
            print("=" * 70)
            print()

            print("Time:", timestamp)
            print()

            print("Endpoint:")
            print(self.path)
            print()

            print("RAW MESSAGE:")
            print("-" * 70)

            try:
                decoded_body = body.decode("utf-8")

                print(decoded_body)
                print()

                # ------------------------------------------------
                # JSON PARSE
                # ------------------------------------------------

                try:
                    data = json.loads(decoded_body)

                    print("JSON DATA:")
                    print("-" * 70)
                    print(
                        json.dumps(
                            data,
                            indent=4
                        )
                    )

                except json.JSONDecodeError:

                    print()
                    print(
                        "Message is plain text rather than JSON."
                    )

            except UnicodeDecodeError:

                print(
                    "Unable to decode webhook body."
                )

            print()
            print("=" * 70)
            print("WEBHOOK ACCEPTED")
            print("=" * 70)
            print()

            # ------------------------------------------------
            # RESPONSE
            # ------------------------------------------------

            self.send_response(200)

            self.send_header(
                "Content-Type",
                "application/json"
            )

            self.end_headers()

            response = {
                "status": "received",
                "system": "AI Trading City",
                "service": "TradingView Webhook Receiver",
                "execution": "DISABLED"
            }

            self.wfile.write(
                json.dumps(response).encode("utf-8")
            )

        except Exception as error:

            print()
            print("=" * 70)
            print("WEBHOOK ERROR")
            print("=" * 70)
            print()

            print(str(error))

            print()

            self.send_response(500)

            self.send_header(
                "Content-Type",
                "application/json"
            )

            self.end_headers()

            response = {
                "status": "error",
                "system": "AI Trading City",
                "execution": "DISABLED"
            }

            self.wfile.write(
                json.dumps(response).encode("utf-8")
            )

    # ========================================================
    # HEALTH CHECK
    # ========================================================

    def do_GET(self):
        """Health check."""

        if self.path != "/":

            self.send_response(404)

            self.send_header(
                "Content-Type",
                "application/json"
            )

            self.end_headers()

            response = {
                "status": "not_found",
                "system": "AI Trading City"
            }

            self.wfile.write(
                json.dumps(response).encode("utf-8")
            )

            return

        self.send_response(200)

        self.send_header(
            "Content-Type",
            "application/json"
        )

        self.end_headers()

        response = {
            "status": "online",
            "system": "AI Trading City",
            "service": "TradingView Webhook Receiver",
            "security": "WEBHOOK_SECRET_ENABLED",
            "execution": "DISABLED"
        }

        self.wfile.write(
            json.dumps(response).encode("utf-8")
        )

    # ========================================================
    # QUIET LOGGING
    # ========================================================

    def log_message(self, format, *args):
        return


# ============================================================
# START SERVER
# ============================================================

def start_server():

    if not WEBHOOK_SECRET:
        print("ERROR: WEBHOOK_SECRET environment variable is not set.")
        print("Set it before running; no secret is stored in the code.")
        print()
        print("Webhook receiver NOT started.")
        return

    print()
    print("=" * 70)
    print("🏰 AI TRADING CITY")
    print("TRADINGVIEW WEBHOOK RECEIVER V2")
    print("=" * 70)
    print()

    print("Server status: ONLINE")
    print()

    print("Local address:")
    print(f"http://{HOST}:{PORT}")
    print()

    print("Secure webhook endpoint:")
    print("http://127.0.0.1:8000/webhook/<WEBHOOK_SECRET from environment>")
    print()

    print("Execution:")
    print("DISABLED")
    print()

    print("Security:")
    print("WEBHOOK SECRET ENABLED")
    print()

    print("Waiting for TradingView...")
    print()

    print("Press CTRL+C to stop.")
    print()

    print("=" * 70)
    print()

    server = HTTPServer(
        (HOST, PORT),
        TradingViewWebhookHandler
    )

    try:

        server.serve_forever()

    except KeyboardInterrupt:

        print()
        print()
        print(
            "Stopping TradingView webhook receiver..."
        )

    finally:

        server.server_close()

        print(
            "Webhook receiver stopped."
        )


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":
    start_server()