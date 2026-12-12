"""Gate-relaxation study for the blend strategy (dev window only).

Andy approved loosening gates and retesting on Sat 12 Dec 2026
after the Phase 3 backtest failed by starvation (3 trades/12mo).
This runner measures single-gate relaxations, then combinations,
on the DEVELOPMENT window only (15 Dec 2025 - 14 Aug 2026).  The
test window (17 Aug - 11 Dec 2026) is never touched here; Andy
picks a candidate first and the test runs after.

Realistic 30-minute cadence, same costs/fills as Phase 3.
All relaxations are config overrides; defaults stay approved.

Usage:
    python -m backtest.relaxation_study --cache-dir <dir> \
        --group single|combos --out <results.json> [--workers 4]
"""

from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import date, datetime, timezone

from agents.blend_config import DEFAULT_BLEND_CONFIG
from backtest.news_events import high_impact_usd_events
from backtest.replay import TowerData, metrics, simulate, trading_days

START = date(2025, 12, 15)
DEV_END = date(2026, 8, 14)
DEV_WEEKS = len(list(trading_days(START, DEV_END))) / 5.0
# Untouched test window.  Only reachable via the explicit
# --run-test-window-f3 flag in main(); Andy picked F3 on
# 12 Dec 2026 for a single run here.  Do not tune on it.
TEST_START = date(2026, 8, 17)
TEST_END = date(2026, 12, 11)
TEST_WEEKS = len(list(trading_days(TEST_START, TEST_END))) / 5.0

# Single-gate relaxations vs the approved baseline.  Each is a
# definition a trader could plausibly mean, not micro-tuning.
SINGLES = {
    "baseline": ("Approved design, no relaxation", {}),
    "disp_exp_1.25": ("Displacement body expansion 1.5x -> 1.25x",
                      {"displacement_body_expansion": 1.25}),
    "disp_exp_1.0": ("Displacement body expansion 1.5x -> 1.0x (any above-average body)",
                     {"displacement_body_expansion": 1.0}),
    "disp_ratio_0.50": ("Displacement body/range 60% -> 50%",
                        {"displacement_body_ratio": 0.50}),
    "disp_window_2h": ("Sweep->displacement window 1h -> 2h",
                       {"sweep_to_displacement_bars": 8}),
    "disp_window_3h": ("Sweep->displacement window 1h -> 3h",
                       {"sweep_to_displacement_bars": 12}),
    "disp_5m": ("5M displacement candle may satisfy the leg",
                {"allow_5m_displacement": True}),
    "fvg_5m": ("5M FVG may be the retracement zone (Phase 3 variant)",
               {"allow_5m_fvg": True}),
    "sweep_optional": ("Displacement starting at magnet needs no sweep (Phase 3 variant)",
                       {"sweep_optional_at_magnet": True}),
    "bias_4h": ("Bias: 4H read alone tradeable",
                {"bias_mode": "4h"}),
    "bias_either": ("Bias: 4H preferred, 1H tradeable when 4H neutral",
                    {"bias_mode": "either"}),
    "retrace_10pct": ("Retracement depth 25% -> 10% into FVG",
                      {"retracement_min_fraction": 0.10}),
    "retrace_any_touch": ("Retracement: any touch of FVG counts",
                          {"retracement_min_fraction": 0.0}),
    "retrace_window_session": ("Retracement window 3h -> rest of session",
                               {"displacement_to_retracement_bars": 64}),
    "fvg_tol_0.10atr": ("FVG close-through tolerance 0.10xATR(15M)",
                        {"fvg_close_through_tolerance_atr_15m": 0.10}),
    "fresh_60": ("Trigger freshness 30 -> 60 minutes",
                 {"trigger_valid_minutes": 60}),
    "nochase_0.50": ("No-chase run limit 0.25R -> 0.50R",
                     {"no_chase_r": 0.50}),
    "fvg_min_0.10atr": ("FVG minimum size 0.15 -> 0.10 xATR(15M)",
                        {"fvg_min_atr_15m": 0.10}),
    "fvg_min_0.05atr": ("FVG minimum size 0.15 -> 0.05 xATR(15M)",
                        {"fvg_min_atr_15m": 0.05}),
    "sweep_through_any": ("Sweep minimum through far edge 0.05xATR -> any wick",
                          {"sweep_min_through_atr_15m": 0.0}),
    "trigger_window_4h": ("Retracement->trigger window 2h -> 4h",
                          {"retracement_to_trigger_bars": 16}),
    "stop_cap_1.5atr1h": ("Max stop width 1.0 -> 1.5 xATR(1H)",
                          {"max_stop_width_atr_1h": 1.5}),
    "minr_1.25": ("Min-R floor 1.5 -> 1.25 (known non-binding at baseline)",
                  {"min_r": 1.25}),
}

# Combinations chosen after the single-gate results: only
# sweep-optional, 5M displacement, bias, 5M FVG and weaker
# displacement thresholds moved trade count at all; downstream
# gates (retracement/freshness/no-chase) are layered on top to
# test whether they bind once upstream flow exists.
_NOSWEEP = {"sweep_optional_at_magnet": True}
COMBOS = {
    "c1_nosweep_fvg5m": ("Sweep optional + 5M FVG (Phase 3 pair)",
        {**_NOSWEEP, "allow_5m_fvg": True}),
    "c2_nosweep_disp5m": ("Sweep optional + 5M displacement",
        {**_NOSWEEP, "allow_5m_displacement": True}),
    "c4_nosweep_fvg5m_disp5m": ("Sweep optional + 5M FVG + 5M displacement",
        {**_NOSWEEP, "allow_5m_fvg": True, "allow_5m_displacement": True}),
    "c5_c4_bias_either": ("C4 + bias either-timeframe",
        {**_NOSWEEP, "allow_5m_fvg": True, "allow_5m_displacement": True,
         "bias_mode": "either"}),
    "c6_c5_fresh_nochase": ("C5 + trigger fresh 60m + no-chase 0.50R",
        {**_NOSWEEP, "allow_5m_fvg": True, "allow_5m_displacement": True,
         "bias_mode": "either", "trigger_valid_minutes": 60,
         "no_chase_r": 0.50}),
    "c7_c6_weak_disp": ("C6 + displacement expansion 1.0x, body ratio 50%",
        {**_NOSWEEP, "allow_5m_fvg": True, "allow_5m_displacement": True,
         "bias_mode": "either", "trigger_valid_minutes": 60,
         "no_chase_r": 0.50, "displacement_body_expansion": 1.0,
         "displacement_body_ratio": 0.50}),
    "c8_c7_loose_retrace": ("C7 + any-touch retracement, session window, FVG tolerance",
        {**_NOSWEEP, "allow_5m_fvg": True, "allow_5m_displacement": True,
         "bias_mode": "either", "trigger_valid_minutes": 60,
         "no_chase_r": 0.50, "displacement_body_expansion": 1.0,
         "displacement_body_ratio": 0.50, "retracement_min_fraction": 0.0,
         "displacement_to_retracement_bars": 64,
         "fvg_close_through_tolerance_atr_15m": 0.10}),
    "c9_kitchen_sink": ("C8 + 3h displacement window, tiny FVGs, 4h trigger window, 1.25R floor, wider stop cap, any sweep wick",
        {**_NOSWEEP, "allow_5m_fvg": True, "allow_5m_displacement": True,
         "bias_mode": "either", "trigger_valid_minutes": 60,
         "no_chase_r": 0.50, "displacement_body_expansion": 1.0,
         "displacement_body_ratio": 0.50, "retracement_min_fraction": 0.0,
         "displacement_to_retracement_bars": 64,
         "fvg_close_through_tolerance_atr_15m": 0.10,
         "sweep_to_displacement_bars": 12, "fvg_min_atr_15m": 0.05,
         "retracement_to_trigger_bars": 16, "min_r": 1.25,
         "max_stop_width_atr_1h": 1.5, "sweep_min_through_atr_15m": 0.0}),
    "c10_keep_sweep_all_else": ("Sweep kept; 5M disp/FVG, bias either, fresh/no-chase, weak displacement, loose retracement",
        {"allow_5m_fvg": True, "allow_5m_displacement": True,
         "bias_mode": "either", "trigger_valid_minutes": 60,
         "no_chase_r": 0.50, "displacement_body_expansion": 1.0,
         "displacement_body_ratio": 0.50, "retracement_min_fraction": 0.0,
         "displacement_to_retracement_bars": 64,
         "fvg_close_through_tolerance_atr_15m": 0.10}),
}

_C5 = {**_NOSWEEP, "allow_5m_fvg": True, "allow_5m_displacement": True,
       "bias_mode": "either"}
_C6 = {**_C5, "trigger_valid_minutes": 60, "no_chase_r": 0.50}
COMBOS.update({
    "f1_c6_retrace_any": ("C6 + any-touch retracement",
        {**_C6, "retracement_min_fraction": 0.0}),
    "f2_c6_retrace_session": ("C6 + retracement window rest of session",
        {**_C6, "displacement_to_retracement_bars": 64}),
    "f3_c6_fvg_tol": ("C6 + FVG close-through tolerance 0.10xATR",
        {**_C6, "fvg_close_through_tolerance_atr_15m": 0.10}),
    "f4_c6_disp_exp_1.25": ("C6 + displacement expansion 1.25x",
        {**_C6, "displacement_body_expansion": 1.25}),
    "f5_c6_disp_ratio_0.50": ("C6 + displacement body ratio 50%",
        {**_C6, "displacement_body_ratio": 0.50}),
    "f6_c6_disp_window_2h": ("C6 + sweep->displacement window 2h",
        {**_C6, "sweep_to_displacement_bars": 8}),
    "f7_c6_floor_cap": ("C6 + 1.25R floor + wider stop cap",
        {**_C6, "min_r": 1.25, "max_stop_width_atr_1h": 1.5}),
    "f8_c6_trigger_4h": ("C6 + retracement->trigger window 4h",
        {**_C6, "retracement_to_trigger_bars": 16}),
    "f9_c5_fresh60": ("C5 + trigger freshness 60m only",
        {**_C5, "trigger_valid_minutes": 60}),
    "f10_c5_nochase": ("C5 + no-chase 0.50R only",
        {**_C5, "no_chase_r": 0.50}),
})

_F3 = {**_C6, "fvg_close_through_tolerance_atr_15m": 0.10}
COMBOS.update({
    "g1_f3_ratio": ("F3 (C6+FVG tolerance) + displacement body ratio 50%",
        {**_F3, "displacement_body_ratio": 0.50}),
    "g2_f3_exp125": ("F3 + displacement expansion 1.25x",
        {**_F3, "displacement_body_expansion": 1.25}),
    "g3_f3_retrace_any": ("F3 + any-touch retracement",
        {**_F3, "retracement_min_fraction": 0.0}),
    "g4_f3_ratio_retrace": ("F3 + body ratio 50% + any-touch retracement",
        {**_F3, "displacement_body_ratio": 0.50,
         "retracement_min_fraction": 0.0}),
    "g5_f3_weak_disp_mild": ("F3 + body ratio 50% + expansion 1.25x",
        {**_F3, "displacement_body_ratio": 0.50,
         "displacement_body_expansion": 1.25}),
})


def _categorise(reason):
    return re.sub(r"\d+(\.\d+)?", "N", reason)


def run_one(spec):
    tower = TowerData(spec["cache_dir"], spec["tower"])
    config = replace(DEFAULT_BLEND_CONFIG, **spec["overrides"])
    result = simulate(
        tower, "blend", "realistic", spec["start"], spec["end"],
        config=config, news_events=high_impact_usd_events(),
    )
    trades = result["trades"]
    funnel = Counter()
    for reason, count in result["invalid_reasons"].items():
        funnel[_categorise(reason)] += count
    serialised = []
    for trade in trades:
        row = dict(trade)
        for key in ("opened_at", "closed_at"):
            row[key] = row[key].isoformat() if row.get(key) else None
        serialised.append(row)
    return {
        "variant": spec["variant"],
        "description": spec["description"],
        "overrides": spec["overrides"],
        "tower": spec["tower"],
        "metrics": metrics(trades, spec["weeks"]),
        "stats": result["stats"],
        "funnel_invalid": dict(funnel.most_common()),
        "trades": serialised,
    }


def combine(runs, weeks=DEV_WEEKS):
    """Combined metrics per variant (trades/week is per tower)."""
    out = {}
    variants = sorted({r["variant"] for r in runs})
    for variant in variants:
        selected = [r for r in runs if r["variant"] == variant]
        trades = []
        for run in selected:
            for trade in run["trades"]:
                row = dict(trade)
                for key in ("opened_at", "closed_at"):
                    row[key] = (
                        datetime.fromisoformat(row[key]) if row.get(key) else None
                    )
                trades.append(row)
        # weeks*2 so trades_per_week reads per tower.
        out[variant] = metrics(trades, weeks * 2)
    return out


def _fmt(value, digits=2):
    return "n/a" if value is None else f"{value:.{digits}f}"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache-dir", required=True)
    parser.add_argument("--group", choices=("single", "combos"), required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--only", default=None,
                        help="comma-separated variant names to include")
    parser.add_argument(
        "--run-test-window-f3", action="store_true",
        help="EXPLICIT opt-in: run ONLY f3_c6_fvg_tol once on the "
             "untouched test window (17 Aug - 11 Dec 2026). "
             "Requires --group combos --only f3_c6_fvg_tol.")
    args = parser.parse_args()

    variants = SINGLES if args.group == "single" else COMBOS
    if args.run_test_window_f3:
        if args.group != "combos" or args.only != "f3_c6_fvg_tol":
            raise SystemExit(
                "test-window mode runs f3_c6_fvg_tol only: pass "
                "--group combos --only f3_c6_fvg_tol")
        start, end, weeks = TEST_START, TEST_END, TEST_WEEKS
    else:
        start, end, weeks = START, DEV_END, DEV_WEEKS
    if args.only:
        wanted = {p.strip() for p in args.only.split(",")}
        variants = {k: v for k, v in variants.items() if k in wanted}
    if not variants:
        raise SystemExit("no variants selected")
    specs = [
        {
            "variant": name,
            "description": description,
            "overrides": overrides,
            "tower": tower,
            "cache_dir": args.cache_dir,
            "start": start, "end": end, "weeks": weeks,
        }
        for name, (description, overrides) in variants.items()
        for tower in ("nasdaq", "gold")
    ]
    print(f"{'TEST' if args.run_test_window_f3 else 'dev'} window "
          f"{start}..{end} ({weeks:.1f} weeks); "
          f"running {len(specs)} simulations...", flush=True)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        runs = list(pool.map(run_one, specs))
    combined = combine(runs, weeks)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "group": args.group,
        "window": {"start": start.isoformat(), "end": end.isoformat(),
                   "weeks": weeks},
        "test_window_touched": bool(args.run_test_window_f3),
        "variants": {k: {"description": v[0], "overrides": v[1]}
                     for k, v in variants.items()},
        "runs": runs,
        "combined": combined,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=1, default=str)

    ranked = sorted(
        combined.items(),
        key=lambda kv: (kv[1]["trades"], kv[1]["expectancy_r"] or -99),
        reverse=True,
    )
    for name, m in ranked:
        per_tower = {
            r["tower"]: r["metrics"] for r in runs if r["variant"] == name
        }
        print(
            f"{name:24s} trades={m['trades']:3d} "
            f"(N{per_tower['nasdaq']['trades']}/G{per_tower['gold']['trades']}) "
            f"perWeek/tower={_fmt(m['trades_per_week'])} "
            f"win%={_fmt((m['win_rate'] or 0) * 100, 0):>3s} "
            f"exp={_fmt(m['expectancy_r'])}R PF={_fmt(m['profit_factor'])} "
            f"total={_fmt(m['total_r'])}R maxDD={_fmt(m['max_drawdown_r'])}R"
        )
    print(f"results written to {args.out}")


if __name__ == "__main__":
    main()
