"""Draw-on-Liquidity (DOL) map for the R8 + Andy-trades redesign.

Structure-agnostic plumbing: this module only *marks levels*.  It
does not decide direction, entries, targets or variants — those are
held for the revised design (Andy's provided-trade structure primary,
12 Dec 2026).

Levels marked, with priority (lower = stronger DOL candidate):
  1  Session extremes (Asia/London/New York high/low, current and
     most-recent completed) and PDH/PDL (+ previous-day equilibrium
     as context).  Andy's charts: 7/9 targets are Asia High/PDH.
  2  Untapped 4H/1H swing highs/lows, equal highs/lows (EQH/EQL),
     PWH/PWL, PMH/PML, PQH/PQL, all-time high/low (available
     daily history), round numbers every 500 (Andy 18 Dec 2026
     extended levels; extension targets/stacked/origins, never
     the normal-day nearest target).
  3  Unfilled 4H/1H FVG edges.
  NWOG/NDOG opening-gap edges (13 Dec video blend) are marked as
  context/confluence only — never DOL targets unless Andy approves.

As-of / no-lookahead: only candles closed by ``now`` are read
(agents.magnets.closed_candles), a swing is only marked once its
right-hand confirmation candles have closed, "untapped" is judged
only on candles after the swing formed and up to ``now``, and a
session extreme uses only closed candles inside that session window.

Demo/paper only.  Building this map never records a trade.
"""

from __future__ import annotations

from datetime import datetime, time as dtime, timedelta
from zoneinfo import ZoneInfo

from agents.fvg_detector import detect_fvgs
from agents.key_level_engine import (
    calculate_atr,
    detect_local_highs,
    detect_local_lows,
)
from agents.magnets import closed_candles, snapshot_now
from agents.r8v2_config import DEFAULT_R8V2_CONFIG

BRISBANE = ZoneInfo("Australia/Brisbane")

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


def _level(label, kind, side, price, priority, source, formed_at=None,
           lower=None, upper=None, untapped=True, extra=None):
    price = _float(price)
    if price is None:
        return None
    level = {
        "id": f"{label}:{price:.5f}",
        "label": label,
        "kind": kind,          # SESSION / PREV_DAY / SWING / EQ / HTF_FVG
        "side": side,          # HIGH (liquidity above) / LOW (below)
        "price": price,
        "lower": _float(lower, price),
        "upper": _float(upper, price),
        "priority": priority,
        "source": source,
        "formed_at": formed_at.isoformat() if formed_at else None,
        "untapped": bool(untapped),
    }
    if extra:
        level.update(extra)
    return level


def _session_windows(now_brisbane):
    """(name, start, end, current) for current + last completed
    window of each session, Brisbane time."""
    windows = []
    for name, start_t, end_t in _SESSIONS:
        found_current = None
        found_completed = None
        for offset in (0, -1, -2, -3):
            day = now_brisbane.date() + timedelta(days=offset)
            start = datetime.combine(day, start_t, tzinfo=BRISBANE)
            end_day = day if end_t > start_t else day + timedelta(days=1)
            end = datetime.combine(end_day, end_t, tzinfo=BRISBANE)
            if start <= now_brisbane < end and found_current is None:
                found_current = (name, start, end, True)
            elif end <= now_brisbane and found_completed is None:
                found_completed = (name, start, end, False)
        if found_current:
            windows.append(found_current)
        if found_completed:
            windows.append(found_completed)
    return windows


def _session_levels(candles_5m, now):
    levels = []
    now_brisbane = now.astimezone(BRISBANE)
    for name, start, end, current in _session_windows(now_brisbane):
        rows = [
            row for row in candles_5m
            if row.get("_start") is not None
            and start <= row["_start"].astimezone(BRISBANE) < end
        ]
        if not rows:
            continue
        tag = "CURRENT" if current else "PREV"
        source = (
            f"{name.title()} session {start.strftime('%a %d %b %H:%M')}"
            f"-{end.strftime('%H:%M')} Brisbane"
            + (" (in progress, closed candles only)" if current else "")
        )
        # A current session extreme is by construction the extreme
        # so far; it is "untapped" until price trades through it,
        # which extends it.  A completed extreme is untapped if no
        # later closed candle traded through it.
        after = [
            row for row in candles_5m
            if row.get("_start") is not None
            and row["_start"].astimezone(BRISBANE) >= end
        ]
        high = max(row["high"] for row in rows)
        low = min(row["low"] for row in rows)
        levels.append(_level(
            f"{name} HIGH" if not current else f"{name} HIGH (SO FAR)",
            "SESSION", "HIGH", high, 1, source,
            formed_at=start, untapped=not any(r["high"] > high for r in after),
            extra={"session": name, "current": current, "tag": tag},
        ))
        levels.append(_level(
            f"{name} LOW" if not current else f"{name} LOW (SO FAR)",
            "SESSION", "LOW", low, 1, source,
            formed_at=start, untapped=not any(r["low"] < low for r in after),
            extra={"session": name, "current": current, "tag": tag},
        ))
    return [lv for lv in levels if lv]


def _previous_day_levels(daily, now):
    today = now.astimezone(BRISBANE).date()
    dated = [
        (row["_start"].astimezone(BRISBANE).date(), row)
        for row in daily if row.get("_start") is not None
    ]
    prior = [(day, row) for day, row in dated if day < today]
    levels = []
    if not prior:
        return levels
    last_day, last_row = prior[-1]
    source = f"Previous day {last_day.isoformat()} (Brisbane)"
    levels.append(_level("PDH", "PREV_DAY", "HIGH", last_row["high"], 1,
                         source, formed_at=last_row.get("_start")))
    levels.append(_level("PDL", "PREV_DAY", "LOW", last_row["low"], 1,
                         source, formed_at=last_row.get("_start")))
    equilibrium = (last_row["high"] + last_row["low"]) / 2.0
    levels.append(_level("PD-EQ", "PREV_DAY", "EQ", equilibrium, 1,
                         source + " equilibrium PD-EQ bias context (below=LONG bias, above=SHORT; logging only)",
                         formed_at=last_row.get("_start")))
    monday = today - timedelta(days=today.weekday())
    prior_week = [row for day, row in prior
                  if monday - timedelta(days=7) <= day < monday]
    if len(prior_week) >= 3:
        levels.append(_level(
            "PWH", "PREV_DAY", "HIGH",
            max(r["high"] for r in prior_week), 2,
            "Previous week (Brisbane)"))
        levels.append(_level(
            "PWL", "PREV_DAY", "LOW",
            min(r["low"] for r in prior_week), 2,
            "Previous week (Brisbane)"))
    return [lv for lv in levels if lv]


def _extended_levels(daily, now, price):
    """PMH/PML, PQH/PQL, ATH/ATL, round numbers (Andy 18 Dec).

    Prior completed month/quarter from Brisbane-dated daily
    candles; all-time from available daily history before today
    (feed depth ~300 daily candles, so 'available history', not
    literal all-time).  Untapped judged on later daily candles.
    Round numbers every 500 within 3000pts of price; side is
    HIGH above price / LOW below (liquidity magnet either way).
    """
    today = now.astimezone(BRISBANE).date()
    dated = sorted(
        ((row["_start"].astimezone(BRISBANE).date(), row)
         for row in daily if row.get("_start") is not None),
        key=lambda item: item[0])
    prior = [(day, row) for day, row in dated if day < today]
    levels = []
    if prior:
        def period_levels(label, rows, source):
            if not rows:
                return
            high = max(r["high"] for _, r in rows)
            low = min(r["low"] for _, r in rows)
            last_day = rows[-1][0]
            after = [r for day, r in prior if day > last_day]
            levels.append(_level(
                f"{label}H", "EXTENDED", "HIGH", high, 2, source,
                untapped=not any(r["high"] > high for r in after)))
            levels.append(_level(
                f"{label}L", "EXTENDED", "LOW", low, 2, source,
                untapped=not any(r["low"] < low for r in after)))
        month_start = today.replace(day=1)
        prev_month_end = month_start - timedelta(days=1)
        prev_month_start = prev_month_end.replace(day=1)
        period_levels(
            "PM",
            [(d, r) for d, r in prior
             if prev_month_start <= d <= prev_month_end],
            f"Previous month {prev_month_start:%Y-%m} (Brisbane)")
        quarter = (today.month - 1) // 3
        q_start_month = quarter * 3 + 1
        q_start = today.replace(month=q_start_month, day=1)
        prev_q_end = q_start - timedelta(days=1)
        prev_q_start_month = ((prev_q_end.month - 1) // 3) * 3 + 1
        prev_q_start = prev_q_end.replace(
            month=prev_q_start_month, day=1)
        period_levels(
            "PQ",
            [(d, r) for d, r in prior
             if prev_q_start <= d <= prev_q_end],
            f"Previous quarter from {prev_q_start.isoformat()} (Brisbane)")
        ath = max(r["high"] for _, r in prior)
        atl = min(r["low"] for _, r in prior)
        levels.append(_level(
            "ATH", "EXTENDED", "HIGH", ath, 2,
            f"All-time high, available daily history "
            f"({prior[0][0].isoformat()}..{prior[-1][0].isoformat()})"))
        levels.append(_level(
            "ATL", "EXTENDED", "LOW", atl, 2,
            f"All-time low, available daily history "
            f"({prior[0][0].isoformat()}..{prior[-1][0].isoformat()})"))
    if price is not None:
        base = int(price // 500) * 500
        for offset in range(-3000, 3500, 500):
            level_price = float(base + offset)
            if level_price <= 0 or abs(level_price - price) < 1.0:
                continue
            levels.append(_level(
                f"ROUND {level_price:,.0f}", "ROUND",
                "HIGH" if level_price > price else "LOW",
                level_price, 2,
                "Round number (500s), Andy 18 Dec 2026"))
    return [lv for lv in levels if lv]


def _swing_levels(timeframe, candles, config):
    """Untapped swing highs/lows + EQH/EQL clusters for one TF."""
    levels = []
    if len(candles) < config.swing_left + config.swing_right + 1:
        return levels
    atr = calculate_atr(candles)
    highs = detect_local_highs(
        candles, config.swing_left, config.swing_right, timeframe)
    lows = detect_local_lows(
        candles, config.swing_left, config.swing_right, timeframe)

    # Suffix extremes: untapped judged only on candles after the
    # swing candle, all closed by `now` (closed_candles upstream).
    suffix_high = [None] * (len(candles) + 1)
    suffix_low = [None] * (len(candles) + 1)
    for idx in range(len(candles) - 1, -1, -1):
        suffix_high[idx] = candles[idx]["high"] if suffix_high[idx + 1] is None \
            else max(candles[idx]["high"], suffix_high[idx + 1])
        suffix_low[idx] = candles[idx]["low"] if suffix_low[idx + 1] is None \
            else min(candles[idx]["low"], suffix_low[idx + 1])

    def untapped(point, side):
        after = point.index + 1
        if after >= len(candles):
            return True
        if side == "HIGH":
            return suffix_high[after] <= point.price
        return suffix_low[after] >= point.price

    for points, side in ((highs, "HIGH"), (lows, "LOW")):
        for point in points:
            if not untapped(point, side):
                continue
            formed = candles[point.index].get("_start")
            levels.append(_level(
                f"{timeframe} SWING {side}", "SWING", side, point.price, 2,
                f"Untapped {timeframe} swing {side.lower()}",
                formed_at=formed,
                extra={"timeframe": timeframe, "index": point.index},
            ))
        # Equal highs/lows: clusters of swing points within
        # tolerance, at least eq_min_touches, still untapped.
        tolerance = config.eq_tolerance_atr_1h * atr if atr > 0 else 0.0
        if tolerance > 0:
            ordered = sorted(points, key=lambda p: p.price)
            cluster = []
            clusters = []
            for point in ordered:
                if cluster and point.price - cluster[-1].price > tolerance:
                    clusters.append(cluster)
                    cluster = []
                cluster.append(point)
            if cluster:
                clusters.append(cluster)
            for group in clusters:
                if len(group) < config.eq_min_touches:
                    continue
                # Liquidity rests beyond the extreme touch.
                extreme = (max(p.price for p in group) if side == "HIGH"
                           else min(p.price for p in group))
                probe = max(group, key=lambda p: p.index)
                if not untapped(
                        type("P", (), {"index": probe.index,
                                       "price": extreme})(), side):
                    continue
                levels.append(_level(
                    "EQH" if side == "HIGH" else "EQL", "EQ", side,
                    extreme, 2,
                    f"{len(group)} equal {timeframe} "
                    f"{'highs' if side == 'HIGH' else 'lows'}",
                    formed_at=candles[probe.index].get("_start"),
                    lower=min(p.price for p in group),
                    upper=max(p.price for p in group),
                    extra={"timeframe": timeframe,
                           "touches": len(group)},
                ))
    return [lv for lv in levels if lv]


def _htf_fvg_levels(timeframe, candles, config):
    """Unfilled (no close through far edge) HTF FVG edges."""
    levels = []
    if len(candles) < 3:
        return levels
    atr = calculate_atr(candles)
    min_size = config.htf_fvg_min_atr * atr if atr > 0 else 0.0
    for fvg in detect_fvgs(candles):
        if fvg["size"] < min_size:
            continue
        index = fvg["candle"] - 1  # formation candle (third)
        lower, upper = fvg["lower_bound"], fvg["upper_bound"]
        bullish = fvg["type"] == "BULLISH_FVG"
        filled = any(
            (row["close"] < lower if bullish else row["close"] > upper)
            for row in candles[index + 1:]
        )
        if filled:
            continue
        # The DOL edge is the far edge in the gap's direction:
        # bullish gap above price draws up to its upper edge, and
        # its lower edge is the entry-zone side.  Mark both edges
        # with the zone so either use is possible downstream.
        levels.append(_level(
            f"{timeframe} FVG {'HIGH' if bullish else 'LOW'}",
            "HTF_FVG", "HIGH" if bullish else "LOW",
            upper if bullish else lower, 3,
            f"Unfilled {timeframe} {'bullish' if bullish else 'bearish'} FVG",
            formed_at=candles[index].get("_start"),
            lower=lower, upper=upper,
            extra={"timeframe": timeframe, "fvg_type": fvg["type"],
                   "size": fvg["size"], "index": index},
        ))
    return [lv for lv in levels if lv]


def _opening_gap_levels(daily, now):
    """NWOG/NDOG edges from daily opens/closes (context only).

    NDOG: prior daily close -> latest daily open.  NWOG: last
    daily close before this week's Monday -> Monday open.  Edges
    marked HIGH/LOW so stacked-confluence counting can see them;
    kind OPENING_GAP keeps them out of target selection.
    """
    today = now.astimezone(BRISBANE).date()
    dated = sorted(
        ((row["_start"].astimezone(BRISBANE).date(), row)
         for row in daily if row.get("_start") is not None),
        key=lambda item: item[0])
    levels = []

    def add(label, prior_close, open_price, source):
        if prior_close is None or open_price is None:
            return
        if abs(open_price - prior_close) < 1.0:
            return
        high, low = max(prior_close, open_price), min(prior_close, open_price)
        levels.append(_level(f"{label} HIGH", "OPENING_GAP", "HIGH",
                             high, 2, source, lower=low, upper=high,
                             extra={"gap_points": high - low}))
        levels.append(_level(f"{label} LOW", "OPENING_GAP", "LOW",
                             low, 2, source, lower=low, upper=high,
                             extra={"gap_points": high - low}))

    if len(dated) >= 2:
        add("NDOG", dated[-2][1]["close"], dated[-1][1]["open"],
            "New day opening gap (prior close -> latest daily open; context only)")
    monday = today - timedelta(days=today.weekday())
    this_week = [row for day, row in dated if day >= monday]
    prior_week = [row for day, row in dated if day < monday]
    if this_week and prior_week:
        add("NWOG", prior_week[-1]["close"], this_week[0]["open"],
            "New week opening gap (prior week close -> Monday open; context only)")
    return [lv for lv in levels if lv]


def build_dol_map(snapshot, now=None, config=DEFAULT_R8V2_CONFIG):
    """Build the DOL map for one tower snapshot as of ``now``.

    Returns a JSON-friendly dict: all ``levels`` sorted by price,
    ``above``/``below`` relative to current price (priority then
    nearest first, capped for display), ``nearest_above`` /
    ``nearest_below`` DOL candidates, and ATR context.  EQ levels
    (previous-day equilibrium) are context and appear in ``levels``
    but are never nearest-DOL candidates.
    """
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    evaluated_at = snapshot_now(snapshot, now)
    current = snapshot.get("current_price")
    price = _float(current.get("bid")) if isinstance(current, dict) \
        else _float(current)

    daily = closed_candles(snapshot.get("Daily") or [], "Daily", evaluated_at)
    four_hour = closed_candles(
        snapshot.get("4H") or [], "4H", evaluated_at
    )[-config.swing_lookback_4h:]
    one_hour = closed_candles(
        snapshot.get("1H") or [], "1H", evaluated_at
    )[-config.swing_lookback_1h:]
    candles_5m = closed_candles(snapshot.get("5M") or [], "5M", evaluated_at)
    candles_15m = closed_candles(
        snapshot.get("15M") or snapshot.get("M15") or [], "15M", evaluated_at)

    levels = []
    levels.extend(_session_levels(candles_5m, evaluated_at))
    levels.extend(_previous_day_levels(daily, evaluated_at))
    levels.extend(_extended_levels(daily, evaluated_at, price))
    levels.extend(_swing_levels("4H", four_hour, config))
    levels.extend(_swing_levels("1H", one_hour, config))
    levels.extend(_htf_fvg_levels("4H", four_hour, config))
    levels.extend(_htf_fvg_levels("1H", one_hour, config))
    levels.extend(_opening_gap_levels(daily, evaluated_at))

    # De-duplicate identical label+price (e.g. Asia High == PDH is
    # kept as two labels at one price only if labels differ).
    seen = set()
    unique = []
    for level in levels:
        key = (level["label"], round(level["price"], 5))
        if key in seen:
            continue
        seen.add(key)
        unique.append(level)
    levels = unique

    for level in levels:
        if price is None:
            level["relation"] = "UNKNOWN"
            level["distance"] = None
        elif level["price"] > price:
            level["relation"] = "ABOVE"
            level["distance"] = level["price"] - price
        elif level["price"] < price:
            level["relation"] = "BELOW"
            level["distance"] = price - level["price"]
        else:
            level["relation"] = "AT"
            level["distance"] = 0.0

    def candidates(relation, side):
        rows = [
            lv for lv in levels
            if lv["relation"] == relation and lv["side"] == side
            and lv["untapped"]
        ]
        rows.sort(key=lambda lv: (lv["priority"], lv["distance"]))
        return rows

    above = candidates("ABOVE", "HIGH")
    below = candidates("BELOW", "LOW")
    # Origin candidates: marked levels on the other side (a low
    # below price for a long sequence, a high above for a short).
    origins_below = [
        lv for lv in levels
        if lv["relation"] in ("BELOW", "AT") and lv["side"] == "LOW"
    ]
    origins_above = [
        lv for lv in levels
        if lv["relation"] in ("ABOVE", "AT") and lv["side"] == "HIGH"
    ]
    origins_below.sort(key=lambda lv: (lv["priority"], lv["distance"] or 0))
    origins_above.sort(key=lambda lv: (lv["priority"], lv["distance"] or 0))

    levels.sort(key=lambda lv: lv["price"])
    # H14 PD-EQ indicator (13 Dec 2026, logging/display only):
    # below PD-EQ bias LONG, above bias SHORT.  Never a gate/target.
    pd_eq = {"available": False, "pdh": None, "pdl": None,
             "pd_eq": None, "pd_range_points": None,
             "current_price": price,
             "price_minus_pd_eq_points": None,
             "price_minus_pd_eq_fraction_of_pd_range": None,
             "bias": None}
    for lv in levels:
        if lv["label"] == "PDH":
            pd_eq["pdh"] = lv["price"]
        elif lv["label"] == "PDL":
            pd_eq["pdl"] = lv["price"]
        elif lv["label"] == "PD-EQ":
            pd_eq["pd_eq"] = lv["price"]
    if pd_eq["pd_eq"] is not None and price is not None:
        pd_range = (pd_eq["pdh"] - pd_eq["pdl"]
                    if pd_eq["pdh"] is not None
                    and pd_eq["pdl"] is not None else None)
        pd_eq.update({
            "available": True, "pd_range_points": pd_range,
            "price_minus_pd_eq_points": price - pd_eq["pd_eq"],
            "price_minus_pd_eq_fraction_of_pd_range": (
                (price - pd_eq["pd_eq"]) / pd_range if pd_range else None),
            "bias": ("LONG" if price < pd_eq["pd_eq"] else
                     "SHORT" if price > pd_eq["pd_eq"] else "NEUTRAL"),
        })
    opening_gaps = [lv for lv in levels if lv["kind"] == "OPENING_GAP"]
    return {
        "pd_eq": pd_eq,
        "opening_gaps": opening_gaps,
        "levels": levels,
        "above": above[: config.display_per_side],
        "below": below[: config.display_per_side],
        "nearest_above": above[0] if above else None,
        "nearest_below": below[0] if below else None,
        "origins_below": origins_below[: config.display_per_side],
        "origins_above": origins_above[: config.display_per_side],
        "current_price": price,
        "atr": {
            "Daily": calculate_atr(daily),
            "4H": calculate_atr(four_hour),
            "1H": calculate_atr(one_hour),
            "15M": calculate_atr(candles_15m),
        },
        "evaluated_at": evaluated_at.isoformat(),
        "summary": (
            f"{len(levels)} DOL levels marked; nearest above "
            f"{above[0]['label'] + ' ' + format(above[0]['price'], '.2f') if above else 'none'}, "
            f"nearest below "
            f"{below[0]['label'] + ' ' + format(below[0]['price'], '.2f') if below else 'none'}."
        ),
    }
