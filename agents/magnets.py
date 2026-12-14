"""Magnet map for the blended R8 + Socrates strategy.

Socrates marks daily/4H levels price has returned to more than once;
R8 calls the same kind of level a Draw on Liquidity.  This module
makes that idea countable, exactly as approved in the 12 Dec 2026
design:

* Daily (120 closed candles) and 4H (300 closed candles) swing
  highs/lows are clustered with the existing key-level tolerances.
* A pivot magnet needs at least two touches, at least five bars
  apart on its own timeframe.  Its centre is the median touch price
  (the "happy middle"); wicks do not drag the centre around.
* Previous-day/week highs and lows and completed Asia/London/New
  York session extremes are structural magnets.  A live session
  extreme is never included.
* Overlapping magnets merge.  The nearest magnet on each side is
  the only origin/target candidate; four per side are kept for
  display.

Display/analysis only in Phase 1: building this map never records a
trade and never changes the legacy decision path.
"""

from __future__ import annotations

from datetime import datetime, time as dtime, timedelta, timezone
from statistics import median
from zoneinfo import ZoneInfo

from agents.blend_config import DEFAULT_BLEND_CONFIG
from agents.key_level_engine import (
    TIMEFRAMES,
    calculate_atr,
    calculate_importance,
    cluster_points,
    detect_local_highs,
    detect_local_lows,
    measure_high_reaction,
    measure_low_reaction,
)

BRISBANE = ZoneInfo("Australia/Brisbane")

_TIMEFRAME_MINUTES = {
    "Daily": 24 * 60,
    "4H": 4 * 60,
    "1H": 60,
    "M30": 30,
    "15M": 15,
    "M15": 15,
    "5M": 5,
    "1M": 1,
    "M1": 1,
}

# Completed-session extremes.  New York is one session here (the
# design's structural list), even though the indicators panel splits
# it into NYAM/NYPM for display.
_SESSIONS = (
    ("ASIA", dtime(9, 0), dtime(18, 0)),
    ("LONDON", dtime(18, 0), dtime(0, 30)),
    ("NEW YORK", dtime(0, 30), dtime(7, 0)),
)


def _float(value, default=None):
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def parse_candle_time(value):
    """Candle timestamp -> aware UTC datetime, or None."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (TypeError, ValueError, OSError, OverflowError):
            return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    return None


def candle_start(candle):
    if not isinstance(candle, dict):
        return None
    # Backtest cache candles carry the parsed start; live feed
    # candles never do, so live behaviour is unchanged.
    parsed = parse_candle_time(candle.get("_start_dt"))
    if parsed is not None:
        return parsed
    for key in ("raw_timestamp", "utc_time", "time", "server_time", "brisbane_time"):
        parsed = parse_candle_time(candle.get(key))
        if parsed is not None:
            return parsed
    return None


def snapshot_now(snapshot, now=None):
    """Evaluation instant: explicit now, else snapshot timestamp."""
    parsed = parse_candle_time(now)
    if parsed is not None:
        return parsed
    if isinstance(snapshot, dict):
        parsed = parse_candle_time(snapshot.get("timestamp_utc"))
        if parsed is not None:
            return parsed
    return datetime.now(timezone.utc)


def closed_candles(candles, timeframe, now):
    """Well-formed candles that had closed by ``now``, oldest first.

    A candle carrying ``complete=False`` is excluded.  Otherwise the
    start time plus the timeframe duration decides.  Candles without
    a usable timestamp are kept only when no evaluation time can be
    applied to them by the caller; the blend sequence itself requires
    timestamps and filters those out separately.
    """
    minutes = _TIMEFRAME_MINUTES.get(timeframe)
    rows = []
    for candle in candles or []:
        if not isinstance(candle, dict):
            continue
        if candle.get("complete") is False:
            continue
        values = [_float(candle.get(key)) for key in ("open", "high", "low", "close")]
        if None in values:
            continue
        open_, high, low, close = values
        if min(values) <= 0 or high < low:
            continue
        start = candle_start(candle)
        if start is not None and minutes is not None and now is not None:
            if start + timedelta(minutes=minutes) > now:
                continue
        row = dict(candle)
        row.update(
            {
                "open": open_,
                "high": high,
                "low": low,
                "close": close,
                "_start": start,
                "_close_time": (
                    start + timedelta(minutes=minutes)
                    if start is not None and minutes is not None
                    else None
                ),
            }
        )
        rows.append(row)
    rows.sort(key=lambda row: row["_start"] or datetime.min.replace(tzinfo=timezone.utc))
    return rows


def _current_price(snapshot):
    if not isinstance(snapshot, dict):
        return None
    current = snapshot.get("current_price")
    if isinstance(current, dict):
        return _float(current.get("bid"))
    return _float(current)


def _accepted_touches(points, config):
    """Cluster touches with the minimum bar separation applied."""
    accepted = []
    for point in sorted(points, key=lambda item: item.index):
        if accepted and point.index - accepted[-1].index < config.min_touch_separation_bars:
            continue
        accepted.append(point)
    return accepted


def _pivot_magnets(timeframe, candles, atr, config):
    if not candles or atr <= 0:
        return []
    settings = TIMEFRAMES[timeframe]
    points = detect_local_highs(
        candles, settings["left"], settings["right"], timeframe
    ) + detect_local_lows(candles, settings["left"], settings["right"], timeframe)
    if timeframe == "Daily":
        cluster_distance = config.daily_cluster_atr * atr
        half_width = config.daily_half_width_atr * atr
    else:
        cluster_distance = config.four_hour_cluster_atr * atr
        half_width = config.four_hour_half_width_atr * atr

    magnets = []
    for cluster in cluster_points(points, cluster_distance):
        touches = _accepted_touches(cluster, config)
        if len(touches) < config.min_touches:
            continue
        centre = median(point.price for point in touches)
        reactions = []
        for point in touches:
            if point.point_type == "HIGH":
                reactions.append(
                    measure_high_reaction(candles, point.index, point.price, atr)
                )
            else:
                reactions.append(
                    measure_low_reaction(candles, point.index, point.price, atr)
                )
        strong = sum(1 for reaction in reactions if reaction >= 1.0)
        recency = max(point.index for point in touches) / max(1, len(candles) - 1)
        importance = calculate_importance(
            len(touches),
            strong,
            max(reactions or [0.0]),
            sum(reactions) / len(reactions) if reactions else 0.0,
            recency,
        )
        magnets.append(
            {
                "label": f"{timeframe} pivot",
                "centre": centre,
                "lower": centre - half_width,
                "upper": centre + half_width,
                "timeframe": timeframe,
                "timeframes": [timeframe],
                "touches": len(touches),
                "touch_prices": [point.price for point in touches],
                "touch_indices": [point.index for point in touches],
                "importance": importance,
                "structural": False,
                "structural_labels": [],
                "atr": atr,
            }
        )
    return magnets


def _previous_levels(daily_candles, now):
    """PDH/PDL/PWH/PWL from closed daily candles (Brisbane dates)."""
    today = now.astimezone(BRISBANE).date()
    dated = [
        (row["_start"].astimezone(BRISBANE).date(), row)
        for row in daily_candles
        if row.get("_start") is not None
    ]
    prior = [(day, row) for day, row in dated if day < today]
    levels = []
    if not prior:
        return levels
    last_day, last_row = prior[-1]
    levels.append(("PDH", last_row["high"], last_day.isoformat()))
    levels.append(("PDL", last_row["low"], last_day.isoformat()))

    monday = today - timedelta(days=today.weekday())
    prior_week = [
        row
        for day, row in prior
        if monday - timedelta(days=7) <= day < monday
    ]
    if len(prior_week) >= 3:
        source = (
            f"{prior_week[0]['_start'].astimezone(BRISBANE).date().isoformat()} to "
            f"{prior_week[-1]['_start'].astimezone(BRISBANE).date().isoformat()}"
        )
        levels.append(("PWH", max(row["high"] for row in prior_week), source))
        levels.append(("PWL", min(row["low"] for row in prior_week), source))
    return levels


def _session_window(name, start_t, end_t, now_brisbane):
    """Most recent session window whose end is not in the future."""
    today = now_brisbane.date()
    for offset in (0, -1, -2):
        day = today + timedelta(days=offset)
        start = datetime.combine(day, start_t, tzinfo=BRISBANE)
        end_day = day if end_t > start_t else day + timedelta(days=1)
        end = datetime.combine(end_day, end_t, tzinfo=BRISBANE)
        if end <= now_brisbane:
            return start, end
    return None, None


def _completed_session_levels(candles_15m, now):
    """High/low of each session's most recent completed window."""
    now_brisbane = now.astimezone(BRISBANE)
    levels = []
    for name, start_t, end_t in _SESSIONS:
        start, end = _session_window(name, start_t, end_t, now_brisbane)
        if start is None:
            continue
        rows = [
            row
            for row in candles_15m
            if row.get("_start") is not None
            and start <= row["_start"].astimezone(BRISBANE) < end
        ]
        if not rows:
            continue
        source = f"{start.strftime('%a %d %b %H:%M')} to {end.strftime('%H:%M')} Brisbane"
        levels.append((f"{name} HIGH", max(row["high"] for row in rows), source))
        levels.append((f"{name} LOW", min(row["low"] for row in rows), source))
    return levels


def _structural_magnets(levels, half_width):
    magnets = []
    for label, price, source in levels:
        price = _float(price)
        if price is None:
            continue
        magnets.append(
            {
                "label": label,
                "centre": price,
                "lower": price - half_width,
                "upper": price + half_width,
                "timeframe": "STRUCTURAL",
                "timeframes": ["STRUCTURAL"],
                "touches": 1,
                "touch_prices": [price],
                "touch_indices": [],
                "importance": 45.0,
                "structural": True,
                "structural_labels": [label],
                "structural_source": source,
                "atr": None,
            }
        )
    return magnets


def _merge_magnets(magnets):
    """Merge structural levels into pivots, then overlapping zones."""
    pivots = [dict(item) for item in magnets if not item.get("structural")]
    structural = [dict(item) for item in magnets if item.get("structural")]

    remaining_structural = []
    for level in structural:
        host = None
        for pivot in pivots:
            if pivot["lower"] <= level["centre"] <= pivot["upper"]:
                if host is None or pivot["importance"] > host["importance"]:
                    host = pivot
        if host is None:
            remaining_structural.append(level)
            continue
        host["structural"] = True
        host["structural_labels"] = sorted(
            set(host.get("structural_labels") or []) | set(level["structural_labels"])
        )
        host["importance"] = min(100.0, host["importance"] + 10.0)
        host["label"] = f"{host['timeframe']} pivot + {'/'.join(host['structural_labels'])}"

    merged = []
    for magnet in sorted(pivots + remaining_structural, key=lambda item: item["centre"]):
        if merged and magnet["lower"] <= merged[-1]["upper"]:
            host = merged[-1]
            # Keep the higher-timeframe centre; widen to the union so
            # the merged zone still contains both original levels.
            host["lower"] = min(host["lower"], magnet["lower"])
            host["upper"] = max(host["upper"], magnet["upper"])
            if host["timeframe"] != "Daily" and magnet["timeframe"] == "Daily":
                host["centre"] = magnet["centre"]
                host["timeframe"] = "Daily"
            host["timeframes"] = sorted(
                set(host.get("timeframes") or []) | set(magnet.get("timeframes") or [])
            )
            host["touches"] = max(host["touches"], magnet["touches"])
            host["importance"] = min(
                100.0, max(host["importance"], magnet["importance"]) + 5.0
            )
            host["structural"] = bool(host.get("structural") or magnet.get("structural"))
            host["structural_labels"] = sorted(
                set(host.get("structural_labels") or [])
                | set(magnet.get("structural_labels") or [])
            )
            labels = [host["label"], magnet["label"]]
            host["label"] = " + ".join(dict.fromkeys(labels))
            continue
        merged.append(magnet)
    return merged


def build_magnet_map(snapshot, now=None, config=DEFAULT_BLEND_CONFIG):
    """Build the magnet map for one tower snapshot.

    Returns a JSON-friendly dict.  ``above``/``below`` are nearest
    first and capped for display; ``magnets`` is the full merged map
    sorted by centre.
    """
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    evaluated_at = snapshot_now(snapshot, now)
    current_price = _current_price(snapshot)

    daily = closed_candles(snapshot.get("Daily") or [], "Daily", evaluated_at)
    daily = daily[-config.daily_lookback :]
    four_hour = closed_candles(snapshot.get("4H") or [], "4H", evaluated_at)
    four_hour = four_hour[-config.four_hour_lookback :]
    candles_15m = closed_candles(
        snapshot.get("15M") or snapshot.get("M15") or [], "15M", evaluated_at
    )

    atr_daily = calculate_atr(daily)
    atr_4h = calculate_atr(four_hour)

    magnets = []
    magnets.extend(_pivot_magnets("Daily", daily, atr_daily, config))
    magnets.extend(_pivot_magnets("4H", four_hour, atr_4h, config))

    structural_half_width = (
        config.four_hour_half_width_atr * atr_4h
        if atr_4h > 0
        else config.daily_half_width_atr * atr_daily
    )
    structural_levels = _previous_levels(daily, evaluated_at)
    structural_levels.extend(_completed_session_levels(candles_15m, evaluated_at))
    magnets.extend(_structural_magnets(structural_levels, structural_half_width))
    magnets = _merge_magnets(magnets)

    # Rank: Daily above 4H above structural-only, then importance.
    timeframe_rank = {"Daily": 0, "4H": 1, "STRUCTURAL": 2}
    ranked = sorted(
        magnets,
        key=lambda item: (
            timeframe_rank.get(item.get("timeframe"), 3),
            -item.get("importance", 0.0),
        ),
    )
    for rank, magnet in enumerate(ranked, start=1):
        magnet["rank"] = rank
        magnet["id"] = (
            f"{magnet.get('timeframe')}:{magnet['centre']:.2f}:"
            f"{','.join(magnet.get('structural_labels') or [])}"
        )
        if current_price is None:
            magnet["side"] = "UNKNOWN"
            magnet["distance"] = None
        elif magnet["upper"] < current_price:
            magnet["side"] = "BELOW"
            magnet["distance"] = current_price - magnet["upper"]
        elif magnet["lower"] > current_price:
            magnet["side"] = "ABOVE"
            magnet["distance"] = magnet["lower"] - current_price
        else:
            magnet["side"] = "AT"
            magnet["distance"] = 0.0

    magnets.sort(key=lambda item: item["centre"])
    above = sorted(
        [item for item in magnets if item["side"] == "ABOVE"],
        key=lambda item: item["lower"],
    )[: config.display_per_side]
    below = sorted(
        [item for item in magnets if item["side"] == "BELOW"],
        key=lambda item: item["upper"],
        reverse=True,
    )[: config.display_per_side]
    at = [item for item in magnets if item["side"] == "AT"]

    return {
        "magnets": magnets,
        "above": above,
        "below": below,
        "at": at,
        "nearest_above": above[0] if above else None,
        "nearest_below": below[0] if below else None,
        "current_price": current_price,
        "atr": {"Daily": atr_daily, "4H": atr_4h},
        "evaluated_at": evaluated_at.isoformat(),
        "summary": (
            f"{len(magnets)} magnets mapped "
            f"({len(above)} above, {len(below)} below"
            f"{', price inside one' if at else ''})."
        ),
    }
