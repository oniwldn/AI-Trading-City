"""Configuration for the blended R8 + Socrates strategy.

Every approved design dial lives here so Phase 3 can compare a small,
pre-declared set of values without hunting through the engine.  The
defaults are the values Andy approved on 12 Dec 2026.

Demo/paper trading only.  This module never places an order.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class BlendConfig:
    # Magnet map (design section 2).
    daily_lookback: int = 120
    four_hour_lookback: int = 300
    min_touches: int = 2
    min_touch_separation_bars: int = 5
    daily_cluster_atr: float = 0.45
    four_hour_cluster_atr: float = 0.40
    daily_half_width_atr: float = 0.09
    four_hour_half_width_atr: float = 0.07
    display_per_side: int = 4

    # Arming and sequence timing.
    arm_distance_atr_1h: float = 1.0
    sweep_min_through_atr_15m: float = 0.05
    displacement_lookback: int = 10
    displacement_body_ratio: float = 0.60
    displacement_body_expansion: float = 1.50
    sweep_to_displacement_bars: int = 4
    fvg_min_atr_15m: float = 0.15
    displacement_to_retracement_bars: int = 12
    retracement_min_fraction: float = 0.25
    retracement_to_trigger_bars: int = 8
    trigger_valid_minutes: int = 30
    no_chase_r: float = 0.25

    # Measured relaxations (design section 6, in order).  All off
    # by default: the live/default strategy is unchanged.  Phase 3
    # backtests switch them on one at a time on the dev window.
    allow_5m_fvg: bool = False
    sweep_optional_at_magnet: bool = False
    # Judgement-call sensitivity: sweep-close candle may itself be
    # the displacement candle.
    displacement_same_candle: bool = False

    # Gate-relaxation study (12 Dec 2026, dev window only).  All
    # defaults preserve the approved behaviour exactly.
    # bias_mode: "agree" (4H+1H must agree, approved), "4h"
    # (4H read alone is tradeable), "either" (4H read preferred,
    # 1H read tradeable when 4H is neutral).
    bias_mode: str = "agree"
    # A 5M displacement candle (same body rules) may satisfy the
    # displacement leg when no 15M displacement prints in window.
    allow_5m_displacement: bool = False
    # A 15M close through the FVG far edge only invalidates when
    # it exceeds the edge by more than this x ATR(15M).
    fvg_close_through_tolerance_atr_15m: float = 0.0

    # Stop / target / risk.
    min_r: float = 1.5
    stop_buffer_atr_15m: float = 0.10
    stop_buffer_spread_multiple: float = 2.0
    min_stop_buffer_nasdaq: float = 10.0
    min_stop_buffer_gold: float = 1.5
    min_stop_width_atr_15m: float = 0.25
    max_stop_width_atr_1h: float = 1.0
    max_trades_per_day: int = 2
    cooldown_minutes: int = 60

    # News sit-out.
    news_before_minutes: int = 30
    news_after_minutes: int = 15


DEFAULT_BLEND_CONFIG = BlendConfig()
