"""Blended R8 + Socrates state machine (Phases 1-2, 12 Dec 2026).

One setup, rebuilt statelessly from closed candles on every
evaluation:

    NO_BIAS -> ARMED -> SWEPT -> DISPLACED -> RETRACING
            -> TRIGGERED -> IN_TRADE -> COOLDOWN / CAPPED

Bias is Andy's 4H + 1H read and must agree (MEDIUM/HIGH) to enter.
The origin and target are the nearest magnets behind/ahead of price.
Entry requires the full sequence — sweep through the origin magnet
and close back, 15M displacement, retracement into the 15M FVG it
left (the FVG is entry/resistance context only, never a target),
then a fresh 5M displacement trigger beyond the FVG midpoint.
The target is the near edge of the nearest opposing magnet with a
1.5R floor; there is no fallback target and no skipping farther.

Warnings (confirmation hook, double pattern, EMA, volume, supply /
demand origin check) only affect the A/A+ label.  They never block.
The sequence, stop-width cap, min-R floor, daily cap, cooldown,
no-flip / recycled-target guards, session windows and news sit-out
are the setup definition itself.

Demo/paper only.  This module never places an order and never
records a trade; final_decision/app decide what an approved plan
means, and the city on/off switch still governs recording.
"""

from __future__ import annotations

from datetime import datetime, time as dtime, timedelta, timezone
from zoneinfo import ZoneInfo

from agents.blend_config import DEFAULT_BLEND_CONFIG
from agents.daily_bias import compute_daily_bias
from agents.displacement import detect_displacement
from agents.entry_validator import validate_blend_entry
from agents.fvg_detector import detect_fvgs
from agents.key_level_engine import calculate_atr
from agents.magnets import build_magnet_map, closed_candles, parse_candle_time, snapshot_now

BRISBANE = ZoneInfo("Australia/Brisbane")

_ENTRY_WINDOWS = (
    ("ASIA", dtime(9, 15), dtime(17, 45)),
    ("LONDON", dtime(18, 15), dtime(0, 15)),
)


def _float(value, default=None):
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _price_parts(snapshot):
    current = snapshot.get("current_price") if isinstance(snapshot, dict) else None
    if isinstance(current, dict):
        bid = _float(current.get("bid"))
        ask = _float(current.get("ask"), bid)
        spread = _float(current.get("spread"))
        if spread is None and bid is not None and ask is not None:
            spread = ask - bid
        return bid, ask, spread or 0.0
    bid = _float(current)
    return bid, bid, 0.0


def _is_gold(snapshot):
    text = " ".join(
        str(snapshot.get(key) or "") for key in ("symbol", "market", "source")
    ).upper()
    return "XAU" in text or "GOLD" in text


def _trading_day_start(now):
    """08:00 Brisbane start of the trading day containing ``now``.

    The London tail after midnight belongs to the day that started
    it.  Between 00:30 and 08:00 there is no active trading day;
    the next start is returned with ``active=False``.
    """
    local = now.astimezone(BRISBANE)
    today_start = datetime.combine(local.date(), dtime(8, 0), tzinfo=BRISBANE)
    if local >= today_start:
        return today_start, True
    if local.time() < dtime(0, 30):
        return today_start - timedelta(days=1), True
    return today_start, False


def _session_name(now):
    local = now.astimezone(BRISBANE)
    t = local.time()
    if dtime(9, 0) <= t < dtime(18, 0):
        return "ASIA"
    if t >= dtime(18, 0) or t < dtime(0, 30):
        return "LONDON"
    if dtime(0, 30) <= t < dtime(7, 0):
        return "NEW YORK"
    return "CLOSED"


def _session_key(now):
    """Identity of the Asia/London session containing ``now``."""
    local = now.astimezone(BRISBANE)
    name = _session_name(now)
    if name == "LONDON" and local.time() < dtime(0, 30):
        return f"LONDON:{(local.date() - timedelta(days=1)).isoformat()}"
    if name in ("ASIA", "LONDON"):
        return f"{name}:{local.date().isoformat()}"
    start, _active = _trading_day_start(now)
    return f"DAY:{start.date().isoformat()}"


def _entry_window(now):
    local = now.astimezone(BRISBANE)
    for name, start_t, end_t in _ENTRY_WINDOWS:
        if end_t > start_t:
            if start_t <= local.time() < end_t:
                return name
        elif local.time() >= start_t or local.time() < end_t:
            return name
    return None


def _row_time(row, *keys):
    for key in keys:
        parsed = parse_candle_time(row.get(key))
        if parsed is not None:
            return parsed
    return None


def _history_guards(rows, now, config):
    start, _active = _trading_day_start(now)
    day_end = start + timedelta(hours=16, minutes=30)
    opened_today = 0
    open_row = None
    latest_closed = None
    latest_closed_at = None
    stopped_this_session = []
    session_key = _session_key(now)

    for row in rows or []:
        if not isinstance(row, dict):
            continue
        opened = _row_time(row, "opened_at_utc", "opened_at_brisbane", "opened_at")
        if opened is not None and start <= opened.astimezone(BRISBANE) < day_end:
            opened_today += 1
        if str(row.get("status") or "").upper() == "OPEN":
            open_row = row
        closed = _row_time(row, "closed_at_utc", "closed_at_brisbane", "closed_at")
        if closed is not None and (latest_closed_at is None or closed > latest_closed_at):
            latest_closed = row
            latest_closed_at = closed
        outcome = _float(row.get("outcome_r"))
        stopped = (
            str(row.get("close_reason") or "").upper() == "STOP_HIT"
            or (outcome is not None and outcome < 0)
        )
        if stopped and closed is not None and _session_key(closed) == session_key:
            stopped_this_session.append(row)

    cooldown_until = None
    if latest_closed_at is not None:
        until = latest_closed_at + timedelta(minutes=config.cooldown_minutes)
        if now < until:
            cooldown_until = until
    return {
        "trades_today": opened_today,
        "open_row": open_row,
        "latest_closed": latest_closed,
        "cooldown_until": cooldown_until,
        "stopped_this_session": stopped_this_session,
        "trading_day_start": start,
    }


def _news_pause(events, now, config):
    for event in events or []:
        if not isinstance(event, dict):
            continue
        impact = str(event.get("impact") or "High")
        country = str(event.get("country") or "USD")
        if impact != "High" or country != "USD":
            continue
        when = parse_candle_time(event.get("when_utc") or event.get("when_brisbane"))
        if when is None:
            continue
        if when - timedelta(minutes=config.news_before_minutes) <= now <= when + timedelta(
            minutes=config.news_after_minutes
        ):
            return {
                "paused": True,
                "event": event.get("title") or "High-impact USD event",
                "when": when.isoformat(),
            }
    return {"paused": False, "event": None, "when": None}


def _normalise_confirmation(raw):
    """Phase 4 hook: breadth/dollar confirmation, warning-only.

    Phase 2 leaves this as an abstention unless the caller supplies
    a result (or a callable returning one).  It can only affect the
    A/A+ label; it never blocks a trade.
    """
    if callable(raw):
        try:
            raw = raw()
        except Exception:
            raw = None
    if isinstance(raw, dict):
        state = str(raw.get("state") or "ABSTAIN").upper()
        if state not in ("AGREE", "DISAGREE", "ABSTAIN"):
            state = "ABSTAIN"
        return {
            "state": state,
            "summary": raw.get("summary") or "Confirmation hook supplied no read.",
            "source": raw.get("source") or "caller",
        }
    return {
        "state": "ABSTAIN",
        "summary": "Confirmation not built yet (Phase 4) — abstains.",
        "source": "phase4-hook",
    }


def _warnings_from_indicators(direction, indicators, origin, target):
    warnings = []
    if not isinstance(indicators, dict) or direction not in ("LONG", "SHORT"):
        return warnings
    ema_trend = str((indicators.get("ema") or {}).get("trend") or "").upper()
    if (direction == "LONG" and ema_trend == "BEARISH") or (
        direction == "SHORT" and ema_trend == "BULLISH"
    ):
        warnings.append("EMA cloud against the trade")
    patterns = indicators.get("patterns") or {}
    if direction == "LONG" and patterns.get("top"):
        warnings.append("Double top warning against a long")
    if direction == "SHORT" and patterns.get("bottom"):
        warnings.append("Double bottom warning against a short")
    top_lines = (indicators.get("volume_profile") or {}).get("top_lines") or {}
    low, high = _float(top_lines.get("low")), _float(top_lines.get("high"))
    if low is not None and high is not None and origin and target:
        if direction == "LONG" and origin["centre"] < low < target["lower"]:
            warnings.append("High-volume cluster overhead")
        if direction == "SHORT" and target["upper"] < high < origin["centre"]:
            warnings.append("High-volume cluster below")
    return warnings


def _supply_demand_warning(direction, origin, zones):
    if not origin or direction not in ("LONG", "SHORT"):
        return None
    opposing = "SUPPLY" if direction == "LONG" else "DEMAND"
    for zone in zones or []:
        if not isinstance(zone, dict):
            continue
        if zone.get("type") != opposing or zone.get("flipped"):
            continue
        if zone.get("fresh") is False:
            continue
        low, high = _float(zone.get("low")), _float(zone.get("high"))
        if low is None or high is None:
            continue
        if low <= origin["centre"] <= high:
            return f"Origin magnet sits inside a fresh {opposing.lower()} zone"
    return None


def _origin_target(magnets, direction, price):
    if price is None or direction not in ("LONG", "SHORT"):
        return None, None
    ordered = sorted(magnets or [], key=lambda item: item["centre"])
    if direction == "LONG":
        origins = [item for item in ordered if item["upper"] <= price or item["lower"] <= price <= item["upper"]]
        targets = [item for item in ordered if item["lower"] > price]
        return (origins[-1] if origins else None, targets[0] if targets else None)
    origins = [item for item in ordered if item["lower"] >= price or item["lower"] <= price <= item["upper"]]
    targets = [item for item in ordered if item["upper"] < price]
    return (origins[0] if origins else None, targets[-1] if targets else None)


def _displacement_indices(candles, direction, config):
    wanted = "BULLISH_DISPLACEMENT" if direction == "LONG" else "BEARISH_DISPLACEMENT"
    found = {}
    for item in detect_displacement(
        candles,
        lookback=config.displacement_lookback,
        body_ratio_min=config.displacement_body_ratio,
        body_expansion_min=config.displacement_body_expansion,
    ):
        if item.get("type") != wanted:
            continue
        if item.get("body_ratio", 0) < config.displacement_body_ratio:
            continue
        if item.get("body_expansion", 0) < config.displacement_body_expansion:
            continue
        found[item["candle"] - 1] = item
    return found


def _find_sweeps(candles_15m, direction, origin, atr_15m, config, day_start):
    sweeps = []
    min_through = config.sweep_min_through_atr_15m * atr_15m
    for index, candle in enumerate(candles_15m):
        if candle.get("_start") is None or candle["_start"].astimezone(BRISBANE) < day_start:
            continue
        if direction == "LONG":
            if candle["low"] > origin["lower"] - min_through:
                continue
            if candle["close"] >= origin["upper"]:
                close_index = index
                extreme = candle["low"]
            elif index + 1 < len(candles_15m) and candles_15m[index + 1]["close"] >= origin["upper"]:
                # A close through the far edge on the sweep candle is
                # a break, not a sweep, even if the next candle
                # recovers.
                if candle["close"] < origin["lower"]:
                    continue
                close_index = index + 1
                extreme = min(candle["low"], candles_15m[index + 1]["low"])
            else:
                continue
        else:
            if candle["high"] < origin["upper"] + min_through:
                continue
            if candle["close"] <= origin["lower"]:
                close_index = index
                extreme = candle["high"]
            elif index + 1 < len(candles_15m) and candles_15m[index + 1]["close"] <= origin["lower"]:
                if candle["close"] > origin["upper"]:
                    continue
                close_index = index + 1
                extreme = max(candle["high"], candles_15m[index + 1]["high"])
            else:
                continue
        sweeps.append(
            {
                "index": index,
                "close_index": close_index,
                "extreme": extreme,
                "time": candle["_start"].isoformat(),
                "close_time": candles_15m[close_index]["_close_time"].isoformat()
                if candles_15m[close_index].get("_close_time")
                else None,
            }
        )
    return sweeps


def _sequence_candidate(
    sweep,
    candles_15m,
    candles_5m,
    direction,
    origin,
    target,
    atr_15m,
    config,
    disp_map_15m=None,
    disp_map_5m=None,
    fvgs_15m=None,
    fvgs_5m=None,
):
    """Replay one sweep candidate; return its furthest state."""
    result = {
        "state": "SWEPT",
        "sweep": sweep,
        "displacement": None,
        "fvg": None,
        "retracement": None,
        "trigger": None,
        "invalid_reason": None,
        "waiting_for": "15M displacement away from the origin magnet",
    }
    close_index = sweep["close_index"]

    # A 15M close through the origin far edge before displacement
    # means the level failed.
    disp_map = disp_map_15m if disp_map_15m is not None else _displacement_indices(candles_15m, direction, config)
    displacement_index = sweep.get("displacement_index")
    disp = disp_map.get(displacement_index) if displacement_index is not None else None
    deadline = close_index + config.sweep_to_displacement_bars
    search_from = close_index if config.displacement_same_candle else close_index + 1
    origin_fail_index = None
    for index in range(search_from, min(deadline, len(candles_15m) - 1) + 1):
        if displacement_index is not None:
            break
        candle = candles_15m[index]
        if (direction == "LONG" and candle["close"] < origin["lower"]) or (
            direction == "SHORT" and candle["close"] > origin["upper"]
        ):
            origin_fail_index = index
            break
        if index in disp_map:
            displacement_index = index
            disp = disp_map[index]
            break
    if displacement_index is None and config.allow_5m_displacement:
        # Relaxation (dev study): a 5M displacement candle with
        # the same body rules, closing inside the same window,
        # satisfies the leg.  The FVG/retracement legs still run
        # on 15M from the candle containing it.
        sweep_close = candles_15m[close_index].get("_close_time")
        window_end = None
        if sweep_close is not None:
            window_end = sweep_close + timedelta(
                minutes=15 * config.sweep_to_displacement_bars
            )
        fail_close = (
            candles_15m[origin_fail_index].get("_close_time")
            if origin_fail_index is not None
            else None
        )
        disp_5m = disp_map_5m if disp_map_5m is not None else _displacement_indices(candles_5m, direction, config)
        for index in sorted(disp_5m):
            candle = candles_5m[index]
            start, close_time = candle.get("_start"), candle.get("_close_time")
            if start is None or close_time is None or sweep_close is None:
                continue
            if close_time <= sweep_close or close_time > window_end:
                continue
            if fail_close is not None and close_time > fail_close:
                continue
            containing = close_index + 1
            for j in range(search_from, min(deadline, len(candles_15m) - 1) + 1):
                c15 = candles_15m[j]
                if c15.get("_start") and c15.get("_close_time") and c15["_start"] <= start < c15["_close_time"]:
                    containing = j
                    break
            displacement_index = min(containing, len(candles_15m) - 1)
            disp = {**disp_5m[index], "timeframe": "5M"}
            break
    if displacement_index is None:
        if origin_fail_index is not None:
            result.update(state="INVALID", invalid_reason="15M close through origin magnet — level failed")
        elif len(candles_15m) - 1 >= deadline:
            if config.sweep_to_displacement_bars == 4 and not config.allow_5m_displacement:
                reason = "No 15M displacement within 1 hour of the sweep"
            else:
                reason = (
                    f"No displacement within "
                    f"{15 * config.sweep_to_displacement_bars} minutes of the sweep"
                )
            result.update(state="INVALID", invalid_reason=reason)
        return result

    result["displacement"] = {
        **disp,
        "index": displacement_index,
        "time": candles_15m[displacement_index]["_start"].isoformat()
        if candles_15m[displacement_index].get("_start")
        else None,
    }
    result["state"] = "DISPLACED"
    result["waiting_for"] = "15M FVG left by the displacement leg"

    wanted_fvg = "BULLISH_FVG" if direction == "LONG" else "BEARISH_FVG"
    fvg = None
    for item in (fvgs_15m if fvgs_15m is not None else detect_fvgs(candles_15m)):
        formation_index = item["candle"] - 1
        if item.get("type") != wanted_fvg:
            continue
        if not (displacement_index <= formation_index <= displacement_index + 2):
            continue
        if item.get("size", 0) < config.fvg_min_atr_15m * atr_15m:
            continue
        if direction == "LONG" and item["lower_bound"] < origin["lower"]:
            continue
        if direction == "SHORT" and item["upper_bound"] > origin["upper"]:
            continue
        fvg = {**item, "index": formation_index, "midpoint": (item["lower_bound"] + item["upper_bound"]) / 2.0}
        break
    if fvg is None and config.allow_5m_fvg:
        # Relaxation 1 (design section 6): a 5M FVG left by the
        # displacement leg counts.  Same absolute minimum size;
        # formation must fall inside the displacement candle
        # through the next two 15M candles.  Retracement is then
        # scanned on 15M closes from the candle after displacement.
        leg_start = candles_15m[displacement_index].get("_start")
        leg_end_index = min(displacement_index + 2, len(candles_15m) - 1)
        leg_end = candles_15m[leg_end_index].get("_close_time")
        for item in (fvgs_5m if fvgs_5m is not None else detect_fvgs(candles_5m)):
            if item.get("type") != wanted_fvg:
                continue
            formation = candles_5m[item["candle"] - 1]
            formed_at = formation.get("_close_time")
            if formed_at is None or leg_start is None or leg_end is None:
                continue
            if not (leg_start < formed_at <= leg_end):
                continue
            if item.get("size", 0) < config.fvg_min_atr_15m * atr_15m:
                continue
            if direction == "LONG" and item["lower_bound"] < origin["lower"]:
                continue
            if direction == "SHORT" and item["upper_bound"] > origin["upper"]:
                continue
            fvg = {
                **item,
                "index": displacement_index,
                "timeframe": "5M",
                "midpoint": (item["lower_bound"] + item["upper_bound"]) / 2.0,
            }
            break
    if fvg is None:
        if len(candles_15m) - 1 >= displacement_index + 2:
            result.update(state="INVALID", invalid_reason="Displacement left no qualifying 15M FVG")
        return result
    result["fvg"] = fvg
    result["waiting_for"] = "Retracement at least 25% into the 15M FVG"

    retracement_index = None
    fvg_tolerance = config.fvg_close_through_tolerance_atr_15m * atr_15m
    retrace_deadline = displacement_index + config.displacement_to_retracement_bars
    scan_end = min(retrace_deadline, len(candles_15m) - 1)
    for index in range(fvg["index"] + 1, scan_end + 1):
        candle = candles_15m[index]
        if direction == "LONG":
            if candle["close"] < fvg["lower_bound"] - fvg_tolerance:
                result.update(state="INVALID", invalid_reason="15M close through the FVG far edge — FVG failed")
                return result
            if target is not None and candle["high"] >= target["lower"]:
                result.update(state="INVALID", invalid_reason="Price reached the target magnet without retracing — no chase")
                return result
            threshold = fvg["upper_bound"] - config.retracement_min_fraction * fvg["size"]
            if candle["low"] <= threshold:
                retracement_index = index
                break
        else:
            if candle["close"] > fvg["upper_bound"] + fvg_tolerance:
                result.update(state="INVALID", invalid_reason="15M close through the FVG far edge — FVG failed")
                return result
            if target is not None and candle["low"] <= target["upper"]:
                result.update(state="INVALID", invalid_reason="Price reached the target magnet without retracing — no chase")
                return result
            threshold = fvg["lower_bound"] + config.retracement_min_fraction * fvg["size"]
            if candle["high"] >= threshold:
                retracement_index = index
                break
    if retracement_index is None:
        if len(candles_15m) - 1 >= retrace_deadline:
            if config.displacement_to_retracement_bars == 12:
                reason = "No retracement into the FVG within 3 hours"
            else:
                reason = (
                    f"No retracement into the FVG within "
                    f"{15 * config.displacement_to_retracement_bars} minutes"
                )
            result.update(state="INVALID", invalid_reason=reason)
        return result

    result["state"] = "RETRACING"
    result["retracement"] = {
        "index": retracement_index,
        "time": candles_15m[retracement_index]["_start"].isoformat()
        if candles_15m[retracement_index].get("_start")
        else None,
    }
    result["waiting_for"] = "5M displacement trigger beyond the FVG midpoint"

    retrace_close = candles_15m[retracement_index].get("_close_time")
    trigger_deadline = (
        retrace_close + timedelta(minutes=15 * config.retracement_to_trigger_bars)
        if retrace_close
        else None
    )
    # The FVG must keep holding on 15M closes while we wait.
    fvg_failed_at = None
    for index in range(retracement_index, len(candles_15m)):
        candle = candles_15m[index]
        if direction == "LONG" and candle["close"] < fvg["lower_bound"] - fvg_tolerance:
            fvg_failed_at = candle.get("_close_time")
            break
        if direction == "SHORT" and candle["close"] > fvg["upper_bound"] + fvg_tolerance:
            fvg_failed_at = candle.get("_close_time")
            break

    trigger_map = disp_map_5m if disp_map_5m is not None else _displacement_indices(candles_5m, direction, config)
    for index in sorted(trigger_map):
        candle = candles_5m[index]
        start = candle.get("_start")
        close_time = candle.get("_close_time")
        if start is None or close_time is None:
            continue
        if retrace_close is not None and start < candles_15m[retracement_index]["_start"]:
            continue
        if trigger_deadline is not None and close_time > trigger_deadline:
            break
        if fvg_failed_at is not None and close_time > fvg_failed_at:
            break
        if direction == "LONG" and candle["close"] <= fvg["midpoint"]:
            continue
        if direction == "SHORT" and candle["close"] >= fvg["midpoint"]:
            continue
        result["trigger"] = {
            **trigger_map[index],
            "index": index,
            "time": start.isoformat(),
            "close_time": close_time.isoformat(),
            "close": candle["close"],
        }
        result["state"] = "TRIGGERED"
        result["waiting_for"] = "Entry checks (fresh trigger, floor, guards, news)"
        return result

    if fvg_failed_at is not None:
        result.update(state="INVALID", invalid_reason="15M close through the FVG far edge — FVG failed")
    elif trigger_deadline is not None and candles_15m and candles_15m[-1].get("_close_time") and candles_15m[-1]["_close_time"] >= trigger_deadline:
        result.update(state="INVALID", invalid_reason="No 5M trigger within 2 hours of the retracement")
    return result


def _guard_block(direction, origin, target, stopped_rows, atr_1h):
    """No-flip and recycled-target guards from stopped trades."""
    tolerance = max(
        (origin["upper"] - origin["lower"]) if origin else 0.0,
        0.25 * atr_1h if atr_1h else 0.0,
    )
    for row in stopped_rows or []:
        prior_direction = str(row.get("direction") or "").upper()
        prior_entry = _float(row.get("entry"))
        prior_stop = _float(row.get("stop"))
        prior_target = _float(row.get("target"))
        if (
            target is not None
            and prior_target is not None
            and abs(prior_target - (target["lower"] if direction == "LONG" else target["upper"])) <= tolerance
        ):
            return "Recycled target: that magnet was already the target of a stopped trade this session"
        if prior_direction and prior_direction != direction and origin is not None:
            if prior_entry is not None and prior_stop is not None:
                low = min(prior_entry, prior_stop) - tolerance
                high = max(prior_entry, prior_stop) + tolerance
                if low <= origin["centre"] <= high:
                    return "No opposite-direction trade at the same origin magnet this session"
    return None


def evaluate_blend(snapshot, context=None, config=DEFAULT_BLEND_CONFIG):
    """Evaluate the blend state machine for one tower snapshot."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    context = context if isinstance(context, dict) else {}
    now = snapshot_now(snapshot, context.get("now"))
    bid, ask, spread = _price_parts(snapshot)
    price = bid if bid is not None else ask

    magnet_map = context.get("magnet_map") or build_magnet_map(snapshot, now=now, config=config)
    structure = context.get("structure")
    if structure is None:
        try:
            from agents.market_structure import analyze_market

            structure = analyze_market(snapshot)
        except Exception:
            structure = {}
    guard_points = 15 if _is_gold(snapshot) else 100
    bias = context.get("bias") or compute_daily_bias(snapshot, structure, guard_points)
    direction = bias.get("direction") if bias.get("direction") in ("LONG", "SHORT") else None
    tradeable_bias = bool(
        direction and bias.get("confidence") in ("MEDIUM", "HIGH")
    )
    if config.bias_mode in ("4h", "either"):
        # Relaxation (dev study): the 4H read alone is tradeable
        # ("4h"); "either" also accepts the 1H read when the 4H
        # has none.  Default "agree" never reaches here.
        dir_4h = (bias.get("4H") or {}).get("direction")
        dir_1h = (bias.get("1H") or {}).get("direction")
        chosen = dir_4h if dir_4h in ("LONG", "SHORT") else None
        if chosen is None and config.bias_mode == "either":
            chosen = dir_1h if dir_1h in ("LONG", "SHORT") else None
        direction = chosen
        tradeable_bias = chosen is not None

    candles_15m = [
        row
        for row in closed_candles(snapshot.get("15M") or snapshot.get("M15") or [], "15M", now)
        if row.get("_start") is not None
    ]
    candles_5m = [
        row
        for row in closed_candles(snapshot.get("5M") or [], "5M", now)
        if row.get("_start") is not None
    ]
    candles_1h = closed_candles(snapshot.get("1H") or [], "1H", now)
    atr_15m = calculate_atr(candles_15m)
    atr_1h = calculate_atr(candles_1h)

    history = _history_guards(context.get("demo_rows") or [], now, config)
    news = _news_pause(context.get("news_events") or [], now, config)
    confirmation = _normalise_confirmation(context.get("confirmation"))

    origin, target = _origin_target(magnet_map.get("magnets") or [], direction, price)
    warnings = list(context.get("warnings") or [])
    warnings.extend(_warnings_from_indicators(direction, context.get("indicators"), origin, target))
    zones = context.get("supply_demand_zones")
    if zones is None:
        try:
            from agents.supply_demand import detect_supply_demand_zones

            zones = []
            for timeframe in ("4H", "1H"):
                zones.extend(
                    detect_supply_demand_zones(
                        closed_candles(snapshot.get(timeframe) or [], timeframe, now),
                        timeframe,
                    )
                )
        except Exception:
            zones = []
    sd_warning = _supply_demand_warning(direction, origin, zones)
    if sd_warning:
        warnings.append(sd_warning)
    if confirmation["state"] == "DISAGREE":
        warnings.append("Confirmation disagrees (warning only)")
    warnings = list(dict.fromkeys(warnings))

    result = {
        "strategy": "blend",
        "state": "NO_BIAS",
        "direction": direction,
        "bias": bias,
        "tradeable_bias": tradeable_bias,
        "origin_magnet": origin,
        "target_magnet": target,
        "magnet_map": magnet_map,
        "sweep": None,
        "displacement": None,
        "fvg": None,
        "retracement": None,
        "trigger": None,
        "entry": None,
        "stop": None,
        "target": None,
        "risk_distance": None,
        "risk_reward": None,
        "setup_type": f"BLEND_{direction}" if direction else None,
        "setup_quality": None,
        "status": "WAIT",
        "action": "WAIT",
        "waiting_for": "4H and 1H bias to agree",
        "reason": bias.get("reason") or "No tradeable bias.",
        "invalid_reason": None,
        "missed": False,
        "warnings": warnings,
        "confirmation": confirmation,
        "confirmation_hook": "phase4-breadth/dollar-proxy",
        "trades_today": history["trades_today"],
        "max_trades_per_day": config.max_trades_per_day,
        "cooldown_until": history["cooldown_until"].isoformat()
        if history["cooldown_until"]
        else None,
        "news_pause": news,
        "session": _session_name(now),
        "entry_window": _entry_window(now),
        "atr": {"15M": atr_15m, "1H": atr_1h},
        "evaluated_at": now.isoformat(),
        "trade_plan": None,
        "entry_validation": None,
    }

    def finish(state, reason, waiting_for=None):
        result["state"] = state
        result["reason"] = reason
        if waiting_for:
            result["waiting_for"] = waiting_for
        result["header_state"] = (
            f"BLEND {state}" + (f" · {direction}" if direction else "")
        )
        if state == "TRIGGERED" and result.get("trade_plan"):
            result["header_state"] = f"BLEND TRIGGERED · {direction} TRADE READY"
            result["status"] = f"POTENTIAL_{direction}_ENTRY"
            result["action"] = "TRADE_READY"
        return result

    if history["open_row"] is not None:
        return finish(
            "IN_TRADE",
            f"Demo trade {history['open_row'].get('trade_id')} is open — no new setups until it closes.",
            "Open demo trade to close",
        )
    if history["trades_today"] >= config.max_trades_per_day:
        return finish(
            "CAPPED",
            f"{history['trades_today']}/{config.max_trades_per_day} trades opened today — done for the day.",
            "Next trading day",
        )
    if history["cooldown_until"] is not None:
        return finish(
            "COOLDOWN",
            "60-minute cooldown after the last close.",
            f"Cooldown until {history['cooldown_until'].astimezone(BRISBANE).strftime('%H:%M')} Brisbane",
        )
    if not tradeable_bias:
        return finish("NO_BIAS", bias.get("reason") or "4H and 1H do not agree — sitting out.")
    if origin is None or target is None:
        return finish(
            "ARMED",
            "Bias is clear but there is no magnet pair to trade between.",
            "Origin and target magnets",
        )
    if atr_15m <= 0 or atr_1h <= 0:
        return finish("ARMED", "Not enough closed candles for ATR yet.", "More closed candles")

    distance_to_origin = 0.0
    if price is not None:
        if price > origin["upper"]:
            distance_to_origin = price - origin["upper"]
        elif price < origin["lower"]:
            distance_to_origin = origin["lower"] - price
    day_start, day_active = _trading_day_start(now)
    if not day_active:
        return finish(
            "ARMED",
            "Outside the trading day — plan shown, no sequence carried overnight.",
            "08:00 Brisbane fire-up window",
        )

    sweeps = _find_sweeps(candles_15m, direction, origin, atr_15m, config, day_start)
    if config.sweep_optional_at_magnet:
        # Relaxation 2 (design section 6): a displacement candle
        # that starts inside the origin magnet and closes beyond
        # its near edge starts the sequence without a sweep.  The
        # candle's own extreme anchors the stop.
        disp_map = _displacement_indices(candles_15m, direction, config)
        disp_map_15m = disp_map
        for index, candle in enumerate(candles_15m):
            if index not in disp_map:
                continue
            if candle.get("_start") is None or candle["_start"].astimezone(BRISBANE) < day_start:
                continue
            if not (origin["lower"] <= candle["open"] <= origin["upper"]):
                continue
            if direction == "LONG" and candle["close"] < origin["upper"]:
                continue
            if direction == "SHORT" and candle["close"] > origin["lower"]:
                continue
            sweeps.append(
                {
                    "index": index,
                    "close_index": index,
                    "displacement_index": index,
                    "extreme": candle["low"] if direction == "LONG" else candle["high"],
                    "time": candle["_start"].isoformat(),
                    "close_time": candle["_close_time"].isoformat()
                    if candle.get("_close_time")
                    else None,
                    "no_sweep": True,
                }
            )
        sweeps.sort(key=lambda item: item["index"])
    if not sweeps:
        if distance_to_origin > config.arm_distance_atr_1h * atr_1h:
            return finish(
                "ARMED",
                "Origin magnet is farther than 1 x ATR(1H) — not within reach this session yet.",
                "Price to come within reach of the origin magnet",
            )
        return finish(
            "ARMED",
            "Bias and magnets set — waiting for a sweep of the origin magnet.",
            "Liquidity sweep through the origin magnet and close back",
        )

    # Latest candidate wins; an in-progress candidate beats an older
    # invalid one, and a triggered candidate is checked in full.
    # Precompute once per evaluation; every sweep candidate
    # replays against the same maps (identical results, faster).
    if not config.sweep_optional_at_magnet:
        disp_map_15m = _displacement_indices(candles_15m, direction, config)
    disp_map_5m = _displacement_indices(candles_5m, direction, config)
    fvgs_15m = detect_fvgs(candles_15m)
    fvgs_5m = detect_fvgs(candles_5m) if config.allow_5m_fvg else None
    candidate = None
    for sweep in sweeps:
        attempt = _sequence_candidate(
            sweep, candles_15m, candles_5m, direction, origin, target, atr_15m, config,
            disp_map_15m=disp_map_15m, disp_map_5m=disp_map_5m,
            fvgs_15m=fvgs_15m, fvgs_5m=fvgs_5m,
        )
        candidate = attempt
    result.update(
        {
            "sweep": candidate.get("sweep"),
            "displacement": candidate.get("displacement"),
            "fvg": candidate.get("fvg"),
            "retracement": candidate.get("retracement"),
            "trigger": candidate.get("trigger"),
        }
    )
    if candidate["state"] != "TRIGGERED":
        if candidate["state"] == "INVALID":
            result["invalid_reason"] = candidate.get("invalid_reason")
            return finish("INVALID", candidate.get("invalid_reason") or "Setup invalid.", "Next sweep of the origin magnet")
        return finish(candidate["state"], f"Sequence in progress: {candidate['state']}.", candidate.get("waiting_for"))

    trigger = candidate["trigger"]
    trigger_close_time = parse_candle_time(trigger.get("close_time"))
    entry = ask if direction == "LONG" else bid
    if entry is None:
        entry = price
    target_price = target["lower"] if direction == "LONG" else target["upper"]
    validation = validate_blend_entry(
        direction=direction,
        entry_price=entry,
        sweep_extreme=candidate["sweep"]["extreme"],
        target_price=target_price,
        atr_15m=atr_15m,
        atr_1h=atr_1h,
        spread=spread,
        min_stop_buffer=(
            config.min_stop_buffer_gold if _is_gold(snapshot) else config.min_stop_buffer_nasdaq
        ),
        min_r=config.min_r,
        stop_buffer_atr_15m=config.stop_buffer_atr_15m,
        stop_buffer_spread_multiple=config.stop_buffer_spread_multiple,
        min_stop_width_atr_15m=config.min_stop_width_atr_15m,
        max_stop_width_atr_1h=config.max_stop_width_atr_1h,
    )
    result["entry_validation"] = validation
    result["entry"] = validation.get("entry_price")
    result["stop"] = validation.get("stop_price")
    result["target"] = validation.get("target_price")
    result["risk_distance"] = validation.get("risk_distance")
    result["risk_reward"] = validation.get("risk_reward")

    # Fresh-trigger / no-chase rules come before the floor verdict:
    # a stale or chased trigger is a missed setup, not a thin one.
    if trigger_close_time is not None:
        age_minutes = (now - trigger_close_time).total_seconds() / 60.0
        if age_minutes > config.trigger_valid_minutes:
            result["missed"] = True
            result["invalid_reason"] = (
                f"Trigger closed {age_minutes:.0f} minutes ago — stale, logged as missed, not chased."
            )
            return finish("INVALID", result["invalid_reason"], "Next full sequence")
    risk = validation.get("risk_distance")
    if risk:
        run = (entry - trigger["close"]) if direction == "LONG" else (trigger["close"] - entry)
        if run > config.no_chase_r * risk:
            result["missed"] = True
            result["invalid_reason"] = (
                f"Price has run {run:.2f} beyond the trigger close "
                f"(more than {config.no_chase_r:.2f}R) — missed, not chased."
            )
            return finish("INVALID", result["invalid_reason"], "Next full sequence")

    guard = _guard_block(direction, origin, target, history["stopped_this_session"], atr_1h)
    if guard:
        result["invalid_reason"] = guard
        return finish("INVALID", guard, "Next session / next magnet pair")
    if not validation.get("valid"):
        result["invalid_reason"] = validation.get("reason")
        return finish("INVALID", validation.get("reason"), "Next full sequence")
    quality_points = 0
    if origin.get("timeframe") == "Daily" or origin.get("touches", 0) >= 3:
        quality_points += 1
    if bias.get("confidence") == "HIGH":
        quality_points += 1
    if confirmation["state"] == "AGREE":
        quality_points += 1
    if not any("Double" in warning for warning in warnings):
        quality_points += 1
    result["quality_points"] = quality_points
    result["setup_quality"] = "BLEND_A_PLUS" if quality_points >= 2 else "BLEND_A"

    if result["entry_window"] is None:
        return finish(
            "TRIGGERED",
            "Trigger is fresh but entries are paused outside the Asia/London entry windows (settle window included).",
            "Entry window to open before the trigger goes stale",
        )
    if news.get("paused"):
        return finish(
            "TRIGGERED",
            f"News sit-out around {news.get('event')} — armed setup pauses, open trades untouched.",
            "News pause to end before the trigger goes stale",
        )

    result["trade_plan"] = {
        "market": snapshot.get("market"),
        "symbol": snapshot.get("symbol"),
        "direction": direction,
        "setup_type": f"BLEND_{direction}",
        "setup_quality": result["setup_quality"],
        "entry": result["entry"],
        "stop": result["stop"],
        "target": result["target"],
        "risk_distance": result["risk_distance"],
        "risk_reward": result["risk_reward"],
        "origin_magnet": origin,
        "target_magnet": target,
        "warnings": warnings,
        "confirmation": confirmation,
    }
    return finish(
        "TRIGGERED",
        f"Full blend sequence complete — {result['risk_reward']:.2f}R to the nearest magnet.",
        "Final decision / risk vault",
    )
