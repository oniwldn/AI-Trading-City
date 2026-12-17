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

H14 PD-EQ bias + H15 entry model added 13 Dec 2026 before the
first in-session poll (logging only, schema v3).  13 Dec video
blend adds H16 stacked-DOL / H17 macro-window / H18 premium
(schema v4), variant B2 BE-at-external-level and comparator-C
sweep-optional continuation; Saturday reviews report H1-H18.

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
    "V2_A_PLUS",
    "SECOND_SWEEP",
    "HTF_FVG",
    "HTF_FVG_DEPTH",
    "ASIA_RANGE",
    "OPENING_RANGE_RETEST",
    "EMA_RECLAIM",
    "BELOW_VALUE",
    "SHORT_MIRROR",
    "BIAS_AGREE",
    "BIAS_AGAINST",
    "BIAS_COUNTER_STRONG",  # bias compass (Andy 17 Dec 18:48)
    # H14/H15 (13 Dec 2026, pre-first-session; logging only).
    "PD_EQ_ALIGNED",
    "PD_EQ_AGAINST",
    "FAILURE_SWING",
    "RE_SWEEP",
    # H16-H18 + C continuation (13 Dec video blend; logging only).
    "STACKED_DOL",
    "MACRO_WINDOW",
    "PREMIUM_ENTRY",
    "DISCOUNT_ENTRY",
    "CONTINUATION",
    # VWAP/day-type/structure (Andy 17 Dec 18:53; logging only).
    "DAY_TYPE_TREND_UP",
    "DAY_TYPE_TREND_DOWN",
    "DAY_TYPE_RANGE",
    "DAILY_BIAS_LONG",
    "DAILY_BIAS_SHORT",
    "VWAP_ABOVE",
    "VWAP_BELOW",
    "STRUCTURE_AGREE",
    "STRUCTURE_AGAINST",
    "DXY_AGREE",
    "DXY_AGAINST",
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
    """Append a died-setup / near-miss audit event once.

    Deterministic event id (variant, direction, reason, origin,
    sweep/trigger times) so repeated polls never spam the journal
    with the same near-miss.  Returns (record, created).
    """
    record = dict(event)
    record["record_type"] = "invalidation"
    if not record.get("event_id"):
        key = "|".join(
            str(record.get(field) or "")
            for field in ("variant", "tower", "direction", "reason",
                          "origin_label", "origin_price",
                          "sweep_time", "trigger_time"))
        record["event_id"] = "INV-" + hashlib.sha256(
            key.encode()).hexdigest()[:16]
    record.setdefault("logged_at", _now_iso(now))
    existing = {
        row.get("event_id")
        for row in read_records(path)
        if row.get("record_type") == "invalidation"
    }
    if record["event_id"] in existing:
        return record, False
    append_record(record, path)
    return record, True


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

    Management (variant V2.1-B): when the signal carries
    ``partial_fraction`` / ``partial_r`` / ``be_after_r``, that
    fraction exits at +partial_r and the stop moves to breakeven
    for the runner to target.  Conservative intrabar order: the
    stop (or breakeven stop) counts before the partial/target when
    one candle touches both, unless the partial was already taken
    on an earlier candle.  Gap fills at candle open throughout.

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
    sign = 1 if direction == "LONG" else -1
    dol_price = signal.get("dol_price")
    opened = signal.get("opened_at") or signal.get("trigger_time")
    opened_dt = None
    if isinstance(opened, str):
        try:
            opened_dt = datetime.fromisoformat(
                opened.replace("Z", "+00:00"))
        except ValueError:
            opened_dt = None

    # B2 (13 Dec video blend): breakeven at first external level
    # in path, no partial.  be_external_level may be dict or price.
    be_external = signal.get("be_external_level")
    be_external_price = (
        be_external.get("price") if isinstance(be_external, dict)
        else be_external)
    if signal.get("be_mode") != "EXTERNAL_LEVEL":
        be_external_price = None
    partial_fraction = signal.get("partial_fraction") or 0.0
    partial_r = signal.get("partial_r")
    be_after_r = signal.get("be_after_r")
    partial_price = (
        entry + sign * partial_r * risk
        if partial_fraction and partial_r else None)
    be_price = (
        entry + sign * be_after_r * risk
        if partial_fraction and be_after_r else None)

    mfe_r = mae_r = 0.0
    mae_at = None  # post-entry retest depth (Andy 14 Dec: logged, not gated)
    exit_price = close_reason = closed_at = None
    reached_dol = False
    dol_reached_at = None
    measurement_done = dol_price is None
    partial_taken = False
    be_external_taken = False
    partial_exit_price = None
    active_stop = stop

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
            stop_hit = open_ <= active_stop or low <= active_stop
            target_hit = open_ >= target or high >= target
            dol_hit = dol_price is not None and high >= dol_price
            partial_hit = partial_price is not None and (
                open_ >= partial_price or high >= partial_price)
            be_hit = be_price is not None and (
                open_ >= be_price or high >= be_price)
            be_external_hit = be_external_price is not None and (
                open_ >= be_external_price
                or high >= be_external_price)
        else:
            open_ = candle.get("ask_open", candle["open"])
            high = candle.get("ask_high", candle["high"])
            low = candle.get("ask_low", candle["low"])
            fav = (entry - low) / risk
            adv = (high - entry) / risk
            stop_hit = open_ >= active_stop or high >= active_stop
            target_hit = open_ <= target or low <= target
            dol_hit = dol_price is not None and low <= dol_price
            partial_hit = partial_price is not None and (
                open_ <= partial_price or low <= partial_price)
            be_hit = be_price is not None and (
                open_ <= be_price or low <= be_price)
            be_external_hit = be_external_price is not None and (
                open_ <= be_external_price
                or low <= be_external_price)

        if not measurement_done or exit_price is None:
            mfe_r = max(mfe_r, fav)
            if adv > mae_r:
                mae_r = adv
                mae_at = start

        if exit_price is None:
            if stop_hit:  # stop-first, gap fills at open
                gap = (direction == "LONG" and open_ <= active_stop) or \
                    (direction == "SHORT" and open_ >= active_stop)
                exit_price = open_ if gap else active_stop
                close_reason = ("BE_STOP_HIT" if partial_taken
                                or be_external_taken else "STOP_HIT")
                closed_at = start
            else:
                if not partial_taken and partial_hit:
                    gap = (direction == "LONG" and open_ >= partial_price) \
                        or (direction == "SHORT"
                            and open_ <= partial_price)
                    partial_exit_price = open_ if gap else partial_price
                    partial_taken = True
                if partial_taken and be_hit:
                    active_stop = entry  # breakeven for the runner
                if be_external_hit and not be_external_taken:
                    be_external_taken = True
                    active_stop = entry  # B2: BE at external level
                if target_hit:
                    gap = (direction == "LONG" and open_ >= target) or \
                        (direction == "SHORT" and open_ <= target)
                    exit_price = open_ if gap else target
                    close_reason = "TARGET_HIT"
                    closed_at = start

        if not measurement_done:
            # Measurement uses the original stop, stop-first.
            original_stop_hit = (
                (open_ <= stop or low <= stop) if direction == "LONG"
                else (open_ >= stop or high >= stop))
            if original_stop_hit:
                measurement_done = True
            elif dol_hit:
                reached_dol = True
                dol_reached_at = start
                measurement_done = True

        if exit_price is not None and measurement_done:
            break

    if exit_price is None:
        return None
    runner_r = sign * (exit_price - entry) / risk
    if partial_taken:
        partial_gross_r = sign * (partial_exit_price - entry) / risk
        gross_r = partial_fraction * partial_gross_r \
            + (1 - partial_fraction) * runner_r
    else:
        partial_gross_r = None
        gross_r = runner_r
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
        "partial_taken": partial_taken,
        "be_external_taken": be_external_taken,
        "be_external_price": be_external_price,
        "partial_r_realised": partial_gross_r,
        "mfe_r": mfe_r,
        "mae_r": mae_r,
        # Retracement-after-entry factor: did price retest the
        # entry point, and how deep (R) before resolving?
        "entry_retested": mae_r > 0.02,
        "retest_depth_r": mae_r,
        "retest_at": (
            (mae_at + timedelta(minutes=5)).isoformat()
            if mae_at else None),
        "would_have_reached_dol": reached_dol,
        "dol_reached_at": dol_reached_at.isoformat() if dol_reached_at else None,
        "dol_distance_r": (
            abs(dol_price - entry) / risk if dol_price is not None else None
        ),
        "measurement_complete": measurement_done,
    }


def _factor_buckets(signal):
    """Pre-registered factor buckets (factor-hypotheses.md, 12 Dec).

    Reporting only.  Bucket edges are frozen with the hypotheses;
    changing them after seeing shadow outcomes would be p-hacking.
    """
    metrics = signal.get("factor_metrics") or {}
    displacement = metrics.get("displacement") or {}
    trigger = displacement.get("trigger") or {}
    context = metrics.get("direction_context") or {}
    entry = metrics.get("entry_precision") or {}
    stop = metrics.get("stop") or {}
    sweep = metrics.get("sweep") or {}
    timing = metrics.get("session_timing") or {}
    zone = metrics.get("zone") or {}
    # H8-H13 research factors (12 Dec amendment, schema v2).
    cost = metrics.get("cost_news") or {}
    range_budget = metrics.get("range_budget") or {}
    overnight = metrics.get("overnight_inventory") or {}
    trend_regime = metrics.get("daily_trend_regime") or {}
    volatility = metrics.get("volatility_regime") or {}
    es = metrics.get("es_concordance") or {}
    # H14/H15 (13 Dec amendment, schema v3).
    pd_eq = metrics.get("pd_eq") or {}
    entry_model = metrics.get("entry_model") or {}
    # H16-H18 (13 Dec video blend, schema v4).
    stacked = metrics.get("stacked_dol") or {}
    macro = metrics.get("macro_window") or {}
    premium = metrics.get("premium_discount") or {}
    # Brad sub-fields (13 Dec, schema v5; sub-fields, no new factor).
    bos = metrics.get("bos_confirmation") or {}

    def ranged(value, edges):
        if value is None:
            return None
        for limit, label in edges:
            if value <= limit:
                return label
        return edges[-1][1]

    return {
        "displacement_expansion": ranged(
            trigger.get("expansion_multiple"),
            [(1.75, "<=1.75x"), (2.25, "1.75-2.25x"),
             (float("inf"), ">2.25x")]),
        "displacement_body_ratio": ranged(
            trigger.get("body_ratio"),
            [(0.70, "<=0.70"), (0.85, "0.70-0.85"),
             (float("inf"), ">0.85")]),
        "sweep_to_trigger_candles": ranged(
            displacement.get("sweep_to_trigger_candles"),
            [(1, "<=1"), (3, "2-3"), (float("inf"), ">3")]),
        "direction_context": context.get("combined_agreement"),
        "ema_reclaim_1h": (
            "RECLAIM" if context.get("ema_reclaim_1h") else "NO_RECLAIM"),
        "entry_distance_stop_widths": ranged(
            entry.get("entry_distance_stop_widths"),
            [(0.5, "<=0.5"), (1.0, "0.5-1.0"),
             (float("inf"), ">1.0")]),
        "stop_width": stop.get("width_bucket"),
        "second_sweep": (
            "SECOND_OR_LATER" if sweep.get("is_second_or_later_sweep")
            else "FIRST"),
        "session_hour": timing.get("hour_bucket"),
        "session_phase": timing.get("phase"),
        "zone_freshness": (
            None if zone.get("fresh_before_sweep") is None else
            "FRESH" if zone.get("fresh_before_sweep") else "TESTED"),
        "zone_size_atr15": ranged(
            zone.get("size_atr15"),
            [(0.5, "<=0.5"), (1.0, "0.5-1.0"),
             (float("inf"), ">1.0")]),
        "zone_sweep_depth_fraction": ranged(
            zone.get("sweep_depth_into_zone_fraction"),
            [(0.5, "<=0.5"), (1.0, "0.5-1.0"),
             (float("inf"), ">1.0")]),
        # H8 cost/session/news.
        "spread_stop_ratio": ranged(
            cost.get("spread_stop_ratio"),
            [(0.05, "<=0.05"), (0.10, "0.05-0.10"),
             (float("inf"), ">0.10")]),
        "cost_pass": (
            None if cost.get("cost_pass") is None else
            "PASS" if cost.get("cost_pass") else "FAIL"),
        "news_proximity": (
            None if cost.get("minutes_to_nearest_high_impact_usd")
            is None else
            "<=60m" if abs(cost["minutes_to_nearest_high_impact_usd"])
            <= 60 else ">60m"),
        # H9 range budget.
        "target_distance_adr20": ranged(
            range_budget.get("target_distance_adr20"),
            [(0.4, "<=0.4"), (0.6, "0.4-0.6"),
             (float("inf"), ">0.6")]),
        "travelled_adr20": ranged(
            range_budget.get("travelled_adr20"),
            [(0.5, "<=0.5"), (0.8, "0.5-0.8"),
             (float("inf"), ">0.8")]),
        "range_budget_pass": (
            None if range_budget.get("range_budget_pass") is None else
            "PASS" if range_budget.get("range_budget_pass") else "FAIL"),
        # H10 overnight inventory.
        "overnight_return_adr20_signed": ranged(
            overnight.get("overnight_return_adr20_signed"),
            [(-0.25, "<=-0.25"), (0.25, "-0.25-0.25"),
             (float("inf"), ">0.25")]),
        "prior_close_location": ranged(
            overnight.get("prior_close_location"),
            [(0.33, "<=0.33"), (0.67, "0.33-0.67"),
             (float("inf"), ">0.67")]),
        "prior_day_type": overnight.get("day_type"),
        # H11 daily trend regime.
        "daily_trend_regime": (
            None if trend_regime.get("regime_agree") is None else
            "AGREE" if trend_regime.get("regime_agree") else "AGAINST"),
        # H12 volatility tercile.
        "volatility_tercile": volatility.get("tercile"),
        # H13 ES concordance.
        "es_concordance": es.get("concordance"),
        "es_sweep_reclaim": (
            None if es.get("sweep_reclaim_within_30m") is None else
            "RECLAIM" if es.get("sweep_reclaim_within_30m")
            else "NO_RECLAIM"),
        # H14 PD-EQ bias alignment + distance (frozen 13 Dec).
        "pd_eq_alignment": (
            None if pd_eq.get("aligned") is None else
            "ALIGNED" if pd_eq.get("aligned") else "AGAINST"),
        "pd_eq_distance_fraction": ranged(
            (abs(pd_eq["price_minus_pd_eq_fraction_of_pd_range"])
             if pd_eq.get(
                 "price_minus_pd_eq_fraction_of_pd_range") is not None
             else None),
            [(0.10, "<=0.10"), (0.25, "0.10-0.25"),
             (float("inf"), ">0.25")]),
        # H15 entry model (re_sweep == SECOND_SWEEP definition).
        "entry_model": entry_model.get("model") or signal.get(
            "entry_model"),
        # H16 stacked-DOL confluence + retrace-vs-draw.
        "stacked_dol_count": ranged(
            stacked.get("stacked_count"),
            [(1, "1"), (2, "2"), (float("inf"), "3+")]),
        "htf_gap_stacked": (
            None if stacked.get("htf_gap_stacked") is None else
            "STACKED" if stacked.get("htf_gap_stacked")
            else "NOT_STACKED"),
        "retracement_to_draw_ratio": ranged(
            stacked.get("retracement_to_draw_ratio"),
            [(0.5, "<=0.5"), (1.0, "0.5-1.0"),
             (float("inf"), ">1.0")]),
        # H17 macro-window timing.
        "macro_window": macro.get("window"),
        "in_macro_window": (
            None if macro.get("in_macro_window") is None else
            "MACRO" if macro.get("in_macro_window") else "NON_MACRO"),
        # H18 premium/discount location.
        "premium_discount": premium.get("location"),
        # Brad sub-fields: H1/H15 BOS, H7 zone grade, H16 target.
        "bos_confirmed": (
            None if bos.get("bos_confirmed") is None else
            "BOS_CONFIRMED" if bos.get("bos_confirmed")
            else "UNCONFIRMED"),
        "v_reaction": (
            None if bos.get("v_reaction") is None else
            "V_REACTION" if bos.get("v_reaction") else "NO_V"),
        "zone_grade": (
            None if zone.get("fresh") is None else
            "FRESH" if zone.get("fresh") else "MITIGATED"),
        "zone_institutional": (
            None if zone.get("institutional") is None else
            "INSTITUTIONAL" if zone.get("institutional")
            else "STANDARD"),
        "zone_created_bos": (
            None if zone.get("zone_created_bos") is None else
            "CREATED_BOS" if zone.get("zone_created_bos")
            else "NO_BOS"),
        "liquidity_in_front": (
            None if zone.get("liquidity_in_front") is None else
            "IN_FRONT" if zone.get("liquidity_in_front")
            else "CLEAR"),
        "target_classification": stacked.get(
            "target_classification"),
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
            "factors": {},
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
                label, {"closed": 0, "wins": 0, "total_r": 0.0})
            split["closed"] += 1
            split["wins"] += int((outcome.get("outcome_r") or 0) > 0)
            split["total_r"] += outcome.get("outcome_r") or 0.0
        for factor, factor_bucket in _factor_buckets(signal).items():
            if factor_bucket is None:
                continue
            split = bucket["factors"].setdefault(factor, {}).setdefault(
                factor_bucket, {"closed": 0, "wins": 0, "total_r": 0.0})
            split["closed"] += 1
            split["wins"] += int((outcome.get("outcome_r") or 0) > 0)
            split["total_r"] += outcome.get("outcome_r") or 0.0
    for bucket in summary.values():
        closed = bucket["closed"]
        bucket["expectancy_r"] = bucket["total_r"] / closed if closed else None
        bucket["win_rate"] = bucket["wins"] / closed if closed else None
        bucket["reached_dol_rate"] = (
            bucket["reached_dol"] / closed if closed else None)
        for group in (bucket["labels"], *bucket["factors"].values()):
            for split in group.values():
                split["expectancy_r"] = (
                    split["total_r"] / split["closed"]
                    if split["closed"] else None)
                split["win_rate"] = (
                    split["wins"] / split["closed"]
                    if split["closed"] else None)
    return {
        "variants": summary,
        "signals": len(signals),
        "open": len(open_signals(path)),
        "invalidations": len(invalidations),
    }
