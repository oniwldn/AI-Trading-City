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
from execution import shadow_journal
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
    if local.weekday() < 5 and t >= dtime(9, 0):
        return True
    # Overnight: London tail + NY A+ window (Tue-Sat mornings;
    # Mon early is Sunday in NY, market closed).
    return local.weekday() in (1, 2, 3, 4, 5) and t < dtime(7, 0)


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
    signals = {
        r.get("signal_id"): r for r in rows
        if r.get("record_type") == "signal" and r.get("signal_id")
    }
    events = {}
    for r in rows:
        if r.get("record_type") != "outcome":
            continue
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
        if variant == "V2.1-G" and \
                _event_variant(outcomes) != "V2.1-G":
            continue
        if variant not in (None, "V2.1-G") and \
                _event_variant(outcomes) == "V2.1-G":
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
        if not (variant == "V2.1-G"
                and _event_variant(outcomes) != "V2.1-G")
        and not (variant not in (None, "V2.1-G")
                 and _event_variant(outcomes) == "V2.1-G")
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
        r.get("signal_id"): r for r in rows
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

        fetchers = self.fetchers or _default_fetchers()
        news_events, news_source, news_stale = self._news_events(now)
        signals_logged = 0
        outcomes_logged = 0
        audit_logged = 0
        failures = 0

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

            # Resolve open shadow signals for this tower first.
            candles_5m = snapshot.get("5M") or []
            for signal in shadow_journal.open_signals(self.log_path):
                if signal.get("tower") != tower:
                    continue
                outcome = shadow_journal.evaluate_shadow_outcome(
                    signal, candles_5m)
                if outcome is not None:
                    _record, created = shadow_journal.log_outcome(
                        outcome, self.log_path, now=now)
                    outcomes_logged += int(created)

            rows = shadow_journal.read_records(self.log_path)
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
                    _record, created = shadow_journal.log_signal(
                        signal, self.log_path, now=now)
                    signals_logged += int(created)
                    if created:
                        rows = shadow_journal.read_records(self.log_path)
                for event in (result or {}).get("audit_events") or []:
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
        self._last_ok_at = now
        self._last_ok_at = None
        self._consecutive_feed_failures = 0
        self._last_feed_error = None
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
