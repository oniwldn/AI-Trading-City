"""Phase 3 backtest runner: blend vs legacy, realistic vs ideal.

Window (design section 5): 12 months, Mon 15 Dec 2025 - Fri
11 Dec 2026.  First 8 months = development (dials frozen at the
approved defaults; only pre-declared comparisons), last 4 months
= untouched test.  Realistic 30-minute cadence decides; ideal
5M-close cadence is reported for comparison.  Legacy replays on
the same window/cadence/costs.

Usage:
    python -m backtest.run_backtest --cache-dir <dir> \
        --group main|sensitivity|all --out <results.json>
"""

from __future__ import annotations

import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import date, datetime, timezone

from agents.blend_config import DEFAULT_BLEND_CONFIG
from agents.magnets import build_magnet_map
from backtest.news_events import high_impact_usd_events
from backtest.replay import (
    TowerData,
    metrics,
    realistic_eval_times,
    simulate,
    split_metrics,
    trading_days,
)

START = date(2025, 12, 15)
END = date(2026, 12, 11)
DEV_END = date(2026, 8, 14)  # last dev trading day (Friday)
TEST_START = date(2026, 8, 17)


def _weeks(start, end):
    return len(list(trading_days(start, end))) / 5.0


def _serialise_trade(trade):
    out = dict(trade)
    for key in ("opened_at", "closed_at"):
        value = out.get(key)
        out[key] = value.isoformat() if value is not None else None
    return out


def run_one(spec):
    """One simulation (top-level for multiprocessing)."""
    tower = TowerData(spec["cache_dir"], spec["tower"])
    config = DEFAULT_BLEND_CONFIG
    if spec.get("config_overrides"):
        config = replace(config, **spec["config_overrides"])
    result = simulate(
        tower,
        spec["strategy"],
        spec["cadence"],
        spec["start"],
        spec["end"],
        config=config,
        news_events=high_impact_usd_events() if spec.get("news") else [],
    )
    trades = result["trades"]
    splits = split_metrics(
        trades,
        DEV_END,
        _weeks(START, END),
        _weeks(START, DEV_END),
        _weeks(TEST_START, END),
    )
    return {
        "name": spec["name"],
        "tower": spec["tower"],
        "strategy": spec["strategy"],
        "cadence": spec["cadence"],
        "news": bool(spec.get("news")),
        "config_overrides": spec.get("config_overrides") or {},
        "window": [spec["start"].isoformat(), spec["end"].isoformat()],
        "metrics": {
            key: splits[key] for key in ("all", "dev", "test")
        },
        "stats": result["stats"],
        "invalid_reasons": result["invalid_reasons"],
        "trades": [_serialise_trade(t) for t in trades],
    }


def specs_for_group(group, cache_dir):
    specs = []
    if group in ("main", "all"):
        for tower in ("nasdaq", "gold"):
            specs.append({
                "name": f"blend-realistic-{tower}",
                "cache_dir": cache_dir, "tower": tower,
                "strategy": "blend", "cadence": "realistic",
                "start": START, "end": END, "news": True,
            })
            specs.append({
                "name": f"blend-ideal-{tower}",
                "cache_dir": cache_dir, "tower": tower,
                "strategy": "blend", "cadence": "ideal",
                "start": START, "end": END, "news": True,
            })
            specs.append({
                "name": f"legacy-realistic-{tower}",
                "cache_dir": cache_dir, "tower": tower,
                "strategy": "legacy", "cadence": "realistic",
                "start": START, "end": END, "news": False,
            })
    if group in ("sensitivity", "all"):
        for tower in ("nasdaq", "gold"):
            specs.append({
                "name": f"blend-realistic-nonews-{tower}",
                "cache_dir": cache_dir, "tower": tower,
                "strategy": "blend", "cadence": "realistic",
                "start": START, "end": END, "news": False,
            })
            # Pre-declared dial comparisons, development window only.
            for min_r in (1.25, 2.0):
                specs.append({
                    "name": f"blend-realistic-minr{min_r}-{tower}-dev",
                    "cache_dir": cache_dir, "tower": tower,
                    "strategy": "blend", "cadence": "realistic",
                    "start": START, "end": DEV_END, "news": True,
                    "config_overrides": {"min_r": min_r},
                })
            # Design section 6 relaxations, one at a time then
            # combined, plus the displacement judgement call.
            # Development window only — test stays untouched.
            for label, overrides in (
                ("fvg5m", {"allow_5m_fvg": True}),
                ("nosweep", {"sweep_optional_at_magnet": True}),
                ("fvg5m-nosweep", {
                    "allow_5m_fvg": True,
                    "sweep_optional_at_magnet": True,
                }),
                ("dispsame", {"displacement_same_candle": True}),
            ):
                specs.append({
                    "name": f"blend-realistic-{label}-{tower}-dev",
                    "cache_dir": cache_dir, "tower": tower,
                    "strategy": "blend", "cadence": "realistic",
                    "start": START, "end": DEV_END, "news": True,
                    "config_overrides": overrides,
                })
    return specs


def check_magnet_cache(cache_dir, samples=24):
    """Cached magnet maps must equal fresh builds (minus the
    price-relative side/distance display fields)."""
    fields = ("centre", "lower", "upper", "label", "timeframe",
              "touches", "rank", "id")
    times = list(realistic_eval_times(START, END))
    step = max(1, len(times) // samples)
    checked = 0
    for tower_name in ("nasdaq", "gold"):
        tower = TowerData(cache_dir, tower_name)
        for now in times[::step]:
            snapshot = tower.build_snapshot(now)
            if snapshot is None:
                continue
            cached = tower.magnet_map(
                snapshot, now, DEFAULT_BLEND_CONFIG
            )
            fresh = build_magnet_map(
                snapshot, now=now, config=DEFAULT_BLEND_CONFIG
            )
            cached_rows = [
                tuple(m.get(f) for f in fields)
                for m in cached["magnets"]
            ]
            fresh_rows = [
                tuple(m.get(f) for f in fields)
                for m in fresh["magnets"]
            ]
            if cached_rows != fresh_rows:
                raise AssertionError(
                    f"magnet cache mismatch {tower_name} at {now}"
                )
            checked += 1
    return checked


def _fmt(value, digits=2):
    if value is None:
        return "n/a"
    return f"{value:.{digits}f}"


def print_summary(runs):
    for run in runs:
        print(f"\n== {run['name']} ==")
        for split in ("dev", "test", "all"):
            m = run["metrics"][split]
            print(
                f" {split:4s} trades={m['trades']:3d} "
                f"win%={_fmt((m['win_rate'] or 0) * 100, 1):>5s} "
                f"exp={_fmt(m['expectancy_r'])}R "
                f"PF={_fmt(m['profit_factor'])} "
                f"total={_fmt(m['total_r'])}R "
                f"maxDD={_fmt(m['max_drawdown_r'])}R "
                f"perWeek={_fmt(m['trades_per_week'])} "
                f"avgPlanRR={_fmt(m['avg_planned_rr'])}"
            )
        stats = run["stats"]
        print(
            f" evals={stats.get('evaluations')} "
            f"entries={stats.get('entries', 0)} "
            f"missed={stats.get('missed_setups', 0)} "
            f"openAtEnd={stats.get('open_at_end', 0)}"
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache-dir", required=True)
    parser.add_argument(
        "--group", choices=("main", "sensitivity", "all"),
        default="all",
    )
    parser.add_argument("--out", required=True)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument(
        "--only", default=None,
        help="comma-separated run-name substrings to include",
    )
    args = parser.parse_args()

    checked = check_magnet_cache(args.cache_dir)
    print(f"magnet-cache equivalence: {checked} sampled maps OK", flush=True)

    specs = specs_for_group(args.group, args.cache_dir)
    if args.only:
        wanted = [part.strip() for part in args.only.split(",")]
        specs = [
            spec for spec in specs
            if any(part in spec["name"] for part in wanted)
        ]
    print(f"running {len(specs)} simulations...", flush=True)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        runs = list(pool.map(run_one, specs))
    runs.sort(key=lambda run: run["name"])

    # Combined (both towers) metrics for the headline runs.
    combined = {}
    for label, names in (
        ("blend-realistic", ("blend-realistic-nasdaq",
                             "blend-realistic-gold")),
        ("blend-ideal", ("blend-ideal-nasdaq", "blend-ideal-gold")),
        ("legacy-realistic", ("legacy-realistic-nasdaq",
                              "legacy-realistic-gold")),
        ("blend-realistic-nonews", ("blend-realistic-nonews-nasdaq",
                                    "blend-realistic-nonews-gold")),
    ):
        selected = [r for r in runs if r["name"] in names]
        if len(selected) != 2:
            continue
        trades = []
        for run in selected:
            for trade in run["trades"]:
                trade = dict(trade)
                for key in ("opened_at", "closed_at"):
                    if trade.get(key):
                        trade[key] = datetime.fromisoformat(trade[key])
                trades.append(trade)
        splits = split_metrics(
            trades, DEV_END,
            _weeks(START, END), _weeks(START, DEV_END),
            _weeks(TEST_START, END),
        )
        combined[label] = {
            key: splits[key] for key in ("all", "dev", "test")
        }

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window": {
            "start": START.isoformat(),
            "end": END.isoformat(),
            "dev_end": DEV_END.isoformat(),
            "test_start": TEST_START.isoformat(),
            "weeks_all": _weeks(START, END),
            "weeks_dev": _weeks(START, DEV_END),
            "weeks_test": _weeks(TEST_START, END),
        },
        "runs": runs,
        "combined": combined,
    }
    out_path = args.out
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=1, default=str)
    print_summary(runs)
    for label, splits in combined.items():
        print(f"\n== COMBINED {label} ==")
        for split in ("dev", "test", "all"):
            m = splits[split]
            print(
                f" {split:4s} trades={m['trades']:3d} "
                f"win%={_fmt((m['win_rate'] or 0) * 100, 1):>5s} "
                f"exp={_fmt(m['expectancy_r'])}R "
                f"PF={_fmt(m['profit_factor'])} "
                f"total={_fmt(m['total_r'])}R "
                f"maxDD={_fmt(m['max_drawdown_r'])}R"
            )
    print(f"\nresults written to {out_path}")


if __name__ == "__main__":
    main()
