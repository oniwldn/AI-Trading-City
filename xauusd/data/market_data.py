# XAU/USD AI Trading System (gold agent — separate from the NQ1! agent)
# Market Data Engine V3
#
# Simulated bullish market structure scenario, XAU/USD scale.
# Same candle structure as the original NAS100 scenario, all prices
# scaled by 3666.16/24810 = 0.147781 (live XAU/USD close 2026-12-03),
# so the last 5M close is $3,666.16. Structure (sweep, FVG, BOS)
# is unchanged — scaling preserves all ratios.
# Simulation only.


MARKET = "XAU/USD"
SYMBOL = "XAU/USD"
SOURCE = "Simulated XAU/USD (data/market_data.py)"


def get_market_snapshot():
    # The live engines (market_structure etc.) expect the same
    # snapshot shape as the live MT5 feed: a current_price
    # dict with bid/ask/spread. The simulated price is derived
    # from the last simulated 5M candle close below.
    candles_5m = [

            {
                "open": 3646.96,
                "high": 3652.85,
                "low": 3642.50,
                "close": 3649.93
            },

            {
                "open": 3649.93,
                "high": 3655.82,
                "low": 3646.96,
                "close": 3652.85
            },

            # Previous low / liquidity area
            {
                "open": 3652.85,
                "high": 3654.33,
                "low": 3642.50,
                "close": 3646.96
            },

            # Liquidity sweep BELOW the previous low
            {
                "open": 3646.96,
                "high": 3648.44,
                "low": 3638.10,
                "close": 3645.47
            },

            # Strong bullish rejection
            {
                "open": 3645.47,
                "high": 3661.71,
                "low": 3643.99,
                "close": 3658.79
            },

            # Bullish continuation / potential BOS
            {
                "open": 3658.79,
                "high": 3667.65,
                "low": 3655.82,
                "close": 3666.16
            }
        ]

    simulated_bid = float(candles_5m[-1]["close"])
    simulated_spread = 0.30  # XAU/USD typical spread ~$0.20-0.35 (estimated)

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
                "open": 3546.48,
                "high": 3576.03,
                "low": 3531.68,
                "close": 3568.66
            },

            {
                "open": 3568.66,
                "high": 3605.58,
                "low": 3561.23,
                "close": 3598.21
            },

            # Pullback creates first HL
            {
                "open": 3598.21,
                "high": 3605.58,
                "low": 3576.03,
                "close": 3583.40
            },

            # New HH
            {
                "open": 3583.40,
                "high": 3635.13,
                "low": 3576.03,
                "close": 3627.75
            },

            # Pullback holds above previous low
            {
                "open": 3627.75,
                "high": 3635.13,
                "low": 3605.58,
                "close": 3612.95
            },

            # Current candle breaks higher
            {
                "open": 3612.95,
                "high": 3664.68,
                "low": 3608.55,
                "close": 3657.30
            }
        ],

        # ==========================================
        # 1H
        # Clear internal bullish structure
        # ==========================================

        "1H": [

            {
                "open": 3605.58,
                "high": 3620.38,
                "low": 3598.21,
                "close": 3612.95
            },

            {
                "open": 3612.95,
                "high": 3635.13,
                "low": 3608.55,
                "close": 3627.75
            },

            # Pullback
            {
                "open": 3627.75,
                "high": 3632.16,
                "low": 3617.41,
                "close": 3620.38
            },

            # New HH
            {
                "open": 3620.38,
                "high": 3649.93,
                "low": 3618.90,
                "close": 3646.96
            },

            # HL
            {
                "open": 3646.96,
                "high": 3652.85,
                "low": 3635.13,
                "close": 3639.58
            },

            # Current bullish expansion
            {
                "open": 3639.58,
                "high": 3664.68,
                "low": 3638.10,
                "close": 3657.30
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
    print("       XAU/USD MARKET DATA V3")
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