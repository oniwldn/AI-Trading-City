"""Configuration for pure-R8 v2.1 (Andy-primary structure x R8).

Andy approved v2.1 as designed on Sat 12 Dec 2026.  Dial provenance
follows the design doc (files/r8-v2-design/r8-v2-design.md):
[A] Andy-history, [R] research, [G] guessed, [J] awaiting James.

DIALS FROZEN 12 Dec 2026 at design defaults (Andy's direction:
final push now, do not wait for the masterclass).  Dials marked [J]
are pre-masterclass defaults, displacement placeholder included.
Andy still attends Sun 13 Dec; if seminar info changes a dial
later, that is a labelled phase change with a new pre-registration,
never a silent tweak.  No dial changes mid-shadow.

Pre-registered shadow variants (never pooled):
  V2.1-A  Andy structure, full position to DOL, no management.
  V2.1-B  Same entries, 50% partial at +2R, BE after +2R, runner.
  V2.1-C  Pure-R8 comparator: 5M FVG retracement, fixed 1:1,
          Asia+London, direction-agnostic.  13 Dec video blend:
          sweep-optional continuation path added (labelled phase
          change, C only; A/B unchanged).
  V2.1-B2 Andy entries (same as A/B), no partial, breakeven at
          first external level in path (James video step 5;
          added 13 Dec pre-first-session, B itself unmutated).
  V2.1-D  Continuation trigger (Andy 17 Dec 2026 12:21, ceiling
          raised to 5 for a genuinely different trigger): same
          sweep+reclaim context/sessions/NY A+ as A, but entry on
          a strict 5M displacement close (body/range>=0.65,
          body>=1.8x avg(10), close outer 20%, BOS or >=25pts
          beyond origin) with NO >=20% retrace yet; stop beyond
          displacement extreme +10, next key level, RR>=2,
          anti-chase caps.  Full position to target like A.

PHASE 2 (Mon 14 Dec 2026, Andy's direction, shadow day 1):
(1) A/B/B2 entry window extended from Asia-only to Asia AND
London (Asia 09:15-17:00 + London 18:00-00:30 Brisbane;
17:00-18:00 settle gap, no entries).
(2) A/B/B2 entry model becomes R8-style CONTINUATION (Andy
21:32/21:34, final 21:37): sweep flagged (SWEEP_FLAGGED) +
reclaimed -> initial 5M displacement -> 1M RETRACE entry:
leg travels >=25pts beyond origin, price retraces >=25% of
the leg toward the swept level without exceeding the sweep
extreme (lower high / higher low), enter on the 1m reversal
candle (displacement body, close beyond prior 1m extreme).
Retrospective 1m scan each poll (35m freshness).  Stop =
sweep peak (1m extreme) + 15pts, 15pt floor/80pt cap on total
distance.  Target = NEXT key level only (Asia/PD/PW H/L),
2.0R floor longs AND shorts (Andy: consistent 1:2), short
max 1/day, FVG never a target; zone/retest logged only.
C unchanged (now a closer cousin: same retrace entry, fixed
1:1, sweep-optional path).
TRIGGER TIMING (Andy 14 Dec 23:59): 'It will never take a trade
if the entry doesn't pull the trigger before price moves beyond
the stop point.' Asia Low grind reversal: no 5M displacement
candle qualified (0.60/1.5x) until price was >80pts from the
sweep extreme -> STOP_TOO_WIDE x64. Loosened: displacement
0.50/1.2x, leg 15pts, retrace 20%, 1m trigger 0.50/1.0x, and
5M displacement no longer a hard gate when sweep+reclaim+leg+
1m retrace failure all present. Replay chose keeping the
5M gate with loosened dials over making it optional: Asia Low
triggered 22:26 entry 26336 stop 26297 target PDH 4.21R,
Asia High short unchanged 2.73R, sideways 09:15-11:00 zero.
Stop sweep peak+15, 80pt cap, RR>=2, next level unchanged.
NY A+ (Andy 14 Dec 23:56): A/B/B2 may also enter in New York
00:45-07:00 Brisbane, but ONLY A+ setups (see config dials);
non-A+ NY setups audit as NY_NOT_A_PLUS.  C unchanged.
Records from this phase carry SHADOW_PHASE so the Saturday review
can split pre/post change; earlier journal records are untouched
and carry no phase field (phase 1 = Asia-only).

Shadow logging only.  Nothing here trades, records a demo trade, or
starts the shadow (separate ``shadow_on`` gate, default off).
Demo/paper only.
"""

from dataclasses import dataclass, replace

# Labelled phase marker stamped on every signal/audit record.
SHADOW_PHASE = "phase2-continuation-2026-12-14+ny-a-plus+trigger-timing+no-short-cap+max2losses+no-cooldown-noflip+variant-d-continuation+bias-compass+vwap-daytype-logging+daily-net-stop-3r+variant-e-tight-stop+extended-levels-trend-target+two-stage-asia-runner+ny-paused+holiday-london-pause+variant-f-fvg-limit+variant-f-pd-eq+plus1r-stop-lock+plus1r-lock-adef+variant-f-no-rr-floor+variant-f-pd-target+session-bias-gate+session-bias-early-gate+london-inherits-asia-bias+variant-g-session-continuation"


@dataclass(frozen=True)
class R8V2Config:
    variant: str = "V2.1-A"
    kind: str = "ANDY"            # ANDY (A/B/B2/D) or COMPARATOR (C)
    entry_style: str = "RETRACE_1M"  # RETRACE_1M (A/B/B2/E) or CONTINUATION (D)
    stop_anchor: str = "SWEEP_PEAK"  # SWEEP_PEAK (A/B/B2) or RETRACE_EXTREME (E, Andy 18 Dec)
    tight_stop_buffer_points: float = 10.0  # E: beyond retrace extreme

    # --- DOL map plumbing (structure-agnostic) ---
    swing_lookback_4h: int = 300
    swing_lookback_1h: int = 500
    swing_left: int = 2
    swing_right: int = 2
    eq_tolerance_atr_1h: float = 0.10
    eq_min_touches: int = 2
    htf_fvg_min_atr: float = 0.10
    display_per_side: int = 6

    # --- Displacement [R][J-U1 placeholder thresholds, G] ---
    displacement_lookback: int = 10        # prior candles for avg body
    displacement_body_ratio: float = 0.50  # body >= 50% of range (loosened 14 Dec 23:59, Andy trigger-timing)
    displacement_body_expansion: float = 1.20  # body >= 1.2x avg body (was 1.5x; grind reversals never qualified)
    displacement_window_candles: int = 12  # confirmation within 1h of sweep
    trigger_window_candles: int = 36       # trigger within 3h of sweep [G]

    # --- Andy entry zone / proximity / stop [A] ---
    zone_overlap_atr_15m: float = 0.10     # FVG overlap tolerance [G]
    zone_timeframes: tuple = ("1H", "15M")  # phase 2: 1H preferred, 15M fallback
    entry_max_distance_points: float = 60.0
    stop_floor_points: float = 15.0
    stop_cap_points: float = 80.0
    stop_buffer_min_points: float = 5.0    # comparator buffer [J-U6]
    sweep_stop_buffer_points: float = 15.0  # Andy 14 Dec: 10-20 beyond peak
    stop_buffer_spread_multiple: float = 2.0

    # --- Target [A][J-U5] ---
    target_mode: str = "DOL"               # DOL (A/B) or FIXED_R (C)
    target_r: float = 1.0                  # comparator fixed 1:1 [R]
    min_planned_rr: float = 2.0            # Andy variants [A]
    short_min_planned_rr: float = 2.0      # Andy 14 Dec: 1:2 both ways
    # Andy 17 Dec 2026: one-short-per-day cap removed (blocked NY short
    # after London short stopped out; also PPI night). Effectively
    # unlimited; NY A+ gate and other variant rules filter instead.
    max_shorts_per_day: int = 999
    cluster_tolerance_atr_1h: float = 0.25  # DOL cluster width [G]
    dol_min_room_r: float = 1.2            # comparator DOL room [R]

    # --- Management (variant B) [J-U8] ---
    partial_fraction: float = 0.0
    partial_r: float = 2.0
    be_after_r: float = 2.0
    be_mode: str = "PARTIAL_R"  # PARTIAL_R (B) or EXTERNAL_LEVEL (B2)

    # --- Comparator entry zone (C) [R][J-U3 placeholder] ---
    retrace_min_fraction: float = 0.25
    retrace_window_candles: int = 36       # retracement within 3h [G]
    comparator_min_stop_atr_15m: float = 0.25
    comparator_max_stop_atr_1h: float = 1.0

    # --- Sessions (Brisbane) [A][J-U10] ---
    asia_entry_start: tuple = (9, 15)      # 09:00 open + 15m settle
    asia_entry_end: tuple = (17, 0)        # Asia entries end (settle gap)
    # Phase 2 (14 Dec 2026, Andy): London entries for A/B/B2 too.
    london_entry_start: tuple = (18, 0)    # London open
    london_entry_end: tuple = (0, 30)      # London entries end
    # NY A+ only (Andy, 14 Dec 2026 23:56): entries 00:45-07:00
    # Brisbane (15m settle after 00:30 NY open) ONLY if A+ setup:
    # all normal gates PLUS >=2 of second sweep, stacked DOL>=3,
    # BOS-confirmed, planned RR>=2.5, origin zone present.
    ny_entry_start: tuple = (0, 45)
    ny_entry_end: tuple = (7, 0)
    ny_a_plus_min_criteria: int = 2
    # Andy 19 Dec 2026 09:01: pause NY entries (week: NY A+ 0/2,
    # -2.10R vs Asia+London +0.97R on A); keep logging NY_PAUSED
    # audits with plan levels + A+ score for Saturday scoring.
    ny_entries_paused: bool = True
    # Andy 20 Dec 2026 12:34 (pre-freeze decision, clock starts
    # Mon 21 Dec): pause NEW entries for Thu 24 & Thu 31 Dec
    # London sessions only (18:00-00:30 Brisbane, thin holiday
    # trade / frozen-over-Christmas risk); would-be setups audit
    # HOLIDAY_PAUSED with plan levels, scored separately, never
    # in the successful-month sample. All else frozen as-is.
    holiday_paused_london_dates: tuple = ("2026-12-24", "2026-12-31")
    ny_a_plus_min_rr: float = 2.5
    comparator_asia_end: tuple = (17, 45)
    comparator_london_start: tuple = (18, 15)
    comparator_london_end: tuple = (0, 15)

    # --- Risk / caps plumbing [J-U7 placeholders] ---
    risk_percent: float = 1.0
    # Andy 17 Dec 2026 01:01: no cap on number of trades; city may
    # take as many A+ setups as it sees.  Instead max 2 LOSSES/day
    # (entry events, variants deduped; loss = outcome_r <= -0.5,
    # so breakeven stops ~-0.05R do not count), then done for day.
    max_trades_per_day: int = 999
    # Andy 18 Dec 2026 10:01 (voice): replace max-2-losses with a
    # daily NET stop for breathing room: trading day 09:00-09:00
    # Brisbane, net realised R (entry events deduped A/B/B2 once
    # on Variant A basis, C/D separate, wins offset losses)
    # <= -3.0 stops new entries (DAILY_NET_STOP).  4-loss sanity
    # backstop only (3 full losses = -3.15R trips net stop first).
    max_losses_per_day: int = 4
    loss_threshold_r: float = -0.5
    daily_net_stop_r: float = -3.0
    trading_day_start_hour: int = 9
    # Andy 17 Dec 2026 08:56: inherited 60-min cooldown and no-flip
    # removed (cooldown blocked NYPM High short triggers 00:55/01:00
    # today; no-flip could block a genuine reversal).  Max-2-losses
    # and the variant/A+ gates are the filters now.
    cooldown_minutes: int = 0
    no_flip_enabled: bool = False
    daily_loss_limit_r: float = -999.0  # superseded 18 Dec by daily net stop

    # News sit-out (Andy's standing rule).
    news_before_minutes: int = 30
    news_after_minutes: int = 15

    # Entry freshness plumbing (scales with evaluator cadence).
    trigger_fresh_minutes: int = 10
    # Phase 2 1m retrace entry (Andy 14 Dec 21:37).
    retrace_leg_min_points: float = 15.0  # leg beyond origin first (was 25; Andy 14 Dec 23:59)
    andy_retrace_min_fraction: float = 0.20  # was 0.25 shared w/ C
    trigger_body_ratio: float = 0.50  # 1m reversal candle body/range
    trigger_body_expansion: float = 1.00  # 1m body vs avg 1m body
    displacement_required: bool = True  # gate kept; dials loosened instead (replay: optional gate added repeats)
    sweep_min_depth_points: float = 5.0  # sweep must trade >=5pts beyond level (14 Dec replay: sideways touch depth 0 = junk)
    entry_fresh_minutes: int = 35  # retrospective 1m catch-up window
    no_chase_r: float = 0.25

    # --- Variant D continuation trigger (Andy 17 Dec 2026) ---
    # Numeric thresholds from ICT-guide consensus (James/Brad
    # publish none; see continuation-variant-research-2026-12-17).
    # Deliberately stricter than the loose retrace displacement.
    cont_body_ratio: float = 0.65        # body >= 65% of range
    cont_body_expansion: float = 1.80    # body >= 1.8x avg body(10)
    cont_close_outer_fraction: float = 0.20  # close in outer 20%
    cont_bos_origin_points: float = 25.0  # or BOS beyond swing
    cont_no_retrace_fraction: float = 0.20  # >=20% retrace -> A owns it
    cont_entry_fresh_minutes: int = 15   # entry <=15m after disp close
    cont_stop_buffer_points: float = 10.0  # beyond displacement extreme
    cont_max_travelled_fraction: float = 0.60  # origin->target travelled
    cont_max_leg_adr_fraction: float = 0.25   # leg <= 0.25x ADR20

    # --- Bias compass (Andy 17 Dec 2026 18:48, voice) ---
    # Bias is a compass, not a hard gate: daily/hourly bias long
    # -> city looks for longs; flipped short -> looks for shorts;
    # bigger moves follow the bias.  Bias-aligned and neutral
    # setups are unchanged (RR>=2).  A counter-bias setup
    # (combined 1H/4H trend AGAINST the entry) must earn the
    # dive with a stronger grade: planned RR>=3.0 AND at least
    # one of second sweep / stacked DOL>=3 / BOS-confirmed.
    # Counter-bias weak setups audit BIAS_COUNTER_WEAK with plan
    # levels (scoreable Saturday), no entry.  Applies to Andy
    # variants A/B/B2/D; comparator C stays pure R8, unchanged.
    counter_bias_min_rr: float = 3.0
    counter_bias_min_stacked: int = 3
    # Andy 22 Dec 2026 09:39: Variant F has NO RR rule at all --
    # "F shouldn't have a 1:2 rule. It should have the freedom to
    # set a limit at key level inside 15m FVG and have stop at
    # the other end up the FVG gap and take profit at next key
    # level. With the +1R stop lock."  F is therefore exempt
    # from the counter-bias RR>=3 component too (it would
    # re-impose an RR bar); counter-bias F still needs direction
    # evidence (second sweep / stacked DOL>=3 / BOS).  Compass,
    # sessions, NY/holiday pause, news, daily -3R unchanged.
    counter_bias_rr_exempt: bool = False
    # Variant G only (Andy 22 Dec 2026 evening): session score
    # >=3 IS the bias evidence; the HTF compass would block the
    # exact staircase trades G exists for (22 Dec HTF long, Asia
    # bearish) and the backtest had no compass.  Compass still
    # logged on the plan, never gating G.
    bias_compass_exempt: bool = False

    # --- Session bias gate (Andy 22 Dec 2026, tweak window) ---
    # Andy: city kept hunting opposite the session (22 Dec bearish
    # Asia, city longed repeatedly; 15/17/21 Dec bullish Asia, city
    # shorted).  HTF gate tested and rejected by Andy.  Session
    # bias = 5 votes from closed 15m candles since session open
    # (Asia 09:00 / London 18:00 Brisbane): drive>=50pts, VWAP
    # position+slope, displacement-candle balance, range position
    # + last expansion, 15m swing structure.  Score>=+2 LONG,
    # <=-2 SHORT.  Once session is >=120m old (bias formed),
    # counter-session-bias entries audit SESSION_BIAS_COUNTER, no
    # entry; aligned/neutral/early pass.  Compass unchanged above
    # it.  Backtest Sep-21Dec post-filter improved A/D/E/F; see
    # files/asia-session-bias-fix-2026-12-22.md.  Andy variants
    # only; comparator C pure R8.
    session_bias_gate: bool = True
    session_bias_min_score: int = 2
    session_bias_min_minutes: float = 120.0
    session_bias_drive_points: float = 50.0
    # Early layer (Andy approved 22 Dec 2026 evening, tweak
    # window): from 60m, a STRONG read (|score|>=4) blocks
    # counter entries, auditing SESSION_BIAS_COUNTER_EARLY.
    # Weak 2-3 vote early reads are the opening-sweep fake --
    # counter sweep-reversal trades against them were winners
    # Sep-21Dec, so they stay ungated until 120m.  60/>=4 was
    # the only early variant helping/leaving every variant
    # (A +11.03->+14.18R, D -1.07->-0.02R, E +40.29->+44.34R,
    # F untouched; post-filter, in-sample, small counts); see
    # files/session-bias-early-gate-backtest-2026-12-22.md.
    session_bias_early_min_score: int = 4
    session_bias_early_min_minutes: float = 60.0
    # London inherits Asia bias (Andy approved 22 Dec 2026
    # evening, tweak window): London used to reset to zero at
    # 18:00 (22 Dec Asia -5, London read -1 at 19:00, -5 by
    # 20:00).  Backtest Sep-21Dec post-filter: carrying Asia
    # into London's effective score past 60m HURT every variant
    # (60-120m counter-Asia trades are winning sweep-reversals,
    # pooled +9.19R); the leak is London's first hour, where
    # counter-to-strong-Asia trades lost -11.36R pooled (27%
    # win).  So: a STRONG Asia final score (|score|>=4 at
    # 18:00) gates counter-Asia London entries for the first
    # 60m only, auditing SESSION_BIAS_COUNTER_INHERITED; from
    # 60m London's own strong read (early gate) and from 120m
    # its own >=2 read take over unchanged.  Extra blocked
    # Sep-21Dec: A 7/-3.35R, D 5/-3.25R, E 10/-4.76R, F 0 --
    # kept A +15.42->+18.77R, D -0.02->+3.23R, E
    # +46.87->+51.63R, F unchanged (corrected after-midnight
    # baseline; in-sample, small counts).  A decayed carry
    # (half Asia final, capped +-2.5, linear to zero at 240m)
    # and effective score are logged on every London plan/
    # audit for Saturday scoring but do not gate.  See
    # files/london-inherits-asia-bias-2026-12-22.md.
    session_bias_inherit_gate: bool = True
    session_bias_inherit_min_asia_score: int = 4
    session_bias_inherit_minutes: float = 60.0
    session_bias_inherit_carry_fraction: float = 0.5
    session_bias_inherit_carry_cap: float = 2.5
    session_bias_inherit_carry_horizon_minutes: float = 240.0

    # --- Extended levels + trend-day target extension ---
    # Andy 18 Dec 2026 10:33 (voice), per stale-levels design:
    # PMH/PML, PQH/PQL, ATH/ATL (available history) and round
    # numbers (500s) join the map as origins/stacked/extension
    # targets.  Normal days: next key level only, unchanged
    # (extended levels never become the nearest target).  Only
    # when day-type TREND_UP/DOWN aligns with entry AND the
    # daily-bias classifier agrees may A/B/B2/D/E aim past the
    # nearest level to the furthest mapped level clearing
    # RR>=floor, capped at trend_target_max_rr and one ADR20
    # of travel; nearest level is B2's breakeven trigger.
    # Comparator C unchanged.
    trend_extension_enabled: bool = True  # kill switch / A-B replay
    trend_target_max_rr: float = 4.0
    trend_target_max_adr_fraction: float = 1.0
    # Trend runner (Andy 18 Dec 10:34/10:36): A/B/D/E trend-aligned
    # entries take partials at each level reached — 50% of the
    # position at the first level, then 25% of the REMAINING
    # position at each next level, runner remainder keeps going
    # (B's fixed +2R partial is superseded by level partials on
    # trend-runner trades; B2 BE-only and C unchanged).  R is
    # fraction-weighted across partials + final exit.
    # entries keep aiming at the next level above/below as each
    # level is reached; stop trails breakeven first, then locks
    # the prior level.  B partials as-is, B2 BE as-is, C none.
    # Cap: trading-day end (09:00 Brisbane), max extensions,
    # ladder within 2x ADR20 of entry.
    trend_runner_max_extensions: int = 6
    trend_runner_max_adr_fraction: float = 2.0
    # FVG/displacement trailing (Andy 18 Dec 10:35): stop also
    # inches behind latest aligned 5M FVG far edge / strong
    # displacement candle extreme, buffer so a pullback INTO
    # the FVG does not stop the runner out.  FVG = trailing
    # support context only, never a target.  Ratchet only.
    trend_runner_trail_buffer_points: float = 10.0

    # --- Two-stage Asia entry + runner upgrade (Andy 18 Dec
    # 11:47, asia-early-bias-design Option 4): Asia 09:15-13:00
    # setup valid except RR-to-nearest in [1.0, floor) may enter
    # provisionally level-to-level if an extended level clears
    # RR>=floor within 0.5xADR20 and early bias is not strongly
    # against (bias vote >=-1 signed, compass not AGAINST,
    # overnight net not >=0.1xADR against). 50% partial at
    # nearest + BE; runner half continues only if TREND+bias
    # (or provisional P2) confirms while open, else remainder
    # closes at nearest. Kill if unconfirmed entries drag.
    two_stage_enabled: bool = True
    two_stage_asia_end: tuple = (13, 0)
    two_stage_min_nearest_rr: float = 1.0
    two_stage_max_adr_fraction: float = 0.5
    two_stage_veto_vote: int = -1
    two_stage_overnight_veto_adr: float = 0.1

    # --- Variant F FVG-at-key-level limit (Andy 21 Dec 2026
    # 23:46-23:57, ceiling raised to 7, own tower): 15M FVG
    # crossing a key level -> pending limit AT that level in
    # bias direction; price retraces into level = fill; stop
    # beyond far edge of FVG + buffer; target NEXT closest key
    # level (FVG never a target); 15/80 stop floor/cap.
    # RR floor REMOVED for F only (Andy 22 Dec 2026 09:39, see
    # counter_bias_rr_exempt): planned RR may be <2 (e.g. NYPM
    # High 27941 -> ROUND 28000 = 1.73R, 22 Dec Asia).
    # Trailing "not too scared but not too greedy" (Andy):
    # no trail before +1R, breakeven at +1R, then trail behind
    # most recent 15M swing / passed key level minus buffer,
    # tightening only. Full position, no partials, no trend
    # extension/runner, no two-stage. Judged separately; the
    # successful-month bar stays Variant A, dials frozen.
    # Andy 22 Dec 2026 09:43 chart: stop AT the other end of
    # the FVG, no buffer (entry NYPM High ~27941, stop 27914,
    # 27pts, target 28000 = 2.19R; our old far-edge+5 stop
    # 27907.6 widened risk to 33.85pts / 1.73R).  Exact edge.
    fvg_limit_stop_buffer_points: float = 0.0
    fvg_limit_min_excursion_points: float = 15.0
    fvg_limit_max_pending_hours: float = 12.0
    fvg_trail_be_r: float = 1.0
    fvg_trail_buffer_points: float = 10.0

    # --- +1R stop-lock (Andy 22 Dec 2026 00:19, approved
    # 00:20 knowing it breaks the 21 Dec freeze): once a 5M
    # candle CLOSES past +1R, stop locks AT +1R (profit
    # floor, not breakeven) from the next candle.  Floor
    # only: runner/F mechanisms may tighten past it, never
    # loosen it.  Andy 22 Dec 00:20: tweak window to 31 Dec
    # 2026, freeze + successful-month clock start 1 Jan
    # 2027, bar terms unchanged.
    # Allocation (Andy 22 Dec 01:49, all-variants backtest):
    # lock KEPT where it benefited (A/D/E/F), REMOVED where
    # it hurt (B/B2/C return to pre-lock management).
    plus1r_lock_r: float = 1.0
    plus1r_lock_enabled: bool = True

    # --- Variant G session-aligned displacement continuation
    # (Andy 22 Dec 2026 evening, tweak window, own tower):
    # 22 Dec city took one short on a waterfall day -- A/B/E
    # geometry died on stop-width/2R, D retraced, F expired.
    # G rides the staircase: strict 5M displacement close
    # (cont_* dials + body>=25pts), NO sweep origin required,
    # only when session-bias score >=3 in direction and
    # session >=60m, stop displacement extreme +10 (width
    # 15-80 else reject), target PDH/PDL, RR>=1.5, +1R lock
    # on, 30m cooldown, one open, daily -3R counted
    # separately, NY/holiday pauses apply.  Backtest
    # Sep-21Dec: n=97, 45.4% win, +21.74R, PF 1.39,
    # ex-best +11.47R, DD 22.9R, Nov -16.04R (in-sample);
    # see files/continuation-entry-solution-2026-12-22.md.
    g_min_session_score: int = 3
    g_min_session_minutes: float = 60.0
    g_min_body_points: float = 25.0


DEFAULT_R8V2_CONFIG = R8V2Config()

VARIANTS = {
    "V2.1-A": DEFAULT_R8V2_CONFIG,
    "V2.1-B": replace(
        DEFAULT_R8V2_CONFIG, variant="V2.1-B", partial_fraction=0.5,
        plus1r_lock_enabled=False),  # lock hurt B in backtest
    "V2.1-B2": replace(
        DEFAULT_R8V2_CONFIG, variant="V2.1-B2",
        be_mode="EXTERNAL_LEVEL",
        plus1r_lock_enabled=False),  # lock clipped B2 runners
    "V2.1-C": replace(
        DEFAULT_R8V2_CONFIG, variant="V2.1-C", kind="COMPARATOR",
        target_mode="FIXED_R", min_planned_rr=0.0,
        plus1r_lock_enabled=False),  # 1:1 exits first; clean off
    "V2.1-D": replace(
        DEFAULT_R8V2_CONFIG, variant="V2.1-D",
        entry_style="CONTINUATION"),
    # Andy 18 Dec 2026 10:12 voice: Variant E tight-stop test,
    # ceiling raised to 6. Same entries/triggers/sessions/compass/
    # net-3R as A; stop beyond retrace extreme +10 (floor15 cap80)
    # instead of sweep peak +15, so trades A blocks on stop width
    # can fit RR>=2 to next key level. Judged separately, bar=A.
    "V2.1-E": replace(
        DEFAULT_R8V2_CONFIG, variant="V2.1-E",
        stop_anchor="RETRACE_EXTREME"),
    # Andy 21 Dec 2026 23:57: Variant F earns a tower now.
    "V2.1-F": replace(
        DEFAULT_R8V2_CONFIG, variant="V2.1-F",
        entry_style="FVG_LIMIT",
        min_planned_rr=0.0, short_min_planned_rr=0.0,
        counter_bias_rr_exempt=True),  # no RR rule (Andy 22 Dec)
    # Andy 22 Dec 2026 evening: Variant G, staircase rider.
    "V2.1-G": replace(
        DEFAULT_R8V2_CONFIG, variant="V2.1-G",
        entry_style="SESSION_CONTINUATION",
        min_planned_rr=1.5, short_min_planned_rr=1.5,
        cooldown_minutes=30,
        bias_compass_exempt=True),
}
