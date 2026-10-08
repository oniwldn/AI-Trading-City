# NQ Trading Strategy V1
# Human-readable strategy rules

MARKET = "NQ / US Tech100"

# --------------------------------------------------
# 4H STRUCTURE
# --------------------------------------------------

FOUR_HOUR_RULES = {
    "purpose": "Establish the broader market structure and trading range",

    "identify": [
        "Previous significant swing high",
        "Previous significant swing low",
        "Major supply zones",
        "Major demand zones",
    ]
}


# --------------------------------------------------
# 1H STRUCTURE
# --------------------------------------------------

ONE_HOUR_RULES = {
    "purpose": "Refine the 4H structure",

    "identify": [
        "Previous 1H high within the 4H structure",
        "Previous 1H low within the 4H structure",
        "Recent BOS",
        "Recent CHoCH",
        "Relevant FVGs",
        "Relevant supply zones",
        "Relevant demand zones",
    ]
}


# --------------------------------------------------
# DAILY BIAS
# --------------------------------------------------

DAILY_BIAS = {
    "possible_states": [
        "BULLISH",
        "BEARISH",
        "NEUTRAL"
    ],

    "consider": [
        "Recent 4H reaction from supply or demand",
        "Recent 1H reaction from supply or demand",
        "Location of price within the higher-timeframe structure",
        "Potential FVG draw",
        "Recent BOS or CHoCH",
        "EMA context",
        "Session behaviour"
    ]
}


def display_rules():
    print(f"Market: {MARKET}")
    print("\n4H Structure:")
    
    for rule in FOUR_HOUR_RULES["identify"]:
        print(f"  - {rule}")

    print("\n1H Structure:")

    for rule in ONE_HOUR_RULES["identify"]:
        print(f"  - {rule}")

    print("\nDaily Bias:")
    
    for factor in DAILY_BIAS["consider"]:
        print(f"  - {factor}")


if __name__ == "__main__":
    display_rules()
# --------------------------------------------------
# 5M EXECUTION
# --------------------------------------------------

FIVE_MINUTE_RULES = {

    "execution_zone": [
        "Price reaches a relevant supply zone",
        "Price reaches a relevant demand zone",
        "Price reaches an important higher-timeframe level",
    ],

    "setup_a_liquidity_sweep": [
        "Liquidity sweep or grab occurs",
        "Price rejects the swept level",
        "Strong confirmation candle forms",
        "BOS or CHoCH may provide additional confirmation",
    ],

    "setup_b_fvg": [
        "Strong displacement occurs at a key level",
        "A meaningful FVG forms",
        "Price returns to retest the FVG",
        "FVG retest provides the potential entry",
    ],

    "additional_confirmation": [
        "BOS",
        "CHoCH",
        "Displacement",
        "Strong rejection candle",
    ]
}
if __name__ == "__main__":
    print("\n5M Execution:")

    print("\n  Entry Zone:")
    for rule in FIVE_MINUTE_RULES["execution_zone"]:
        print(f"    - {rule}")

    print("\n  Setup A - Liquidity Sweep:")
    for rule in FIVE_MINUTE_RULES["setup_a_liquidity_sweep"]:
        print(f"    - {rule}")

    print("\n  Setup B - FVG:")
    for rule in FIVE_MINUTE_RULES["setup_b_fvg"]:
        print(f"    - {rule}")        