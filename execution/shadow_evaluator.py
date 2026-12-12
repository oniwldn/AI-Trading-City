"""Code-only shadow evaluator skeleton (R8 + Andy-trades redesign).

Plain script, no LLM in the loop: poll OANDA snapshots every
1-5 minutes in session, run the v2 engine, log shadow signals and
outcomes to the shadow journal.  Built and tested 12 Dec 2026;
NOT started as a service/cron — shadow start waits for the revised
design, dial freeze after the 13 Dec masterclass, and Andy's go.

Safety gates, checked every poll:
  * city_hold true in the watch state file -> do nothing.
  * city_on false in data/city_state.json -> do nothing.
  (Shadow is observation only, but the build instruction is explicit:
  while Mordor is on hold, this evaluator does nothing.  Clearing
  that for shadow is Andy's call at shadow start.)
  * Outside Asia/London session hours or weekends -> idle.
  * Fetch failures back off exponentially (30s doubling to a 300s
    cap) and never hammer the practice feed; the snapshot builders
    already cache for 60s and retry transient 5xx once, and 429 is
    a hard stop for that poll cycle.

Nothing here writes demo logs or places orders.  Demo/paper only.

Usage (later, after Andy's go):
    python -m execution.shadow_evaluator --log <path> --interval 300
    python -m execution.shadow_evaluator --once   # single poll
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, time as dtime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from agents.r8v2_config import DEFAULT_R8V2_CONFIG
from execution import shadow_journal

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


def read_hold_state(state_file=DEFAULT_STATE_FILE, city_state_file=None):
    """(held, reason).  Missing/unreadable state = held (fail closed)."""
    city_state_file = city_state_file or (REPO_ROOT / "data" / "city_state.json")
    try:
        watch = json.loads(Path(state_file).read_text(encoding="utf-8"))
    except Exception:
        return True, "watch state unreadable — failing closed"
    if watch.get("city_hold"):
        return True, "city_hold is true"
    try:
        city = json.loads(Path(city_state_file).read_text(encoding="utf-8"))
    except Exception:
        return True, "city_state unreadable — failing closed"
    if not city.get("city_on"):
        return True, "city_on is false"
    if not watch.get("city_on"):
        return True, "watch city_on is false"
    return False, "clear"


def in_session(now):
    """Asia + London session hours, weekdays, Brisbane.

    TODO(revised-design): session scope may narrow to Asia-only on
    Andy's evidence; this is plumbing, not a strategy decision.
    """
    local = now.astimezone(BRISBANE)
    if local.weekday() >= 5:
        return False
    t = local.time()
    return dtime(9, 0) <= t or t < dtime(0, 30)


def _default_fetchers():
    from data import oanda_us100, oanda_xauusd

    return {
        "nasdaq": oanda_us100.get_market_snapshot,
        "gold": oanda_xauusd.get_market_snapshot,
    }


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
        city_state_file=None,
        fetchers=None,
        engine=None,
        config=DEFAULT_R8V2_CONFIG,
        sleep=time.sleep,
        now_fn=lambda: datetime.now(timezone.utc),
        news_events_fn=None,
    ):
        self.log_path = log_path
        self.interval_seconds = max(
            MIN_INTERVAL_SECONDS,
            min(MAX_INTERVAL_SECONDS, int(interval_seconds)),
        )
        self.state_file = state_file
        self.city_state_file = city_state_file
        self.fetchers = fetchers  # None -> live OANDA builders, lazy
        self.engine = engine or _default_engine
        self.config = config
        self.sleep = sleep
        self.now_fn = now_fn
        self.news_events_fn = news_events_fn
        self.backoff_seconds = 0

    def _news_events(self, now):
        if self.news_events_fn is not None:
            return self.news_events_fn(now)
        try:
            from execution.news_calendar import get_high_impact_events

            result = get_high_impact_events(REPO_ROOT, now=now)
            return result.get("events") or []
        except Exception:
            return []

    def poll_once(self):
        """One poll cycle.  Returns a status dict; never raises."""
        now = self.now_fn()
        held, reason = read_hold_state(self.state_file, self.city_state_file)
        if held:
            return {"status": "HELD", "reason": reason, "signals": 0}
        if not in_session(now):
            return {"status": "OUT_OF_SESSION", "signals": 0}

        fetchers = self.fetchers or _default_fetchers()
        news_events = self._news_events(now)
        signals_logged = 0
        outcomes_logged = 0
        failures = 0

        for tower, fetch in fetchers.items():
            try:
                snapshot = fetch()
            except Exception as exc:  # feed failure: back off, no hammer
                failures += 1
                print(f"shadow evaluator: {tower} fetch failed: {exc}")
                continue
            if not snapshot:
                failures += 1
                continue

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

            context = {
                "now": now,
                "news_events": news_events,
                "shadow_rows": shadow_journal.read_records(self.log_path),
            }
            try:
                result = self.engine(snapshot, context, self.config)
            except Exception as exc:
                failures += 1
                print(f"shadow evaluator: {tower} engine failed: {exc}")
                continue
            plan = (result or {}).get("trade_plan")
            if plan:
                signal = {
                    **plan,
                    "tower": tower,
                    "variant": plan.get("variant") or self.config.variant,
                    "labels": result.get("labels") or plan.get("labels") or [],
                    "dol_label": (result.get("dol") or {}).get("label"),
                    "dol_price": (result.get("dol") or {}).get("price"),
                    "origin_label": (result.get("origin") or {}).get("label"),
                    "sequence_audit": result.get("sequence_audit"),
                }
                _record, created = shadow_journal.log_signal(
                    signal, self.log_path, now=now)
                signals_logged += int(created)
            if result and result.get("invalid_reason"):
                shadow_journal.log_invalidation(
                    {
                        "tower": tower,
                        "variant": self.config.variant,
                        "direction": result.get("direction"),
                        "reason": result["invalid_reason"],
                        "state": result.get("state"),
                    },
                    self.log_path, now=now,
                )

        if failures and failures == len(fetchers):
            self.backoff_seconds = (
                BACKOFF_START_SECONDS if not self.backoff_seconds
                else min(BACKOFF_CAP_SECONDS, self.backoff_seconds * 2)
            )
            return {
                "status": "FEED_FAILURE",
                "backoff_seconds": self.backoff_seconds,
                "signals": signals_logged,
            }
        self.backoff_seconds = 0
        return {
            "status": "OK",
            "signals": signals_logged,
            "outcomes": outcomes_logged,
            "failures": failures,
        }

    def run(self, max_iterations=None):
        """Poll loop.  Not started by this build; Andy's go required."""
        iterations = 0
        while max_iterations is None or iterations < max_iterations:
            status = self.poll_once()
            iterations += 1
            if max_iterations is not None and iterations >= max_iterations:
                return status
            wait = self.interval_seconds
            if status["status"] == "FEED_FAILURE":
                wait = max(wait, status["backoff_seconds"])
            elif status["status"] in ("HELD", "OUT_OF_SESSION"):
                wait = self.interval_seconds
            self.sleep(wait)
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
