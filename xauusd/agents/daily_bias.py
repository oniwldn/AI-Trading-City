"""
AI Trading City — Daily bias (Andy 2026-12-04).

Andy's read, in his words: use the 4H timeframe to see what price
is doing on a wider scale — which direction price is heading,
whether price is close to any previous swing high or swing low,
or whether it just filled an unfilled previous high or low —
then the same read on the 1H chart. That trend decides the bias.

The bias decides the direction the city looks for. Trend setups
only form WITH the bias; a clear opposing bias blocks them. A
neutral bias (no clear read) does not block on its own — the old
trend gate already fails when 4H/1H disagree, so a neutral bias
almost never coexists with a passing trend gate. Rejection setups
keep their documented exception (a rejection at a key level can
fire against the bias, because the level itself is the thesis);
break-and-retest setups must be WITH the bias.

HIGH VOLUME (Andy): the 3 biggest lines of the volume profile's
price area, usually a group of 3 lines next to each other — the
high-volume cluster around POC. See execution.indicators
compute_volume_profile "top_lines".

EMA (Andy): if the EMA lines have crossed, that usually indicates
price is switching direction. A recent cross in the trade's
direction confirms it; a cloud trending against the trade argues
against it. See execution.indicators compute_ema_cloud "flip".

Simulation only. Does NOT place trades.
"""


# ============================================================
# HELPERS
# ============================================================

def safe_float(value, default=None):

    try:

        return float(value)

    except (TypeError, ValueError):

        return default


def _direction_from_bias(bias):

    if bias == "BULLISH":
        return "LONG"

    if bias == "BEARISH":
        return "SHORT"

    return "NEUTRAL"


def _nearest_swing(swings, current_price):

    """Nearest swing to price: {"price", "distance"} or None."""

    best = None

    for swing in swings or []:

        if not isinstance(swing, dict):
            continue

        price = safe_float(swing.get("price"))

        if price is None or current_price is None:
            continue

        distance = abs(price - current_price)

        if best is None or distance < best["distance"]:
            best = {"price": price, "distance": distance}

    return best


def _filled_previous_extreme(swings, candles):
    """Did price just fill an unfilled previous high/low?

    The previous swing extreme is the one before the latest. It
    is UNFILLED while it sits above the latest swing high (or
    below the latest swing low) — price never came back to it.
    It is FILLED when a candle after the latest swing's formation
    trades through it. A previous extreme that the latest swing
    already exceeded is not "unfilled" — it was taken out by the
    trend itself, so it is never flagged.
    """

    filled = {"high": False, "low": False}

    ordered = sorted(
        [s for s in (swings or []) if isinstance(s, dict)],
        key=lambda s: s.get("index", -1),
    )

    if len(ordered) < 2 or not candles:
        return filled

    previous = ordered[-2]
    latest = ordered[-1]

    prev_index = previous.get("index", -1)
    latest_index = latest.get("index", -1)
    prev_price = safe_float(previous.get("price"))
    latest_price = safe_float(latest.get("price"))

    if prev_price is None or latest_price is None:
        return filled

    if prev_index is None or latest_index is None:
        return filled

    for candle in candles[latest_index + 1:]:

        if not isinstance(candle, dict):
            continue

        high = safe_float(candle.get("high"))
        low = safe_float(candle.get("low"))

        if (
            prev_price > latest_price
            and high is not None
            and high > prev_price
        ):
            filled["high"] = True

        if (
            prev_price < latest_price
            and low is not None
            and low < prev_price
        ):
            filled["low"] = True

    return filled


def _read_timeframe(name, tf_data, candles, current_price, guard_points):
    """One timeframe's read: direction, near swing, filled level."""

    if not isinstance(tf_data, dict):
        tf_data = {}

    direction = _direction_from_bias(tf_data.get("bias"))

    near_high = _nearest_swing(
        tf_data.get("swing_highs"), current_price,
    )

    near_low = _nearest_swing(
        tf_data.get("swing_lows"), current_price,
    )

    near_swing = None

    for side, swing in (("HIGH", near_high), ("LOW", near_low)):

        if swing is None:
            continue

        if (
            near_swing is None
            or swing["distance"] < near_swing["distance"]
        ):
            near_swing = {"side": side, **swing}

    near = (
        near_swing is not None
        and near_swing["distance"] <= guard_points
    )

    filled_high = _filled_previous_extreme(
        tf_data.get("swing_highs"), candles,
    )

    filled_low = _filled_previous_extreme(
        tf_data.get("swing_lows"), candles,
    )

    return {
        "timeframe": name,
        "direction": direction,
        "confidence": tf_data.get("confidence", "UNKNOWN"),
        "near_swing": near_swing,
        "near_swing_within_guard": near,
        "filled_previous_high": filled_high["high"],
        "filled_previous_low": filled_low["low"],
    }


# ============================================================
# DAILY BIAS
# ============================================================

def compute_daily_bias(snapshot, structure, guard_points=100):
    """Andy's bias read: 4H first (the wider picture), then the
    same read on 1H. The trend of the two decides the bias.

    Returns {
        "direction": "LONG" | "SHORT" | "NEUTRAL",
        "confidence": "HIGH" | "MEDIUM" | "LOW",
        "4H": {...}, "1H": {...}, "reason": str,
    }.
    """

    current_price = None

    if isinstance(structure, dict):
        current_price = safe_float(structure.get("current_price"))

    if current_price is None and isinstance(snapshot, dict):
        current_price = safe_float(
            (snapshot.get("current_price") or {}).get("bid")
            if isinstance(snapshot.get("current_price"), dict)
            else snapshot.get("current_price")
        )

    four_hour = _read_timeframe(
        "4H",
        (structure or {}).get("4H", {}),
        (snapshot or {}).get("4H") or [],
        current_price,
        guard_points,
    )

    one_hour = _read_timeframe(
        "1H",
        (structure or {}).get("1H", {}),
        (snapshot or {}).get("1H") or [],
        current_price,
        guard_points,
    )

    dir_4h = four_hour["direction"]
    dir_1h = one_hour["direction"]

    if dir_4h != "NEUTRAL" and dir_4h == dir_1h:

        direction = dir_4h

        confidence = (
            "HIGH"
            if four_hour["confidence"] in ("HIGH", "MEDIUM")
            and one_hour["confidence"] in ("HIGH", "MEDIUM")
            else "MEDIUM"
        )

        reason = (
            f"4H and 1H both read {direction} — bias {direction}."
        )

    elif dir_4h != "NEUTRAL" and dir_1h == "NEUTRAL":

        direction = dir_4h
        confidence = "LOW"
        reason = f"4H reads {direction}, 1H has no read — bias {direction} (weak)."

    elif dir_1h != "NEUTRAL" and dir_4h == "NEUTRAL":

        direction = dir_1h
        confidence = "LOW"
        reason = f"1H reads {direction}, 4H has no read — bias {direction} (weak)."

    else:

        direction = "NEUTRAL"
        confidence = "LOW"
        reason = "4H and 1H do not agree — no clear bias."

    return {
        "direction": direction,
        "confidence": confidence,
        "4H": four_hour,
        "1H": one_hour,
        "reason": reason,
    }
