"""Code-only shadow evaluator for pure-R8 v2.1.

Plain script, no LLM in the loop: poll the OANDA Nasdaq snapshot
every 1-5 minutes in session, run all three pre-registered v2.1
variants (A/B/C, never pooled), log shadow signals, outcomes and
near-miss audit events to the shadow journal.

Gate: a separate ``shadow_on`` flag in the watch state file,
default off, distinct from ``city_on`` / ``city_hold``.  The
evaluator shadow-runs only when ``shadow_on`` is true; Mordor's
hold is untouched either way, and shadow observation never records
a demo trade or places an order.  Shadow start waits for the dial
freeze after the Sun 13 Dec 2026 masterclass and Andy's explicit
go — nothing here flips the flag, and no cron/service is started
by this build.

Other gates: outside Asia/London hours or weekends -> idle.
Fetch failures back off exponentially (30s doubling to a 300s
cap) and retry at that backoff, NOT after the full 300s interval
(22 Dec 2026 coverage fix: the old max(interval, backoff) wait
turned every transient failure into a 5+ minute hole, and poll
cadence is now measured from poll start so slow polls do not push
the next one out).  Stale-feed state (consecutive failures, age of
last OK poll, last error) is logged every poll for the Saturday
review; no gap pings, per Andy 15 Dec.  Guards (caps, cooldown, one-open,
daily-loss, no-flip, short cap) are derived per variant from the
shadow journal each poll, keeping the engine stateless.

Usage (later, after Andy's go):
    python -m execution.shadow_evaluator --log <path> --interval 300
    python -m execution.shadow_evaluator --once   # single poll
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import time
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from agents.magnets import parse_candle_time
from agents.r8v2_config import DEFAULT_R8V2_CONFIG, VARIANTS
from execution import chart_map, research_logging, shadow_journal, sim_account
from execution.shadow_summary import (
    SummaryPublisher, build_live_tick, publish_live_tick)

BRISBANE = ZoneInfo("Australia/Brisbane")
REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STATE_FILE = (
    Path.home()
    / "workspace/goals/ai-trading-city-integration/hidden_files"
    / "trading-watch-state.json"
)
MIN_INTERVAL_SECONDS = 60
MAX_INTERVAL_SECONDS = 300
BACKOFF_START_SECONDS = 30
BACKOFF_CAP_SECONDS = 300
STALE_FEED_SECONDS = 900  # no OK poll this long = stale (logged only)
# Live current-state snapshot (Andy 23 Dec 2026 12:38: Oni
# misread a pending-limit record as current price).  Written
# every poll from the fetched snapshot -- latest candle +
# bid/ask + pending limits + open trades -- so "what's price"
# is answered from fresh data, never inferred from audits.
CITY_NOW_FILE = (
    Path.home()
    / "workspace/goals/ai-trading-city-integration/hidden_files"
    / "city-now.json"
)


def _notify_watchdog():
    """systemd WatchdogSec heartbeat (no-op outside systemd).

    The unit sets WatchdogSec=600; the loop notifies each sleep
    chunk and around each poll, so a genuinely hung poll is
    killed and restarted by systemd instead of silently eating
    coverage.  Never raises.
    """
    addr = os.environ.get("NOTIFY_SOCKET")
    if not addr:
        return
    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            if addr.startswith("@"):
                addr = "\0" + addr[1:]
            sock.sendto(b"WATCHDOG=1", addr)
        finally:
            sock.close()
    except Exception:
        pass


def read_shadow_state(state_file=DEFAULT_STATE_FILE):
    """(shadow_on, reason).  Missing/unreadable/false = off.

    ``shadow_on`` is distinct from ``city_on`` / ``city_hold``:
    shadow observation neither needs nor changes Mordor's state.
    """
    try:
        watch = json.loads(Path(state_file).read_text(encoding="utf-8"))
    except Exception:
        return False, "watch state unreadable — shadow off (fail closed)"
    if watch.get("shadow_on") is True:
        return True, "shadow_on is true"
    return False, "shadow_on is not true (default off)"


# Backwards-compatible alias for the plumbing-era name; semantics
# are now the shadow gate above, not the city hold.
def read_hold_state(state_file=DEFAULT_STATE_FILE, city_state_file=None):
    on, reason = read_shadow_state(state_file)
    return (not on), reason


def in_session(now):
    """Asia + London + NY A+ hours, Brisbane (phase 2 + NY A+,
    Andy 14 Dec 23:56): poll Mon-Fri from 09:00, through London
    and the NY A+ window to 07:00 Tue-Sat mornings.  Sweep flags
    in NY are logged by the engine during these polls."""
    local = now.astimezone(BRISBANE)
    t = local.time()
    # Continuous window (Andy 23 Dec 2026 17:33): open 08:00
    # Brisbane Mon-Fri, through Asia/London/NY to 07:00
    # Tue-Sat; only closed 07:00-08:00.
    if local.weekday() < 5 and t >= dtime(8, 0):
        return True
    # Overnight: London tail + NY A+ window (Tue-Sat mornings;
    # Mon early is Sunday in NY, market closed).
    return local.weekday() in (1, 2, 3, 4, 5) and t < dtime(7, 0)


def market_closed_label(now):
    """Configured market-closed label at `now`, else None.
    Christmas Day 2026 guard (Andy 24 Dec): NAS100 until
    04:15 Brisbane Fri 25 Dec, then closed all day."""
    local = now.astimezone(BRISBANE)
    for start_iso, end_iso, label in \
            DEFAULT_R8V2_CONFIG.market_closed_windows:
        start = datetime.fromisoformat(start_iso).replace(
            tzinfo=BRISBANE)
        end = datetime.fromisoformat(end_iso).replace(
            tzinfo=BRISBANE)
        if start <= local < end:
            return label
    return None


def trading_day_window(now):
    """(start, end) of current 09:00-09:00 Brisbane trading day.

    Andy 18 Dec 2026: a London loss closing 00:20 should count
    against the day it was traded, not lock out the next Asia/
    London.  Day runs Asia open to next Asia open.
    """
    local = now.astimezone(BRISBANE)
    start = local.replace(
        hour=DEFAULT_R8V2_CONFIG.trading_day_start_hour,
        minute=0, second=0, microsecond=0)
    if local < start:
        start -= timedelta(days=1)
    return start, start + timedelta(days=1)


def _entry_event_key(sig, outcome):
    # Variant F counts separately toward the daily net stop
    # (Andy 21 Dec 2026), like C/D/E-alone; A/B/B2/E shared-entry
    # counting is unchanged.
    if sig and sig.get("variant") in ("V2.1-F", "V2.1-G"):
        # G counts separately too (Andy 22 Dec 2026 evening).
        return (sig.get("variant"), sig.get("signal_id"))
    if sig:
        return (
            sig.get("trigger_time") or sig.get("opened_at"),
            sig.get("direction"),
            round(sig.get("entry") or 0, 2),
            # stop excluded: E shares A entry, tighter stop (18 Dec)
            round(sig.get("target") or 0, 2),
        )
    return ("signal", outcome.get("signal_id"))


def _closed_events(rows, now):
    """{event_key: [outcome rows]} closed in trading-day window."""
    start, end = trading_day_window(now)
    rows = shadow_journal.effective_records(rows)
    signals = {
        r.get("signal_id"): r for r in rows
        if r.get("record_type") == "signal" and r.get("signal_id")
    }
    events = {}
    for r in rows:
        if r.get("record_type") != "outcome":
            continue
        if r.get("variant") == research_logging.RESEARCH_TAG_VARIANT:
            continue  # logging-only tag; never a guard input
        if r.get("outcome_r") is None:
            continue
        closed = parse_candle_time(r.get("closed_at"))
        if closed is None:
            continue
        closed_local = closed.astimezone(BRISBANE)
        if not (start <= closed_local < end):
            continue
        key = _entry_event_key(signals.get(r.get("signal_id")), r)
        events.setdefault(key, []).append(r)
    return events


# Representative outcome per entry event: Variant A basis for the
# shared A/B/B2 entry (Andy-primary, full position); C/D are
# separate events via their own entry/target in the key.
_REPRESENTATIVE_ORDER = ("V2.1-A", "V2.1-B2", "V2.1-B",
                         "V2.1-C", "V2.1-D", "V2.1-E", "V2.1-F",
                         "V2.1-G")
# Variants whose daily -3R pool is separate (own events only;
# other towers exclude them): G judged separately.
_SEPARATE_POOL = ("V2.1-G",)


def _event_variant(outcomes):
    rep = min(
        outcomes,
        key=lambda r: _REPRESENTATIVE_ORDER.index(r.get("variant"))
        if r.get("variant") in _REPRESENTATIVE_ORDER else 99)
    return rep.get("variant")


def daily_net_r(rows, now, variant=None):
    """Net realised R this trading day, wins offsetting losses.

    Andy 18 Dec 2026 10:01: daily net stop -3R replaces the
    max-2-losses cap.  A/B/B2 sharing an entry count ONCE on
    Variant A's outcome; C/D separate events count separately.
    """
    total = 0.0
    for outcomes in _closed_events(rows, now).values():
        # G daily stop counts separately (Andy 22 Dec evening):
        # G guards see only G events; other towers exclude G.
        ev = _event_variant(outcomes)
        if variant in _SEPARATE_POOL and ev != variant:
            continue
        if variant not in (None,) + _SEPARATE_POOL and \
                ev in _SEPARATE_POOL:
            continue
        rep = min(
            outcomes,
            key=lambda r: _REPRESENTATIVE_ORDER.index(r.get("variant"))
            if r.get("variant") in _REPRESENTATIVE_ORDER else 99)
        total += rep.get("outcome_r") or 0.0
    return round(total, 4)


def losses_today(rows, now, loss_threshold_r=None, variant=None):
    """Closed losing entry events this trading day (09:00-09:00).

    Now only a 4-loss sanity backstop behind the -3R daily net
    stop (Andy 18 Dec 2026).  A loss is any variant outcome for
    the event with outcome_r <= loss_threshold_r (default -0.5R),
    so breakeven stops alone do not count, but an A/B full stop
    beside a B2 breakeven does.
    """
    if loss_threshold_r is None:
        loss_threshold_r = DEFAULT_R8V2_CONFIG.loss_threshold_r
    return sum(
        1 for outcomes in _closed_events(rows, now).values()
        if not (variant in _SEPARATE_POOL
                and _event_variant(outcomes) != variant)
        and not (variant not in (None,) + _SEPARATE_POOL
                 and _event_variant(outcomes) in _SEPARATE_POOL)
        and any((r.get("outcome_r") or 0) <= loss_threshold_r
                for r in outcomes))


def guards_for_variant(rows, variant, now):
    """Engine guards derived from journal rows for one variant."""
    today = now.astimezone(BRISBANE).date()
    signals = [
        r for r in rows
        if r.get("record_type") == "signal" and r.get("variant") == variant
    ]
    outcomes = {
        r.get("signal_id"): r
        for r in shadow_journal.effective_records(rows)
        if r.get("record_type") == "outcome" and r.get("variant") == variant
    }

    def brisbane_date(value):
        parsed = parse_candle_time(value)
        return parsed.astimezone(BRISBANE).date() if parsed else None

    opened_today = [
        s for s in signals
        if brisbane_date(s.get("opened_at") or s.get("trigger_time")) == today
    ]
    realised_today = sum(
        (outcomes[s["signal_id"]].get("outcome_r") or 0.0)
        for s in signals
        if s.get("signal_id") in outcomes
        and brisbane_date(outcomes[s["signal_id"]].get("closed_at")) == today
    )
    entry_times = [
        parse_candle_time(s.get("opened_at") or s.get("trigger_time"))
        for s in signals
    ]
    entry_times = [t for t in entry_times if t is not None]
    return {
        "opened_today": len(opened_today),
        "losses_today": losses_today(rows, now, variant=variant),
        "daily_net_r": daily_net_r(rows, now, variant=variant),
        "shorts_today": sum(
            1 for s in opened_today if s.get("direction") == "SHORT"),
        "open_signal": any(
            s.get("signal_id") not in outcomes for s in signals),
        "last_entry_time": max(entry_times).isoformat() if entry_times else None,
        "daily_realised_r": realised_today,
        "flipped_origins": [
            (s["origin_price"], s["direction"]) for s in opened_today
            if s.get("origin_price") is not None
        ],
    }


def _default_fetchers():
    from execution.shadow_feed import get_nasdaq_snapshot

    # v2.1 is Nasdaq-only (gold deferred in the design).  Feed via
    # the registered custom.oanda helper (credential surrogate),
    # the supported path for a code-only service process.
    return {"nasdaq": get_nasdaq_snapshot}


def _default_engine(snapshot, context, config):
    from agents.r8v2_engine import evaluate_r8v2

    return evaluate_r8v2(snapshot, context=context, config=config)


def bigbeluga_trend_state(candles_15m):
    """Logging-only EMA12/25 trend state (23 Dec 2026).

    Port of the published logic of "Market Trend Levels
    Non-Repainting [BigBeluga X PineIndicators]" (TradingView
    open-source strategy by PineIndicators, concept credited
    to BigBeluga): fast EMA 12 vs slow EMA 25 crossover flags
    trend shift; trend level = low of bullish-cross candle /
    high of bearish-cross candle. Closed candles only (last
    snapshot bar may be in-progress and is dropped), so the
    flag cannot repaint. NOT an entry gate: Sep-Dec backtest
    showed flag entries late and EMA alignment hurt S/R fills
    (files/bigbeluga-market-trend-levels-2026-12-23.md).
    """
    rows=[c for c in (candles_15m or []) if c.get("close") is not None]
    if len(rows)>1: rows=rows[:-1]  # drop in-progress bar
    if len(rows)<30: return None
    def ema(vals,n):
        a=2/(n+1); e=None; out=[]
        for v in vals:
            e=v if e is None else a*v+(1-a)*e; out.append(e)
        return out
    closes=[float(c["close"]) for c in rows]
    fast,slow=ema(closes,12),ema(closes,25)
    last_cross=None
    for i in range(1,len(rows)):
        if fast[i-1]<=slow[i-1] and fast[i]>slow[i]:
            last_cross={"direction":"LONG","index":i,
                        "level":rows[i].get("low")}
        elif fast[i-1]>=slow[i-1] and fast[i]<slow[i]:
            last_cross={"direction":"SHORT","index":i,
                        "level":rows[i].get("high")}
    trend="LONG" if fast[-1]>slow[-1] else "SHORT"
    out={"trend":trend,"ema12":round(fast[-1],2),
         "ema25":round(slow[-1],2),
         "timeframe":"M15","logging_only":True,
         "source":"BigBeluga X PineIndicators EMA12/25"}
    if last_cross:
        c=rows[last_cross["index"]]
        ts=parse_candle_time(c.get("utc_time") or c.get("time"))
        out["last_cross"]={
            "direction":last_cross["direction"],
            "level":last_cross["level"],
            "candle_start_brisbane":(ts.astimezone(BRISBANE).isoformat()
                                     if ts else None),
            "bars_ago":len(rows)-1-last_cross["index"]}
    return out


def market_profile_state(candles_15m, price=None):
    """Logging-only prior-session market profile (23 Dec 2026).

    Knowledge-mining program (files/knowledge/): Mind Over
    Markets / Markets in Profile / Steidlmayer auction concepts
    -- POC, 70% value area, acceptance vs rejection -- computed
    from OANDA tick-volume proxy (NOT exchange volume; CFD
    tick counts only). Prior session = 08:00-08:00 Brisbane
    (22:00 UTC boundary, same as PDH/PDL/EQ). Sep-Dec study:
    POC fade +9.49R/20, VAL +7.73R/28, VAH -0.45R/22,
    EQ +5.42R/41 (first-touch/day, 42pt stop, +1R lock,
    acceptance exit; in-sample). NOT a gate/entry yet:
    Saturday splits forward S/R fills by VA position.
    """
    rows = []
    for c in candles_15m or []:
        ts = parse_candle_time(c.get("utc_time") or c.get("time"))
        if ts is None or c.get("close") is None:
            continue
        rows.append((ts, c))
    if len(rows) < 50:
        return None
    from collections import Counter, defaultdict
    sessions = defaultdict(list)
    for ts, c in rows:
        sessions[(ts + timedelta(hours=2)).date()].append(c)
    days = sorted(sessions)
    if len(days) < 2:
        return None
    # latest group may be current incomplete session; prior = previous
    prior = sessions[days[-2]] if len(sessions[days[-1]]) < 90 else sessions[days[-1]]
    if len(prior) < 40:
        return None
    pdh = max(float(c["high"]) for c in prior)
    pdl = min(float(c["low"]) for c in prior)
    bins = Counter()
    for c in prior:
        lo = int(float(c["low"]) // 10 * 10)
        hi = int(float(c["high"]) // 10 * 10)
        n = max(1, (hi - lo) // 10 + 1)
        vol = float(c.get("volume") or 0) or 1.0
        for b in range(lo, hi + 1, 10):
            bins[b] += vol / n
    if not bins:
        return None
    poc_bin = max(bins, key=bins.get)
    total = sum(bins.values())
    keys = sorted(bins)
    i = keys.index(poc_bin)
    lo_i = hi_i = i
    acc = bins[poc_bin]
    while acc < 0.70 * total and (lo_i > 0 or hi_i < len(keys) - 1):
        down = bins[keys[lo_i - 1]] if lo_i > 0 else -1
        up = bins[keys[hi_i + 1]] if hi_i < len(keys) - 1 else -1
        if up >= down:
            hi_i += 1; acc += up
        else:
            lo_i -= 1; acc += down
    poc, vah, val = poc_bin + 5, keys[hi_i] + 10, keys[lo_i]
    out = {"pdh": round(pdh, 2), "pdl": round(pdl, 2),
           "pd_eq": round((pdh + pdl) / 2, 2),
           "poc": poc, "vah": vah, "val": val,
           "logging_only": True,
           "source": "prior-session tick-volume proxy (OANDA CFD, not exchange volume)"}
    if price:
        out["price_vs_value"] = ("ABOVE_VAH" if price > vah else
                                 "BELOW_VAL" if price < val else "INSIDE_VA")
        out["price_minus_poc"] = round(price - poc, 1)
    return out


class ShadowEvaluator:
    """Poll loop with injectable fetchers/engine/clock for tests."""

    def __init__(
        self,
        log_path=shadow_journal.DEFAULT_SHADOW_LOG,
        interval_seconds=300,
        state_file=DEFAULT_STATE_FILE,
        city_state_file=None,  # accepted for plumbing-era callers; unused
        fetchers=None,
        engine=None,
        config=DEFAULT_R8V2_CONFIG,
        variants=None,
        sleep=time.sleep,
        now_fn=lambda: datetime.now(timezone.utc),
        news_events_fn=None,
        summary_publisher=None,
    ):
        self.log_path = log_path
        self.interval_seconds = max(
            MIN_INTERVAL_SECONDS,
            min(MAX_INTERVAL_SECONDS, int(interval_seconds)),
        )
        self.state_file = state_file
        self.fetchers = fetchers  # None -> live OANDA builder, lazy
        self.engine = engine or _default_engine
        self.config = config
        # Pre-registered variant set; a single injected config (tests)
        # evaluates just that variant.
        self.variants = variants or (
            VARIANTS if engine is None else {config.variant: config})
        self.sleep = sleep
        self.now_fn = now_fn
        self.news_events_fn = news_events_fn
        # Dashboard summary publisher (throttled, failure-isolated):
        # publishes data/shadow_summary.json to the repo so the
        # Streamlit Cloud dashboard can read shadow state.
        # Only the live evaluator publishes; injected test engines
        # must never push fixture summaries to the repo.
        self.summary_publisher = summary_publisher or (
            SummaryPublisher(log_path=log_path) if engine is None
            else None)
        self.backoff_seconds = 0
        self._last_ok_at = None
        self._consecutive_feed_failures = 0
        self._last_feed_error = None
        self._last_price = None
        self._price_history = []
        self._tick_was_open = False
        # Live-tick publisher (Andy, 17 Dec): once a minute while a
        # shadow trade is open, so the dashboard banner/tower update
        # in place.  Only the live evaluator publishes.
        self.tick_publisher = publish_live_tick if engine is None else None
        self.city_now_file = CITY_NOW_FILE if engine is None else None
        self._city_now_pending = []
        self._city_now_snapshot = None
        self._research_ctx = None

    def _news_events(self, now):
        """(events, source, stale) — provenance logged with H8."""
        if self.news_events_fn is not None:
            return self.news_events_fn(now), "injected", False
        try:
            from execution.news_calendar import get_high_impact_events

            result = get_high_impact_events(REPO_ROOT, now=now)
            return (result.get("events") or [],
                    result.get("source"), result.get("stale"))
        except Exception:
            return [], "unavailable", True

    def poll_once(self):
        """One poll cycle.  Returns a status dict; never raises."""
        now = self.now_fn()
        shadow_on, reason = read_shadow_state(self.state_file)
        if not shadow_on:
            return {"status": "SHADOW_OFF", "reason": reason, "signals": 0}
        if not in_session(now):
            return {"status": "OUT_OF_SESSION", "signals": 0}
        closed_label = market_closed_label(now)
        if closed_label:
            # Christmas Day sit-out: never fetch/resolve/enter
            # on stale prices. One deduped MARKET_CLOSED audit
            # (deterministic event id), city-now says closed,
            # open trades carry over to post-reopen candles.
            self._city_now_pending = []
            self._city_now_snapshot = None
            self._research_ctx = None
            from agents.r8v2_config import SHADOW_PHASE
            _rec, created = shadow_journal.log_invalidation({
                "phase": SHADOW_PHASE,
                "variant": "CITY",
                "tower": "NAS100",
                "direction": None,
                "reason": "MARKET_CLOSED",
                "origin_label": closed_label,
                "origin_price": None,
                "sweep_time": None,
                "trigger_time": "2026-12-25T04:15:00+10:00",
                "detail": ("Market closed (Christmas Day 2026); "
                           "NAS100 until 04:15 Brisbane Fri "
                           "25 Dec, sit-out guard, no phantom "
                           "fills/outcomes on stale prices. "
                           "Shadow only, Mordor off."),
            }, self.log_path, now=now)
            self._write_city_now(now, status="MARKET_CLOSED")
            return {"status": "MARKET_CLOSED", "signals": 0,
                    "audit_logged": int(created),
                    "market_closed": closed_label}

        fetchers = self.fetchers or _default_fetchers()
        news_events, news_source, news_stale = self._news_events(now)
        signals_logged = 0
        outcomes_logged = 0
        audit_logged = 0
        failures = 0
        self._city_now_pending = []
        self._city_now_snapshot = None
        self._city_now_bias = None
        self._research_ctx = None

        for tower, fetch in fetchers.items():
            try:
                snapshot = fetch()
            except Exception as exc:  # feed failure: back off, no hammer
                failures += 1
                self._last_feed_error = str(exc)[:500]
                print(f"shadow evaluator: {tower} fetch failed: {exc}",
                      flush=True)
                continue
            if not snapshot:
                failures += 1
                continue
            self._city_now_snapshot = snapshot
            price = snapshot.get("current_price") or {}
            if isinstance(price.get("bid"), (int, float)):
                self._last_price = {
                    "bid": price.get("bid"), "ask": price.get("ask"),
                    "spread": price.get("spread"),
                    "utc_time": price.get("utc_time"),
                    "source": snapshot.get("source"),
                }
            # Recent M1 closes for the phone-lite chart (Andy,
            # 18 Dec): last ~3h from the snapshot already fetched.
            m1 = snapshot.get("1M") or []
            history = [
                [c["raw_timestamp"], round(c["bid_close"], 2)]
                for c in m1[-180:]
                if isinstance(c.get("raw_timestamp"), (int, float))
                and isinstance(c.get("bid_close"), (int, float))]
            if history:
                self._price_history = history

            # Research-team logging context (23 Dec 2026, phase
            # +research-team-logging): logging only, failure
            # isolated -- a tag bug must never disturb polling.
            research_ctx = None
            try:
                research_ctx = research_logging.build_context(
                    snapshot, now,
                    market_profile=market_profile_state(
                        snapshot.get("M15"),
                        price=(self._last_price or {}).get("bid")))
                self._research_ctx = research_ctx
            except Exception as exc:
                print(f"shadow evaluator: research logging "
                      f"context failed: {exc}", flush=True)

            # Resolve open shadow signals for this tower first.
            candles_5m = snapshot.get("5M") or []
            for signal in shadow_journal.open_signals(self.log_path):
                if signal.get("tower") != tower:
                    continue
                outcome = shadow_journal.evaluate_shadow_outcome(
                    signal, candles_5m)
                if outcome is not None:
                    # Outcome carries the plan-time research block
                    # + cluster/session (report 06 integrity).
                    outcome["research"] = signal.get("research")
                    outcome["cluster_id"] = signal.get("cluster_id") or (
                        (signal.get("research") or {}).get("cluster_id"))
                    outcome["session"] = signal.get("session") or (
                        (signal.get("research") or {}).get("session"))
                    _record, created = shadow_journal.log_outcome(
                        outcome, self.log_path, now=now)
                    outcomes_logged += int(created)

            rows = shadow_journal.read_records(self.log_path)
            if research_ctx is not None:
                try:
                    audit_logged += self._log_breakout_retests(
                        research_ctx, rows, tower, candles_5m, now)
                    rows = shadow_journal.read_records(self.log_path)
                except Exception as exc:
                    print(f"shadow evaluator: breakout-retest "
                          f"tag failed: {exc}", flush=True)
            for variant, config in self.variants.items():
                context = {
                    "now": now,
                    "news_events": news_events,
                    "news_source": news_source,
                    "news_stale": news_stale,
                    "shadow_rows": rows,
                    "guards": guards_for_variant(rows, variant, now),
                }
                try:
                    result = self.engine(snapshot, context, config)
                except Exception as exc:
                    failures += 1
                    print(
                        f"shadow evaluator: {tower} {variant} "
                        f"engine failed: {exc}")
                    continue
                plan = (result or {}).get("trade_plan")
                _sb = (plan or {}).get("session_bias") or {}
                if _sb.get("score") is not None:
                    self._city_now_bias = _sb.get("score")
                if plan:
                    signal = {
                        **plan,
                        "tower": tower,
                        "variant": plan.get("variant") or variant,
                        "labels": result.get("labels")
                        or plan.get("labels") or [],
                        "dol_label": plan.get("dol_label")
                        or (result.get("dol") or {}).get("label"),
                        "dol_price": plan.get("dol_price")
                        if plan.get("dol_price") is not None
                        else (result.get("dol") or {}).get("price"),
                        "origin_label": plan.get("origin_label")
                        or (result.get("origin") or {}).get("label"),
                        "sequence_audit": plan.get("sequence_audit")
                        or result.get("sequence_audit"),
                    }
                    if research_ctx is not None:
                        try:
                            signal["research"] = research_logging.stamp(
                                research_ctx, signal, kind="plan")
                            signal["cluster_id"] = signal[
                                "research"].get("cluster_id")
                            if not signal.get("session"):
                                signal["session"] = signal[
                                    "research"].get("session")
                        except Exception as exc:
                            print(f"shadow evaluator: research "
                                  f"stamp failed: {exc}", flush=True)
                    _record, created = shadow_journal.log_signal(
                        signal, self.log_path, now=now)
                    signals_logged += int(created)
                    if created:
                        rows = shadow_journal.read_records(self.log_path)
                for event in (result or {}).get("audit_events") or []:
                    if research_ctx is not None:
                        try:
                            _ev = {**event,
                                   "variant": event.get("variant")
                                   or variant}
                            event["research"] = research_logging.stamp(
                                research_ctx, _ev, kind="audit")
                            event["cluster_id"] = event[
                                "research"].get("cluster_id")
                        except Exception:
                            pass  # logging only; never block audit
                    if event.get("reason") in (
                            "SR_LIMIT_PENDING",
                            "F_ANTICIPATORY_PENDING",
                            "R8_WAITING_RESWEEP",
                            "R8_SETUP_PENDING"):
                        self._city_now_pending.append({
                            "variant": event.get("variant") or variant,
                            "direction": event.get("direction"),
                            "level": event.get("origin_label"),
                            "limit_price": event.get("entry"),
                            "stop": event.get("stop"),
                            "target": event.get("target"),
                            "eq_targets": event.get("eq_targets"),
                            "partial_price": (event.get("eq_targets")
                                              or {}).get("partial_price"),
                            "planned_rr": event.get("planned_rr"),
                            "detail": event.get("detail"),
                            "rr_bucket": (event.get("research")
                                          or {}).get("rr_bucket"),
                            "approach_bucket": (
                                (event.get("research") or {}).get(
                                    "inefficiency") or {}).get(
                                        "approach_bucket"),
                            "gap_tag": (
                                (event.get("research") or {}).get(
                                    "inefficiency") or {}).get(
                                        "gap_tag"),
                            "regime_composite": (
                                (event.get("research") or {}).get(
                                    "regime") or {}).get("composite"),
                            "cluster_id": event.get("cluster_id"),
                        })
                    _record, created = shadow_journal.log_invalidation(
                        {**event, "tower": tower,
                         "variant": event.get("variant") or variant},
                        self.log_path, now=now)
                    audit_logged += int(created)

        if failures and (
                failures == len(fetchers) * len(self.variants)
                or (not signals_logged and not outcomes_logged
                    and failures >= len(fetchers))):
            self.backoff_seconds = (
                BACKOFF_START_SECONDS if not self.backoff_seconds
                else min(BACKOFF_CAP_SECONDS, self.backoff_seconds * 2)
            )
            self._consecutive_feed_failures += 1
            last_ok_age = (
                round((now - self._last_ok_at).total_seconds())
                if self._last_ok_at is not None else None)
            self._write_city_now(now, status="FEED_FAILURE")
            return {
                "status": "FEED_FAILURE",
                "backoff_seconds": self.backoff_seconds,
                "signals": signals_logged,
                "consecutive_feed_failures":
                    self._consecutive_feed_failures,
                "last_ok_age_seconds": last_ok_age,
                "feed_stale": (
                    last_ok_age is None
                    or last_ok_age >= STALE_FEED_SECONDS),
                "last_feed_error": self._last_feed_error,
            }
        self.backoff_seconds = 0
        self._consecutive_feed_failures = 0
        # Keep last-OK time: stale-feed age on later failures is
        # measured from here (a reset-to-None here made every
        # failure report last_ok_age_seconds=null, 22 Dec).
        self._last_ok_at = now
        self._last_feed_error = None
        self._write_city_now(now, status="OK")
        try:
            if self.summary_publisher is not None:
                self.summary_publisher.maybe_publish(
                    poll_status="OK", now=now,
                    live_price=self._last_price)
            # Every poll, open or flat, so the phone-lite chart
            # never shows a stale line (Andy, 18 Dec).
            self._publish_tick(now=now, fetch_price=False, force=True)
        except Exception:
            pass  # publishing must never disturb polling/logging
        return {
            "status": "OK",
            "signals": signals_logged,
            "outcomes": outcomes_logged,
            "audit_events": audit_logged,
            "failures": failures,
            "feed_stale": False,
        }

    def _log_breakout_retests(self, research_ctx, rows, tower,
                              candles_5m, now):
        """BREAKOUT_RETEST_1C shadow tag (report 05 #4).

        Logs the hypothetical plan once per level/direction/day
        as an audit event (variant RESEARCH-TAG) and scores it
        as a RESEARCH-TAG outcome when stop/target/lock
        resolves.  Never a variant, never a signal, excluded
        from guards/daily-net (see _closed_events), no ping.
        Kill: forward expectancy <0 after 20 scored retests.
        Returns audit rows created."""
        created = 0
        known_events = {
            r.get("event_id") for r in rows
            if r.get("record_type") == "invalidation"}
        known_outcomes = {
            r.get("signal_id") for r in rows
            if r.get("record_type") == "outcome"}
        for cand in research_ctx.get("breakout_retests") or []:
            event = {
                "phase": None,  # stamped below from config phase
                "variant": research_logging.RESEARCH_TAG_VARIANT,
                "tower": tower,
                "direction": cand["direction"],
                "reason": "BREAKOUT_RETEST_1C",
                "origin_label": cand["level_label"],
                "origin_price": cand["level_price"],
                "sweep_time": cand["acceptance_close_time"],
                "trigger_time": cand["retest_candle_start"],
                "planned_rr": cand["planned_rr"],
                "entry": cand["entry"], "stop": cand["stop"],
                "target": cand["target"],
                "cluster_id": cand["cluster_id"],
                "detail": (
                    "Logging-only breakout-retest 1-close shadow "
                    "tag (research team 23 Dec, report 05): "
                    f"{cand['direction']} retest of "
                    f"{cand['level_label']} {cand['level_price']}, "
                    "limit level+/-10, stop 42, target 84, "
                    "+1R lock. Not a variant; kill if forward "
                    "exp <0 after 20 scored."),
                "breakout_retest": cand,
            }
            from agents.r8v2_config import SHADOW_PHASE
            event["phase"] = SHADOW_PHASE
            try:
                event["research"] = research_logging.stamp(
                    research_ctx, event, kind="audit")
            except Exception:
                pass
            # Deterministic id mirrors log_invalidation's key so
            # repeat polls skip without a journal scan per call.
            import hashlib as _hl
            key = "|".join(str(event.get(f) or "") for f in (
                "variant", "tower", "direction", "reason",
                "origin_label", "origin_price", "sweep_time",
                "trigger_time"))
            event["event_id"] = "INV-" + _hl.sha256(
                key.encode()).hexdigest()[:16]
            # Freshness guard: a candidate first discovered long
            # after its retest (e.g. deploy backfill mid-day) is
            # retrospective-fill fiction -- never log/score it.
            # Already-logged candidates still resolve outcomes.
            retest_start = parse_candle_time(
                cand["retest_candle_start"])
            discovery_lag_min = (
                (now - retest_start).total_seconds() / 60
                if retest_start else None)
            event["discovery_lag_min"] = (
                round(discovery_lag_min, 1)
                if discovery_lag_min is not None else None)
            if event["event_id"] not in known_events:
                if discovery_lag_min is None or \
                        discovery_lag_min > 65:
                    continue
                _rec, was_created = shadow_journal.log_invalidation(
                    event, self.log_path, now=now)
                created += int(was_created)
            if cand["signal_id"] in known_outcomes:
                continue
            hypothetical = {
                "signal_id": cand["signal_id"],
                "variant": research_logging.RESEARCH_TAG_VARIANT,
                "tower": tower, "direction": cand["direction"],
                "entry": cand["entry"], "stop": cand["stop"],
                "target": cand["target"],
                "opened_at": cand["opened_at"],
                "trigger_time": cand["opened_at"],
                "plus1r_lock_enabled": True,
                "acceptance_exit_enabled": False,
            }
            outcome = shadow_journal.evaluate_shadow_outcome(
                hypothetical, candles_5m)
            if outcome is not None:
                outcome["tag"] = "BREAKOUT_RETEST_1C"
                outcome["cluster_id"] = cand["cluster_id"]
                outcome["research"] = event.get("research")
                outcome["session"] = (event.get("research")
                                      or {}).get("session")
                from agents.r8v2_config import SHADOW_PHASE as _SP
                outcome["phase"] = _SP
                shadow_journal.log_outcome(
                    outcome, self.log_path, now=now)
        return created

    def _write_city_now(self, now, status="OK"):
        """hidden_files/city-now.json: fresh price truth.

        Latest 5m candle OHLC + bid/ask, Brisbane times,
        session, pending resting limits, open shadow trades.
        Never raises; display state must not disturb polling.
        Injected test engines write only if city_now_file set
        explicitly (default None for tests via engine injection
        is handled by attribute below)."""
        try:
            path = getattr(self, "city_now_file", None)
            if path is None:
                return False
            if status != "MARKET_CLOSED" and not \
                    (self._last_price or {}).get("bid"):
                return False  # never overwrite live truth w/ fixture
            snap = getattr(self, "_city_now_snapshot", None) or {}
            candles = snap.get("5M") or []
            last = candles[-1] if candles else {}
            def _brisbane(ts):
                parsed = parse_candle_time(ts) if ts else None
                return (parsed.astimezone(BRISBANE).isoformat()
                        if parsed else None)
            local = now.astimezone(BRISBANE)
            t = local.time()
            if dtime(8, 0) <= t < dtime(9, 0):
                sub_session = "PRE_ASIA"
            elif dtime(9, 0) <= t < dtime(18, 0):
                sub_session = "ASIA"
            elif t >= dtime(18, 0) or t < dtime(0, 30):
                sub_session = "LONDON"
            elif t < dtime(7, 0):
                sub_session = "NEW_YORK"
            else:
                sub_session = "CLOSED_0700_0800"
            session = ("MARKET_CLOSED"
                       if status == "MARKET_CLOSED"
                       else "CONTINUOUS" if in_session(now)
                       else "CLOSED")
            if status == "MARKET_CLOSED":
                sub_session = "MARKET_CLOSED"
            pending = getattr(self, "_city_now_pending", []) or []
            bias = getattr(self, "_city_now_bias", None)
            for row in pending:
                detail = row.get("detail") or ""
                if bias is None and "session bias score" in detail:
                    try:
                        bias = int(detail.rsplit(
                            "session bias score", 1)[1]
                            .strip().split()[0].rstrip(","))
                    except Exception:
                        pass
            open_trades = []
            try:
                for sig in shadow_journal.open_signals(self.log_path):
                    # Resolver active stop (hybrid/step/+1R
                    # floors) -- original stop alone misled
                    # the dashboard (Andy audit 24 Dec).
                    state = {}
                    try:
                        res = shadow_journal.evaluate_shadow_outcome(
                            sig, candles, return_open_state=True)
                        if isinstance(res, dict) and res.get("open_state"):
                            state = res
                    except Exception:
                        state = {}
                    open_trades.append({
                        "signal_id": sig.get("signal_id"),
                        "variant": sig.get("variant"),
                        "direction": sig.get("direction"),
                        "entry": sig.get("entry"),
                        "stop": sig.get("stop"),
                        "original_stop": sig.get("stop"),
                        "active_stop": state.get("active_stop"),
                        "active_target": state.get("active_target"),
                        "hybrid_lock_armed": state.get("hybrid_lock_armed"),
                        "hybrid_lock_floor_r": state.get("hybrid_lock_floor_r"),
                        "eq_partial_price": sig.get("eq_partial_price"),
                        "eq_partial_label": sig.get("eq_partial_label"),
                        "eq_partial_taken": state.get("eq_partial_taken"),
                        "retroactive": "SR_RETROACTIVE_FILL" in (sig.get("labels") or []),
                        "target": sig.get("target"),
                        "origin_label": sig.get("origin_label"),
                        "opened_at": sig.get("opened_at")
                        or sig.get("trigger_time"),
                        "labels": sig.get("labels") or [],
                        "sim_risk_dollars": (
                            (sig.get("sim_account") or {}).get(
                                "risk_dollars")
                            or sim_account.DOLLARS_PER_R),
                        "sim_planned_target_dollars": (
                            (sig.get("sim_account") or {}).get(
                                "planned_target_dollars")),
                    })
            except Exception:
                pass
            payload = {
                "written_at_brisbane": local.isoformat(),
                "poll_status": status,
                "session": session,
                "sub_session": sub_session,
                "in_session": (in_session(now)
                               and status != "MARKET_CLOSED"),
                "price": {
                    "bid": (self._last_price or {}).get("bid"),
                    "ask": (self._last_price or {}).get("ask"),
                    "spread": (self._last_price or {}).get("spread"),
                    "source": (self._last_price or {}).get("source")
                    or snap.get("source"),
                },
                "latest_5m_candle": {
                    "open": last.get("open"),
                    "high": last.get("high"),
                    "low": last.get("low"),
                    "close": last.get("close"),
                    "start_brisbane": _brisbane(
                        last.get("utc_time")
                        or last.get("time")
                        or last.get("timestamp")),
                    "raw_timestamp": last.get("raw_timestamp"),
                },
                "session_bias_score": bias,
                "bigbeluga_ema_trend": bigbeluga_trend_state(
                    snap.get("M15")),
                "market_profile_prior_session": market_profile_state(
                    snap.get("M15"),
                    price=(self._last_price or {}).get("bid")),
                "research_team": (
                    research_logging.city_now_block(
                        self._research_ctx)
                    if getattr(self, "_research_ctx", None)
                    else None),
                "pending_limits": pending,
                "chart_map": chart_map.build_chart_map(snap),
                "open_shadow_trades": open_trades,
                "sim_account": self._sim_account_block(now),
                "mordor": "OFF (shadow only)",
                "note": ("Answer price questions from price/"
                         "latest_5m_candle here; pending_limits "
                         "are resting orders, NOT current price."),
            }
            path = Path(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, indent=2),
                           encoding="utf-8")
            tmp.replace(path)
            return True
        except Exception:
            return False

    def _sim_account_block(self, now):
        """Simulated A$50k live account per tower (Andy 23 Dec).

        Cached on journal size; display only, never gates.
        Failure isolated -- account maths must not disturb
        polling or price truth."""
        try:
            size = Path(self.log_path).stat().st_size
            cached = getattr(self, "_sim_account_cache", None)
            if cached and cached[0] == size:
                return cached[1]
            block = sim_account.account_block(
                shadow_journal.read_records(self.log_path), now=now)
            self._sim_account_cache = (size, block)
            return block
        except Exception:
            return None

    def _publish_tick(self, now=None, fetch_price=True, force=False):
        """Publish data/live_tick.json while a trade is open.

        Also publishes one final flat tick after a trade closes so
        the dashboard never shows a stale open trade, and (force,
        from each poll) a flat tick carrying recent M1 closes so
        the phone-lite chart stays current.  Never raises; display
        freshness must not disturb polling/logging.
        """
        if self.tick_publisher is None:
            return False
        try:
            now = now or self.now_fn()
            is_open = bool(shadow_journal.open_signals(self.log_path))
            if not is_open and not self._tick_was_open and not force:
                return False
            price = self._last_price
            if fetch_price and is_open:
                from execution.shadow_feed import (
                    get_latest_price_and_history)
                price, history = get_latest_price_and_history()
                self._last_price = price
                if history:
                    self._price_history = history
            tick = build_live_tick(
                self.log_path, live_price=price, now=now,
                price_history=self._price_history)
            ok, _detail = self.tick_publisher(tick)
            self._tick_was_open = is_open
            return ok
        except Exception:
            return False

    def run(self, max_iterations=None):
        """Poll loop.  Not started by this build; Andy's go required."""
        iterations = 0
        while max_iterations is None or iterations < max_iterations:
            _notify_watchdog()
            started = time.monotonic()
            try:
                status = self.poll_once()
            except Exception as exc:  # loop must survive any poll bug
                status = {"status": "FEED_FAILURE",
                          "backoff_seconds": 60, "signals": 0,
                          "last_feed_error": f"poll raised: {exc}"[:500]}
                print(f"shadow evaluator: poll raised: {exc}", flush=True)
            _notify_watchdog()
            elapsed = time.monotonic() - started
            status = {**status,
                      "poll_duration_seconds": round(elapsed, 1)}
            print(
                f"{datetime.now(timezone.utc).isoformat()} "
                f"shadow poll {json.dumps(status)}", flush=True)
            iterations += 1
            if max_iterations is not None and iterations >= max_iterations:
                return status
            if status["status"] == "FEED_FAILURE":
                # Retry at the backoff (30s doubling to 300s), not
                # after the full interval: a transient failure
                # must not become a 5+ minute coverage hole.
                wait = status["backoff_seconds"]
            else:
                # Cadence from poll start: a slow poll shortens
                # the sleep instead of pushing the next poll out.
                wait = max(10, self.interval_seconds - elapsed)
            # Sleep in <=60s chunks, publishing a live tick each
            # minute while a shadow trade is open (Andy, 17 Dec).
            remaining = wait
            while remaining > 0:
                chunk = min(60, remaining)
                self.sleep(chunk)
                remaining -= chunk
                _notify_watchdog()
                if remaining > 0:
                    self._publish_tick(fetch_price=True)
        return {"status": "DONE"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", default=str(shadow_journal.DEFAULT_SHADOW_LOG))
    parser.add_argument("--interval", type=int, default=300,
                        help="poll seconds, clamped 60-300")
    parser.add_argument("--state-file", default=str(DEFAULT_STATE_FILE))
    parser.add_argument("--once", action="store_true",
                        help="single poll, then exit")
    args = parser.parse_args()
    evaluator = ShadowEvaluator(
        log_path=args.log,
        interval_seconds=args.interval,
        state_file=args.state_file,
    )
    if args.once:
        print(json.dumps(evaluator.poll_once()))
    else:
        evaluator.run()


if __name__ == "__main__":
    main()
