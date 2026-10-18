"""
AI Trading City
MORDOR V3 — THE LIVING CITY

WAR COUNCIL V5 — HISTORICAL FINGERPRINT + TRADE STUDY

This version keeps the existing trading agents and city while adding
historical setup fingerprinting to the Trade Journal.

The Trade Study layer compares feature combinations, shows why a case
matched or differed, and remains non-voting evidence.

Simulation only.
"""

import csv
import io
import json
import sys
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components


# ============================================================
# PROJECT PATH
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# ============================================================
# TRADING CITY IMPORTS
# ============================================================

from data.market_data import get_market_snapshot
from agents.market_structure import analyze_market
from agents.liquidity_sweep import analyze_liquidity
from agents.displacement import analyze_displacement
from agents.fvg_detector import analyze_fvgs
from agents.fvg_retest import analyze_fvg_retests
from agents.setup_engine import build_setup
from agents.entry_validator import validate_entry
from agents.trade_study import analyze_trade_study


# ============================================================
# PAGE
# ============================================================

st.set_page_config(
    page_title="AI Trading City — Mordor V3",
    page_icon="👁️",
    layout="wide",
    initial_sidebar_state="collapsed",
)


# ============================================================
# TRADING DATA
# ============================================================

snapshot = get_market_snapshot()
structure = analyze_market(snapshot)
setup = build_setup(snapshot)
entry_validation = validate_entry(snapshot)

sweeps = analyze_liquidity(snapshot["5M"])
displacements = analyze_displacement(snapshot["5M"])
fvgs = analyze_fvgs(snapshot["5M"])
retests = analyze_fvg_retests(snapshot["5M"])

current_price = setup.get("current_price")
overall_bias = setup.get("overall_bias")
direction = setup.get("direction")
status = setup.get("status")
action = setup.get("action")
setup_type = setup.get("setup_type")
setup_quality = setup.get("setup_quality")
validation_status = entry_validation.get("validation_status")

four_hour = structure["timeframes"]["4H"]
one_hour = structure["timeframes"]["1H"]
five_minute = structure["timeframes"]["5M"]

active_zone = setup.get("active_zone")


# HELPERS
# ============================================================

def first_type(items, item_type):
    return next(
        (item for item in items if item.get("type") == item_type),
        None,
    )


bullish_sweep = first_type(sweeps, "BULLISH_SWEEP")
bearish_sweep = first_type(sweeps, "BEARISH_SWEEP")

bullish_displacement = first_type(
    displacements,
    "BULLISH_DISPLACEMENT",
)

bearish_displacement = first_type(
    displacements,
    "BEARISH_DISPLACEMENT",
)

bullish_fvg = first_type(fvgs, "BULLISH_FVG")
bearish_fvg = first_type(fvgs, "BEARISH_FVG")
# ============================================================
# TRADE STUDY AGENT — HISTORICAL FEATURE COMPARISON
# ============================================================
trade_study = analyze_trade_study({
    "instrument": snapshot.get("market", "NAS100"),
    "direction": direction,
    "setup_type": setup_type,
    "htf_bias": overall_bias,
    "four_hour_bias": four_hour.get("bias"),
    "one_hour_bias": one_hour.get("bias"),
    "liquidity": bullish_sweep or bearish_sweep or {},
    "displacement": bullish_displacement or bearish_displacement or {},
    "fvg": bullish_fvg or bearish_fvg or {},
    "fvg_retest": retests[-1] if retests else {},
    "active_zone": active_zone or {},
    "action": action,
})


# ============================================================

# Market Intelligence: deterministic summary of the current trading state.
htf_aligned = (
    four_hour.get("bias") == one_hour.get("bias")
    and four_hour.get("bias") in {"BULLISH", "BEARISH"}
)
active_zone_text = (
    f"{active_zone.get('timeframe', 'NONE')} {active_zone.get('type', '')}"
    if active_zone else "NONE"
)
reaction_text = "NONE"
if bullish_sweep:
    reaction_text = f"Bullish liquidity sweep · {bullish_sweep.get('strength', 'UNKNOWN')}"
elif bearish_sweep:
    reaction_text = f"Bearish liquidity sweep · {bearish_sweep.get('strength', 'UNKNOWN')}"
if bullish_displacement:
    reaction_text += f" · bullish displacement {bullish_displacement.get('strength', 'UNKNOWN')}"
elif bearish_displacement:
    reaction_text += f" · bearish displacement {bearish_displacement.get('strength', 'UNKNOWN')}"

market_assessment = (
    f"{overall_bias or 'MIXED'} bias with HTF alignment and a {setup_quality or 'NONE'} setup"
    if htf_aligned and setup_type
    else f"{overall_bias or 'MIXED'} bias; waiting for stronger alignment or confirmation"
)
market_watch = (
    "Continuation from the active zone and whether the 5M reaction holds"
    if active_zone
    else "A meaningful HTF supply/demand zone and a confirmed 5M reaction"
)


# ============================================================
# HISTORICAL MEMORY — TRADE JOURNAL V1
# ============================================================
# The Journal can now load real historical trades from a CSV.
# No synthetic win-rate data is created. Until the user loads
# historical records, memory remains OFFLINE and does not alter
# the Council verdict.

HISTORY_PATH = PROJECT_ROOT / "data" / "historical_trades.csv"
HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)

HISTORY_FIELDS = [
    "date",
    "direction",
    "outcome",
    "r",
    "setup_type",
    "htf_bias",
    "zone_type",
    "liquidity_sweep",
    "displacement",
    "fvg",
    "fvg_retest",
    "record_status",
    "source",
]


def normalize_history_value(value):
    return str(value or "").strip().upper().replace(" ", "_")


def load_historical_trades():
    if not HISTORY_PATH.exists():
        return []
    try:
        with HISTORY_PATH.open("r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        cleaned = []
        for row in rows:
            record = {field: str(row.get(field, "")).strip() for field in HISTORY_FIELDS}
            record["direction"] = normalize_history_value(record["direction"])
            record["outcome"] = normalize_history_value(record["outcome"])
            record["setup_type"] = normalize_history_value(record["setup_type"])
            record["htf_bias"] = normalize_history_value(record["htf_bias"])
            record["zone_type"] = normalize_history_value(record["zone_type"])
            record["liquidity_sweep"] = normalize_history_value(record["liquidity_sweep"])
            record["displacement"] = normalize_history_value(record["displacement"])
            record["fvg"] = normalize_history_value(record["fvg"])
            record["fvg_retest"] = normalize_history_value(record["fvg_retest"])
            record["record_status"] = normalize_history_value(record.get("record_status", ""))
            record["source"] = str(record.get("source", "")).strip()
            try:
                record["r_value"] = float(record["r"]) if record["r"] else None
            except ValueError:
                record["r_value"] = None
            cleaned.append(record)
        return cleaned
    except Exception:
        return []


def classify_record_status(record):
    """Return an explicit evidence state; never infer verification from outcome alone."""
    status = normalize_history_value(record.get("record_status", ""))
    if status in {"VERIFIED", "VERIFIED_TRADE"}:
        return "VERIFIED"
    if status in {"STUDY", "STUDY_CASE", "UNVERIFIED", "UNKNOWN"}:
        return "STUDY"
    if record.get("outcome") or record.get("r"):
        return "OUTCOME_RECORDED"
    return "STUDY"


def evidence_label(record):
    status = classify_record_status(record)
    if status == "VERIFIED":
        return "VERIFIED"
    if status == "OUTCOME_RECORDED":
        return "OUTCOME RECORDED"
    return "STUDY CASE"


def save_uploaded_history(uploaded_file):
    raw = uploaded_file.getvalue()
    text = raw.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    rows = list(reader)
    with HISTORY_PATH.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=HISTORY_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({
                field: row.get(field, "")
                for field in HISTORY_FIELDS
            })
    return len(rows)


def current_memory_signature():
    sweep = bullish_sweep or bearish_sweep or {}
    displacement = bullish_displacement or bearish_displacement or {}
    fvg = bullish_fvg or bearish_fvg or {}
    zone_type = (active_zone or {}).get("type", "")
    return {
        "direction": normalize_history_value(direction),
        "setup_type": normalize_history_value(setup_type),
        "htf_bias": normalize_history_value(overall_bias),
        "zone_type": normalize_history_value(zone_type),
        "liquidity_sweep": normalize_history_value(sweep.get("type", "")),
        "displacement": normalize_history_value(displacement.get("strength", "")),
        "fvg": normalize_history_value(fvg.get("type", "")),
        "fvg_retest": "CONFIRMED" if retests else "NONE",
    }


def historical_similarity(record, current):
    weights = {
        "direction": 25,
        "setup_type": 20,
        "htf_bias": 15,
        "zone_type": 10,
        "liquidity_sweep": 10,
        "displacement": 10,
        "fvg": 5,
        "fvg_retest": 5,
    }
    score = 0
    for key, weight in weights.items():
        rv = normalize_history_value(record.get(key, ""))
        cv = normalize_history_value(current.get(key, ""))
        if rv and cv and rv == cv:
            score += weight
    return score


historical_trades = load_historical_trades()
current_memory = current_memory_signature()

memory_matches = []
for record in historical_trades:
    score = historical_similarity(record, current_memory)
    if score >= 60:
        item = dict(record)
        item["similarity"] = score
        memory_matches.append(item)

memory_matches.sort(key=lambda x: (x["similarity"], x.get("date", "")), reverse=True)

match_wins = sum(1 for r in memory_matches if classify_record_status(r) == "VERIFIED" and r.get("outcome") in {"WIN", "WON", "PROFIT"})
match_losses = sum(1 for r in memory_matches if classify_record_status(r) == "VERIFIED" and r.get("outcome") in {"LOSS", "LOST", "LOSING"})
match_breakeven = sum(1 for r in memory_matches if classify_record_status(r) == "VERIFIED" and r.get("outcome") in {"BE", "BREAKEVEN", "BREAK_EVEN"})
verified_matches = sum(1 for r in memory_matches if classify_record_status(r) == "VERIFIED")
match_sample = len(memory_matches)
match_win_rate = round((match_wins / verified_matches) * 100, 1) if verified_matches else None
r_values = [r["r_value"] for r in memory_matches if classify_record_status(r) == "VERIFIED" and r.get("r_value") is not None]
avg_match_r = round(sum(r_values) / len(r_values), 2) if r_values else None

verified_records = [r for r in historical_trades if classify_record_status(r) == "VERIFIED"]
outcome_recorded = [r for r in historical_trades if classify_record_status(r) == "OUTCOME_RECORDED"]
study_records = [r for r in historical_trades if classify_record_status(r) == "STUDY"]
verified_wins = sum(1 for r in verified_records if r.get("outcome") in {"WIN", "WON", "PROFIT"})
verified_losses = sum(1 for r in verified_records if r.get("outcome") in {"LOSS", "LOST", "LOSING"})
verified_be = sum(1 for r in verified_records if r.get("outcome") in {"BE", "BREAKEVEN", "BREAK_EVEN"})
verified_decided = verified_wins + verified_losses
verified_win_rate = round((verified_wins / verified_decided) * 100, 1) if verified_decided else None
verified_r_values = [r["r_value"] for r in verified_records if r.get("r_value") is not None]
verified_avg_r = round(sum(verified_r_values) / len(verified_r_values), 2) if verified_r_values else None

# Historical memory is evidence only. It does not override deterministic
# validation and does not manufacture a directional vote when no records exist.
if verified_matches >= 5 and match_win_rate is not None:
    historical_signal = "LONG" if match_win_rate >= 55 and direction == "LONG" else "SHORT" if match_win_rate >= 55 and direction == "SHORT" else "NEUTRAL"
else:
    historical_signal = "NEUTRAL"

memory_status = "ONLINE" if historical_trades else "OFFLINE"
memory_summary = (
    f"{verified_matches} verified similar setups · {match_win_rate}% win rate"
    if verified_matches and match_win_rate is not None else
    (f"{match_sample} similar setups · outcome evidence insufficient" if match_sample else "No historical matches loaded for this setup")
)


city_data = {
    "market": snapshot.get("market", "NAS100"),
    "price": current_price,
    "bias": overall_bias,
    "direction": direction,
    "status": status,
    "action": action,
    "setup_type": setup_type,
    "setup_quality": setup_quality,
    "four_hour_bias": four_hour.get("bias"),
    "one_hour_bias": one_hour.get("bias"),
    "five_minute_bias": five_minute.get("bias"),
    "liquidity": bullish_sweep or bearish_sweep or {},
    "displacement": bullish_displacement or bearish_displacement or {},
    "fvg": bullish_fvg or bearish_fvg or {},
    "fvg_retest": retests[-1] if retests else {},
    "active_zone": active_zone or {},
    "validation_status": validation_status,
    "agents": {
        "market": {
            "name": "MARKET INTELLIGENCE",
            "role": "Current market context, location and setup state",
            "status": "ANALYSING",
            "signal": overall_bias or "MIXED",
            "confidence": setup_quality or "NONE",
            "assessment": market_assessment,
            "watching": market_watch,
            "details": [
                f"Market: NAS100 · Price: {current_price}",
                f"HTF alignment: {'CONFIRMED' if htf_aligned else 'NOT CONFIRMED'}",
                f"4H / 1H / 5M: {four_hour.get('bias')} / {one_hour.get('bias')} / {five_minute.get('bias')}",
                f"Active zone: {active_zone_text}",
                f"Reaction: {reaction_text}",
                f"Setup: {setup_type or 'NO SETUP'} · Quality: {setup_quality or 'NONE'}",
                f"Action: {action or 'WAIT'}"
            ]
        },
        "structure": {
            "name": "MARKET STRUCTURE",
            "role": "4H / 1H / 5M structure, BOS and HTF alignment",
            "status": "ANALYSING",
            "signal": overall_bias or "MIXED",
            "details": [
                f"4H: {four_hour.get('bias')} / {four_hour.get('confidence')}",
                f"1H: {one_hour.get('bias')} / {one_hour.get('confidence')}",
                f"5M: {five_minute.get('bias')} / {five_minute.get('confidence')}",
                f"Active zone: {(active_zone or {}).get('timeframe', 'NONE')} {(active_zone or {}).get('type', '')}"
            ]
        },
        "liquidity": {
            "name": "LIQUIDITY HUNTER",
            "role": "Liquidity sweeps, grabs and rejection evidence",
            "status": "HUNTING",
            "signal": (bullish_sweep or bearish_sweep or {}).get('strength', 'NONE'),
            "details": [
                f"Sweep: {(bullish_sweep or bearish_sweep or {}).get('type', 'NONE')}",
                f"Strength: {(bullish_sweep or bearish_sweep or {}).get('strength', 'NONE')}",
                f"Swept level: {(bullish_sweep or bearish_sweep or {}).get('swept_level', '—')}",
                f"Sweep price: {(bullish_sweep or bearish_sweep or {}).get('sweep_price', '—')}"
            ]
        },
        "fvg": {
            "name": "FVG FORGE",
            "role": "Displacement and Fair Value Gap evidence",
            "status": "FORGING",
            "signal": (bullish_fvg or bearish_fvg or {}).get('strength', 'NONE'),
            "details": [
                f"FVG: {(bullish_fvg or bearish_fvg or {}).get('type', 'NONE')}",
                f"Bounds: {(bullish_fvg or bearish_fvg or {}).get('lower_bound', '—')} → {(bullish_fvg or bearish_fvg or {}).get('upper_bound', '—')}",
                f"Size: {(bullish_fvg or bearish_fvg or {}).get('size', '—')}",
                f"Displacement: {(bullish_displacement or bearish_displacement or {}).get('strength', 'NONE')}",
                f"Retest: {'CONFIRMED' if retests else 'NONE / OPTIONAL'}"
            ]
        },
        "risk": {
            "name": "RISK VAULT",
            "role": "Entry validation, stop, target and exposure controls",
            "status": validation_status or "NOT_READY",
            "signal": validation_status or "NOT_READY",
            "details": [
                "Simulation account: $100,000",
                "Configured risk: 1% / $1,000 max",
                f"Entry: {entry_validation.get('entry_price', 'NOT READY')}",
                f"Stop: {entry_validation.get('stop_price', 'NOT READY')}",
                f"Target: {entry_validation.get('target_price', 'NOT READY')}",
                f"Risk distance: {entry_validation.get('risk_distance', '—')} points",
                f"Reward:risk: 1:{entry_validation.get('risk_reward', 3)}"
            ]
        },
        "journal": {
            "name": "TRADE JOURNAL",
            "role": "Historical memory, Trade Study comparison and outcome statistics",
            "status": "STUDYING" if trade_study.get("status") == "ONLINE" else memory_status,
            "signal": historical_signal,
            "details": [
                f"Historical trade records: {len(historical_trades)} · Verified: {len(verified_records)}",
                f"Trade Study cases: {trade_study.get('records', 0)}",
                f"Closest similarity: {trade_study.get('similarity', 0)}%",
                f"Evidence scope: {trade_study.get('evidence_scope', 'NO DATA')}",
                f"Closest case: {(trade_study.get('strongest_match') or {}).get('case_id', 'NONE')}",
                f"Matched features: {', '.join((trade_study.get('strongest_match') or {}).get('matched_features', [])) or 'NONE'}",
                f"Current-only evidence: {', '.join((trade_study.get('strongest_match') or {}).get('current_only_features', [])) or 'NONE'}",
                f"Historical-only evidence: {', '.join((trade_study.get('strongest_match') or {}).get('historical_only_features', [])) or 'NONE'}",
                f"Current setup: {setup_type or 'NONE'}",
                "Trade Study is NON-VOTING historical evidence",
                "Historical outcome/R data is not sufficient to claim a win rate"
            ]
        }
    },
    "trade_study": trade_study,
}

# ============================================================
# WAR COUNCIL — DEBATE + DELIBERATION + VERDICT
# ============================================================

def directional_signal(agent, default="NEUTRAL"):
    signal = (agent or {}).get("signal", "")
    text = str(signal).upper()
    if "BULL" in text or "LONG" in text:
        return "LONG"
    if "BEAR" in text or "SHORT" in text:
        return "SHORT"
    return default

def strength_score(value):
    text = str(value or "").upper()
    return {
        "VERY_STRONG": 95, "STRONG": 85, "HIGH": 85,
        "MODERATE": 68, "MEDIUM": 65, "LOW": 45,
        "WEAK": 35, "NONE": 20, "NOT_READY": 15,
    }.get(text, 50)

# ------------------------------------------------------------
# PHASE 1 — INITIAL POSITIONS
# ------------------------------------------------------------
market_vote = directional_signal(city_data["agents"].get("market"))
structure_vote = directional_signal(city_data["agents"].get("structure"))
liquidity_vote = directional_signal(
    {"signal": "BULLISH" if bullish_sweep else "BEARISH" if bearish_sweep else "NONE"}
)
fvg_vote = directional_signal(
    {"signal": "BULLISH" if bullish_fvg else "BEARISH" if bearish_fvg else "NONE"}
)
risk_vote = (
    direction if validation_status == "ENTRY_VALIDATED" and direction in {"LONG", "SHORT"}
    else "NEUTRAL"
)
journal_vote = historical_signal if historical_signal in {"LONG", "SHORT"} else "NEUTRAL"

# ------------------------------------------------------------
# PHASE 2 — EVIDENCE / ARGUMENTS
# ------------------------------------------------------------
market_reason = (
    f"HTF alignment is confirmed and the active {active_zone_text} supports the current {overall_bias or 'MIXED'} context."
    if htf_aligned and active_zone else
    "Higher-timeframe alignment or a meaningful active zone is missing, so conviction is limited."
)
structure_reason = (
    f"4H {four_hour.get('bias')} and 1H {one_hour.get('bias')} structure are aligned; 5M is {five_minute.get('bias')}."
    if four_hour.get('bias') == one_hour.get('bias') and four_hour.get('bias') in {"BULLISH", "BEARISH"}
    else "Higher-timeframe structure is not fully aligned."
)
liquidity_reason = (
    f"{(bullish_sweep or bearish_sweep).get('type','SWEEP')} detected with {(bullish_sweep or bearish_sweep).get('strength','UNKNOWN')} rejection."
    if (bullish_sweep or bearish_sweep) else
    "No confirmed liquidity sweep is present in the current 5M sample."
)
fvg_reason = (
    f"{(bullish_fvg or bearish_fvg).get('type','FVG')} is present after {(bullish_displacement or bearish_displacement or {}).get('strength','UNKNOWN')} displacement; retest is optional."
    if (bullish_fvg or bearish_fvg) else
    "No meaningful FVG is currently providing additional displacement evidence."
)
risk_reason = (
    f"Entry validation passed with structural stop/target controls; configured risk is 1% and the target is 3R."
    if validation_status == "ENTRY_VALIDATED" else
    "Risk controls have not approved an entry, so this agent refuses to support execution."
)
journal_reason = (
    f"Historical memory found {verified_matches} verified comparable setups with a {match_win_rate}% win rate; average verified matched result is {avg_match_r}R."
    if match_sample and avg_match_r is not None else
    f"Historical memory found {verified_matches} verified comparable setups with a {match_win_rate}% win rate."
    if match_sample else
    "No verified historical trade records are loaded yet, so the Journal will not manufacture a directional opinion."
)

agent_arguments = {
    "market": {"vote": market_vote, "confidence": strength_score(setup_quality), "reason": market_reason, "objection": "If the active zone fails, the continuation thesis weakens."},
    "structure": {"vote": structure_vote, "confidence": max(strength_score(four_hour.get('confidence')), strength_score(one_hour.get('confidence'))), "reason": structure_reason, "objection": "A fresh structural break against the current bias would invalidate this view."},
    "liquidity": {"vote": liquidity_vote, "confidence": strength_score((bullish_sweep or bearish_sweep or {}).get('strength')), "reason": liquidity_reason, "objection": "A sweep without sustained follow-through can become a failed reversal."},
    "fvg": {"vote": fvg_vote, "confidence": max(strength_score((bullish_fvg or bearish_fvg or {}).get('strength')), strength_score((bullish_displacement or bearish_displacement or {}).get('strength'))), "reason": fvg_reason, "objection": "FVG evidence alone is not an entry trigger."},
    "risk": {"vote": risk_vote, "confidence": 90 if validation_status == "ENTRY_VALIDATED" else 20, "reason": risk_reason, "objection": "Risk approval is conditional on the deterministic validation remaining valid."},
    "journal": {"vote": journal_vote, "confidence": 70 if setup_type else 20, "reason": journal_reason, "objection": "The journal is a context/recording agent, not proof that a setup will win."},
}

for key, argument in agent_arguments.items():
    city_data["agents"][key]["argument"] = argument["reason"]
    city_data["agents"][key]["objection"] = argument["objection"]
    city_data["agents"][key]["confidence_score"] = argument["confidence"]

# ------------------------------------------------------------
# PHASE 3 — INITIAL VOTE
# ------------------------------------------------------------
votes = [a["vote"] for a in agent_arguments.values()]
long_votes = votes.count("LONG")
short_votes = votes.count("SHORT")
active_votes = long_votes + short_votes

if long_votes >= 4 and long_votes > short_votes:
    initial_decision = "LONG"
elif short_votes >= 4 and short_votes > long_votes:
    initial_decision = "SHORT"
elif active_votes >= 3 and long_votes > short_votes:
    initial_decision = "LEAN LONG"
elif active_votes >= 3 and short_votes > long_votes:
    initial_decision = "LEAN SHORT"
else:
    initial_decision = "NO CONSENSUS"

majority = "LONG" if long_votes > short_votes else "SHORT" if short_votes > long_votes else "NEUTRAL"

# ------------------------------------------------------------
# PHASE 4 — DELIBERATION
# Weighted evidence means the Council does not blindly count heads.
# Structure + liquidity carry more directional weight; FVG supports;
# journal provides context; Risk Vault is a hard execution gate.
# ------------------------------------------------------------
weights = {
    "market": 1.00,
    "structure": 1.35,
    "liquidity": 1.30,
    "fvg": 1.00,
    "risk": 1.50,
    "journal": 0.75,
}

long_score = 0.0
short_score = 0.0
for key, argument in agent_arguments.items():
    score = float(argument["confidence"]) * weights[key]
    if argument["vote"] == "LONG":
        long_score += score
    elif argument["vote"] == "SHORT":
        short_score += score

score_total = long_score + short_score
if score_total:
    weighted_long_pct = round((long_score / score_total) * 100)
    weighted_short_pct = round((short_score / score_total) * 100)
else:
    weighted_long_pct = weighted_short_pct = 0

# Strongest supporting and dissenting voices.
supporters = [(k, v) for k, v in agent_arguments.items() if v["vote"] == majority]
dissenters = [(k, v) for k, v in agent_arguments.items() if majority != "NEUTRAL" and v["vote"] not in {majority, "NEUTRAL"}]
strongest_support = max(supporters, key=lambda x: x[1]["confidence"], default=(None, {"reason": "No majority argument."}))
strongest_dissent = max(dissenters, key=lambda x: x[1]["confidence"], default=(None, {"reason": "No dissenting directional agent."}))

# Build the actual deliberation statement.
if majority in {"LONG", "SHORT"}:
    strongest_side_score = long_score if majority == "LONG" else short_score
    opposing_score = short_score if majority == "LONG" else long_score
    margin = strongest_side_score - opposing_score
    debate = (
        f"{strongest_dissent[0].upper()} challenges the {majority} majority: "
        f"{strongest_dissent[1]['reason']}"
        if strongest_dissent[0] else
        f"The strongest {majority} argument comes from {strongest_support[0].upper()}: "
        f"{strongest_support[1]['reason']}"
    )
    deliberation = (
        f"The Council weighs {majority} at {round(strongest_side_score)} evidence points "
        f"versus {round(opposing_score)} opposing points. "
        f"The evidence margin is {round(margin)} points."
    )
else:
    debate = "No directional majority exists; the Council refuses to manufacture conviction."
    deliberation = "The evidence is too divided for the Council to form a directional thesis."

# ------------------------------------------------------------
# PHASE 5 — FINAL VERDICT
# ------------------------------------------------------------
# Risk Vault is a hard gate. A directional majority can never override it.
if validation_status != "ENTRY_VALIDATED":
    final_verdict = "NO TRADE — RISK GATE"
    verdict_state = "BLOCKED"
    verdict_confidence = min(weighted_long_pct, weighted_short_pct) if score_total else 0
    verdict_reason = "Risk Vault has not approved the deterministic entry validation."
elif majority == "NEUTRAL":
    final_verdict = "NO TRADE — NO CONSENSUS"
    verdict_state = "WAIT"
    verdict_confidence = 0
    verdict_reason = "The Council cannot establish a sufficiently clear directional majority."
else:
    majority_pct = weighted_long_pct if majority == "LONG" else weighted_short_pct
    opposing_pct = weighted_short_pct if majority == "LONG" else weighted_long_pct
    confidence_gap = majority_pct - opposing_pct
    if majority_pct >= 65 and confidence_gap >= 20:
        final_verdict = majority
        verdict_state = "READY FOR VALIDATION"
        verdict_confidence = majority_pct
        verdict_reason = f"{majority} has the strongest weighted evidence and Risk Vault has passed."
    elif majority_pct >= 55:
        final_verdict = f"LEAN {majority}"
        verdict_state = "CAUTION"
        verdict_confidence = majority_pct
        verdict_reason = f"{majority} leads, but the evidence margin is not wide enough for a full Council conviction."
    else:
        final_verdict = "NO TRADE — WEAK EDGE"
        verdict_state = "WAIT"
        verdict_confidence = majority_pct
        verdict_reason = "A directional edge exists, but not strongly enough to justify Council conviction."

# A final deterministic summary for the UI.
city_data["war_council"] = {
    "decision": initial_decision,
    "state": "CONFLICT" if long_votes > 0 and short_votes > 0 else "CONSENSUS" if majority != "NEUTRAL" else "WAIT",
    "long_votes": long_votes,
    "short_votes": short_votes,
    "votes": {k: v["vote"] for k, v in agent_arguments.items()},
    "confidence": round(sum(v["confidence"] for v in agent_arguments.values()) / len(agent_arguments)),
    "debate": debate,
    "strongest_support": strongest_support[0].upper() if strongest_support[0] else "NONE",
    "strongest_dissent": strongest_dissent[0].upper() if strongest_dissent[0] else "NONE",
    "summary": (
        f"{long_votes} of 6 agents favour LONG." if long_votes > short_votes
        else f"{short_votes} of 6 agents favour SHORT." if short_votes > long_votes
        else "The council has no directional majority."
    ),
    "weights": weights,
    "weighted_long_score": round(long_score, 1),
    "weighted_short_score": round(short_score, 1),
    "weighted_long_pct": weighted_long_pct,
    "weighted_short_pct": weighted_short_pct,
    "deliberation": deliberation,
    "verdict": final_verdict,
    "verdict_state": verdict_state,
    "verdict_confidence": verdict_confidence,
    "verdict_reason": verdict_reason,
    "risk_gate": validation_status == "ENTRY_VALIDATED",
}


city_data["historical_memory"] = {
    "status": memory_status,
    "records": len(historical_trades),
    "matches": match_sample,
    "wins": match_wins,
    "losses": match_losses,
    "breakeven": match_breakeven,
    "win_rate": match_win_rate,
    "average_r": avg_match_r,
    "signal": historical_signal,
    "summary": memory_summary,
    "current_signature": current_memory,
    "top_matches": [
        {
            "date": r.get("date", ""),
            "direction": r.get("direction", ""),
            "outcome": r.get("outcome", ""),
            "r": r.get("r", ""),
            "similarity": r.get("similarity", 0),
        }
        for r in memory_matches[:5]
    ],
    "verified_records": len(verified_records),
    "outcome_recorded": len(outcome_recorded),
    "study_records": len(study_records),
    "verified_wins": verified_wins,
    "verified_losses": verified_losses,
    "verified_breakeven": verified_be,
    "verified_win_rate": verified_win_rate,
    "verified_avg_r": verified_avg_r,
    "verified_match_sample": verified_matches,
    "verified_match_win_rate": match_win_rate,
    "verified_match_avg_r": avg_match_r,
}

city_json = json.dumps(city_data)


# ============================================================
# MORDOR 3D HTML
# ============================================================

city_html = """
<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<style>
html,body{margin:0;width:100%;height:100%;overflow:hidden;background:#020202;font-family:Arial,Helvetica,sans-serif}
#city{width:100%;height:100%;min-height:680px;position:relative;overflow:hidden;background:radial-gradient(circle at 50% 55%,rgba(135,43,10,.16),transparent 36%),linear-gradient(#020202,#0a0503)}
canvas{display:block}
#hud{position:absolute;inset:0;pointer-events:none;z-index:10}
#brand{position:absolute;top:22px;left:28px;color:#d8c8b8;text-shadow:0 2px 15px #000}
#brand h1{margin:0;font-size:22px;letter-spacing:6px;font-weight:800}
#brand p{margin:6px 0 0;color:#7b6b5e;font-size:9px;letter-spacing:3px}
#marketBadge{margin-top:14px;display:inline-block;padding:8px 12px;border:1px solid #704125;background:rgba(8,5,3,.84);color:#d1b49b;border-radius:4px;font-size:10px;letter-spacing:1.4px}
#instructions{position:absolute;top:24px;right:28px;color:#76685e;font-size:9px;line-height:1.6;text-align:right;letter-spacing:1.5px}
#towerReadout{display:none}
.readout-title{color:#d0b79f;font-size:10px;letter-spacing:2px;margin-bottom:9px}
.readout-row{display:flex;justify-content:space-between;gap:12px;margin-top:6px;font-size:9px;letter-spacing:.8px}
.readout-row span:first-child{color:#716259}.readout-row span:last-child{color:#c5aa92;text-align:right}
#councilPanel{position:absolute;right:28px;top:120px;width:300px;padding:14px 15px;border:1px solid rgba(135,74,38,.72);background:rgba(7,4,3,.9);box-shadow:0 0 38px rgba(0,0,0,.65);backdrop-filter:blur(7px);color:#c9b5a4}
.council-head{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid rgba(112,65,37,.35);padding-bottom:9px;margin-bottom:9px}.council-title{font-size:10px;letter-spacing:2px;color:#e0c5ae;font-weight:800}.council-state{font-size:8px;letter-spacing:1.4px;padding:4px 7px;border:1px solid #704125;color:#d7ad8d;background:#100806}.council-decision{text-align:center;font-size:19px;letter-spacing:3px;font-weight:900;color:#e5cbb5;padding:7px 0 10px;text-shadow:0 0 14px rgba(218,91,31,.35)}.council-summary{text-align:center;color:#8d796c;font-size:9px;line-height:1.4;margin-bottom:10px}.council-agent{display:grid;grid-template-columns:1fr auto;gap:8px;padding:5px 0;border-top:1px solid rgba(112,65,37,.22);font-size:8px;letter-spacing:1px}.council-agent-name{color:#9d8979}.council-agent-vote{color:#d2b198;font-weight:700}.council-counts{display:flex;justify-content:center;gap:18px;margin-top:10px;color:#8e7768;font-size:8px;letter-spacing:1px}.council-counts b{color:#d1af95}.council-note{margin-top:9px;text-align:center;color:#5f5047;font-size:7px;letter-spacing:1.2px}.council-section{margin-top:9px;padding:8px 9px;border:1px solid rgba(112,65,37,.30);background:rgba(15,8,5,.48);font-size:8px;line-height:1.5;color:#aa9280}.council-section b{display:block;color:#8e705d;font-size:7px;letter-spacing:1.4px;margin-bottom:4px}.council-verdict{margin-top:10px;padding:10px;border:1px solid rgba(177,91,37,.62);background:rgba(35,13,6,.72);text-align:center}.council-verdict-label{font-size:7px;letter-spacing:2px;color:#8e705d}.council-verdict-value{margin-top:5px;font-size:16px;letter-spacing:2px;font-weight:900;color:#e6c8ad}.council-verdict-state{margin-top:5px;font-size:8px;letter-spacing:1.2px;color:#b8957d}.council-agent-vote{font-weight:700}.council-agent-confidence{color:#78675c;font-size:7px;text-align:right}.council-confidence{text-align:center;margin:8px 0;color:#c9a98d;font-size:8px;letter-spacing:1.2px}.council-debate{margin-top:9px;padding:8px 9px;border:1px solid rgba(112,65,37,.38);background:rgba(20,10,6,.58);color:#bda28f;font-size:8px;line-height:1.5}.council-debate b{display:block;color:#8e705d;font-size:7px;letter-spacing:1.4px;margin-bottom:4px}
#legend{position:absolute;left:28px;bottom:27px;color:#716258;font-size:9px;letter-spacing:1.3px}
#legend b{color:#9c7c64;font-weight:600}
#vignette{position:absolute;inset:0;box-shadow:inset 0 0 170px rgba(0,0,0,.9),inset 0 -100px 140px rgba(0,0,0,.55);pointer-events:none}
#agentPanel{position:absolute;left:28px;top:105px;width:285px;max-height:calc(100% - 135px);padding:16px;box-sizing:border-box;border:1px solid rgba(135,74,38,.72);background:rgba(7,4,3,.92);color:#c9b5a4;box-shadow:0 0 38px rgba(0,0,0,.65);backdrop-filter:blur(7px);pointer-events:auto;opacity:0;transform:translateX(-10px);transition:opacity .22s,transform .22s;overflow-y:auto;overflow-x:hidden;scrollbar-width:thin;scrollbar-color:#704125 rgba(7,4,3,.35)}
#agentPanel.visible{opacity:1;transform:translateX(0)}
#agentPanel::-webkit-scrollbar{width:5px}#agentPanel::-webkit-scrollbar-track{background:rgba(7,4,3,.35)}#agentPanel::-webkit-scrollbar-thumb{background:#704125;border-radius:4px}
.agent-kicker{font-size:9px;letter-spacing:2px;color:#8e705d;margin-bottom:7px}
.agent-name{font-size:18px;letter-spacing:2px;color:#e1c9b3;font-weight:800;margin-bottom:5px}
.agent-role{font-size:10px;line-height:1.5;color:#877568;margin-bottom:13px}
.agent-status{display:inline-block;padding:5px 8px;border:1px solid #704125;background:#100806;color:#d9ad8c;font-size:9px;letter-spacing:1.2px;margin-bottom:12px}
.agent-detail{font-size:10px;line-height:1.65;color:#b39a88;border-top:1px solid rgba(112,65,37,.35);padding-top:9px}
.agent-detail div{margin:2px 0}
.agent-assessment{margin-top:10px;padding:9px 10px;border:1px solid rgba(112,65,37,.38);background:rgba(20,10,6,.58);color:#d0b59f;font-size:10px;line-height:1.5}
.agent-assessment b{display:block;color:#8e705d;font-size:8px;letter-spacing:1.5px;margin-bottom:4px}
.agent-watch{margin-top:8px;color:#8d796c;font-size:9px;line-height:1.45}
.trade-study-box{display:none;margin-top:10px;padding:9px 10px;border:1px solid rgba(177,91,37,.42);background:rgba(27,11,6,.62)}
.trade-study-title{font-size:7px;letter-spacing:1.6px;color:#8e705d;margin-bottom:5px}
.trade-study-score{font-size:16px;font-weight:900;letter-spacing:2px;color:#e3c2a8}
.trade-study-scope{margin-top:4px;font-size:7px;letter-spacing:1px;color:#8d796c}
.trade-study-match{margin-top:6px;font-size:8px;line-height:1.45;color:#bca18e}.trade-study-fingerprint{margin-top:9px;padding-top:8px;border-top:1px solid rgba(112,65,37,.28)}.trade-study-row-title{margin-top:7px;color:#8e705d;font-size:6.5px;letter-spacing:1.2px}.trade-study-list{margin-top:3px;color:#bca18e;font-size:7.5px;line-height:1.45}
.agent-hint{margin-top:11px;font-size:8px;letter-spacing:1.2px;color:#5f5047}
.agent-label{position:absolute;transform:translate(-50%,-50%);padding:5px 8px;border:1px solid rgba(137,76,39,.7);background:rgba(7,4,3,.82);color:#d1b49b;font-size:9px;letter-spacing:1.3px;white-space:nowrap;pointer-events:none;text-shadow:0 2px 8px #000;opacity:.86}
</style>
</head>
<body>
<div id="city">
<div id="hud">
<div id="brand"><h1>AI TRADING CITY</h1><p>MORDOR V3 · THE CITY AWAKENS</p><div id="marketBadge">LOADING MARKET</div></div>
<div id="instructions">DRAG · ROTATE<br>SCROLL · ZOOM<br>THE CITY IS ALIVE</div>
<div id="agentPanel">
<div class="agent-kicker">AGENT TOWER</div>
<div class="agent-name" id="agentName">SELECT A DISTRICT</div>
<div class="agent-role" id="agentRole">Click one of the six AI towers to inspect its current state.</div>
<div class="agent-status" id="agentStatus">IDLE</div>
<div class="agent-detail" id="agentDetails"></div>
<div class="agent-assessment" id="agentAssessment"><b>CURRENT ASSESSMENT</b>Awaiting agent selection.</div>
<div class="agent-watch" id="agentWatch">Watching: —</div>
<div class="trade-study-box" id="tradeStudyBox">
<div class="trade-study-title">TRADE STUDY · NON-VOTING</div>
<div class="trade-study-score" id="tradeStudyScore">NO MATCH</div>
<div class="trade-study-scope" id="tradeStudyScope">Historical feature comparison only.</div>
<div class="trade-study-match" id="tradeStudyMatch">Awaiting Journal selection.</div>
<div class="trade-study-fingerprint">
<div class="trade-study-row-title">MATCHED FEATURES</div>
<div class="trade-study-list" id="tradeStudyMatched">—</div>
<div class="trade-study-row-title">CURRENT SETUP FEATURES NOT IN CASE</div>
<div class="trade-study-list" id="tradeStudyCurrentOnly">—</div>
<div class="trade-study-row-title">CASE FEATURES NOT SEEN CURRENTLY</div>
<div class="trade-study-list" id="tradeStudyHistoricalOnly">—</div>
</div>
</div>
<div class="agent-hint">CLICK A TOWER · DRAG TO ROTATE</div>
</div>
<div id="agentLabels"></div>
<div id="councilPanel">
<div class="council-head"><div class="council-title">THE WAR COUNCIL</div><div class="council-state" id="councilState">WAIT</div></div>
<div class="council-decision" id="councilDecision">NO CONSENSUS</div>
<div class="council-summary" id="councilSummary">Six agents are assessing the market.</div>
<div id="councilAgents"></div>
<div class="council-counts"><span>LONG <b id="longVotes">0</b></span><span>SHORT <b id="shortVotes">0</b></span></div>
<div class="council-confidence" id="councilConfidence">COUNCIL CONFIDENCE · 0%</div>
<div class="council-debate"><b>COUNCIL DEBATE</b><span id="councilDebate">Awaiting agent arguments.</span></div>
<div class="council-section"><b>DELIBERATION</b><span id="councilDeliberation">The Council is weighing the evidence.</span></div>
<div class="council-section"><b>EVIDENCE WEIGHT</b><span id="councilWeight">LONG 0% · SHORT 0%</span></div>
<div class="council-verdict"><div class="council-verdict-label">FINAL COUNCIL VERDICT</div><div class="council-verdict-value" id="councilVerdict">WAIT</div><div class="council-verdict-state" id="councilVerdictState">AWAITING DELIBERATION</div></div>
<div class="council-section"><b>VERDICT REASON</b><span id="councilVerdictReason">Awaiting Council deliberation.</span></div>
<div class="council-note">THE COUNCIL ADVISES · DETERMINISTIC RULES DECIDE</div>
</div>
<div id="towerReadout">
<div class="readout-title">THE WAR COUNCIL</div>
<div class="readout-row"><span>MARKET</span><span id="rMarket">—</span></div>
<div class="readout-row"><span>PRICE</span><span id="rPrice">—</span></div>
<div class="readout-row"><span>BIAS</span><span id="rBias">—</span></div>
<div class="readout-row"><span>SETUP</span><span id="rSetup">—</span></div>
<div class="readout-row"><span>ACTION</span><span id="rAction">—</span></div>
</div>
<div id="legend"><b>THE DISTRICTS</b> · MARKET · STRUCTURE · LIQUIDITY · FVG · RISK · JOURNAL</div>
</div>
<div id="vignette"></div>
</div>
<script src="https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.min.js"></script>
<script>
const DATA=__CITY_DATA__;
const root=document.getElementById("city");
const scene=new THREE.Scene();
scene.background=new THREE.Color(0x15100d);
scene.fog=new THREE.FogExp2(0x21150f,0.0038);
const camera=new THREE.PerspectiveCamera(44,root.clientWidth/root.clientHeight,.1,900);
const renderer=new THREE.WebGLRenderer({antialias:true,powerPreference:"high-performance"});
renderer.setPixelRatio(Math.min(window.devicePixelRatio||1,1.8));
renderer.setSize(root.clientWidth,root.clientHeight);
renderer.shadowMap.enabled=true;
renderer.shadowMap.type=THREE.PCFSoftShadowMap;
renderer.outputColorSpace=THREE.SRGBColorSpace;
renderer.toneMapping=THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure=3.0;
root.insertBefore(renderer.domElement,root.firstChild);

scene.add(new THREE.HemisphereLight(0xd9bda2,0x4a2d1e,6.0));
const moon=new THREE.DirectionalLight(0xffe1c7,6.0);
moon.position.set(-90,160,90);moon.castShadow=true;moon.shadow.mapSize.set(2048,2048);scene.add(moon);
const cityLight=new THREE.PointLight(0xff7040,70,360,2);cityLight.position.set(0,30,0);scene.add(cityLight);

// High city fill: this is deliberately strong so the architecture never disappears into black.
const cityFill=new THREE.PointLight(0xffc29d,95,520,2);
cityFill.position.set(0,85,20);
scene.add(cityFill);

// Broad cool/warm separation light for readable silhouettes.
const skylineFill=new THREE.DirectionalLight(0xc9b5a5,3.5);
skylineFill.position.set(-120,160,90);
skylineFill.target.position.set(0,0,0);
scene.add(skylineFill);
const lavaLight=new THREE.PointLight(0xff7335,125,360,2);lavaLight.position.set(0,-1,0);scene.add(lavaLight);
const northLight=new THREE.PointLight(0xffb48a,70,280,2);
northLight.position.set(0,24,-75);scene.add(northLight);
const southLight=new THREE.PointLight(0xff8755,58,280,2);
southLight.position.set(0,20,75);scene.add(southLight);
const eastLight=new THREE.PointLight(0xffa06d,50,250,2);
eastLight.position.set(70,18,0);scene.add(eastLight);
const westLight=new THREE.PointLight(0xff7b50,50,250,2);
westLight.position.set(-70,18,0);scene.add(westLight);


const MAT={
stone:new THREE.MeshStandardMaterial({color:0x665047,roughness:.78,metalness:.08}),
stone2:new THREE.MeshStandardMaterial({color:0x806456,roughness:.72,metalness:.12}),
black:new THREE.MeshStandardMaterial({color:0x3b302b,roughness:.92}),
iron:new THREE.MeshStandardMaterial({color:0x080808,metalness:.8,roughness:.35}),
road:new THREE.MeshStandardMaterial({color:0x2d211c,roughness:.96}),
lava:new THREE.MeshStandardMaterial({color:0xd84a16,emissive:0xb73508,emissiveIntensity:4.2,roughness:.4}),
lava2:new THREE.MeshStandardMaterial({color:0xe54a0d,emissive:0xd02d05,emissiveIntensity:4.8,roughness:.32}),
window:new THREE.MeshStandardMaterial({color:0xffd49b,emissive:0xff7020,emissiveIntensity:9,roughness:.2}),
windowDim:new THREE.MeshStandardMaterial({color:0xd47a3d,emissive:0x9a320c,emissiveIntensity:4.5,roughness:.38})
};

const animatedWindows=[];
const agentBuildings=[];
const agentOrbs=[];
const rings=[];

function box(w,h,d,mat,x,y,z){
 const m=new THREE.Mesh(new THREE.BoxGeometry(w,h,d),mat);
 m.position.set(x,y,z);m.castShadow=true;m.receiveShadow=true;scene.add(m);return m;
}
function cyl(rt,rb,h,mat,x,y,z,seg=16){
 const m=new THREE.Mesh(new THREE.CylinderGeometry(rt,rb,h,seg),mat);
 m.position.set(x,y,z);m.castShadow=true;m.receiveShadow=true;scene.add(m);return m;
}
function addWindows(building,w,h,d,rows,cols){
 for(let r=0;r<rows;r++)for(let c=0;c<cols;c++){
   if(Math.random()>.72)continue;
   const px=building.position.x+(c-(cols-1)/2)*(w/Math.max(cols,2));
   const py=building.position.y-h/2+(r+.65)*(h/(rows+1));
   const pz=building.position.z+d/2+.07;
   const win=box(Math.max(.28,w/cols*.34),Math.max(.35,h/rows*.24),.12,Math.random()>.35?MAT.windowDim:MAT.window,px,py,pz);
   win.userData.phase=Math.random()*Math.PI*2;animatedWindows.push(win);
 }
}
function addSideWindows(x,y,z,w,h,d,rows,cols){
 for(let r=0;r<rows;r++)for(let c=0;c<cols;c++){
   if(Math.random()>.68)continue;
   const win=box(.1,Math.max(.35,h/rows*.24),Math.max(.25,d/cols*.3),MAT.windowDim,x+w/2+.06,y-h/2+(r+.65)*(h/(rows+1)),z+(c-(cols-1)/2)*(d/Math.max(cols,2)));
   win.userData.phase=Math.random()*Math.PI*2;animatedWindows.push(win);
 }
}

// Ground
const ground=new THREE.Mesh(new THREE.CircleGeometry(220,128),new THREE.MeshStandardMaterial({color:0x0a0706,roughness:1}));
ground.rotation.x=-Math.PI/2;ground.position.y=-.55;ground.receiveShadow=true;scene.add(ground);

function flatRing(inner,outer,mat,y){
 const r=new THREE.Mesh(new THREE.RingGeometry(inner,outer,128),mat);
 r.rotation.x=-Math.PI/2;r.position.y=y;scene.add(r);return r;
}
flatRing(145,151,MAT.lava,-.25);
flatRing(118,121,MAT.iron,-.18);
flatRing(86,90,MAT.lava2,-.04);
flatRing(65,74,MAT.lava,.02);

// Roads
for(let i=0;i<20;i++){
 const a=i/20*Math.PI*2;
 const road=box(4.2,.28,154,MAT.road,Math.sin(a)*73,.08,Math.cos(a)*73);
 road.rotation.y=a;
 // road edge lights
 for(let q=18;q<145;q+=18){
   const x=Math.sin(a)*q,z=Math.cos(a)*q;
   const light=box(.45,.18,1.4,MAT.windowDim,x,.3,z);
   light.rotation.y=a;
 }
}

// Inner fortress wall
for(let i=0;i<56;i++){
 const a=i/56*Math.PI*2,r=83;
 const h=7+Math.random()*4;
 const b=box(3.6,h,4.2,MAT.stone2,Math.sin(a)*r,h/2,Math.cos(a)*r);
 b.rotation.y=-a;
}
for(let i=0;i<24;i++){
 const a=i/24*Math.PI*2,r=83;
 cyl(1.7,2.1,14,MAT.black,Math.sin(a)*r,7,Math.cos(a)*r,8);
}

// Districts
const districts=[
 {name:"MARKET",key:"market",angle:.25,r:53,h:31},
 {name:"STRUCTURE",key:"structure",angle:1.30,r:55,h:38},
 {name:"LIQUIDITY",key:"liquidity",angle:2.35,r:54,h:34},
 {name:"FVG",key:"fvg",angle:3.40,r:56,h:29},
 {name:"RISK",key:"risk",angle:4.45,r:53,h:42},
 {name:"JOURNAL",key:"journal",angle:5.50,r:55,h:32}
];

districts.forEach((d,idx)=>{
 const x=Math.sin(d.angle)*d.r,z=Math.cos(d.angle)*d.r;
 const w=10+Math.random()*4,dep=10+Math.random()*4,h=d.h+Math.random()*8;
 const b=box(w,h,dep,MAT.stone2,x,h/2,z);
 addWindows(b,w,h,dep,10,4);addSideWindows(x,h/2,z,w,h,dep,9,3);
 // stepped crown
 box(w*.72,3,w*.72,MAT.black,x,h+1.5,z);
 cyl(.65,.95,2.5,MAT.window,x,h+4.2,z,10);
 // antenna
 cyl(.1,.28,6,MAT.iron,x,h+8,z,8);
 b.userData.agentKey=d.key;agentBuildings.push({mesh:b,name:d.name,key:d.key});
});

// ============================================================
// TORCH NETWORK — FIRE THROUGHOUT THE CITY
// ============================================================

const torchFlames = [];

function createTorch(x, z, scale=1) {
 const group = new THREE.Group();
 group.position.set(x, 0, z);
 group.scale.setScalar(scale);

 const pole = new THREE.Mesh(
   new THREE.CylinderGeometry(.12,.18,2.8,8),
   MAT.iron
 );
 pole.position.y=1.4;
 pole.castShadow=true;
 group.add(pole);

 const cup = new THREE.Mesh(
   new THREE.CylinderGeometry(.38,.22,.42,8),
   MAT.iron
 );
 cup.position.y=2.72;
 group.add(cup);

 const flame = new THREE.Mesh(
   new THREE.ConeGeometry(.48,1.45,12),
   new THREE.MeshBasicMaterial({
     color:0xff5a12,
     transparent:true,
     opacity:.94
   })
 );
 flame.position.y=3.45;
 group.add(flame);

 const core = new THREE.Mesh(
   new THREE.ConeGeometry(.21,.78,10),
   new THREE.MeshBasicMaterial({
     color:0xffd28a
   })
 );
 core.position.y=3.34;
 group.add(core);

 const light = new THREE.PointLight(0xff7b35,8.5,42,2);
 light.position.y=3.1;
 group.add(light);

 scene.add(group);

 torchFlames.push({
   flame,
   core,
   light,
   phase:Math.random()*Math.PI*2
 });
}

// Grand avenues — strong, visible fire.
for(let i=0;i<32;i++){
 const a=i/32*Math.PI*2;
 const r=30+(i%2)*8;
 createTorch(Math.sin(a)*r,Math.cos(a)*r,.95);
}

// Fortress wall — evenly spaced torches.
for(let i=0;i<48;i++){
 const a=i/48*Math.PI*2;
 const r=81.5;
 createTorch(Math.sin(a)*r,Math.cos(a)*r,.72);
}

// Each AI district gets its own fire-lit entrance.
districts.forEach((d)=>{
 const x=Math.sin(d.angle)*d.r;
 const z=Math.cos(d.angle)*d.r;
 const sx=Math.cos(d.angle)*8;
 const sz=-Math.sin(d.angle)*8;

 createTorch(x+sx,z+sz,.85);
 createTorch(x-sx,z-sz,.85);
});

// ============================================================
// LAVA MOAT / RIVERS — molten perimeter around the city
// ============================================================
const lavaMat=new THREE.MeshStandardMaterial({color:0xff3b06,emissive:0xff1700,emissiveIntensity:7.2,roughness:.28,metalness:.03});
const lavaHot=new THREE.MeshStandardMaterial({color:0xffb52e,emissive:0xff3b00,emissiveIntensity:11,roughness:.2});
const lavaDark=new THREE.MeshStandardMaterial({color:0x8e1706,emissive:0x5d0b00,emissiveIntensity:3.5,roughness:.4});
const lavaRings=[];
const lavaGlow=[];

// Broad concentric lava moat around the entire fortress.
for(let i=0;i<4;i++){
 const radius=86+i*8;
 const width=2.6+(i===1?1.4:0);
 const ring=new THREE.Mesh(new THREE.TorusGeometry(radius,width,12,220),i===1?lavaHot:lavaMat);
 ring.rotation.x=Math.PI/2; ring.position.y=.18+i*.055; scene.add(ring); lavaRings.push(ring);
}

// Broken dark crust beneath the glowing surface.
for(let i=0;i<22;i++){
 const a=i/22*Math.PI*2;
 const r=96+Math.random()*18;
 const crust=box(5+Math.random()*7,.16,2.5+Math.random()*3,lavaDark,Math.sin(a)*r,.12,Math.cos(a)*r);
 crust.rotation.y=a+Math.random()*.35;
}

// Major lava channels cutting through the districts.
for(let i=0;i<14;i++){
 const a=i/14*Math.PI*2;
 const r=48+Math.random()*15;
 const len=34+Math.random()*34;
 const river=box(3.2+Math.random()*2.6,.42,len,lavaMat,Math.sin(a)*r,.24,Math.cos(a)*r);
 river.rotation.y=a; lavaRings.push(river);
 const core=box(.7+Math.random()*.7,.18,len*.92,lavaHot,Math.sin(a)*r,.49,Math.cos(a)*r);
 core.rotation.y=a; lavaGlow.push(core);
}

// Volcanic lava pools at key intersections.
for(let i=0;i<9;i++){
 const a=i/9*Math.PI*2+.2;
 const r=52+Math.random()*35;
 const pool=new THREE.Mesh(new THREE.CylinderGeometry(3.5+Math.random()*3.5,4.2+Math.random()*4.5,.42,24),lavaMat);
 pool.position.set(Math.sin(a)*r,.3,Math.cos(a)*r);
 scene.add(pool); lavaRings.push(pool);
}

// Small lavafalls spilling from the outer fortress into the moat.
for(let i=0;i<12;i++){
 const a=i/12*Math.PI*2+.12;
 const r=88; const h=2.5+Math.random()*5;
 const fall=box(1.1+Math.random()*.8,h,.8,lavaHot,Math.sin(a)*r,h/2,Math.cos(a)*r);
 fall.rotation.y=a; lavaRings.push(fall);
}

// Outer city perimeter fires.
for(let i=0;i<34;i++){
 const a=Math.random()*Math.PI*2;
 const r=106+Math.random()*30;
 createTorch(Math.sin(a)*r,Math.cos(a)*r,.55);
}

// Dense outer city
for(let i=0;i<48;i++){
 const a=Math.random()*Math.PI*2,r=92+Math.random()*45;
 const h=8+Math.random()*26,w=4+Math.random()*7,d=4+Math.random()*7;
 const b=box(w,h,d,Math.random()>.45?MAT.stone:MAT.stone2,Math.sin(a)*r,h/2,Math.cos(a)*r);
 addWindows(b,w,h,d,6,3);
 if(Math.random()>.6)cyl(.1,.8,h*.35,MAT.iron,b.position.x,h+.8,b.position.z,8);
}

// Bridges / elevated causeways
for(let i=0;i<6;i++){
 const a=i/6*Math.PI*2;
 const bridge=box(8,1.4,55,MAT.stone2,Math.sin(a)*52,.9,Math.cos(a)*52);
 bridge.rotation.y=a;
 for(let q=0;q<5;q++){
   const x=Math.sin(a)*(30+q*9),z=Math.cos(a)*(30+q*9);
   box(1.2,2,1.2,MAT.iron,x,1.8,z);
 }
}

// ============================================================
// GOTHIC CATHEDRAL — HEADQUARTERS OF AI TRADING CITY
// ============================================================
const cathedral=new THREE.Group();scene.add(cathedral);

const cathedralStone=new THREE.MeshStandardMaterial({color:0x51443c,roughness:.78,metalness:.08});
const cathedralDark=new THREE.MeshStandardMaterial({color:0x211b19,roughness:.9});
const cathedralTrim=new THREE.MeshStandardMaterial({color:0x8b7567,roughness:.62,metalness:.12});
const cathedralGold=new THREE.MeshStandardMaterial({color:0x8b3d18,emissive:0x351005,emissiveIntensity:2.2,roughness:.45});
const cathedralWindow=new THREE.MeshStandardMaterial({color:0xffc07a,emissive:0xff4d12,emissiveIntensity:10,roughness:.18});
const cathedralWindowDim=new THREE.MeshStandardMaterial({color:0xff9a4c,emissive:0xd83b08,emissiveIntensity:6,roughness:.25});

function cadd(g,mat,x=0,y=0,z=0){
 const m=new THREE.Mesh(g,mat);m.position.set(x,y,z);m.castShadow=true;m.receiveShadow=true;cathedral.add(m);return m;
}
function cwindow(x,y,z,w,h,rot=0,mat=cathedralWindow){
 const m=cadd(new THREE.BoxGeometry(w,h,.22),mat,x,y,z);m.rotation.y=rot;animatedWindows.push(m);m.userData.phase=Math.random()*Math.PI*2;return m;
}
function pointedWindow(x,y,z,w,h,rot=0){
 const base=cwindow(x,y,z,w,h*.68,rot,cathedralWindow);
 const top=cadd(new THREE.ConeGeometry(w*.5,h*.34,3),cathedralWindow,x,y+h*.48,z);top.rotation.y=Math.PI/2+rot;return [base,top];
}
function buttress(x,z,rot){
 const g=new THREE.Group();g.position.set(x,0,z);g.rotation.y=rot;
 const b=new THREE.Mesh(new THREE.BoxGeometry(2.8,16,4.2),cathedralStone);b.position.y=8;b.rotation.z=-.12;b.castShadow=true;g.add(b);
 const cap=new THREE.Mesh(new THREE.ConeGeometry(2.1,4.8,4),cathedralTrim);cap.position.y=18.2;cap.rotation.y=Math.PI/4;g.add(cap);
 cathedral.add(g);
}
function cathedralTorch(x,z,s=1){createTorch(x,z,s);}

// Broad cathedral nave and transepts.
cadd(new THREE.BoxGeometry(30,25,58),cathedralStone,0,12.5,0);
cadd(new THREE.BoxGeometry(46,20,20),cathedralStone,0,10,0);

// Layered nave roof and steep gothic ridge.
cadd(new THREE.ConeGeometry(22,19,4),cathedralDark,0,34,0).rotation.y=Math.PI/4;
cadd(new THREE.BoxGeometry(7,22,48),cathedralDark,0,43,0);
cadd(new THREE.ConeGeometry(6.4,13,4),cathedralStone,0,60,0).rotation.y=Math.PI/4;

// Massive twin bell towers.
const towerXs=[-20,20];
towerXs.forEach((x,idx)=>{
 cadd(new THREE.BoxGeometry(13,43,15),cathedralStone,x,21.5,0);
 cadd(new THREE.BoxGeometry(15,4,17),cathedralTrim,x,43.5,0);
 cadd(new THREE.ConeGeometry(10,22,4),cathedralDark,x,56,0).rotation.y=Math.PI/4;
 cadd(new THREE.ConeGeometry(4.7,7,4),cathedralGold,x,69,0).rotation.y=Math.PI/4;
 // bell openings
 for(let side=-1;side<=1;side+=2){
   pointedWindow(x+side*6.58,35,0,3.5,9,Math.PI/2);
 }
 // warm slit windows
 for(let row=0;row<5;row++) pointedWindow(x,11+row*6,7.66,3.1,6,0,);
});

// Central spire and smaller pinnacles.
cadd(new THREE.CylinderGeometry(3.2,5.5,24,8),cathedralTrim,0,67,0);
cadd(new THREE.ConeGeometry(7.5,30,8),cathedralDark,0,94,0);
cadd(new THREE.ConeGeometry(1.4,9,6),cathedralGold,0,113,0);
for(const x of [-28,28,-12,12]){
 cadd(new THREE.ConeGeometry(2.2,12,6),cathedralDark,x,55,0);
 cadd(new THREE.ConeGeometry(.55,5,6),cathedralGold,x,63.5,0);
}

// Giant glowing rose window on the front facade.
const rose=new THREE.Group();rose.position.set(0,27.5,29.35);cathedral.add(rose);
const roseOuter=new THREE.Mesh(new THREE.TorusGeometry(7.3,.9,12,48),cathedralTrim);rose.add(roseOuter);
const roseGlow=new THREE.Mesh(new THREE.CircleGeometry(6.5,32),cathedralWindow);roseGlow.rotation.y=Math.PI;rose.add(roseGlow);
for(let i=0;i<12;i++){
 const spoke=new THREE.Mesh(new THREE.BoxGeometry(.32,12,.2),cathedralGold);spoke.rotation.z=i*Math.PI/6;spoke.position.z=.12;rose.add(spoke);
}
const roseCore=new THREE.Mesh(new THREE.CircleGeometry(2.1,24),cathedralWindowDim);roseCore.rotation.y=Math.PI;roseCore.position.z=.15;rose.add(roseCore);

// Tall pointed windows down the nave and transepts.
for(let y=9;y<=29;y+=5){
 pointedWindow(-11,y,29.35,4.2,7,0);
 pointedWindow(11,y,29.35,4.2,7,0);
}
for(let x of [-15,-7,7,15]) pointedWindow(x,14,10.2,3.3,7,0);

// Huge cathedral entrance and glowing doors.
cadd(new THREE.BoxGeometry(11,16,1.5),cathedralDark,0,8,30.2);
cadd(new THREE.BoxGeometry(4.5,11,.4),cathedralWindowDim,-2.4,6,31.05);
cadd(new THREE.BoxGeometry(4.5,11,.4),cathedralWindowDim,2.4,6,31.05);
const doorArch=cadd(new THREE.TorusGeometry(5.4,1.0,10,32,Math.PI),cathedralTrim,0,14,30.8);doorArch.rotation.z=Math.PI;

// Flying buttresses — strong gothic silhouette.
for(let z=-21;z<=21;z+=10){
 buttress(-17,z,-.45);buttress(17,z,.45);
}
for(let x=-14;x<=14;x+=7){
 buttress(x,-29.5,Math.PI);buttress(x,29.5,0);
}

// Gargoyle-like roof ornaments.
for(let i=0;i<12;i++){
 const a=i/12*Math.PI*2;
 const x=Math.sin(a)*25,z=Math.cos(a)*25;
 const g=cadd(new THREE.ConeGeometry(1.4,3.8,5),cathedralDark,x,32+Math.random()*4,z);
 g.rotation.x=Math.cos(a)*.55;g.rotation.z=Math.sin(a)*.55;
}

// Cathedral firelight: torches, entrance glow and a warm halo.
for(const x of [-14,-7,7,14]){cathedralTorch(x,33,.9);cathedralTorch(x,-33,.9);}
cathedralTorch(-10,34,1.05);cathedralTorch(10,34,1.05);
cathedralTorch(-6,33,1.1);cathedralTorch(6,33,1.1);
const cathedralLight=new THREE.PointLight(0xff6a22,105,150,2);cathedralLight.position.set(0,20,20);scene.add(cathedralLight);
const cathedralRoofLight=new THREE.PointLight(0xff8b3d,80,130,2);cathedralRoofLight.position.set(0,58,0);scene.add(cathedralRoofLight);

// Supernatural Eye — hovering above and behind the cathedral.
const eyeGroup=new THREE.Group();eyeGroup.position.y=132;scene.add(eyeGroup);
const eyeRing=new THREE.Mesh(new THREE.TorusGeometry(13,1.8,18,80),new THREE.MeshStandardMaterial({color:0xff5618,emissive:0xff2f05,emissiveIntensity:9}));eyeGroup.add(eyeRing);
const eyeCore=new THREE.Mesh(new THREE.SphereGeometry(6.8,36,18),new THREE.MeshStandardMaterial({color:0x1a0401,emissive:0xff3507,emissiveIntensity:9}));eyeCore.scale.y=.32;eyeGroup.add(eyeCore);
const pupil=new THREE.Mesh(new THREE.SphereGeometry(2.2,24,12),new THREE.MeshBasicMaterial({color:0xffe0a0}));pupil.scale.y=.3;pupil.position.z=6.3;eyeGroup.add(pupil);
const eyeLight=new THREE.PointLight(0xff3a0a,70,230,2);eyeLight.position.set(0,132,10);scene.add(eyeLight);

// Eye beams fall around the cathedral like searchlights.
for(let i=0;i<9;i++){
 const beam=new THREE.Mesh(new THREE.CylinderGeometry(.06,.9,125,12,1,true),new THREE.MeshBasicMaterial({color:0xe9430d,transparent:true,opacity:.052,side:THREE.DoubleSide,depthWrite:false}));
 beam.position.set(0,75,0);beam.rotation.z=(i-4)*.075;beam.rotation.x=(i%2?.08:-.08);scene.add(beam);
}

// Lava rivers — long arteries flowing between the districts.
for(let i=0;i<8;i++){
 const a=i/8*Math.PI*2+.18;
 const stream=box(4.5+Math.random()*2.5,.5,118+Math.random()*28,MAT.lava2,Math.sin(a)*38,.26,Math.cos(a)*38);
 stream.rotation.y=a; lavaRings.push(stream);
 const hot=box(1.0+Math.random()*.6,.2,106+Math.random()*22,lavaHot,Math.sin(a)*38,.56,Math.cos(a)*38);
 hot.rotation.y=a; lavaGlow.push(hot);
}

// Agent orbs
for(let i=0;i<16;i++){
 const orb=new THREE.Mesh(new THREE.SphereGeometry(.62+Math.random()*.4,16,12),new THREE.MeshStandardMaterial({color:0xff8a3d,emissive:0xff3c08,emissiveIntensity:5}));
 orb.userData={radius:32+Math.random()*62,angle:Math.random()*Math.PI*2,speed:.00025+Math.random()*.00055,height:3+Math.random()*13,phase:Math.random()*Math.PI*2};
 scene.add(orb);agentOrbs.push(orb);
}

// Ash
const particleCount=1100,pos=new Float32Array(particleCount*3);
for(let i=0;i<particleCount;i++){
 const a=Math.random()*Math.PI*2,r=12+Math.random()*190;
 pos[i*3]=Math.sin(a)*r;pos[i*3+1]=Math.random()*120;pos[i*3+2]=Math.cos(a)*r;
}
const pg=new THREE.BufferGeometry();pg.setAttribute("position",new THREE.BufferAttribute(pos,3));
scene.add(new THREE.Points(pg,new THREE.PointsMaterial({color:0xa56f51,size:.42,transparent:true,opacity:.52,depthWrite:false})));

// Orbit rings
for(let i=0;i<4;i++){
 const rr=new THREE.Mesh(new THREE.TorusGeometry(20+i*7,.2,8,100),new THREE.MeshStandardMaterial({color:0x8a3b18,emissive:0x521607,emissiveIntensity:3,transparent:true,opacity:.75}));
 rr.position.y=118+i*8;rr.rotation.x=Math.PI/2;scene.add(rr);rings.push(rr);
}

// HUD
function setText(id,v){const e=document.getElementById(id);if(e)e.textContent=v??"—";}
setText("marketBadge",`${DATA.market} · ${Number(DATA.price||0).toLocaleString()} · ${DATA.bias||"MIXED"} · ${DATA.direction||"WAIT"}`);
setText("rMarket",DATA.market||"—");setText("rPrice",Number(DATA.price||0).toLocaleString());
setText("rBias",DATA.bias||"—");setText("rSetup",DATA.setup_type||"NO SETUP");setText("rAction",DATA.action||"WAIT");

// War Council summary
const council=DATA.war_council||{};
setText("councilState",council.state||"WAIT");
setText("councilDecision",council.decision||"NO CONSENSUS");
setText("councilSummary",council.summary||"Six agents are assessing the market.");
setText("longVotes",council.long_votes??0);
setText("shortVotes",council.short_votes??0);
setText("councilConfidence",`COUNCIL CONFIDENCE · ${council.confidence??0}%`);
setText("councilDebate",council.debate||"Awaiting agent arguments.");
setText("councilDeliberation",council.deliberation||"The Council is weighing the evidence.");
setText("councilWeight",`LONG ${council.weighted_long_pct??0}% · SHORT ${council.weighted_short_pct??0}%`);
setText("councilVerdict",council.verdict||"WAIT");
setText("councilVerdictState",council.verdict_state||"AWAITING DELIBERATION");
setText("councilVerdictReason",council.verdict_reason||"Awaiting Council deliberation.");
const councilAgents=document.getElementById("councilAgents");
const councilNames={market:"MARKET INTELLIGENCE",structure:"MARKET STRUCTURE",liquidity:"LIQUIDITY HUNTER",fvg:"FVG FORGE",risk:"RISK VAULT",journal:"TRADE JOURNAL"};
const tradeStudy=DATA.trade_study||{};
const tradeStudyBox=document.getElementById("tradeStudyBox");
const tradeStudyScore=document.getElementById("tradeStudyScore");
const tradeStudyScope=document.getElementById("tradeStudyScope");
const tradeStudyMatch=document.getElementById("tradeStudyMatch");
const tradeStudyMatched=document.getElementById("tradeStudyMatched");
const tradeStudyCurrentOnly=document.getElementById("tradeStudyCurrentOnly");
const tradeStudyHistoricalOnly=document.getElementById("tradeStudyHistoricalOnly");
const strongestMatch=tradeStudy.strongest_match||((tradeStudy.top_matches||[])[0]||{});
if(tradeStudyScore) setText("tradeStudyScore", tradeStudy.records ? `${tradeStudy.similarity||0}% MATCH` : "NO MATCH");
if(tradeStudyScope) setText("tradeStudyScope", tradeStudy.evidence_scope||"NO DATA");
if(tradeStudyMatch) setText("tradeStudyMatch", tradeStudy.records ? `${strongestMatch.case_id||"NO CASE"} · ${strongestMatch.instrument||"UNKNOWN"} · ${strongestMatch.setup_family||"UNKNOWN SETUP"}` : (tradeStudy.assessment||"No historical comparison available."));
if(tradeStudyMatched) setText("tradeStudyMatched", (strongestMatch.matched_features||[]).join(" · ") || "NONE");
if(tradeStudyCurrentOnly) setText("tradeStudyCurrentOnly", (strongestMatch.current_only_features||[]).join(" · ") || "NONE");
if(tradeStudyHistoricalOnly) setText("tradeStudyHistoricalOnly", (strongestMatch.historical_only_features||[]).join(" · ") || "NONE");
if(councilAgents){councilAgents.innerHTML=Object.entries(councilNames).map(([key,name])=>{const a=(DATA.agents&&DATA.agents[key])||{}; return `<div class="council-agent"><span class="council-agent-name">${name}</span><span class="council-agent-vote">${(council.votes&&council.votes[key])||"NEUTRAL"} <span class="council-agent-confidence">${a.confidence_score??0}%</span></span></div>`;}).join("");}


// ============================================================
// AGENT TOWER INTERACTION
// ============================================================
const agentPanel=document.getElementById("agentPanel");
const agentName=document.getElementById("agentName");
const agentRole=document.getElementById("agentRole");
const agentStatus=document.getElementById("agentStatus");
const agentDetails=document.getElementById("agentDetails");
const agentAssessment=document.getElementById("agentAssessment");
const agentWatch=document.getElementById("agentWatch");
const agentLabels=document.getElementById("agentLabels");
const raycaster=new THREE.Raycaster();
const pointer=new THREE.Vector2();
let selectedAgent=null;
let pointerDownX=0,pointerDownY=0;

function showAgent(key){
  const data=DATA.agents&&DATA.agents[key];
  if(!data)return;
  if(tradeStudyBox) tradeStudyBox.style.display = key === "journal" ? "block" : "none";
  selectedAgent=key;
  agentName.textContent=data.name||key.toUpperCase();
  agentRole.textContent=data.role||"Agent subsystem";
  agentStatus.textContent=data.status||"ACTIVE";
  agentDetails.innerHTML=(data.details||[]).map(x=>`<div>• ${x}</div>`).join("");
  if(agentAssessment){
    agentAssessment.innerHTML=`<b>ARGUMENT</b>${data.argument||data.assessment||"Agent is monitoring its assigned domain."}<br><br><b>OBJECTION</b>${data.objection||"No specific objection raised."}`;
  }
  if(agentWatch){
    agentWatch.textContent=`Watching: ${data.watching||"Assigned market conditions"}`;
  }
  if(key === "journal" && tradeStudyMatch){
    const best=tradeStudy.strongest_match || ((tradeStudy.top_matches||[])[0] || {});
    tradeStudyMatch.textContent = tradeStudy.records
      ? `${best.case_id||"NO CASE"} · ${best.instrument||"UNKNOWN"} · ${best.setup_family||"UNKNOWN SETUP"}`
      : (tradeStudy.assessment || "No historical comparison available.");
    tradeStudyScore.textContent = tradeStudy.records ? `${tradeStudy.similarity||0}% MATCH` : "NO MATCH";
    tradeStudyScope.textContent = tradeStudy.evidence_scope || "NO DATA";
    if(tradeStudyMatched) tradeStudyMatched.textContent = (best.matched_features||[]).join(" · ") || "NONE";
    if(tradeStudyCurrentOnly) tradeStudyCurrentOnly.textContent = (best.current_only_features||[]).join(" · ") || "NONE";
    if(tradeStudyHistoricalOnly) tradeStudyHistoricalOnly.textContent = (best.historical_only_features||[]).join(" · ") || "NONE";
  }
  agentPanel.classList.add("visible");
  agentBuildings.forEach(a=>{a.mesh.scale.setScalar(a.key===key?1.08:1);});
}

function buildAgentLabels(){
  agentLabels.innerHTML="";
  agentBuildings.forEach(a=>{
    const label=document.createElement("div");
    label.className="agent-label";
    label.textContent=a.name;
    label.dataset.key=a.key;
    agentLabels.appendChild(label);
    a.label=label;
  });
}

function updateAgentLabels(){
  const w=root.clientWidth,h=root.clientHeight;
  agentBuildings.forEach(a=>{
    if(!a.label)return;
    const p=a.mesh.position.clone();p.y+=a.mesh.geometry.parameters.height/2+7;
    p.project(camera);
    const visible=p.z>-1&&p.z<1;
    a.label.style.display=visible?"block":"none";
    if(visible){a.label.style.left=((p.x*.5+.5)*w)+"px";a.label.style.top=((-p.y*.5+.5)*h)+"px";}
  });
}

function pickAgent(e){
  const rect=renderer.domElement.getBoundingClientRect();
  pointer.x=((e.clientX-rect.left)/rect.width)*2-1;
  pointer.y=-((e.clientY-rect.top)/rect.height)*2+1;
  raycaster.setFromCamera(pointer,camera);
  const hits=raycaster.intersectObjects(agentBuildings.map(a=>a.mesh),false);
  if(hits.length){showAgent(hits[0].object.userData.agentKey);return true;}
  return false;
}

buildAgentLabels();
renderer.domElement.addEventListener("pointerdown",e=>{pointerDownX=e.clientX;pointerDownY=e.clientY;});
renderer.domElement.addEventListener("pointerup",e=>{
  if(Math.hypot(e.clientX-pointerDownX,e.clientY-pointerDownY)<6)pickAgent(e);
});

// Camera
let spherical={radius:185,theta:.72,phi:1.02};
const target=new THREE.Vector3(0,48,0);
let dragging=false,lastX=0,lastY=0;
function updateCamera(){
 const x=spherical.radius*Math.sin(spherical.phi)*Math.sin(spherical.theta);
 const y=spherical.radius*Math.cos(spherical.phi);
 const z=spherical.radius*Math.sin(spherical.phi)*Math.cos(spherical.theta);
 camera.position.set(x,y+28,z);camera.lookAt(target);
}
updateCamera();
renderer.domElement.addEventListener("pointerdown",e=>{dragging=true;lastX=e.clientX;lastY=e.clientY;renderer.domElement.setPointerCapture(e.pointerId)});
renderer.domElement.addEventListener("pointermove",e=>{
 if(!dragging)return;const dx=e.clientX-lastX,dy=e.clientY-lastY;
 spherical.theta-=dx*.0045;spherical.phi-=dy*.0035;spherical.phi=Math.max(.56,Math.min(1.36,spherical.phi));updateCamera();lastX=e.clientX;lastY=e.clientY;
});
renderer.domElement.addEventListener("pointerup",e=>{dragging=false;try{renderer.domElement.releasePointerCapture(e.pointerId)}catch(_){}});
renderer.domElement.addEventListener("pointercancel",()=>dragging=false);
renderer.domElement.addEventListener("wheel",e=>{e.preventDefault();spherical.radius+=e.deltaY*.075;spherical.radius=Math.max(100,Math.min(300,spherical.radius));updateCamera()},{passive:false});

// Animation
const clock=new THREE.Clock();
function animate(){
 requestAnimationFrame(animate);const t=clock.getElapsedTime();

 // Every torch flickers independently.
 for(let i=0;i<torchFlames.length;i++){
   const f=torchFlames[i];
   const w=Math.sin(t*9+f.phase);
   const w2=Math.sin(t*14+f.phase*1.7);

   f.flame.scale.x=1+w*.11+w2*.04;
   f.flame.scale.z=.92+w2*.08;
   f.flame.scale.y=1+w*.12;

   f.core.scale.x=.94+w2*.08;
   f.core.scale.z=.94+w*.05;

   f.light.intensity=8.5+
     (Math.sin(t*11+f.phase)+1)*1.5+
     Math.sin(t*17+f.phase)*.45;
 }

 const s=1+Math.sin(t*2.1)*.05;eyeGroup.scale.set(s,s,s);
 eyeRing.rotation.z=Math.sin(t*.4)*.08;
 eyeLight.intensity=70+Math.sin(t*2.6)*16;
 rings.forEach((r,i)=>{r.rotation.z=t*(.14+i*.055)*(i%2?-1:1);r.material.opacity=.55+Math.sin(t*2+i)*.18});
 agentOrbs.forEach(o=>{const d=o.userData;d.angle+=d.speed*12;o.position.x=Math.sin(d.angle)*d.radius;o.position.z=Math.cos(d.angle)*d.radius;o.position.y=d.height+Math.sin(t*1.8+d.phase)*1.8});
 for(let i=0;i<animatedWindows.length;i+=9){const w=animatedWindows[i];w.material.emissiveIntensity=2+(Math.sin(t*2+w.userData.phase)+1)*1.5}
 cityLight.intensity=38+Math.sin(t*1.4)*6;
 cathedralLight.intensity=105+Math.sin(t*7.5)*18+Math.sin(t*13.2)*7;
 cathedralRoofLight.intensity=80+Math.sin(t*4.3)*12;
 lavaLight.intensity=44+Math.sin(t*2.2)*9;
 updateAgentLabels();
  lavaRings.forEach((r,i)=>{r.material.emissiveIntensity=6.2+Math.sin(performance.now()*.0022+i)*2.0;r.rotation.z+=i%3===0?.0008:0});
   lavaGlow.forEach((r,i)=>{r.material.emissiveIntensity=8.5+Math.sin(performance.now()*.003+i*1.7)*3.0});
renderer.render(scene,camera);
}
animate();

window.addEventListener("resize",()=>{
 const w=root.clientWidth,h=root.clientHeight;camera.aspect=w/h;camera.updateProjectionMatrix();renderer.setSize(w,h);
});
</script>
</body>
</html>
"""


city_html = city_html.replace("__CITY_DATA__", city_json)


# ============================================================
# STREAMLIT CSS
# ============================================================

st.markdown(
    """
    <style>

    .stApp {
        background: #050403;
        color: #cfc6bb;
    }

    .main .block-container {
        padding-top: 0.8rem;
        max-width: 1600px;
    }

    header[data-testid="stHeader"] {
        background: transparent;
    }

    .city-title {
        text-align: center;
        font-size: 2rem;
        font-weight: 800;
        letter-spacing: 0.28em;
        color: #cfc6bb;
        margin-bottom: 0;
    }

    .city-subtitle {
        text-align: center;
        color: #675c54;
        font-size: 0.65rem;
        letter-spacing: 0.2em;
        text-transform: uppercase;
        margin-bottom: 0.7rem;
    }

    .info-card {
        background: #0d0b0a;
        border: 1px solid #30221b;
        border-radius: 5px;
        padding: 0.7rem 0.9rem;
        min-height: 75px;
    }

    .info-label {
        color: #62584f;
        font-size: 0.62rem;
        letter-spacing: 0.13em;
        text-transform: uppercase;
    }

    .info-value {
        color: #cfc6bb;
        font-size: 1.05rem;
        font-weight: 750;
        margin-top: 0.25rem;
    }

    .info-detail {
        color: #766b62;
        font-size: 0.7rem;
        margin-top: 0.15rem;
    }

    .decision {
        text-align: center;
        border: 1px solid #493025;
        background: #100d0b;
        padding: 0.75rem;
        border-radius: 5px;
        color: #bba68e;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        font-weight: 700;
    }

    </style>
    """,
    unsafe_allow_html=True,
)


# ============================================================
# HEADER
# ============================================================

st.markdown(
    '<div class="city-title">THE CATHEDRAL</div>',
    unsafe_allow_html=True,
)

st.markdown(
    '<div class="city-subtitle">AI TRADING CITY · MORDOR V4 · LIVE SIMULATION</div>',
    unsafe_allow_html=True,
)


# ============================================================
# 3D CITY
# ============================================================

components.html(
    city_html,
    height=780,
    scrolling=False,
)


# ============================================================
# HISTORICAL MEMORY CONTROL
# ============================================================
st.markdown("### 🧠 HISTORICAL MEMORY · VERIFIED TRADE DATABASE")

memory_col1, memory_col2, memory_col3, memory_col4 = st.columns([2.5, 1, 1, 1])
with memory_col1:
    uploaded_history = st.file_uploader(
        "LOAD HISTORICAL TRADES",
        type=["csv"],
        help="Add record_status=VERIFIED only when the trade/outcome is genuinely verified. Study cases remain non-statistical.",
        key="historical_trade_uploader",
    )
    if uploaded_history is not None:
        upload_signature = f"{uploaded_history.name}:{len(uploaded_history.getvalue())}"
        if st.session_state.get("history_upload_signature") != upload_signature:
            try:
                count = save_uploaded_history(uploaded_history)
                st.session_state["history_upload_signature"] = upload_signature
                st.success(f"Historical memory loaded: {count} records. Reloading Council memory…")
                st.rerun()
            except Exception as exc:
                st.error(f"Could not load historical CSV: {exc}")

with memory_col2:
    st.metric("TOTAL", len(historical_trades))
with memory_col3:
    st.metric("VERIFIED", len(verified_records))
with memory_col4:
    st.metric("STUDY", len(study_records))

stat1, stat2, stat3, stat4, stat5 = st.columns(5)
with stat1:
    st.metric("VERIFIED WINS", verified_wins)
with stat2:
    st.metric("VERIFIED LOSSES", verified_losses)
with stat3:
    st.metric("VERIFIED WIN RATE", f"{verified_win_rate}%" if verified_win_rate is not None else "—")
with stat4:
    st.metric("VERIFIED AVG R", f"{verified_avg_r}R" if verified_avg_r is not None else "—")
with stat5:
    st.metric("SIMILAR SETUPS", match_sample)

if memory_matches:
    with st.expander("OPEN HISTORICAL MATCHES"):
        display_rows = []
        for row in memory_matches[:15]:
            display_rows.append({
                "Date": row.get("date", ""),
                "Evidence": evidence_label(row),
                "Direction": row.get("direction", ""),
                "Outcome": row.get("outcome", ""),
                "R": row.get("r", ""),
                "Similarity": f"{row.get('similarity', 0)}%",
                "Setup": row.get("setup_type", ""),
            })
        st.dataframe(display_rows, use_container_width=True, hide_index=True)
else:
    st.info("No historical records are similar enough to the current setup yet.")

if verified_matches:
    st.success(
        f"Verified evidence for this setup: {verified_matches} comparable records · "
        f"{match_win_rate}% win rate · "
        f"average {avg_match_r}R."
    )
elif match_sample:
    st.warning(
        f"{match_sample} similar historical records found, but none are explicitly marked VERIFIED. "
        "No historical win rate is being calculated from them."
    )
else:
    st.info(
        "Historical memory is online but has no comparable records. "
        "The Journal will not manufacture historical statistics."
    )


with st.expander("HISTORICAL CSV FORMAT"):
    st.code(
        "date,direction,outcome,r,setup_type,htf_bias,zone_type,liquidity_sweep,displacement,fvg,fvg_retest,record_status,source\n"
        "2026-01-15,LONG,WIN,3.0,LIQUIDITY_SWEEP,BULLISH,DEMAND,BULLISH_SWEEP,VERY_STRONG,BULLISH_FVG,NONE,VERIFIED,TradingView trade export",
        language="csv",
    )


# ============================================================
# LIVE SYSTEM STRIP
# ============================================================

st.markdown("<br>", unsafe_allow_html=True)

c1, c2, c3, c4, c5 = st.columns(5)

with c1:
    st.markdown(
        f"""
        <div class="info-card">
            <div class="info-label">Market</div>
            <div class="info-value">{snapshot.get("market")}</div>
            <div class="info-detail">Current price {current_price}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

with c2:
    st.markdown(
        f"""
        <div class="info-card">
            <div class="info-label">4H Tower</div>
            <div class="info-value">{four_hour.get("bias")}</div>
            <div class="info-detail">{four_hour.get("confidence")}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

with c3:
    st.markdown(
        f"""
        <div class="info-card">
            <div class="info-label">1H Tower</div>
            <div class="info-value">{one_hour.get("bias")}</div>
            <div class="info-detail">{one_hour.get("confidence")}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

with c4:
    st.markdown(
        f"""
        <div class="info-card">
            <div class="info-label">5M Tower</div>
            <div class="info-value">{five_minute.get("bias")}</div>
            <div class="info-detail">{five_minute.get("confidence")}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

with c5:
    st.markdown(
        f"""
        <div class="info-card">
            <div class="info-label">War Council</div>
            <div class="info-value">{action}</div>
            <div class="info-detail">{setup_type or "NO SETUP"}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ============================================================
# EVIDENCE
# ============================================================

with st.expander("OPEN THE WAR COUNCIL DATA"):

    st.json(setup)


st.caption(
    "MORDOR V3 · living 3D command centre · historical memory enabled · simulation only · "
    "the machines observe, the rules decide."
)
