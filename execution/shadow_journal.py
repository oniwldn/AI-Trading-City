"""Shadow journal for the R8 + Andy-trades redesign.

Measurement infrastructure only: shadow signals and outcomes are
appended as JSON lines, never written to the demo logs, and never
gate anything.  Each signal record carries the full sequence audit
(DOL, origin, sweep/displacement/FVG/trigger detail supplied by the
engine), A+ quality labels (journal-only splits: SECOND_SWEEP,
HTF_FVG, ASIA_RANGE, ...), realised stop width, and direction.
Outcome records carry outcome R, MFE/MAE, and the
would-have-reached-DOL measurement Andy approved on 12 Dec 2026:
whether price reached the DOL before the stop, tracked past the
fixed target, so target style can be judged on forward data without
contaminating the shadow variants.

Default log path is data/shadow_r8v2.jsonl in the repo (gitignored
runtime state); the evaluator accepts an explicit path so the log
can live in the goal's hidden_files instead.

Demo/paper only.  Nothing here places an order or records a demo
trade.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from agents.magnets import candle_start

DEFAULT_SHADOW_LOG = (
    Path(__file__).resolve().parent.parent / "data" / "shadow_r8v2.jsonl"
)

# Quality labels recognised for journal splits.  Labels never gate;
# unknown labels are still recorded verbatim.
KNOWN_LABELS = (
    "V2_A",
    "V2_A_PLUS",
    "SECOND_SWEEP",
    "HTF_FVG",
    "ASIA_RANGE",
    "OPENING_RANGE_RETEST",
    "BIAS_AGREE",
    "BIAS_AGAINST",
)


def signal_id(signal):
    """Deterministic id so re-evaluation never double-logs a signal."""
    key = "|".join(
        str(signal.get(field) or "")
        for field in ("variant", "tower", "direction", "trigger_time",
                      "entry", "stop")
    )
    return "SH-" + hashlib.sha256(key.encode()).hexdigest()[:16]


def _now_iso(now=None):
    moment = now or datetime.now(timezone.utc)
    if isinstance(moment, str):
        return moment
    return moment.astimezone(timezone.utc).isoformat()


def read_records(path=DEFAULT_SHADOW_LOG):
    path = Path(path)
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except ValueError:
            continue  # a torn final line must not kill the journal
    return records


def append_record(record, path=DEFAULT_SHADOW_LOG):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")
    return record


def log_signal(signal, path=DEFAULT_SHADOW_LOG, now=None):
    """Append a shadow signal once.  Returns (record, created)."""
    record = dict(signal)
    record["record_type"] = "signal"
    record["signal_id"] = signal.get("signal_id") or signal_id(signal)
    record.setdefault("logged_at", _now_iso(now))
    record.setdefault("labels", [])
    if record.get("entry") is not None and record.get("stop") is not None:
        record.setdefault(
            "stop_width_points", abs(record["entry"] - record["stop"]))
    existing = {
        row.get("signal_id")
        for row in read_records(path)
        if row.get("record_type") == "signal"
    }
    if record["signal_id"] in existing:
        return record, False
    append_record(record, path)
    return record, True


def log_outcome(outcome, path=DEFAULT_SHADOW_LOG, now=None):
    """Append an outcome for a signal once.  Returns (record, created)."""
    record = dict(outcome)
    record["record_type"] = "outcome"
    record.setdefault("logged_at", _now_iso(now))
    existing = {
        row.get("signal_id")
        for row in read_records(path)
        if row.get("record_type") == "outcome"
    }
    if record.get("signal_id") in existing:
        return record, False
    append_record(record, path)
    return record, True


def log_invalidation(event, path=DEFAULT_SHADOW_LOG, now=None):
    """Append a died-setup audit event (design: invalidation audit)."""
    record = dict(event)
    record["record_type"] = "invalidation"
    record.setdefault("logged_at", _now_iso(now))
    append_record(record, path)
    return record


def open_signals(path=DEFAULT_SHADOW_LOG):
    records = read_records(path)
    closed = {
        row.get("signal_id")
        for row in records if row.get("record_type") == "outcome"
    }
    return [
        row for row in records
        if row.get("record_type") == "signal"
        and row.get("signal_id") not in closed
    ]


def evaluate_shadow_outcome(signal, candles_5m, slippage_r=0.05):
    """Resolve a shadow signal against closed 5M candles.

    Honest fills, same as the backtest harness: long exits on bid,
    short on ask, gap through stop/target fills at candle open,
    stop-first when one candle touches both.  MFE/MAE and the
    would-have-reached-DOL measurement keep tracking past the fixed
    target until the stop or the DOL is touched (stop-first), so
    target style is measured, not assumed.

    Returns an outcome dict, or None while unresolved (neither
    stop nor target touched yet).  Candles are mid OHLC dicts with
    optional bid_/ask_ OHLC; missing bid/ask falls back to mid.
    """
    direction = str(signal.get("direction") or "").upper()
    entry, stop, target = signal.get("entry"), signal.get("stop"), \
        signal.get("target")
    if direction not in ("LONG", "SHORT") or None in (entry, stop, target):
        return None
    risk = abs(entry - stop)
    if risk <= 0:
        return None
    dol_price = signal.get("dol_price")
    opened = signal.get("opened_at") or signal.get("trigger_time")
    opened_dt = None
    if isinstance(opened, str):
        try:
            opened_dt = datetime.fromisoformat(
                opened.replace("Z", "+00:00"))
        except ValueError:
            opened_dt = None

    mfe_r = mae_r = 0.0
    exit_price = close_reason = closed_at = None
    reached_dol = False
    dol_reached_at = None
    measurement_done = dol_price is None

    for candle in candles_5m or []:
        start = candle_start(candle)
        if opened_dt is not None and start is not None and start < opened_dt:
            continue
        if direction == "LONG":
            open_ = candle.get("bid_open", candle["open"])
            high = candle.get("bid_high", candle["high"])
            low = candle.get("bid_low", candle["low"])
            fav = (high - entry) / risk
            adv = (entry - low) / risk
            stop_hit = open_ <= stop or low <= stop
            target_hit = open_ >= target or high >= target
            dol_hit = dol_price is not None and high >= dol_price
        else:
            open_ = candle.get("ask_open", candle["open"])
            high = candle.get("ask_high", candle["high"])
            low = candle.get("ask_low", candle["low"])
            fav = (entry - low) / risk
            adv = (high - entry) / risk
            stop_hit = open_ >= stop or high >= stop
            target_hit = open_ <= target or low <= target
            dol_hit = dol_price is not None and low <= dol_price

        if not measurement_done or exit_price is None:
            mfe_r = max(mfe_r, fav)
            mae_r = max(mae_r, adv)

        if exit_price is None:
            if stop_hit:  # stop-first, gap fills at open
                exit_price = open_ if (
                    (direction == "LONG" and open_ <= stop)
                    or (direction == "SHORT" and open_ >= stop)
                ) else stop
                close_reason = "STOP_HIT"
                closed_at = start
            elif target_hit:
                exit_price = open_ if (
                    (direction == "LONG" and open_ >= target)
                    or (direction == "SHORT" and open_ <= target)
                ) else target
                close_reason = "TARGET_HIT"
                closed_at = start

        if not measurement_done:
            if stop_hit:
                # Stop before DOL (stop-first within the candle):
                # measurement ends, DOL not reached.
                measurement_done = True
            elif dol_hit:
                reached_dol = True
                dol_reached_at = start
                measurement_done = True

        if exit_price is not None and measurement_done:
            break

    if exit_price is None:
        return None
    gross_r = (
        (exit_price - entry) / risk if direction == "LONG"
        else (entry - exit_price) / risk
    )
    return {
        "signal_id": signal.get("signal_id") or signal_id(signal),
        "variant": signal.get("variant"),
        "tower": signal.get("tower"),
        "direction": direction,
        "closed_at": (
            (closed_at + timedelta(minutes=5)).isoformat()
            if closed_at else None
        ),
        "exit_price": exit_price,
        "close_reason": close_reason,
        "gross_r": gross_r,
        "outcome_r": gross_r - slippage_r,
        "mfe_r": mfe_r,
        "mae_r": mae_r,
        "would_have_reached_dol": reached_dol,
        "dol_reached_at": dol_reached_at.isoformat() if dol_reached_at else None,
        "dol_distance_r": (
            abs(dol_price - entry) / risk if dol_price is not None else None
        ),
        "measurement_complete": measurement_done,
    }


def summarise(path=DEFAULT_SHADOW_LOG):
    """Per-variant measurement summary for Saturday reviews.

    Reporting only: no variant is selected or killed here; the
    design's success/kill criteria are applied by humans at review.
    """
    records = read_records(path)
    signals = {
        row["signal_id"]: row
        for row in records if row.get("record_type") == "signal"
    }
    outcomes = [
        row for row in records if row.get("record_type") == "outcome"
    ]
    invalidations = [
        row for row in records if row.get("record_type") == "invalidation"
    ]
    summary = {}
    for outcome in outcomes:
        variant = outcome.get("variant") or "UNSET"
        bucket = summary.setdefault(variant, {
            "closed": 0, "wins": 0, "total_r": 0.0,
            "reached_dol": 0, "directions": {}, "labels": {},
        })
        bucket["closed"] += 1
        bucket["total_r"] += outcome.get("outcome_r") or 0.0
        if (outcome.get("outcome_r") or 0) > 0:
            bucket["wins"] += 1
        if outcome.get("would_have_reached_dol"):
            bucket["reached_dol"] += 1
        direction = outcome.get("direction") or "?"
        bucket["directions"][direction] = \
            bucket["directions"].get(direction, 0) + 1
        signal = signals.get(outcome.get("signal_id")) or {}
        for label in signal.get("labels") or []:
            split = bucket["labels"].setdefault(
                label, {"closed": 0, "total_r": 0.0})
            split["closed"] += 1
            split["total_r"] += outcome.get("outcome_r") or 0.0
    for bucket in summary.values():
        closed = bucket["closed"]
        bucket["expectancy_r"] = bucket["total_r"] / closed if closed else None
        bucket["win_rate"] = bucket["wins"] / closed if closed else None
        bucket["reached_dol_rate"] = (
            bucket["reached_dol"] / closed if closed else None)
    return {
        "variants": summary,
        "signals": len(signals),
        "open": len(open_signals(path)),
        "invalidations": len(invalidations),
    }
