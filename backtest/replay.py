"""As-of replay engine for the blend backtest (Phase 3).

No lookahead by construction:
  * A snapshot at evaluation time T contains only candles that had
    CLOSED by T (start + duration <= T), at the live snapshot
    depths.  The live feed also carries the in-progress bar; the
    blend engine already ignores it, and excluding it here keeps
    the legacy replay honest too.
  * Magnet map, bias, structure, indicators and supply/demand
    zones are all computed from that as-of snapshot (the blend
    engine builds them itself when context does not supply them).
  * The magnet map is cached between evaluations only under a key
    that captures everything it depends on (last closed Daily/4H
    candle, Brisbane date, completed-session phase); the runner
    spot-checks cached maps against fresh builds.
  * Entry price is the honest side of the spread at T (ask long,
    bid short) from the last closed 5M candle.  Exits walk 5M
    bid/ask candles after entry: gap fills at the candle open,
    stop-first when one candle touches both stop and target,
    plus a 0.05R slippage haircut per trade (design section 5).

Demo/paper research only.  Nothing here records a demo trade or
touches live state.
"""

from __future__ import annotations

import bisect
import statistics
from collections import Counter
from datetime import datetime, time as dtime, timedelta, timezone
from zoneinfo import ZoneInfo

from agents.blend_config import DEFAULT_BLEND_CONFIG
from agents.blend_engine import evaluate_blend
from agents.final_decision import evaluate_final_decision
from agents.magnets import build_magnet_map
from backtest.fetch_history import TIMEFRAMES, load_tower
from risk.trade_validator import validate_trade

BRISBANE = ZoneInfo("Australia/Brisbane")

TF_MINUTES = {
    "Daily": 24 * 60,
    "4H": 240,
    "1H": 60,
    "M30": 30,
    "M15": 15,
    "5M": 5,
}

TOWERS = {
    "nasdaq": {
        "instrument": "NAS100_USD",
        "market": "US100",
        "symbol": "US100",
        "source": "OANDA US100 CFD (practice)",
    },
    "gold": {
        "instrument": "XAU_USD",
        "market": "XAU/USD",
        "symbol": "XAU/USD",
        "source": "OANDA XAU/USD Gold (practice)",
    },
}

SLIPPAGE_R = 0.05
ACCOUNT_BALANCE = 100000
RISK_PERCENT = 1


class TowerData:
    """Cached candles for one tower with as-of slicing."""

    def __init__(self, cache_dir, tower_name):
        self.name = tower_name
        self.meta = TOWERS[tower_name]
        self.candles = load_tower(cache_dir, self.meta["instrument"])
        self._starts = {
            tf: [c["_start_dt"] for c in rows]
            for tf, rows in self.candles.items()
        }
        self._magnet_cache = {}
        self._indicator_cache = {}
        self._zone_cache = {}

    def closed_slice(self, timeframe, now, depth=None):
        """Candles of one timeframe closed by ``now``, oldest first."""
        minutes = TF_MINUTES[timeframe]
        starts = self._starts[timeframe]
        # Last candle whose close (start + duration) is <= now.
        cutoff = now - timedelta(minutes=minutes)
        end = bisect.bisect_right(starts, cutoff)
        rows = self.candles[timeframe][:end]
        if depth is not None:
            rows = rows[-depth:]
        return rows

    def last_closed_5m(self, now):
        rows = self.closed_slice("5M", now, depth=1)
        return rows[-1] if rows else None

    def build_snapshot(self, now):
        """Live-shaped snapshot as of ``now`` (closed candles only)."""
        snapshot = {
            "market": self.meta["market"],
            "symbol": self.meta["symbol"],
            "source": self.meta["source"],
            "timestamp_utc": now.isoformat(),
            "candle_source": "OANDA v20 practice (backtest cache)",
        }
        for timeframe, (_gran, depth) in TIMEFRAMES.items():
            snapshot[timeframe] = self.closed_slice(
                timeframe, now, depth=depth
            )
        snapshot["15M"] = snapshot["M15"]
        last = self.last_closed_5m(now)
        if last is None:
            return None
        bid, ask = last["bid_close"], last["ask_close"]
        snapshot["current_price"] = {
            "bid": bid,
            "ask": ask,
            "spread": ask - bid,
            "spread_estimated": False,
            "utc_time": last["utc_time"],
            "raw_timestamp": last["raw_timestamp"],
        }
        return snapshot

    # -- cached as-of context pieces -------------------------------

    def _magnet_cache_key(self, snapshot, now):
        def last_start(tf):
            rows = snapshot.get(tf) or []
            return rows[-1]["_start_dt"] if rows else None

        local = now.astimezone(BRISBANE)
        t = local.time()
        # Completed-session phase: boundaries 00:30 / 07:00 / 18:00
        # Brisbane (London/New York/Asia session ends).
        if t < dtime(0, 30):
            phase = 0
        elif t < dtime(7, 0):
            phase = 1
        elif t < dtime(18, 0):
            phase = 2
        else:
            phase = 3
        return (
            last_start("Daily"),
            last_start("4H"),
            local.date(),
            phase,
        )

    def magnet_map(self, snapshot, now, config):
        key = (self._magnet_cache_key(snapshot, now), config)
        cached = self._magnet_cache.get(key)
        if cached is None:
            cached = build_magnet_map(snapshot, now=now, config=config)
            self._magnet_cache[key] = cached
        return cached

    def indicators(self, snapshot, now, price):
        """EMA / double-pattern / volume-profile warnings as of now.

        execution.indicators.analyze_indicators reads the wall
        clock, so the harness calls its sub-functions with the
        as-of time instead — same calculations, replay-safe.
        """
        from execution import indicators as ind

        def last_start(tf):
            rows = snapshot.get(tf) or []
            return rows[-1]["_start_dt"] if rows else None

        key_1h = ("1h", last_start("1H"))
        if key_1h not in self._indicator_cache:
            candles_1h = ind._candles(snapshot, "1H")
            self._indicator_cache[key_1h] = (
                ind.compute_ema_cloud(candles_1h, price),
                ind.detect_double_patterns(candles_1h),
            )
        ema, patterns = self._indicator_cache[key_1h]
        # EMA trend depends on current price vs the cloud; the
        # cached cloud levels are candle-only, so re-derive trend
        # cheaply when price moved across a level.
        ema = dict(ema)
        if ema.get("fast") is not None and price is not None:
            ema["trend"] = ind._cloud_trend(
                price, ema.get("fast"), ema.get("medium")
            )

        key_m15 = ("m15", last_start("M15"), now.astimezone(BRISBANE).date())
        if key_m15 not in self._indicator_cache:
            candles_m15 = ind._candles(snapshot, "M15")
            self._indicator_cache[key_m15] = ind.compute_volume_profile(
                candles_m15, now.astimezone(BRISBANE)
            )
        return {
            "ema": ema,
            "patterns": patterns,
            "volume_profile": self._indicator_cache[key_m15],
        }

    def sd_zones(self, snapshot, now):
        """Supply/demand zones exactly as the blend engine's
        fallback computes them, cached per 4H/1H candle close
        (zones depend only on closed candles)."""
        def last_start(tf):
            rows = snapshot.get(tf) or []
            return rows[-1]["_start_dt"] if rows else None

        key = (last_start("4H"), last_start("1H"))
        if key not in self._zone_cache:
            from agents.magnets import closed_candles
            from agents.supply_demand import detect_supply_demand_zones

            zones = []
            for timeframe in ("4H", "1H"):
                zones.extend(
                    detect_supply_demand_zones(
                        closed_candles(
                            snapshot.get(timeframe) or [], timeframe, now
                        ),
                        timeframe,
                    )
                )
            self._zone_cache[key] = zones
        return self._zone_cache[key]


# ============================================================
# EVALUATION TIMES
# ============================================================

def trading_days(start_date, end_date):
    """Mon-Fri Brisbane dates in [start_date, end_date]."""
    day = start_date
    while day <= end_date:
        if day.weekday() < 5:
            yield day
        day += timedelta(days=1)


def realistic_eval_times(start_date, end_date):
    """Watch cadence: 08:30 then every 30 min through 00:30."""
    for day in trading_days(start_date, end_date):
        start = datetime.combine(day, dtime(8, 30), tzinfo=BRISBANE)
        for step in range(33):  # 08:30 .. 00:30 next day
            yield start + timedelta(minutes=30 * step)


def ideal_eval_times(start_date, end_date):
    """Every 5M close inside the blend entry windows."""
    for day in trading_days(start_date, end_date):
        for start_t, end_t in ((dtime(9, 15), dtime(17, 45)),
                               (dtime(18, 15), dtime(23, 59))):
            cursor = datetime.combine(day, start_t, tzinfo=BRISBANE)
            end = datetime.combine(day, end_t, tzinfo=BRISBANE)
            while cursor < end:
                yield cursor
                cursor += timedelta(minutes=5)
        # London tail 00:00-00:15 belongs to this trading day.
        cursor = datetime.combine(
            day + timedelta(days=1), dtime(0, 0), tzinfo=BRISBANE
        )
        end = cursor + timedelta(minutes=15)
        while cursor < end:
            yield cursor
            cursor += timedelta(minutes=5)


# ============================================================
# FILL MODEL
# ============================================================

def check_exit(trade, candle):
    """(exit_price, reason) if this 5M candle closes the trade.

    Long exits on the bid, short exits on the ask.  A gap through
    stop/target fills at the candle open (honest gap).  When one
    candle touches both, the stop is assumed first.
    """
    direction = trade["direction"]
    stop, target = trade["stop"], trade["target"]
    if direction == "LONG":
        open_, high, low = (
            candle["bid_open"], candle["bid_high"], candle["bid_low"]
        )
        if open_ <= stop:
            return open_, "STOP_HIT"
        if open_ >= target:
            return open_, "TARGET_HIT"
        if low <= stop:
            return stop, "STOP_HIT"
        if high >= target:
            return target, "TARGET_HIT"
    else:
        open_, high, low = (
            candle["ask_open"], candle["ask_high"], candle["ask_low"]
        )
        if open_ >= stop:
            return open_, "STOP_HIT"
        if open_ <= target:
            return open_, "TARGET_HIT"
        if high >= stop:
            return stop, "STOP_HIT"
        if low <= target:
            return target, "TARGET_HIT"
    return None


def _excursion_r(trade, candle):
    """(favourable R, adverse R) extremes inside one candle."""
    risk = trade["risk_distance"]
    if trade["direction"] == "LONG":
        fav = (candle["bid_high"] - trade["entry"]) / risk
        adv = (trade["entry"] - candle["bid_low"]) / risk
    else:
        fav = (trade["entry"] - candle["ask_low"]) / risk
        adv = (candle["ask_high"] - trade["entry"]) / risk
    return fav, adv


# ============================================================
# SIMULATION
# ============================================================

def _session_label(now):
    local = now.astimezone(BRISBANE)
    t = local.time()
    if dtime(9, 0) <= t < dtime(18, 0):
        return "Asia"
    if t >= dtime(18, 0) or t < dtime(0, 30):
        return "London"
    if t < dtime(7, 0):
        return "New York"
    return "Closed"


def _trading_day(now):
    local = now.astimezone(BRISBANE)
    if local.time() < dtime(8, 0):
        return local.date() - timedelta(days=1)
    return local.date()


def simulate(tower, strategy, cadence, start_date, end_date,
             config=DEFAULT_BLEND_CONFIG, news_events=None,
             slippage_r=SLIPPAGE_R):
    """Replay one tower/strategy/cadence over the window.

    Returns {"trades": [...], "stats": {...}}.  Trades carry
    opened/closed times, plan levels, outcome R after costs,
    quality/session labels and MAE/MFE for diagnostics.
    """
    if cadence == "realistic":
        eval_times = list(realistic_eval_times(start_date, end_date))
    elif cadence == "ideal":
        eval_times = list(ideal_eval_times(start_date, end_date))
    else:
        raise ValueError(f"unknown cadence {cadence!r}")
    eval_times.sort()

    candles_5m = tower.candles["5M"]
    fill_index = 0
    open_trade = None
    trades = []
    history_rows = []  # demo-row shape for blend guards
    stats = Counter()
    invalid_reasons = Counter()
    missed_triggers = set()
    last_legacy_plan = None  # (direction, entry, stop, target, opened)

    def close_trade(trade, exit_price, reason, closed_at):
        risk = trade["risk_distance"]
        if trade["direction"] == "LONG":
            gross_r = (exit_price - trade["entry"]) / risk
        else:
            gross_r = (trade["entry"] - exit_price) / risk
        trade["closed_at"] = closed_at
        trade["exit_price"] = exit_price
        trade["close_reason"] = reason
        trade["gross_r"] = gross_r
        trade["outcome_r"] = gross_r - slippage_r
        row = trade["_row"]
        row["status"] = (
            "CLOSED_WIN" if trade["outcome_r"] > 0 else "CLOSED_LOSS"
        )
        row["closed_at_utc"] = closed_at.astimezone(timezone.utc).isoformat()
        row["close_price"] = exit_price
        row["outcome_r"] = trade["outcome_r"]
        row["close_reason"] = reason

    for now in eval_times:
        # 1. Fills first: walk 5M candles closed by now.
        while fill_index < len(candles_5m):
            candle = candles_5m[fill_index]
            close_time = candle["_start_dt"] + timedelta(minutes=5)
            if close_time > now:
                break
            fill_index += 1
            if open_trade is None:
                continue
            if candle["_start_dt"] < open_trade["opened_at"]:
                continue
            fav, adv = _excursion_r(open_trade, candle)
            open_trade["mfe_r"] = max(open_trade["mfe_r"], fav)
            open_trade["mae_r"] = max(open_trade["mae_r"], adv)
            exit_hit = check_exit(open_trade, candle)
            if exit_hit is not None:
                exit_price, reason = exit_hit
                close_trade(open_trade, exit_price, reason, close_time)
                open_trade = None

        # 2. Snapshot as of now; skip when the market was closed
        # (no 5M close in the last hour — live would show
        # market-closed / stale and record nothing).
        last_5m = tower.last_closed_5m(now)
        if last_5m is None:
            stats["skipped_no_data"] += 1
            continue
        last_close = last_5m["_start_dt"] + timedelta(minutes=5)
        if now - last_close > timedelta(minutes=60):
            stats["skipped_market_closed"] += 1
            continue
        snapshot = tower.build_snapshot(now)
        stats["evaluations"] += 1

        # 3. Evaluate.
        plan = None
        if strategy == "blend":
            # Indicators only feed warnings and one quality point,
            # never entry permission, so they are computed lazily
            # at entry (below) instead of every evaluation; the
            # quality/warning result is identical.
            context = {
                "now": now,
                "demo_rows": history_rows,
                "news_events": news_events or [],
                "magnet_map": tower.magnet_map(snapshot, now, config),
                "indicators": {},
                "supply_demand_zones": tower.sd_zones(snapshot, now),
            }
            blend = evaluate_blend(snapshot, context=context, config=config)
            stats[f"state_{blend['state']}"] += 1
            if blend["state"] == "INVALID" and blend.get("invalid_reason"):
                invalid_reasons[blend["invalid_reason"]] += 1
            if blend.get("missed"):
                trigger = blend.get("trigger") or {}
                origin = blend.get("origin_magnet") or {}
                missed_triggers.add(
                    (trigger.get("close_time"), origin.get("centre"),
                     blend.get("direction"))
                )
            candidate = blend.get("trade_plan")
            if blend["state"] == "TRIGGERED" and candidate:
                risk = validate_trade(
                    ACCOUNT_BALANCE, RISK_PERCENT,
                    candidate["entry"], candidate["stop"],
                    candidate.get("risk_reward") or 3,
                )
                if risk.get("valid"):
                    # Deferred indicator warnings + quality fix-up
                    # (see context note above).
                    from agents.blend_engine import (
                        _warnings_from_indicators,
                    )

                    price = snapshot["current_price"]["bid"]
                    indicator_warnings = _warnings_from_indicators(
                        blend.get("direction"),
                        tower.indicators(snapshot, now, price),
                        blend.get("origin_magnet"),
                        blend.get("target_magnet"),
                    )
                    warnings = list(dict.fromkeys(
                        indicator_warnings
                        + list(blend.get("warnings") or [])
                    ))
                    quality = blend.get("setup_quality")
                    if (
                        any("Double" in w for w in indicator_warnings)
                        and blend.get("quality_points") == 2
                    ):
                        quality = "BLEND_A"
                    plan = {
                        **candidate,
                        "setup_quality": quality,
                        "origin_label": (blend.get("origin_magnet") or {}).get("label"),
                        "target_label": (blend.get("target_magnet") or {}).get("label"),
                        "warnings": warnings,
                    }
                else:
                    stats["risk_vault_rejected"] += 1
        elif strategy == "legacy":
            decision = evaluate_final_decision(
                snapshot, strategy="legacy"
            )
            stats[f"legacy_{decision.get('final_decision')}"] += 1
            if decision.get("final_decision") == "TRADE_APPROVED":
                plan = decision.get("trade_plan") or {}
        else:
            raise ValueError(f"unknown strategy {strategy!r}")

        # 4. Record entry (one open at a time; legacy same-plan
        # 60-minute dedupe mirrors the live recorder).
        if not plan or open_trade is not None:
            continue
        direction = str(plan.get("direction") or "").upper()
        entry, stop, target = plan.get("entry"), plan.get("stop"), plan.get("target")
        if direction not in ("LONG", "SHORT") or None in (entry, stop, target):
            stats["approved_plan_incomplete"] += 1
            continue
        if strategy == "legacy" and last_legacy_plan is not None:
            p_dir, p_entry, p_stop, p_target, p_opened = last_legacy_plan
            if (
                (p_dir, p_entry, p_stop, p_target)
                == (direction, entry, stop, target)
                and now - p_opened < timedelta(minutes=60)
            ):
                stats["legacy_same_plan_dedupe"] += 1
                continue

        risk_distance = abs(entry - stop)
        trade = {
            "tower": tower.name,
            "strategy": strategy,
            "cadence": cadence,
            "direction": direction,
            "setup_type": plan.get("setup_type"),
            "setup_quality": plan.get("setup_quality"),
            "opened_at": now,
            "trading_day": _trading_day(now).isoformat(),
            "session": _session_label(now),
            "entry": entry,
            "stop": stop,
            "target": target,
            "risk_distance": risk_distance,
            "planned_rr": (
                abs(target - entry) / risk_distance if risk_distance else None
            ),
            "origin_label": plan.get("origin_label"),
            "target_label": plan.get("target_label"),
            "warnings": plan.get("warnings") or [],
            "closed_at": None,
            "exit_price": None,
            "close_reason": None,
            "gross_r": None,
            "outcome_r": None,
            "mae_r": 0.0,
            "mfe_r": 0.0,
        }
        row = {
            "trade_id": f"BT-{len(trades) + 1:04d}",
            "status": "OPEN",
            "direction": direction,
            "entry": entry,
            "stop": stop,
            "target": target,
            "opened_at_utc": now.astimezone(timezone.utc).isoformat(),
            "closed_at_utc": "",
            "close_price": "",
            "outcome_r": "",
            "close_reason": "",
        }
        trade["_row"] = row
        history_rows.append(row)
        trades.append(trade)
        open_trade = trade
        if strategy == "legacy":
            last_legacy_plan = (direction, entry, stop, target, now)
        stats["entries"] += 1

    # A trade still open at window end: walk fills to the last
    # cached candle so its outcome is known if it closes shortly
    # after; otherwise mark it open (excluded from closed metrics).
    if open_trade is not None:
        while fill_index < len(candles_5m):
            candle = candles_5m[fill_index]
            fill_index += 1
            if candle["_start_dt"] < open_trade["opened_at"]:
                continue
            fav, adv = _excursion_r(open_trade, candle)
            open_trade["mfe_r"] = max(open_trade["mfe_r"], fav)
            open_trade["mae_r"] = max(open_trade["mae_r"], adv)
            exit_hit = check_exit(open_trade, candle)
            if exit_hit is not None:
                exit_price, reason = exit_hit
                close_trade(
                    open_trade, exit_price, reason,
                    candle["_start_dt"] + timedelta(minutes=5),
                )
                open_trade = None
                break
    if open_trade is not None:
        stats["open_at_end"] += 1

    for trade in trades:
        trade.pop("_row", None)
    stats["missed_setups"] = len(missed_triggers)
    return {
        "trades": trades,
        "stats": dict(stats),
        "invalid_reasons": dict(invalid_reasons),
    }


# ============================================================
# METRICS
# ============================================================

def metrics(trades, weeks):
    """Headline metrics over closed trades (outcome R after costs)."""
    closed = [t for t in trades if t["outcome_r"] is not None]
    if not closed:
        return {
            "trades": 0, "open": len(trades), "wins": 0,
            "win_rate": None, "expectancy_r": None,
            "profit_factor": None, "total_r": 0.0,
            "max_drawdown_r": 0.0, "trades_per_week": 0.0,
            "avg_win_r": None, "avg_loss_r": None,
            "longest_losing_streak": 0, "avg_planned_rr": None,
        }
    outcomes = [t["outcome_r"] for t in closed]
    wins = [r for r in outcomes if r > 0]
    losses = [r for r in outcomes if r <= 0]
    gross_win = sum(wins)
    gross_loss = abs(sum(losses))

    equity = peak = max_dd = 0.0
    streak = longest = 0
    for trade in sorted(closed, key=lambda t: t["closed_at"]):
        equity += trade["outcome_r"]
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
        if trade["outcome_r"] <= 0:
            streak += 1
            longest = max(longest, streak)
        else:
            streak = 0

    planned = [t["planned_rr"] for t in closed if t["planned_rr"]]
    return {
        "trades": len(closed),
        "open": len(trades) - len(closed),
        "wins": len(wins),
        "win_rate": len(wins) / len(closed),
        "expectancy_r": statistics.mean(outcomes),
        "profit_factor": (
            gross_win / gross_loss if gross_loss > 0 else None
        ),
        "total_r": sum(outcomes),
        "max_drawdown_r": max_dd,
        "trades_per_week": len(closed) / weeks if weeks else 0.0,
        "avg_win_r": statistics.mean(wins) if wins else None,
        "avg_loss_r": statistics.mean(losses) if losses else None,
        "longest_losing_streak": longest,
        "avg_planned_rr": statistics.mean(planned) if planned else None,
    }


def split_metrics(trades, dev_end_date, total_weeks, dev_weeks, test_weeks):
    """Dev (opened <= dev_end) vs test (opened after) metrics."""
    dev = [t for t in trades if t["trading_day"] <= dev_end_date.isoformat()]
    test = [t for t in trades if t["trading_day"] > dev_end_date.isoformat()]
    return {
        "all": metrics(trades, total_weeks),
        "dev": metrics(dev, dev_weeks),
        "test": metrics(test, test_weeks),
        "dev_trades": dev,
        "test_trades": test,
    }
