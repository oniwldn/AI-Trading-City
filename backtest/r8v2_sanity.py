"""Sanity backtest for pure-R8 v2.1 — frequency/plumbing ONLY.

LABELLED, NOT VALIDATION.  Historical windows are spent for
selection (47-config relaxation study + F3 test, 12 Dec 2026), so
this run exists to answer: how often do the pre-registered v2.1
variants signal, which gate kills the flow (near-miss audit), and
does the plumbing hold together with no lookahead?  It deliberately
reports NO expectancy/P&L and must not be used to select or tune
variants.  Forward shadow is the test (design section 7).

Method: cached OANDA NAS100_USD candles, evaluation at each closed
5M candle in Asia/London hours (5-min cadence, design section 7),
displacement pre-filter (the trigger must be a displacement candle,
so non-displacement closes cannot signal or near-miss), honest
entry side of spread, caps/cooldown/one-open/no-flip/daily-loss
guards simulated per variant from shadow outcomes (internal state
only, never reported as performance), historical CPI/NFP news
sit-out (backtest.news_events approximation).  DOL swing candidates
are cached hourly (built as-of the first evaluation that hour, so
no lookahead; session/PDH/PDL targets are computed fresh).

Usage:
    python -m backtest.r8v2_sanity --cache-dir <dir> \
        [--start 2025-12-15] [--end 2026-12-11] [--out results.json]

Demo/paper research only.  Nothing here records a demo trade,
touches live state, or starts the shadow.
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from agents.dol_map import build_dol_map
from agents.r8v2_config import VARIANTS
from agents.r8v2_engine import evaluate_r8v2, is_displacement
from backtest.news_events import high_impact_usd_events
from backtest.replay import TowerData
from execution import shadow_journal

BRISBANE = ZoneInfo("Australia/Brisbane")
DEFAULT_CACHE = (
    Path.home() / "workspace/goals/ai-trading-city-integration"
    / "hidden_files/backtest-cache"
)


def _snapshot(tower, now):
    snapshot = {
        "market": "US100", "symbol": "US100",
        "source": "OANDA US100 CFD (practice)",
        "timestamp_utc": now.isoformat(),
        "candle_source": "OANDA v20 practice (backtest cache)",
        "Daily": tower.closed_slice("Daily", now, depth=300),
        "4H": tower.closed_slice("4H", now, depth=300),
        "1H": tower.closed_slice("1H", now, depth=500),
        "15M": tower.closed_slice("M15", now, depth=300),
        "5M": tower.closed_slice("5M", now, depth=400),
    }
    last = snapshot["5M"][-1] if snapshot["5M"] else None
    if last is None:
        return None
    snapshot["current_price"] = {
        "bid": last["bid_close"], "ask": last["ask_close"],
        "spread": last["ask_close"] - last["bid_close"],
        "spread_estimated": False,
        "utc_time": last["utc_time"],
        "raw_timestamp": last["raw_timestamp"],
    }
    return snapshot


class _VariantState:
    """Simulated shadow state for guards (internal only)."""

    def __init__(self):
        self.signals = []          # plan dicts + _entry_index
        self.outcomes = {}         # signal_id -> outcome
        self.audit = Counter()
        self.audit_seen = set()
        self.labels = Counter()
        self.planned_rr = []
        self.directions = Counter()

    def resolve(self, candles_5m, upto_index):
        for signal in self.signals:
            sid = signal["signal_id"]
            if sid in self.outcomes:
                continue
            window = candles_5m[signal["_entry_index"] + 1:upto_index + 1]
            outcome = shadow_journal.evaluate_shadow_outcome(signal, window)
            if outcome is not None:
                self.outcomes[sid] = outcome

    def guards(self, now):
        today = now.astimezone(BRISBANE).date()

        def brisbane_date(value):
            if not value:
                return None
            return datetime.fromisoformat(
                value.replace("Z", "+00:00")).astimezone(BRISBANE).date()

        opened_today = [
            s for s in self.signals
            if brisbane_date(s["opened_at"]) == today
        ]
        realised = sum(
            (self.outcomes[s["signal_id"]].get("outcome_r") or 0.0)
            for s in self.signals
            if s["signal_id"] in self.outcomes
            and brisbane_date(self.outcomes[s["signal_id"]].get("closed_at"))
            == today
        )
        return {
            "opened_today": len(opened_today),
            "shorts_today": sum(
                1 for s in opened_today if s["direction"] == "SHORT"),
            "open_signal": any(
                s["signal_id"] not in self.outcomes for s in self.signals),
            "last_entry_time": self.signals[-1]["opened_at"]
            if self.signals else None,
            "daily_realised_r": realised,
            "flipped_origins": [
                (s["origin_price"], s["direction"]) for s in opened_today
            ],
        }


def run_sanity(cache_dir, start, end):
    tower = TowerData(str(cache_dir), "nasdaq")
    candles_5m = tower.candles["5M"]
    # Pre-augment replay rows so the engine takes its fast path.
    for timeframe, minutes in (("Daily", 1440), ("4H", 240), ("1H", 60),
                               ("M30", 30), ("M15", 15), ("5M", 5)):
        for candle in tower.candles[timeframe]:
            candle["_start"] = candle["_start_dt"]
            candle["_close_time"] = candle["_start_dt"] + timedelta(
                minutes=minutes)
    news_events = high_impact_usd_events()
    states = {variant: _VariantState() for variant in VARIANTS}
    dol_cache = {}
    evaluations = 0

    for index, candle in enumerate(candles_5m):
        close_time = candle["_start_dt"] + timedelta(minutes=5)
        local = close_time.astimezone(BRISBANE)
        if not (start <= local.date() <= end):
            continue
        if local.weekday() >= 5:
            continue
        t = local.time()
        if not (dtime(9, 15) <= t or t < dtime(0, 30)):
            continue
        # Trigger must be a displacement candle (either direction);
        # other closes cannot signal or produce a near-miss audit.
        config_a = VARIANTS["V2.1-A"]
        if not (is_displacement(candles_5m, index, 1, config_a)
                or is_displacement(candles_5m, index, -1, config_a)):
            continue
        evaluations += 1
        snapshot = _snapshot(tower, close_time)
        if snapshot is None:
            continue
        cache_key = (local.date(), local.hour)
        if cache_key not in dol_cache:
            dol_map = build_dol_map(
                snapshot, now=close_time, config=config_a)
            dol_cache[cache_key] = (
                dol_map, dol_map["atr"].get("15M"),
                dol_map["atr"].get("1H"))
        dol_map, atr15, atr1h = dol_cache[cache_key]
        for variant, config in VARIANTS.items():
            state = states[variant]
            state.resolve(candles_5m, index)
            context = {
                "now": close_time,
                "news_events": news_events,
                "dol_map": dol_map,
                "atr15": atr15,
                "atr1h": atr1h,
                "guards": state.guards(close_time),
            }
            result = evaluate_r8v2(snapshot, context=context, config=config)
            for event in result.get("audit_events") or []:
                key = (event["direction"], event["reason"],
                       event.get("origin_label"),
                       round(event.get("origin_price") or 0, 2),
                       event.get("sweep_time"))
                if key not in state.audit_seen:
                    state.audit_seen.add(key)
                    state.audit[event["reason"]] += 1
            plan = result.get("trade_plan")
            if plan:
                signal = {**plan, "tower": "nasdaq",
                          "_entry_index": index}
                signal["signal_id"] = shadow_journal.signal_id(signal)
                state.signals.append(signal)
                state.planned_rr.append(plan["planned_rr"])
                state.directions[plan["direction"]] += 1
                state.labels.update(plan.get("labels") or [])

    weeks = ((end - start).days + 1) / 7.0
    report = {
        "label": "SANITY ONLY — frequency/plumbing, NOT validation, "
                 "no variant selection from this run",
        "window_brisbane": [start.isoformat(), end.isoformat()],
        "weeks": round(weeks, 2),
        "displacement_evaluations": evaluations,
        "variants": {},
    }
    for variant, state in states.items():
        count = len(state.signals)
        rr = sorted(state.planned_rr)
        report["variants"][variant] = {
            "signals": count,
            "signals_per_week": round(count / weeks, 3) if weeks else None,
            "unvalidatable_below_0_25_per_week": bool(
                weeks and count / weeks < 0.25),
            "directions": dict(state.directions),
            "planned_rr": {
                "min": round(rr[0], 2) if rr else None,
                "median": round(statistics.median(rr), 2) if rr else None,
                "max": round(rr[-1], 2) if rr else None,
            },
            "near_miss_audit": dict(state.audit.most_common()),
            "labels": dict(state.labels.most_common()),
            "signal_times_brisbane": [
                datetime.fromisoformat(s["opened_at"])
                .astimezone(BRISBANE).isoformat()
                for s in state.signals
            ],
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", default=str(DEFAULT_CACHE))
    parser.add_argument("--start", default="2025-12-15")
    parser.add_argument("--end", default="2026-12-11")
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end)
    report = run_sanity(args.cache_dir, start, end)
    print(json.dumps(report, indent=2))
    if args.out:
        Path(args.out).write_text(
            json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
