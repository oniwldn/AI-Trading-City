"""Configuration plumbing for the R8 + Andy-trades redesign.

Andy redirected the redesign on 12 Dec 2026: his provided-trade
structure is primary where it conflicts with the earlier pure-R8
design (target style, entry zone, stop width).  A design revision
is being done separately, so this module deliberately does NOT
define variants or freeze dials.  It carries only structure-agnostic
plumbing values plus clearly marked TODO seams for the dials the
revised design will set:

  TODO(revised-design): target structure (fixed-R vs target-the-DOL
      vs range traversal) and variant definitions.
  TODO(revised-design): entry-zone timeframe (5M vs 1H FVG).
  TODO(revised-design): stop-width floors/caps and buffer.
  TODO(revised-design): session scope (Asia-only evidence vs
      Asia+London).
  TODO(revised-design): displacement definition (also awaiting
      James, U1) and sweep requirement (U2).

Values below are placeholders so plumbing can be built and tested;
none of them is a strategy decision.  Demo/paper only.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class R8V2Config:
    # Identity only; variants are defined by the revised design.
    variant: str = "UNSET"

    # --- DOL map plumbing (structure-agnostic) ---
    swing_lookback_4h: int = 300
    swing_lookback_1h: int = 500
    swing_left: int = 2
    swing_right: int = 2
    eq_tolerance_atr_1h: float = 0.10
    eq_min_touches: int = 2
    htf_fvg_min_atr: float = 0.10
    display_per_side: int = 6

    # --- TODO seams: placeholder values, revised design decides ---
    target_r: float = 1.0            # TODO(revised-design)
    dol_min_room_r: float = 1.2      # TODO(revised-design)
    entry_zone_timeframe: str = "5M"  # TODO(revised-design): 5M vs 1H
    sweep_required: bool = True      # TODO(revised-design / James U2)
    displacement_lookback: int = 10
    displacement_body_ratio: float = 0.60   # TODO(James U1)
    displacement_body_expansion: float = 1.50
    min_stop_width_atr_15m: float = 0.25    # TODO(revised-design)
    max_stop_width_atr_1h: float = 1.0      # TODO(revised-design)
    stop_buffer_atr_15m: float = 0.10       # TODO(revised-design)
    stop_buffer_spread_multiple: float = 2.0

    # --- Session / caps plumbing (scope TODO) ---
    asia_entry_start: tuple = (9, 15)    # TODO(revised-design)
    asia_entry_end: tuple = (17, 45)
    london_entry_start: tuple = (18, 15)
    london_entry_end: tuple = (0, 15)
    risk_percent: float = 1.0
    max_trades_per_day: int = 2
    cooldown_minutes: int = 60
    daily_loss_limit_r: float = -2.0

    # News sit-out (Andy's standing rule).
    news_before_minutes: int = 30
    news_after_minutes: int = 15

    # Entry freshness plumbing (scales with evaluator cadence).
    trigger_fresh_minutes: int = 10
    no_chase_r: float = 0.25


DEFAULT_R8V2_CONFIG = R8V2Config()
