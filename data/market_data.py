# NQ AI Trading System
# Market Data Engine V3
#
# Simulated bullish market structure scenario, NQ1! scale.
# Same candle structure as the original NAS100 scenario, prices
# restored to ~24,800 for NQ1! (E-mini Nasdaq 100 continuous
# futures, retargeted from QQQ 2026-12-03).
# Simulation only.


MARKET = "NQ1!"
SYMBOL = "NQ1!"
SOURCE = "Simulated NQ1! (data/market_data.py)"


def get_market_snapshot():
    # The live engines (market_structure etc.) expect the same
    # snapshot shape as the live MT5 feed: a current_price
    # dict with bid/ask/spread. The simulated price is derived
    # from the last simulated 5M candle close below.
    candles_5m = [

            {
                "open": 24680.04,
                "high": 24719.88,
                "low": 24649.88,
                "close": 24700.15
            },

            {
                "open": 24700.15,
                "high": 24739.99,
                "low": 24680.04,
                "close": 24719.88
            },

            # Previous low / liquidity area
            {
                "open": 24719.88,
                "high": 24729.94,
                "low": 24649.88,
                "close": 24680.04
            },

            # Liquidity sweep BELOW the previous low
            {
                "open": 24680.04,
                "high": 24690.09,
                "low": 24620.09,
                "close": 24669.99
            },

            # Strong bullish rejection
            {
                "open": 24669.99,
                "high": 24779.84,
                "low": 24659.93,
                "close": 24760.10
            },

            # Bullish continuation / potential BOS
            {
                "open": 24760.10,
                "high": 24820.05,
                "low": 24739.99,
                "close": 24810.00
            }
        ]

    simulated_bid = float(candles_5m[-1]["close"])
    simulated_spread = 0.5  # NQ futures tick is 0.25 pts; ~0.5 pts is a typical spread (estimated)

    return {
        "market": MARKET,
        "symbol": SYMBOL,
        "source": SOURCE,
        "timestamp_utc": None,
        "current_price": {
            "bid": simulated_bid,
            "ask": simulated_bid + simulated_spread,
            "spread": simulated_spread,
        },

        # ==========================================
        # 4H
        # Clear HH + HL structure
        # ==========================================

        "4H": [

            {
                "open": 24000.08,
                "high": 24200.05,
                "low": 23899.91,
                "close": 24150.15
            },

            {
                "open": 24150.15,
                "high": 24400.01,
                "low": 24099.88,
                "close": 24350.11
            },

            # Pullback creates first HL
            {
                "open": 24350.11,
                "high": 24400.01,
                "low": 24200.05,
                "close": 24249.94
            },

            # New HH
            {
                "open": 24249.94,
                "high": 24599.98,
                "low": 24200.05,
                "close": 24550.08
            },

            # Pullback holds above previous low
            {
                "open": 24550.08,
                "high": 24599.98,
                "low": 24400.01,
                "close": 24449.91
            },

            # Current candle breaks higher
            {
                "open": 24449.91,
                "high": 24799.95,
                "low": 24420.12,
                "close": 24750.05
            }
        ],

        # ==========================================
        # 1H
        # Clear internal bullish structure
        # ==========================================

        "1H": [

            {
                "open": 24400.01,
                "high": 24500.18,
                "low": 24350.11,
                "close": 24449.91
            },

            {
                "open": 24449.91,
                "high": 24599.98,
                "low": 24420.12,
                "close": 24550.08
            },

            # Pullback
            {
                "open": 24550.08,
                "high": 24579.87,
                "low": 24480.07,
                "close": 24500.18
            },

            # New HH
            {
                "open": 24500.18,
                "high": 24700.15,
                "low": 24490.13,
                "close": 24680.04
            },

            # HL
            {
                "open": 24680.04,
                "high": 24719.88,
                "low": 24599.98,
                "close": 24630.14
            },

            # Current bullish expansion
            {
                "open": 24630.14,
                "high": 24799.95,
                "low": 24620.09,
                "close": 24750.05
            }
        ],

        # ==========================================
        # 5M
        # Liquidity sweep + bullish reversal
        # ==========================================

        "5M": candles_5m,

        # Simulated 15M = same simulated candles (fixture only;
        # the live OANDA feed uses real M15 candles).
        "15M": candles_5m,

        # Simulated 15M = same simulated candles (fixture only;
        # the live OANDA feed uses real M15 candles).
        "15M": candles_5m,
    }


def print_market_snapshot(snapshot):

    print("==========================================")
    print("       NQ1! MARKET DATA V3")
    print("==========================================")

    print(f"Market: {snapshot['market']}")

    for timeframe in ["4H", "1H", "15M", "5M"]:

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