"""Pure-R8 v2.1 engine — Andy-primary structure x R8 discipline.

Andy approved v2.1 as designed Sat 12 Dec 2026
(files/r8-v2-design/r8-v2-design.md).  Shadow logging only: this
engine emits shadow trade plans / audit events; it never records a
demo trade and the shadow itself starts only after the dial freeze
(Sun 13 Dec masterclass) and Andy's explicit go (``shadow_on``).

Variants (agents.r8v2_config.VARIANTS, pre-registered, never pooled):
  V2.1-A  Andy structure, full position to DOL, no management.
  V2.1-B  Same entries, 50% partial at +2R, BE after +2R, runner.
  V2.1-C  Pure-R8 comparator: sweep, 5M displacement, most-recent
          unfilled 5M FVG retracement >=25%, displacement trigger,
          stop beyond sweep extreme, fixed 1:1, DOL >=1.2R beyond,
          Asia+London, direction-agnostic.

Andy sequence (long primary, short higher-bar mirror; phase 2
continuation model, Andy 14 Dec 2026 21:32):
  sweep of a key level (Asia H/L, PDH/PDL, NYAM/NYPM, session
  H/L) flagged + reclaimed -> enter at the sweep on the
  reversal/continuation candle (first 5M displacement close
  back beyond the swept level) -> stop beyond sweep extreme
  (15pt floor / 80pt cap) -> target nearest edge of the opposing
  DOL cluster, minimum planned RR 2.0R (short mirror 3.0R, max
  1/day).  Origin-zone presence logged only; FVG never target.
  Entries Asia 09:15-17:00 + London 18:00-00:30 Brisbane
  (phase 2, Andy 14 Dec 2026; was Asia-only with London audit).  Caps/cooldown/no-flip/news sit-out per
  design; guards arrive via context (journal-derived in shadow).

Stateless: rebuilt from closed candles each evaluation; the trigger
is the last closed 5M candle and must be the first displacement
beyond the zone midpoint, so re-evaluation cannot re-emit a setup.
No lookahead: origins/zones use only candles closed before the
sweep, targets only levels known at the trigger.
"""

from __future__ import annotations

from datetime import datetime, time as dtime, timedelta
from zoneinfo import ZoneInfo

from agents.dol_map import build_dol_map
from agents.fvg_detector import detect_fvgs
from agents.key_level_engine import calculate_atr
from agents.magnets import closed_candles, parse_candle_time, snapshot_now
from agents.r8v2_config import DEFAULT_R8V2_CONFIG, SHADOW_PHASE

BRISBANE = ZoneInfo("Australia/Brisbane")

_ORIGIN_PRIORITY = {
    "ASIA LOW": 0, "ASIA HIGH": 0, "PDL": 1, "PDH": 1,
    "NYAM LOW": 2, "NYAM HIGH": 2, "NYPM LOW": 3, "NYPM HIGH": 3,
    "RTH LOW": 4, "RTH HIGH": 4,
}


def _f(value, default=None):
    try:
        return default if value is None else float(value)
    except (TypeError, ValueError):
        return default


def is_displacement(candles, index, sign, config):
    """5M displacement candle in ``sign`` direction [J-U1 placeholder].

    Body >= body_ratio of range and >= expansion x average body of
    the prior ``displacement_lookback`` candles, closing in direction.
    """
    if index < 1 or index >= len(candles):
        return False
    candle = candles[index]
    body = sign * (candle["close"] - candle["open"])
    candle_range = candle["high"] - candle["low"]
    if body <= 0 or candle_range <= 0:
        return False
    if body / candle_range < config.displacement_body_ratio:
        return False
    prior = candles[max(0, index - config.displacement_lookback):index]
    if not prior:
        return False
    avg_body = sum(abs(c["close"] - c["open"]) for c in prior) / len(prior)
    return avg_body > 0 and body >= config.displacement_body_expansion * avg_body


def _ema(values, period):
    if not values:
        return None
    k = 2.0 / (period + 1)
    ema = values[0]
    for value in values[1:]:
        ema = value * k + ema * (1 - k)
    return ema


def _ema_series(values, period):
    if not values:
        return []
    k = 2.0 / (period + 1)
    out = [values[0]]
    for value in values[1:]:
        out.append(value * k + out[-1] * (1 - k))
    return out


_KEY_PREFIXES = ("ASIA", "PD", "PW")
_EXTENDED_PREFIXES = ("PM", "PQ", "ATH", "ATL", "ROUND")


def select_trend_target(candidates, entry, width, sign, floor,
                        max_rr, adr20, max_adr_fraction):
    """Furthest mapped level clearing RR floor within caps.

    candidates: [(label, price)] beyond entry, nearest first.
    Returns (label, price) or None.  Caps (Andy 18 Dec design):
    planned RR <= max_rr and travel <= max_adr_fraction x ADR20
    when ADR20 known — extension aims through levels on trend
    days, it does not chase blue sky.
    """
    best = None
    fallback = None
    for label, price in candidates:
        distance = sign * (price - entry)
        if distance <= 0 or not width:
            continue
        rr = distance / width
        if rr < floor:
            continue
        if adr20 and distance > max_adr_fraction * adr20:
            continue
        if fallback is None:
            fallback = (label, price)
        if rr <= max_rr:
            best = (label, price)  # nearest-first: last qualifying
    # Tight stops (E) can make the first clearing level >max_rr
    # (17 Dec Asia long: ROUND 26,500 = 4.9R on a 35pt stop);
    # the ADR travel cap is the anti-chase guard, so fall back
    # to the nearest clearing level rather than blocking.
    return best or fallback


class _Engine:
    def __init__(self, snapshot, context, config):
        self.snapshot = snapshot if isinstance(snapshot, dict) else {}
        self.context = context or {}
        self.config = config
        self.now = snapshot_now(snapshot, self.context.get("now"))
        self.c5 = self._closed(self.snapshot.get("5M") or [], "5M")
        self.c1m = self._closed(
            self.snapshot.get("1M") or self.snapshot.get("M1") or [], "1M")
        self.c15 = self._closed(
            self.snapshot.get("15M") or self.snapshot.get("M15") or [], "15M")
        self.c1h = self._closed(self.snapshot.get("1H") or [], "1H")
        self.c4h = self._closed(self.snapshot.get("4H") or [], "4H")
        self.daily = self._closed(self.snapshot.get("Daily") or [], "Daily")
        self.atr15 = self.context.get("atr15") or \
            calculate_atr(self.c15) or calculate_atr(self.c5) * 1.7
        self.atr1h = self.context.get("atr1h") or calculate_atr(self.c1h)
        self.trigger = self.c5[-1] if self.c5 else None
        self.t = len(self.c5) - 1
        current = self.snapshot.get("current_price")
        self.current_bid = _f(current.get("bid")) if isinstance(current, dict) \
            else _f(current)
        self.current_ask = _f(current.get("ask")) if isinstance(current, dict) \
            else self.current_bid
        spread = _f(current.get("spread")) if isinstance(current, dict) else None
        if spread is None and self.trigger is not None:
            spread = _f(self.trigger.get("ask_close"), 0) - \
                _f(self.trigger.get("bid_close"), 0)
        self.spread = spread if spread and spread > 0 else 2.0
        self._dol_map = self.context.get("dol_map")
        self.audit = []
        self._origins_cache = {}
        self._window_cache = {}
        self._disp_flags = self._displacement_flags()
        self._fvgs_1h = self._precompute_fvgs(self.c1h[-200:])
        self._fvgs_15m = self._precompute_fvgs(self.c15[-400:])
        self._prior_daily_cache = None
        self._research_context_cache = {}
        self._asia_prefix = None
        self._volume_profile_cache = None
        self._volume_profile_computed = False
        # Session day: London after midnight belongs to the prior
        # Asia session day.
        if self.trigger is not None and self.trigger.get("_start") is not None:
            local = self.trigger["_close_time"].astimezone(BRISBANE)
            self.session_day = local.date() if local.time() >= dtime(7, 0) \
                else local.date() - timedelta(days=1)
            self.trigger_local = local
        else:
            self.session_day = None
            self.trigger_local = None

    def _closed(self, rows, timeframe):
        """Closed candles; fast path for pre-normalised replay rows
        carrying _start/_close_time (still filtered to <= now)."""
        if rows and isinstance(rows[-1], dict) \
                and rows[-1].get("_close_time") is not None \
                and rows[-1].get("_start") is not None:
            return [r for r in rows
                    if r.get("_close_time") is not None
                    and r["_close_time"] <= self.now
                    and r.get("complete") is not False]
        return closed_candles(rows, timeframe, self.now)

    # -- level construction (as-of, closed candles only) -------------

    def _window_extreme(self, day, start_t, end_t, sign, before=None):
        key = (day, start_t, end_t, sign, before)
        if key in self._window_cache:
            return self._window_cache[key]
        result = self._window_extreme_uncached(day, start_t, end_t, sign,
                                               before)
        self._window_cache[key] = result
        return result

    def _window_extreme_uncached(self, day, start_t, end_t, sign,
                                 before=None):
        start = datetime.combine(day, start_t, tzinfo=BRISBANE)
        end = datetime.combine(day, end_t, tzinfo=BRISBANE)
        rows = [
            c for c in self.c5
            if c.get("_start") is not None
            and start <= c["_start"] < end
            and (before is None or c["_start"] < before)
        ]
        if not rows:
            return None
        return min(c["low"] for c in rows) if sign > 0 \
            else max(c["high"] for c in rows)

    def _prior_daily(self):
        if self._prior_daily_cache is None:
            self._prior_daily_cache = [
                c for c in self.daily
                if c.get("_start") is not None
                and c["_start"].astimezone(BRISBANE).date()
                < self.session_day
            ]
        return self._prior_daily_cache

    def _displacement_flags(self):
        cfg = self.config
        flags = {1: [False] * len(self.c5), -1: [False] * len(self.c5)}
        bodies = [abs(c["close"] - c["open"]) for c in self.c5]
        for i in range(1, len(self.c5)):
            candle = self.c5[i]
            candle_range = candle["high"] - candle["low"]
            if candle_range <= 0:
                continue
            prior = bodies[max(0, i - cfg.displacement_lookback):i]
            if not prior:
                continue
            avg_body = sum(prior) / len(prior)
            if avg_body <= 0:
                continue
            for sign in (1, -1):
                body = sign * (candle["close"] - candle["open"])
                flags[sign][i] = (
                    body > 0
                    and body / candle_range >= cfg.displacement_body_ratio
                    and body >= cfg.displacement_body_expansion * avg_body)
        return flags

    def _disp_at(self, index, sign):
        return 0 <= index < len(self.c5) and self._disp_flags[sign][index]

    def _precompute_fvgs(self, rows):
        out = []
        for fvg in detect_fvgs(rows):
            index = fvg["candle"] - 1
            lower, upper = fvg["lower_bound"], fvg["upper_bound"]
            bullish = fvg["type"] == "BULLISH_FVG"
            fill_close = None
            for candle in rows[index + 1:]:
                if (candle["close"] < lower if bullish
                        else candle["close"] > upper):
                    fill_close = candle["_close_time"]
                    break
            out.append({
                "type": fvg["type"], "lower": lower, "upper": upper,
                "size": fvg["size"],
                "formed_close": rows[index]["_close_time"],
                "fill_close": fill_close,
            })
        return out

    def origins(self, sign, sweep_start):
        """Marked origin levels known before the sweep candle."""
        key = (sign, sweep_start)
        if key not in self._origins_cache:
            self._origins_cache[key] = self._origins_uncached(
                sign, sweep_start)
        return self._origins_cache[key]

    def _asia_extreme_before(self, sign, sweep_start):
        if self._asia_prefix is None:
            start = datetime.combine(
                self.session_day, dtime(9, 0), tzinfo=BRISBANE)
            end = datetime.combine(
                self.session_day, dtime(18, 0), tzinfo=BRISBANE)
            rows = [c for c in self.c5
                    if c.get("_start") is not None
                    and start <= c["_start"] < end]
            prefix = []
            low = high = None
            for candle in rows:
                low = candle["low"] if low is None else min(low, candle["low"])
                high = candle["high"] if high is None \
                    else max(high, candle["high"])
                prefix.append((candle["_start"], low, high))
            self._asia_prefix = prefix
        result = None
        for start, low, high in self._asia_prefix:
            if start >= sweep_start:
                break
            result = low if sign > 0 else high
        return result

    def _origins_uncached(self, sign, sweep_start):
        day = self.session_day
        side = "LOW" if sign > 0 else "HIGH"
        found = []
        asia = self._asia_extreme_before(sign, sweep_start)
        if asia is not None:
            found.append((f"ASIA {side}", asia))
        prior = self._prior_daily()
        if prior:
            last = prior[-1]
            found.append((f"PD{'L' if sign > 0 else 'H'}",
                          last["low"] if sign > 0 else last["high"]))
        for label, start_t, end_t in (
                ("NYAM", dtime(0, 30), dtime(3, 30)),
                ("NYPM", dtime(3, 30), dtime(7, 0)),
                ("RTH", dtime(0, 30), dtime(7, 0))):
            window_end = datetime.combine(day, end_t, tzinfo=BRISBANE)
            price = self._window_extreme(
                day, start_t, end_t, sign,
                before=None if sweep_start >= window_end else sweep_start)
            if price is not None:
                found.append((f"{label} {side}", price))
        # Extended origins (Andy 18 Dec): PM/PQ/ATH/ATL from prior
        # daily + round numbers, known before any sweep.  Priority
        # below session/PD/NY origins (dedupe keeps those labels).
        if prior and self.config.trend_extension_enabled:
            def _period(rows):
                return (max(c["high"] for c in rows),
                        min(c["low"] for c in rows)) if rows else (None, None)
            dated_prior = [
                (c["_start"].astimezone(BRISBANE).date(), c)
                for c in prior]
            month_start = day.replace(day=1)
            pm_end = month_start - timedelta(days=1)
            pm_start = pm_end.replace(day=1)
            q_start = day.replace(
                month=((day.month - 1) // 3) * 3 + 1, day=1)
            pq_end = q_start - timedelta(days=1)
            pq_start = pq_end.replace(
                month=((pq_end.month - 1) // 3) * 3 + 1, day=1)
            for label, rows in (
                    ("PM", [c for d, c in dated_prior
                            if pm_start <= d <= pm_end]),
                    ("PQ", [c for d, c in dated_prior
                            if pq_start <= d <= pq_end]),
                    ("AT", prior)):
                high, low = _period(rows)
                price = low if sign > 0 else high
                if price is not None:
                    name = ("ATL" if sign > 0 else "ATH") \
                        if label == "AT" else \
                        f"{label}{'L' if sign > 0 else 'H'}"
                    found.append((name, price))
        # Round-number origin on the swept side, nearest two.
        reference = origin_ref = None
        sweep_rows = [c for c in self.c5
                      if c.get("_start") is not None
                      and c["_start"] < sweep_start] \
            if self.config.trend_extension_enabled else []
        if sweep_rows:
            reference = sweep_rows[-1]["close"]
            base = int(reference // 500) * 500
            rounds = [float(base + off)
                      for off in range(-1500, 2000, 500)]
            side_rounds = [r for r in rounds
                           if (r < reference if sign > 0
                               else r > reference)]
            side_rounds.sort(key=lambda r: abs(r - reference))
            for r in side_rounds[:2]:
                found.append((f"ROUND {r:,.0f}", r))
        # Dedupe near-identical prices, keeping the priority label.
        found.sort(key=lambda item: _ORIGIN_PRIORITY.get(item[0], 9))
        unique = []
        for label, price in found:
            if any(abs(price - kept[1]) <= 1.0 for kept in unique):
                continue
            unique.append((label, price))
        return [{"label": label, "price": price} for label, price in unique]

    def _zone_from(self, fvgs, timeframe, sign, origin_price,
                   sweep_start):
        """Most recent unfilled FVG overlapping the origin."""
        tolerance = self.config.zone_overlap_atr_15m * self.atr15
        wanted = "BULLISH_FVG" if sign > 0 else "BEARISH_FVG"
        best = None
        for fvg in fvgs:
            if fvg["type"] != wanted:
                continue
            if fvg["formed_close"] is None \
                    or fvg["formed_close"] > sweep_start:
                continue
            if fvg["fill_close"] is not None \
                    and fvg["fill_close"] <= sweep_start:
                continue  # filled before the sweep
            if not (fvg["lower"] - tolerance <= origin_price
                    <= fvg["upper"] + tolerance):
                continue
            best = {
                "timeframe": timeframe,
                "grade": timeframe,
                "lower": fvg["lower"], "upper": fvg["upper"],
                "midpoint": (fvg["lower"] + fvg["upper"]) / 2.0,
                "size": fvg["size"],
                "formed_at": fvg["formed_close"].isoformat(),
            }
        return best

    def zone_entry(self, sign, origin_price, sweep_start):
        """Phase 2 zone: unfilled 1H FVG overlapping origin, else
        unfilled 15M FVG overlapping origin (1H graded higher)."""
        return (self._zone_from(self._fvgs_1h, "1H", sign,
                                origin_price, sweep_start)
                or self._zone_from(self._fvgs_15m, "15M", sign,
                                   origin_price, sweep_start))

    def dol_candidates(self, sign, entry, include_extended=False):
        """Opposing-liquidity candidates beyond entry (label, price)."""
        day = self.session_day
        side = "HIGH" if sign > 0 else "LOW"
        trigger_start = self.trigger["_start"]
        found = []
        asia = self._window_extreme(
            day, dtime(9, 0), dtime(18, 0), -sign, before=trigger_start)
        if asia is not None:
            found.append((f"ASIA {side}", asia))
        prior = self._prior_daily()
        if prior:
            last = prior[-1]
            found.append((f"PD{'H' if sign > 0 else 'L'}",
                          last["high"] if sign > 0 else last["low"]))
            monday = day - timedelta(days=day.weekday())
            prior_week = [
                c for c in prior
                if monday - timedelta(days=7)
                <= c["_start"].astimezone(BRISBANE).date() < monday
            ]
            if len(prior_week) >= 3:
                found.append((
                    f"PW{'H' if sign > 0 else 'L'}",
                    max(c["high"] for c in prior_week) if sign > 0
                    else min(c["low"] for c in prior_week)))
        if self._dol_map is None:
            self._dol_map = build_dol_map(
                self.snapshot, now=self.now, config=self.config)
        for level in (self._dol_map or {}).get("levels") or []:
            if level.get("side") != side or not level.get("untapped"):
                continue
            kinds = ("SWING", "EQ", "EXTENDED", "ROUND") \
                if include_extended else ("SWING", "EQ")
            if level.get("kind") not in kinds:
                continue
            found.append((level["label"], level["price"]))
        beyond = [
            (label, price) for label, price in found
            if sign * (price - entry) > 0
        ]
        beyond.sort(key=lambda item: sign * item[1])
        return beyond

    def dol_cluster_target(self, sign, entry):
        """Nearest edge of the opposing DOL cluster + cluster labels."""
        candidates = self.dol_candidates(sign, entry)
        if not candidates:
            return None, []
        nearest_label, nearest = candidates[0]
        tolerance = self.config.cluster_tolerance_atr_1h * self.atr1h
        cluster = [
            label for label, price in candidates
            if abs(price - nearest) <= tolerance
        ]
        return (nearest_label, nearest), cluster

    def _trend_aligned(self, sign, entry):
        """(aligned, day_type_label, daily_bias) for extension gate.

        Only TREND_UP/DOWN in entry direction AND daily-bias
        classifier agreeing (Andy 18 Dec).  Cached per sign.
        """
        cache = getattr(self, "_trend_aligned_cache", None)
        if cache is None:
            cache = self._trend_aligned_cache = {}
        if sign not in cache:
            vd = self._vwap_daytype_context(sign, entry)
            day_label = ((vd.get("day_type") or {}).get("label")
                         if vd.get("available") else None)
            bias = ((vd.get("daily_bias") or {}).get("bias")
                    if vd.get("available") else None)
            aligned = (
                day_label == ("TREND_UP" if sign > 0 else "TREND_DOWN")
                and bias == ("LONG" if sign > 0 else "SHORT"))
            cache[sign] = (aligned, day_label, bias)
        return cache[sign]

    def _two_stage_veto(self, sign, entry, adr20):
        """Early-bias veto (design Option 4): vote, compass,
        overnight. Returns (vetoed, detail dict)."""
        cfg=self.config
        vd=self._vwap_daytype_context(sign, entry)
        vote=((vd.get("daily_bias") or {}).get("vote_total")
              if vd.get("available") else None)
        combined=self._combined_trend(sign, entry, entry)
        agreement=combined.get("combined_agreement")
        overnight=None
        if self.session_day is not None:
            start=datetime.combine(self.session_day-timedelta(days=1),
                dtime(18,0),tzinfo=BRISBANE)
            end=datetime.combine(self.session_day,dtime(7,0),tzinfo=BRISBANE)
            rows=[c for c in self.c5 if start<=c["_start"]<end]
            if len(rows)>=2:
                overnight=rows[-1]["close"]-rows[0]["open"]
        reasons=[]
        if vote is not None and sign*vote < cfg.two_stage_veto_vote:
            reasons.append(f"bias vote {vote}")
        if agreement=="AGAINST":
            reasons.append("compass AGAINST")
        if overnight is not None and adr20 and \
                sign*overnight < -cfg.two_stage_overnight_veto_adr*adr20:
            reasons.append(f"overnight {overnight:.0f}pts against")
        return bool(reasons), {"bias_vote":vote,
            "compass_agreement":agreement,
            "overnight_net_points":overnight,
            "veto_reasons":reasons}

    def _select_target(self, sign, entry, width, trigger_time=None):
        """(dol_label, target, info) or (None, None, info).

        Normal days: next key level only (ASIA/PD/PW), extended
        levels never become nearest.  Trend+bias aligned: furthest
        mapped level (key + extended) clearing the RR floor
        within caps; nearest key level logged as breakeven point.
        No key level at all: nearest extended level (blue-sky
        mend) so NO_DOL only when the map is truly empty.
        """
        cfg = self.config
        floor = cfg.min_planned_rr if sign > 0 \
            else cfg.short_min_planned_rr
        candidates = self.dol_candidates(
            sign, entry,
            include_extended=cfg.trend_extension_enabled)
        key_levels = [(label, price) for label, price in candidates
                      if label.startswith(_KEY_PREFIXES)]
        extended = [(label, price) for label, price in candidates
                    if label.startswith(_EXTENDED_PREFIXES)]
        info = {"trend_target_extended": False,
                "nearest_level": None, "day_type": None,
                "daily_bias": None, "floor": floor,
                "trend_aligned": False, "runner_levels": [],
                "two_stage": None}
        if not key_levels and not extended:
            return None, None, info
        nearest = key_levels[0] if key_levels else extended[0]
        info["nearest_level"] = {"label": nearest[0],
                                 "price": nearest[1]}
        aligned, day_label, bias = self._trend_aligned(sign, entry) \
            if cfg.trend_extension_enabled else (False, None, None)
        info["day_type"] = day_label
        info["daily_bias"] = bias
        info["trend_aligned"] = aligned
        if aligned:
            adr20 = self._daily_stats().get("adr20")
            pool = sorted(key_levels + extended,
                          key=lambda item: sign * item[1])
            ladder = []
            for label, price in pool:
                if adr20 and sign * (price - entry) > \
                        cfg.trend_runner_max_adr_fraction * adr20:
                    continue
                if any(abs(price - kept["price"]) <= 5.0
                       for kept in ladder):
                    continue
                ladder.append({"label": label, "price": price})
            info["runner_levels"] = ladder[
                :cfg.trend_runner_max_extensions + 1]
        if aligned and width:
            pool = sorted(key_levels + extended,
                          key=lambda item: sign * item[1])
            chosen = select_trend_target(
                pool, entry, width, sign, floor,
                cfg.trend_target_max_rr,
                self._daily_stats().get("adr20"),
                cfg.trend_target_max_adr_fraction)
            if chosen and sign * (chosen[1] - nearest[1]) > 0:
                info["trend_target_extended"] = True
                return chosen[0], chosen[1], info
            if chosen:
                return chosen[0], chosen[1], info
        # Two-stage Asia provisional (Andy 18 Dec 11:47): RR to
        # nearest in [1.0, floor), extended clears floor within
        # 0.5xADR, Asia 09:15-13:00, early bias not strongly
        # against. Entry target stays nearest (level-to-level).
        if cfg.two_stage_enabled and cfg.kind=="ANDY" and width \
                and not aligned:
            local=(trigger_time or self.trigger["_close_time"])\
                .astimezone(BRISBANE)
            nearest_rr=abs(nearest[1]-entry)/width
            if local.weekday()<5 and dtime(*cfg.asia_entry_start)\
                    <=local.time()<dtime(*cfg.two_stage_asia_end)\
                    and cfg.two_stage_min_nearest_rr<=nearest_rr<floor:
                adr20=self._daily_stats().get("adr20")
                pool=sorted(key_levels+extended,
                            key=lambda item: sign*item[1])
                chosen=select_trend_target(
                    pool,entry,width,sign,floor,
                    cfg.trend_target_max_rr,adr20,
                    cfg.two_stage_max_adr_fraction)
                if chosen and sign*(chosen[1]-nearest[1])>0:
                    vetoed,veto=self._two_stage_veto(sign,entry,adr20)
                    ladder=[]
                    for label,price in pool:
                        if adr20 and sign*(price-entry)>\
                                cfg.trend_runner_max_adr_fraction*adr20:
                            continue
                        if any(abs(price-k["price"])<=5.0 for k in ladder):
                            continue
                        ladder.append({"label":label,"price":price})
                    info["two_stage"]={
                        "eligible": not vetoed, "vetoed": vetoed,
                        "veto": veto, "nearest_rr": nearest_rr,
                        "extended_target":{"label":chosen[0],
                                           "price":chosen[1]},
                        "extended_rr":abs(chosen[1]-entry)/width,
                        "adr20":adr20,
                        "session_open":datetime.combine(
                            local.date(),dtime(9,0),
                            tzinfo=BRISBANE).isoformat()}
                    if not vetoed:
                        info["runner_levels"]=ladder[
                            :cfg.trend_runner_max_extensions+1]
        return nearest[0], nearest[1], info

    # -- shared helpers ----------------------------------------------

    def _ny_gap_context(self, sign, entry):
        cache=getattr(self,"_ny_gap_cache",None)
        if cache is None:
            cache=self._ny_gap_cache={}
        key=(sign,round(entry or 0))
        if key not in cache:
            cache[key]=self._ny_gap_context_uncached(sign,entry)
        return cache[key]

    def _ny_gap_context_uncached(self, sign, entry):
        """Overnight NY FVG retest context (Andy 18 Dec 11:49):
        Asia usually reverses and retests gaps left untested by
        the overnight New York session. Logging only, no gate.
        NY window 00:30-07:00 Brisbane on session day; 5M FVGs;
        untested = price never traded into gap before Asia open;
        retested_in_asia = Asia candles to trigger traded in."""
        if self.session_day is None:
            return {"available": False}
        day=self.session_day
        ny_start=datetime.combine(day,dtime(0,30),tzinfo=BRISBANE)
        ny_end=datetime.combine(day,dtime(7,0),tzinfo=BRISBANE)
        asia_start=datetime.combine(day,dtime(9,0),tzinfo=BRISBANE)
        trigger_start=self.trigger["_start"] if self.trigger else asia_start
        rows=[c for c in self.c5 if ny_start<=c["_start"]<ny_end]
        gaps=[]
        for i in range(1,len(rows)-1):
            c1,c3=rows[i-1],rows[i+1]
            if c3["low"]>c1["high"]:
                gaps.append({"direction":"BULLISH","bottom":c1["high"],
                    "top":c3["low"],"formed_at":rows[i]["_start"]})
            elif c3["high"]<c1["low"]:
                gaps.append({"direction":"BEARISH","bottom":c3["high"],
                    "top":c1["low"],"formed_at":rows[i]["_start"]})
        out=[]
        for g in gaps:
            after=[c for c in self.c5
                   if g["formed_at"]<c["_start"]<asia_start]
            tested_before_asia=any(
                c["low"]<=g["top"] and c["high"]>=g["bottom"]
                for c in after)
            asia=[c for c in self.c5
                  if asia_start<=c["_start"]<=trigger_start]
            retest=[c for c in asia
                    if c["low"]<=g["top"] and c["high"]>=g["bottom"]]
            dist=(0.0 if g["bottom"]<=entry<=g["top"] else
                  min(abs(entry-g["bottom"]),abs(entry-g["top"])))
            out.append({
                "direction":g["direction"],"bottom":g["bottom"],
                "top":g["top"],"width":g["top"]-g["bottom"],
                "formed_at":g["formed_at"].isoformat(),
                "untested_before_asia":not tested_before_asia,
                "retested_in_asia":bool(retest),
                "retest_at":(retest[0]["_start"].isoformat()
                             if retest else None),
                "entry_distance_points":dist,
                "entry_in_gap":g["bottom"]<=entry<=g["top"]})
        untested=[g for g in out if g["untested_before_asia"]]
        nearest=min(untested,key=lambda g:g["entry_distance_points"],
                    default=None)
        near=bool(nearest and nearest["entry_distance_points"]<=25.0)
        retest=bool(nearest and nearest["retested_in_asia"])
        # Reversal entry: Asia retested the NY gap and entry is
        # back in the gap's direction (bounce off retest).
        reversal=bool(retest and near and nearest and
            ((nearest["direction"]=="BULLISH")==(sign>0)))
        return {"available":True,"ny_window":"00:30-07:00 Brisbane",
            "gaps_total":len(out),"untested_count":len(untested),
            "nearest_untested":nearest,"entry_near_gap":near,
            "retested_in_asia":retest,"reversal_entry":reversal,
            "gaps":untested[:10]}


    def _audit(self, reason, sign, origin=None, sweep=None, detail=None,
               planned_rr=None, entry=None, stop=None, target=None,
               trigger_time=None, ny_a_plus=None, bias_compass=None,
               session_bias=None):
        event = {
            "phase": SHADOW_PHASE,
            "variant": self.config.variant,
            "direction": "LONG" if sign > 0 else "SHORT",
            "reason": reason,
            "origin_label": (origin or {}).get("label"),
            "origin_price": (origin or {}).get("price"),
            "sweep_time": sweep["_start"].isoformat() if sweep else None,
            "trigger_time": trigger_time or self.trigger["_close_time"].isoformat(),
            "planned_rr": planned_rr,
            # Plan levels on near-misses too (logging only; added
            # 17 Dec 2026 so Saturday review can score setups the
            # max-2-losses rule blocked — would they have won or
            # kept losing — instead of only knowing they existed).
            "entry": entry,
            "stop": stop,
            "target": target,
            "detail": detail,
            # H8-H13 research context on near-misses too (logging
            # only; entry defaults to trigger close, ratios that
            # need a plan stay None when no plan exists).
            "research_factors": self._research_factors(
                sign,
                entry if entry is not None else self.trigger["close"],
                stop, target),
            # H14 PD-EQ bias context on near-misses too (logging
            # only; added 13 Dec 2026 pre-first-session).
            "pd_eq": self._pd_eq_context(
                sign,
                entry if entry is not None else self.trigger["close"]),
            # H17 macro timing on near-misses too (13 Dec blend).
            "macro_window": self._macro_context(),
            # NY A+ criteria block (Andy 14 Dec 23:56); None outside NY.
            "ny_a_plus": ny_a_plus,
            # Bias-compass verdict (Andy 17 Dec 18:48); set on
            # BIAS_COUNTER_WEAK near-misses, else None.
            "bias_compass": bias_compass,
            # Session-bias verdict (Andy 22 Dec 2026); set on
            # SESSION_BIAS_COUNTER near-misses, else None.
            "session_bias": session_bias,
            # VWAP/day-type/structure logging (Andy 17 Dec 18:53).
            "vwap_daytype": self._vwap_daytype_context(
                sign,
                entry if entry is not None else self.trigger["close"]),
            # Overnight NY gap retest (Andy 18 Dec 11:49, logging).
            "ny_gap": self._ny_gap_context(
                sign,
                entry if entry is not None else self.trigger["close"]),
        }
        key = (reason, event["direction"], event["origin_label"],
               round(event["origin_price"] or 0, 2), event["sweep_time"])
        if not any(
                (e["reason"], e["direction"], e["origin_label"],
                 round(e["origin_price"] or 0, 2), e["sweep_time"]) == key
                for e in self.audit):
            self.audit.append(event)
        return event

    def _news_paused(self, when=None):
        when_trigger = when or self.trigger["_close_time"]
        for event in self.context.get("news_events") or []:
            if not isinstance(event, dict):
                continue
            if str(event.get("impact") or "High") != "High":
                continue
            if str(event.get("country") or "USD") != "USD":
                continue
            when = parse_candle_time(
                event.get("when_utc") or event.get("when_brisbane"))
            if when is None:
                continue
            if when - timedelta(minutes=self.config.news_before_minutes) \
                    <= when_trigger <= when + timedelta(
                        minutes=self.config.news_after_minutes):
                return event.get("title") or "High-impact USD event"
        return None

    def _guard_block(self, sign, origin):
        guards = self.context.get("guards") or {}
        if guards.get("open_signal"):
            return "OPEN_SIGNAL"
        if (guards.get("opened_today") or 0) >= self.config.max_trades_per_day:
            return "MAX_TRADES_DAY"
        net_r = guards.get("daily_net_r")
        if net_r is not None and net_r <= self.config.daily_net_stop_r:
            return "DAILY_NET_STOP"
        if (guards.get("losses_today") or 0) >= self.config.max_losses_per_day:
            return "MAX_LOSSES_DAY"
        if sign < 0 and self.config.kind == "ANDY" and \
                (guards.get("shorts_today") or 0) >= self.config.max_shorts_per_day:
            return "SHORT_CAP"
        realised = guards.get("daily_realised_r")
        if realised is not None and realised <= self.config.daily_loss_limit_r:
            return "DAILY_LOSS_LIMIT"
        last_entry = parse_candle_time(guards.get("last_entry_time"))
        if self.config.cooldown_minutes > 0 and last_entry is not None \
                and self.trigger["_close_time"] < \
                last_entry + timedelta(minutes=self.config.cooldown_minutes):
            return "COOLDOWN"
        for price, direction in (guards.get("flipped_origins") or []
                                 if self.config.no_flip_enabled else []):
            if direction != ("LONG" if sign > 0 else "SHORT") and \
                    origin is not None and abs(price - origin["price"]) <= 1.0:
                return "NO_FLIP"
        return None

    # -- factor logging (measurement only; never gates) ---------------

    def _displacement_candle_metrics(self, index, sign):
        if index is None or not (0 <= index < len(self.c5)):
            return None
        candle = self.c5[index]
        body = sign * (candle["close"] - candle["open"])
        candle_range = candle["high"] - candle["low"]
        prior = self.c5[max(0, index - self.config.displacement_lookback):index]
        avg_body = (
            sum(abs(c["close"] - c["open"]) for c in prior) / len(prior)
            if prior else None)
        if sign > 0:
            close_location = (
                (candle["close"] - candle["low"]) / candle_range
                if candle_range else None)
            favourable_wick = candle["high"] - candle["close"]
            adverse_wick = candle["open"] - candle["low"]
        else:
            close_location = (
                (candle["high"] - candle["close"]) / candle_range
                if candle_range else None)
            favourable_wick = candle["close"] - candle["low"]
            adverse_wick = candle["high"] - candle["open"]
        return {
            "time": candle["_start"].isoformat(),
            "close_time": candle["_close_time"].isoformat(),
            "body_points": body,
            "range_points": candle_range,
            "body_ratio": body / candle_range if candle_range else None,
            "prior_avg_body_points": avg_body,
            "expansion_multiple": (
                body / avg_body if avg_body else None),
            "close_location_fraction": close_location,
            "favourable_wick_points": favourable_wick,
            "adverse_wick_points": adverse_wick,
            "is_displacement": self._disp_at(index, sign),
        }

    def _trend_context(self, candles, sign, entry, sweep_extreme):
        closes = [c["close"] for c in candles[-160:]]
        if len(closes) < 3:
            return {
                "trend": "UNKNOWN", "agreement": "NEUTRAL",
                "candles_used": len(closes),
            }
        ema20_series = _ema_series(closes, 20)
        ema50_series = _ema_series(closes, 50)
        ema20, ema50 = ema20_series[-1], ema50_series[-1]
        cloud_top, cloud_bottom = max(ema20, ema50), min(ema20, ema50)
        last_close = closes[-1]
        tolerance = 0.05  # points; avoids float-noise trend flips
        if ema20 >= ema50 - tolerance and last_close >= ema50 - tolerance \
                and (ema20 > ema50 + tolerance
                     or last_close > ema50 + tolerance):
            trend = "BULLISH"
        elif ema20 <= ema50 + tolerance \
                and last_close <= ema50 + tolerance \
                and (ema20 < ema50 - tolerance
                     or last_close < ema50 - tolerance):
            trend = "BEARISH"
        else:
            trend = "MIXED"
        wanted = "BULLISH" if sign > 0 else "BEARISH"
        opposite = "BEARISH" if sign > 0 else "BULLISH"
        agreement = (
            "AGREE" if trend == wanted else
            "AGAINST" if trend == opposite else "NEUTRAL")
        if entry > cloud_top:
            position = "ABOVE_CLOUD"
        elif entry < cloud_bottom:
            position = "BELOW_CLOUD"
        else:
            position = "INSIDE_CLOUD"
        atr = calculate_atr(candles)
        return {
            "trend": trend,
            "agreement": agreement,
            "candles_used": len(closes),
            "last_close": last_close,
            "ema20": ema20,
            "ema50": ema50,
            "ema_spread_points": ema20 - ema50,
            "ema_spread_slope_points": (
                (ema20_series[-1] - ema50_series[-1])
                - (ema20_series[-2] - ema50_series[-2])),
            "ema20_slope_points": ema20_series[-1] - ema20_series[-2],
            "ema50_slope_points": ema50_series[-1] - ema50_series[-2],
            "cloud_top": cloud_top,
            "cloud_bottom": cloud_bottom,
            "entry_cloud_position": position,
            "entry_minus_ema20_points": entry - ema20,
            "entry_minus_ema50_points": entry - ema50,
            "entry_minus_ema50_atr": (
                (entry - ema50) / atr if atr else None),
            "trigger_close_minus_ema20_points": (
                self.trigger["close"] - ema20),
            "sweep_extreme_minus_ema20_points": sweep_extreme - ema20,
            "ema20_reclaim": bool(
                sign * (self.trigger["close"] - ema20) > 0
                and sign * (sweep_extreme - ema20) < 0),
            "atr_points": atr,
        }

    def _sweep_history(self, sign, origin_price, sweep_index):
        """Completed prior sweeps of this origin in the session day.

        A prior sweep event starts on a wick through the origin and
        completes when a candle closes back beyond it.  This is the
        logging definition behind SECOND_SWEEP: first sweep, price
        retraces away, then the origin is swept again (Andy's
        annotated first-retrace / second-sweep pattern).
        """
        origin_o = sign * origin_price
        day_start = datetime.combine(
            self.session_day, dtime(9, 0), tzinfo=BRISBANE)
        events = []
        in_event = False
        event_start = None
        event_extreme = None
        for i in range(max(0, sweep_index)):
            candle = self.c5[i]
            if candle["_start"].astimezone(BRISBANE) < day_start:
                continue
            extreme = candle["low"] if sign > 0 else candle["high"]
            wick_through = sign * extreme < origin_o
            close_back = sign * candle["close"] > origin_o
            if wick_through and not in_event:
                in_event = True
                event_start = i
                event_extreme = extreme
            elif in_event:
                event_extreme = (
                    min(event_extreme, extreme) if sign > 0
                    else max(event_extreme, extreme))
            if in_event and close_back:
                events.append({
                    "start_index": event_start,
                    "end_index": i,
                    "start_time": self.c5[event_start]["_start"].isoformat(),
                    "end_time": candle["_close_time"].isoformat(),
                    "extreme": event_extreme,
                    "depth_points": sign * (origin_price - event_extreme),
                })
                in_event = False
                event_start = None
                event_extreme = None
        retrace_points = None
        retrace_close_points = None
        minutes_since_prior = None
        if events:
            last = events[-1]
            between = self.c5[last["end_index"] + 1:sweep_index]
            if between:
                retrace_points = max(
                    sign * ((c["high"] if sign > 0 else c["low"])
                            - origin_price)
                    for c in between)
                retrace_close_points = max(
                    sign * (c["close"] - origin_price) for c in between)
            minutes_since_prior = (
                self.c5[sweep_index]["_start"]
                - self.c5[last["end_index"]]["_close_time"]
            ).total_seconds() / 60.0
        return {
            "prior_sweep_event_count": len(events),
            "sweep_count_including_current": len(events) + 1,
            "is_second_or_later_sweep": bool(events),
            "prior_sweep_events": events,
            "retrace_between_sweeps_points": retrace_points,
            "retrace_close_between_sweeps_points": retrace_close_points,
            "minutes_since_prior_sweep_close": minutes_since_prior,
        }

    def _volume_profile_context(self, sign, entry):
        if self._volume_profile_computed:
            profile = self._volume_profile_cache
        else:
            self._volume_profile_computed = True
            profile = None
            start = datetime.combine(
                self.session_day, dtime(9, 0), tzinfo=BRISBANE)
            rows = [
                c for c in self.c5
                if start <= c["_start"].astimezone(BRISBANE)
                and c["_start"] < self.trigger["_start"]
            ]
            if len(rows) >= 4:
                day_low = min(c["low"] for c in rows)
                day_high = max(c["high"] for c in rows)
                if day_high > day_low:
                    bins = 24
                    width = (day_high - day_low) / bins
                    weights = [0.0] * bins

                    def bin_index(price):
                        return max(0, min(
                            bins - 1, int((price - day_low) / width)))

                    total_volume = sum(
                        _f(c.get("tick_volume"), 0) or 0 for c in rows)
                    for candle in rows:
                        volume = _f(candle.get("tick_volume"), 0) or 0
                        if total_volume > 0:
                            weights[bin_index(candle["close"])] += volume
                        else:
                            for idx in range(bin_index(candle["low"]),
                                             bin_index(candle["high"]) + 1):
                                weights[idx] += 1.0
                    total_weight = sum(weights)
                    if total_weight > 0:
                        poc_idx = max(range(bins), key=lambda i: weights[i])
                        chosen = set()
                        held = 0.0
                        for idx in sorted(
                                range(bins),
                                key=lambda i: weights[i], reverse=True):
                            chosen.add(idx)
                            held += weights[idx]
                            if held >= 0.70 * total_weight:
                                break
                        profile = {
                            "poc": day_low + (poc_idx + 0.5) * width,
                            "vah": day_low + (max(chosen) + 1) * width,
                            "val": day_low + min(chosen) * width,
                            "method": (
                                "TICK_VOLUME" if total_volume > 0
                                else "RANGE_BASED"),
                            "bars": len(rows),
                            "session_low": day_low,
                            "session_high": day_high,
                        }
            self._volume_profile_cache = profile
        if not profile:
            return None
        if entry < profile["val"]:
            position = "BELOW_VALUE"
        elif entry > profile["vah"]:
            position = "ABOVE_VALUE"
        else:
            position = "INSIDE_VALUE"
        return {
            **profile,
            "entry_position": position,
            "entry_minus_poc_points": entry - profile["poc"],
            "entry_minus_val_points": entry - profile["val"],
            "entry_minus_vah_points": entry - profile["vah"],
            "favourable_value_position": bool(
                (sign > 0 and position == "BELOW_VALUE")
                or (sign < 0 and position == "ABOVE_VALUE")),
        }

    # -- VWAP + day-type + structure bias (Andy 17 Dec 18:53) -----
    # Logging only; never gates.  Sub-fields of H2 direction
    # context (not a 19th factor): session/daily VWAP on OANDA
    # tick volume (CFD tick count, not traded volume -- same
    # caveat as volume profile), day-type classifier forming
    # intraday, daily-bias vote, HH/HL structure bias beside the
    # EMA cloud.  Saturday judges; compass source unchanged.

    def _vwap_rows(self, start, end=None):
        return [
            c for c in self.c5
            if c.get("_start") is not None
            and start <= c["_start"].astimezone(BRISBANE)
            and c["_start"] <= self.trigger["_start"]
            and (end is None
                 or c["_start"].astimezone(BRISBANE) < end)
        ]

    @staticmethod
    def _vwap_of(rows):
        """(vwap, method, total_weight) typical-price VWAP."""
        if not rows:
            return None, None, 0.0
        total_vol = sum(_f(c.get("tick_volume"), 0) or 0 for c in rows)
        weighted = 0.0
        weight = 0.0
        for c in rows:
            typical = (c["high"] + c["low"] + c["close"]) / 3.0
            w = ((_f(c.get("tick_volume"), 0) or 0)
                 if total_vol > 0 else 1.0)
            weighted += typical * w
            weight += w
        if weight <= 0:
            return None, None, 0.0
        return (weighted / weight,
                "TICK_VOLUME" if total_vol > 0 else "EQUAL_WEIGHT",
                weight)

    def _vwap_anchor(self, name, start, end, price, sign):
        rows = self._vwap_rows(start, end)
        vwap, method, weight = self._vwap_of(rows)
        if vwap is None:
            return {"anchor": name, "available": False, "bars": 0}
        # Slope: VWAP now vs VWAP 6 bars (30m) ago.
        slope = slope_per_hour = None
        if len(rows) > 6:
            earlier, _, _ = self._vwap_of(rows[:-6])
            if earlier is not None:
                slope = vwap - earlier
                slope_per_hour = slope * 2.0
        # Share of closes above the running VWAP.
        above = 0
        run_w = run_wv = 0.0
        total_vol = sum(_f(c.get("tick_volume"), 0) or 0 for c in rows)
        for c in rows:
            typical = (c["high"] + c["low"] + c["close"]) / 3.0
            w = ((_f(c.get("tick_volume"), 0) or 0)
                 if total_vol > 0 else 1.0)
            run_w += w
            run_wv += typical * w
            if run_w > 0 and c["close"] > run_wv / run_w:
                above += 1
        distance = price - vwap if price is not None else None
        return {
            "anchor": name,
            "available": True,
            "anchor_start_brisbane": start.isoformat(),
            "vwap": vwap,
            "method": method,
            "bars": len(rows),
            "total_weight": weight,
            "price": price,
            "price_minus_vwap_points": distance,
            "price_minus_vwap_atr15": (
                distance / self.atr15
                if distance is not None and self.atr15 else None),
            "price_minus_vwap_atr1h": (
                distance / self.atr1h
                if distance is not None and self.atr1h else None),
            "position": (
                "ABOVE" if distance is not None and distance > 0 else
                "BELOW" if distance is not None and distance < 0 else
                "AT" if distance is not None else None),
            "aligned_with_direction": (
                bool(sign * distance > 0)
                if distance is not None else None),
            "slope_30m_points": slope,
            "slope_points_per_hour": slope_per_hour,
            "pct_closes_above_vwap": above / len(rows),
        }

    def _structure_bias(self, candles, sign):
        """HH/HL vs LH/LL swing structure (fractal 2/2, confirmed
        swings only -- no lookahead beyond closed candles)."""
        out = {
            "bias": "UNKNOWN", "agreement": "NEUTRAL",
            "swing_highs": [], "swing_lows": [],
            "high_sequence": None, "low_sequence": None,
            "last_close": candles[-1]["close"] if candles else None,
            "close_beyond_last_swing_high": None,
            "close_beyond_last_swing_low": None,
            "candles_used": len(candles),
        }
        if len(candles) < 7:
            return out
        highs, lows = [], []
        for i in range(2, len(candles) - 2):
            window = candles[i - 2:i + 3]
            if candles[i]["high"] == max(c["high"] for c in window) \
                    and sum(1 for c in window
                            if c["high"] == candles[i]["high"]) == 1:
                highs.append(candles[i])
            if candles[i]["low"] == min(c["low"] for c in window) \
                    and sum(1 for c in window
                            if c["low"] == candles[i]["low"]) == 1:
                lows.append(candles[i])
        out["swing_highs"] = [
            {"price": c["high"],
             "time": c["_start"].isoformat() if c.get("_start") else None}
            for c in highs[-2:]]
        out["swing_lows"] = [
            {"price": c["low"],
             "time": c["_start"].isoformat() if c.get("_start") else None}
            for c in lows[-2:]]
        if len(highs) >= 2:
            out["high_sequence"] = (
                "HH" if highs[-1]["high"] > highs[-2]["high"] else
                "LH" if highs[-1]["high"] < highs[-2]["high"] else "EH")
        if len(lows) >= 2:
            out["low_sequence"] = (
                "HL" if lows[-1]["low"] > lows[-2]["low"] else
                "LL" if lows[-1]["low"] < lows[-2]["low"] else "EL")
        if out["high_sequence"] == "HH" and out["low_sequence"] == "HL":
            out["bias"] = "BULLISH"
        elif out["high_sequence"] == "LH" \
                and out["low_sequence"] == "LL":
            out["bias"] = "BEARISH"
        elif out["high_sequence"] or out["low_sequence"]:
            out["bias"] = "MIXED"
        wanted = "BULLISH" if sign > 0 else "BEARISH"
        opposite = "BEARISH" if sign > 0 else "BULLISH"
        out["agreement"] = (
            "AGREE" if out["bias"] == wanted else
            "AGAINST" if out["bias"] == opposite else "NEUTRAL")
        if highs:
            out["close_beyond_last_swing_high"] = bool(
                candles[-1]["close"] > highs[-1]["high"])
        if lows:
            out["close_beyond_last_swing_low"] = bool(
                candles[-1]["close"] < lows[-1]["low"])
        return out

    def _vwap_daytype_context(self, sign, price):
        """VWAP anchors + day-type + daily-bias classifier +
        structure bias.  Logging only (Andy 17 Dec 18:53)."""
        if self.session_day is None or self.trigger is None:
            return {"available": False}
        day = self.session_day
        asia_start = datetime.combine(day, dtime(9, 0), tzinfo=BRISBANE)
        london_start = datetime.combine(
            day, dtime(18, 0), tzinfo=BRISBANE)
        ny_start = datetime.combine(
            day + timedelta(days=1), dtime(0, 30), tzinfo=BRISBANE)
        local = self.trigger_local
        if dtime(9, 0) <= local.time() < dtime(18, 0):
            session_name, session_start = "ASIA", asia_start
        elif local.time() >= dtime(18, 0) or local.time() < dtime(0, 30):
            session_name, session_start = "LONDON", london_start
        elif local.time() < dtime(7, 0):
            session_name = "NEW_YORK"
            session_start = ny_start - timedelta(days=1) \
                if local.date() == day else ny_start
        else:
            session_name, session_start = "OTHER", asia_start
        anchors = {
            "daily": self._vwap_anchor(
                "DAILY_SESSION_0900", asia_start, None, price, sign),
            "asia": self._vwap_anchor(
                "ASIA", asia_start, london_start, price, sign),
            "london": self._vwap_anchor(
                "LONDON", london_start, ny_start, price, sign),
            "new_york": self._vwap_anchor(
                "NEW_YORK", ny_start, None, price, sign),
        }
        session_vwap = self._vwap_anchor(
            session_name, session_start, None, price, sign)

        structure_1h = self._structure_bias(self.c1h, sign)
        structure_4h = self._structure_bias(self.c4h, sign)
        biases = [structure_4h["bias"], structure_1h["bias"]]
        if biases[0] == biases[1] and biases[0] in ("BULLISH", "BEARISH"):
            structure_combined = biases[0]
        elif "BULLISH" in biases and "BEARISH" in biases:
            structure_combined = "CONFLICT"
        elif "BULLISH" in biases or "BEARISH" in biases:
            structure_combined = (
                "BULLISH" if "BULLISH" in biases else "BEARISH")
        else:
            structure_combined = "NEUTRAL"

        # Day-type forming intraday (session day from Asia open).
        rows = self._vwap_rows(asia_start)
        stats = self._daily_stats()
        adr20 = stats["adr20"]
        day_type = {
            "label": "NEUTRAL", "forming": len(rows) < 12,
            "bars": len(rows), "adr20_points": adr20,
        }
        trend_direction = 0
        if len(rows) >= 4:
            open_ = rows[0]["open"]
            last_close = rows[-1]["close"]
            day_high = max(c["high"] for c in rows)
            day_low = min(c["low"] for c in rows)
            day_range = day_high - day_low
            net = last_close - open_
            efficiency = abs(net) / day_range if day_range else 0.0
            close_location = (
                (last_close - day_low) / day_range if day_range else None)
            pct_above_open = (
                sum(1 for c in rows if c["close"] > open_) / len(rows))
            pct_above_vwap = anchors["daily"].get("pct_closes_above_vwap")
            or_high = self._window_extreme(
                day, dtime(9, 0), dtime(9, 30), -1)
            or_low = self._window_extreme(
                day, dtime(9, 0), dtime(9, 30), 1)
            or_break = None
            if or_high is not None and or_low is not None:
                if last_close > or_high:
                    or_break = "UP"
                elif last_close < or_low:
                    or_break = "DOWN"
            direction = 1 if net > 0 else -1 if net < 0 else 0
            score = 0
            criteria = {}
            if direction:
                criteria["efficiency_ge_0_5"] = efficiency >= 0.50
                criteria["range_ge_0_5_adr"] = bool(
                    adr20 and day_range >= 0.50 * adr20)
                criteria["close_outer_quartile"] = bool(
                    close_location is not None and (
                        close_location >= 0.75 if direction > 0
                        else close_location <= 0.25))
                one_side = (
                    pct_above_vwap if direction > 0 else
                    1 - pct_above_vwap if pct_above_vwap is not None
                    else None)
                criteria["one_side_vwap_ge_0_7"] = bool(
                    one_side is not None and one_side >= 0.70)
                criteria["structure_1h_agrees"] = (
                    structure_1h["bias"] == (
                        "BULLISH" if direction > 0 else "BEARISH"))
                criteria["or_breakout_accepted"] = (
                    or_break == ("UP" if direction > 0 else "DOWN"))
                score = (
                    2 * criteria["efficiency_ge_0_5"]
                    + sum(v for k, v in criteria.items()
                          if k != "efficiency_ge_0_5"))
            day_type.update({
                "session_open": open_, "last_close": last_close,
                "net_move_points": net,
                "net_move_adr20": net / adr20 if adr20 else None,
                "range_points": day_range,
                "range_adr20": day_range / adr20 if adr20 else None,
                "directional_efficiency": efficiency,
                "close_location_fraction": close_location,
                "pct_closes_above_open": pct_above_open,
                "pct_closes_above_daily_vwap": pct_above_vwap,
                "opening_range_high": or_high,
                "opening_range_low": or_low,
                "opening_range_break": or_break,
                "trend_score": score,
                "trend_criteria": criteria,
            })
            if len(rows) >= 12 and direction and score >= 4 \
                    and adr20 and abs(net) >= 0.25 * adr20:
                day_type["label"] = (
                    "TREND_UP" if direction > 0 else "TREND_DOWN")
                trend_direction = direction
            elif len(rows) >= 12 and efficiency <= 0.25 \
                    and (not adr20 or day_range <= 0.60 * adr20):
                day_type["label"] = "RANGE"

        # Daily-bias classifier vote (logging only; compass still
        # reads the EMA combined trend until evidence says move).
        combined = self._combined_trend(
            sign, price if price is not None else self.trigger["close"],
            self.trigger["close"])
        votes = {}
        votes["day_type"] = 2 * trend_direction
        ema_trend = combined["combined_trend"]
        votes["ema_combined"] = (
            2 if ema_trend == "BULLISH"
            and combined["combined_strength"] == "BOTH_AGREE" else
            1 if ema_trend == "BULLISH" else
            -2 if ema_trend == "BEARISH"
            and combined["combined_strength"] == "BOTH_AGREE" else
            -1 if ema_trend == "BEARISH" else 0)
        votes["structure"] = (
            1 if structure_combined == "BULLISH" else
            -1 if structure_combined == "BEARISH" else 0)
        daily_pos = anchors["daily"].get("position")
        votes["daily_vwap_position"] = (
            1 if daily_pos == "ABOVE" else
            -1 if daily_pos == "BELOW" else 0)
        vote_total = sum(votes.values())
        daily_bias = (
            "LONG" if vote_total >= 2 else
            "SHORT" if vote_total <= -2 else "NEUTRAL")
        return {
            "available": True,
            "session": session_name,
            "vwap": {**anchors, "session": session_vwap},
            "day_type": day_type,
            "daily_bias": {
                "bias": daily_bias,
                "vote_total": vote_total,
                "votes": votes,
                "ema_combined_trend": ema_trend,
                "structure_combined": structure_combined,
                "aligned_with_direction": (
                    daily_bias == ("LONG" if sign > 0 else "SHORT")
                    if daily_bias != "NEUTRAL" else None),
            },
            "structure_bias": {
                "combined": structure_combined,
                "trend_1h": structure_1h,
                "trend_4h": structure_4h,
            },
        }

    def _zone_metrics(self, sign, origin, zone, sweep_index,
                      sweep_extreme):
        if not zone:
            return None
        lower, upper = zone["lower"], zone["upper"]
        size = zone.get("size") or (upper - lower)
        midpoint = zone.get("midpoint") or (lower + upper) / 2.0
        formed_at = parse_candle_time(zone.get("formed_at"))
        sweep_start = self.c5[sweep_index]["_start"]

        def touch_stats(rows):
            excursions = 0
            in_touch = False
            max_penetration = 0.0
            last_touch = None
            for candle in rows:
                touched = candle["low"] <= upper and candle["high"] >= lower
                if touched:
                    if not in_touch:
                        excursions += 1
                    penetration = (
                        (upper - candle["low"]) / size if sign > 0
                        else (candle["high"] - lower) / size) if size else 0
                    max_penetration = max(max_penetration, penetration)
                    last_touch = candle["_start"].isoformat()
                in_touch = touched
            return {
                "touch_excursions": excursions,
                "max_penetration_fraction": max_penetration,
                "last_touch_time": last_touch,
            }

        before_rows = [
            c for c in self.c5
            if formed_at is not None
            and formed_at <= c["_start"] < sweep_start
        ]
        between_rows = self.c5[sweep_index:self.t]
        before = touch_stats(before_rows)
        between = touch_stats(between_rows)
        if sign > 0:
            origin_position = (
                (origin["price"] - lower) / size if size else None)
            overlap_depth = origin["price"] - lower
            sweep_depth = upper - sweep_extreme
        else:
            origin_position = (
                (upper - origin["price"]) / size if size else None)
            overlap_depth = upper - origin["price"]
            sweep_depth = sweep_extreme - lower
        # H7 Brad sub-fields (13 Dec, logging only): fresh vs
        # mitigated, institutional (zone swept liquidity),
        # structural backing (zone created BOS), liquidity in
        # front (resting level beyond far edge within 1x size).
        fresh = before["touch_excursions"] == 0
        swept_liquidity = sign * (origin["price"] - sweep_extreme) > 0
        created_bos = None
        if formed_at is not None:
            after = [c for c in self.c5
                     if c["_start"] >= formed_at
                     and c["_start"] < sweep_start][:12]
            far_edge = upper if sign > 0 else lower
            created_bos = any(
                sign * (c["close"] - far_edge) > size for c in after)
        if self._dol_map is None:
            self._dol_map = build_dol_map(
                self.snapshot, now=self.now, config=self.config)
        far_edge = lower if sign > 0 else upper
        in_front = [
            lv for lv in (self._dol_map or {}).get("levels") or []
            if lv.get("kind") in ("SWING", "EQ")
            and 0 < sign * (far_edge - lv["price"]) <= size]
        return {
            "timeframe": zone.get("timeframe"),
            "zone_grade": zone.get("grade") or zone.get("timeframe"),
            "lower": lower,
            "upper": upper,
            "fresh": fresh,
            "mitigated": not fresh,
            "prior_touches": before["touch_excursions"],
            "zone_swept_liquidity": swept_liquidity,
            "institutional": bool(swept_liquidity),
            "zone_created_bos": created_bos,
            "liquidity_in_front": bool(in_front),
            "liquidity_in_front_labels": sorted(
                {lv["label"] for lv in in_front}),
            "midpoint": midpoint,
            "size_points": size,
            "size_atr15": size / self.atr15 if self.atr15 else None,
            "size_atr1h": size / self.atr1h if self.atr1h else None,
            "formed_at": zone.get("formed_at"),
            "age_hours_at_sweep": (
                (sweep_start - formed_at).total_seconds() / 3600.0
                if formed_at is not None else None),
            "age_hours_at_trigger": (
                (self.trigger["_close_time"] - formed_at).total_seconds()
                / 3600.0 if formed_at is not None else None),
            "origin_position_fraction": origin_position,
            "origin_offset_from_midpoint_points": (
                sign * (origin["price"] - midpoint)),
            "overlap_depth_points": overlap_depth,
            "sweep_depth_into_zone_points": sweep_depth,
            "sweep_depth_into_zone_fraction": (
                sweep_depth / size if size else None),
            "fresh_before_sweep": before["touch_excursions"] == 0,
            "touches_before_sweep": before,
            "touches_sweep_to_trigger": between,
        }

    # -- H8-H13 research factors (logging only; never gates) --------
    # Pre-registered 12 Dec 2026 amendment to factor-hypotheses.md,
    # from research_notes/nasdaq-intraday-edge-factors-20261212-0442.
    # Measurement only: nothing here may change signal generation.

    def _daily_stats(self):
        prior = self._prior_daily() if self.session_day else []
        ranges = [c["high"] - c["low"] for c in prior]
        adr20 = (sum(ranges[-20:]) / len(ranges[-20:])
                 if ranges else None)
        closes = [c["close"] for c in prior]
        ma50 = (sum(closes[-50:]) / 50.0 if len(closes) >= 50 else None)
        atr_daily = calculate_atr(prior[-15:]) or None
        # Volatility tercile: latest 5-day mean range (prior days
        # only) vs distribution of rolling 5-day means over the
        # trailing 250 distribution points actually available.
        vol = {"tercile": None, "percentile": None,
               "five_day_mean_range": None,
               "distribution_points": 0,
               "daily_lookback_days": len(prior)}
        if len(ranges) >= 10:
            rolling = [
                sum(ranges[i - 4:i + 1]) / 5.0
                for i in range(4, len(ranges))
            ]
            current = rolling[-1]
            distribution = rolling[-251:-1][-250:]
            vol["five_day_mean_range"] = current
            vol["distribution_points"] = len(distribution)
            if len(distribution) >= 30:
                below = sum(1 for v in distribution if v <= current)
                pct = below / len(distribution)
                vol["percentile"] = pct
                vol["tercile"] = (
                    "LOW" if pct <= 1 / 3 else
                    "MID" if pct <= 2 / 3 else "HIGH")
        return {
            "prior": prior, "ranges": ranges, "adr20": adr20,
            "adr20_days": min(20, len(ranges)), "ma50": ma50,
            "ma50_days": min(50, len(closes)),
            "atr_daily": atr_daily, "volatility": vol,
        }

    def _es_context(self, sign):
        rows = self.snapshot.get("spx500_5m") or []
        closed = self._closed(rows, "5M") if rows else []
        # Only candles closed by the NQ trigger close count, so the
        # concordance read never uses ES information from the future
        # relative to the signal (the +/-30min sweep window is
        # therefore -30..0min in practice at signal time).
        trigger_close = self.trigger["_close_time"]
        closed = [c for c in closed
                  if c.get("_close_time") is not None
                  and c["_close_time"] <= trigger_close]
        out = {
            "available": bool(closed),
            "source": self.snapshot.get("spx500_source"),
            "error": self.snapshot.get("spx500_error"),
            "session_return_points": None,
            "session_agree": None,
            "one_hour_return_points": None,
            "one_hour_agree": None,
            "sweep_reclaim_within_30m": None,
            "sweep_reclaim_time": None,
            "concordance": None,
        }
        if not closed or self.session_day is None:
            out["inverse_bias"] = self._inverse_bias_context(sign, closed)
            return out
        asia_open = datetime.combine(
            self.session_day, dtime(9, 0), tzinfo=BRISBANE)
        session = [c for c in closed if c["_start"] >= asia_open]
        last = closed[-1]
        if session:
            session_return = last["close"] - session[0]["open"]
            out["session_return_points"] = session_return
            out["session_agree"] = sign * session_return > 0
        if len(closed) > 12:
            hour_return = last["close"] - closed[-13]["close"]
            out["one_hour_return_points"] = hour_return
            out["one_hour_agree"] = sign * hour_return > 0
        # Sweep/reclaim: within 30min before the trigger close, ES
        # wicks beyond its session extreme established before that
        # candle (>=6 session candles) and closes back inside.
        reclaim = False
        reclaim_time = None
        for i, candle in enumerate(session):
            if candle["_close_time"] < trigger_close - timedelta(minutes=30):
                continue
            prior_session = session[:i]
            if len(prior_session) < 6:
                continue
            if sign > 0:
                extreme = min(c["low"] for c in prior_session)
                hit = candle["low"] < extreme < candle["close"]
            else:
                extreme = max(c["high"] for c in prior_session)
                hit = candle["high"] > extreme > candle["close"]
            if hit:
                reclaim = True
                reclaim_time = candle["_close_time"].isoformat()
        out["sweep_reclaim_within_30m"] = reclaim
        out["sweep_reclaim_time"] = reclaim_time
        agrees = [out["session_agree"], out["one_hour_agree"]]
        if reclaim or all(a is True for a in agrees):
            out["concordance"] = "CONCORDANT"
        elif all(a is False for a in agrees):
            out["concordance"] = "DISCORDANT"
        elif any(a is not None for a in agrees):
            out["concordance"] = "MIXED"
        out["inverse_bias"] = self._inverse_bias_context(sign, closed)
        return out

    def _inverse_bias_context(self, sign, es_closed):
        """H13 inverse-bias sub-fields (Andy 17 Dec 18:56):
        VIX/DXY move inverse to Nasdaq.  OANDA practice has no
        VIX/DXY instrument (verified 17 Dec), so DXY is the
        official ICE basket replicated from its six FX pairs,
        and the vol read is ES realised volatility -- labelled
        a proxy, never presented as VIX.  Logging only."""
        out = {
            "vix": {
                "available": False,
                "reason": "no VIX instrument on OANDA practice",
                "proxy": "ES realised volatility (not VIX)",
            },
            "dxy": {"available": False,
                    "source": self.snapshot.get("dxy_source"),
                    "error": self.snapshot.get("dxy_error")},
        }
        # ES realised-vol proxy: stdev of 5m log returns, last
        # hour vs prior hour.
        if len(es_closed) >= 25:
            import math
            closes = [c["close"] for c in es_closed]
            rets = [math.log(closes[i] / closes[i - 1])
                    for i in range(1, len(closes))
                    if closes[i] > 0 and closes[i - 1] > 0]
            def _sd(values):
                if len(values) < 2:
                    return None
                mean = sum(values) / len(values)
                return (sum((v - mean) ** 2 for v in values)
                        / (len(values) - 1)) ** 0.5
            vol_1h = _sd(rets[-12:])
            vol_prior = _sd(rets[-24:-12])
            if vol_1h is not None:
                direction = (
                    "RISING" if vol_prior and vol_1h > vol_prior * 1.1
                    else "FALLING"
                    if vol_prior and vol_1h < vol_prior * 0.9
                    else "FLAT")
                implied = (
                    "SHORT" if direction == "RISING" else
                    "LONG" if direction == "FALLING" else "NEUTRAL")
                out["vix"].update({
                    "proxy_available": True,
                    "es_realised_vol_1h": vol_1h,
                    "es_realised_vol_prior_1h": vol_prior,
                    "proxy_direction": direction,
                    "implied_nasdaq_bias": implied,
                    "agree_with_direction": (
                        implied == ("LONG" if sign > 0 else "SHORT")
                        if implied != "NEUTRAL" else None),
                })
        # Synthetic DXY (ICE formula/weights).
        components = self.snapshot.get("dxy_components") or {}
        weights = {
            "EUR_USD": -0.576, "USD_JPY": 0.136, "GBP_USD": -0.119,
            "USD_CAD": 0.091, "USD_SEK": 0.042, "USD_CHF": 0.036,
        }
        if all(components.get(k) for k in weights) \
                and self.session_day is not None:
            trigger_close = self.trigger["_close_time"]
            by_time = {}
            for instrument, weight in weights.items():
                rows = self._closed(components[instrument], "5M")
                for c in rows:
                    if c.get("_close_time") is None \
                            or c["_close_time"] > trigger_close:
                        continue
                    by_time.setdefault(c["_start"], {})[instrument] = \
                        c["close"]
            series = []
            for start in sorted(by_time):
                prices = by_time[start]
                if len(prices) < len(weights):
                    continue
                value = 50.14348112
                for instrument, weight in weights.items():
                    value *= prices[instrument] ** weight
                series.append((start, value))
            if len(series) >= 13:
                asia_open = datetime.combine(
                    self.session_day, dtime(9, 0), tzinfo=BRISBANE)
                session = [v for t, v in series if t >= asia_open]
                last = series[-1][1]
                session_pct = (
                    (last / session[0] - 1) * 100 if session else None)
                hour_pct = (last / series[-13][1] - 1) * 100
                def _direction(pct, threshold):
                    if pct is None:
                        return None
                    return ("UP" if pct > threshold else
                            "DOWN" if pct < -threshold else "FLAT")
                session_dir = _direction(session_pct, 0.05)
                implied = (
                    "SHORT" if session_dir == "UP" else
                    "LONG" if session_dir == "DOWN" else "NEUTRAL")
                out["dxy"] = {
                    "available": True,
                    "synthetic": True,
                    "source": self.snapshot.get("dxy_source"),
                    "level": last,
                    "session_return_pct": session_pct,
                    "session_direction": session_dir,
                    "one_hour_return_pct": hour_pct,
                    "one_hour_direction": _direction(hour_pct, 0.02),
                    "implied_nasdaq_bias": implied,
                    "agree_with_direction": (
                        implied == ("LONG" if sign > 0 else "SHORT")
                        if implied != "NEUTRAL" else None),
                    "bars": len(series),
                }
        return out

    def _research_context(self, sign):
        if sign in self._research_context_cache:
            return self._research_context_cache[sign]
        stats = self._daily_stats()
        prior = stats["prior"]
        adr20 = stats["adr20"]
        trigger_close_time = self.trigger["_close_time"]

        # H8 cost/news base.
        trigger_spread = None
        if self.trigger.get("ask_close") is not None and \
                self.trigger.get("bid_close") is not None:
            trigger_spread = (self.trigger["ask_close"]
                              - self.trigger["bid_close"])
        current = self.snapshot.get("current_price")
        current_spread = (_f(current.get("spread"))
                          if isinstance(current, dict) else None)
        spread = trigger_spread if trigger_spread and trigger_spread > 0 \
            else current_spread
        nearest = None
        for event in self.context.get("news_events") or []:
            if not isinstance(event, dict):
                continue
            if str(event.get("impact") or "High") != "High":
                continue
            if str(event.get("country") or "USD") != "USD":
                continue
            when = parse_candle_time(
                event.get("when_utc") or event.get("when_brisbane"))
            if when is None:
                continue
            minutes = (when - trigger_close_time).total_seconds() / 60.0
            if nearest is None or abs(minutes) < abs(nearest[0]):
                nearest = (minutes, event.get("title"), when)
        local = self.trigger_local
        if dtime(9, 0) <= local.time() < dtime(18, 0):
            phase = "ASIA"
        elif local.time() >= dtime(18, 0) or local.time() < dtime(0, 30):
            phase = "LONDON"
        elif local.time() < dtime(7, 0):
            phase = "NEW_YORK"
        else:
            phase = "OTHER"

        # H9 range base (session day from Asia open to trigger).
        asia_high = self._window_extreme(
            self.session_day, dtime(9, 0), dtime(18, 0), -1,
            before=self.trigger["_start"])
        asia_low = self._window_extreme(
            self.session_day, dtime(9, 0), dtime(18, 0), 1,
            before=self.trigger["_start"])
        asia_range = (asia_high - asia_low
                      if asia_high is not None and asia_low is not None
                      else None)
        travelled = None
        if asia_range is not None:
            # Include the trigger candle itself in travelled range.
            travelled = max(asia_high, self.trigger["high"]) - \
                min(asia_low, self.trigger["low"])

        # H10 overnight inventory.
        overnight = {
            "prior_close": None, "prior_high": None, "prior_low": None,
            "prior_close_location": None, "day_type": None,
            "prior_equilibrium": None, "asia_open_gap_points": None,
        }
        if prior:
            last_day = prior[-1]
            day_range = last_day["high"] - last_day["low"]
            overnight.update({
                "prior_close": last_day["close"],
                "prior_high": last_day["high"],
                "prior_low": last_day["low"],
                "prior_close_location": (
                    (last_day["close"] - last_day["low"]) / day_range
                    if day_range else None),
                "prior_equilibrium": (
                    last_day["high"] + last_day["low"]) / 2.0,
            })
            if len(prior) >= 2:
                prev = prior[-2]
                if last_day["high"] <= prev["high"] and \
                        last_day["low"] >= prev["low"]:
                    overnight["day_type"] = "INSIDE"
                elif last_day["high"] >= prev["high"] and \
                        last_day["low"] <= prev["low"]:
                    overnight["day_type"] = "OUTSIDE"
                else:
                    overnight["day_type"] = "OVERLAP"
            asia_open = datetime.combine(
                self.session_day, dtime(9, 0), tzinfo=BRISBANE)
            first_asia = next(
                (c for c in self.c5
                 if c.get("_start") is not None
                 and c["_start"] >= asia_open), None)
            if first_asia is not None:
                overnight["asia_open_gap_points"] = (
                    first_asia["open"] - last_day["close"])

        context = {
            "stats": stats, "adr20": adr20, "phase": phase,
            "spread_points": spread,
            "spread_trigger_candle_points": trigger_spread,
            "spread_current_points": current_spread,
            "nearest_news": nearest,
            "asia_range_points": asia_range,
            "travelled_points": travelled,
            "overnight": overnight,
            "es": self._es_context(sign),
        }
        self._research_context_cache[sign] = context
        return context

    def _research_factors(self, sign, entry, stop, target):
        """H8-H13 groups.  entry/stop/target may be None on
        near-miss audit events; plan-dependent ratios stay None."""
        ctx = self._research_context(sign)
        stats = ctx["stats"]
        adr20 = ctx["adr20"]
        width = abs(entry - stop) if entry is not None and stop is not None \
            else None
        target_distance = (abs(target - entry)
                           if entry is not None and target is not None
                           else None)
        spread = ctx["spread_points"]
        spread_ratio = (spread / width
                        if spread is not None and width else None)
        nearest = ctx["nearest_news"]
        minutes_to_news = nearest[0] if nearest else None
        # Research pass: spread/stop <=0.10 and no high-impact
        # release in [-15,+30]min around entry, i.e. release time
        # minus entry time outside [-30,+15] minutes.
        news_clear = (minutes_to_news is None
                      or not (-30.0 <= minutes_to_news <= 15.0))
        cost_pass = None
        if spread_ratio is not None:
            cost_pass = bool(spread_ratio <= 0.10 and news_clear)
        travelled_ratio = (ctx["travelled_points"] / adr20
                           if ctx["travelled_points"] is not None
                           and adr20 else None)
        target_ratio = (target_distance / adr20
                        if target_distance is not None and adr20 else None)
        range_pass = None
        if target_ratio is not None and travelled_ratio is not None:
            range_pass = bool(target_ratio <= 0.60
                              and travelled_ratio <= 0.80)
        overnight = dict(ctx["overnight"])
        if entry is not None and overnight["prior_close"] is not None:
            overnight_return = entry - overnight["prior_close"]
            overnight["overnight_return_points"] = overnight_return
            overnight["overnight_return_adr20"] = (
                overnight_return / adr20 if adr20 else None)
            overnight["overnight_return_adr20_signed"] = (
                sign * overnight_return / adr20 if adr20 else None)
            overnight["entry_vs_prior_equilibrium_points"] = (
                entry - overnight["prior_equilibrium"])
            overnight["entry_vs_prior_equilibrium_signed"] = (
                sign * (entry - overnight["prior_equilibrium"]))
        ma50 = stats["ma50"]
        trend = {
            "ma50_daily": ma50,
            "ma50_days": stats["ma50_days"],
            "atr_daily_points": stats["atr_daily"],
            "entry_vs_ma50_points": (
                entry - ma50 if entry is not None and ma50 is not None
                else None),
            "entry_vs_ma50_atr": (
                (entry - ma50) / stats["atr_daily"]
                if entry is not None and ma50 is not None
                and stats["atr_daily"] else None),
            "regime_agree": (
                sign * (entry - ma50) > 0
                if entry is not None and ma50 is not None else None),
        }
        return {
            "cost_news": {
                "spread_points": spread,
                "spread_trigger_candle_points":
                    ctx["spread_trigger_candle_points"],
                "spread_current_points": ctx["spread_current_points"],
                "spread_source": (
                    "trigger_candle_bid_ask"
                    if ctx["spread_trigger_candle_points"]
                    else "current_price" if spread is not None else None),
                "spread_stop_ratio": spread_ratio,
                "stop_width_points": width,
                "stop_atr1h_ratio": (
                    width / self.atr1h if width and self.atr1h else None),
                "minutes_to_nearest_high_impact_usd": minutes_to_news,
                "nearest_news_title": nearest[1] if nearest else None,
                "nearest_news_time_utc": (
                    nearest[2].isoformat() if nearest else None),
                "news_calendar_source": self.context.get("news_source"),
                "news_calendar_stale": self.context.get("news_stale"),
                "news_events_known": len(
                    self.context.get("news_events") or []),
                "news_clear_research_window": news_clear,
                "cost_pass": cost_pass,
                "session_phase": ctx["phase"],
            },
            "range_budget": {
                "adr20_points": adr20,
                "adr20_days": stats["adr20_days"],
                "target_distance_points": target_distance,
                "target_distance_adr20": target_ratio,
                "asia_range_points": ctx["asia_range_points"],
                "asia_range_adr20": (
                    ctx["asia_range_points"] / adr20
                    if ctx["asia_range_points"] is not None and adr20
                    else None),
                "travelled_points": ctx["travelled_points"],
                "travelled_adr20": travelled_ratio,
                "remaining_adr20_points": (
                    adr20 - ctx["travelled_points"]
                    if adr20 and ctx["travelled_points"] is not None
                    else None),
                "target_vs_remaining_adr": (
                    target_distance / (adr20 - ctx["travelled_points"])
                    if target_distance is not None and adr20
                    and ctx["travelled_points"] is not None
                    and adr20 > ctx["travelled_points"] else None),
                "range_budget_pass": range_pass,
            },
            "overnight_inventory": overnight,
            "daily_trend_regime": trend,
            "volatility_regime": stats["volatility"],
            "es_concordance": ctx["es"],
        }


    # -- H14/H15 (13 Dec 2026 amendment, pre-first-session) -------
    # James Smeaton Asia/London reel (12 Dec): PD-EQ mean-reversion
    # bias + failure-swing entry model.  Logging only; never gates,
    # never changes targets (Andy's FVG-resistance-only rule stands;
    # James targeting the HTF FVG is NOT adopted).

    def _pd_eq_context(self, sign, price):
        """H14: previous-day equilibrium bias at ``price``.

        PD-EQ = midpoint of PDH/PDL (prior daily candle, Brisbane
        session day).  Below PD-EQ bias LONG, above bias SHORT.
        """
        prior = self._prior_daily() if self.session_day else []
        out = {
            "available": bool(prior) and price is not None,
            "pdh": None, "pdl": None, "pd_eq": None,
            "pd_range_points": None, "price": price,
            "price_minus_pd_eq_points": None,
            "price_minus_pd_eq_fraction_of_pd_range": None,
            "price_position_in_pd_range_fraction": None,
            "bias": None, "direction": "LONG" if sign > 0 else "SHORT",
            "aligned": None,
        }
        if not prior or price is None:
            return out
        last = prior[-1]
        pdh, pdl = last["high"], last["low"]
        pd_eq = (pdh + pdl) / 2.0
        pd_range = pdh - pdl
        bias = ("LONG" if price < pd_eq else
                "SHORT" if price > pd_eq else "NEUTRAL")
        out.update({
            "pdh": pdh, "pdl": pdl, "pd_eq": pd_eq,
            "pd_range_points": pd_range,
            "price_minus_pd_eq_points": price - pd_eq,
            "price_minus_pd_eq_fraction_of_pd_range": (
                (price - pd_eq) / pd_range if pd_range else None),
            "price_position_in_pd_range_fraction": (
                (price - pdl) / pd_range if pd_range else None),
            "bias": bias,
            "aligned": (bias == out["direction"]
                        if bias != "NEUTRAL" else None),
        })
        return out

    def _entry_model(self, sign, origin, sequence, sweep_history):
        """H15: classify entry sequence (James's three models).

        re_sweep == existing SECOND_SWEEP definition (completed
        prior sweep of this origin this session day + retrace away
        + current sweep); label mapping is one-to-one, SECOND_SWEEP
        unchanged.  failure_swing: after the sweep candle's adverse
        extreme and a reclaim close back beyond the origin, price
        retests >=25% of the reclaim leg back toward that extreme,
        fails to make a new extreme beyond it, then the trigger
        displaces again (James: displaced, failed to make a new
        low/high, displaced again).  Otherwise plain displacement.
        Priority re_sweep > failure_swing > displacement;
        co-occurrence is logged.
        """
        sweep_index = sequence["sweep_index"]
        confirmation_index = sequence.get("confirmation_index", self.t)
        sweep_candle = self.c5[sweep_index]
        initial_extreme = (sweep_candle["low"] if sign > 0
                           else sweep_candle["high"])
        # Reclaim: first close back beyond origin, sweep..trigger-1.
        reclaim_index = next(
            (j for j in range(sweep_index, self.t)
             if sign * self.c5[j]["close"] > sign * origin["price"]),
            None)
        reclaim_close = (self.c5[reclaim_index]["close"]
                         if reclaim_index is not None else None)
        leg_points = (sign * (reclaim_close - initial_extreme)
                      if reclaim_close is not None else None)
        retest = (self.c5[reclaim_index + 1:self.t]
                  if reclaim_index is not None else [])
        retest_extreme = None
        retest_depth = None
        failed_new_extreme = None
        if retest:
            retest_extreme = (
                min(c["low"] for c in retest) if sign > 0
                else max(c["high"] for c in retest))
            retest_depth = sign * (reclaim_close - retest_extreme)
            failed_new_extreme = sign * (
                retest_extreme - initial_extreme) >= 0
        failure_swing = bool(
            retest and failed_new_extreme and leg_points
            and leg_points > 0 and retest_depth is not None
            and retest_depth >= 0.25 * leg_points)
        re_sweep = bool(
            sweep_history.get("is_second_or_later_sweep")
            and (sweep_history.get("retrace_between_sweeps_points")
                 or 0) > 0)
        model = ("re_sweep" if re_sweep else
                 "failure_swing" if failure_swing else "displacement")
        return {
            "model": model,
            "is_failure_swing": failure_swing,
            "is_re_sweep": re_sweep,
            "second_sweep_label": re_sweep,
            "sweep_count_including_current": sweep_history.get(
                "sweep_count_including_current"),
            "prior_sweep_event_count": sweep_history.get(
                "prior_sweep_event_count"),
            "initial_sweep_extreme": initial_extreme,
            "confirmation_index": confirmation_index,
            "reclaim_close": reclaim_close,
            "reclaim_leg_points": leg_points,
            "retest_extreme": retest_extreme,
            "retest_depth_points": retest_depth,
            "retest_depth_fraction_of_leg": (
                retest_depth / leg_points
                if retest_depth is not None and leg_points else None),
            "failed_new_extreme": failed_new_extreme,
            "retest_candles": len(retest),
        }


    def _bos_context(self, sign, origin, sequence, sweep_extreme):
        """H1/H15 Brad sub-field: BOS-confirmed trigger.

        Brad Goh confirmation is structure-based: sweep must
        produce a V-shaped reaction and a break of structure
        through the last opposing swing (market shift).  Frozen
        definitions (13 Dec, logging only, never gates):
        - v_reaction: reclaim close back beyond origin within
          3 5M candles after the sweep candle, with no close
          beyond the sweep extreme in between (no drift).
        - bos: a close from sweep..trigger beyond the last
          opposing 5M fractal swing (2-left/2-right) formed
          before the sweep; fallback = extreme of the 12 5M
          candles before the sweep.
        - bos_confirmed = v_reaction AND bos.
        """
        sweep_index = sequence["sweep_index"]
        # Last opposing fractal swing before the sweep.
        bos_level = None
        bos_index = None
        for i in range(sweep_index - 3, 1, -1):
            window = self.c5[i - 2:i + 3]
            extreme = (max(c["high"] for c in window) if sign > 0
                       else min(c["low"] for c in window))
            price = self.c5[i]["high"] if sign > 0 else self.c5[i]["low"]
            if price == extreme:
                bos_level, bos_index = price, i
                break
        if bos_level is None and sweep_index > 0:
            prior = self.c5[max(0, sweep_index - 12):sweep_index]
            if prior:
                bos_level = (max(c["high"] for c in prior) if sign > 0
                             else min(c["low"] for c in prior))
        reclaim_index = next(
            (j for j in range(sweep_index, self.t + 1)
             if sign * self.c5[j]["close"] > sign * origin["price"]),
            None)
        drift = any(
            sign * (self.c5[j]["close"] - sweep_extreme) < 0
            for j in range(sweep_index + 1, self.t + 1))
        reclaim_candles = (reclaim_index - sweep_index
                           if reclaim_index is not None else None)
        v_reaction = bool(
            reclaim_candles is not None and reclaim_candles <= 3
            and not drift)
        bos_candle = next(
            (j for j in range(sweep_index, self.t + 1)
             if bos_level is not None
             and sign * (self.c5[j]["close"] - bos_level) > 0), None)
        bos = bos_candle is not None
        leg_points = sign * (self.trigger["close"] - sweep_extreme)
        leg_minutes = (
            self.trigger["_close_time"]
            - self.c5[sweep_index]["_start"]).total_seconds() / 60.0
        return {
            "bos_confirmed": bool(v_reaction and bos),
            "v_reaction": v_reaction,
            "bos": bos,
            "bos_level": bos_level,
            "bos_timeframe": "5M",
            "bos_swing_index": bos_index,
            "bos_candle_index": bos_candle,
            "bos_close_beyond_points": (
                sign * (self.c5[bos_candle]["close"] - bos_level)
                if bos else None),
            "reclaim_candles_after_sweep": reclaim_candles,
            "drift_close_beyond_extreme": drift,
            "reaction_leg_points": leg_points,
            "reaction_points_per_minute": (
                leg_points / leg_minutes if leg_minutes else None),
        }

    # -- 13 Dec video blend (James 51-min strategy video) --------
    # H16 stacked-DOL, H17 macro-window, H18 premium/discount.
    # Logging only; warnings abstain, never gates.  James targets
    # HTF FVGs -- NOT adopted (Andy's FVG-resistance-only rule);
    # HTF-gap stacking is confluence context only.

    def _macro_context(self):
        """H17: session/macro timing at trigger (Brisbane)."""
        local = self.trigger_local
        if local is None or self.session_day is None:
            return {"available": False}
        t = local.time()
        asia_open = datetime.combine(
            self.session_day, dtime(9, 0), tzinfo=BRISBANE)
        london_open = datetime.combine(
            self.session_day, dtime(18, 0), tzinfo=BRISBANE)
        killzone = datetime.combine(
            self.session_day, dtime(17, 0), tzinfo=BRISBANE)
        if dtime(17, 0) <= t < dtime(18, 0):
            window = "LONDON_KILLZONE"   # 2am EST killzone open
        elif dtime(18, 0) <= t < dtime(18, 30):
            window = "LONDON_MACRO"      # 3am EST macro
        elif dtime(9, 15) <= t < dtime(11, 0):
            window = "ASIA_EARLY"
        elif dtime(11, 0) <= t < dtime(14, 0):
            window = "ASIA_MID"
        elif dtime(14, 0) <= t < dtime(17, 0):
            window = "ASIA_LATE"
        elif t >= dtime(18, 30) or t < dtime(0, 30):
            window = "LONDON_OTHER"
        else:
            window = "OTHER"
        phase = ("ASIA" if dtime(9, 0) <= t < dtime(18, 0) else
                 "LONDON" if t >= dtime(18, 0) or t < dtime(0, 30)
                 else "OTHER")
        session_open = asia_open if phase == "ASIA" else london_open
        return {
            "available": True,
            "window": window,
            "phase": phase,
            "in_macro_window": window in (
                "LONDON_KILLZONE", "LONDON_MACRO"),
            "minutes_since_asia_open": (
                local - asia_open).total_seconds() / 60.0,
            "minutes_since_session_open": (
                local - session_open).total_seconds() / 60.0,
            "minutes_from_london_killzone": (
                local - killzone).total_seconds() / 60.0,
            "minutes_from_london_macro": (
                local - london_open).total_seconds() / 60.0,
            "trigger_time_brisbane": local.isoformat(),
        }

    def _premium_context(self, sign, entry, sweep_extreme, sweep_index):
        """H18: entry location in the dealing range (EQ fraction).

        Dealing range = Asia range before the trigger (James: EQ
        of the range; premium entry = skip, here a label only).
        Fraction is direction-mirrored: >0.62 premium (chasing
        toward the draw), <0.38 discount, else equilibrium.
        Falls back to the sweep->trigger leg if no Asia range yet.
        """
        asia_high = self._window_extreme(
            self.session_day, dtime(9, 0), dtime(18, 0), -1,
            before=self.trigger["_start"])
        asia_low = self._window_extreme(
            self.session_day, dtime(9, 0), dtime(18, 0), 1,
            before=self.trigger["_start"])
        if asia_high is not None and asia_low is not None \
                and asia_high > asia_low:
            range_low, range_high = asia_low, asia_high
            basis = "ASIA_RANGE"
        else:
            rows = self.c5[sweep_index:self.t]
            leg_extreme = (max(c["high"] for c in rows) if sign > 0
                           else min(c["low"] for c in rows)) \
                if rows else sweep_extreme
            range_low = min(sweep_extreme, leg_extreme)
            range_high = max(sweep_extreme, leg_extreme)
            basis = "LEG"
        range_points = range_high - range_low
        fraction = None
        if range_points > 0:
            fraction = ((entry - range_low) / range_points if sign > 0
                        else (range_high - entry) / range_points)
        location = (None if fraction is None else
                    "PREMIUM" if fraction > 0.62 else
                    "DISCOUNT" if fraction < 0.38 else "EQUILIBRIUM")
        return {
            "basis": basis,
            "range_low": range_low, "range_high": range_high,
            "range_points": range_points,
            "entry_fraction_of_range": fraction,
            "location": location,
            "premium_entry": location == "PREMIUM",
        }

    def _stacked_dol_context(self, sign, entry, target, sequence,
                             sweep_extreme, sweep_index):
        """H16: stacked confluence at target + retrace-vs-draw."""
        cluster = list((sequence or {}).get("dol_cluster") or [])
        tolerance = self.config.cluster_tolerance_atr_1h * self.atr1h
        if self._dol_map is None:
            self._dol_map = build_dol_map(
                self.snapshot, now=self.now, config=self.config)
        levels = (self._dol_map or {}).get("levels") or []
        near = [lv for lv in levels
                if target is not None
                and abs(lv["price"] - target) <= tolerance]
        htf_gap_stacked = any(
            lv.get("kind") == "HTF_FVG" for lv in near)
        opening_gap_stacked = any(
            lv.get("kind") == "OPENING_GAP" for lv in near)
        stacked_labels = sorted({lv["label"] for lv in near}
                                | set(cluster))
        # Retracement depth vs remaining draw (James: depth scales
        # with draw distance).  Depth = leg extreme -> entry.
        rows = self.c5[sweep_index:self.t]
        leg_extreme = (max(c["high"] for c in rows) if sign > 0
                       else min(c["low"] for c in rows)) if rows else None
        retrace_points = (sign * (leg_extreme - entry)
                          if leg_extreme is not None else None)
        draw_points = (sign * (target - entry)
                       if target is not None else None)
        # H16 Brad sub-field: external vs internal target.
        # External = session/prev-day extreme or 1H/4H swing at
        # the draw; internal = only EQ/HTF-gap/opening-gap/15M
        # swing (liquidity swept on the way, Brad's warning).
        external = [lv for lv in near
                    if lv.get("kind") in ("SESSION", "PREV_DAY",
                                          "EXTENDED", "ROUND")
                    or (lv.get("kind") == "SWING"
                        and lv.get("timeframe") in ("1H", "4H"))]
        external_labels = sorted(
            {lv["label"] for lv in external}
            | {label for label in cluster
               if label.startswith(("ASIA", "LONDON", "NY", "PD",
                                    "PW", "RTH", "PM", "PQ",
                                    "ATH", "ATL", "ROUND"))})
        return {
            "target_classification": (
                "EXTERNAL" if external_labels else "INTERNAL"),
            "external_target": bool(external_labels),
            "external_labels": external_labels,
            "cluster_labels": cluster,
            # Distinct prices stacked (ASIA HIGH vs SO FAR at one
            # price is one level, not two).
            "stacked_count": max(
                len({round(lv["price"], 2) for lv in near}),
                len(cluster)),
            "stacked_labels": stacked_labels,
            "htf_gap_stacked": htf_gap_stacked,
            "opening_gap_stacked": opening_gap_stacked,
            "nwog_ndog_near_target": opening_gap_stacked,
            "target_price": target,
            "cluster_tolerance_points": tolerance,
            "retracement_depth_points": retrace_points,
            "distance_to_draw_points": draw_points,
            "retracement_to_draw_ratio": (
                retrace_points / draw_points
                if retrace_points is not None and draw_points
                and draw_points > 0 else None),
        }

    def _be_external_level(self, sign, entry, target):
        """First external level strictly between entry and target.

        James video step 5: breakeven at a possible reversal /
        external level, not a fixed R.  Any marked level kind
        (swing/EQ/HTF FVG edge/session/opening gap) counts as a
        level in the path; the target itself never does.  None
        when the path is clean (B2 then behaves as A, logged).
        """
        if target is None:
            return None
        if self._dol_map is None:
            self._dol_map = build_dol_map(
                self.snapshot, now=self.now, config=self.config)
        in_path = []
        for lv in (self._dol_map or {}).get("levels") or []:
            price = lv["price"]
            if sign * (price - entry) > 0 and \
                    sign * (target - price) > 0:
                in_path.append((sign * (price - entry), lv))
        if not in_path:
            return None
        in_path.sort(key=lambda item: item[0])
        level = in_path[0][1]
        return {"label": level["label"], "kind": level.get("kind"),
                "price": level["price"]}

    def _factor_metrics(self, sign, origin, zone, sweep_extreme,
                        sequence, entry, stop, target, width, labels):
        sweep_index = sequence["sweep_index"]
        confirmation_index = sequence.get("confirmation_index", self.t)
        sweep_candle = self.c5[sweep_index]
        sweep_history = self._sweep_history(
            sign, origin["price"], sweep_index)
        displacement_indices = [
            i for i in range(sweep_index, self.t + 1)
            if self._disp_at(i, sign)
        ]
        displacement_metrics = [
            self._displacement_candle_metrics(i, sign)
            for i in displacement_indices
        ]
        leg_minutes = (
            self.trigger["_close_time"] - sweep_candle["_start"]
        ).total_seconds() / 60.0
        leg_points = sign * (self.trigger["close"] - sweep_extreme)
        combined = self._combined_trend(sign, entry, sweep_extreme)
        context_4h = combined["trend_4h"]
        context_1h = combined["trend_1h"]
        combined_trend = combined["combined_trend"]
        combined_strength = combined["combined_strength"]
        combined_agreement = combined["combined_agreement"]
        local = self.trigger_local
        asia_open = datetime.combine(
            self.session_day, dtime(9, 0), tzinfo=BRISBANE)
        if dtime(9, 0) <= local.time() < dtime(18, 0):
            phase = "ASIA"
        elif local.time() >= dtime(18, 0) or local.time() < dtime(0, 30):
            phase = "LONDON"
        elif local.time() < dtime(7, 0):
            phase = "NEW_YORK"
        else:
            phase = "OTHER"
        entry_distance = sign * (entry - origin["price"])
        if width <= 40:
            stop_bucket = "<=40"
        elif width <= 60:
            stop_bucket = "40-60"
        elif width <= 80:
            stop_bucket = "60-80"
        else:
            stop_bucket = ">80"
        or_high = self._window_extreme(
            self.session_day, dtime(9, 0), dtime(9, 30), -1)
        or_low = self._window_extreme(
            self.session_day, dtime(9, 0), dtime(9, 30), 1)
        asia_high = self._window_extreme(
            self.session_day, dtime(9, 0), dtime(18, 0), -1,
            before=self.trigger["_start"])
        asia_low = self._window_extreme(
            self.session_day, dtime(9, 0), dtime(18, 0), 1,
            before=self.trigger["_start"])
        research = self._research_factors(sign, entry, stop, target)
        return {
            # v2 (12 Dec): H8-H13.  v3 (13 Dec): H14/H15.
            # v4 (13 Dec video blend, pre-first-session):
            # H16 stacked_dol + H17 macro_window + H18 premium.
            # v5 (13 Dec Brad sub-fields, pre-first-session):
            # BOS confirmation, zone grading, external target.
            # v6 (14 Dec phase 2, Andy): A/B/B2 London entries.
            # v7 (14 Dec phase 2, Andy 21:32): continuation entry.
            # v8 (14 Dec phase 2, Andy 21:34): entry at sweep.
            # v9 (14 Dec phase 2, Andy 21:37): 1m retrace entry.
            # v10 (14 Dec phase 2, Andy 21:42): stop sweep peak
            # +15, target next key level only, 2.0R both ways.
            # v11 (14 Dec, Andy 23:56): NY A+-only entries;
            # v12 (14 Dec, Andy 23:59): trigger-timing loosening;
            # ny_a_plus criteria block on plans/audits.
            "schema_version": 13,
            "labels": list(labels),
            **research,
            "displacement": {
                "confirmation": self._displacement_candle_metrics(
                    confirmation_index, sign),
                "trigger": self._displacement_candle_metrics(self.t, sign),
                "sweep_to_confirmation_candles": (
                    confirmation_index - sweep_index),
                "sweep_to_confirmation_minutes": (
                    self.c5[confirmation_index]["_start"]
                    - sweep_candle["_start"]).total_seconds() / 60.0,
                "sweep_to_trigger_candles": self.t - sweep_index,
                "sweep_to_trigger_minutes": leg_minutes,
                "displacement_candle_count": len(displacement_indices),
                "max_body_ratio": max(
                    (m["body_ratio"] for m in displacement_metrics
                     if m and m["body_ratio"] is not None), default=None),
                "max_expansion_multiple": max(
                    (m["expansion_multiple"] for m in displacement_metrics
                     if m and m["expansion_multiple"] is not None),
                    default=None),
                "leg_points": leg_points,
                "leg_stop_widths": leg_points / width if width else None,
                "leg_points_per_minute": (
                    leg_points / leg_minutes if leg_minutes else None),
            },
            "direction_context": {
                "direction": "LONG" if sign > 0 else "SHORT",
                "combined_trend": combined_trend,
                "combined_strength": combined_strength,
                "combined_agreement": combined_agreement,
                "trend_4h": context_4h,
                "trend_1h": context_1h,
                "ema_reclaim_1h": context_1h.get("ema20_reclaim"),
                "volume_profile": self._volume_profile_context(sign, entry),
                # H2 sub-fields (Andy 17 Dec 18:53, logging only):
                # VWAP anchors, structure bias, day-type/daily
                # bias classifier -- not a 19th factor.
                "vwap_daytype": self._vwap_daytype_context(sign, entry),
            },
            "entry_precision": {
                "origin_price": origin["price"],
                "entry_distance_points": entry_distance,
                "entry_distance_stop_widths": (
                    entry_distance / width if width else None),
                "entry_distance_atr15": (
                    entry_distance / self.atr15 if self.atr15 else None),
                "trigger_close_distance_points": sign * (
                    self.trigger["close"] - origin["price"]),
            },
            "stop": {
                "width_points": width,
                "width_bucket": stop_bucket,
                "sweep_extreme": sweep_extreme,
                "sweep_depth_beyond_origin_points": sign * (
                    origin["price"] - sweep_extreme),
                "stop_beyond_sweep_extreme_points": sign * (
                    sweep_extreme - stop),
            },
            "sweep": sweep_history,
            "session_timing": {
                "trigger_time_brisbane": local.isoformat(),
                "entry_hour_brisbane": local.hour,
                "entry_minute_brisbane": local.minute,
                "hour_bucket": f"{local.hour:02d}:00",
                "phase": phase,
                "minutes_since_asia_open": (
                    local - asia_open).total_seconds() / 60.0,
            },
            "zone": self._zone_metrics(
                sign, origin, zone or sequence.get("zone"),
                sweep_index, sweep_extreme),
            "origin_zone_grade": sequence.get("origin_zone_grade"),
            "origin_zone": sequence.get("origin_zone"),
            "range_context": {
                "opening_range_low": or_low,
                "opening_range_high": or_high,
                "opening_range_width_points": (
                    or_high - or_low
                    if or_low is not None and or_high is not None else None),
                "origin_in_opening_range": bool(
                    or_low is not None and or_high is not None
                    and or_low <= origin["price"] <= or_high),
                "asia_low_before_trigger": asia_low,
                "asia_high_before_trigger": asia_high,
                "asia_range_width_points": (
                    asia_high - asia_low
                    if asia_low is not None and asia_high is not None
                    else None),
                "entry_position_in_asia_range_fraction": (
                    (entry - asia_low) / (asia_high - asia_low)
                    if asia_low is not None and asia_high is not None
                    and asia_high > asia_low else None),
            },
            "pd_eq": self._pd_eq_context(sign, entry),
            "entry_model": self._entry_model(
                sign, origin, sequence, sweep_history),
            "bos_confirmation": self._bos_context(
                sign, origin, sequence, sweep_extreme),
            "stacked_dol": self._stacked_dol_context(
                sign, entry, target, sequence, sweep_extreme,
                sweep_index),
            "macro_window": self._macro_context(),
            "premium_discount": self._premium_context(
                sign, entry, sweep_extreme, sweep_index),
            "continuation": sequence.get("continuation"),
            "planned": {
                "planned_rr": (
                    abs(target - entry) / width if width else None),
                "target_distance_points": abs(target - entry),
                "atr15_points": self.atr15,
                "atr1h_points": self.atr1h,
            },
        }

    def _labels(self, sign, origin, zone, sweep_index, cluster_labels,
                sweep_extreme, sequence=None, entry=None):
        labels = []
        # Second sweep: a completed prior sweep event at this origin
        # in the session day, then price retraced away before the
        # current sweep (Andy's first-retrace / second-sweep chart).
        sweep_history = self._sweep_history(
            sign, origin["price"], sweep_index)
        if sweep_history["is_second_or_later_sweep"] and (
                sweep_history["retrace_between_sweeps_points"] or 0) > 0:
            labels.append("SECOND_SWEEP")
        if origin["label"].startswith("ASIA") and any(
                label.startswith("ASIA") for label in cluster_labels):
            labels.append("ASIA_RANGE")
        if zone is not None:
            labels.append("HTF_FVG")
            zone_low_o = sign * (zone["lower"] if sign > 0 else zone["upper"])
            zone_high_o = sign * (zone["upper"] if sign > 0 else zone["lower"])
            if zone_high_o > zone_low_o and \
                    (zone_high_o - sign * sweep_extreme) \
                    / (zone_high_o - zone_low_o) >= 0.5:
                labels.append("HTF_FVG_DEPTH")
        if sign < 0 and self.config.kind == "ANDY":
            labels.append("SHORT_MIRROR")
        # Opening-range retest: origin inside Asia first-30m range.
        or_high = self._window_extreme(
            self.session_day, dtime(9, 0), dtime(9, 30), -1)
        or_low = self._window_extreme(
            self.session_day, dtime(9, 0), dtime(9, 30), 1)
        if or_low is not None and or_high is not None and \
                or_low <= origin["price"] <= or_high:
            labels.append("OPENING_RANGE_RETEST")
        # Bias / EMA context, logged never gating.
        closes_1h = [c["close"] for c in self.c1h[-80:]]
        ema50 = _ema(closes_1h, 50)
        ema20 = _ema(closes_1h, 20)
        if ema50 is not None and closes_1h:
            agree = sign * (closes_1h[-1] - ema50) > 0
            labels.append("BIAS_AGREE" if agree else "BIAS_AGAINST")
        if ema20 is not None and sign * (self.trigger["close"] - ema20) > 0 \
                and sign * (sweep_extreme - ema20) < 0:
            labels.append("EMA_RECLAIM")
        profile = self._volume_profile_context(
            sign, self.trigger["close"])
        if profile and profile.get("favourable_value_position"):
            labels.append("BELOW_VALUE")
        # H14/H15 labels (logging only, 13 Dec amendment).
        pd_eq = self._pd_eq_context(
            sign, entry if entry is not None else self.trigger["close"])
        if pd_eq.get("aligned") is True:
            labels.append("PD_EQ_ALIGNED")
        elif pd_eq.get("aligned") is False:
            labels.append("PD_EQ_AGAINST")
        if sequence is not None:
            model = self._entry_model(
                sign, origin, sequence, sweep_history)
            if model["model"] == "failure_swing":
                labels.append("FAILURE_SWING")
            elif model["model"] == "re_sweep":
                labels.append("RE_SWEEP")
        # H16-H18 labels (logging only, 13 Dec video blend).
        macro = self._macro_context()
        if macro.get("in_macro_window"):
            labels.append("MACRO_WINDOW")
        if entry is not None:
            premium = self._premium_context(
                sign, entry, sweep_extreme, sweep_index)
            if premium.get("premium_entry"):
                labels.append("PREMIUM_ENTRY")
            elif premium.get("location") == "DISCOUNT":
                labels.append("DISCOUNT_ENTRY")
        if len(cluster_labels) >= 3:
            labels.append("STACKED_DOL")
        # Brad sub-field labels (logging only, 13 Dec).
        if sequence is not None:
            bos = self._bos_context(
                sign, origin, sequence, sweep_extreme)
            if bos["bos_confirmed"]:
                labels.append("BOS_CONFIRMED")
        zone_metrics = self._zone_metrics(
            sign, origin, zone, sweep_index, sweep_extreme)
        if zone_metrics:
            labels.append(f"ZONE_{zone_metrics.get('zone_grade')}")
            labels.append(
                "FRESH_ZONE" if zone_metrics["fresh"]
                else "MITIGATED_ZONE")
            if zone_metrics["institutional"]:
                labels.append("INSTITUTIONAL_ZONE")
            if zone_metrics["liquidity_in_front"]:
                labels.append("LIQUIDITY_IN_FRONT")
        if any(label.startswith(("ASIA", "LONDON", "NY", "PD",
                                  "PW", "RTH"))
               for label in cluster_labels):
            labels.append("EXTERNAL_TARGET")
        elif cluster_labels:
            labels.append("INTERNAL_TARGET")
        # VWAP/day-type/structure labels (logging only, 17 Dec).
        vd = self._vwap_daytype_context(
            sign, entry if entry is not None else self.trigger["close"])
        if vd.get("available"):
            label_day = vd["day_type"]["label"]
            if label_day in ("TREND_UP", "TREND_DOWN", "RANGE"):
                labels.append(f"DAY_TYPE_{label_day}")
            bias = vd["daily_bias"]["bias"]
            if bias in ("LONG", "SHORT"):
                labels.append(f"DAILY_BIAS_{bias}")
            daily_vwap = vd["vwap"]["daily"]
            if daily_vwap.get("position") in ("ABOVE", "BELOW"):
                labels.append(f"VWAP_{daily_vwap['position']}")
            struct = vd["structure_bias"]["combined"]
            if struct in ("BULLISH", "BEARISH"):
                agree = (struct == "BULLISH") == (sign > 0)
                labels.append(
                    "STRUCTURE_AGREE" if agree else "STRUCTURE_AGAINST")
        # H13 inverse-bias labels (logging only, 17 Dec 18:56).
        dxy = (self._research_context(sign)["es"]
               .get("inverse_bias") or {}).get("dxy") or {}
        if dxy.get("agree_with_direction") is True:
            labels.append("DXY_AGREE")
        elif dxy.get("agree_with_direction") is False:
            labels.append("DXY_AGAINST")
        quality = {"SECOND_SWEEP", "HTF_FVG_DEPTH", "ASIA_RANGE"}
        if len(quality & set(labels)) >= 2:
            labels.append("V2_A_PLUS")
        return labels

    def _in_ny_window(self, local):
        """NY A+ entry window 00:45-07:00 Brisbane, Tue-Sat mornings
        (Mon 00:45 Brisbane is Sunday in NY, market closed)."""
        cfg = self.config
        return local.weekday() in (1, 2, 3, 4, 5) and \
            dtime(*cfg.ny_entry_start) <= local.time() \
            < dtime(*cfg.ny_entry_end)


    def _combined_trend(self, sign, entry, sweep_extreme):
        """Combined 1H/4H trend vs entry direction (H2 logic,
        shared by factor logging and the bias compass)."""
        context_4h = self._trend_context(
            self.c4h, sign, entry, sweep_extreme)
        context_1h = self._trend_context(
            self.c1h, sign, entry, sweep_extreme)
        trends = [context_4h.get("trend"), context_1h.get("trend")]
        if trends[0] == trends[1] and trends[0] in ("BULLISH", "BEARISH"):
            combined_trend = trends[0]
            combined_strength = "BOTH_AGREE"
        elif "BULLISH" in trends and "BEARISH" in trends:
            combined_trend = "CONFLICT"
            combined_strength = "CONFLICT"
        elif "BULLISH" in trends or "BEARISH" in trends:
            combined_trend = (
                "BULLISH" if "BULLISH" in trends else "BEARISH")
            combined_strength = "ONE_TIMEFRAME"
        else:
            combined_trend = "NEUTRAL"
            combined_strength = "NONE"
        wanted = "BULLISH" if sign > 0 else "BEARISH"
        opposite = "BEARISH" if sign > 0 else "BULLISH"
        combined_agreement = (
            "AGREE" if combined_trend == wanted else
            "AGAINST" if combined_trend == opposite else "NEUTRAL")
        return {
            "combined_trend": combined_trend,
            "combined_strength": combined_strength,
            "combined_agreement": combined_agreement,
            "trend_4h": context_4h,
            "trend_1h": context_1h,
        }

    def _bias_compass(self, sign, origin, zone, sequence, sweep_extreme,
                      entry, target, planned_rr, labels):
        """Bias compass (Andy 17 Dec 2026 18:48): bias points the
        city at a direction, it does not hard-gate.  Aligned and
        neutral setups pass unchanged; a counter-bias setup
        (combined 1H/4H trend AGAINST the entry) needs a stronger
        grade -- planned RR>=counter_bias_min_rr AND one of
        second sweep / stacked DOL>=counter_bias_min_stacked /
        BOS-confirmed -- or it audits BIAS_COUNTER_WEAK."""
        combined = self._combined_trend(sign, entry, sweep_extreme)
        stacked = self._stacked_dol_context(
            sign, entry, target, sequence, sweep_extreme,
            sequence["sweep_index"])
        bos = self._bos_context(sign, origin, sequence, sweep_extreme)
        criteria = {
            "planned_rr_ge_3": bool(
                planned_rr is not None
                and planned_rr >= self.config.counter_bias_min_rr),
            "second_sweep": "SECOND_SWEEP" in labels,
            "stacked_dol_ge3": (
                (stacked.get("stacked_count") or 0)
                >= self.config.counter_bias_min_stacked),
            "bos_confirmed": bool(bos.get("bos_confirmed")),
        }
        counter = combined["combined_agreement"] == "AGAINST"
        # Andy 22 Dec 2026 09:39: F has no RR rule, so the
        # counter-bias RR>=3 component does not apply to F;
        # direction evidence (second sweep / stacked / BOS)
        # is still required for a counter-bias F entry.
        rr_exempt = bool(getattr(
            self.config, "counter_bias_rr_exempt", False))
        criteria["rr_exempt"] = rr_exempt
        evidence = (criteria["second_sweep"]
                    or criteria["stacked_dol_ge3"]
                    or criteria["bos_confirmed"])
        strong = bool(evidence if rr_exempt else
                      criteria["planned_rr_ge_3"] and evidence)
        pd_eq = self._pd_eq_context(sign, entry)
        return {
            "combined_trend": combined["combined_trend"],
            "combined_strength": combined["combined_strength"],
            "combined_agreement": combined["combined_agreement"],
            "trend_1h": combined["trend_1h"].get("trend"),
            "trend_4h": combined["trend_4h"].get("trend"),
            "pd_eq_bias": pd_eq.get("bias"),
            "pd_eq_aligned": pd_eq.get("aligned"),
            "counter_bias": counter,
            "strong_grade": strong if counter else None,
            "criteria": criteria,
            "stacked_count": stacked.get("stacked_count"),
            "planned_rr": planned_rr,
            "min_rr": (None if rr_exempt
                       else self.config.counter_bias_min_rr),
            "verdict": (
                "COUNTER_WEAK" if counter and not strong else
                "COUNTER_STRONG" if counter else
                "ALIGNED" if combined["combined_agreement"] == "AGREE"
                else "NEUTRAL"),
        }

    def _session_bias_votes(self, cs, ext, sign):
        """Five session-bias votes over closed 15m candles cs
        (ext = cs plus 4h pre-session for swing structure)."""
        price = cs[-1]["close"]
        drive = price - cs[0]["open"]
        hi = max(c["high"] for c in cs)
        lo = min(c["low"] for c in cs)
        pos = (price - lo) / (hi - lo) if hi > lo else 0.5
        t_hi = max(cs, key=lambda c: c["high"])["_start"]
        t_lo = min(cs, key=lambda c: c["low"])["_start"]
        last_exp = 1 if t_hi > t_lo else -1
        # Session VWAP from the same closed 15m candles (cheap;
        # matches backtest coding exactly).
        vwap, _, _ = self._vwap_of(cs)
        vwap_slope = None
        if vwap is not None and len(cs) > 4:
            earlier, _, _ = self._vwap_of(cs[:-4])  # 1h ago
            if earlier is not None:
                vwap_slope = vwap - earlier
        disp_bull = disp_bear = 0
        for c in cs:
            body = c["close"] - c["open"]
            rng = c["high"] - c["low"]
            if rng > 0 and abs(body) >= 0.6 * rng and abs(body) >= 25:
                if body > 0:
                    disp_bull += 1
                else:
                    disp_bear += 1
        struct_bias = self._structure_bias(ext, sign)["bias"]
        struct = (1 if struct_bias == "BULLISH"
                  else -1 if struct_bias == "BEARISH" else 0)
        drive_pts = self.config.session_bias_drive_points
        parts = {
            "drive": (1 if drive >= drive_pts
                      else -1 if drive <= -drive_pts else 0),
            "vwap": (1 if vwap is not None and vwap_slope is not None
                     and price > vwap and vwap_slope > 0
                     else -1 if vwap is not None
                     and vwap_slope is not None
                     and price < vwap and vwap_slope < 0 else 0),
            "disp": (1 if disp_bull > disp_bear
                     else -1 if disp_bear > disp_bull else 0),
            "range": (1 if pos >= 0.65 and last_exp == 1
                      else -1 if pos <= 0.35 and last_exp == -1 else 0),
            "struct": struct,
        }
        return {
            "score": sum(parts.values()), "parts": parts,
            "drive_points": drive, "price": price,
            "session_high": hi, "session_low": lo,
            "pos_in_range": pos, "vwap": vwap,
            "vwap_slope_1h": vwap_slope,
            "disp_bull": disp_bull, "disp_bear": disp_bear,
        }

    def _session_bias(self, sign):
        """Session bias (Andy 22 Dec 2026): read the session the
        way Andy did -- 22 Dec bearish Asia displacement/FVG
        staircase while city longed; 15/17/21 Dec bullish Asia
        while city shorted.  Five votes from closed 15m candles
        since session open (Asia 09:00, London 18:00 Brisbane):
        drive, session VWAP position+slope, displacement balance,
        range position + last expansion, 15m swing structure
        (incl. 4h pre-session for swings).  FVG-stack and PD-EQ
        votes were tested and dropped (counter trades profitable).
        Returns dict with score/bias/verdict; gate applied by
        caller once session >= config.session_bias_min_minutes,
        or from session_bias_early_min_minutes on a strong read
        (|score| >= session_bias_early_min_score, Andy 22 Dec
        evening -- weak early reads are the opening-sweep fake
        and stay ungated).  London inherits Asia (Andy 22 Dec
        evening): a strong Asia final score (|score| >=
        session_bias_inherit_min_asia_score at 18:00) gates
        counter-Asia entries for London's first
        session_bias_inherit_minutes, auditing
        SESSION_BIAS_COUNTER_INHERITED -- carrying Asia past
        60m backtested harmful (winning sweep-reversals), the
        first hour is the leak.  Decayed carry + effective
        score logged only."""
        cache = getattr(self, "_session_bias_cache", None)
        if cache is None:
            cache = self._session_bias_cache = {}
        cache_key = (self.trigger["_start"] if self.trigger else None,
                     sign)
        if cache_key in cache:
            return cache[cache_key]
        out = {"available": False, "score": 0, "bias": "NEUTRAL",
               "verdict": "NEUTRAL", "parts": {}, "session": None,
               "minutes": None, "gate_active": False,
               "early_gate_active": False, "drive_points": 0.0,
               "asia_final_score": None, "asia_final_parts": None,
               "inherited_carry": None, "effective_score": None,
               "inherited_verdict": "NEUTRAL",
               "inherited_gate_active": False}
        if self.trigger_local is None or self.session_day is None:
            cache[cache_key] = out
            return out
        local = self.trigger_local
        day = self.session_day
        if dtime(9, 0) <= local.time() < dtime(18, 0):
            name = "ASIA"
            start = datetime.combine(day, dtime(9, 0), tzinfo=BRISBANE)
        elif local.time() >= dtime(18, 0):
            name = "LONDON"
            start = datetime.combine(day, dtime(18, 0), tzinfo=BRISBANE)
        elif local.time() < dtime(0, 30):
            # session_day already points at the prior Asia/London
            # day for post-midnight triggers, so London started
            # 18:00 on session_day (was day-1: scored ~30h).
            name = "LONDON"
            start = datetime.combine(day, dtime(18, 0), tzinfo=BRISBANE)
        else:
            cache[cache_key] = out
            return out  # NY paused / settle: no session gate
        minutes = (local - start).total_seconds() / 60.0
        out.update({"session": name, "minutes": minutes})
        cs = [c for c in self.c15
              if c.get("_start") is not None
              and start <= c["_start"].astimezone(BRISBANE)
              and c["_start"] <= self.trigger["_start"]]
        # London inherits Asia: Asia final score frozen at 18:00
        # (09:00-18:00 closed 15m candles of session_day; London
        # candles never leak into it).  Computed even when
        # London's own read is not yet available (<2 candles).
        if name == "LONDON" and \
                self.config.session_bias_inherit_gate:
            asia_start = datetime.combine(
                day, dtime(9, 0), tzinfo=BRISBANE)
            asia_end = datetime.combine(
                day, dtime(18, 0), tzinfo=BRISBANE)
            asia_cs = [c for c in self.c15
                       if c.get("_start") is not None
                       and asia_start
                       <= c["_start"].astimezone(BRISBANE) < asia_end]
            if len(asia_cs) >= 2:
                asia_ext = [c for c in self.c15
                            if c.get("_start") is not None
                            and asia_start - timedelta(hours=4)
                            <= c["_start"].astimezone(BRISBANE)
                            < asia_end]
                asia = self._session_bias_votes(
                    asia_cs, asia_ext, sign)
                asia_score = asia["score"]
                cap = self.config.session_bias_inherit_carry_cap
                horizon = (self.config
                           .session_bias_inherit_carry_horizon_minutes)
                carry = (max(-cap, min(cap, self.config
                             .session_bias_inherit_carry_fraction
                             * asia_score))
                         * max(0.0, 1.0 - minutes / horizon)
                         if horizon > 0 else 0.0)
                out.update({
                    "asia_final_score": asia_score,
                    "asia_final_parts": asia["parts"],
                    "inherited_carry": carry,
                    "inherited_verdict": (
                        "COUNTER" if asia_score != 0
                        and (asia_score > 0) != (sign > 0)
                        else "ALIGNED" if asia_score != 0
                        else "NEUTRAL"),
                    "inherited_gate_active": bool(
                        minutes
                        < self.config.session_bias_inherit_minutes
                        and abs(asia_score) >= self.config
                        .session_bias_inherit_min_asia_score),
                })
        if len(cs) < 2:
            # Own read not formed; inherited gate may still apply.
            out["available"] = bool(
                out["asia_final_score"] is not None)
            if out["asia_final_score"] is not None:
                out["effective_score"] = out["inherited_carry"]
            cache[cache_key] = out
            return out
        ext = [c for c in self.c15
               if c.get("_start") is not None
               and start - timedelta(hours=4)
               <= c["_start"].astimezone(BRISBANE)
               and c["_start"] <= self.trigger["_start"]]
        votes = self._session_bias_votes(cs, ext, sign)
        score = votes["score"]
        min_score = self.config.session_bias_min_score
        bias = ("LONG" if score >= min_score
                else "SHORT" if score <= -min_score else "NEUTRAL")
        wanted = "LONG" if sign > 0 else "SHORT"
        verdict = ("ALIGNED" if bias == wanted
                   else "COUNTER" if bias != "NEUTRAL" else "NEUTRAL")
        out.update(votes)
        out.update({
            "available": True,
            "bias": bias, "verdict": verdict,
            "gate_active": bool(
                minutes >= self.config.session_bias_min_minutes),
            "early_gate_active": bool(
                self.config.session_bias_early_min_minutes
                <= minutes
                < self.config.session_bias_min_minutes
                and abs(score)
                >= self.config.session_bias_early_min_score),
            "effective_score": (
                score + out["inherited_carry"]
                if out["inherited_carry"] is not None else score),
        })
        cache[cache_key] = out
        return out

    def _ny_a_plus(self, sign, origin, zone, sequence, sweep_extreme,
                   entry, target, planned_rr, labels):
        """A+ score for NY entries (Andy 14 Dec 23:56): all normal
        gates (already passed) PLUS >=2 of (a) second sweep,
        (b) stacked DOL>=3 at target, (c) BOS-confirmed trigger,
        (d) planned RR>=2.5, (e) origin zone present.  Each
        criterion logged."""
        stacked = self._stacked_dol_context(
            sign, entry, target, sequence, sweep_extreme,
            sequence["sweep_index"])
        bos = self._bos_context(sign, origin, sequence, sweep_extreme)
        criteria = {
            "second_sweep": "SECOND_SWEEP" in labels,
            "stacked_dol_ge3": (stacked.get("stacked_count") or 0) >= 3,
            "bos_confirmed": bool(bos.get("bos_confirmed")),
            "planned_rr_ge_2_5": bool(
                planned_rr is not None
                and planned_rr >= self.config.ny_a_plus_min_rr),
            "origin_zone_present": zone is not None,
        }
        score = sum(criteria.values())
        return {
            "criteria": criteria,
            "score": score,
            "min_criteria": self.config.ny_a_plus_min_criteria,
            "is_a_plus": score >= self.config.ny_a_plus_min_criteria,
            "stacked_count": stacked.get("stacked_count"),
            "planned_rr": planned_rr,
        }

    def _holiday_paused(self, when=None):
        """Andy 20 Dec 2026 pre-freeze: Thu 24/31 Dec London
        sessions (18:00 Brisbane to 00:30 next day) paused for
        new entries; logging kept as HOLIDAY_PAUSED."""
        local = when.astimezone(BRISBANE) if when else self.trigger_local
        for iso in self.config.holiday_paused_london_dates:
            start = datetime.combine(
                datetime.fromisoformat(iso).date(),
                dtime(*self.config.london_entry_start), tzinfo=BRISBANE)
            end = start + timedelta(hours=6, minutes=30)
            if start <= local < end:
                return iso
        return None

    def _session_gate(self, sign, origin, sweep, when=None):
        """None if entries allowed at trigger time, else reason.
        "NY_A_PLUS" means NY window: caller must pass A+ check."""
        local = when.astimezone(BRISBANE) if when else self.trigger_local
        cfg = self.config
        if cfg.kind == "ANDY":
            # Phase 2 (Andy, 14 Dec 2026): Asia AND London entries,
            # plus NY A+-only (23:56).  Asia 09:15-17:00, settle
            # gap 17:00-18:00, London 18:00-00:30, NY settle
            # 00:30-00:45, NY A+ 00:45-07:00 (all Brisbane).
            if local.weekday() < 5 and \
                    dtime(*cfg.asia_entry_start) <= local.time() \
                    < dtime(*cfg.asia_entry_end):
                return None
            if (local.weekday() < 5 and local.time()
                    >= dtime(*cfg.london_entry_start)) or \
                    (local.weekday() in (1, 2, 3, 4, 5)
                     and local.time() < dtime(*cfg.london_entry_end)):
                return None
            if self._in_ny_window(local):
                return "NY_A_PLUS"
            return "OUT_OF_SESSION"
        if local.weekday() >= 5 and not (
                local.weekday() == 5 and local.time() < dtime(0, 30)):
            return "OUT_OF_SESSION"
        t = local.time()
        if dtime(*cfg.asia_entry_start) <= t < dtime(*cfg.comparator_asia_end):
            return None
        if t >= dtime(*cfg.comparator_london_start) \
                or t < dtime(*cfg.comparator_london_end):
            return None
        return "OUT_OF_SESSION"

    def _finish_plan(self, sign, origin, sweep, entry, stop, target,
                     dol_label, dol_price, cluster_labels, zone,
                     sweep_extreme, sequence, trigger_close_time=None,
                     fresh_minutes=None):
        """Session/news/freshness/guard gates, then the trade plan."""
        width = abs(entry - stop)
        planned_rr = abs(target - entry) / width if width else None
        holiday = self._holiday_paused(when=trigger_close_time)
        if holiday:
            self._audit(
                "HOLIDAY_PAUSED", sign, origin, sweep,
                detail=(f"Holiday London session {holiday} paused "
                        f"(Andy 20 Dec 2026 pre-freeze decision); "
                        f"logged separately, outside sample"),
                planned_rr=planned_rr, entry=entry, stop=stop,
                target=target)
            return None
        gate = self._session_gate(sign, origin, sweep,
                                  when=trigger_close_time)
        ny_a_plus = None
        if gate == "NY_A_PLUS":
            # NY entries only if A+ (Andy 14 Dec 23:56); all other
            # gates below still apply.  Non-A+ audits, no signal.
            labels_pre = self._labels(
                sign, origin, zone, sequence["sweep_index"],
                cluster_labels, sweep_extreme,
                sequence=sequence, entry=entry)
            ny_a_plus = self._ny_a_plus(
                sign, origin, zone, sequence, sweep_extreme,
                entry, target, planned_rr, labels_pre)
            if self.config.ny_entries_paused:
                self._audit(
                    "NY_PAUSED", sign, origin, sweep,
                    detail=(f"NY entries paused (Andy 19 Dec 2026); "
                            f"A+ score {ny_a_plus['score']}/"
                            f"{ny_a_plus['min_criteria']} criteria "
                            f"{ny_a_plus['criteria']}"),
                    planned_rr=planned_rr, entry=entry, stop=stop,
                    target=target, ny_a_plus=ny_a_plus)
                return None
            if not ny_a_plus["is_a_plus"]:
                self._audit(
                    "NY_NOT_A_PLUS", sign, origin, sweep,
                    detail=(f"A+ score {ny_a_plus['score']}/"
                            f"{ny_a_plus['min_criteria']} criteria "
                            f"{ny_a_plus['criteria']}"),
                    planned_rr=planned_rr, entry=entry, stop=stop,
                    target=target, ny_a_plus=ny_a_plus)
                return None
        elif gate:
            self._audit(gate, sign, origin, sweep, planned_rr=planned_rr,
                        entry=entry, stop=stop, target=target)
            return None
        news = self._news_paused(when=trigger_close_time)
        if news:
            self._audit("NEWS_SITOUT", sign, origin, sweep, detail=news,
                        planned_rr=planned_rr, entry=entry, stop=stop,
                        target=target)
            return None
        trigger_close = trigger_close_time or self.trigger["_close_time"]
        age = (self.now - trigger_close).total_seconds() / 60.0
        if age > (fresh_minutes or self.config.trigger_fresh_minutes):
            self._audit("STALE_TRIGGER", sign, origin, sweep,
                        planned_rr=planned_rr, entry=entry, stop=stop,
                        target=target)
            return None
        current = self.current_ask if sign > 0 else self.current_bid
        # Retrospective 1m entries fill at trigger close; the
        # poll-time price must not no-chase them after the fact.
        if trigger_close_time is None and current is not None \
                and width and sign * (current - entry) > \
                self.config.no_chase_r * width:
            self._audit("NO_CHASE", sign, origin, sweep,
                        planned_rr=planned_rr, entry=entry, stop=stop,
                        target=target)
            return None
        block = self._guard_block(sign, origin)
        if block:
            self._audit(block, sign, origin, sweep, planned_rr=planned_rr,
                        entry=entry, stop=stop, target=target)
            return None
        labels = self._labels(sign, origin, zone, sequence["sweep_index"],
                              cluster_labels, sweep_extreme,
                              sequence=sequence, entry=entry)
        if sequence.get("trend_target_extended"):
            labels = labels + ["TREND_TARGET_EXTENDED"]
        trend_runner = None
        two_stage = sequence.get("two_stage") or {}
        two_stage_on = bool(two_stage.get("eligible")) and \
            self.config.variant in \
            ("V2.1-A", "V2.1-B", "V2.1-B2", "V2.1-D", "V2.1-E")
        if (sequence.get("trend_aligned") and
                self.config.variant in ("V2.1-A", "V2.1-B", "V2.1-D", "V2.1-E")) \
                or two_stage_on:
            labels = labels + (["TWO_STAGE_ENTRY", "ASIA_PROVISIONAL"]
                               if two_stage_on else ["TREND_RUNNER"])
            # Cap at trading-day end: next 09:00 Brisbane.
            local_trigger = trigger_close.astimezone(BRISBANE)
            cap = datetime.combine(
                local_trigger.date(), dtime(9, 0), tzinfo=BRISBANE)
            if cap <= local_trigger:
                cap += timedelta(days=1)
            trend_runner = {
                "enabled": True,
                "levels": sequence.get("runner_levels") or [],
                "cap_time": cap.isoformat(),
                "max_extensions":
                    self.config.trend_runner_max_extensions,
                "trail_buffer_points":
                    self.config.trend_runner_trail_buffer_points,
                "two_stage": two_stage_on,
                "two_stage_detail": two_stage if two_stage_on else None,
            }
        if ny_a_plus:
            labels = labels + ["NY_A_PLUS"]
        ny_gap = self._ny_gap_context(sign, entry)
        if ny_gap.get("retested_in_asia") and ny_gap.get("entry_near_gap"):
            labels = labels + ["NY_GAP_RETEST"]
            if ny_gap.get("reversal_entry"):
                labels = labels + ["NY_GAP_REVERSAL"]
        # Bias compass (Andy 17 Dec 18:48): counter-bias Andy-variant
        # setups need the stronger grade or they audit
        # BIAS_COUNTER_WEAK with plan levels; aligned/neutral pass
        # unchanged.  Comparator C stays pure R8 (no compass).
        bias_compass = None
        if self.config.kind == "ANDY":
            bias_compass = self._bias_compass(
                sign, origin, zone, sequence, sweep_extreme,
                entry, target, planned_rr, labels)
            if bias_compass["verdict"] == "COUNTER_WEAK" and \
                    not getattr(self.config,
                                "bias_compass_exempt", False):
                self._audit(
                    "BIAS_COUNTER_WEAK", sign, origin, sweep,
                    detail=(
                        f"counter-bias vs {bias_compass['combined_trend']} "
                        f"combined ({bias_compass['combined_strength']}, "
                        f"1H {bias_compass['trend_1h']}, "
                        f"4H {bias_compass['trend_4h']}); needs "
                        + ("second sweep / stacked DOL>=3 / BOS "
                           "(RR-exempt variant); criteria "
                           if bias_compass.get("min_rr") is None else
                           f"RR>={bias_compass['min_rr']} plus second "
                           f"sweep / stacked DOL>=3 / BOS; criteria ")
                        + f"{bias_compass['criteria']}"),
                    planned_rr=planned_rr, entry=entry, stop=stop,
                    target=target, ny_a_plus=ny_a_plus,
                    bias_compass=bias_compass)
                return None
            if bias_compass["verdict"] == "COUNTER_STRONG":
                labels = labels + ["BIAS_COUNTER_STRONG"]
        # Session bias gate (Andy 22 Dec 2026): once the session
        # is >=120m old, counter-session-bias entries audit
        # SESSION_BIAS_COUNTER with plan levels, no entry.
        # Early layer (Andy 22 Dec evening): from 60m a strong
        # read (|score|>=4) audits SESSION_BIAS_COUNTER_EARLY.
        # London inherits Asia (Andy 22 Dec evening): strong
        # Asia final gates counter-Asia entries in London's
        # first 60m, auditing SESSION_BIAS_COUNTER_INHERITED.
        # Aligned/neutral/weak-early pass; compass unchanged.
        session_bias = None
        if self.config.kind == "ANDY" and \
                self.config.session_bias_gate:
            session_bias = self._session_bias(sign)
            own_block = session_bias["verdict"] == "COUNTER" and \
                (session_bias["gate_active"] or
                 session_bias["early_gate_active"])
            inherited_block = \
                session_bias.get("inherited_gate_active") and \
                session_bias.get("inherited_verdict") == "COUNTER"
            if own_block or inherited_block:
                self._audit(
                    ("SESSION_BIAS_COUNTER"
                     if own_block
                     and session_bias["gate_active"]
                     else "SESSION_BIAS_COUNTER_EARLY"
                     if own_block
                     else "SESSION_BIAS_COUNTER_INHERITED"),
                    sign, origin, sweep,
                    detail=(
                        f"counter {session_bias['session']} session "
                        f"bias {session_bias['bias']} score "
                        f"{session_bias['score']} parts "
                        f"{session_bias['parts']} drive "
                        f"{session_bias['drive_points']:.0f}pts at "
                        f"{session_bias['minutes']:.0f}m into session "
                        f"asia_final "
                        f"{session_bias.get('asia_final_score')} "
                        f"carry {session_bias.get('inherited_carry')} "
                        f"effective "
                        f"{session_bias.get('effective_score')}"),
                    planned_rr=planned_rr, entry=entry, stop=stop,
                    target=target, ny_a_plus=ny_a_plus,
                    bias_compass=bias_compass,
                    session_bias=session_bias)
                return None
            if session_bias["verdict"] == "ALIGNED":
                labels = labels + ["SESSION_BIAS_ALIGNED"]
            if session_bias.get("inherited_gate_active") and \
                    session_bias.get("inherited_verdict") == "ALIGNED":
                labels = labels + ["SESSION_BIAS_INHERITED_ALIGNED"]
        entry_model = self._entry_model(
            sign, origin, sequence,
            self._sweep_history(sign, origin["price"],
                                sequence["sweep_index"]))
        pd_eq = self._pd_eq_context(sign, entry)
        plan = {
            "phase": SHADOW_PHASE,
            "variant": self.config.variant,
            "entry_model": entry_model["model"],
            "pd_eq_bias": pd_eq.get("bias"),
            "pd_eq_aligned": pd_eq.get("aligned"),
            "direction": "LONG" if sign > 0 else "SHORT",
            "entry": entry,
            "stop": stop,
            "target": target,
            "dol_price": dol_price,
            "dol_label": dol_label,
            "origin_label": origin["label"],
            "origin_price": origin["price"],
            "planned_rr": planned_rr,
            "stop_width_points": width,
            "trigger_time": trigger_close.isoformat(),
            "opened_at": trigger_close.isoformat(),
            "labels": labels,
            "be_mode": self.config.be_mode,
            # Trend extension: nearest key level is B2's BE
            # trigger (Andy 18 Dec); B partial/BE +2R unchanged,
            # A/D/E full to extended target.
            "be_external_level": (
                sequence.get("nearest_level")
                if sequence.get("trend_target_extended")
                and self.config.be_mode == "EXTERNAL_LEVEL"
                and sequence.get("nearest_level")
                else self._be_external_level(sign, entry, target)),
            "trend_target_extended": bool(
                sequence.get("trend_target_extended")),
            "nearest_level": sequence.get("nearest_level"),
            "trend_runner": trend_runner,
            "two_stage": two_stage if two_stage_on else None,
            "partial_fraction": self.config.partial_fraction,
            "partial_r": self.config.partial_r
            if self.config.partial_fraction else None,
            "be_after_r": self.config.be_after_r
            if self.config.partial_fraction else None,
            "plus1r_lock_enabled": self.config.plus1r_lock_enabled,
            "plus1r_lock_r": self.config.plus1r_lock_r,
            "ny_a_plus": ny_a_plus,
            "ny_gap": ny_gap,
            "bias_compass": bias_compass,
            "session_bias": session_bias,
            "session": "NEW_YORK" if ny_a_plus else None,
            "sequence_audit": sequence,
            "factor_metrics": self._factor_metrics(
                sign, origin, zone, sweep_extreme, sequence,
                entry, stop, target, width, labels),
        }
        return plan

    # -- Andy variants (A/B) ------------------------------------------

    def evaluate_andy(self, sign):
        """Phase 2 sweep -> displacement -> 1m retrace entry.

        Andy, 14 Dec 2026 21:32/21:34/21:37: sweep of a key level
        flagged + reclaimed, initial 5M displacement away toward
        the opposing draw on liquidity, then ENTRY ON THE 1M
        RETRACE: price retraces toward the swept level, fails to
        make a new extreme (lower high / higher low vs sweep
        extreme), enter on the 1m reversal/continuation candle
        (displacement-quality body closing beyond the prior 1m
        extreme).  Evaluated retrospectively each poll over 1m
        candles, so triggers between polls are caught at their
        correct time/price (freshness window 35m).  Stop beyond
        the retrace extreme + buffer (15pt floor / 80pt cap) --
        the lower-high/higher-low invalidation; sweep-extreme
        stop would have failed today's short RR bar.  Target
        opposing DOL, 2.0R floor, short mirror 3.0R max 1/day,
        FVG never a target, origin zone logged grade only.
        Asia + London entries.
        """
        cfg = self.config
        t = self.t
        self._flag_sweeps(sign)
        plans = []
        earliest = max(1, t - cfg.trigger_window_candles)
        for i in range(earliest, t + 1):
            sweep = self.c5[i]
            sweep_extreme = sweep["low"] if sign > 0 else sweep["high"]
            for origin in self.origins(sign, sweep["_start"]):
                origin_o = sign * origin["price"]
                # Sweep must actually take liquidity beyond the
                # level, not merely touch it (sideways replay junk).
                if sign * sweep_extreme > origin_o - \
                        cfg.sweep_min_depth_points:
                    continue
                close_back = sign * sweep["close"] > origin_o or (
                    i + 1 <= t and sign * self.c5[i + 1]["close"] > origin_o)
                if not close_back:
                    continue
                confirmation_index = next(
                    (d for d in range(
                        i, min(i + cfg.displacement_window_candles, t) + 1)
                     if self._disp_at(d, sign)
                     and sign * self.c5[d]["close"] > origin_o),
                    None)
                # Trigger timing (Andy 14 Dec 23:59): displacement
                # dials loosened (0.50/1.2x) so grind reversals
                # confirm while the stop is still viable; gate kept
                # (optional-gate replay added repeat plans).
                displacement_confirmed = confirmation_index is not None
                if confirmation_index is None and \
                        cfg.displacement_required:
                    continue
                if confirmation_index is None:
                    confirmation_index = i
                found = self._retrace_trigger_1m(
                    sign, origin, sweep, sweep_extreme,
                    self.c5[confirmation_index]["_close_time"]
                    if displacement_confirmed else sweep["_close_time"])
                if found is None:
                    continue
                entry_candle, retrace_extreme, leg_extreme = found
                entry = _f(entry_candle.get("ask_close")) if sign > 0 \
                    else _f(entry_candle.get("bid_close"))
                if entry is None:
                    entry = entry_candle["close"] + sign * self.spread / 2.0
                # Stop beyond the sweep peak (1m extreme) + 15pts
                # (Andy 14 Dec: 10-20 beyond the peak).
                peak_rows = [c for c in self.c1m
                             if sweep["_start"] <= c["_start"]
                             <= entry_candle["_start"]]
                sweep_peak = (min(c["low"] for c in peak_rows)
                              if sign > 0 else
                              max(c["high"] for c in peak_rows)) \
                    if peak_rows else sweep_extreme
                if cfg.stop_anchor == "RETRACE_EXTREME" and \
                        retrace_extreme is not None:
                    stop = retrace_extreme - sign * \
                        cfg.tight_stop_buffer_points
                else:
                    stop = sweep_peak - sign * cfg.sweep_stop_buffer_points
                width = abs(entry - stop)
                if width < cfg.stop_floor_points:
                    stop = entry - sign * cfg.stop_floor_points
                    width = cfg.stop_floor_points
                if width > cfg.stop_cap_points:
                    self._audit("STOP_TOO_WIDE", sign, origin, sweep,
                                detail=f"width {width:.1f}pts")
                    continue
                # Target = NEXT key level only (Andy 14 Dec);
                # trend+bias aligned days may extend past it to
                # furthest mapped level clearing 1:2 within caps
                # (Andy 18 Dec extended levels).
                dol_label, target, target_info = self._select_target(
                    sign, entry, width,
                    trigger_time=entry_candle["_close_time"])
                if target is None:
                    self._audit("NO_DOL", sign, origin, sweep)
                    continue
                cluster = [dol_label]
                planned_rr = abs(target - entry) / width
                floor = target_info["floor"]
                two_stage = target_info.get("two_stage")
                if planned_rr < floor and not (
                        two_stage and two_stage.get("eligible")):
                    self._audit(
                        "RR_FLOOR" if sign > 0 else "SHORT_RR_BAR",
                        sign, origin, sweep, planned_rr=planned_rr,
                        entry=entry, stop=stop, target=target,
                        detail=(f"two-stage vetoed: "
                                f"{two_stage['veto']['veto_reasons']}"
                                if two_stage and two_stage.get("vetoed")
                                else None))
                    continue
                origin_zone = self.zone_entry(
                    sign, origin["price"], sweep["_start"])
                sequence = {
                    "sweep_index": i,
                    "sweep_time": sweep["_start"].isoformat(),
                    "sweep_extreme": sweep_extreme,
                    "confirmation_index": confirmation_index,
                    "confirmation_time": self.c5[confirmation_index][
                        "_start"].isoformat(),
                    "origin_label": origin["label"],
                    "origin_price": origin["price"],
                    "zone": origin_zone,
                    "origin_zone": origin_zone,
                    "origin_zone_grade": (
                        origin_zone["grade"] if origin_zone else "NONE"),
                    "entry_model_kind": "SWEEP_1M_RETRACE",
                    "displacement_confirmed": displacement_confirmed,
                    "stop_anchor": ("RETRACE_EXTREME_10" if cfg.stop_anchor == "RETRACE_EXTREME" else "SWEEP_PEAK_15"),
                    "sweep_peak": sweep_peak,
                    "leg_extreme": leg_extreme,
                    "retrace_extreme": retrace_extreme,
                    "entry_trigger_time": entry_candle[
                        "_close_time"].isoformat(),
                    "dol_label": dol_label,
                    "dol_cluster": cluster,
                    "trend_target_extended":
                        target_info["trend_target_extended"],
                    "nearest_level": target_info["nearest_level"],
                    "day_type": target_info["day_type"],
                    "daily_bias": target_info["daily_bias"],
                    "trend_aligned": target_info["trend_aligned"],
                    "runner_levels": target_info["runner_levels"],
                    "two_stage": target_info.get("two_stage"),
                    "trigger_time": entry_candle["_close_time"].isoformat(),
                }
                plan = self._finish_plan(
                    sign, origin, sweep, entry, stop, target, dol_label,
                    target, cluster, origin_zone, sweep_extreme, sequence,
                    trigger_close_time=entry_candle["_close_time"],
                    fresh_minutes=cfg.entry_fresh_minutes)
                if plan:
                    plan["labels"] = list(plan["labels"]) + [
                        "CONTINUATION", "RETRACE_1M"] + (
                        ["TIGHT_STOP"] if cfg.stop_anchor ==
                         "RETRACE_EXTREME" else []) + [
                        f"ORIGIN_ZONE_{sequence['origin_zone_grade']}"]
                    plans.append((
                        _ORIGIN_PRIORITY.get(origin["label"], 9),
                        entry_candle["_close_time"], plan))
        if not plans:
            return None
        plans.sort(key=lambda item: (item[0], item[1]))
        return plans[0][2]


    # -- Variant D continuation trigger (Andy 17 Dec 2026) ---------

    def _continuation_candle(self, index, sign):
        """Strict 5M displacement metrics or None.

        Body/range >= cont_body_ratio, body >= cont_body_expansion
        x avg body(10), close in outer cont_close_outer_fraction.
        """
        cfg = self.config
        metrics = self._displacement_candle_metrics(index, sign)
        if not metrics:
            return None
        if (metrics["body_points"] or 0) <= 0:
            return None
        if (metrics["body_ratio"] or 0) < cfg.cont_body_ratio:
            return None
        if (metrics["expansion_multiple"] or 0) \
                < cfg.cont_body_expansion:
            return None
        if (metrics["close_location_fraction"] or 0) \
                < 1.0 - cfg.cont_close_outer_fraction:
            return None
        return metrics

    def _bos_level_before(self, sign, sweep_index):
        """Last opposing 5M fractal swing before sweep (Brad BOS);
        fallback extreme of prior 12 candles.  Mirrors _bos_context."""
        for i in range(sweep_index - 3, 1, -1):
            window = self.c5[i - 2:i + 3]
            extreme = (max(c["high"] for c in window) if sign > 0
                       else min(c["low"] for c in window))
            price = self.c5[i]["high"] if sign > 0 else self.c5[i]["low"]
            if price == extreme:
                return price
        if sweep_index > 0:
            prior = self.c5[max(0, sweep_index - 12):sweep_index]
            if prior:
                return (max(c["high"] for c in prior) if sign > 0
                        else min(c["low"] for c in prior))
        return None

    def _retraced_before(self, sign, sweep_index, disp_index,
                         sweep_extreme):
        """True if price retraced >= cont_no_retrace_fraction of
        the sweep-to-leg move before the displacement candle
        (then A/B/B2 retrace entry owns the move)."""
        leg_extreme = None
        retrace_extreme = None
        for candle in self.c5[sweep_index:disp_index]:
            extreme = candle["high"] if sign > 0 else candle["low"]
            adverse = candle["low"] if sign > 0 else candle["high"]
            if leg_extreme is None or sign * extreme > sign * leg_extreme:
                leg_extreme = extreme
                retrace_extreme = None
                continue
            if retrace_extreme is None or \
                    sign * adverse < sign * retrace_extreme:
                retrace_extreme = adverse
            leg = abs(leg_extreme - sweep_extreme)
            if leg > 0 and retrace_extreme is not None and \
                    abs(retrace_extreme - leg_extreme) \
                    >= self.config.cont_no_retrace_fraction * leg:
                return True
        return False

    def evaluate_continuation(self, sign):
        """Variant D: sweep+reclaim -> strict 5M displacement close
        entry, no retrace wait (Andy 17 Dec 2026 12:21).

        Same context/sessions/NY A+ gate/guards as A (kind=ANDY);
        only the trigger differs.  Entry at displacement close
        (ask/bid) within cont_entry_fresh_minutes; stop beyond
        displacement extreme +10 (15 floor/80 cap); target next
        key level; RR>=2; anti-chase travelled/ADR caps.
        """
        cfg = self.config
        t = self.t
        self._flag_sweeps(sign)
        plans = []
        earliest = max(1, t - cfg.trigger_window_candles)
        adr20 = self._daily_stats().get("adr20")
        for i in range(earliest, t + 1):
            sweep = self.c5[i]
            sweep_extreme = sweep["low"] if sign > 0 else sweep["high"]
            for origin in self.origins(sign, sweep["_start"]):
                origin_o = sign * origin["price"]
                if sign * sweep_extreme > origin_o - \
                        cfg.sweep_min_depth_points:
                    continue
                close_back = sign * sweep["close"] > origin_o or (
                    i + 1 <= t and sign * self.c5[i + 1]["close"] > origin_o)
                if not close_back:
                    continue
                bos_level = self._bos_level_before(sign, i)
                last_disp = min(i + cfg.displacement_window_candles, t)
                for d in range(i, last_disp + 1):
                    candle = self.c5[d]
                    age = (self.now - candle["_close_time"]
                           ).total_seconds() / 60.0
                    if age > cfg.cont_entry_fresh_minutes or age < 0:
                        continue
                    if sign * candle["close"] <= origin_o:
                        continue
                    metrics = self._continuation_candle(d, sign)
                    if metrics is None:
                        continue
                    bos = bos_level is not None and \
                        sign * (candle["close"] - bos_level) > 0
                    beyond_origin = sign * (
                        candle["close"] - origin["price"])
                    if not bos and beyond_origin \
                            < cfg.cont_bos_origin_points:
                        self._audit(
                            "CONTINUATION_NO_BOS", sign, origin, sweep,
                            detail=(f"beyond origin "
                                    f"{beyond_origin:.1f}pts, no BOS"),
                            trigger_time=candle["_close_time"].isoformat())
                        continue
                    if self._retraced_before(sign, i, d, sweep_extreme):
                        self._audit(
                            "CONTINUATION_RETRACED", sign, origin, sweep,
                            detail=">=20% retrace before displacement; "
                                   "retrace variants own the move",
                            trigger_time=candle["_close_time"].isoformat())
                        continue
                    entry = _f(candle.get("ask_close")) if sign > 0 \
                        else _f(candle.get("bid_close"))
                    if entry is None:
                        entry = candle["close"] + sign * self.spread / 2.0
                    disp_extreme = candle["low"] if sign > 0 \
                        else candle["high"]
                    stop = disp_extreme - sign * cfg.cont_stop_buffer_points
                    width = abs(entry - stop)
                    if width < cfg.stop_floor_points:
                        stop = entry - sign * cfg.stop_floor_points
                        width = cfg.stop_floor_points
                    dol_label, target, target_info = \
                        self._select_target(
                            sign, entry, width,
                            trigger_time=candle["_close_time"])
                    if target is None:
                        self._audit("NO_DOL", sign, origin, sweep,
                                    entry=entry, stop=stop,
                                    trigger_time=candle[
                                        "_close_time"].isoformat())
                        continue
                    planned_rr = abs(target - entry) / width if width else None
                    if width > cfg.stop_cap_points:
                        self._audit(
                            "STOP_TOO_WIDE", sign, origin, sweep,
                            detail=f"width {width:.1f}pts",
                            planned_rr=planned_rr, entry=entry,
                            stop=stop, target=target,
                            trigger_time=candle["_close_time"].isoformat())
                        continue
                    floor = target_info["floor"]
                    two_stage = target_info.get("two_stage")
                    if planned_rr is None or (planned_rr < floor
                            and not (two_stage
                                     and two_stage.get("eligible"))):
                        self._audit(
                            "RR_FLOOR" if sign > 0 else "SHORT_RR_BAR",
                            sign, origin, sweep, planned_rr=planned_rr,
                            entry=entry, stop=stop, target=target,
                            detail=(f"two-stage vetoed: "
                                    f"{two_stage['veto']['veto_reasons']}"
                                    if two_stage
                                    and two_stage.get("vetoed")
                                    else None),
                            trigger_time=candle["_close_time"].isoformat())
                        continue
                    origin_to_target = sign * (target - origin["price"])
                    travelled = (beyond_origin / origin_to_target
                                 if origin_to_target > 0 else None)
                    if travelled is not None and travelled \
                            > cfg.cont_max_travelled_fraction:
                        self._audit(
                            "CONTINUATION_CHASE", sign, origin, sweep,
                            detail=(f"travelled {travelled:.0%} of "
                                    f"origin->target"),
                            planned_rr=planned_rr, entry=entry,
                            stop=stop, target=target,
                            trigger_time=candle["_close_time"].isoformat())
                        continue
                    leg_points = sign * (entry - sweep_extreme)
                    if adr20 and leg_points \
                            > cfg.cont_max_leg_adr_fraction * adr20:
                        self._audit(
                            "CONTINUATION_LEG_TOO_FAR", sign, origin,
                            sweep,
                            detail=(f"leg {leg_points:.1f}pts > "
                                    f"{cfg.cont_max_leg_adr_fraction}"
                                    f"xADR20 {adr20:.1f}"),
                            planned_rr=planned_rr, entry=entry,
                            stop=stop, target=target,
                            trigger_time=candle["_close_time"].isoformat())
                        continue
                    origin_zone = self.zone_entry(
                        sign, origin["price"], sweep["_start"])
                    leg_minutes = (
                        candle["_close_time"] - sweep["_start"]
                    ).total_seconds() / 60.0
                    continuation = {
                        **metrics,
                        "bos": bos,
                        "bos_level": bos_level,
                        "beyond_origin_points": beyond_origin,
                        "travelled_fraction": travelled,
                        "leg_points": leg_points,
                        "leg_adr20_fraction": (
                            leg_points / adr20 if adr20 else None),
                        "adr20_points": adr20,
                        "points_per_minute": (
                            leg_points / leg_minutes
                            if leg_minutes else None),
                        "displacement_extreme": disp_extreme,
                        "entry_style": "DISPLACEMENT_CLOSE",
                    }
                    sequence = {
                        "sweep_index": i,
                        "sweep_time": sweep["_start"].isoformat(),
                        "sweep_extreme": sweep_extreme,
                        "confirmation_index": d,
                        "confirmation_time": candle["_start"].isoformat(),
                        "origin_label": origin["label"],
                        "origin_price": origin["price"],
                        "zone": origin_zone,
                        "origin_zone": origin_zone,
                        "origin_zone_grade": (
                            origin_zone["grade"] if origin_zone else "NONE"),
                        "entry_model_kind": "CONTINUATION_DISPLACEMENT",
                        "displacement_confirmed": True,
                        "stop_anchor": "DISPLACEMENT_EXTREME_10",
                        "sweep_peak": sweep_extreme,
                        "leg_extreme": candle["high"] if sign > 0
                        else candle["low"],
                        "retrace_extreme": None,
                        "entry_trigger_time": candle[
                            "_close_time"].isoformat(),
                        "dol_label": dol_label,
                        "dol_cluster": [dol_label],
                        "trend_target_extended":
                            target_info["trend_target_extended"],
                        "nearest_level": target_info["nearest_level"],
                        "day_type": target_info["day_type"],
                        "daily_bias": target_info["daily_bias"],
                        "trend_aligned": target_info["trend_aligned"],
                        "runner_levels": target_info["runner_levels"],
                        "two_stage": target_info.get("two_stage"),
                        "trigger_time": candle["_close_time"].isoformat(),
                        "continuation": continuation,
                    }
                    plan = self._finish_plan(
                        sign, origin, sweep, entry, stop, target,
                        dol_label, target, [dol_label], origin_zone,
                        sweep_extreme, sequence,
                        trigger_close_time=candle["_close_time"],
                        fresh_minutes=cfg.cont_entry_fresh_minutes)
                    if plan:
                        plan["entry_model"] = "continuation_displacement"
                        plan["labels"] = list(plan["labels"]) + [
                            "CONTINUATION_TRIGGER", "NO_RETRACE",
                            f"ORIGIN_ZONE_{sequence['origin_zone_grade']}"]
                        plans.append((
                            _ORIGIN_PRIORITY.get(origin["label"], 9),
                            candle["_close_time"], plan))
        if not plans:
            return None
        plans.sort(key=lambda item: (item[0], item[1]))
        return plans[0][2]

    def _retrace_trigger_1m(self, sign, origin, sweep, sweep_extreme,
                            displacement_close):
        """First 1m retrace-reversal trigger after displacement.

        Leg must first travel >= retrace_leg_min_points beyond the
        origin; then retrace >= andy_retrace_min_fraction of the
        sweep-to-leg move toward
        the swept level without exceeding the sweep extreme
        (lower high / higher low); trigger = 1m displacement-body
        candle closing beyond the prior 1m extreme in direction.
        Returns (entry_candle, retrace_extreme, leg_extreme).
        """
        cfg = self.config
        rows = [c for c in self.c1m
                if c["_start"] >= sweep["_start"]]
        if len(rows) < 3:
            return None
        bodies = [abs(c["close"] - c["open"]) for c in self.c1m]
        index_of = {id(c): j for j, c in enumerate(self.c1m)}
        leg_extreme = None
        retrace_extreme = None
        for pos, candle in enumerate(rows):
            extreme = candle["high"] if sign > 0 else candle["low"]
            adverse = candle["low"] if sign > 0 else candle["high"]
            # Qualified retrace established?  Then this candle may
            # be the trigger (even if it exceeds the leg extreme).
            qualified = (
                leg_extreme is not None and retrace_extreme is not None
                and sign * (leg_extreme - origin["price"])
                >= cfg.retrace_leg_min_points
                and abs(retrace_extreme - leg_extreme)
                >= cfg.andy_retrace_min_fraction
                * abs(leg_extreme - sweep_extreme)
                and sign * retrace_extreme > sign * sweep_extreme)
            if not qualified:
                if leg_extreme is None or \
                        sign * extreme > sign * leg_extreme:
                    leg_extreme = extreme
                    retrace_extreme = None
                    continue
                if retrace_extreme is None or \
                        sign * adverse < sign * retrace_extreme:
                    retrace_extreme = adverse
                continue
            # Trigger checks; entry only after 5M displacement
            # confirmation has closed.
            if candle["_close_time"] <= displacement_close or pos == 0:
                if sign * adverse < sign * retrace_extreme:
                    retrace_extreme = adverse
                continue
            prior = rows[pos - 1]
            body = sign * (candle["close"] - candle["open"])
            candle_range = candle["high"] - candle["low"]
            if body <= 0 or candle_range <= 0 or \
                    body / candle_range < cfg.trigger_body_ratio:
                if sign * adverse < sign * retrace_extreme:
                    retrace_extreme = adverse
                continue
            j = index_of[id(candle)]
            prior_bodies = bodies[max(0, j - cfg.displacement_lookback):j]
            if prior_bodies and body < cfg.trigger_body_expansion * \
                    (sum(prior_bodies) / len(prior_bodies)):
                if sign * adverse < sign * retrace_extreme:
                    retrace_extreme = adverse
                continue
            prior_extreme = prior["low"] if sign > 0 else prior["high"]
            if sign * candle["close"] <= sign * prior_extreme:
                if sign * adverse < sign * retrace_extreme:
                    retrace_extreme = adverse
                continue
            if sign * adverse < sign * retrace_extreme:
                retrace_extreme = adverse
            return candle, retrace_extreme, leg_extreme
        return None

    def _flag_sweeps(self, sign):
        """Log SWEEP_FLAGGED for recent swept+reclaimed levels."""
        cfg = self.config
        t = self.t
        earliest = max(1, t - cfg.trigger_window_candles)
        for i in range(earliest, t + 1):
            sweep = self.c5[i]
            sweep_extreme = sweep["low"] if sign > 0 else sweep["high"]
            for origin in self.origins(sign, sweep["_start"]):
                origin_o = sign * origin["price"]
                if sign * sweep_extreme >= origin_o:
                    continue
                close_back = sign * sweep["close"] > origin_o or (
                    i + 1 <= t and sign * self.c5[i + 1]["close"] > origin_o)
                if close_back:
                    self._audit(
                        "SWEEP_FLAGGED", sign, origin, sweep,
                        detail="key level swept and reclaimed; watching "
                               "for reversal/continuation entry",
                        trigger_time=sweep["_start"].isoformat())

    # -- Variant F FVG-at-key-level limit (Andy 21 Dec 2026) ------

    def _f_key_levels(self, as_of):
        """Key levels known as of ``as_of`` (FVG formation).

        Session extremes use only candles before ``as_of`` so e.g.
        London Low is the low that existed when the FVG displaced
        through it, not a later lower low.  Returns deduped
        [{label, price}] session/PD (incl. PD EQ)/PW/extended/round levels.
        """
        day = self.session_day
        found = []

        def window(label, start_day, start_t, end_day, end_t):
            start = datetime.combine(start_day, start_t, tzinfo=BRISBANE)
            end = datetime.combine(end_day, end_t, tzinfo=BRISBANE)
            rows = [c for c in self.c5
                    if c.get("_start") is not None
                    and start <= c["_start"] < min(end, as_of)]
            if rows:
                found.append((f"{label} HIGH",
                              max(c["high"] for c in rows)))
                found.append((f"{label} LOW",
                              min(c["low"] for c in rows)))

        window("ASIA", day, dtime(9, 0), day, dtime(18, 0))
        window("LONDON", day, dtime(18, 0),
               day + timedelta(days=1), dtime(0, 30))
        window("NYAM", day, dtime(0, 30), day, dtime(3, 30))
        window("NYPM", day, dtime(3, 30), day, dtime(7, 0))
        window("RTH", day, dtime(0, 30), day, dtime(7, 0))
        prior = self._prior_daily()
        if prior:
            last = prior[-1]
            found.append(("PDH", last["high"]))
            found.append(("PDL", last["low"]))
            # Andy 22 Dec 00:12: "PD EQ also" -- previous-day
            # equilibrium (PDH/PDL midpoint) is a Variant F key
            # level (entry + next-level target). F-only: this
            # level set feeds evaluate_fvg_limit alone.
            found.append(("PD EQ",
                          (last["high"] + last["low"]) / 2.0))
            monday = day - timedelta(days=day.weekday())
            prior_week = [
                c for c in prior
                if monday - timedelta(days=7)
                <= c["_start"].astimezone(BRISBANE).date() < monday]
            if len(prior_week) >= 3:
                found.append(("PWH", max(c["high"] for c in prior_week)))
                found.append(("PWL", min(c["low"] for c in prior_week)))
            dated = [(c["_start"].astimezone(BRISBANE).date(), c)
                     for c in prior]
            month_start = day.replace(day=1)
            pm_end = month_start - timedelta(days=1)
            pm_start = pm_end.replace(day=1)
            q_start = day.replace(
                month=((day.month - 1) // 3) * 3 + 1, day=1)
            pq_end = q_start - timedelta(days=1)
            pq_start = pq_end.replace(
                month=((pq_end.month - 1) // 3) * 3 + 1, day=1)
            for label, rows in (
                    ("PM", [c for d, c in dated
                            if pm_start <= d <= pm_end]),
                    ("PQ", [c for d, c in dated
                            if pq_start <= d <= pq_end]),
                    ("AT", prior)):
                if rows:
                    found.append((
                        "ATH" if label == "AT" else f"{label}H",
                        max(c["high"] for c in rows)))
                    found.append((
                        "ATL" if label == "AT" else f"{label}L",
                        min(c["low"] for c in rows)))
        reference = self.trigger["close"] if self.trigger else None
        if reference:
            base = int(reference // 500) * 500
            for off in range(-1500, 2000, 500):
                found.append((f"ROUND {base + off:,.0f}",
                              float(base + off)))
        unique = []
        for label, price in found:
            if price is None:
                continue
            if any(abs(price - kept["price"]) <= 1.0
                   for kept in unique):
                continue
            unique.append({"label": label, "price": price})
        return unique

    def evaluate_fvg_limit(self, sign):
        """Variant F: 15M FVG crosses key level -> limit at level.

        Andy 21 Dec 2026 23:49-23:57: sell limit at London Low
        inside the big 15M FVG created through it, stop top of
        FVG, target next key level PDH.  Stateless pending
        lifecycle: each poll re-derives pending/fill/expiry from
        candles since FVG formation.  Fill = price retraces to
        the level after first travelling >= excursion points
        away in trade direction; expiry = target reached before
        fill, close through far FVG edge, or pending too old.
        Session/NY/holiday/compass/guard gates via _finish_plan
        at fill time, identical to A.  No trend extension, no
        two-stage, no partials (trailing in outcome journal).
        """
        cfg = self.config
        wanted = "BULLISH_FVG" if sign > 0 else "BEARISH_FVG"
        plans = []
        for fvg in self._fvgs_15m:
            if fvg["type"] != wanted or fvg["formed_close"] is None:
                continue
            formed = fvg["formed_close"]
            age_h = (self.now - formed).total_seconds() / 3600.0
            if age_h < 0 or age_h > cfg.fvg_limit_max_pending_hours:
                continue
            lower, upper = fvg["lower"], fvg["upper"]
            far_edge = lower if sign > 0 else upper
            # Levels as known before the displacement leg (first
            # FVG candle start), e.g. London Low before the drop
            # through it -- not the updated extreme after it.
            levels_as_of = formed - timedelta(minutes=45)
            for level in self._f_key_levels(levels_as_of):
                entry = level["price"]
                if not (lower <= entry <= upper):
                    continue
                stop = far_edge - sign * cfg.fvg_limit_stop_buffer_points
                width = abs(entry - stop)
                if width < cfg.stop_floor_points:
                    stop = entry - sign * cfg.stop_floor_points
                    width = cfg.stop_floor_points
                targets = sorted(
                    (lv for lv in self._f_key_levels(levels_as_of)
                     if sign * (lv["price"] - entry) > 1.0),
                    key=lambda lv: sign * lv["price"])
                if not targets:
                    continue
                # Andy 22 Dec 2026: F target runs to PDH (long) /
                # PDL (short) through intermediate levels, nearest
                # level fallback when PD extreme already passed.
                # Pending limit therefore expires only on PD
                # extreme, not first near level (22 Dec Asia shorts
                # expired on 19-41pt targets). Backtest PD-clean
                # +23.23R/124 DD12.3 vs nearest +16.71R/78 DD16.4.
                _want = "PDH" if sign > 0 else "PDL"
                _ti = next((i for i, lv in enumerate(targets)
                            if lv["label"] == _want), 0)
                target_label, target = targets[_ti]["label"], \
                    targets[_ti]["price"]
                planned_rr = abs(target - entry) / width if width else None
                sweep_idx = max(
                    (i for i, c in enumerate(self.c5)
                     if c["_start"] < formed), default=0)
                sweep_candle = self.c5[sweep_idx] if self.c5 else None
                if width > cfg.stop_cap_points:
                    self._audit(
                        "STOP_TOO_WIDE", sign, level, sweep_candle,
                        detail=f"F width {width:.1f}pts",
                        planned_rr=planned_rr, entry=entry, stop=stop,
                        target=target,
                        trigger_time=formed.isoformat())
                    continue
                floor = cfg.min_planned_rr if sign > 0 \
                    else cfg.short_min_planned_rr
                if planned_rr is None or planned_rr < floor:
                    self._audit(
                        "RR_FLOOR" if sign > 0 else "SHORT_RR_BAR",
                        sign, level, sweep_candle,
                        planned_rr=planned_rr, entry=entry, stop=stop,
                        target=target,
                        trigger_time=formed.isoformat())
                    continue
                # Pending lifecycle on 5M candles after formation.
                excursion = False
                fill_candle = None
                expired = None
                for candle in self.c5:
                    if candle["_start"] < formed:
                        continue
                    if sign * (candle["close"] - far_edge) < 0:
                        expired = "FVG_LIMIT_INVALIDATED"
                        break
                    if sign * (target - candle["high" if sign > 0
                                            else "low"]) <= 0:
                        expired = "FVG_LIMIT_EXPIRED_TARGET"
                        break
                    if excursion:
                        back = (candle["low"] if sign > 0
                                else candle["high"])
                        if sign * (back - entry) <= 0:
                            fill_candle = candle
                            break
                    away = (candle["high"] if sign > 0
                            else candle["low"])
                    if sign * (away - entry) >= \
                            cfg.fvg_limit_min_excursion_points:
                        excursion = True
                if expired:
                    self._audit(
                        expired, sign, level, sweep_candle,
                        planned_rr=planned_rr, entry=entry, stop=stop,
                        target=target,
                        trigger_time=formed.isoformat())
                    continue
                if fill_candle is None:
                    self._audit(
                        "FVG_LIMIT_PENDING", sign, level, sweep_candle,
                        detail=("limit pending at key level inside "
                                "15M FVG; awaiting retrace fill"
                                if excursion else
                                "limit pending; awaiting excursion "
                                "away from level"),
                        planned_rr=planned_rr, entry=entry, stop=stop,
                        target=target,
                        trigger_time=formed.isoformat())
                    continue
                zone = {
                    "timeframe": "15M", "grade": "15M",
                    "lower": lower, "upper": upper,
                    "midpoint": (lower + upper) / 2.0,
                    "size": fvg["size"],
                    "formed_at": formed.isoformat(),
                }
                trail_levels = [
                    lv for lv in targets
                    if sign * (target - lv["price"]) > 0]
                sequence = {
                    "sweep_index": sweep_idx,
                    "sweep_time": formed.isoformat(),
                    "sweep_extreme": far_edge,
                    "confirmation_index": sweep_idx,
                    "confirmation_time": formed.isoformat(),
                    "origin_label": level["label"],
                    "origin_price": entry,
                    "zone": zone, "origin_zone": zone,
                    "origin_zone_grade": "15M",
                    "entry_model_kind": "FVG_LIMIT",
                    "displacement_confirmed": True,
                    "stop_anchor": "FVG_FAR_EDGE",
                    "sweep_peak": far_edge,
                    "leg_extreme": None, "retrace_extreme": None,
                    "entry_trigger_time":
                        fill_candle["_close_time"].isoformat(),
                    "dol_label": target_label,
                    "dol_cluster": [target_label],
                    "trend_target_extended": False,
                    "nearest_level": {"label": target_label,
                                      "price": target},
                    "day_type": None, "daily_bias": None,
                    "trend_aligned": False, "runner_levels": [],
                    "two_stage": None,
                    "trigger_time":
                        fill_candle["_close_time"].isoformat(),
                    "fvg_limit": {
                        "fvg_lower": lower, "fvg_upper": upper,
                        "fvg_formed_at": formed.isoformat(),
                        "limit_price": entry,
                        "far_edge": far_edge,
                        "stop_buffer_points":
                            cfg.fvg_limit_stop_buffer_points,
                        "min_excursion_points":
                            cfg.fvg_limit_min_excursion_points,
                        "trail_be_r": cfg.fvg_trail_be_r,
                        "trail_buffer_points":
                            cfg.fvg_trail_buffer_points,
                        "trail_levels": trail_levels,
                    },
                }
                plan = self._finish_plan(
                    sign, level, sweep_candle, entry, stop, target,
                    target_label, target, [target_label], zone,
                    far_edge, sequence,
                    trigger_close_time=fill_candle["_close_time"],
                    fresh_minutes=cfg.entry_fresh_minutes)
                if plan:
                    plan["entry_model"] = "fvg_limit"
                    plan["fvg_limit"] = sequence["fvg_limit"]
                    plan["labels"] = list(plan["labels"]) + [
                        "FVG_LIMIT", "LIMIT_FILL", "ORIGIN_ZONE_15M"]
                    plans.append((fill_candle["_close_time"], plan))
        if not plans:
            return None
        plans.sort(key=lambda item: item[0])
        return plans[0][1]

    # -- Variant G session-aligned displacement continuation ----

    def evaluate_session_continuation(self, sign):
        """Variant G: staircase rider (Andy 22 Dec 2026 evening).

        Strict 5M displacement close entry, no sweep origin,
        only on strong session alignment (score >=3 in
        direction, session >=60m).  Stop displacement extreme
        +10 (width 15-80 else reject, as backtested), target
        PDH/PDL, RR>=1.5, +1R lock via plan flag.  Session/
        NY/holiday/news/guard gates via _finish_plan; compass
        logged, not gating (bias_compass_exempt).  22 Dec: Asia
        score -3 at 13:00, -5 from 15:00 -- G shorts eligible
        on the staircase A/B/E geometry rejected.
        """
        cfg = self.config
        session_bias = self._session_bias(sign)
        aligned = bool(
            session_bias.get("available")
            and (session_bias.get("minutes") or 0)
            >= cfg.g_min_session_minutes
            and sign * (session_bias.get("score") or 0)
            >= cfg.g_min_session_score)
        prior = self._prior_daily()
        target_label = "PDH" if sign > 0 else "PDL"
        target = None
        if prior:
            target = prior[-1]["high"] if sign > 0 \
                else prior[-1]["low"]
        plans = []
        for d in range(max(1, self.t - 6), self.t + 1):
            candle = self.c5[d]
            age = (self.now - candle["_close_time"]
                   ).total_seconds() / 60.0
            if age > cfg.cont_entry_fresh_minutes or age < 0:
                continue
            metrics = self._continuation_candle(d, sign)
            if metrics is None or \
                    (metrics["body_points"] or 0) \
                    < cfg.g_min_body_points:
                continue
            entry = _f(candle.get("ask_close")) if sign > 0 \
                else _f(candle.get("bid_close"))
            if entry is None:
                entry = candle["close"] + sign * self.spread / 2.0
            disp_extreme = candle["low"] if sign > 0 \
                else candle["high"]
            stop = disp_extreme - sign * cfg.cont_stop_buffer_points
            width = abs(entry - stop)
            origin = {"label": "SESSION DISPLACEMENT",
                      "price": candle["open"]}
            planned_rr = (abs(target - entry) / width
                          if target is not None and width else None)
            if not aligned:
                self._audit(
                    "SESSION_SCORE_TOO_WEAK", sign, origin, candle,
                    detail=(f"G needs session score "
                            f">={cfg.g_min_session_score} in "
                            f"direction from "
                            f"{cfg.g_min_session_minutes:.0f}m; "
                            f"{session_bias.get('session')} score "
                            f"{session_bias.get('score')} at "
                            f"{session_bias.get('minutes')}m"),
                    planned_rr=planned_rr, entry=entry, stop=stop,
                    target=target,
                    trigger_time=candle["_close_time"].isoformat(),
                    session_bias=session_bias)
                continue
            if target is None:
                self._audit("NO_DOL", sign, origin, candle,
                            entry=entry, stop=stop,
                            trigger_time=candle[
                                "_close_time"].isoformat())
                continue
            if sign * (target - entry) <= 0:
                self._audit(
                    "TARGET_PASSED", sign, origin, candle,
                    detail=f"{target_label} {target} already passed",
                    planned_rr=planned_rr, entry=entry, stop=stop,
                    target=target,
                    trigger_time=candle["_close_time"].isoformat())
                continue
            if width < cfg.stop_floor_points or \
                    width > cfg.stop_cap_points:
                self._audit(
                    "STOP_TOO_WIDE", sign, origin, candle,
                    detail=f"G width {width:.1f}pts outside "
                           f"{cfg.stop_floor_points:.0f}-"
                           f"{cfg.stop_cap_points:.0f}",
                    planned_rr=planned_rr, entry=entry, stop=stop,
                    target=target,
                    trigger_time=candle["_close_time"].isoformat())
                continue
            floor = cfg.min_planned_rr if sign > 0 \
                else cfg.short_min_planned_rr
            if planned_rr is None or planned_rr < floor:
                self._audit(
                    "RR_FLOOR" if sign > 0 else "SHORT_RR_BAR",
                    sign, origin, candle, planned_rr=planned_rr,
                    entry=entry, stop=stop, target=target,
                    trigger_time=candle["_close_time"].isoformat())
                continue
            sequence = {
                "sweep_index": d,
                "sweep_time": candle["_start"].isoformat(),
                "sweep_extreme": disp_extreme,
                "confirmation_index": d,
                "confirmation_time": candle["_start"].isoformat(),
                "origin_label": origin["label"],
                "origin_price": origin["price"],
                "zone": None, "origin_zone": None,
                "origin_zone_grade": "NONE",
                "entry_model_kind": "SESSION_CONTINUATION",
                "displacement_confirmed": True,
                "stop_anchor": "DISPLACEMENT_EXTREME_10",
                "sweep_peak": disp_extreme,
                "leg_extreme": candle["high"] if sign > 0
                else candle["low"],
                "retrace_extreme": None,
                "entry_trigger_time":
                    candle["_close_time"].isoformat(),
                "dol_label": target_label,
                "dol_cluster": [target_label],
                "trend_target_extended": False,
                "nearest_level": {"label": target_label,
                                  "price": target},
                "day_type": None, "daily_bias": None,
                "trend_aligned": False, "runner_levels": [],
                "two_stage": None,
                "trigger_time": candle["_close_time"].isoformat(),
                "continuation": {
                    **metrics,
                    "displacement_extreme": disp_extreme,
                    "entry_style": "DISPLACEMENT_CLOSE",
                    "session_score": session_bias.get("score"),
                    "session": session_bias.get("session"),
                    "session_minutes": session_bias.get("minutes"),
                },
            }
            plan = self._finish_plan(
                sign, origin, candle, entry, stop, target,
                target_label, target, [target_label], None,
                disp_extreme, sequence,
                trigger_close_time=candle["_close_time"],
                fresh_minutes=cfg.cont_entry_fresh_minutes)
            if plan:
                plan["entry_model"] = "session_continuation"
                plan["labels"] = list(plan["labels"]) + [
                    "SESSION_CONTINUATION", "DISPLACEMENT_CLOSE",
                    "NO_SWEEP_ORIGIN"]
                plans.append((candle["_close_time"], plan))
        if not plans:
            return None
        plans.sort(key=lambda item: item[0])
        return plans[0][1]

    # -- Comparator variant (C) ----------------------------------------

    def evaluate_comparator(self, sign):
        cfg = self.config
        t = self.t
        if not self._disp_at(t, sign):
            return None
        entry = _f(self.trigger.get("ask_close")) if sign > 0 \
            else _f(self.trigger.get("bid_close"))
        if entry is None:
            entry = self.trigger["close"] + sign * self.spread / 2.0
        earliest = max(1, t - cfg.trigger_window_candles
                       - cfg.displacement_window_candles)
        for i in range(earliest, t):
            sweep = self.c5[i]
            sweep_extreme = sweep["low"] if sign > 0 else sweep["high"]
            for origin in self.origins(sign, sweep["_start"]):
                origin_o = sign * origin["price"]
                if sign * sweep_extreme >= origin_o:
                    continue
                close_back = sign * sweep["close"] > origin_o or (
                    i + 1 <= t and sign * self.c5[i + 1]["close"] > origin_o)
                if not close_back:
                    continue
                # Initial displacement toward DOL within 12 candles.
                disp = next(
                    (d for d in range(
                        i, min(i + cfg.displacement_window_candles, t) + 1)
                     if self._disp_at(d, sign)
                     and sign * self.c5[d]["close"] > origin_o),
                    None)
                if disp is None:
                    continue
                # Most recent unfilled 5M FVG from the displacement leg.
                window = self.c5[max(0, i - 2):t]
                wanted = "BULLISH_FVG" if sign > 0 else "BEARISH_FVG"
                fvg = None
                for candidate in detect_fvgs(window):
                    if candidate["type"] != wanted:
                        continue
                    index = max(0, i - 2) + candidate["candle"] - 1
                    if index <= disp - 1 or index >= t:
                        continue
                    lower, upper = candidate["lower_bound"], \
                        candidate["upper_bound"]
                    filled = any(
                        (self.c5[j]["close"] < lower if sign > 0
                         else self.c5[j]["close"] > upper)
                        for j in range(index + 1, t))
                    if not filled:
                        fvg = (index, lower, upper)
                if fvg is None:
                    self._audit("NO_5M_FVG", sign, origin, sweep)
                    continue
                fvg_index, lower, upper = fvg
                size = upper - lower
                midpoint = (lower + upper) / 2.0
                if sign * self.trigger["close"] <= sign * midpoint:
                    continue
                # Retracement >=25% into the FVG before the trigger,
                # within the retracement window, no close-through.
                retraced = False
                failed = False
                for j in range(fvg_index + 1, t):
                    if j - disp > cfg.retrace_window_candles:
                        break
                    candle = self.c5[j]
                    if sign > 0:
                        if candle["close"] < lower:
                            failed = True
                            break
                        if candle["low"] <= upper - \
                                cfg.retrace_min_fraction * size:
                            retraced = True
                    else:
                        if candle["close"] > upper:
                            failed = True
                            break
                        if candle["high"] >= lower + \
                                cfg.retrace_min_fraction * size:
                            retraced = True
                if failed:
                    self._audit("FVG_FAILED", sign, origin, sweep)
                    continue
                if not retraced:
                    self._audit("NO_RETRACE", sign, origin, sweep)
                    continue
                if any(self._disp_at(d, sign)
                       and sign * self.c5[d]["close"] > sign * midpoint
                       for d in range(fvg_index + 1, t)):
                    continue  # already triggered earlier
                extreme = min(
                    (self.c5[j]["low"] if sign > 0 else self.c5[j]["high"])
                    for j in range(i, t + 1)) if sign > 0 else max(
                    self.c5[j]["high"] for j in range(i, t + 1))
                buffer = max(cfg.stop_buffer_min_points,
                             cfg.stop_buffer_spread_multiple * self.spread)
                stop = extreme - sign * buffer
                width = abs(entry - stop)
                min_width = cfg.comparator_min_stop_atr_15m * self.atr15
                if width < min_width:
                    stop = entry - sign * min_width
                    width = min_width
                if width > cfg.comparator_max_stop_atr_1h * self.atr1h:
                    self._audit("STOP_TOO_WIDE", sign, origin, sweep,
                                detail=f"width {width:.1f}pts")
                    continue
                target = entry + sign * cfg.target_r * width
                dol, cluster = self.dol_cluster_target(sign, entry)
                if dol is None or abs(dol[1] - entry) \
                        < cfg.dol_min_room_r * width:
                    self._audit("NO_DOL_ROOM", sign, origin, sweep)
                    continue
                sequence = {
                    "sweep_index": i,
                    "sweep_time": sweep["_start"].isoformat(),
                    "sweep_extreme": extreme,
                    "confirmation_index": disp,
                    "confirmation_time": self.c5[disp]["_start"].isoformat(),
                    "origin_label": origin["label"],
                    "origin_price": origin["price"],
                    "zone": {
                        "lower": lower, "upper": upper,
                        "midpoint": midpoint, "timeframe": "5M",
                        "size": size,
                        "formed_at": self.c5[fvg_index][
                            "_close_time"].isoformat(),
                    },
                    "dol_label": dol[0],
                    "dol_cluster": cluster,
                    "trigger_time": self.trigger["_close_time"].isoformat(),
                }
                plan = self._finish_plan(
                    sign, origin, sweep, entry, stop, target, dol[0],
                    dol[1], cluster, None, extreme, sequence)
                if plan:
                    return plan
        return self._comparator_continuation(sign, entry)

    def _comparator_continuation(self, sign, entry):
        """Taught-R8 continuation path (13 Dec video blend, C only).

        Sweep NOT required: displacement toward the DOL, retrace
        into the displacement leg's 5M FVG (>=25%), trigger
        displacement beyond the FVG midpoint.  Same stop-width and
        DOL-room rules and fixed 1:1 target as comparator C.
        Tried only after the original sweep-origin path, so C
        signals change only where C previously had none.
        """
        cfg = self.config
        t = self.t
        earliest = max(1, t - cfg.trigger_window_candles
                       - cfg.displacement_window_candles)
        for d in range(earliest, t):
            if not self._disp_at(d, sign):
                continue
            window = self.c5[max(0, d - 2):t]
            wanted = "BULLISH_FVG" if sign > 0 else "BEARISH_FVG"
            fvg = None
            for candidate in detect_fvgs(window):
                if candidate["type"] != wanted:
                    continue
                index = max(0, d - 2) + candidate["candle"] - 1
                if index <= d or index >= t:
                    continue
                lower, upper = candidate["lower_bound"], \
                    candidate["upper_bound"]
                filled = any(
                    (self.c5[j]["close"] < lower if sign > 0
                     else self.c5[j]["close"] > upper)
                    for j in range(index + 1, t))
                if not filled:
                    fvg = (index, lower, upper)
            if fvg is None:
                continue
            fvg_index, lower, upper = fvg
            size = upper - lower
            midpoint = (lower + upper) / 2.0
            if sign * self.trigger["close"] <= sign * midpoint:
                continue
            retraced = failed = False
            for j in range(fvg_index + 1, t):
                if j - d > cfg.retrace_window_candles:
                    break
                candle = self.c5[j]
                if sign > 0:
                    if candle["close"] < lower:
                        failed = True
                        break
                    if candle["low"] <= upper - \
                            cfg.retrace_min_fraction * size:
                        retraced = True
                else:
                    if candle["close"] > upper:
                        failed = True
                        break
                    if candle["high"] >= lower + \
                            cfg.retrace_min_fraction * size:
                        retraced = True
            if failed or not retraced:
                continue
            if any(self._disp_at(x, sign)
                   and sign * self.c5[x]["close"] > sign * midpoint
                   for x in range(fvg_index + 1, t)):
                continue  # already triggered earlier
            extreme = (min(self.c5[j]["low"] for j in range(d, t + 1))
                       if sign > 0 else
                       max(self.c5[j]["high"] for j in range(d, t + 1)))
            buffer = max(cfg.stop_buffer_min_points,
                         cfg.stop_buffer_spread_multiple * self.spread)
            stop = extreme - sign * buffer
            width = abs(entry - stop)
            min_width = cfg.comparator_min_stop_atr_15m * self.atr15
            if width < min_width:
                stop = entry - sign * min_width
                width = min_width
            if width > cfg.comparator_max_stop_atr_1h * self.atr1h:
                continue
            target = entry + sign * cfg.target_r * width
            dol, cluster = self.dol_cluster_target(sign, entry)
            if dol is None or abs(dol[1] - entry) \
                    < cfg.dol_min_room_r * width:
                continue
            origin = {"label": "DISPLACEMENT_LEG", "price": extreme}
            sequence = {
                "sweep_index": d,
                "sweep_time": self.c5[d]["_start"].isoformat(),
                "sweep_extreme": extreme,
                "confirmation_index": d,
                "confirmation_time": self.c5[d]["_start"].isoformat(),
                "origin_label": origin["label"],
                "origin_price": extreme,
                "continuation": True,
                "sweep_required": False,
                "zone": {
                    "lower": lower, "upper": upper,
                    "midpoint": midpoint, "timeframe": "5M",
                    "size": size,
                    "formed_at": self.c5[fvg_index][
                        "_close_time"].isoformat(),
                },
                "dol_label": dol[0],
                "dol_cluster": cluster,
                "trigger_time": self.trigger["_close_time"].isoformat(),
            }
            plan = self._finish_plan(
                sign, origin, self.c5[d], entry, stop, target,
                dol[0], dol[1], cluster, None, extreme, sequence)
            if plan:
                plan["labels"] = list(plan["labels"]) + ["CONTINUATION"]
                return plan
        return None


def evaluate_r8v2(snapshot, context=None, config=DEFAULT_R8V2_CONFIG):
    """Evaluate one variant against a tower snapshot.

    Return shape: {state, direction, variant, dol_map, dol, origin,
    labels, trade_plan, audit_events, invalid_reason, waiting_for,
    evaluated_at, header_state}.  ``trade_plan`` is a shadow plan
    only; recording it is the evaluator/journal's job, and only
    while the separate ``shadow_on`` gate is on.
    """
    engine = _Engine(snapshot, context, config)
    base = {
        "variant": config.variant,
        "dol_map": engine._dol_map,
        "evaluated_at": engine.now.isoformat(),
        # H14 indicator for dashboard display (logging only).
        "pd_eq": engine._pd_eq_context(
            1, engine.current_bid if engine.current_bid is not None
            else (engine.trigger["close"] if engine.trigger else None)),
        "entry_model": None,
    }
    if engine.trigger is None or engine.trigger.get("_start") is None \
            or len(engine.c5) < 15:
        return {
            **base, "state": "NO_DATA", "direction": None, "dol": None,
            "origin": None, "labels": [], "trade_plan": None,
            "audit_events": [], "invalid_reason": None,
            "waiting_for": "Closed 5M candles",
            "header_state": f"R8V2 {config.variant} · no data",
        }
    plan = None
    # Long primary first; short mirror second (Andy variants).
    for sign in (1, -1):
        if getattr(config, "entry_style", "RETRACE_1M") \
                == "SESSION_CONTINUATION":
            plan = engine.evaluate_session_continuation(sign)
        elif getattr(config, "entry_style", "RETRACE_1M") == "FVG_LIMIT":
            plan = engine.evaluate_fvg_limit(sign)
        elif getattr(config, "entry_style", "RETRACE_1M") == "CONTINUATION":
            plan = engine.evaluate_continuation(sign)
        elif config.kind == "ANDY":
            plan = engine.evaluate_andy(sign)
        else:
            plan = engine.evaluate_comparator(sign)
        if plan:
            break
    if plan:
        return {
            **base,
            "state": "TRIGGERED",
            "direction": plan["direction"],
            "dol": {"label": plan["dol_label"], "price": plan["dol_price"]},
            "origin": {"label": plan["origin_label"],
                       "price": plan["origin_price"]},
            "labels": plan["labels"],
            "entry_model": plan.get("entry_model"),
            "trade_plan": plan,
            "audit_events": engine.audit,
            "invalid_reason": None,
            "waiting_for": None,
            "header_state": (
                f"R8V2 {config.variant} TRIGGERED {plan['direction']} "
                f"planned {plan['planned_rr']:.2f}R (shadow only)"),
        }
    return {
        **base,
        "state": "AUDIT_ONLY" if engine.audit else "WAITING",
        "direction": None,
        "dol": None,
        "origin": None,
        "labels": [],
        "trade_plan": None,
        "audit_events": engine.audit,
        "invalid_reason": engine.audit[0]["reason"] if engine.audit else None,
        "waiting_for": "Sweep + displacement sequence at a marked origin",
        "header_state": f"R8V2 {config.variant} · waiting (shadow only)",
    }
