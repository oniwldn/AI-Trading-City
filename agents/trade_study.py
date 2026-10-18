"""
AI Trading City — Trade Study Agent V2

Historical setup fingerprinting and comparison layer.

This agent studies historical CASE FEATURES only. It does not invent
historical outcomes, does not vote in the War Council, and does not alter
the deterministic strategy or risk engine.
"""

import csv
from pathlib import Path

DEFAULT_CASES_PATH = Path(__file__).resolve().parent.parent / "data" / "trade_study_cases.csv"

FEATURE_WEIGHTS = {
    "direction": 18,
    "fvg": 18,
    "fvg_retest": 14,
    "liquidity": 14,
    "session": 12,
    "zone": 10,
    "displacement": 8,
    "structure": 6,
}

FEATURE_LABELS = {
    "direction": "DIRECTION",
    "fvg": "FVG",
    "fvg_retest": "FVG RETEST",
    "liquidity": "LIQUIDITY",
    "session": "SESSION / OPENING RANGE",
    "zone": "ZONE / ORDER BLOCK",
    "displacement": "DISPLACEMENT",
    "structure": "STRUCTURE",
}


def _norm(value):
    return str(value or "").strip().upper()


def _bool_text(value):
    return _norm(value) in {"TRUE", "YES", "Y", "1", "CONFIRMED"}


def _direction(value):
    text = _norm(value)
    if "SHORT" in text or "BEAR" in text:
        return "SHORT"
    if "LONG" in text or "BULL" in text:
        return "LONG"
    return "UNKNOWN"


def _has(text, *terms):
    text = _norm(text)
    return any(term in text for term in terms)


def _historical_features(record):
    blob = f"{record.get('setup_family', '')} {record.get('evidence', '')}"
    return {
        "direction": _direction(record.get("direction")),
        "fvg": _has(blob, "FVG", "IFVG"),
        "fvg_retest": _has(blob, "RETEST"),
        "session": _has(
            blob,
            "ASIA",
            "LONDON",
            "NY",
            "NEW YORK",
            "OPENING RANGE",
            "KILLZONE",
            "SESSION",
        ),
        "liquidity": _has(
            blob,
            "ASIA HIGH",
            "ASIA LOW",
            "PREVIOUS HIGH",
            "PREVIOUS LOW",
            "RANGE EXTREME",
            "FAILED TO BREAK",
            "LIQUIDITY",
            "HIGH/LOW",
            "HIGH / LOW",
        ),
        "zone": _has(blob, "ORDER BLOCK", "ZONE", "RANGE LOW", "RANGE HIGH"),
        "displacement": _has(
            blob,
            "DISPLACEMENT",
            "STRONG CONTINUATION",
            "STRONG BULLISH",
            "STRONG BEARISH",
            "IMPULSE",
        ),
        "structure": _has(
            blob,
            "STRUCTURE",
            "BOS",
            "CHOCH",
            "DOUBLE TOP",
            "DOUBLE BOTTOM",
            "FAILED TO BREAK",
        ),
    }


def _current_features(current):
    fvg = current.get("fvg") or {}
    retest = current.get("fvg_retest")
    liquidity = current.get("liquidity") or {}
    zone = current.get("active_zone") or {}
    displacement = current.get("displacement") or {}
    setup_type = _norm(current.get("setup_type"))
    session = current.get("session_context")
    session_known = session not in (None, "", "UNKNOWN")

    return {
        "instrument": _norm(current.get("instrument")),
        "direction": _direction(current.get("direction")),
        "fvg": bool(fvg.get("type")) or "FVG" in setup_type,
        "fvg_retest": bool(retest) if isinstance(retest, dict) else _bool_text(retest),
        "session": bool(session) if session_known else None,
        "liquidity": bool(liquidity.get("type")) or "SWEEP" in setup_type,
        "zone": bool(zone.get("type")),
        "displacement": bool(displacement.get("strength")),
        "structure": bool(current.get("four_hour_bias") or current.get("one_hour_bias")),
    }


def load_cases(path=DEFAULT_CASES_PATH):
    path = Path(path)
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _feature_matrix(current, historical):
    matrix = []
    matched = []
    current_only = []
    historical_only = []

    for feature, weight in FEATURE_WEIGHTS.items():
        current_value = current.get(feature)
        historical_value = historical.get(feature, False)
        label = FEATURE_LABELS[feature]

        # Unknown current evidence is deliberately not treated as a negative.
        if current_value is None:
            state = "UNKNOWN"
            match = False
        elif feature == "direction":
            match = current_value in {"LONG", "SHORT"} and current_value == historical_value
            state = "MATCH" if match else "DIFFERENT"
        else:
            match = bool(current_value) and bool(historical_value)
            if match:
                state = "MATCH"
            elif bool(current_value) and not bool(historical_value):
                state = "CURRENT_ONLY"
            elif bool(historical_value) and not bool(current_value):
                state = "HISTORICAL_ONLY"
            else:
                state = "ABSENT_BOTH"

        matrix.append({
            "feature": feature,
            "label": label,
            "weight": weight,
            "current": current_value,
            "historical": historical_value,
            "state": state,
            "match": match,
        })

        if state == "MATCH":
            matched.append(label)
        elif state == "CURRENT_ONLY":
            current_only.append(label)
        elif state == "HISTORICAL_ONLY":
            historical_only.append(label)

    return matrix, matched, current_only, historical_only


def _score_case(current, record):
    historical = _historical_features(record)
    matrix, matched, current_only, historical_only = _feature_matrix(current, historical)

    total_weight = 0
    matched_weight = 0
    for row in matrix:
        if row["current"] is None:
            continue
        total_weight += row["weight"]
        if row["match"]:
            matched_weight += row["weight"]

    instrument = _norm(record.get("instrument"))
    current_instrument = _norm(current.get("instrument"))
    same_instrument = bool(current_instrument and instrument == current_instrument)

    similarity = round((matched_weight / total_weight) * 100) if total_weight else 0

    setup_family = _norm(record.get("setup_family"))
    setup_type = _norm(current.get("setup_type"))
    family_match = False
    if setup_type and setup_type != "NONE":
        if "FVG" in setup_type and "FVG" in setup_family:
            family_match = True
        elif "LIQUIDITY" in setup_type and ("LIQUIDITY" in setup_family or "ASIA HIGH" in setup_family):
            family_match = True
        elif "DISPLACEMENT" in setup_type and "DISPLACEMENT" in setup_family:
            family_match = True
        elif "ZONE" in setup_type and ("ZONE" in setup_family or "ORDER BLOCK" in setup_family):
            family_match = True

    return {
        "case_id": record.get("case_id", ""),
        "date": record.get("date", ""),
        "instrument": instrument or "UNKNOWN",
        "direction": record.get("direction", "UNKNOWN"),
        "setup_family": record.get("setup_family", ""),
        "timeframe": record.get("timeframe", "UNKNOWN"),
        "confidence": record.get("confidence", "UNKNOWN"),
        "similarity": similarity,
        "same_instrument": same_instrument,
        "family_match": family_match,
        "matched_features": matched,
        "current_only_features": current_only,
        "historical_only_features": historical_only,
        "feature_matrix": matrix,
        "evidence": record.get("evidence", ""),
        "outcome_evidence": record.get("outcome_evidence", ""),
        "outcome_known": False,
    }


def analyze_trade_study(current, cases_path=DEFAULT_CASES_PATH, top_n=5):
    cases = load_cases(cases_path)
    current_features = _current_features(current)

    if not cases:
        return {
            "status": "OFFLINE",
            "records": 0,
            "current_features": current_features,
            "top_matches": [],
            "same_instrument_matches": [],
            "cross_instrument_matches": [],
            "similarity": 0,
            "evidence_scope": "NO DATA",
            "assessment": "No Trade Study case library is loaded.",
            "warning": "Historical outcomes are not available from the case library.",
        }

    scored = [_score_case(current_features, record) for record in cases]
    scored.sort(
        key=lambda item: (
            item["same_instrument"],
            item["similarity"],
            item["family_match"],
            item["confidence"] == "HIGH",
        ),
        reverse=True,
    )

    same = [item for item in scored if item["same_instrument"]]
    cross = [item for item in scored if not item["same_instrument"]]
    top_same = same[:top_n]
    top_cross = cross[:top_n]
    top = scored[:top_n]
    strongest = top_same[0] if top_same else top_cross[0] if top_cross else None

    if strongest:
        similarity = strongest["similarity"]
        scope = (
            f"{_norm(current.get('instrument'))}-SPECIFIC"
            if strongest["same_instrument"]
            else "CROSS-INSTRUMENT"
        )
        match_words = ", ".join(strongest["matched_features"]) or "no strongly matching feature"
        assessment = (
            f"Closest relevant historical pattern is {strongest['case_id']} at "
            f"{similarity}% similarity. Matching features: {match_words}."
        )
    else:
        similarity, scope, assessment = 0, "NO MATCH", "No comparable historical setup was found."

    return {
        "status": "ONLINE",
        "records": len(cases),
        "current_features": current_features,
        "top_matches": top,
        "same_instrument_matches": top_same,
        "cross_instrument_matches": top_cross,
        "similarity": similarity,
        "evidence_scope": scope,
        "assessment": assessment,
        "strongest_match": strongest,
        "warning": (
            "Historical outcome/R data is insufficient; this agent compares setup "
            "characteristics only and must not claim a win rate."
        ),
    }


__all__ = ["analyze_trade_study", "load_cases"]
