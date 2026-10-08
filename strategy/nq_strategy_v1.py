# NQ / US Tech100 Trading Strategy V1

STRATEGY_NAME = "NQ Supply & Demand V1"

TIMEFRAMES = {
    "higher": "4H",
    "structure": "1H",
    "execution": "5M"
}

RISK_REWARD = 3


def strategy_overview():
    return {
        "market": "NQ / US Tech100",
        "higher_timeframe": "4H",
        "structure_timeframe": "1H",
        "execution_timeframe": "5M",
        "target_rr": RISK_REWARD
    }


print(strategy_overview())