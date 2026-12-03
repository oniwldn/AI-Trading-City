# ============================================================
# AI TRADING CITY — TREND ALIGNMENT GATE V1
# ============================================================
#
# HARD RULE:
#
# 4H + 1H + 15M MUST ALL AGREE
#
# LONG:
#     4H BULLISH
#     1H BULLISH
#     15M BULLISH
#
# SHORT:
#     4H BEARISH
#     1H BEARISH
#     15M BEARISH
#
# If any timeframe disagrees:
#     NO TRADE
#
# This is a deterministic safety gate.
# The War Council cannot override it.
# ============================================================


# ============================================================
# TREND ALIGNMENT CHECK
# ============================================================

def check_trend_alignment(trend_4h, trend_1h, trend_15m):
    """
    Check whether the 4H, 1H and 15M trends all agree.

    Returns a dictionary containing:
        aligned
        direction
        reason
        trend_4h
        trend_1h
        trend_15m
    """

    # --------------------------------------------------------
    # Normalise input
    # --------------------------------------------------------

    trend_4h = str(trend_4h).upper().strip()
    trend_1h = str(trend_1h).upper().strip()
    trend_15m = str(trend_15m).upper().strip()

    # --------------------------------------------------------
    # ALL BULLISH
    # --------------------------------------------------------

    if (
        trend_4h == "BULLISH"
        and trend_1h == "BULLISH"
        and trend_15m == "BULLISH"
    ):

        return {
            "aligned": True,
            "direction": "LONG",
            "reason": "4H, 1H and 15M trends are all BULLISH.",
            "trend_4h": trend_4h,
            "trend_1h": trend_1h,
            "trend_15m": trend_15m,
        }

    # --------------------------------------------------------
    # ALL BEARISH
    # --------------------------------------------------------

    if (
        trend_4h == "BEARISH"
        and trend_1h == "BEARISH"
        and trend_15m == "BEARISH"
    ):

        return {
            "aligned": True,
            "direction": "SHORT",
            "reason": "4H, 1H and 15M trends are all BEARISH.",
            "trend_4h": trend_4h,
            "trend_1h": trend_1h,
            "trend_15m": trend_15m,
        }

    # --------------------------------------------------------
    # NOT ALIGNED
    # --------------------------------------------------------

    return {
        "aligned": False,
        "direction": None,
        "reason": (
            "Trend alignment failed. "
            "4H, 1H and 15M are not all pointing in the same direction."
        ),
        "trend_4h": trend_4h,
        "trend_1h": trend_1h,
        "trend_15m": trend_15m,
    }


# ============================================================
# TRADE PERMISSION
# ============================================================

def trade_permission(trend_4h, trend_1h, trend_15m):
    """
    Simple hard-gate interface.

    Returns:

        TRADE_ALLOWED
        or
        NO_TRADE
    """

    result = check_trend_alignment(
        trend_4h,
        trend_1h,
        trend_15m,
    )

    if result["aligned"]:
        return "TRADE_ALLOWED"

    return "NO_TRADE"


# ============================================================
# HUMAN-READABLE REPORT
# ============================================================

def print_alignment_report(result):
    """
    Print a readable Trend Alignment Gate report.
    """

    print()
    print("=" * 60)
    print("AI TRADING CITY — TREND ALIGNMENT GATE")
    print("=" * 60)

    print()

    print(f"4H TREND: {result['trend_4h']}")
    print(f"1H TREND: {result['trend_1h']}")
    print(f"15M TREND: {result['trend_15m']}")

    print()

    if result["aligned"]:

        print("ALIGNMENT: PASS")
        print(f"DIRECTION: {result['direction']}")
        print("TRADE PERMISSION: TRADE_ALLOWED")

    else:

        print("ALIGNMENT: FAILED")
        print("DIRECTION: NONE")
        print("TRADE PERMISSION: NO_TRADE")

    print()

    print(f"REASON: {result['reason']}")

    print()
    print("=" * 60)


# ============================================================
# TESTS
# ============================================================

if __name__ == "__main__":

    print()
    print("AI TRADING CITY — TREND ALIGNMENT GATE V1")
    print()

    # --------------------------------------------------------
    # TEST 1 — ALL BULLISH
    # --------------------------------------------------------

    print("TEST 1 — ALL BULLISH")

    result = check_trend_alignment(
        "BULLISH",
        "BULLISH",
        "BULLISH",
    )

    print_alignment_report(result)

    # --------------------------------------------------------
    # TEST 2 — ALL BEARISH
    # --------------------------------------------------------

    print("TEST 2 — ALL BEARISH")

    result = check_trend_alignment(
        "BEARISH",
        "BEARISH",
        "BEARISH",
    )

    print_alignment_report(result)

    # --------------------------------------------------------
    # TEST 3 — MIXED
    # --------------------------------------------------------

    print("TEST 3 — MIXED TRENDS")

    result = check_trend_alignment(
        "BULLISH",
        "BULLISH",
        "BEARISH",
    )

    print_alignment_report(result)

    # --------------------------------------------------------
    # TEST 4 — ANOTHER MIXED EXAMPLE
    # --------------------------------------------------------

    print("TEST 4 — MIXED TRENDS")

    result = check_trend_alignment(
        "BEARISH",
        "BULLISH",
        "BEARISH",
    )

    print_alignment_report(result)

    print()
    print("ALL TREND ALIGNMENT TESTS COMPLETE.")