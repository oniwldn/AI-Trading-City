# NQ AI Trading System
# Market Data Engine V3
#
# Simulated bullish market structure scenario.
# Simulation only.


MARKET = "NAS100"


def get_market_snapshot():

    return {
        "market": MARKET,

        # ==========================================
        # 4H
        # Clear HH + HL structure
        # ==========================================

        "4H": [

            {
                "open": 24000,
                "high": 24200,
                "low": 23900,
                "close": 24150
            },

            {
                "open": 24150,
                "high": 24400,
                "low": 24100,
                "close": 24350
            },

            # Pullback creates first HL
            {
                "open": 24350,
                "high": 24400,
                "low": 24200,
                "close": 24250
            },

            # New HH
            {
                "open": 24250,
                "high": 24600,
                "low": 24200,
                "close": 24550
            },

            # Pullback holds above previous low
            {
                "open": 24550,
                "high": 24600,
                "low": 24400,
                "close": 24450
            },

            # Current candle breaks higher
            {
                "open": 24450,
                "high": 24800,
                "low": 24420,
                "close": 24750
            }
        ],

        # ==========================================
        # 1H
        # Clear internal bullish structure
        # ==========================================

        "1H": [

            {
                "open": 24400,
                "high": 24500,
                "low": 24350,
                "close": 24450
            },

            {
                "open": 24450,
                "high": 24600,
                "low": 24420,
                "close": 24550
            },

            # Pullback
            {
                "open": 24550,
                "high": 24580,
                "low": 24480,
                "close": 24500
            },

            # New HH
            {
                "open": 24500,
                "high": 24700,
                "low": 24490,
                "close": 24680
            },

            # HL
            {
                "open": 24680,
                "high": 24720,
                "low": 24600,
                "close": 24630
            },

            # Current bullish expansion
            {
                "open": 24630,
                "high": 24800,
                "low": 24620,
                "close": 24750
            }
        ],

        # ==========================================
        # 5M
        # Liquidity sweep + bullish reversal
        # ==========================================

        "5M": [

            {
                "open": 24680,
                "high": 24720,
                "low": 24650,
                "close": 24700
            },

            {
                "open": 24700,
                "high": 24740,
                "low": 24680,
                "close": 24720
            },

            # Previous low / liquidity area
            {
                "open": 24720,
                "high": 24730,
                "low": 24650,
                "close": 24680
            },

            # Liquidity sweep BELOW the previous low
            {
                "open": 24680,
                "high": 24690,
                "low": 24620,
                "close": 24670
            },

            # Strong bullish rejection
            {
                "open": 24670,
                "high": 24780,
                "low": 24660,
                "close": 24760
            },

            # Bullish continuation / potential BOS
            {
                "open": 24760,
                "high": 24820,
                "low": 24740,
                "close": 24810
            }
        ]
    }


def print_market_snapshot(snapshot):

    print("==========================================")
    print("       NAS100 MARKET DATA V3")
    print("==========================================")

    print(f"Market: {snapshot['market']}")

    for timeframe in ["4H", "1H", "5M"]:

        candles = snapshot[timeframe]

        print(f"\n=== {timeframe} ===")

        for number, candle in enumerate(candles, start=1):

            print(
                f"Candle {number}: "
                f"O:{candle['open']} "
                f"H:{candle['high']} "
                f"L:{candle['low']} "
                f"C:{candle['close']}"
            )

    print("==========================================")


# ==========================================
# TEST
# ==========================================

if __name__ == "__main__":

    snapshot = get_market_snapshot()

    print_market_snapshot(snapshot)