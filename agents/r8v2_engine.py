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

Andy sequence (long primary, short higher-bar mirror):
  origin (Asia Low / PDL / NYAM / NYPM / RTH Low) overlapped by an
  unfilled 1H FVG zone -> 5M sweep-through into the zone closing
  back beyond the origin -> 5M displacement confirmation within
  12 candles -> first displacement trigger closing beyond the zone
  midpoint, entry <=60pts from origin -> tight stop beyond sweep
  extreme (15pt floor / 80pt cap) -> target nearest edge of the
  opposing DOL cluster (Asia High / PDH / PWH / untapped swing),
  minimum planned RR 2.0R (short mirror 3.0R, max 1/day).
  Asia entries 09:15-17:00 Brisbane; London would-be entries are
  audit-logged, not traded.  Caps/cooldown/no-flip/news sit-out per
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
from agents.r8v2_config import DEFAULT_R8V2_CONFIG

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


class _Engine:
    def __init__(self, snapshot, context, config):
        self.snapshot = snapshot if isinstance(snapshot, dict) else {}
        self.context = context or {}
        self.config = config
        self.now = snapshot_now(snapshot, self.context.get("now"))
        self.c5 = self._closed(self.snapshot.get("5M") or [], "5M")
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
        self._fvgs_1h = self._precompute_fvgs_1h()
        self._prior_daily_cache = None
        self._asia_prefix = None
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

    def _precompute_fvgs_1h(self):
        rows = self.c1h[-200:]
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
        # Dedupe near-identical prices, keeping the priority label.
        found.sort(key=lambda item: _ORIGIN_PRIORITY.get(item[0], 9))
        unique = []
        for label, price in found:
            if any(abs(price - kept[1]) <= 1.0 for kept in unique):
                continue
            unique.append((label, price))
        return [{"label": label, "price": price} for label, price in unique]

    def zone_1h(self, sign, origin_price, sweep_start):
        """Most recent unfilled 1H FVG overlapping the origin [A]."""
        tolerance = self.config.zone_overlap_atr_15m * self.atr15
        wanted = "BULLISH_FVG" if sign > 0 else "BEARISH_FVG"
        best = None
        for fvg in self._fvgs_1h:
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
                "lower": fvg["lower"], "upper": fvg["upper"],
                "midpoint": (fvg["lower"] + fvg["upper"]) / 2.0,
                "size": fvg["size"],
                "formed_at": fvg["formed_close"].isoformat(),
            }
        return best

    def dol_candidates(self, sign, entry):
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
            if level.get("kind") not in ("SWING", "EQ"):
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

    # -- shared helpers ----------------------------------------------

    def _audit(self, reason, sign, origin=None, sweep=None, detail=None,
               planned_rr=None):
        event = {
            "variant": self.config.variant,
            "direction": "LONG" if sign > 0 else "SHORT",
            "reason": reason,
            "origin_label": (origin or {}).get("label"),
            "origin_price": (origin or {}).get("price"),
            "sweep_time": sweep["_start"].isoformat() if sweep else None,
            "trigger_time": self.trigger["_close_time"].isoformat(),
            "planned_rr": planned_rr,
            "detail": detail,
        }
        key = (reason, event["direction"], event["origin_label"],
               round(event["origin_price"] or 0, 2), event["sweep_time"])
        if not any(
                (e["reason"], e["direction"], e["origin_label"],
                 round(e["origin_price"] or 0, 2), e["sweep_time"]) == key
                for e in self.audit):
            self.audit.append(event)
        return event

    def _news_paused(self):
        when_trigger = self.trigger["_close_time"]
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
        if sign < 0 and self.config.kind == "ANDY" and \
                (guards.get("shorts_today") or 0) >= self.config.max_shorts_per_day:
            return "SHORT_CAP"
        realised = guards.get("daily_realised_r")
        if realised is not None and realised <= self.config.daily_loss_limit_r:
            return "DAILY_LOSS_LIMIT"
        last_entry = parse_candle_time(guards.get("last_entry_time"))
        if last_entry is not None and self.trigger["_close_time"] < \
                last_entry + timedelta(minutes=self.config.cooldown_minutes):
            return "COOLDOWN"
        for price, direction in guards.get("flipped_origins") or []:
            if direction != ("LONG" if sign > 0 else "SHORT") and \
                    origin is not None and abs(price - origin["price"]) <= 1.0:
                return "NO_FLIP"
        return None

    def _labels(self, sign, origin, zone, sweep_index, cluster_labels,
                sweep_extreme):
        labels = []
        origin_o = sign * origin["price"]
        # Second sweep: origin swept earlier, retraced, swept again.
        day_start = datetime.combine(
            self.session_day, dtime(9, 0), tzinfo=BRISBANE)
        prior_sweeps = [
            i for i in range(max(0, sweep_index - 72), sweep_index - 1)
            if self.c5[i]["_start"].astimezone(BRISBANE) >= day_start
            and sign * (self.c5[i]["low"] if sign > 0
                        else self.c5[i]["high"]) < origin_o
            and sign * self.c5[i]["close"] > origin_o
        ]
        if prior_sweeps:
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
        quality = {"SECOND_SWEEP", "HTF_FVG_DEPTH", "ASIA_RANGE"}
        if len(quality & set(labels)) >= 2:
            labels.append("V2_A_PLUS")
        return labels

    def _session_gate(self, sign, origin, sweep):
        """None if entries allowed now, else audit reason."""
        local = self.trigger_local
        if self.session_day.weekday() >= 5:
            return "OUT_OF_SESSION"
        t = local.time()
        cfg = self.config
        if cfg.kind == "ANDY":
            if dtime(*cfg.asia_entry_start) <= t < dtime(*cfg.asia_entry_end):
                return None
            if t >= dtime(*cfg.asia_entry_end) or t < dtime(*cfg.london_audit_end):
                return "LONDON_WOULD_BE"
            return "OUT_OF_SESSION"
        if dtime(*cfg.asia_entry_start) <= t < dtime(*cfg.comparator_asia_end):
            return None
        if t >= dtime(*cfg.comparator_london_start) \
                or t < dtime(*cfg.comparator_london_end):
            return None
        return "OUT_OF_SESSION"

    def _finish_plan(self, sign, origin, sweep, entry, stop, target,
                     dol_label, dol_price, cluster_labels, zone,
                     sweep_extreme, sequence):
        """Session/news/freshness/guard gates, then the trade plan."""
        width = abs(entry - stop)
        planned_rr = abs(target - entry) / width if width else None
        gate = self._session_gate(sign, origin, sweep)
        if gate:
            self._audit(gate, sign, origin, sweep, planned_rr=planned_rr)
            return None
        news = self._news_paused()
        if news:
            self._audit("NEWS_SITOUT", sign, origin, sweep, detail=news,
                        planned_rr=planned_rr)
            return None
        age = (self.now - self.trigger["_close_time"]).total_seconds() / 60.0
        if age > self.config.trigger_fresh_minutes:
            self._audit("STALE_TRIGGER", sign, origin, sweep,
                        planned_rr=planned_rr)
            return None
        current = self.current_ask if sign > 0 else self.current_bid
        if current is not None and width and \
                sign * (current - entry) > self.config.no_chase_r * width:
            self._audit("NO_CHASE", sign, origin, sweep,
                        planned_rr=planned_rr)
            return None
        block = self._guard_block(sign, origin)
        if block:
            self._audit(block, sign, origin, sweep, planned_rr=planned_rr)
            return None
        labels = self._labels(sign, origin, zone, sequence["sweep_index"],
                              cluster_labels, sweep_extreme)
        plan = {
            "variant": self.config.variant,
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
            "trigger_time": self.trigger["_close_time"].isoformat(),
            "opened_at": self.trigger["_close_time"].isoformat(),
            "labels": labels,
            "partial_fraction": self.config.partial_fraction,
            "partial_r": self.config.partial_r
            if self.config.partial_fraction else None,
            "be_after_r": self.config.be_after_r
            if self.config.partial_fraction else None,
            "sequence_audit": sequence,
        }
        return plan

    # -- Andy variants (A/B) ------------------------------------------

    def evaluate_andy(self, sign):
        cfg = self.config
        t = self.t
        if not self._disp_at(t, sign):
            return None
        trigger_close_o = sign * self.trigger["close"]
        entry = _f(self.trigger.get("ask_close")) if sign > 0 \
            else _f(self.trigger.get("bid_close"))
        if entry is None:
            entry = self.trigger["close"] + sign * self.spread / 2.0
        plans = []
        earliest = max(1, t - cfg.trigger_window_candles)
        for i in range(earliest, t + 1):
            sweep = self.c5[i]
            sweep_extreme = sweep["low"] if sign > 0 else sweep["high"]
            for origin in self.origins(sign, sweep["_start"]):
                origin_o = sign * origin["price"]
                if sign * sweep_extreme >= origin_o:
                    continue  # no sweep-through this origin
                # Close back beyond origin same or next candle.
                close_back = sign * sweep["close"] > origin_o or (
                    i + 1 <= t and sign * self.c5[i + 1]["close"] > origin_o)
                if not close_back:
                    continue
                # Displacement confirmation within 12 candles, and the
                # trigger is the first displacement beyond the zone
                # midpoint (checked once the zone is known).
                confirmed = any(
                    self._disp_at(d, sign)
                    and sign * self.c5[d]["close"] > origin_o
                    for d in range(i, min(i + cfg.displacement_window_candles,
                                          t) + 1))
                if not confirmed:
                    continue
                zone = self.zone_1h(sign, origin["price"], sweep["_start"])
                if zone is None:
                    self._audit("NO_1H_FVG_ZONE", sign, origin, sweep)
                    continue
                zone_low_o = sign * (zone["lower"] if sign > 0
                                     else zone["upper"])
                # Close through origin + far edge invalidates.
                if any(sign * self.c5[j]["close"] < zone_low_o
                       for j in range(i, t + 1)):
                    self._audit("ZONE_FAILED", sign, origin, sweep)
                    continue
                midpoint_o = sign * zone["midpoint"]
                if trigger_close_o <= midpoint_o or trigger_close_o <= origin_o:
                    continue  # trigger not beyond midpoint/origin yet
                if any(self._disp_at(d, sign)
                       and sign * self.c5[d]["close"] > midpoint_o
                       for d in range(i, t)):
                    continue  # already triggered on an earlier candle
                if sign * (entry - origin["price"]) \
                        > cfg.entry_max_distance_points:
                    self._audit("ENTRY_TOO_FAR", sign, origin, sweep)
                    continue
                extreme = min(
                    (self.c5[j]["low"] if sign > 0 else self.c5[j]["high"])
                    for j in range(i, t + 1)) if sign > 0 else max(
                    self.c5[j]["high"] for j in range(i, t + 1))
                buffer = max(cfg.stop_buffer_min_points,
                             cfg.stop_buffer_spread_multiple * self.spread)
                stop = extreme - sign * buffer
                width = abs(entry - stop)
                if width < cfg.stop_floor_points:
                    stop = entry - sign * cfg.stop_floor_points
                    width = cfg.stop_floor_points
                if width > cfg.stop_cap_points:
                    self._audit("STOP_TOO_WIDE", sign, origin, sweep,
                                detail=f"width {width:.1f}pts")
                    continue
                dol, cluster = self.dol_cluster_target(sign, entry)
                if dol is None:
                    self._audit("NO_DOL", sign, origin, sweep)
                    continue
                dol_label, target = dol
                planned_rr = abs(target - entry) / width
                floor = cfg.min_planned_rr if sign > 0 \
                    else cfg.short_min_planned_rr
                if planned_rr < floor:
                    self._audit(
                        "RR_FLOOR" if sign > 0 else "SHORT_RR_BAR",
                        sign, origin, sweep, planned_rr=planned_rr)
                    continue
                sequence = {
                    "sweep_index": i,
                    "sweep_time": sweep["_start"].isoformat(),
                    "sweep_extreme": extreme,
                    "origin_label": origin["label"],
                    "origin_price": origin["price"],
                    "zone": zone,
                    "dol_label": dol_label,
                    "dol_cluster": cluster,
                    "trigger_time": self.trigger["_close_time"].isoformat(),
                }
                plan = self._finish_plan(
                    sign, origin, sweep, entry, stop, target, dol_label,
                    target, cluster, zone, extreme, sequence)
                if plan:
                    plans.append((
                        _ORIGIN_PRIORITY.get(origin["label"], 9), -i, plan))
        if not plans:
            return None
        plans.sort(key=lambda item: (item[0], item[1]))
        return plans[0][2]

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
                    "origin_label": origin["label"],
                    "origin_price": origin["price"],
                    "zone": {"lower": lower, "upper": upper,
                             "midpoint": midpoint, "timeframe": "5M"},
                    "dol_label": dol[0],
                    "dol_cluster": cluster,
                    "trigger_time": self.trigger["_close_time"].isoformat(),
                }
                plan = self._finish_plan(
                    sign, origin, sweep, entry, stop, target, dol[0],
                    dol[1], cluster, None, extreme, sequence)
                if plan:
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
        plan = engine.evaluate_andy(sign) if config.kind == "ANDY" \
            else engine.evaluate_comparator(sign)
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
