"""
AI Trading City
Final Decision Engine V1

Connects:

Market Data
    ↓
Trend Alignment Gate
    ↓
Setup Engine
    ↓
Entry Validator
    ↓
Risk Vault
    ↓
Final Trade Decision

Simulation only.
No broker orders.
No live trading.
"""

import os

from data.market_data import get_market_snapshot
from agents.setup_engine import build_setup
from agents.entry_validator import validate_entry
from risk.trade_validator import validate_trade


# ============================================================
# CONFIGURATION
# ============================================================

ACCOUNT_BALANCE = 100000
RISK_PERCENT = 1
RISK_REWARD = 3

# Strategy flag (rewire design 12 Dec 2026).  Legacy remains the
# default until the blend passes its backtest + shadow period and
# Andy approves the flip.  The STRATEGY environment variable can
# override for local testing; rollback is flipping this one value.
STRATEGY = "legacy"


def get_strategy(strategy=None):
    """Active strategy: explicit argument, env override, else legacy."""
    value = strategy or os.environ.get("STRATEGY") or STRATEGY
    return "blend" if str(value).strip().lower() == "blend" else "legacy"


# ============================================================
# FINAL DECISION ENGINE
# ============================================================

def _evaluate_legacy_final_decision(snapshot):
    """
    Run the complete AI Trading City trade-validation chain.

    Every gate must pass before a trade can be approved.

    HARD RULE:
    4H + 1H + 15M trends must all agree.

    EXCEPTION (Andy 2026-12-04): a rejection setup
    (REJECTION_SHORT / REJECTION_LONG) bypasses the trend gate —
    the rejection is the evidence the higher timeframes have not
    caught up with yet. The entry validator and Risk Vault still
    apply. A break-and-retest setup (BREAK_RETEST_LONG /
    BREAK_RETEST_SHORT) bypasses it too — the break IS the trend
    change — but only WITH the daily bias, which build_setup
    enforces before the setup forms.
    """

    # ========================================================
    # STEP 1 — SETUP ENGINE
    # ========================================================

    setup = build_setup(snapshot)

    trend_alignment = setup.get("trend_alignment", {})
    trade_permission = setup.get("trade_permission")

    trend_aligned = setup.get("trend_aligned", False)
    trend_direction = setup.get("trend_direction")

    # Rejection setups bypass the hard trend gate (Andy 2026-12-04,
    # DEMO-003 teardown): a rejection short is allowed even while
    # 4H/1H are still bullish (and a rejection long while they are
    # bearish) — the rejection IS the evidence the higher
    # timeframes have not caught up with yet. The entry validator
    # and Risk Vault still apply. The bypass is recorded on the
    # trend gate of an approved trade. Break-and-retest setups
    # (Andy 2026-12-04, mode b) bypass it too — the break IS the
    # trend change — but only WITH the daily bias, which
    # build_setup enforces before the setup forms.
    is_rejection = setup.get("setup_type") in (
        "REJECTION_SHORT",
        "REJECTION_LONG",
        "BREAK_RETEST_LONG",
        "BREAK_RETEST_SHORT",
    ) and setup.get("status") in (
        "POTENTIAL_LONG_ENTRY",
        "POTENTIAL_SHORT_ENTRY",
    )

    is_break_retest = setup.get("setup_type") in (
        "BREAK_RETEST_LONG",
        "BREAK_RETEST_SHORT",
    )

    # The trade's direction is the SETUP's direction, not the
    # trend's. For ordinary setups they are the same; for a
    # rejection setup they differ (that is the point).
    trade_direction = setup.get("direction") or trend_direction

    # --------------------------------------------------------
    # Extract individual timeframe trends
    # --------------------------------------------------------

    trend_4h = trend_alignment.get("trend_4h")
    trend_1h = trend_alignment.get("trend_1h")
    trend_15m = trend_alignment.get("trend_15m")

    # ========================================================
    # HARD TREND GATE
    # ========================================================

    if not is_rejection and (
        not trend_aligned
        or trade_permission != "TRADE_ALLOWED"
        or trend_direction not in ("LONG", "SHORT")
    ):

        return {
            "final_decision": "NO_TRADE",
            "reason": "Trend Alignment Gate failed.",

            "trend_gate": {
                "passed": False,
                "4H": trend_4h,
                "1H": trend_1h,
                "15M": trend_15m,
                "direction": trend_direction,
                "permission": trade_permission,
            },

            "setup": setup,
            "entry": None,
            "risk": None,
        }

    # ========================================================
    # STEP 2 — SETUP VALIDATION
    # ========================================================

    setup_status = setup.get("status")
    setup_quality = setup.get("setup_quality")
    setup_type = setup.get("setup_type")

    valid_setup_statuses = (
        "POTENTIAL_LONG_ENTRY",
        "POTENTIAL_SHORT_ENTRY",
    )

    if setup_status not in valid_setup_statuses:

        return {
            "final_decision": "NO_TRADE",
            "reason": (
                "Setup Engine did not produce an "
                "entry-ready setup."
            ),

            "trend_gate": {
                "passed": True,
                "4H": trend_4h,
                "1H": trend_1h,
                "15M": trend_15m,
                "direction": trend_direction,
                "permission": trade_permission,
            },

            "setup": setup,
            "entry": None,
            "risk": None,
        }

    # ========================================================
    # STEP 3 — ENTRY VALIDATOR
    # ========================================================

    entry = validate_entry(snapshot)

    entry_status = entry.get("validation_status")

    if entry_status != "ENTRY_VALIDATED":

        return {
            "final_decision": "NO_TRADE",
            "reason": (
                "Entry Validator rejected the proposed trade."
            ),

            "trend_gate": {
                "passed": True,
                "4H": trend_4h,
                "1H": trend_1h,
                "15M": trend_15m,
                "direction": trend_direction,
                "permission": trade_permission,
            },

            "setup": setup,
            "entry": entry,
            "risk": None,
        }

    # ========================================================
    # STEP 4 — EXTRACT TRADE PLAN
    # ========================================================

    entry_price = entry.get("entry_price")
    stop_price = entry.get("stop_price")
    target_price = entry.get("target_price")

    if entry_price is None or stop_price is None:

        return {
            "final_decision": "NO_TRADE",
            "reason": (
                "Entry Validator did not produce "
                "a valid entry and stop."
            ),

            "trend_gate": {
                "passed": True,
                "4H": trend_4h,
                "1H": trend_1h,
                "15M": trend_15m,
                "direction": trend_direction,
                "permission": trade_permission,
            },

            "setup": setup,
            "entry": entry,
            "risk": None,
        }

    # ========================================================
    # STEP 5 — RISK VAULT
    # ========================================================

    risk = validate_trade(
        ACCOUNT_BALANCE,
        RISK_PERCENT,
        entry_price,
        stop_price,
        RISK_REWARD,
    )

    if not risk.get("valid", False):

        return {
            "final_decision": "NO_TRADE",
            "reason": (
                "Risk Vault rejected the proposed trade."
            ),

            "trend_gate": {
                "passed": True,
                "4H": trend_4h,
                "1H": trend_1h,
                "15M": trend_15m,
                "direction": trend_direction,
                "permission": trade_permission,
            },

            "setup": setup,
            "entry": entry,
            "risk": risk,
        }

    # ========================================================
    # STEP 6 — FINAL APPROVAL
    # ========================================================

    return {
        "final_decision": "TRADE_APPROVED",

        "reason": (
            "All mandatory trade conditions passed. "
            "Manual trade required."
        ),

        "trend_gate": {
            "passed": True,
            "bypassed_for_rejection": is_rejection,
            "bypassed_for_break_retest": is_break_retest,
            "4H": trend_4h,
            "1H": trend_1h,
            "15M": trend_15m,
            "direction": trend_direction,
            "permission": trade_permission,
        },

        "setup": setup,

        "entry": entry,

        "risk": risk,

        "trade_plan": {
            "market": setup.get("market"),
            "direction": trade_direction,
            "setup_type": setup_type,
            "setup_quality": setup_quality,
            "entry": entry_price,
            "stop": stop_price,
            "target": target_price,
            "risk_distance": entry.get("risk_distance"),
            "risk_reward": entry.get("risk_reward"),
            "risk_amount": risk.get("risk_amount"),
            "actual_risk": risk.get("actual_risk"),
            "position_size": risk.get("position_size"),
        },

        "manual_trade_required": True,
    }


def _evaluate_blend_final_decision(snapshot, context=None):
    """Simplified blend chain: state machine -> entry validation
    (already inside the state machine result, so the setup is built
    once) -> Risk Vault.  The old all-three-timeframes trend gate
    does not apply; 4H+1H bias agreement plus the 15M displacement/
    FVG leg is the gate, per the approved design."""
    context = context if isinstance(context, dict) else {}
    blend = context.get("blend_result")
    if blend is None:
        setup = build_setup(snapshot, strategy="blend", context=context)
        blend = setup.get("blend") or setup
    else:
        setup = context.get("blend_setup") or blend

    bias = blend.get("bias") or {}
    trend_gate = {
        "passed": bool(blend.get("tradeable_bias")),
        "bypassed_for_rejection": False,
        "bypassed_for_break_retest": False,
        "4H": (bias.get("4H") or {}).get("direction"),
        "1H": (bias.get("1H") or {}).get("direction"),
        "15M": "DISPLACEMENT/FVG",
        "direction": blend.get("direction"),
        "permission": "TRADE_ALLOWED" if blend.get("tradeable_bias") else "NO_TRADE",
    }
    base = {
        "strategy": "blend",
        "trend_gate": trend_gate,
        "setup": setup,
        "blend": blend,
        "header_state": blend.get("header_state"),
        "entry": blend.get("entry_validation"),
        "risk": None,
    }

    plan = blend.get("trade_plan")
    if blend.get("state") != "TRIGGERED" or not plan:
        return {
            **base,
            "final_decision": "NO_TRADE",
            "reason": blend.get("reason") or "Blend setup has not triggered.",
        }

    risk = validate_trade(
        ACCOUNT_BALANCE,
        RISK_PERCENT,
        plan.get("entry"),
        plan.get("stop"),
        plan.get("risk_reward") or RISK_REWARD,
    )
    if not risk.get("valid", False):
        return {
            **base,
            "final_decision": "NO_TRADE",
            "reason": "Risk Vault rejected the blend trade.",
            "risk": risk,
        }

    trade_plan = {
        **plan,
        "risk_amount": risk.get("risk_amount"),
        "actual_risk": risk.get("actual_risk"),
        "position_size": risk.get("position_size"),
    }
    return {
        **base,
        "final_decision": "TRADE_APPROVED",
        "reason": (
            "Blend sequence complete and Risk Vault passed. "
            "Demo/paper only — manual trade required."
        ),
        "risk": risk,
        "trade_plan": trade_plan,
        "manual_trade_required": True,
    }


def evaluate_final_decision(snapshot, strategy=None, context=None):
    """Run the active strategy's decision chain.

    Default is legacy, unchanged.  ``strategy="blend"`` (or the
    STRATEGY environment variable) runs the blended R8 + Socrates
    state machine instead.  ``context`` carries demo history, news
    events, indicators and the Phase 4 confirmation hook result.
    """
    if get_strategy(strategy) == "blend":
        return _evaluate_blend_final_decision(snapshot, context=context)
    return _evaluate_legacy_final_decision(snapshot)


# ============================================================
# REPORT
# ============================================================

def print_final_decision(result):
    """Print the complete final decision report."""

    print()
    print("=" * 70)
    print("              AI TRADING CITY")
    print("              FINAL DECISION V1")
    print("=" * 70)

    print()

    # --------------------------------------------------------
    # FINAL DECISION
    # --------------------------------------------------------

    decision = result.get("final_decision")

    print("FINAL VERDICT")
    print("-" * 70)

    if decision == "TRADE_APPROVED":
        print("🟢 TRADE APPROVED")
    else:
        print("🔴 NO TRADE")

    print()
    print(f"Reason: {result.get('reason')}")

    # --------------------------------------------------------
    # TREND ALIGNMENT
    # --------------------------------------------------------

    trend = result.get("trend_gate", {})

    print()
    print("=" * 70)
    print("TREND ALIGNMENT GATE")
    print("=" * 70)

    print(f"4H: {trend.get('4H')}")
    print(f"1H: {trend.get('1H')}")
    print(f"15M: {trend.get('15M')}")
    print(f"Direction: {trend.get('direction')}")
    print(f"Permission: {trend.get('permission')}")
    print(f"Gate Passed: {trend.get('passed')}")

    # --------------------------------------------------------
    # SETUP
    # --------------------------------------------------------

    setup = result.get("setup") or {}

    print()
    print("=" * 70)
    print("SETUP ENGINE")
    print("=" * 70)

    print(f"Setup Type: {setup.get('setup_type')}")
    print(f"Setup Quality: {setup.get('setup_quality')}")
    print(f"Setup Status: {setup.get('status')}")

    # --------------------------------------------------------
    # ENTRY
    # --------------------------------------------------------

    entry = result.get("entry")

    print()
    print("=" * 70)
    print("ENTRY VALIDATOR")
    print("=" * 70)

    if entry:

        print(f"Validation: {entry.get('validation_status')}")
        print(f"Entry: {entry.get('entry_price')}")
        print(f"Stop: {entry.get('stop_price')}")
        print(f"Target: {entry.get('target_price')}")
        print(f"Risk Distance: {entry.get('risk_distance')}")
        print(f"Risk / Reward: {entry.get('risk_reward')}")
        print(f"Stop Source: {entry.get('structural_stop_source')}")

    else:

        print("Entry validation was not reached.")

    # --------------------------------------------------------
    # RISK VAULT
    # --------------------------------------------------------

    risk = result.get("risk")

    print()
    print("=" * 70)
    print("RISK VAULT")
    print("=" * 70)

    if risk:

        print(f"Validation: {'PASSED' if risk.get('valid') else 'REJECTED'}")
        print(
            f"Risk Allowed: "
            f"${risk.get('risk_amount', 0):,.2f}"
        )
        print(
            f"Actual Risk: "
            f"${risk.get('actual_risk', 0):,.2f}"
        )
        print(
            f"Position Size: "
            f"{risk.get('position_size', 0):.2f} lots"
        )
        print(
            f"Stop Distance: "
            f"{risk.get('stop_distance', 0)} points"
        )
        print(
            f"Risk Target: "
            f"{risk.get('target_price')}"
        )

    else:

        print("Risk validation was not reached.")

    # --------------------------------------------------------
    # TRADE PLAN
    # --------------------------------------------------------

    trade_plan = result.get("trade_plan")

    if trade_plan:

        print()
        print("=" * 70)
        print("FINAL TRADE PLAN")
        print("=" * 70)

        print(f"Market: {trade_plan.get('market')}")
        print(f"Direction: {trade_plan.get('direction')}")
        print(f"Setup: {trade_plan.get('setup_type')}")
        print(f"Quality: {trade_plan.get('setup_quality')}")
        print(f"Entry: {trade_plan.get('entry')}")
        print(f"Stop: {trade_plan.get('stop')}")
        print(f"Target: {trade_plan.get('target')}")
        print(
            f"Risk Distance: "
            f"{trade_plan.get('risk_distance')} points"
        )
        print(f"Risk / Reward: {trade_plan.get('risk_reward')}")
        print(
            f"Risk Allowed: "
            f"${trade_plan.get('risk_amount', 0):,.2f}"
        )
        print(
            f"Actual Risk: "
            f"${trade_plan.get('actual_risk', 0):,.2f}"
        )
        print(
            f"Position Size: "
            f"{trade_plan.get('position_size', 0):.2f} lots"
        )

        print()
        print("⚠️ MANUAL TRADE REQUIRED")
        print("The system does NOT execute trades automatically.")

    print()
    print("=" * 70)


# ============================================================
# STANDALONE TEST
# ============================================================

if __name__ == "__main__":

    snapshot = get_market_snapshot()

    result = evaluate_final_decision(snapshot)

    print_final_decision(result)