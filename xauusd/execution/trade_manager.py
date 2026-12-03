# NQ AI Trading System
# Trade Manager V3
#
# Structure-aware stop management.
#
# Simulation only.
# Does NOT place or modify live trades.


# ============================================================
# SETTINGS
# ============================================================

RISK_REWARD = 3

MINIMUM_R_MULTIPLE_FOR_TRAILING = 1.0

STOP_BUFFER = 5


# ============================================================
# PROFIT / R CALCULATION
# ============================================================

def calculate_r_multiple(entry_price, initial_stop, current_price, direction):

    risk_distance = abs(entry_price - initial_stop)

    if risk_distance <= 0:
        return 0

    if direction == "LONG":

        profit_distance = current_price - entry_price

    elif direction == "SHORT":

        profit_distance = entry_price - current_price

    else:

        return 0

    return profit_distance / risk_distance


# ============================================================
# STRUCTURE DETECTION
# ============================================================

def find_confirmed_higher_low(candles):

    if len(candles) < 3:
        return None

    # Look for a simple confirmed swing low:
    #
    # candle before > middle low
    # candle after  > middle low
    #
    # This means the middle candle formed a local low.

    for i in range(len(candles) - 2, 0, -1):

        previous_candle = candles[i - 1]
        candidate = candles[i]
        next_candle = candles[i + 1]

        if (
            candidate["low"] < previous_candle["low"]
            and candidate["low"] < next_candle["low"]
        ):

            return {
                "type": "HIGHER_LOW",
                "price": candidate["low"],
                "candle": i + 1
            }

    return None


def find_confirmed_lower_high(candles):

    if len(candles) < 3:
        return None

    # Look for a simple confirmed swing high.

    for i in range(len(candles) - 2, 0, -1):

        previous_candle = candles[i - 1]
        candidate = candles[i]
        next_candle = candles[i + 1]

        if (
            candidate["high"] > previous_candle["high"]
            and candidate["high"] > next_candle["high"]
        ):

            return {
                "type": "LOWER_HIGH",
                "price": candidate["high"],
                "candle": i + 1
            }

    return None


# ============================================================
# STRUCTURE-AWARE STOP
# ============================================================

def calculate_structure_stop(
    entry_price,
    initial_stop,
    current_price,
    direction,
    candles
):

    r_multiple = calculate_r_multiple(
        entry_price,
        initial_stop,
        current_price,
        direction
    )

    # --------------------------------------------------------
    # Do not trail before 1R.
    # --------------------------------------------------------

    if r_multiple < MINIMUM_R_MULTIPLE_FOR_TRAILING:

        return {
            "move_allowed": False,
            "new_stop": initial_stop,
            "reason": (
                f"Price has only reached "
                f"{r_multiple:.2f}R. "
                f"Waiting for 1R before considering "
                f"structure-based trailing."
            ),
            "structure": None
        }

    # --------------------------------------------------------
    # LONG
    # --------------------------------------------------------

    if direction == "LONG":

        higher_low = find_confirmed_higher_low(candles)

        if higher_low is None:

            return {
                "move_allowed": False,
                "new_stop": initial_stop,
                "reason": (
                    "Price has reached at least 1R, "
                    "but no confirmed higher low exists. "
                    "Stop remains unchanged."
                ),
                "structure": None
            }

        proposed_stop = (
            higher_low["price"] - STOP_BUFFER
        )

        # Stop may ONLY move upward on a long trade.

        if proposed_stop <= initial_stop:

            return {
                "move_allowed": False,
                "new_stop": initial_stop,
                "reason": (
                    "A higher low exists, but it does not "
                    "justify a higher stop yet."
                ),
                "structure": higher_low
            }

        if proposed_stop >= current_price:

            return {
                "move_allowed": False,
                "new_stop": initial_stop,
                "reason": (
                    "Proposed stop is not safely below "
                    "current price."
                ),
                "structure": higher_low
            }

        return {
            "move_allowed": True,
            "new_stop": proposed_stop,
            "reason": (
                "Confirmed higher low detected. "
                "Stop can move below the new structure."
            ),
            "structure": higher_low
        }

    # --------------------------------------------------------
    # SHORT
    # --------------------------------------------------------

    if direction == "SHORT":

        lower_high = find_confirmed_lower_high(candles)

        if lower_high is None:

            return {
                "move_allowed": False,
                "new_stop": initial_stop,
                "reason": (
                    "Price has reached at least 1R, "
                    "but no confirmed lower high exists. "
                    "Stop remains unchanged."
                ),
                "structure": None
            }

        proposed_stop = (
            lower_high["price"] + STOP_BUFFER
        )

        # Stop may ONLY move downward on a short trade.

        if proposed_stop >= initial_stop:

            return {
                "move_allowed": False,
                "new_stop": initial_stop,
                "reason": (
                    "A lower high exists, but it does not "
                    "justify a lower stop yet."
                ),
                "structure": lower_high
            }

        if proposed_stop <= current_price:

            return {
                "move_allowed": False,
                "new_stop": initial_stop,
                "reason": (
                    "Proposed stop is not safely above "
                    "current price."
                ),
                "structure": lower_high
            }

        return {
            "move_allowed": True,
            "new_stop": proposed_stop,
            "reason": (
                "Confirmed lower high detected. "
                "Stop can move above the new structure."
            ),
            "structure": lower_high
        }

    # --------------------------------------------------------
    # INVALID DIRECTION
    # --------------------------------------------------------

    return {
        "move_allowed": False,
        "new_stop": initial_stop,
        "reason": "Invalid trade direction.",
        "structure": None
    }


# ============================================================
# TARGET
# ============================================================

def calculate_target(
    entry_price,
    initial_stop,
    direction,
    risk_reward=RISK_REWARD
):

    risk_distance = abs(entry_price - initial_stop)

    if direction == "LONG":

        return entry_price + (
            risk_distance * risk_reward
        )

    if direction == "SHORT":

        return entry_price - (
            risk_distance * risk_reward
        )

    return None


# ============================================================
# TRADE MANAGEMENT
# ============================================================

def manage_trade(
    entry_price,
    initial_stop,
    current_stop,
    current_price,
    direction,
    candles
):

    target_price = calculate_target(
        entry_price,
        initial_stop,
        direction
    )

    r_multiple = calculate_r_multiple(
        entry_price,
        initial_stop,
        current_price,
        direction
    )

    structure_result = calculate_structure_stop(
        entry_price,
        initial_stop,
        current_price,
        direction,
        candles
    )

    proposed_stop = structure_result["new_stop"]

    # --------------------------------------------------------
    # NEVER ALLOW STOP TO MOVE BACKWARDS
    # --------------------------------------------------------

    if direction == "LONG":

        if proposed_stop < current_stop:
            proposed_stop = current_stop

    elif direction == "SHORT":

        if proposed_stop > current_stop:
            proposed_stop = current_stop

    return {
        "entry_price": entry_price,
        "initial_stop": initial_stop,
        "current_stop": current_stop,
        "proposed_stop": proposed_stop,
        "current_price": current_price,
        "target_price": target_price,
        "direction": direction,
        "r_multiple": round(r_multiple, 2),
        "move_allowed": (
            proposed_stop != current_stop
        ),
        "structure_confirmed": (
            structure_result["structure"] is not None
        ),
        "structure": structure_result["structure"],
        "reason": structure_result["reason"]
    }


# ============================================================
# REPORT
# ============================================================

def print_report(result):

    print("==========================================")
    print("          XAU/USD TRADE MANAGER V3")
    print("==========================================")

    print(f"Direction: {result['direction']}")
    print(f"Entry: {result['entry_price']}")
    print(f"Initial Stop: {result['initial_stop']}")
    print(f"Current Price: {result['current_price']}")

    print("\n=== TRADE PROGRESS ===")

    print(f"R Multiple: {result['r_multiple']}R")
    print(f"Target: {result['target_price']}")

    print("\n=== STRUCTURE ===")

    if result["structure"]:

        print(
            f"Structure: "
            f"{result['structure']['type']}"
        )

        print(
            f"Structure Price: "
            f"{result['structure']['price']}"
        )

        print(
            f"Structure Candle: "
            f"{result['structure']['candle']}"
        )

    else:

        print("Structure: NOT CONFIRMED")

    print("\n=== STOP MANAGEMENT ===")

    print(
        f"Current Stop: "
        f"{result['current_stop']}"
    )

    print(
        f"Proposed Stop: "
        f"{result['proposed_stop']}"
    )

    print(
        f"Move Allowed: "
        f"{result['move_allowed']}"
    )

    print(
        f"Reason: "
        f"{result['reason']}"
    )

    print("==========================================")


# ============================================================
# TEST
# ============================================================

if __name__ == "__main__":

    # --------------------------------------------------------
    # LONG TEST
    # --------------------------------------------------------

    test_candles = [

        {
            "open": 25000,
            "high": 25040,
            "low": 24950,
            "close": 25030
        },

        {
            "open": 25030,
            "high": 25100,
            "low": 25020,
            "close": 25090
        },

        {
            "open": 25090,
            "high": 25120,
            "low": 25050,
            "close": 25100
        },

        {
            "open": 25100,
            "high": 25110,
            "low": 25070,
            "close": 25090
        },

        {
            "open": 25090,
            "high": 25150,
            "low": 25080,
            "close": 25140
        }
    ]

    result = manage_trade(
        entry_price=25000,
        initial_stop=24950,
        current_stop=24950,
        current_price=25140,
        direction="LONG",
        candles=test_candles
    )

    print_report(result)