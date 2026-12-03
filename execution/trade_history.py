"""
TRADE HISTORY LEARNING — import + analysis for the AI Trading City.

Andy, 2026-12-03: the city should learn from trade histories (his own
manual trades, and histories shared by other traders) the same way it
learned from his manual +3.12R trade — recorded learning only.

Hard rules, all by Andy's call:
- Nothing learned here changes a live trading rule or gate. No learned
  pattern becomes a hard block or veto. The War Council never reads
  this module for a vote; the dashboard only DISPLAYS the learning.
- Demo (paper) trades are the city's own history and are NEVER mixed
  into learned-history stats. They live in data/demo_trades*.csv and
  this module never opens them.
- Rows with no recorded outcome are kept as SETUP-ONLY cases: they
  teach setup patterns (what the trade looked like) but are excluded
  from every win-rate / average-R number. Sample sizes are shown next
  to every stat so a 1-trade "100% win rate" is never overstated.
- Bad rows are reported, never silently dropped and never guessed.

Standard import format (see data/trade_history_template.csv):
    date,symbol,direction,entry,stop,target,target_level,r,outcome,
    session,setup_tags,source,trader,notes

Drop standard-format files in data/trade_histories/*.csv. The module
also reads the repo's existing history files (data/manual_trades.csv
and data/trade_study_cases.csv) so the seeded learning is real on day
one. data/historical_trades.csv is NOT loaded here: it is the same
17 study cases in the Trade Journal's legacy format, and loading both
would double-count them.

Stdlib only. No network, no orders, no broker access.
"""

import csv
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

# ----------------------------------------------------------------
# Standard format
# ----------------------------------------------------------------

TEMPLATE_COLUMNS = [
    "date",
    "symbol",
    "direction",
    "entry",
    "stop",
    "target",
    "target_level",
    "r",
    "outcome",
    "session",
    "setup_tags",
    "source",
    "trader",
    "notes",
]

# Symbols that belong to the same tower, so the dashboard can filter
# learning per tower without pretending US100 and NAS100 are different
# instruments.
SYMBOL_FAMILIES = {
    "US100": {"US100", "NAS100", "NAS100_USD", "NQ", "NQ1!", "US NAS 100"},
    "XAUUSD": {"XAUUSD", "XAU_USD", "XAU", "GOLD"},
}

DIRECTION_MAP = {
    "LONG": "LONG",
    "BUY": "LONG",
    "BULLISH": "LONG",
    "LONG/BIAS BULLISH": "LONG",
    "SHORT": "SHORT",
    "SELL": "SHORT",
    "BEARISH": "SHORT",
}

OUTCOME_MAP = {
    "WIN": "WIN",
    "WON": "WIN",
    "PROFIT": "WIN",
    "PROFITABLE": "WIN",
    "LOSS": "LOSS",
    "LOST": "LOSS",
    "LOSING": "LOSS",
    "BE": "BE",
    "BREAKEVEN": "BE",
    "BREAK_EVEN": "BE",
    "BREAK-EVEN": "BE",
    "SCRATCH": "BE",
}

SESSION_MAP = {
    "ASIA": "ASIA",
    "ASIAN": "ASIA",
    "LONDON": "LNDN",
    "LNDN": "LNDN",
    "NYAM": "NYAM",
    "NEW YORK AM": "NYAM",
    "NY AM": "NYAM",
    "NEW YORK MORNING": "NYAM",
    "NYPM": "NYPM",
    "NEW YORK PM": "NYPM",
    "NY PM": "NYPM",
    "NEW YORK AFTERNOON": "NYPM",
    "NEW YORK": None,  # ambiguous AM/PM — left blank, not guessed
    "NY": None,
}

# Phrases found in setup descriptions, mapped to canonical tags.
# Anything not in this map is kept as-is (lowercased, snake_cased) and
# listed in the load report so new tags stay visible.
TAG_PHRASES = [
    ("liquidity sweep", "liquidity_sweep"),
    ("sweep", "liquidity_sweep"),
    ("double top", "double_top"),
    ("double bottom", "double_bottom"),
    ("order block", "order_block"),
    ("opening range", "opening_range"),
    ("killzone", "killzone"),
    ("kill zone", "killzone"),
    ("fibonacci", "fibonacci"),
    ("fib ", "fibonacci"),
    ("fvg retest", "fvg_retest"),
    ("ifvg", "fvg"),
    ("fvg", "fvg"),
    ("displacement", "displacement"),
    ("manipulation", "manipulation"),
    ("accumulation", "accumulation"),
    ("distribution", "distribution"),
    ("structure", "structure"),
    ("retest", "retest"),
    ("range low", "range"),
    ("range high", "range"),
    ("range", "range"),
    ("zone", "zone"),
    ("session high", "session_high"),
    ("session low", "session_low"),
    ("asia high", "asia_high"),
    ("asia low", "asia_low"),
    ("london high", "london_high"),
    ("london low", "london_low"),
]

MIN_DECIDED_FOR_WIN_RATE = 5  # fewer decided trades: show n, never a rate


# ----------------------------------------------------------------
# Normalisation helpers
# ----------------------------------------------------------------

def _clean(value):
    return str(value or "").strip()


def _upper(value):
    return _clean(value).upper()


def normalise_symbol(value):
    sym = _upper(value).replace("/", "").replace(" ", "")
    if not sym:
        return None
    for family, members in SYMBOL_FAMILIES.items():
        if sym in {m.replace("/", "").replace(" ", "") for m in members}:
            return family
    return sym


def normalise_direction(value):
    raw = _upper(value)
    if not raw or raw in {"UNKNOWN", "N/A", "-", "LONG/SHORT UNKNOWN"}:
        return None
    if raw in DIRECTION_MAP:
        return DIRECTION_MAP[raw]
    if raw.startswith("LONG"):
        return "LONG"
    if raw.startswith("SHORT"):
        return "SHORT"
    return None  # unparseable direction: setup-only, not guessed


def normalise_outcome(value):
    raw = _upper(value).replace(" ", "_")
    if not raw:
        return None
    if raw in OUTCOME_MAP:
        return OUTCOME_MAP[raw]
    if "NOT SHOWN" in raw or "NOT ESTABLISHED" in raw or "OUTCOME" in raw:
        return None
    return None


def normalise_session(value):
    raw = _upper(value)
    if not raw:
        return None
    if raw in SESSION_MAP:
        return SESSION_MAP[raw]
    return None


def normalise_date(value):
    raw = _clean(value)
    if not raw or raw.lower() == "unknown":
        return "unknown"
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return "unknown"


def _to_float(value, field, errors, where):
    raw = _clean(value)
    if not raw:
        return None
    try:
        return float(raw.replace(",", ""))
    except ValueError:
        errors.append(f"{where}: {field} '{raw}' is not a number — kept as blank")
        return None


def extract_tags(text):
    """Tag phrases found in a free-text setup description."""
    low = _clean(text).lower()
    tags = []
    for phrase, tag in TAG_PHRASES:
        if phrase in low and tag not in tags:
            tags.append(tag)
    # A specific tag already covers the generic one ("opening range"
    # covers "range", "fvg retest" covers "retest") — drop the generic
    # duplicate so pattern counts are not inflated.
    if "opening_range" in tags and "range" in tags:
        tags.remove("range")
    if "fvg_retest" in tags and "retest" in tags:
        tags.remove("retest")
    return tags


def parse_setup_tags(value):
    """Split a setup_tags cell (semicolon/comma separated) into tags."""
    raw = _clean(value)
    if not raw:
        return []
    parts = re.split(r"[;,]", raw)
    tags = []
    for part in parts:
        tag = re.sub(r"[^a-z0-9]+", "_", part.strip().lower()).strip("_")
        if tag and tag not in tags:
            tags.append(tag)
    return tags


# ----------------------------------------------------------------
# Row validation — bad rows are reported, never silently dropped
# ----------------------------------------------------------------

def validate_row(raw, where):
    """Normalise one standard-format row. Returns (record, errors).

    A row with no usable symbol is dropped (error recorded). Every
    other problem keeps the row and records a warning — the row still
    teaches its setup, it just does not feed outcome math it cannot
    support.
    """
    errors = []
    symbol = normalise_symbol(raw.get("symbol", ""))
    if not symbol:
        errors.append(f"{where}: no usable symbol — row dropped")
        return None, errors
    direction = normalise_direction(raw.get("direction", ""))
    if _clean(raw.get("direction", "")) and direction is None:
        errors.append(
            f"{where}: direction '{raw.get('direction')}' not recognised — "
            "kept as setup-only, direction unknown"
        )
    record = {
        "date": normalise_date(raw.get("date", "")),
        "symbol": symbol,
        "symbol_family": symbol,
        "direction": direction,
        "entry": _to_float(raw.get("entry", ""), "entry", errors, where),
        "stop": _to_float(raw.get("stop", ""), "stop", errors, where),
        "target": _to_float(raw.get("target", ""), "target", errors, where),
        "target_level": _clean(raw.get("target_level", "")),
        "r": _to_float(raw.get("r", ""), "r", errors, where),
        "outcome": normalise_outcome(raw.get("outcome", "")),
        "session": normalise_session(raw.get("session", "")),
        "setup_tags": parse_setup_tags(raw.get("setup_tags", "")),
        "source": _clean(raw.get("source", "")),
        "trader": _clean(raw.get("trader", "")) or "unknown",
        "notes": _clean(raw.get("notes", "")),
        "kind": "verified" if normalise_outcome(raw.get("outcome", "")) else "study",
    }
    if _clean(raw.get("notes", "")):
        for tag in extract_tags(raw.get("notes", "")):
            if tag not in record["setup_tags"]:
                record["setup_tags"].append(tag)
    if not record["setup_tags"] and _clean(raw.get("setup_tags", "")):
        errors.append(
            f"{where}: setup_tags '{raw.get('setup_tags')}' produced no tags — kept as-is"
        )
    return record, errors


# ----------------------------------------------------------------
# Loaders for each source file
# ----------------------------------------------------------------

def _read_csv(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_standard_file(path):
    """Load one standard-format history CSV. Returns (records, errors)."""
    path = Path(path)
    records, errors = [], []
    if not path.exists():
        return records, [f"{path.name}: file not found"]
    try:
        rows = _read_csv(path)
    except Exception as exc:
        return records, [f"{path.name}: could not read file ({exc})"]
    for i, row in enumerate(rows, start=2):
        record, row_errors = validate_row(row, f"{path.name} row {i}")
        errors.extend(row_errors)
        if record is not None:
            record["file"] = path.name
            records.append(record)
    return records, errors


def load_manual_trades(path):
    """Map data/manual_trades.csv (Andy's manual trades) to standard rows."""
    path = Path(path)
    records, errors = [], []
    if not path.exists():
        return records, []
    try:
        rows = _read_csv(path)
    except Exception as exc:
        return records, [f"{path.name}: could not read file ({exc})"]
    for i, row in enumerate(rows, start=2):
        where = f"{path.name} row {i}"
        symbol = normalise_symbol(row.get("instrument", ""))
        if not symbol:
            errors.append(f"{where}: no usable instrument — row dropped")
            continue
        notes = _clean(row.get("setup_notes", ""))
        target_level = ""
        for level in ("London High", "London Low", "Asia High", "Asia Low",
                      "PDH", "PDL", "PWH", "PWL", "POC"):
            if level.lower() in notes.lower():
                target_level = level
                break
        tags = extract_tags(notes)
        if "liquidity sweep" in notes.lower() and "liquidity_sweep" not in tags:
            tags.append("liquidity_sweep")
        records.append({
            "date": normalise_date(row.get("date", "")),
            "symbol": symbol,
            "symbol_family": symbol,
            "direction": normalise_direction(row.get("direction", "")),
            "entry": _to_float(row.get("entry", ""), "entry", errors, where),
            "stop": _to_float(row.get("stop", ""), "stop", errors, where),
            "target": _to_float(row.get("target", ""), "target", errors, where),
            "target_level": target_level,
            "r": _to_float(row.get("R", ""), "r", errors, where),
            "outcome": normalise_outcome(row.get("outcome", "")),
            "session": normalise_session(row.get("session", "")),
            "setup_tags": tags,
            "source": _clean(row.get("source", "")),
            "trader": "Andy",
            "notes": notes,
            "kind": "verified" if normalise_outcome(row.get("outcome", "")) else "study",
            "file": path.name,
        })
    return records, errors


def load_study_cases(path):
    """Map data/trade_study_cases.csv (the 17 screenshot study cases)."""
    path = Path(path)
    records, errors = [], []
    if not path.exists():
        return records, []
    try:
        rows = _read_csv(path)
    except Exception as exc:
        return records, [f"{path.name}: could not read file ({exc})"]
    for i, row in enumerate(rows, start=2):
        where = f"{path.name} row {i}"
        symbol = normalise_symbol(row.get("instrument", ""))
        if not symbol:
            errors.append(f"{where}: no usable instrument — row dropped")
            continue
        setup_family = _clean(row.get("setup_family", ""))
        evidence = _clean(row.get("evidence", ""))
        tags = extract_tags(setup_family + " " + evidence)
        records.append({
            "date": normalise_date(row.get("date", "")),
            "symbol": symbol,
            "symbol_family": symbol,
            "direction": normalise_direction(row.get("direction", "")),
            "entry": None,
            "stop": None,
            "target": None,
            "target_level": "",
            "r": None,
            "outcome": None,  # every case: outcome not shown/recorded
            "session": None,
            "setup_tags": tags,
            "source": f"Study case {row.get('case_id', '')} — screenshot archive",
            "trader": "unknown",
            "notes": f"{setup_family}. {evidence}".strip(),
            "kind": "study",
            "file": path.name,
        })
    return records, errors


def load_all_histories(repo_root):
    """Load every learning source. Demo logs are never opened here.

    Returns a dict with records, per-file counts, errors and gaps.
    data/historical_trades.csv is deliberately NOT loaded: it is the
    same 17 study cases in the Trade Journal's legacy format, and
    loading both would double-count them.
    """
    root = Path(repo_root)
    records, errors = [], []
    sources = {}
    seen = set()

    def _add(new_records, label):
        added = 0
        for rec in new_records:
            key = (rec["date"], rec["symbol"], rec["direction"],
                   rec["entry"], rec["target"])
            if rec["entry"] is not None and key in seen:
                errors.append(f"{label}: duplicate of an earlier trade — skipped")
                continue
            seen.add(key)
            records.append(rec)
            added += 1
        sources[label] = added

    manual, errs = load_manual_trades(root / "data" / "manual_trades.csv")
    errors.extend(errs)
    _add(manual, "manual_trades.csv")

    study, errs = load_study_cases(root / "data" / "trade_study_cases.csv")
    errors.extend(errs)
    _add(study, "trade_study_cases.csv")

    histories_dir = root / "data" / "trade_histories"
    if histories_dir.is_dir():
        for path in sorted(histories_dir.glob("*.csv")):
            rows, errs = load_standard_file(path)
            errors.extend(errs)
            _add(rows, path.name)

    return {
        "records": records,
        "sources": sources,
        "errors": errors,
        "gaps": _gaps(records),
    }


def _gaps(records):
    gaps = []
    study = [r for r in records if r["kind"] == "study"]
    decided = [r for r in records if r["outcome"]]
    if study:
        gaps.append(
            f"{len(study)} of {len(records)} records have no recorded outcome "
            "— setup patterns only, excluded from win-rate and average-R math."
        )
    if len(decided) < MIN_DECIDED_FOR_WIN_RATE:
        gaps.append(
            f"Only {len(decided)} decided trade(s) in the whole library — "
            f"win rates need at least {MIN_DECIDED_FOR_WIN_RATE} decided trades "
            "before they mean anything."
        )
    if not any(r["symbol_family"] == "XAUUSD" and r["outcome"] for r in records):
        gaps.append("No decided gold (XAUUSD) trade yet — gold learning is setup-only.")
    return gaps


# ----------------------------------------------------------------
# Analysis — every stat carries its sample size
# ----------------------------------------------------------------

def _stat_block(rows):
    """Win rate + avg R for a set of rows. Never hides the sample size."""
    decided = [r for r in rows if r["outcome"]]
    wins = sum(1 for r in decided if r["outcome"] == "WIN")
    losses = sum(1 for r in decided if r["outcome"] == "LOSS")
    be = sum(1 for r in decided if r["outcome"] == "BE")
    r_values = [r["r"] for r in rows if r["r"] is not None]
    n_decided = len(decided)
    return {
        "n": len(rows),
        "decided": n_decided,
        "wins": wins,
        "losses": losses,
        "breakeven": be,
        # Win rate is only meaningful with enough decided trades.
        "win_rate": round(wins / n_decided * 100, 1) if n_decided >= MIN_DECIDED_FOR_WIN_RATE else None,
        "win_rate_note": (
            f"n={n_decided} decided"
            if n_decided < MIN_DECIDED_FOR_WIN_RATE
            else f"n={n_decided} decided"
        ),
        "avg_r": round(sum(r_values) / len(r_values), 2) if r_values else None,
        "avg_r_n": len(r_values),
        "total_r": round(sum(r_values), 2) if r_values else None,
    }


def analyze_histories(records):
    """Learn from all history records combined."""
    overall = _stat_block(records)
    by_setup, by_session, by_symbol, by_direction = {}, {}, {}, {}
    for rec in records:
        for tag in rec["setup_tags"]:
            by_setup.setdefault(tag, []).append(rec)
        if rec["session"]:
            by_session.setdefault(rec["session"], []).append(rec)
        by_symbol.setdefault(rec["symbol_family"], []).append(rec)
        if rec["direction"]:
            by_direction.setdefault(rec["direction"], []).append(rec)
    target_levels = Counter(
        r["target_level"] for r in records if r["target_level"]
    )
    tag_frequency = Counter(
        tag for r in records for tag in r["setup_tags"]
    )
    return {
        "overall": overall,
        "by_setup_tag": {k: _stat_block(v) for k, v in sorted(by_setup.items())},
        "by_session": {k: _stat_block(v) for k, v in sorted(by_session.items())},
        "by_symbol": {k: _stat_block(v) for k, v in sorted(by_symbol.items())},
        "by_direction": {k: _stat_block(v) for k, v in sorted(by_direction.items())},
        "target_levels": [
            {"level": level, "n": n}
            for level, n in target_levels.most_common()
        ],
        "setup_tag_frequency": [
            {"tag": tag, "n": n} for tag, n in tag_frequency.most_common()
        ],
        "min_decided_for_win_rate": MIN_DECIDED_FOR_WIN_RATE,
        "note": (
            "Learning only. No stat here changes a trading rule or gate. "
            "Setup-only cases (no outcome) count towards pattern frequency "
            "but never towards win rate or average R."
        ),
    }


def write_learned_patterns(stats, data, path):
    payload = {
        "generated_at_brisbane": datetime.now(timezone.utc).astimezone().isoformat(),
        "sources": data["sources"],
        "total_records": len(data["records"]),
        "errors": data["errors"],
        "gaps": data["gaps"],
        "learning": stats,
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    return path


def render_summary(data, stats):
    """Short human-readable summary for logs and the agent note."""
    lines = [
        "TRADE HISTORY LEARNING",
        f"Records: {len(data['records'])}  "
        f"({', '.join(f'{k}: {v}' for k, v in data['sources'].items())})",
        f"Decided (outcome recorded): {stats['overall']['decided']}  "
        f"· Wins {stats['overall']['wins']} · Losses {stats['overall']['losses']} "
        f"· BE {stats['overall']['breakeven']}",
        f"Win rate: {stats['overall']['win_rate']}%"
        if stats["overall"]["win_rate"] is not None
        else "Win rate: — (too few decided trades)",
        f"Avg R: {stats['overall']['avg_r']}R (n={stats['overall']['avg_r_n']})"
        if stats["overall"]["avg_r"] is not None
        else "Avg R: — (no R recorded)",
        "",
        "Top setup patterns (frequency, all records incl. setup-only):",
    ]
    for item in stats["setup_tag_frequency"][:10]:
        tag_stats = stats["by_setup_tag"][item["tag"]]
        wr = (f"{tag_stats['win_rate']}%" if tag_stats["win_rate"] is not None
              else "no rate")
        lines.append(
            f"  - {item['tag']}: {item['n']} trades · "
            f"{tag_stats['decided']} decided · win rate {wr} · "
            f"avg R {tag_stats['avg_r']}"
        )
    if data["gaps"]:
        lines.append("")
        lines.append("Gaps:")
        for gap in data["gaps"]:
            lines.append(f"  - {gap}")
    if data["errors"]:
        lines.append("")
        lines.append("Import notes:")
        for err in data["errors"]:
            lines.append(f"  - {err}")
    return "\n".join(lines)


if __name__ == "__main__":
    import sys

    root = Path(__file__).resolve().parent.parent
    data = load_all_histories(root)
    stats = analyze_histories(data["records"])
    write_learned_patterns(stats, data, root / "data" / "learned_patterns.json")
    print(render_summary(data, stats))
    if data["errors"]:
        print(f"\n{len(data['errors'])} import note(s) — see above.", file=sys.stderr)
