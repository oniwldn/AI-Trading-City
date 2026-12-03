"""
AI Trading City
Historical Pattern Engine V2.3.4
----------------------------------

HISTORICAL STUDY / REFERENCE ONLY

V2.3.4 focuses on selecting the correct historical
development checkpoint.

The engine distinguishes between:

    1. CURRENT DEVELOPMENT
    2. LATEST MEANINGFUL HISTORICAL CHECKPOINT
    3. HISTORICAL CONTINUATIONS FROM THAT CHECKPOINT
    4. COMPLETED HISTORICAL PATHWAYS

IMPORTANT:

The final/current stage is not automatically the most
useful checkpoint.

If the current market has already reached a later stage,
the engine should look back to the immediately preceding
meaningful stage and ask:

    "What historically happened next from here?"

Example:

    Current:
        Range → Liquidity → Displacement → FVG → Retest

    Meaningful checkpoint:
        Range → Liquidity → Displacement → FVG

    Historical continuations:
        FVG Retest
        Breakout
        Fibonacci Context

This remains STUDY ONLY.

It does NOT:
    - approve trades
    - issue War Council permission
    - execute orders
    - manage positions
    - override 4H / 1H / 15M alignment
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple
import csv
import math


# ============================================================
# CONFIG
# ============================================================

VERSION = "V2.3.4"

PROJECT_ROOT = Path(__file__).resolve().parents[1]

HISTORY_PATH = (
    PROJECT_ROOT
    / "data"
    / "historical_trades.csv"
)

MIN_REFERENCE_VALUE = 20.0

STAGE_ORDER = [
    "RANGE_CONTEXT",
    "LIQUIDITY_EVENT",
    "DISPLACEMENT",
    "IMBALANCE_FORMED",
    "RETEST",
    "BREAKOUT",
    "FIBONACCI_CONTEXT",
]

STAGE_LABELS = {
    "RANGE_CONTEXT": "Opening / Range Context",
    "LIQUIDITY_EVENT": "Liquidity Event",
    "DISPLACEMENT": "Displacement",
    "IMBALANCE_FORMED": "FVG Formation",
    "RETEST": "FVG Retest",
    "BREAKOUT": "Breakout",
    "FIBONACCI_CONTEXT": "Fibonacci Context",
}

UNKNOWN_VALUES = {
    "",
    "UNKNOWN",
    "N/A",
    "NA",
    "NONE",
    "NOT RECORDED",
    "NOT PROVIDED",
    "NULL",
    "NAN",
    "-",
}


# ============================================================
# BASIC HELPERS
# ============================================================

def normalise(value: Any) -> str:

    if value is None:
        return ""

    text = str(value).strip().upper()

    if text in UNKNOWN_VALUES:
        return ""

    return text


def is_known(value: Any) -> bool:
    return normalise(value) != ""


def safe_float(
    value: Any,
    default: float = 0.0,
) -> float:

    try:

        if value is None:
            return default

        result = float(value)

        if not math.isfinite(result):
            return default

        return result

    except (TypeError, ValueError):

        return default


def format_path(
    stages: List[str],
) -> str:

    if not stages:
        return "UNKNOWN"

    return " → ".join(
        STAGE_LABELS.get(
            stage,
            stage,
        )
        for stage in stages
    )


# ============================================================
# DEVELOPMENT STAGE DERIVATION
# ============================================================

def derive_development_stages(
    record: Dict[str, Any],
) -> List[str]:

    stages: List[str] = []

    setup_type = normalise(
        record.get("setup_type")
    )

    zone_type = normalise(
        record.get("zone_type")
    )

    liquidity = normalise(
        record.get("liquidity_sweep")
    )

    displacement = normalise(
        record.get("displacement")
    )

    fvg = normalise(
        record.get("fvg")
    )

    fvg_retest = normalise(
        record.get("fvg_retest")
    )

    # --------------------------------------------------------
    # RANGE
    # --------------------------------------------------------

    range_keywords = [
        "OPENING RANGE",
        "OPEN RANGE",
        " OR ",
        " OR",
        "OR ",
        "RANGE",
        "ACCUMULATION",
        "CONSOLIDATION",
    ]

    if (
        any(
            keyword in setup_type
            for keyword in range_keywords
        )
        or "RANGE" in zone_type
        or "OPENING" in zone_type
    ):
        stages.append(
            "RANGE_CONTEXT"
        )

    # --------------------------------------------------------
    # LIQUIDITY
    # --------------------------------------------------------

    if (
        is_known(liquidity)
        and liquidity != "NONE"
    ):
        stages.append(
            "LIQUIDITY_EVENT"
        )

    liquidity_keywords = [
        "LIQUIDITY",
        "MANIPULATION",
        "HIGH BREAK",
        "LOW BREAK",
        "SWEEP",
    ]

    if any(
        keyword in setup_type
        for keyword in liquidity_keywords
    ):

        if "LIQUIDITY_EVENT" not in stages:
            stages.append(
                "LIQUIDITY_EVENT"
            )

    # --------------------------------------------------------
    # DISPLACEMENT
    # --------------------------------------------------------

    if (
        is_known(displacement)
        and displacement != "NONE"
    ):
        stages.append(
            "DISPLACEMENT"
        )

    displacement_keywords = [
        "DISPLACEMENT",
        "IMPULSE",
        "EXPANSION",
    ]

    if any(
        keyword in setup_type
        for keyword in displacement_keywords
    ):

        if "DISPLACEMENT" not in stages:
            stages.append(
                "DISPLACEMENT"
            )

    # --------------------------------------------------------
    # FVG
    # --------------------------------------------------------

    fvg_present = False

    if is_known(fvg):

        if fvg != "NONE":
            fvg_present = True

    if any(
        keyword in setup_type
        for keyword in [
            "FVG",
            "IFVG",
            "IMBALANCE",
        ]
    ):
        fvg_present = True

    if fvg_present:
        stages.append(
            "IMBALANCE_FORMED"
        )

    # --------------------------------------------------------
    # RETEST
    # --------------------------------------------------------

    retest_present = False

    if is_known(fvg_retest):

        if fvg_retest in {
            "CONFIRMED",
            "YES",
            "TRUE",
            "PRESENT",
            "RETEST",
        }:
            retest_present = True

    if any(
        keyword in setup_type
        for keyword in [
            "FVG RETEST",
            "IFVG RETEST",
            "RETEST",
        ]
    ):
        retest_present = True

    if retest_present:
        stages.append(
            "RETEST"
        )

    # --------------------------------------------------------
    # BREAKOUT
    # --------------------------------------------------------

    if any(
        keyword in setup_type
        for keyword in [
            "BREAKOUT",
            "BREAK OUT",
        ]
    ):
        stages.append(
            "BREAKOUT"
        )

    # --------------------------------------------------------
    # FIBONACCI
    # --------------------------------------------------------

    if any(
        keyword in setup_type
        for keyword in [
            "FIB",
            "FIBONACCI",
        ]
    ):
        stages.append(
            "FIBONACCI_CONTEXT"
        )

    # --------------------------------------------------------
    # De-duplicate
    # --------------------------------------------------------

    result: List[str] = []

    for stage in stages:

        if stage not in result:
            result.append(stage)

    return result


# ============================================================
# DEVELOPMENT QUALITY
# ============================================================

@dataclass
class DevelopmentAnalysis:

    stages: List[str]

    quality: str

    depth: float

    continuity: float

    completion: float

    stage_count: int


def analyse_development(
    stages: List[str],
) -> DevelopmentAnalysis:

    count = len(stages)

    if count == 0:

        return DevelopmentAnalysis(
            stages=[],
            quality="UNKNOWN",
            depth=0.0,
            continuity=0.0,
            completion=0.0,
            stage_count=0,
        )

    if count == 1:
        quality = "SHALLOW"

    elif count == 2:
        quality = "PARTIAL"

    elif count == 3:
        quality = "DEVELOPED"

    else:
        quality = "DETAILED"

    depth = min(
        100.0,
        count / 4.0 * 100.0,
    )

    continuity = (
        0.0
        if count <= 1
        else 100.0
    )

    completion = min(
        100.0,
        count / 5.0 * 100.0,
    )

    return DevelopmentAnalysis(
        stages=stages,
        quality=quality,
        depth=round(depth, 1),
        continuity=round(continuity, 1),
        completion=round(completion, 1),
        stage_count=count,
    )


# ============================================================
# SUBSEQUENCE
# ============================================================

def longest_common_subsequence(
    current: List[str],
    historical: List[str],
) -> List[str]:

    if not current or not historical:
        return []

    matrix = [
        [0] * (len(historical) + 1)
        for _ in range(len(current) + 1)
    ]

    for i in range(
        1,
        len(current) + 1,
    ):

        for j in range(
            1,
            len(historical) + 1,
        ):

            if current[i - 1] == historical[j - 1]:

                matrix[i][j] = (
                    matrix[i - 1][j - 1]
                    + 1
                )

            else:

                matrix[i][j] = max(
                    matrix[i - 1][j],
                    matrix[i][j - 1],
                )

    result: List[str] = []

    i = len(current)
    j = len(historical)

    while i > 0 and j > 0:

        if current[i - 1] == historical[j - 1]:

            result.append(
                current[i - 1]
            )

            i -= 1
            j -= 1

        elif (
            matrix[i - 1][j]
            >= matrix[i][j - 1]
        ):

            i -= 1

        else:

            j -= 1

    result.reverse()

    return result


# ============================================================
# CONTEXT
# ============================================================

CONTEXT_FIELDS = [
    "direction",
    "setup_type",
    "htf_bias",
    "zone_type",
    "liquidity_sweep",
    "displacement",
    "fvg",
    "fvg_retest",
]

CONTEXT_WEIGHTS = {
    "direction": 25.0,
    "setup_type": 20.0,
    "htf_bias": 15.0,
    "zone_type": 10.0,
    "liquidity_sweep": 10.0,
    "displacement": 10.0,
    "fvg": 5.0,
    "fvg_retest": 5.0,
}


def context_relation(
    current: Dict[str, Any],
    historical: Dict[str, Any],
    field_name: str,
) -> str:

    current_value = normalise(
        current.get(field_name)
    )

    historical_value = normalise(
        historical.get(field_name)
    )

    if (
        not current_value
        or not historical_value
    ):
        return "UNKNOWN"

    if current_value == historical_value:
        return "MATCH"

    compatible_pairs = {

        "fvg": {
            ("PRESENT", "BULLISH"),
            ("PRESENT", "BEARISH"),
            ("BULLISH", "PRESENT"),
            ("BEARISH", "PRESENT"),
        },

        "fvg_retest": {
            ("CONFIRMED", "YES"),
            ("YES", "CONFIRMED"),
            ("PRESENT", "CONFIRMED"),
            ("CONFIRMED", "PRESENT"),
        },

        "setup_type": {
            ("FVG_RETEST", "FVG"),
            ("FVG", "FVG_RETEST"),
        },
    }

    if (
        current_value,
        historical_value,
    ) in compatible_pairs.get(
        field_name,
        set(),
    ):
        return "COMPATIBLE"

    return "DIFFERENCE"


def context_similarity(
    current: Dict[str, Any],
    historical: Dict[str, Any],
) -> float:

    available_weight = 0.0
    score = 0.0

    for field_name in CONTEXT_FIELDS:

        relation = context_relation(
            current,
            historical,
            field_name,
        )

        weight = CONTEXT_WEIGHTS[
            field_name
        ]

        if relation == "UNKNOWN":
            continue

        available_weight += weight

        if relation == "MATCH":
            score += weight

        elif relation == "COMPATIBLE":
            score += weight * 0.70

    if available_weight <= 0:
        return 0.0

    return round(
        score
        / available_weight
        * 100.0,
        1,
    )


def historical_detail(
    record: Dict[str, Any],
) -> float:

    known = 0

    for field_name in CONTEXT_FIELDS:

        if is_known(
            record.get(field_name)
        ):
            known += 1

    return round(
        known
        / len(CONTEXT_FIELDS)
        * 100.0,
        1,
    )


# ============================================================
# REFERENCE VALUE
# ============================================================

def quality_multiplier(
    quality: str,
) -> float:

    if quality == "SHALLOW":
        return 0.70

    if quality == "PARTIAL":
        return 0.85

    return 1.0


def calculate_reference_value(
    development_score: float,
    context_score: float,
    detail_score: float,
    development_quality: str,
) -> float:

    base = (
        development_score * 0.45
        + context_score * 0.25
        + detail_score * 0.30
    )

    base *= quality_multiplier(
        development_quality
    )

    return round(
        max(
            0.0,
            min(100.0, base),
        ),
        1,
    )


# ============================================================
# REFERENCE OBJECT
# ============================================================

@dataclass
class PatternReference:

    record: Dict[str, Any]

    historical_stages: List[str]

    quality: str

    sequence_similarity: float

    structural_similarity: float

    context_similarity: float

    historical_detail: float

    relevance: float

    shared_stages: List[str]


# ============================================================
# CSV
# ============================================================

def load_historical_trades(
    path: Path = HISTORY_PATH,
) -> List[Dict[str, Any]]:

    if not path.exists():
        return []

    records: List[Dict[str, Any]] = []

    with path.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as handle:

        reader = csv.DictReader(handle)

        for row in reader:

            record = dict(row)

            record["r_value"] = safe_float(
                record.get(
                    "r_value",
                    0.0,
                )
            )

            record["_stages"] = (
                derive_development_stages(
                    record
                )
            )

            records.append(record)

    return records


# ============================================================
# CURRENT MARKET STATE
# ============================================================

def get_current_market_state() -> Dict[str, Any]:

    return {

        "direction": "LONG",

        "setup_type": (
            "OPENING RANGE + "
            "LIQUIDITY + "
            "DISPLACEMENT + "
            "FVG RETEST"
        ),

        "htf_bias": "BULLISH",

        "zone_type": "SUPPORT",

        "liquidity_sweep": "BULLISH",

        "displacement": "STRONG",

        "fvg": "PRESENT",

        "fvg_retest": "CONFIRMED",

        "range_context": "PRESENT",
    }


def get_current_development(
    current_state: Dict[str, Any],
) -> List[str]:

    stages = derive_development_stages(
        current_state
    )

    if (
        normalise(
            current_state.get(
                "range_context"
            )
        ) == "PRESENT"
    ):

        if (
            "RANGE_CONTEXT"
            not in stages
        ):

            stages.insert(
                0,
                "RANGE_CONTEXT",
            )

    return stages


# ============================================================
# STANDARD REFERENCE ANALYSIS
# ============================================================

def sequence_similarity(
    current: List[str],
    historical: List[str],
) -> float:

    if not current or not historical:
        return 0.0

    shared = longest_common_subsequence(
        current,
        historical,
    )

    return round(
        len(shared)
        / max(
            len(current),
            len(historical),
        )
        * 100.0,
        1,
    )


def structural_similarity(
    current: List[str],
    historical: List[str],
) -> float:

    if not current or not historical:
        return 0.0

    shared = longest_common_subsequence(
        current,
        historical,
    )

    if not shared:
        return 0.0

    historical_coverage = (
        len(shared)
        / len(historical)
        * 100.0
    )

    current_coverage = (
        len(shared)
        / len(current)
        * 100.0
    )

    return round(
        historical_coverage * 0.60
        + current_coverage * 0.40,
        1,
    )


def analyse_patterns(
    current_state: Dict[str, Any],
    historical_records: List[Dict[str, Any]],
) -> List[PatternReference]:

    current_stages = (
        get_current_development(
            current_state
        )
    )

    references: List[
        PatternReference
    ] = []

    for record in historical_records:

        historical_stages = record.get(
            "_stages",
            [],
        )

        if not historical_stages:
            continue

        development = analyse_development(
            historical_stages
        )

        seq_score = sequence_similarity(
            current_stages,
            historical_stages,
        )

        structure_score = structural_similarity(
            current_stages,
            historical_stages,
        )

        context_score = context_similarity(
            current_state,
            record,
        )

        detail_score = historical_detail(
            record
        )

        shared = longest_common_subsequence(
            current_stages,
            historical_stages,
        )

        relevance = calculate_reference_value(
            development_score=(
                seq_score * 0.55
                + structure_score * 0.45
            ),
            context_score=context_score,
            detail_score=detail_score,
            development_quality=development.quality,
        )

        if relevance < MIN_REFERENCE_VALUE:
            continue

        references.append(
            PatternReference(
                record=record,
                historical_stages=historical_stages,
                quality=development.quality,
                sequence_similarity=seq_score,
                structural_similarity=structure_score,
                context_similarity=context_score,
                historical_detail=detail_score,
                relevance=relevance,
                shared_stages=shared,
            )
        )

    references.sort(
        key=lambda item: item.relevance,
        reverse=True,
    )

    return references


# ============================================================
# CHECKPOINT OBJECTS
# ============================================================

@dataclass
class CheckpointMatch:

    historical_path: List[str]

    matched_stages: List[str]

    next_stage: Optional[str]

    matched_count: int

    historical_stage_count: int

    progress: float

    quality: str

    relevance: float

    record: Dict[str, Any]


@dataclass
class ContinuationSummary:

    checkpoint: List[str]

    matches: List[CheckpointMatch]

    continuation_counts: Dict[str, int]

    continuation_scores: Dict[str, float]

    completed: List[CheckpointMatch]


# ============================================================
# CHECKPOINT CREATION
# ============================================================

def build_current_checkpoints(
    current_stages: List[str],
) -> List[List[str]]:

    return [
        current_stages[:index]
        for index in range(
            1,
            len(current_stages) + 1,
        )
    ]


# ============================================================
# HISTORICAL CHECKPOINT MATCH
# ============================================================

def match_checkpoint_to_history(
    checkpoint: List[str],
    historical_path: List[str],
) -> Tuple[
    List[str],
    Optional[str],
    bool,
]:

    if (
        not checkpoint
        or not historical_path
    ):
        return [], None, False

    matched: List[str] = []

    history_index = 0

    for current_stage in checkpoint:

        found = False

        while (
            history_index
            < len(historical_path)
        ):

            historical_stage = (
                historical_path[
                    history_index
                ]
            )

            if (
                historical_stage
                == current_stage
            ):

                matched.append(
                    current_stage
                )

                history_index += 1

                found = True

                break

            history_index += 1

        if not found:
            continue

    if not matched:
        return [], None, False

    final_matched = matched[-1]

    final_position = -1

    for index in range(
        len(historical_path) - 1,
        -1,
        -1,
    ):

        if (
            historical_path[index]
            == final_matched
        ):

            final_position = index
            break

    if final_position < 0:
        return matched, None, False

    next_stage: Optional[str] = None

    for index in range(
        final_position + 1,
        len(historical_path),
    ):

        candidate = historical_path[
            index
        ]

        if candidate in checkpoint:
            continue

        next_stage = candidate
        break

    completed = (
        next_stage is None
    )

    return (
        matched,
        next_stage,
        completed,
    )


# ============================================================
# CHECKPOINT SCORING
# ============================================================

def checkpoint_relevance(
    checkpoint: List[str],
    historical_path: List[str],
    matched: List[str],
    quality: str,
    context_score: float,
) -> float:

    if not matched:
        return 0.0

    current_coverage = (
        len(matched)
        / len(checkpoint)
        * 100.0
    )

    historical_coverage = (
        len(matched)
        / len(historical_path)
        * 100.0
    )

    development_score = (
        current_coverage * 0.60
        + historical_coverage * 0.40
    )

    development_score *= (
        quality_multiplier(
            quality
        )
    )

    relevance = (
        development_score * 0.75
        + context_score * 0.25
    )

    return round(
        max(
            0.0,
            min(100.0, relevance),
        ),
        1,
    )


def analyse_checkpoint(
    checkpoint: List[str],
    historical_records: List[Dict[str, Any]],
    current_state: Dict[str, Any],
) -> ContinuationSummary:

    matches: List[
        CheckpointMatch
    ] = []

    continuation_counts: Counter = (
        Counter()
    )

    continuation_scores: Dict[
        str,
        List[float],
    ] = defaultdict(list)

    completed: List[
        CheckpointMatch
    ] = []

    for record in historical_records:

        historical_path = record.get(
            "_stages",
            [],
        )

        if not historical_path:
            continue

        development = analyse_development(
            historical_path
        )

        (
            matched,
            next_stage,
            is_completed,
        ) = match_checkpoint_to_history(
            checkpoint,
            historical_path,
        )

        if not matched:
            continue

        context_score = context_similarity(
            current_state,
            record,
        )

        relevance = checkpoint_relevance(
            checkpoint=checkpoint,
            historical_path=historical_path,
            matched=matched,
            quality=development.quality,
            context_score=context_score,
        )

        if relevance < MIN_REFERENCE_VALUE:
            continue

        progress = round(
            len(matched)
            / len(historical_path)
            * 100.0,
            1,
        )

        match = CheckpointMatch(
            historical_path=historical_path,
            matched_stages=matched,
            next_stage=next_stage,
            matched_count=len(matched),
            historical_stage_count=len(
                historical_path
            ),
            progress=progress,
            quality=development.quality,
            relevance=relevance,
            record=record,
        )

        matches.append(match)

        if is_completed:

            completed.append(match)

        elif next_stage:

            continuation_counts[
                next_stage
            ] += 1

            continuation_scores[
                next_stage
            ].append(relevance)

    matches.sort(
        key=lambda item: item.relevance,
        reverse=True,
    )

    average_scores = {
        stage: round(
            sum(scores)
            / len(scores),
            1,
        )
        for stage, scores
        in continuation_scores.items()
    }

    return ContinuationSummary(
        checkpoint=checkpoint,
        matches=matches,
        continuation_counts=dict(
            continuation_counts
        ),
        continuation_scores=average_scores,
        completed=completed,
    )


def analyse_historical_checkpoints(
    current_stages: List[str],
    historical_records: List[Dict[str, Any]],
    current_state: Dict[str, Any],
) -> List[ContinuationSummary]:

    checkpoints = (
        build_current_checkpoints(
            current_stages
        )
    )

    results: List[
        ContinuationSummary
    ] = []

    for checkpoint in checkpoints:

        results.append(
            analyse_checkpoint(
                checkpoint=checkpoint,
                historical_records=historical_records,
                current_state=current_state,
            )
        )

    return results


# ============================================================
# V2.3.4 — MEANINGFUL CHECKPOINT SELECTION
# ============================================================

def checkpoint_has_genuine_continuation(
    summary: ContinuationSummary,
) -> bool:

    return bool(
        summary.continuation_counts
    )


def continuation_strength(
    summary: ContinuationSummary,
) -> float:

    """
    Measure how meaningful the historical continuation
    evidence is at a checkpoint.

    Frequency matters most.

    Average relevance provides a secondary quality signal.
    """

    if not summary.continuation_counts:
        return 0.0

    total_examples = sum(
        summary.continuation_counts.values()
    )

    if total_examples <= 0:
        return 0.0

    strongest_count = max(
        summary.continuation_counts.values()
    )

    strongest_stage = max(
        summary.continuation_counts,
        key=summary.continuation_counts.get,
    )

    average_relevance = (
        summary.continuation_scores.get(
            strongest_stage,
            0.0,
        )
    )

    return round(
        strongest_count * 20.0
        + average_relevance * 0.50,
        1,
    )


def find_meaningful_checkpoint(
    summaries: List[ContinuationSummary],
) -> Optional[ContinuationSummary]:

    """
    Choose the most useful historical checkpoint.

    V2.3.4 rule:

    The final/current checkpoint is not automatically
    selected.

    If the current development has already reached the
    final stage, we prefer the immediately preceding
    checkpoint when it contains stronger historical
    continuation evidence.

    This answers the useful question:

        "What happened next when history reached
         this point?"

    rather than:

        "What happened after the market had already
         gone further than this point?"
    """

    if not summaries:
        return None

    candidates = [
        summary
        for summary in summaries
        if checkpoint_has_genuine_continuation(
            summary
        )
    ]

    if not candidates:
        return None

    # --------------------------------------------------------
    # The final checkpoint describes the market after the
    # latest current stage has already occurred.
    #
    # For study purposes, the immediately preceding checkpoint
    # is normally the meaningful "what happened next?" point.
    # --------------------------------------------------------

    if len(summaries) >= 2:

        preceding = summaries[-2]

        if checkpoint_has_genuine_continuation(
            preceding
        ):

            preceding_strength = (
                continuation_strength(
                    preceding
                )
            )

            final = summaries[-1]

            final_strength = (
                continuation_strength(
                    final
                )
            )

            # The preceding checkpoint wins when it has
            # equal or stronger continuation evidence.
            if preceding_strength >= (
                final_strength * 0.75
            ):

                return preceding

    # --------------------------------------------------------
    # Fallback: latest checkpoint with genuine continuation.
    # --------------------------------------------------------

    return max(
        candidates,
        key=lambda summary: len(
            summary.checkpoint
        ),
    )


# ============================================================
# CONTINUATION GROUPING
# ============================================================

def group_continuations(
    summary: ContinuationSummary,
) -> List[Tuple[str, int, float]]:

    ranked = sorted(
        summary.continuation_counts.items(),
        key=lambda item: (
            item[1],
            summary.continuation_scores.get(
                item[0],
                0.0,
            ),
        ),
        reverse=True,
    )

    return [
        (
            stage,
            count,
            summary.continuation_scores.get(
                stage,
                0.0,
            ),
        )
        for stage, count in ranked
    ]


# ============================================================
# OUTPUT
# ============================================================

def print_header(
    title: str,
) -> None:

    print()
    print("=" * 72)
    print(title)
    print("=" * 72)


def print_current_development(
    stages: List[str],
) -> None:

    print_header(
        "CURRENT DEVELOPMENT"
    )

    print(
        format_path(stages)
    )


def print_reference_intelligence(
    references: List[PatternReference],
) -> None:

    print_header(
        "HISTORICAL REFERENCE INTELLIGENCE"
    )

    if not references:

        print(
            "No significant historical references."
        )

        return

    top = references[0].relevance

    if top >= 70:

        overall = (
            "STRONG HISTORICAL RELEVANCE"
        )

    elif top >= 50:

        overall = (
            "MODERATE HISTORICAL RELEVANCE"
        )

    else:

        overall = (
            "LIMITED HISTORICAL RELEVANCE"
        )

    print(
        f"Overall relevance: {overall}"
    )

    print(
        f"Useful references: "
        f"{len(references)}"
    )

    print()

    for index, reference in enumerate(
        references[:12],
        start=1,
    ):

        record = reference.record

        print(
            f"#{index} "
            f"{record.get('setup_type', 'UNKNOWN')}"
        )

        print(
            f"  Direction: "
            f"{record.get('direction', '')}"
        )

        print(
            f"  Date: "
            f"{record.get('date', 'unknown')}"
        )

        print(
            f"  Quality: "
            f"{reference.quality}"
        )

        print(
            f"  Development: "
            f"{reference.sequence_similarity}%"
        )

        print(
            f"  Structure: "
            f"{reference.structural_similarity}%"
        )

        print(
            f"  Context: "
            f"{reference.context_similarity}%"
        )

        print(
            f"  Detail: "
            f"{reference.historical_detail}%"
        )

        print(
            f"  Reference value: "
            f"{reference.relevance}"
        )

        print(
            f"  Historical path: "
            f"{format_path(reference.historical_stages)}"
        )

        print(
            f"  Shared development: "
            f"{format_path(reference.shared_stages)}"
        )

        print()


def print_checkpoint_analysis(
    summaries: List[ContinuationSummary],
) -> None:

    print_header(
        "HISTORICAL DEVELOPMENT CHECKPOINTS"
    )

    for index, summary in enumerate(
        summaries,
        start=1,
    ):

        print(
            f"CHECKPOINT {index}"
        )

        print(
            f"  Current development: "
            f"{format_path(summary.checkpoint)}"
        )

        if not summary.matches:

            print(
                "  Historical recognition: "
                "No significant matches"
            )

            print()

            continue

        print(
            f"  Historical matches: "
            f"{len(summary.matches)}"
        )

        if summary.continuation_counts:

            print(
                "  Historical continuations:"
            )

            for (
                stage,
                count,
                average,
            ) in group_continuations(
                summary
            ):

                print(
                    f"    "
                    f"{STAGE_LABELS.get(stage, stage)}"
                    f" — "
                    f"{count} example(s)"
                    f" | avg relevance "
                    f"{average}"
                )

        if summary.completed:

            completed_counter: Counter = (
                Counter()
            )

            for match in summary.completed:

                completed_counter[
                    format_path(
                        match.historical_path
                    )
                ] += 1

            print(
                "  Completed historical pathways:"
            )

            for (
                path,
                count,
            ) in sorted(
                completed_counter.items(),
                key=lambda item: item[1],
                reverse=True,
            ):

                print(
                    f"    "
                    f"{path}"
                    f" — "
                    f"{count} example(s)"
                )

        print()


# ============================================================
# V2.3.4 FINAL STUDY INTERPRETATION
# ============================================================

def print_continuation_intelligence(
    best: Optional[ContinuationSummary],
    current_stages: List[str],
) -> None:

    print_header(
        "HISTORICAL CONTINUATION INTELLIGENCE"
    )

    print(
        "CURRENT DEVELOPMENT:"
    )

    print(
        f"  {format_path(current_stages)}"
    )

    print()

    if best is None:

        print(
            "No meaningful historical continuation "
            "was identified."
        )

        print()

        print(
            "STATUS:"
        )

        print(
            "  STUDY ONLY"
        )

        return

    print(
        "LATEST MEANINGFUL HISTORICAL CHECKPOINT:"
    )

    print(
        f"  {format_path(best.checkpoint)}"
    )

    print()

    print(
        "HISTORICAL PATTERNS STILL DEVELOPING "
        "AT THIS CHECKPOINT:"
    )

    grouped: Dict[
        str,
        List[CheckpointMatch],
    ] = defaultdict(list)

    for match in best.matches:

        if match.next_stage:

            grouped[
                match.next_stage
            ].append(match)

    ranked_groups = sorted(
        grouped.items(),
        key=lambda item: (
            len(item[1]),
            sum(
                match.relevance
                for match in item[1]
            )
            / len(item[1]),
        ),
        reverse=True,
    )

    for next_stage, matches in ranked_groups:

        print()

        print(
            "  Historical next stage:"
        )

        print(
            f"    "
            f"{STAGE_LABELS.get(next_stage, next_stage)}"
        )

        print(
            f"    Examples: "
            f"{len(matches)}"
        )

        average_relevance = (
            sum(
                match.relevance
                for match in matches
            )
            / len(matches)
        )

        print(
            f"    Average relevance: "
            f"{average_relevance:.1f}"
        )

        pathway_counter: Counter = (
            Counter()
        )

        for match in matches:

            pathway_counter[
                format_path(
                    match.historical_path
                )
            ] += 1

        print(
            "    Historical pathways:"
        )

        for (
            path,
            count,
        ) in sorted(
            pathway_counter.items(),
            key=lambda item: item[1],
            reverse=True,
        ):

            print(
                f"      "
                f"{path}"
                f" — "
                f"{count} example(s)"
            )

    print()

    print(
        "STUDY OBSERVATION:"
    )

    print(
        "  The current market development has "
        "reached a stage that appears in multiple "
        "historical pathways."
    )

    if ranked_groups:

        strongest_stage = (
            ranked_groups[0][0]
        )

        strongest_count = (
            len(
                ranked_groups[0][1]
            )
        )

        print(
            f"  The most common historical "
            f"continuation from this checkpoint was "
            f"{STAGE_LABELS.get(strongest_stage, strongest_stage)} "
            f"({strongest_count} example(s))."
        )

        if len(ranked_groups) > 1:

            secondary_stage = (
                ranked_groups[1][0]
            )

            secondary_count = (
                len(
                    ranked_groups[1][1]
                )
            )

            print(
                f"  Secondary historical "
                f"continuation: "
                f"{STAGE_LABELS.get(secondary_stage, secondary_stage)} "
                f"({secondary_count} example(s))."
            )

    print(
        "  Historical evidence describes prior "
        "development only."
    )

    print(
        "  It does NOT establish that the current "
        "market will produce the same outcome."
    )

    print()

    print(
        "STATUS:"
    )

    print(
        "  STUDY ONLY"
    )


# ============================================================
# PATHWAYS
# ============================================================

def print_pathways(
    records: List[Dict[str, Any]],
) -> None:

    print_header(
        "HISTORICAL DEVELOPMENT PATHWAYS"
    )

    counter: Counter = Counter()

    for record in records:

        stages = record.get(
            "_stages",
            [],
        )

        if stages:

            counter[
                format_path(stages)
            ] += 1

    for (
        path,
        count,
    ) in sorted(
        counter.items(),
        key=lambda item: item[1],
        reverse=True,
    ):

        print(
            f"{count} example(s) — {path}"
        )


# ============================================================
# SAFETY
# ============================================================

def print_safety() -> None:

    print_header(
        "SAFETY / SYSTEM BOUNDARY"
    )

    print(
        "STATUS: STUDY ONLY"
    )

    print(
        "Historical engine does NOT:"
    )

    print(
        "  - approve trades"
    )

    print(
        "  - issue War Council permission"
    )

    print(
        "  - determine final trade direction"
    )

    print(
        "  - execute orders"
    )

    print(
        "  - manage live positions"
    )

    print(
        "  - override the 4H / 1H / 15M trend gate"
    )


# ============================================================
# MAIN
# ============================================================

def main() -> None:

    print_header(
        "AI TRADING CITY — "
        f"HISTORICAL PATTERN ENGINE {VERSION}"
    )

    print(
        "Purpose: historical study/reference only"
    )

    records = load_historical_trades()

    print(
        f"Historical records loaded: "
        f"{len(records)}"
    )

    if not records:

        print()
        print(
            "No historical records found."
        )

        print(
            "Expected file:"
        )

        print(
            f"  {HISTORY_PATH}"
        )

        print_safety()

        return

    # --------------------------------------------------------
    # Current development
    # --------------------------------------------------------

    current_state = (
        get_current_market_state()
    )

    current_stages = (
        get_current_development(
            current_state
        )
    )

    print_current_development(
        current_stages
    )

    # --------------------------------------------------------
    # Standard historical reference intelligence
    # --------------------------------------------------------

    references = analyse_patterns(
        current_state=current_state,
        historical_records=records,
    )

    print_reference_intelligence(
        references
    )

    # --------------------------------------------------------
    # Checkpoint intelligence
    # --------------------------------------------------------

    checkpoint_results = (
        analyse_historical_checkpoints(
            current_stages=current_stages,
            historical_records=records,
            current_state=current_state,
        )
    )

    print_checkpoint_analysis(
        checkpoint_results
    )

    # --------------------------------------------------------
    # Meaningful continuation checkpoint
    # --------------------------------------------------------

    best_checkpoint = (
        find_meaningful_checkpoint(
            checkpoint_results
        )
    )

    print_continuation_intelligence(
        best=best_checkpoint,
        current_stages=current_stages,
    )

    # --------------------------------------------------------
    # Historical pathways
    # --------------------------------------------------------

    print_pathways(
        records
    )

    # --------------------------------------------------------
    # Safety
    # --------------------------------------------------------

    print_safety()

    print()

    print(
        f"Historical Pattern Engine "
        f"{VERSION} complete."
    )


if __name__ == "__main__":
    main()