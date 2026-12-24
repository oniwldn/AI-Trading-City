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
from execution import sim_account

DEFAULT_SHADOW_LOG = (
    Path(__file__).resolve().parent.parent / "data" / "shadow_r8v2.jsonl"
)

# +1R stop-lock (Andy 22 Dec 2026 00:19 Brisbane): effective
# from his approval, so already-open shadow trades arm only on
# a 5M close past +1R after deploy, never retroactively on
# pre-deploy candles; closed outcomes are never rewritten.
# Allocation (Andy 22 Dec 01:49, all-variants backtest): lock
# kept only where it benefited -- A/D/E/F.  B/B2/C have it OFF
# and return to pre-lock management.  Signals stamped before
# the allocation carry no flag, so the resolver defaults by
# variant; an explicit plus1r_lock_enabled on the signal wins
# (backtest harness overrides).
PLUS1R_LOCK_FROM = datetime(2026, 12, 21, 14, 20, tzinfo=timezone.utc)
PLUS1R_LOCK_VARIANTS = ("V2.1-A", "V2.1-D", "V2.1-E", "V2.1-F", "V2.1-G")  # C=R8/FX4 James 23 Dec

# Step trailing lock (Andy 24 Dec 2026 14:21 Brisbane, phase
# +step-trail-lock): every 1R higher, stop moves 1R higher
# with 1R breathing room -- price touches +2R, stop locks
# +1R; touches +3R, stop +2R; etc.  Replaces the +1R-at-+1R
# lock on A/D/E/F/G and adds trailing to B/B2 (Andy cited
# B/B2 +2.39R / E +3.34R aiming at far TPs).  C (James)
# rides to full TP unchanged.  Touch-based (Andy: "once
# price hits"), ratchet applied from the next candle,
# stop-first intrabar order unchanged.  Effective from the
# 14:20 Brisbane candle containing Andy's order so already-
# open B/B2/E ratchet prospectively; earlier candles never
# arm it and closed outcomes are never rewritten.  Explicit
# step_trail_enabled / step_trail_from on a signal win
# (backtest harness overrides).
STEP_TRAIL_FROM = datetime(2026, 12, 24, 4, 20, tzinfo=timezone.utc)
STEP_TRAIL_VARIANTS = ("V2.1-A", "V2.1-B", "V2.1-B2", "V2.1-D",
                       "V2.1-E", "V2.1-F", "V2.1-G")

# Hybrid lock (Andy 24 Dec 2026 14:26 Brisbane, phase
# +hybrid-lock): +1R lock as it was (5M close past +1R ->
# stop +1R), touch +2R -> stop +1.5R, +3R -> +2R,
# +4R -> +3R, etc.  A/D/E/F/G + B/B2 trailing; C (James)
# rides to full TP unchanged.  Effective from the 14:25
# Brisbane candle containing Andy's order so already-open
# B/B2/E ratchet prospectively; earlier candles keep the
# step-trail rule that was live then, closed outcomes are
# never rewritten.  Explicit hybrid_lock_enabled /
# hybrid_lock_from on a signal win (backtest overrides).
HYBRID_LOCK_FROM = datetime(2026, 12, 24, 4, 25, tzinfo=timezone.utc)
HYBRID_LOCK_VARIANTS = STEP_TRAIL_VARIANTS

# Capped serious-reversal exit (Andy approved 23 Dec 2026 09:09
# Brisbane, phase +reversal-exit-disp-cap15; study
# plus1r-lock-breathe-reversal-study-2026-12-23.md): lock
# variants A/D/E/F/G only, after the +1R lock has armed, a
# strict opposite 5M displacement close (Variant G definition:
# body/range >= 0.65, body >= 1.8x avg body of prior 10 candles,
# body >= 25pts, close in outer 20% against the position) exits
# at that close -- but only while the close is still <= +1.5R
# in the trade's favour, so PD runners past +1.5R are never
# clipped.  B/B2/C unchanged; no exit before the lock arms.
# Effective from approval: pre-deploy displacement closes never
# exit retroactively; closed outcomes are never rewritten.
REVERSAL_EXIT_FROM = datetime(2026, 12, 22, 23, 10, tzinfo=timezone.utc)
REVERSAL_EXIT_MAX_CLOSE_R = 1.5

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
    "TREND_TARGET_EXTENDED",  # extended levels (Andy 18 Dec)
    "TREND_RUNNER",
    "TWO_STAGE_ENTRY",  # two-stage Asia (Andy 18 Dec 11:47)
    "ASIA_PROVISIONAL",
    "NY_GAP_RETEST",  # overnight NY FVG retest (Andy 18 Dec 11:49)
    "NY_GAP_REVERSAL",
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
    "FVG_LIMIT",  # Variant F (Andy 21 Dec 2026 23:57)
    "LIMIT_FILL",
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


# Incremental journal cache (23 Dec 2026 feed repair): the journal
# passed 67MB and every poll re-parsed it many times (open_signals,
# read_records, each log_* dedupe scan), stretching polls past the
# 60s interval and past the recovery heartbeat threshold, so a
# slow-but-alive daemon looked hung and relaunches hit the lock.
# Parse only bytes appended since the last read; a torn final line
# (no trailing newline yet) is left for the next read.  Truncation
# or replacement (size shrink / inode change) resets the cache.
_RECORDS_CACHE = {}


def read_records(path=DEFAULT_SHADOW_LOG):
    path = Path(path)
    if not path.exists():
        _RECORDS_CACHE.pop(str(path), None)
        return []
    stat = path.stat()
    cached = _RECORDS_CACHE.get(str(path))
    if cached is None or cached["inode"] != stat.st_ino \
            or stat.st_size < cached["offset"]:
        cached = {"inode": stat.st_ino, "offset": 0, "records": []}
        _RECORDS_CACHE[str(path)] = cached
    if stat.st_size > cached["offset"]:
        with path.open("rb") as handle:
            handle.seek(cached["offset"])
            chunk = handle.read()
        complete, sep, _torn = chunk.rpartition(b"\n")
        if sep:
            cached["offset"] += len(complete) + 1
            for line in complete.decode(
                    "utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    cached["records"].append(json.loads(line))
                except ValueError:
                    continue  # torn/corrupt line must not kill journal
    return list(cached["records"])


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
    # Simulated A$50k live account (Andy 23 Dec 2026): dollar
    # risk/target stamped at entry; display only, never gates.
    record.setdefault("sim_account", sim_account.stamp_signal(record))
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


def effective_records(records):
    """Apply outcome_correction records (append-only journal).

    Original outcomes are never rewritten; a correction record
    supersedes outcome_r/exit_price/closed_at for reporting,
    sim-account equity and guards. 24 Dec 2026 limit-fill bug.
    """
    corrections = {}
    for r in records or []:
        if r.get("record_type") == "outcome_correction" \
                and r.get("signal_id"):
            corrections[r["signal_id"]] = r
    if not corrections:
        return list(records or [])
    out = []
    for r in records or []:
        c = corrections.get(r.get("signal_id")) \
            if r.get("record_type") == "outcome" else None
        if c:
            r = dict(r)
            r["original_outcome_r"] = r.get("outcome_r")
            r["original_exit_price"] = r.get("exit_price")
            if c.get("corrected_outcome_r") is not None:
                r["outcome_r"] = c["corrected_outcome_r"]
            if c.get("corrected_exit_price") is not None:
                r["exit_price"] = c["corrected_exit_price"]
            if c.get("corrected_closed_at"):
                r["closed_at"] = c["corrected_closed_at"]
            r["corrected"] = True
            r["correction_reason"] = c.get("reason")
            if isinstance(r.get("sim_account"), dict):
                r["sim_account"] = sim_account.stamp_outcome(r)
        out.append(r)
    return out


def log_outcome(outcome, path=DEFAULT_SHADOW_LOG, now=None):
    """Append an outcome for a signal once.  Returns (record, created)."""
    record = dict(outcome)
    record["record_type"] = "outcome"
    record.setdefault("logged_at", _now_iso(now))
    # Simulated A$50k live account dollar P&L (Andy 23 Dec 2026).
    record.setdefault("sim_account", sim_account.stamp_outcome(record))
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


def _two_stage_confirmed(history, sign, adr20, session_open):
    """TREND+bias (or provisional P2) confirmation from 5M
    candles since 09:00 Brisbane session open. Replica of the
    engine classifier's day-type score (efficiency weighted,
    range, close quartile, one-side VWAP, OR break; structure
    proxied by higher-high/higher-low halves) + VWAP-side bias.
    Returns (confirmed, detail)."""
    rows=[c for c in history
          if candle_start(c) is not None
          and session_open is not None
          and candle_start(c)>=session_open]
    if len(rows)<4 or not adr20:
        return False, {"bars":len(rows)}
    open_=rows[0]["open"]; last=rows[-1]["close"]
    hi=max(c["high"] for c in rows); lo=min(c["low"] for c in rows)
    rng=hi-lo; net=last-open_
    if sign*net<=0 or rng<=0:
        return False, {"bars":len(rows),"net":net}
    eff=abs(net)/rng
    close_loc=(last-lo)/rng
    # running session VWAP (typical price x tick volume)
    num=den=0.0; above=0
    for c in rows:
        tp=(c["high"]+c["low"]+c["close"])/3.0
        vol=c.get("tick_volume") or c.get("volume") or 1
        num+=tp*vol; den+=vol
        if c["close"]>num/den: above+=1
    vwap=num/den if den else None
    pct_above=above/len(rows)
    one_side=pct_above if sign>0 else 1-pct_above
    or_rows=[c for c in rows
             if (candle_start(c)-session_open).total_seconds()<1800]
    or_break=False
    if or_rows:
        or_break=(last>max(c["high"] for c in or_rows) if sign>0
                  else last<min(c["low"] for c in or_rows))
    half=len(rows)//2
    structure=False
    if half>=2:
        a,b=rows[:half],rows[half:]
        structure=(max(c["high"] for c in b)>max(c["high"] for c in a)
                   and min(c["low"] for c in b)>min(c["low"] for c in a)) if sign>0 else \
                  (min(c["low"] for c in b)<min(c["low"] for c in a)
                   and max(c["high"] for c in b)<max(c["high"] for c in a))
    criteria={
        "efficiency_ge_0_5": eff>=0.50,
        "range_ge_0_5_adr": rng>=0.50*adr20,
        "close_outer_quartile": close_loc>=0.75 if sign>0 else close_loc<=0.25,
        "one_side_vwap_ge_0_7": one_side>=0.70,
        "structure_agrees": structure,
        "or_breakout": or_break}
    score=2*criteria["efficiency_ge_0_5"]+sum(
        v for k,v in criteria.items() if k!="efficiency_ge_0_5")
    bias_agrees=vwap is not None and sign*(last-vwap)>0
    full=(len(rows)>=12 and score>=4 and abs(net)>=0.25*adr20
          and bias_agrees)
    p2=(score>=3 and abs(net)>=0.07*adr20 and eff>=0.35
        and bias_agrees)
    return bool(full or p2), {"bars":len(rows),"net":net,
        "efficiency":eff,"score":score,"criteria":criteria,
        "vwap":vwap,"bias_agrees":bias_agrees,
        "full_gate":full,"provisional_p2":p2}


def evaluate_shadow_outcome(signal, candles_5m, slippage_r=0.05,
                            return_open_state=False):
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

    +1R stop-lock (Andy 22 Dec 2026; allocation 01:49 keeps it
    on A/D/E/F only, B/B2/C off): the first closed 5M candle
    (evaluator outcome timeframe) whose close is past +1R arms
    a stop AT +1R from the next candle; a wick past +1R does
    not arm it.  It is a floor: runner and Variant F trails may
    tighten past it, never loosen it.  B/B2 keep pre-lock
    management (partial/BE +2R, BE at first external level);
    C's fixed 1:1 target exits as before.  A lock stop-out
    records +1.00R gross, +0.95R net of the standard 0.05R
    slippage/cost.

    Capped serious-reversal exit (Andy 23 Dec 2026, phase
    +reversal-exit-disp-cap15): on lock variants A/D/E/F/G,
    once the lock was already armed at a candle's start, a
    strict opposite 5M displacement close (G definition)
    with the close still <= +1.5R exits at that close,
    reason REVERSAL_EXIT_DISP, net of the standard cost.
    Precedence is conservative and exactly as studied: the
    intrabar stop/target/runner-cap resolution runs first,
    so a lock-stop or target touch in the same candle wins
    over the close-based reversal exit; the arming candle
    itself can never reversal-exit (armed-at-start rule).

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
    _runner_pre = signal.get("trend_runner") or {}
    _runner_on = bool(_runner_pre.get("enabled")) and \
        (signal.get("variant") in ("V2.1-A", "V2.1-B", "V2.1-D", "V2.1-E")
         or (signal.get("variant") == "V2.1-B2"
             and _runner_pre.get("two_stage")))
    partial_price = (
        entry + sign * partial_r * risk
        if partial_fraction and partial_r and not _runner_on else None)
    be_price = (
        entry + sign * be_after_r * risk
        if partial_fraction and be_after_r and not _runner_on else None)

    mfe_r = mae_r = 0.0
    mae_at = None  # post-entry retest depth (Andy 14 Dec: logged, not gated)
    mfe_at = None  # research-team logging 23 Dec: MAE/MFE timing
    exit_price = close_reason = closed_at = None
    reached_dol = False
    dol_reached_at = None
    measurement_done = dol_price is None
    partial_taken = False
    be_external_taken = False
    partial_exit_price = None
    # Andy 24 Dec 11:36 EQ partial (+eq-partial-targets):
    # 50% exits at PD EQ, remainder stop -> breakeven
    # (ratchet only; +1R lock floor still wins). Signals
    # without eq_partial_price (pre-phase, C) unchanged.
    eq_partial_price = signal.get("eq_partial_price")
    if eq_partial_price is not None and \
            sign * (eq_partial_price - entry) <= 0:
        eq_partial_price = None
    eq_partial_fraction = signal.get("eq_partial_fraction") or 0.5
    eq_partial_taken = False
    eq_partial_exit_price = None
    eq_partial_events = []
    active_stop = stop
    # Trend runner (Andy 18 Dec 10:34): A/D/E trend-aligned only
    # (engine stamps trend_runner; B/B2/C never carry it).  As
    # each level is reached, target extends to the next mapped
    # level and the stop trails: breakeven first, then locks the
    # prior level.  Cap: trading-day end (cap_time), max
    # extensions, ladder exhausted -> TARGET_HIT at final level.
    runner = signal.get("trend_runner") or {}
    runner_enabled = bool(runner.get("enabled")) and \
        (signal.get("variant") in ("V2.1-A", "V2.1-B", "V2.1-D", "V2.1-E")
         or (signal.get("variant") == "V2.1-B2"
             and runner.get("two_stage")))
    runner_levels = []
    if runner_enabled:
        for lv in runner.get("levels") or []:
            price = lv.get("price") if isinstance(lv, dict) else lv
            label = lv.get("label") if isinstance(lv, dict) else None
            if price is not None and sign * (price - entry) > 0:
                runner_levels.append({"label": label, "price": price})
        runner_levels.sort(key=lambda lv: sign * lv["price"])
    runner_cap = None
    if runner_enabled and runner.get("cap_time"):
        try:
            runner_cap = datetime.fromisoformat(
                str(runner["cap_time"]).replace("Z", "+00:00"))
        except ValueError:
            runner_cap = None
    runner_max_ext = runner.get("max_extensions") or 6
    # Runner starts aiming at the NEAREST level and extends
    # level by level (Andy 18 Dec), even when the entry gate
    # used the extended trend target for planned RR.
    active_target = target
    if runner_enabled:
        nearest = signal.get("nearest_level") or {}
        nearest_price = nearest.get("price") \
            if isinstance(nearest, dict) else nearest
        if nearest_price is not None and \
                sign * (nearest_price - entry) > 0 and \
                sign * (target - nearest_price) > 0:
            active_target = nearest_price
    runner_events = []
    runner_extensions = 0
    levels_reached = []  # prices, in reach order
    trail_buffer = runner.get("trail_buffer_points")
    trail_buffer = 10.0 if trail_buffer is None else trail_buffer
    candle_history = []  # closed 5M mids, for FVG/displacement
    confirm_history = []  # incl. pre-entry, for two-stage verdict
    runner_remaining = 1.0
    runner_partials = []  # {fraction, price, at, level}
    runner_realised_r = 0.0  # fraction-weighted
    two_stage_on = bool(runner.get("two_stage")) and runner_enabled
    two_stage_detail = runner.get("two_stage_detail") or {}
    two_stage_session_open = None
    if two_stage_on and two_stage_detail.get("session_open"):
        try:
            two_stage_session_open = datetime.fromisoformat(
                str(two_stage_detail["session_open"]).replace("Z","+00:00"))
        except ValueError:
            two_stage_session_open = None
    runner_upgraded = False
    confirm_detail = None
    # Variant F trailing (Andy 21 Dec 2026 23:57, "not too
    # scared but not too greedy"): no trail before +1R, stop to
    # breakeven at +1R, then trail behind most recent completed
    # 15M swing / passed key level minus buffer, tightening
    # only, applied from the next candle (no intrabar lookahead).
    # Full position to target or trailed stop; no partials.
    # F-anticipatory plans carry f_limit (same trail fields);
    # reactive F carries fvg_limit.  Either arms the F trail.
    fvg_trail = signal.get("fvg_limit") or signal.get("f_limit") or {}
    fvg_trail_on = signal.get("variant") == "V2.1-F" and bool(fvg_trail)
    fvg_be_r = fvg_trail.get("trail_be_r") or 1.0
    fvg_trail_buffer = fvg_trail.get("trail_buffer_points")
    fvg_trail_buffer = 10.0 if fvg_trail_buffer is None \
        else fvg_trail_buffer
    fvg_trail_levels = []
    if fvg_trail_on:
        for lv in fvg_trail.get("trail_levels") or []:
            price = lv.get("price") if isinstance(lv, dict) else lv
            if price is not None and sign * (price - entry) > 0:
                fvg_trail_levels.append(
                    {"label": lv.get("label") if isinstance(lv, dict)
                     else None, "price": price})
    fvg_be_taken = False
    fvg_trail_events = []
    # +1R stop-lock state (A/D/E/F only; see docstring).
    _plus1r_flag = signal.get("plus1r_lock_enabled")
    plus1r_enabled = (signal.get("variant") in PLUS1R_LOCK_VARIANTS
                      if _plus1r_flag is None else bool(_plus1r_flag))
    plus1r_r = signal.get("plus1r_lock_r") or 1.0
    plus1r_price = entry + sign * plus1r_r * risk
    plus1r_from = PLUS1R_LOCK_FROM
    if isinstance(signal.get("plus1r_lock_from"), str):
        try:
            plus1r_from = datetime.fromisoformat(
                signal["plus1r_lock_from"].replace("Z", "+00:00"))
        except ValueError:
            pass
    plus1r_armed = False
    plus1r_events = []
    # Step trailing lock state (see header).  When enabled it
    # supersedes +1R arming; reversal exit keys off either.
    _step_flag = signal.get("step_trail_enabled")
    step_enabled = (signal.get("variant") in STEP_TRAIL_VARIANTS
                    if _step_flag is None else bool(_step_flag))
    step_from = STEP_TRAIL_FROM
    if isinstance(signal.get("step_trail_from"), str):
        try:
            step_from = datetime.fromisoformat(
                signal["step_trail_from"].replace("Z", "+00:00"))
        except ValueError:
            pass
    # Supersede +1R arming only for trades opened under the
    # step phase (or explicit harness override); already-open
    # pre-phase trades keep any +1R floor and gain step above.
    step_supersedes_plus1r = step_enabled and (
        _step_flag is True
        or (opened_dt is not None and opened_dt >= step_from))
    step_armed = False
    step_floor_r = 0.0
    step_price = None
    step_events = []
    # Hybrid lock state (see header).
    _hybrid_flag = signal.get("hybrid_lock_enabled")
    hybrid_enabled = (signal.get("variant") in HYBRID_LOCK_VARIANTS
                      if _hybrid_flag is None else bool(_hybrid_flag))
    hybrid_from = HYBRID_LOCK_FROM
    if isinstance(signal.get("hybrid_lock_from"), str):
        try:
            hybrid_from = datetime.fromisoformat(
                signal["hybrid_lock_from"].replace("Z", "+00:00"))
        except ValueError:
            pass
    hybrid_armed = False
    hybrid_floor_r = 0.0
    hybrid_price = None
    hybrid_events = []

    def _lock_floor_price():
        cands = [entry]
        if plus1r_armed:
            cands.append(plus1r_price)
        if step_armed and step_price is not None:
            cands.append(step_price)
        if hybrid_armed and hybrid_price is not None:
            cands.append(hybrid_price)
        return max(cands, key=lambda px: sign * px)
    # Capped serious-reversal exit state (see header).  Default
    # by variant like the lock; explicit signal flag wins
    # (backtest harness overrides).  Requires the lock armed,
    # so a signal with the lock disabled can never exit this way.
    _reversal_flag = signal.get("reversal_exit_enabled")
    reversal_enabled = (signal.get("variant") in PLUS1R_LOCK_VARIANTS
                        if _reversal_flag is None
                        else bool(_reversal_flag))
    reversal_from = REVERSAL_EXIT_FROM
    if isinstance(signal.get("reversal_exit_from"), str):
        try:
            reversal_from = datetime.fromisoformat(
                signal["reversal_exit_from"].replace("Z", "+00:00"))
        except ValueError:
            pass
    # Acceptance exit (PD EQ study 23 Dec 2026): S/R fade
    # plans exit at market after 3 consecutive 5m closes
    # beyond entry+5 against the fade (level accepted, not
    # rejected) instead of riding to the full stop.
    # Backtest EQ touches: -88.3R -> -72.0R.  Flag on signal.
    acceptance_enabled = bool(signal.get("acceptance_exit_enabled"))
    acceptance_closes = 0
    reversal_max_close_r = signal.get("reversal_exit_max_close_r")
    if reversal_max_close_r is None:
        reversal_max_close_r = REVERSAL_EXIT_MAX_CLOSE_R

    def tighten_stop(new_stop):
        """Ratchet active_stop favourable only (floor rule)."""
        nonlocal active_stop
        if sign * (new_stop - active_stop) > 0:
            active_stop = new_stop
            return True
        return False

    for candle in candles_5m or []:
        start = candle_start(candle)
        # Reversal exit requires the lock armed at candle start
        # (study definition): the arming candle itself, whose
        # close is past +1R in favour, can never reversal-exit.
        plus1r_armed_at_start = plus1r_armed or step_armed or hybrid_armed
        confirm_history.append(candle)
        if opened_dt is not None and start is not None and start < opened_dt:
            continue
        if direction == "LONG":
            open_ = candle.get("bid_open", candle["open"])
            high = candle.get("bid_high", candle["high"])
            low = candle.get("bid_low", candle["low"])
            fav = (high - entry) / risk
            adv = (entry - low) / risk
            stop_hit = open_ <= active_stop or low <= active_stop
            target_hit = open_ >= active_target or high >= active_target
            dol_hit = dol_price is not None and high >= dol_price
            partial_hit = partial_price is not None and (
                open_ >= partial_price or high >= partial_price)
            be_hit = be_price is not None and (
                open_ >= be_price or high >= be_price)
            be_external_hit = be_external_price is not None and (
                open_ >= be_external_price
                or high >= be_external_price)
            eq_partial_hit = eq_partial_price is not None and (
                open_ >= eq_partial_price
                or high >= eq_partial_price)
        else:
            open_ = candle.get("ask_open", candle["open"])
            high = candle.get("ask_high", candle["high"])
            low = candle.get("ask_low", candle["low"])
            fav = (entry - low) / risk
            adv = (high - entry) / risk
            stop_hit = open_ >= active_stop or high >= active_stop
            target_hit = open_ <= active_target or low <= active_target
            dol_hit = dol_price is not None and low <= dol_price
            partial_hit = partial_price is not None and (
                open_ <= partial_price or low <= partial_price)
            be_hit = be_price is not None and (
                open_ <= be_price or low <= be_price)
            be_external_hit = be_external_price is not None and (
                open_ <= be_external_price
                or low <= be_external_price)
            eq_partial_hit = eq_partial_price is not None and (
                open_ <= eq_partial_price
                or low <= eq_partial_price)

        if not measurement_done or exit_price is None:
            if fav > mfe_r:
                mfe_at = start
            mfe_r = max(mfe_r, fav)
            if adv > mae_r:
                mae_r = adv
                mae_at = start

        if exit_price is None:
            if runner_enabled and runner_cap is not None \
                    and start is not None and start >= runner_cap:
                # Trading-day cap: out at candle open, runner done.
                exit_price = open_
                close_reason = "TREND_RUNNER_DAY_END"
                closed_at = start
            elif stop_hit:  # stop-first, gap fills at open
                gap = (direction == "LONG" and open_ <= active_stop) or \
                    (direction == "SHORT" and open_ >= active_stop)
                exit_price = open_ if gap else active_stop
                close_reason = (
                    "HYBRID_LOCK_HIT" if hybrid_armed
                    and hybrid_price is not None
                    and abs(active_stop - hybrid_price) < 1e-9
                    else "STEP_TRAIL_HIT" if step_armed
                    and step_price is not None
                    and abs(active_stop - step_price) < 1e-9
                    else "PLUS1R_LOCK_HIT" if plus1r_armed
                    and abs(active_stop - plus1r_price) < 1e-9
                    else "TRAILED_STOP_HIT" if runner_extensions
                    or step_armed or hybrid_armed
                    or (plus1r_armed
                        and sign * (active_stop - plus1r_price) > 0)
                                or (runner_enabled
                                    and active_stop != stop
                                    and not be_external_taken)
                                or (fvg_trail_on and fvg_be_taken
                                    and sign * (active_stop - entry) > 0)
                                else "BE_STOP_HIT" if partial_taken
                                or eq_partial_taken
                                or be_external_taken
                                or (fvg_trail_on and fvg_be_taken)
                                else "STOP_HIT")
                closed_at = start
            else:
                if not eq_partial_taken and eq_partial_hit:
                    gap = (direction == "LONG"
                           and open_ >= eq_partial_price) or \
                        (direction == "SHORT"
                         and open_ <= eq_partial_price)
                    eq_partial_exit_price = open_ if gap \
                        else eq_partial_price
                    eq_partial_taken = True
                    tighten_stop(entry)  # BE remainder; lock floor wins
                    eq_partial_events.append({
                        "type": "EQ_PARTIAL_TAKEN",
                        "fraction": eq_partial_fraction,
                        "price": eq_partial_exit_price,
                        "label": signal.get("eq_partial_label"),
                        "at": start.isoformat() if start else None,
                        "new_stop": active_stop})
                if not partial_taken and partial_hit:
                    gap = (direction == "LONG" and open_ >= partial_price) \
                        or (direction == "SHORT"
                            and open_ <= partial_price)
                    partial_exit_price = open_ if gap else partial_price
                    partial_taken = True
                if partial_taken and be_hit:
                    tighten_stop(entry)  # B BE runner (no +1R lock on B)
                if be_external_hit and not be_external_taken:
                    be_external_taken = True
                    tighten_stop(entry)  # B2 BE (no +1R lock on B2)
                if target_hit:
                    reached = active_target
                    if runner_enabled:
                        # Partial at each level: 50% first, then
                        # 25% of remaining (Andy 18 Dec 10:36).
                        frac = 0.50 * runner_remaining \
                            if not runner_partials \
                            else 0.25 * runner_remaining
                        gap_p = (direction == "LONG"
                                 and open_ >= reached) or \
                            (direction == "SHORT"
                             and open_ <= reached)
                        partial_price_hit = open_ if gap_p else reached
                        runner_remaining -= frac
                        runner_realised_r += frac * sign * \
                            (partial_price_hit - entry) / risk
                        runner_partials.append({
                            "fraction": frac,
                            "price": partial_price_hit,
                            "level": reached,
                            "at": start.isoformat() if start else None,
                        })
                        runner_events.append({
                            "type": "PARTIAL_TAKEN",
                            "fraction": frac,
                            "remaining": runner_remaining,
                            "price": partial_price_hit,
                            "level": reached,
                            "at": start.isoformat() if start else None,
                        })
                    if two_stage_on and not runner_partials:
                        pass  # partial just taken above
                    if two_stage_on and len(runner_partials)==1 \
                            and not runner_upgraded:
                        # Stage 2 verdict at nearest level: runner
                        # continues only on confirmation (history
                        # incl. current candle).
                        confirmed, confirm_detail = \
                            _two_stage_confirmed(
                                confirm_history, sign,
                                two_stage_detail.get("adr20"),
                                two_stage_session_open)
                        if confirmed:
                            runner_upgraded = True
                            runner_events.append({
                                "type": "RUNNER_UPGRADED",
                                "at": start.isoformat() if start else None,
                                "level": reached,
                                "confirm": confirm_detail})
                        else:
                            runner_events.append({
                                "type": "RUNNER_NOT_CONFIRMED",
                                "at": start.isoformat() if start else None,
                                "level": reached,
                                "confirm": confirm_detail})
                            gap = (direction == "LONG"
                                   and open_ >= reached) or \
                                (direction == "SHORT"
                                 and open_ <= reached)
                            exit_price = open_ if gap else reached
                            close_reason = "RUNNER_NOT_CONFIRMED"
                            closed_at = start
                    next_levels = [
                        lv for lv in runner_levels
                        if sign * (lv["price"] - reached) > 0] \
                        if runner_enabled and exit_price is None else []
                    if next_levels and \
                            runner_extensions < runner_max_ext:
                        # Extend to next level; trail stop BE
                        # first, then lock prior reached level.
                        levels_reached.append(reached)
                        new_target = next_levels[0]
                        runner_extensions += 1
                        runner_events.append({
                            "type": "TARGET_EXTENDED",
                            "at": start.isoformat() if start else None,
                            "reached_level": reached,
                            "new_target": new_target["price"],
                            "new_target_label": new_target["label"],
                            "extension": runner_extensions,
                        })
                        active_target = new_target["price"]
                        trailed = entry if runner_extensions == 1 \
                            else levels_reached[-2]
                        if sign * (trailed - active_stop) > 0:
                            active_stop = trailed
                            runner_events.append({
                                "type": "STOP_TRAILED",
                                "reason": "BREAKEVEN"
                                if runner_extensions == 1
                                else "PRIOR_LEVEL",
                                "at": start.isoformat()
                                if start else None,
                                "new_stop": active_stop,
                                "extension": runner_extensions,
                            })
                    elif exit_price is None:
                        gap = (direction == "LONG"
                               and open_ >= active_target) or \
                            (direction == "SHORT"
                             and open_ <= active_target)
                        exit_price = open_ if gap else active_target
                        close_reason = "TARGET_HIT"
                        closed_at = start

        # FVG / displacement trailing (Andy 18 Dec 10:35): after
        # this candle closes, inch the stop behind the latest
        # aligned FVG far edge / strong displacement extreme,
        # minus buffer so a pullback into the FVG survives.
        # Ratchet favourable only, and only once the anchor
        # locks at least breakeven.  Applies from next candle.
        candle_history.append(candle)
        if runner_enabled and exit_price is None \
                and opened_dt is not None and start is not None \
                and start >= opened_dt and len(candle_history) >= 3:
            anchors = []
            c1, _c2, c3 = candle_history[-3:]
            if sign > 0 and c3["low"] > c1["high"]:
                anchors.append(("FVG", c1["high"] - trail_buffer))
            if sign < 0 and c3["high"] < c1["low"]:
                anchors.append(("FVG", c1["low"] + trail_buffer))
            body = sign * (candle["close"] - candle["open"])
            rng = candle["high"] - candle["low"]
            prior_bodies = [
                abs(c["close"] - c["open"])
                for c in candle_history[-11:-1]]
            if body > 0 and rng > 0 and body / rng >= 0.50 \
                    and prior_bodies and body >= 1.20 * (
                        sum(prior_bodies) / len(prior_bodies)):
                extreme = candle["low"] if sign > 0 else candle["high"]
                anchors.append(
                    ("DISPLACEMENT", extreme - sign * trail_buffer))
            for reason, anchor in anchors:
                floor = _lock_floor_price()
                if sign * (anchor - floor) >= 0 and \
                        sign * (anchor - active_stop) > 0:
                    active_stop = anchor
                    runner_events.append({
                        "type": "STOP_TRAILED", "reason": reason,
                        "at": start.isoformat(),
                        "new_stop": active_stop,
                        "extension": runner_extensions,
                    })

        # Variant F trail ratchet (applies from next candle).
        if fvg_trail_on and exit_price is None \
                and opened_dt is not None and start is not None \
                and start >= opened_dt:
            if not fvg_be_taken and fav >= fvg_be_r:
                fvg_be_taken = True
                if sign * (entry - active_stop) > 0:
                    tighten_stop(entry)
                    fvg_trail_events.append({
                        "type": "STOP_TRAILED", "reason": "BREAKEVEN_1R",
                        "at": start.isoformat(),
                        "new_stop": active_stop})
            if fvg_be_taken:
                anchors = []
                for lv in fvg_trail_levels:
                    passed = (high >= lv["price"] if sign > 0
                              else low <= lv["price"])
                    if passed:
                        anchors.append((
                            "PASSED_KEY_LEVEL",
                            lv["price"] - sign * fvg_trail_buffer,
                            lv.get("label")))
                # Completed 15M buckets from 5M history; fractal
                # swing (2 buckets either side) in trade direction.
                buckets = {}
                for c in candle_history:
                    cs = candle_start(c)
                    if cs is None:
                        continue
                    bucket = cs.replace(
                        minute=(cs.minute // 15) * 15,
                        second=0, microsecond=0)
                    row = buckets.setdefault(bucket, {
                        "high": c["high"], "low": c["low"], "n": 0})
                    row["high"] = max(row["high"], c["high"])
                    row["low"] = min(row["low"], c["low"])
                    row["n"] += 1
                keys = sorted(k for k, v in buckets.items()
                              if v["n"] >= 3)
                for j in range(2, len(keys) - 2):
                    window = [buckets[keys[x]]
                              for x in range(j - 2, j + 3)]
                    centre = buckets[keys[j]]
                    if sign > 0 and centre["low"] == min(
                            w["low"] for w in window):
                        anchors.append((
                            "SWING_15M",
                            centre["low"] - fvg_trail_buffer, None))
                    if sign < 0 and centre["high"] == max(
                            w["high"] for w in window):
                        anchors.append((
                            "SWING_15M",
                            centre["high"] + fvg_trail_buffer, None))
                for reason, anchor, label in anchors:
                    floor = _lock_floor_price()
                    if sign * (anchor - floor) >= 0 and \
                            sign * (anchor - active_stop) > 0:
                        active_stop = anchor
                        fvg_trail_events.append({
                            "type": "STOP_TRAILED", "reason": reason,
                            "label": label,
                            "at": start.isoformat(),
                            "new_stop": active_stop})

        # +1R stop-lock arming: 5M close past +1R (bid close
        # long / ask close short), effective next candle via
        # stop_hit being computed at candle start.  Wick-only
        # excursions do not arm.  Post-deploy closes only.
        close_px = (candle.get("bid_close", candle["close"])
                    if direction == "LONG"
                    else candle.get("ask_close", candle["close"]))
        _hybrid_live = hybrid_enabled and start is not None \
            and start >= hybrid_from
        if (plus1r_enabled or _hybrid_live) and not plus1r_armed \
                and not (step_supersedes_plus1r and not _hybrid_live) \
                and exit_price is None \
                and start is not None and start >= plus1r_from \
                and (opened_dt is None or start >= opened_dt):
            if sign * (close_px - plus1r_price) > 0:
                plus1r_armed = True
                tighten_stop(plus1r_price)
                plus1r_events.append({
                    "type": "PLUS1R_LOCK_ARMED",
                    "at": start.isoformat(),
                    "close": close_px,
                    "lock_price": plus1r_price,
                    "new_stop": active_stop})

        # Step trailing lock arming/ratchet: intrabar touch
        # of +2R locks +1R, +3R locks +2R, etc. (floor =
        # floor(fav) - 1).  Applied here, after intrabar
        # stop/target resolution, so it binds from the next
        # candle; stop-first order within the touch candle
        # is unchanged.  Ratchet favourable only.
        if step_enabled and not _hybrid_live and exit_price is None \
                and start is not None and start >= step_from \
                and (opened_dt is None or start >= opened_dt) \
                and fav >= 2.0:
            import math as _math
            new_floor_r = float(_math.floor(fav) - 1)
            if new_floor_r > step_floor_r:
                first = not step_armed
                step_armed = True
                step_floor_r = new_floor_r
                step_price = entry + sign * step_floor_r * risk
                tighten_stop(step_price)
                step_events.append({
                    "type": "STEP_TRAIL_ARMED" if first
                    else "STEP_TRAIL_RATCHETED",
                    "at": start.isoformat(),
                    "fav_r": round(fav, 4),
                    "floor_r": step_floor_r,
                    "lock_price": step_price,
                    "new_stop": active_stop})

        # Hybrid lock ratchet: touch +2R -> stop +1.5R,
        # +3R -> +2R, +4R -> +3R, etc. (+1R floor comes from
        # the restored +1R lock above).  Binds next candle,
        # ratchet favourable only.
        if _hybrid_live and exit_price is None \
                and (opened_dt is None or start >= opened_dt) \
                and fav >= 2.0:
            import math as _math
            new_floor_r = 1.5 if fav < 3.0 else float(
                _math.floor(fav) - 1)
            if new_floor_r > hybrid_floor_r:
                first = not hybrid_armed
                hybrid_armed = True
                hybrid_floor_r = new_floor_r
                hybrid_price = entry + sign * hybrid_floor_r * risk
                tighten_stop(hybrid_price)
                hybrid_events.append({
                    "type": "HYBRID_LOCK_ARMED" if first
                    else "HYBRID_LOCK_RATCHETED",
                    "at": start.isoformat(),
                    "fav_r": round(fav, 4),
                    "floor_r": hybrid_floor_r,
                    "lock_price": hybrid_price,
                    "new_stop": active_stop})

        # Capped serious-reversal exit, at candle close (Andy
        # 23 Dec 2026; exactly the studied rev_post_disp_cap15).
        # Intrabar stop/target above already resolved first, so
        # a same-candle lock-stop or target touch wins; this
        # only fires on a still-open trade whose lock was armed
        # at candle start.  Displacement measured on mid OHLC,
        # prior bodies = 10 candles before this one; cap and
        # exit price on bid close (long) / ask close (short).
        if reversal_enabled and exit_price is None \
                and plus1r_armed_at_start \
                and start is not None and start >= reversal_from \
                and (opened_dt is None or start >= opened_dt):
            body = -sign * (candle["close"] - candle["open"])
            rng = candle["high"] - candle["low"]
            prior = [abs(c["close"] - c["open"])
                     for c in candle_history[-11:-1]]
            if body >= 25 and rng > 0 and body / rng >= 0.65 \
                    and prior and body >= 1.8 * (
                        sum(prior) / len(prior)):
                pos = (candle["close"] - candle["low"]) / rng
                rev = (pos <= 0.20) if sign > 0 else (pos >= 0.80)
                close_r = sign * (close_px - entry) / risk
                if rev and close_r <= reversal_max_close_r:
                    exit_price = close_px
                    close_reason = "REVERSAL_EXIT_DISP"
                    closed_at = start
                    plus1r_events.append({
                        "type": "REVERSAL_EXIT_DISP",
                        "at": start.isoformat(),
                        "close": close_px,
                        "close_r": close_r})

        # Acceptance exit at candle close (see header note).
        if acceptance_enabled and exit_price is None \
                and (opened_dt is None or start is None
                     or start >= opened_dt):
            if sign * (close_px - entry) < -5.0:
                acceptance_closes += 1
            else:
                acceptance_closes = 0
            if acceptance_closes >= 3:
                exit_price = close_px
                close_reason = "ACCEPTANCE_EXIT"
                closed_at = start
                plus1r_events.append({
                    "type": "ACCEPTANCE_EXIT",
                    "at": start.isoformat() if start else None,
                    "close": close_px,
                    "close_r": sign * (close_px - entry) / risk})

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
        if return_open_state:
            # Display truth for city-now/dashboard (Andy audit
            # 24 Dec): resolver active stop incl. hybrid/step/
            # +1R floors, not the original signal stop.
            return {
                "open_state": True,
                "signal_id": signal.get("signal_id"),
                "variant": signal.get("variant"),
                "active_stop": active_stop,
                "original_stop": stop,
                "active_target": active_target,
                "mfe_r": mfe_r, "mae_r": mae_r,
                "eq_partial_taken": eq_partial_taken,
                "eq_partial_price": eq_partial_price,
                "partial_taken": partial_taken or eq_partial_taken,
                "hybrid_lock_armed": hybrid_armed,
                "hybrid_lock_floor_r": hybrid_floor_r if hybrid_armed else None,
                "hybrid_lock_price": hybrid_price,
                "step_trail_armed": step_armed,
                "step_trail_floor_r": step_floor_r if step_armed else None,
                "plus1r_lock_armed": plus1r_armed,
                "plus1r_lock_price": plus1r_price,
            }
        return None
    runner_r = sign * (exit_price - entry) / risk
    eq_partial_gross_r = None
    if eq_partial_taken:
        eq_partial_gross_r = sign * \
            (eq_partial_exit_price - entry) / risk
    if runner_enabled and runner_partials:
        gross_r = runner_realised_r + runner_remaining * runner_r
        partial_gross_r = None
    elif eq_partial_taken:
        partial_gross_r = eq_partial_gross_r
        gross_r = eq_partial_fraction * eq_partial_gross_r \
            + (1 - eq_partial_fraction) * runner_r
    elif partial_taken:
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
        "partial_taken": partial_taken or eq_partial_taken,
        "eq_partial_taken": eq_partial_taken,
        "eq_partial_price": eq_partial_price,
        "eq_partial_exit_price": eq_partial_exit_price,
        "eq_partial_fraction": eq_partial_fraction
        if eq_partial_price is not None else None,
        "eq_partial_r_realised": eq_partial_gross_r,
        "eq_partial_events": eq_partial_events,
        "be_external_taken": be_external_taken,
        "be_external_price": be_external_price,
        "partial_r_realised": partial_gross_r,
        "mfe_r": mfe_r,
        "mae_r": mae_r,
        # Research-team logging (23 Dec 2026, report 05 #3):
        # excursion timing; measurement window matches mfe_r
        # (may extend past exit while DOL measurement runs).
        "mfe_at": ((mfe_at + timedelta(minutes=5)).isoformat()
                   if mfe_at else None),
        "mae_at": ((mae_at + timedelta(minutes=5)).isoformat()
                   if mae_at else None),
        "mae_before_mfe": (
            None if mae_at is None or mfe_at is None
            else mae_at < mfe_at),
        "time_to_mfe_min": (
            round((mfe_at - opened_dt).total_seconds() / 60, 1)
            if mfe_at and opened_dt else None),
        "time_to_mae_min": (
            round((mae_at - opened_dt).total_seconds() / 60, 1)
            if mae_at and opened_dt else None),
        "hold_minutes": (
            round((closed_at - opened_dt).total_seconds() / 60, 1)
            if closed_at and opened_dt else None),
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
        "trend_runner": runner_enabled,
        "runner_extensions": runner_extensions,
        "runner_events": runner_events,
        "final_target": active_target,
        "final_stop": active_stop,
        "runner_partials": runner_partials,
        "ny_gap": signal.get("ny_gap"),
        "ny_gap_reversal": bool((signal.get("ny_gap") or {}).get("reversal_entry")),
        "two_stage": two_stage_on,
        "runner_upgraded": runner_upgraded if two_stage_on else None,
        "runner_confirm_detail": confirm_detail,
        "runner_remaining_fraction": runner_remaining
        if runner_enabled else None,
        "fvg_trail": fvg_trail_on,
        "fvg_be_taken": fvg_be_taken if fvg_trail_on else None,
        "fvg_trail_events": fvg_trail_events,
        "plus1r_lock_enabled": plus1r_enabled,
        "plus1r_lock_armed": plus1r_armed,
        "plus1r_lock_price": plus1r_price,
        "plus1r_lock_events": plus1r_events,
        "step_trail_enabled": step_enabled,
        "step_trail_armed": step_armed,
        "step_trail_floor_r": step_floor_r if step_armed else None,
        "step_trail_price": step_price,
        "step_trail_events": step_events,
        "hybrid_lock_enabled": hybrid_enabled,
        "hybrid_lock_armed": hybrid_armed,
        "hybrid_lock_floor_r": hybrid_floor_r if hybrid_armed else None,
        "hybrid_lock_price": hybrid_price,
        "hybrid_lock_events": hybrid_events,
        "reversal_exit_enabled": reversal_enabled,
        "reversal_exit_max_close_r": reversal_max_close_r,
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
    records = effective_records(read_records(path))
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
