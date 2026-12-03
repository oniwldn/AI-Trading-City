# XAU/USD AI Trading System
# Setup Detector V2
#
# Simulation only.
# Combines:
# - 4H directional bias
# - 1H directional bias
# - 15M structure
# - Liquidity sweep
# - Displacement
#
# Does NOT place trades.


import sys
from pathlib import Path


# ============================================================
# PATHS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent
AGENTS_FOLDER = PROJECT_ROOT / "agents"
DATA_FOLDER = PROJECT_ROOT / "data"

sys.path.insert(0, str(AGENTS_FOLDER))
sys.path.insert(0, str(DATA_FOLDER))


# ============================================================
# IMPORTS
# ============================================================

from market_data import get_market_snapshot
from market_structure import analyze_market
from liquidity_sweep import analyze_liquidity
from displacement import analyze_displacement


# ============================================================
# SETUP DETECTOR
# ============================================================

def detect_setup(snapshot):

    # --------------------------------------------------------
    # MARKET STRUCTURE
    # --------------------------------------------------------

    structure = analyze_market(snapshot)

    four_hour = structure["timeframes"]["4H"]
    one_hour = structure["timeframes"]["1H"]
    fifteen_minute = structure["timeframes"]["15M"]

    four_hour_bias = four_hour["bias"]
    one_hour_bias = one_hour["bias"]
    fifteen_minute_bias = fifteen_minute["bias"]

    # --------------------------------------------------------
    # HIGHER-TIMEFRAME ALIGNMENT
    # --------------------------------------------------------

    bullish_context = (
        four_hour_bias == "BULLISH"
        and one_hour_bias == "BULLISH"
    )

    bearish_context = (
        four_hour_bias == "BEARISH"
        and one_hour_bias == "BEARISH"
    )

    # --------------------------------------------------------
    # 15M LIQUIDITY
    # --------------------------------------------------------

    fifteen_minute_candles = snapshot.get("15M") or snapshot.get("M15") or []

    sweeps = analyze_liquidity(
        fifteen_minute_candles
    )

    # --------------------------------------------------------
    # 15M DISPLACEMENT
    # --------------------------------------------------------

    displacements = analyze_displacement(
        fifteen_minute_candles
    )

    # ========================================================
    # BULLISH SWEEP
    # ========================================================

    bullish_sweep = None

    for sweep in sweeps:

        if sweep["type"] == "BULLISH_SWEEP":
            bullish_sweep = sweep

    # ========================================================
    # BEARISH SWEEP
    # ========================================================

    bearish_sweep = None

    for sweep in sweeps:

        if sweep["type"] == "BEARISH_SWEEP":
            bearish_sweep = sweep

    # ========================================================
    # BULLISH DISPLACEMENT AFTER SWEEP
    # ========================================================

    bullish_displacement = None

    if bullish_sweep:

        sweep_candle = bullish_sweep["candle"]

        for displacement in displacements:

            if (
                displacement["type"]
                == "BULLISH_DISPLACEMENT"
                and displacement["candle"]
                > sweep_candle
            ):

                bullish_displacement = displacement

    # ========================================================
    # BEARISH DISPLACEMENT AFTER SWEEP
    # ========================================================

    bearish_displacement = None

    if bearish_sweep:

        sweep_candle = bearish_sweep["candle"]

        for displacement in displacements:

            if (
                displacement["type"]
                == "BEARISH_DISPLACEMENT"
                and displacement["candle"]
                > sweep_candle
            ):

                bearish_displacement = displacement

    # ========================================================
    # BULLISH CONDITIONS
    # ========================================================

    bullish_sweep_confirmed = (
        bullish_sweep is not None
        and bullish_sweep["strength"]
        in ["STRONG", "MODERATE"]
    )

    bullish_displacement_confirmed = (
        bullish_displacement is not None
        and bullish_displacement["strength"]
        in ["VERY_STRONG", "STRONG"]
    )

    # ========================================================
    # BEARISH CONDITIONS
    # ========================================================

    bearish_sweep_confirmed = (
        bearish_sweep is not None
        and bearish_sweep["strength"]
        in ["STRONG", "MODERATE"]
    )

    bearish_displacement_confirmed = (
        bearish_displacement is not None
        and bearish_displacement["strength"]
        in ["VERY_STRONG", "STRONG"]
    )

    # ========================================================
    # FINAL SETUP DECISION
    # ========================================================

    setup_direction = "NONE"
    setup_status = "NO_VALID_SETUP"

    # --------------------------------------------------------
    # LONG
    # --------------------------------------------------------

    if (
        bullish_context
        and fifteen_minute_bias == "BULLISH"
        and bullish_sweep_confirmed
        and bullish_displacement_confirmed
    ):

        setup_direction = "LONG"
        setup_status = "POTENTIAL_LONG"

    # --------------------------------------------------------
    # SHORT
    # --------------------------------------------------------

    elif (
        bearish_context
        and fifteen_minute_bias == "BEARISH"
        and bearish_sweep_confirmed
        and bearish_displacement_confirmed
    ):

        setup_direction = "SHORT"
        setup_status = "POTENTIAL_SHORT"

    # ========================================================
    # RESULT
    # ========================================================

    return {

        "market": snapshot["market"],

        "current_price":
            snapshot["5M"][-1]["close"],  # latest 5M close = most recent price (entry timeframe)

        "four_hour_bias":
            four_hour_bias,

        "four_hour_confidence":
            four_hour["confidence"],

        "one_hour_bias":
            one_hour_bias,

        "one_hour_confidence":
            one_hour["confidence"],

        "fifteen_minute_bias":
            fifteen_minute_bias,

        "fifteen_minute_confidence":
            fifteen_minute["confidence"],

        "fifteen_minute_bos":
            fifteen_minute["bos"],

        "liquidity_sweep":
            bullish_sweep
            if bullish_sweep
            else bearish_sweep,

        "displacement":
            bullish_displacement
            if bullish_displacement
            else bearish_displacement,

        "setup_direction":
            setup_direction,

        "setup_status":
            setup_status
    }


# ============================================================
# REPORT
# ============================================================

def print_report(result):

    print("==========================================")
    print("       XAU/USD SETUP DETECTOR V2")
    print("==========================================")

    print(
        f"Market: {result['market']}"
    )

    print(
        f"Current Price: "
        f"{result['current_price']}"
    )

    # --------------------------------------------------------
    # 4H
    # --------------------------------------------------------

    print("\n=== 4H ===")

    print(
        f"Bias: "
        f"{result['four_hour_bias']}"
    )

    print(
        f"Confidence: "
        f"{result['four_hour_confidence']}"
    )

    # --------------------------------------------------------
    # 1H
    # --------------------------------------------------------

    print("\n=== 1H ===")

    print(
        f"Bias: "
        f"{result['one_hour_bias']}"
    )

    print(
        f"Confidence: "
        f"{result['one_hour_confidence']}"
    )

    # --------------------------------------------------------
    # 15M
    # --------------------------------------------------------

    print("\n=== 15M ===")

    print(
        f"Bias: "
        f"{result['fifteen_minute_bias']}"
    )

    print(
        f"Confidence: "
        f"{result['fifteen_minute_confidence']}"
    )

    print(
        f"BOS: "
        f"{result['fifteen_minute_bos']['type']}"
    )

    if result["fifteen_minute_bos"]["level"] is not None:

        print(
            f"BOS Level: "
            f"{result['fifteen_minute_bos']['level']}"
        )

    # --------------------------------------------------------
    # SWEEP
    # --------------------------------------------------------

    print("\n=== LIQUIDITY SWEEP ===")

    sweep = result["liquidity_sweep"]

    if sweep:

        print(
            f"Type: "
            f"{sweep['type']}"
        )

        print(
            f"Candle: "
            f"{sweep['candle']}"
        )

        print(
            f"Swept Level: "
            f"{sweep['swept_level']}"
        )

        print(
            f"Sweep Price: "
            f"{sweep['sweep_price']}"
        )

        print(
            f"Strength: "
            f"{sweep['strength']}"
        )

    else:

        print("No qualifying liquidity sweep.")

    # --------------------------------------------------------
    # DISPLACEMENT
    # --------------------------------------------------------

    print("\n=== DISPLACEMENT ===")

    displacement = result["displacement"]

    if displacement:

        print(
            f"Type: "
            f"{displacement['type']}"
        )

        print(
            f"Candle: "
            f"{displacement['candle']}"
        )

        print(
            f"Strength: "
            f"{displacement['strength']}"
        )

        print(
            f"Body Expansion: "
            f"{displacement['body_expansion']:.2f}x"
        )

    else:

        print("No qualifying displacement.")

    # --------------------------------------------------------
    # FINAL DECISION
    # --------------------------------------------------------

    print("\n=== SETUP DECISION ===")

    print(
        f"Direction: "
        f"{result['setup_direction']}"
    )

    print(
        f"Status: "
        f"{result['setup_status']}"
    )

    print("==========================================")


# ============================================================
# TEST
# ============================================================

if __name__ == "__main__":

    snapshot = get_market_snapshot()

    result = detect_setup(snapshot)

    print_report(result)