# NQ AI Trading System
# Setup Engine V2.1
#
# Central decision engine.
#
# Strategy:
# 4H + 1H alignment
#        ↓
# Price interacting with HTF supply / demand
#        ↓
# 5M reaction
#        ↓
# Sweep / Displacement / FVG confirmation
#        ↓
# Standard entry OR optional FVG retest
#
# Simulation only.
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
from fvg_detector import analyze_fvgs
from fvg_retest import analyze_fvg_retests


# ============================================================
# SETTINGS
# ============================================================

# Allows price to move slightly beyond the HTF zone while
# still considering the price to be interacting with it.
ZONE_BUFFER = 25


# ============================================================
# ZONE HELPERS
# ============================================================

def price_interacting_with_zone(price, zone):

    if not zone:
        return False

    zone_low = zone.get("low")
    zone_high = zone.get("high")

    if zone_low is None or zone_high is None:
        return False

    return (
        price >= zone_low - ZONE_BUFFER
        and price <= zone_high + ZONE_BUFFER
    )


def find_active_htf_zone(price, four_hour_zone, one_hour_zone, direction):

    zones = [
        ("4H", four_hour_zone),
        ("1H", one_hour_zone)
    ]

    matching_zones = []

    for timeframe, zone in zones:

        if not zone:
            continue

        zone_type = zone.get("type")

        if direction == "LONG" and zone_type != "DEMAND":
            continue

        if direction == "SHORT" and zone_type != "SUPPLY":
            continue

        if price_interacting_with_zone(price, zone):
            matching_zones.append(
                {
                    "timeframe": timeframe,
                    "zone": zone
                }
            )

    if not matching_zones:
        return None

    # Prefer the 1H zone because it is the more precise
    # execution-area zone.
    for match in matching_zones:

        if match["timeframe"] == "1H":
            return match

    return matching_zones[0]


# ============================================================
# SETUP ENGINE
# ============================================================

def build_setup(snapshot):

    # --------------------------------------------------------
    # MARKET STRUCTURE
    # --------------------------------------------------------

    structure = analyze_market(snapshot)

    four_hour = structure["timeframes"]["4H"]
    one_hour = structure["timeframes"]["1H"]
    five_minute = structure["timeframes"]["5M"]

    four_hour_bias = four_hour["bias"]
    one_hour_bias = one_hour["bias"]
    five_minute_bias = five_minute["bias"]

    overall_bias = structure["overall_bias"]

    # --------------------------------------------------------
    # 5M DATA
    # --------------------------------------------------------

    candles = snapshot["5M"]
    current_price = candles[-1]["close"]

    # --------------------------------------------------------
    # SUPPLY / DEMAND ZONES
    # --------------------------------------------------------

    four_hour_zone = four_hour.get("zone")
    one_hour_zone = one_hour.get("zone")
    five_minute_zone = five_minute.get("zone")

    # --------------------------------------------------------
    # LIQUIDITY
    # --------------------------------------------------------

    sweeps = analyze_liquidity(candles)

    bullish_sweep = None
    bearish_sweep = None

    for sweep in sweeps:

        if sweep["type"] == "BULLISH_SWEEP":
            bullish_sweep = sweep

        elif sweep["type"] == "BEARISH_SWEEP":
            bearish_sweep = sweep

    # --------------------------------------------------------
    # DISPLACEMENT
    # --------------------------------------------------------

    displacements = analyze_displacement(candles)

    bullish_displacement = None
    bearish_displacement = None

    for displacement in displacements:

        if displacement["type"] == "BULLISH_DISPLACEMENT":
            bullish_displacement = displacement

        elif displacement["type"] == "BEARISH_DISPLACEMENT":
            bearish_displacement = displacement

    # --------------------------------------------------------
    # FVG
    # --------------------------------------------------------

    fvgs = analyze_fvgs(candles)

    bullish_fvg = None
    bearish_fvg = None

    for fvg in fvgs:

        if fvg["type"] == "BULLISH_FVG":
            bullish_fvg = fvg

        elif fvg["type"] == "BEARISH_FVG":
            bearish_fvg = fvg

    # --------------------------------------------------------
    # FVG RETEST
    #
    # Optional confirmation only.
    # It NEVER blocks a valid setup.
    # --------------------------------------------------------

    fvg_retests = analyze_fvg_retests(candles)

    bullish_fvg_retest = None
    bearish_fvg_retest = None

    for retest in fvg_retests:

        if retest["type"] == "BULLISH_FVG_RETEST":
            bullish_fvg_retest = retest

        elif retest["type"] == "BEARISH_FVG_RETEST":
            bearish_fvg_retest = retest

    # ========================================================
    # HTF STRUCTURE
    # ========================================================

    bullish_structure = (
        four_hour_bias == "BULLISH"
        and one_hour_bias == "BULLISH"
    )

    bearish_structure = (
        four_hour_bias == "BEARISH"
        and one_hour_bias == "BEARISH"
    )

    # ========================================================
    # ACTIVE HTF ZONE
    # ========================================================

    bullish_active_zone = None
    bearish_active_zone = None

    if bullish_structure:

        bullish_active_zone = find_active_htf_zone(
            current_price,
            four_hour_zone,
            one_hour_zone,
            "LONG"
        )

    if bearish_structure:

        bearish_active_zone = find_active_htf_zone(
            current_price,
            four_hour_zone,
            one_hour_zone,
            "SHORT"
        )

    bullish_zone_confirmed = bullish_active_zone is not None
    bearish_zone_confirmed = bearish_active_zone is not None

    # ========================================================
    # BULLISH CONFIRMATIONS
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

    bullish_fvg_confirmed = (
        bullish_fvg is not None
    )

    bullish_retest_confirmed = (
        bullish_fvg_retest is not None
        and bullish_fvg_retest["rejection"]
    )

    # ========================================================
    # BEARISH CONFIRMATIONS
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

    bearish_fvg_confirmed = (
        bearish_fvg is not None
    )

    bearish_retest_confirmed = (
        bearish_fvg_retest is not None
        and bearish_fvg_retest["rejection"]
    )

    # ========================================================
    # CONFIRMATION COUNTS
    #
    # A valid setup requires:
    #
    # 1. HTF alignment
    # 2. Price interacting with HTF zone
    # 3. At least TWO supporting confirmations
    #
    # FVG retest is NOT part of this count.
    # ========================================================

    bullish_confirmations = sum([
        bullish_sweep_confirmed,
        bullish_displacement_confirmed,
        bullish_fvg_confirmed
    ])

    bearish_confirmations = sum([
        bearish_sweep_confirmed,
        bearish_displacement_confirmed,
        bearish_fvg_confirmed
    ])

    bullish_valid_setup = (
        bullish_structure
        and bullish_zone_confirmed
        and bullish_confirmations >= 2
    )

    bearish_valid_setup = (
        bearish_structure
        and bearish_zone_confirmed
        and bearish_confirmations >= 2
    )

    # ========================================================
    # SETUP QUALITY
    # ========================================================

    direction = "NONE"
    status = "NO_SETUP"
    action = "WAIT"

    setup_type = "NONE"
    setup_quality = "NONE"

    active_zone = None

    # --------------------------------------------------------
    # BULLISH SETUP
    # --------------------------------------------------------

    if bullish_valid_setup:

        direction = "LONG"

        active_zone = bullish_active_zone

        if bullish_retest_confirmed:

            setup_type = "FVG_RETEST"
            setup_quality = "HIGH"

        elif (
            bullish_sweep_confirmed
            and bullish_displacement_confirmed
        ):

            setup_type = "LIQUIDITY_SWEEP"
            setup_quality = "HIGH"

        elif bullish_displacement_confirmed:

            setup_type = "ZONE_DISPLACEMENT"
            setup_quality = "GOOD"

        else:

            setup_type = "ZONE_CONFIRMATION"
            setup_quality = "GOOD"

        status = "POTENTIAL_LONG_ENTRY"
        action = "READY_FOR_ENTRY_VALIDATION"

    # --------------------------------------------------------
    # BEARISH SETUP
    # --------------------------------------------------------

    elif bearish_valid_setup:

        direction = "SHORT"

        active_zone = bearish_active_zone

        if bearish_retest_confirmed:

            setup_type = "FVG_RETEST"
            setup_quality = "HIGH"

        elif (
            bearish_sweep_confirmed
            and bearish_displacement_confirmed
        ):

            setup_type = "LIQUIDITY_SWEEP"
            setup_quality = "HIGH"

        elif bearish_displacement_confirmed:

            setup_type = "ZONE_DISPLACEMENT"
            setup_quality = "GOOD"

        else:

            setup_type = "ZONE_CONFIRMATION"
            setup_quality = "GOOD"

        status = "POTENTIAL_SHORT_ENTRY"
        action = "READY_FOR_ENTRY_VALIDATION"

    # --------------------------------------------------------
    # ALIGNED BUT NOT AT A ZONE
    # --------------------------------------------------------

    elif bullish_structure and not bullish_zone_confirmed:

        direction = "LONG"
        status = "WAITING_FOR_ZONE"
        action = "WAIT"

    elif bearish_structure and not bearish_zone_confirmed:

        direction = "SHORT"
        status = "WAITING_FOR_ZONE"
        action = "WAIT"

    # --------------------------------------------------------
    # AT ZONE BUT NOT ENOUGH CONFIRMATION
    # --------------------------------------------------------

    elif bullish_structure and bullish_zone_confirmed:

        direction = "LONG"
        active_zone = bullish_active_zone
        status = "INSUFFICIENT_CONFIRMATION"
        action = "WAIT"

    elif bearish_structure and bearish_zone_confirmed:

        direction = "SHORT"
        active_zone = bearish_active_zone
        status = "INSUFFICIENT_CONFIRMATION"
        action = "WAIT"

    # --------------------------------------------------------
    # MIXED MARKET
    # --------------------------------------------------------

    else:

        direction = "NONE"
        status = "NO_ALIGNED_SETUP"
        action = "WAIT"

    # ========================================================
    # RETURN RESULT
    # ========================================================

    return {

        "market": snapshot["market"],

        "current_price": current_price,

        "overall_bias": overall_bias,

        "four_hour_bias": four_hour_bias,
        "four_hour_confidence": four_hour["confidence"],
        "four_hour_zone": four_hour_zone,

        "one_hour_bias": one_hour_bias,
        "one_hour_confidence": one_hour["confidence"],
        "one_hour_zone": one_hour_zone,

        "five_minute_bias": five_minute_bias,
        "five_minute_confidence": five_minute["confidence"],
        "five_minute_zone": five_minute_zone,

        "active_zone": active_zone,
        "zone_confirmed": (
            bullish_zone_confirmed
            if bullish_structure
            else bearish_zone_confirmed
        ),

        "liquidity_sweep": (
            bullish_sweep
            if bullish_structure
            else bearish_sweep
        ),

        "displacement": (
            bullish_displacement
            if bullish_structure
            else bearish_displacement
        ),

        "fvg": (
            bullish_fvg
            if bullish_structure
            else bearish_fvg
        ),

        "fvg_retest": (
            bullish_fvg_retest
            if bullish_structure
            else bearish_fvg_retest
        ),

        "bullish_confirmations": bullish_confirmations,
        "bearish_confirmations": bearish_confirmations,

        "fvg_retest_confirmed": (
            bullish_retest_confirmed
            if bullish_structure
            else bearish_retest_confirmed
        ),

        "direction": direction,

        "setup_type": setup_type,

        "setup_quality": setup_quality,

        "status": status,

        "action": action
    }


# ============================================================
# REPORT
# ============================================================

def print_report(result):

    print("==========================================")
    print("        NAS100 AI SETUP ENGINE V2.1")
    print("==========================================")

    print(f"Market: {result['market']}")
    print(f"Current Price: {result['current_price']}")

    # --------------------------------------------------------
    # MARKET STRUCTURE
    # --------------------------------------------------------

    print("\n=== MARKET STRUCTURE ===")

    print(f"Overall Bias: {result['overall_bias']}")

    print(
        f"4H: "
        f"{result['four_hour_bias']} "
        f"({result['four_hour_confidence']})"
    )

    print(
        f"1H: "
        f"{result['one_hour_bias']} "
        f"({result['one_hour_confidence']})"
    )

    print(
        f"5M: "
        f"{result['five_minute_bias']} "
        f"({result['five_minute_confidence']})"
    )

    # --------------------------------------------------------
    # ZONES
    # --------------------------------------------------------

    print("\n=== SUPPLY / DEMAND ZONES ===")

    print(f"4H Zone: {result['four_hour_zone']}")
    print(f"1H Zone: {result['one_hour_zone']}")
    print(f"5M Zone: {result['five_minute_zone']}")

    if result["active_zone"]:

        print(
            f"Active Zone: "
            f"{result['active_zone']['timeframe']}"
        )

        print(
            f"Zone Type: "
            f"{result['active_zone']['zone']['type']}"
        )

        print(
            f"Zone Range: "
            f"{result['active_zone']['zone']['low']} - "
            f"{result['active_zone']['zone']['high']}"
        )

    else:

        print("Active Zone: NONE")

    print(
        f"Zone Confirmed: "
        f"{result['zone_confirmed']}"
    )

    # --------------------------------------------------------
    # LIQUIDITY
    # --------------------------------------------------------

    print("\n=== LIQUIDITY SWEEP ===")

    sweep = result["liquidity_sweep"]

    if sweep:

        print(f"Type: {sweep['type']}")
        print(f"Strength: {sweep['strength']}")
        print(f"Candle: {sweep['candle']}")

    else:

        print("Not confirmed.")

    # --------------------------------------------------------
    # DISPLACEMENT
    # --------------------------------------------------------

    print("\n=== DISPLACEMENT ===")

    displacement = result["displacement"]

    if displacement:

        print(f"Type: {displacement['type']}")
        print(f"Strength: {displacement['strength']}")
        print(f"Candle: {displacement['candle']}")

    else:

        print("Not confirmed.")

    # --------------------------------------------------------
    # FVG
    # --------------------------------------------------------

    print("\n=== FVG ===")

    fvg = result["fvg"]

    if fvg:

        print(f"Type: {fvg['type']}")

        print(
            f"Range: "
            f"{fvg['lower_bound']} - "
            f"{fvg['upper_bound']}"
        )

        print(f"Size: {fvg['size']}")
        print(f"Strength: {fvg['strength']}")

    else:

        print("No FVG confirmed.")

    # --------------------------------------------------------
    # FVG RETEST
    # --------------------------------------------------------

    print("\n=== FVG RETEST ===")

    retest = result["fvg_retest"]

    if retest:

        print(f"Type: {retest['type']}")
        print(f"Candle: {retest['candle']}")
        print(f"Rejection: {retest['rejection']}")
        print("Role: OPTIONAL CONFIRMATION")

    else:

        print("No retest yet.")
        print("Role: OPTIONAL - NOT REQUIRED")

    # --------------------------------------------------------
    # CONFIRMATIONS
    # --------------------------------------------------------

    print("\n=== CONFIRMATION ===")

    print(
        f"Bullish Confirmations: "
        f"{result['bullish_confirmations']}"
    )

    print(
        f"Bearish Confirmations: "
        f"{result['bearish_confirmations']}"
    )

    # --------------------------------------------------------
    # FINAL STATE
    # --------------------------------------------------------

    print("\n==========================================")
    print("             FINAL DECISION")
    print("==========================================")

    print(f"Direction: {result['direction']}")
    print(f"Setup Type: {result['setup_type']}")
    print(f"Setup Quality: {result['setup_quality']}")
    print(f"Status: {result['status']}")
    print(f"Action: {result['action']}")

    print("==========================================")


# ============================================================
# TEST
# ============================================================

if __name__ == "__main__":

    snapshot = get_market_snapshot()

    result = build_setup(snapshot)

    print_report(result)