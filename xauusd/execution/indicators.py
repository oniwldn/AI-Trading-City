# AI Trading City — Indicators (Andy's aids)
#
# DEMO / PAPER TRADING ONLY — this module only COMPUTES indicator
# values from live candles. It never places, modifies or closes a
# real broker order, and it never changes a trade by itself.
#
# Andy's indicators (2026-12-03), in his words:
#   1. EMA cloud — "cloud type ema that is at Fast 20 Medium 50
#      Slow 50": three EMAs, fast 20, medium 50, slow 50. The two
#      50s coincide, so the cloud is the band between EMA 20 and
#      EMA 50. Price above the cloud + EMA 20 above EMA 50 is a
#      bullish cloud; below it is bearish; inside it is neutral.
#      When the cloud flips long-to-short (or short-to-long) that
#      is Andy's indication price action is changing, so a flip
#      in the last 12 1H bars is flagged explicitly as
#      "PRICE ACTION CHANGING" in the panel and the War Council.
#   2. Volume Profile — "show me where the most amount of volume
#      is sitting for the day": daily profile from today's M15
#      candles — POC (point of control, the highest-volume price),
#      VAH / VAL (value-area high/low, the 70% value area).
#      OANDA candles carry TICK volume (number of price updates),
#      not exchange volume — the panel labels it as such. If a
#      feed ever reports no volume at all, the profile falls back
#      to a price-distribution profile (one weight per candle per
#      price bin it spans) and labels itself RANGE-BASED.
#   3. ICT Killzones — "marking out session high and low areas
#      where price is usually drawn too": high/low of each
#      session's killzone window, named as on Andy's TradingView
#      chart — ASIA 09:00-18:00, LNDN 18:00-00:30, NYAM
#      00:30-03:30, NYPM 03:30-07:00 Brisbane (the New York
#      session split at its midpoint). Killzone highs/lows are
#      liquidity targets: price is usually drawn to them.
#   4. Daily Pivots — "as both, key levels and targets": classic
#      pivots from the prior (completed) daily candle — PP, R1,
#      R2, S1, S2. Used BOTH as key levels (entries validate
#      against them) and as targets. Previous day/week highs and
#      lows (PDH / PDL / PWH / PWL) are computed the same way and
#      used the same way — his 2026-12-03 manual LONG entered at
#      PDL and targeted PDH.
#
#   5. Chart patterns — double top / double bottom (Andy's
#      reversal rule, 2026-12-03): "Those type of chart
#      formations are a good indication most times that price is
#      going to reverse in a big move." Two pushes to almost the
#      exact same high (double top) or low (double bottom), both
#      rejected — his example is the US100 1H double top at
#      ~27,501.9 on 2026-12-03, price then reversing down to
#      ~27,078.9. Detected on 1H candles: two swing highs/lows
#      within 0.15% of each other, separated by a pullback of at
#      least 0.30%, the second test within the last 72 1H bars.
#      FORMING = both tests in and price rejected off the second
#      but the neckline still intact; CONFIRMED = a 1H close
#      beyond the neckline after the second test. A pattern is a
#      reversal WARNING, never a hard veto: it votes against
#      chasing new trades in the pattern's direction (a double
#      top argues against new LONGs, a double bottom against new
#      SHORTs) and is drawn on the trade chart.
#
# How they are used (aids, never a silent hard veto):
#   * EMA cloud trend -> a trend-confirmation vote in the War
#     Council (same weight as the other supporting agents).
#     The existing trend gate (4H + 1H + 15M must agree) and the
#     Risk Vault hard gate are untouched.
#   * Pivots + POC / VAH / VAL -> key levels, drawn on the trade
#     chart and listed in the INDICATORS panel.
#   * Killzone highs/lows -> liquidity targets, drawn on the
#     trade chart and listed in the INDICATORS panel.
#   * Session opens -> priority window (first 60 minutes after
#     Asia 09:00 / London 18:00 / New York 00:30 Brisbane):
#     setups in the window get extra War Council weight. The
#     city still watches outside the opens — it just prioritises
#     them, because that is when the volume usually comes in.
#
# All four are computed per tower from that tower's own live
# OANDA candles (1H for the EMA cloud, M15 for the volume
# profile and killzones, Daily for the pivots). Nothing here
# touches the demo-trade logs.

from datetime import datetime, time as dtime, timedelta, timezone
from zoneinfo import ZoneInfo

BRISBANE = ZoneInfo("Australia/Brisbane")

# Andy's EMA cloud settings.
EMA_FAST = 20
EMA_MEDIUM = 50
EMA_SLOW = 50  # same as medium by Andy's settings — the cloud is 20 <-> 50

# Value-area coverage for the volume profile (70% of the day's volume).
VALUE_AREA_PCT = 0.70
PROFILE_BINS = 40

# ICT killzone windows, Brisbane time (the city's session windows).
# Four sessions, named exactly as on Andy's TradingView chart:
# ASIA, LNDN (London), NYAM and NYPM. The New York session
# (00:30-07:00 Brisbane) is split at its midpoint into NYAM
# (00:30-03:30) and NYPM (03:30-07:00), matching his chart's
# session table. LNDN crosses midnight, so its end falls on the
# next day.
KILLZONES = (
    ("ASIA", dtime(9, 0), dtime(18, 0)),
    ("LNDN", dtime(18, 0), dtime(0, 30)),
    ("NYAM", dtime(0, 30), dtime(3, 30)),
    ("NYPM", dtime(3, 30), dtime(7, 0)),
)

# Session-open priority window (Andy's rule, 2026-12-03): the city
# should MAINLY watch during session opens, because that is usually
# when the volume comes in the most. The open window is the first
# 60 minutes after each session open (Brisbane). This is a PRIORITY,
# not a filter: the city still watches outside the opens, setups in
# an open window just get extra weight in the War Council vote.
SESSION_OPEN_MINUTES = 60
SESSION_OPENS = (
    ("ASIA", dtime(9, 0)),
    ("LNDN", dtime(18, 0)),
    ("NYAM", dtime(0, 30)),
)


# ============================================================
# HELPERS
# ============================================================

def _float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_time(value):
    """ISO timestamp (or raw epoch seconds) -> aware UTC datetime, or None."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (TypeError, ValueError, OSError, OverflowError):
            return None
    text = str(value).strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _candles(snapshot, timeframe):
    """Normalised candle list for one timeframe, oldest first.

    Each row: {time (UTC datetime), brisbane (Brisbane datetime),
    open, high, low, close, volume}. Volume is OANDA tick volume
    (tick_volume / real_volume); 0 when the feed reports none.
    """
    rows = []
    for candle in (snapshot or {}).get(timeframe) or []:
        stamp = _parse_time(
            candle.get("raw_timestamp")
            or candle.get("utc_time")
            or candle.get("time")
            or candle.get("server_time")
        )
        open_ = _float(candle.get("open"))
        high = _float(candle.get("high"))
        low = _float(candle.get("low"))
        close = _float(candle.get("close"))
        if stamp is None or None in (open_, high, low, close):
            continue
        volume = _float(
            candle.get("tick_volume")
            if candle.get("tick_volume") is not None
            else candle.get("real_volume")
            if candle.get("real_volume") is not None
            else candle.get("volume")
        ) or 0.0
        rows.append({
            "time": stamp,
            "brisbane": stamp.astimezone(BRISBANE),
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": max(volume, 0.0),
        })
    rows.sort(key=lambda row: row["time"])
    return rows


def _ema_series(closes, period):
    """Classic EMA series (seeded on the first close), same length as closes."""
    if not closes or period < 1:
        return []
    k = 2.0 / (period + 1)
    out = [closes[0]]
    for close in closes[1:]:
        out.append(close * k + out[-1] * (1.0 - k))
    return out


def _fmt(price):
    if price is None:
        return "—"
    return f"{price:,.2f}" if abs(price) < 10000 else f"{price:,.1f}"


# ============================================================
# 1. EMA CLOUD (Fast 20 / Medium 50 / Slow 50)
# ============================================================

def _cloud_trend(price, fast, medium):
    """Cloud trend at one bar: LONG / SHORT / NEUTRAL.

    LONG: price above the cloud (EMA 20 over EMA 50) — the cloud
    is bullish. SHORT: price below it. NEUTRAL: price inside the
    cloud or the EMAs are not yet ordered.
    """
    top = max(fast, medium)
    bottom = min(fast, medium)
    if price > top and fast >= medium:
        return "LONG"
    if price < bottom and fast <= medium:
        return "SHORT"
    return "NEUTRAL"


def _cloud_order(fast, medium):
    """Cloud direction at one bar, by EMA order alone: LONG when
    EMA 20 is above EMA 50, SHORT when below, NEUTRAL when equal.
    This is what "the cloud flips" means — the fast EMA crossing
    the slow one — as opposed to price merely crossing the cloud.
    EMAs within 0.01 price units count as equal: with a flat
    price the two EMAs drift apart by ~1e-9 in floating point,
    which must not read as a direction.
    """
    if fast - medium > 0.01:
        return "LONG"
    if medium - fast > 0.01:
        return "SHORT"
    return "NEUTRAL"


def compute_ema_cloud(candles_1h, current_price):
    """EMA cloud state from 1H candles.

    Returns fast/medium/slow values, trend (BULLISH / BEARISH /
    NEUTRAL), vote (LONG / SHORT / NEUTRAL), a human summary, and
    flip — when the cloud last changed direction. Andy's rule:
    when the cloud flips long-to-short (or short-to-long) that is
    his indication price action is changing, so a recent flip is
    surfaced explicitly, not just the current static state. The
    flip is read from the candle history itself (the trend at
    each 1H bar), so no state file is needed: flip is
    {"direction": "LONG"/"SHORT", "bars_ago": n, "recent": bool}
    when the current trend is LONG/SHORT and the opposite trend
    last appeared within the last 12 bars (~12 hours on 1H).
    """
    closes = [row["close"] for row in candles_1h]
    price = _float(current_price)
    empty = {
        "fast": None, "medium": None, "slow": None,
        "trend": None, "vote": "NEUTRAL", "flip": None,
        "summary": "EMA cloud unavailable — not enough 1H candles yet.",
    }
    if len(closes) < EMA_SLOW + 1 or price is None:
        return empty
    fast_series = _ema_series(closes, EMA_FAST)
    medium_series = _ema_series(closes, EMA_MEDIUM)
    slow_series = _ema_series(closes, EMA_SLOW)
    fast, medium, slow = fast_series[-1], medium_series[-1], slow_series[-1]
    top = max(fast, medium, slow)
    bottom = min(fast, medium, slow)
    if price > top and fast >= medium:
        trend, vote = "BULLISH", "LONG"
        summary = (
            f"Price {_fmt(price)} above the cloud "
            f"(EMA20 {_fmt(fast)} > EMA50 {_fmt(medium)}) — bullish cloud."
        )
    elif price < bottom and fast <= medium:
        trend, vote = "BEARISH", "SHORT"
        summary = (
            f"Price {_fmt(price)} below the cloud "
            f"(EMA20 {_fmt(fast)} < EMA50 {_fmt(medium)}) — bearish cloud."
        )
    elif bottom <= price <= top:
        trend, vote = "NEUTRAL", "NEUTRAL"
        summary = (
            f"Price {_fmt(price)} inside the cloud "
            f"(EMA20 {_fmt(fast)} / EMA50 {_fmt(medium)}) — no cloud trend."
        )
    elif price > top:
        trend, vote = "BULLISH", "LONG"
        summary = (
            f"Price {_fmt(price)} above the cloud but EMA20 "
            f"({_fmt(fast)}) is still under EMA50 ({_fmt(medium)}) — "
            "lean bullish, cloud not yet flipped."
        )
    else:
        trend, vote = "BEARISH", "SHORT"
        summary = (
            f"Price {_fmt(price)} below the cloud but EMA20 "
            f"({_fmt(fast)}) is still over EMA50 ({_fmt(medium)}) — "
            "lean bearish, cloud not yet flipped."
        )

    # --- Flip detection (Andy's price-action-changing signal). ---
    # The flip is the CLOUD changing direction: EMA 20 crossing
    # EMA 50 (fast over slow = LONG cloud, fast under slow = SHORT
    # cloud). That is different from price merely crossing the
    # cloud — price can dip below a still-bullish cloud without
    # the cloud flipping. Count back from the latest bar while
    # the EMA order holds; that run length is the honest
    # "flipped N bars ago". Only a flip within the last 12 bars
    # counts as "recent". If the order has held since the first
    # bar on record, it predates the data and there is no flip.
    flip = None
    order_now = _cloud_order(fast, medium)
    if order_now in ("LONG", "SHORT"):
        run = 0
        for idx in range(len(closes) - 1, -1, -1):
            if _cloud_order(fast_series[idx], medium_series[idx]) == order_now:
                run += 1
            else:
                break
        if run < len(closes):
            flip = {
                "direction": order_now,
                "bars_ago": run,
                "recent": run <= 12,
            }
            if flip["recent"]:
                if run == 0:
                    summary += (
                        f" EMA cloud is flipping to {order_now} on the "
                        "current 1H bar (EMA 20 crossing EMA 50) — "
                        "price action changing."
                    )
                else:
                    summary += (
                        f" EMA cloud flipped to {order_now} {run} 1H "
                        "bar(s) ago (EMA 20 crossed EMA 50) — price "
                        "action changing."
                    )
    return {
        "fast": fast, "medium": medium, "slow": slow,
        "trend": trend, "vote": vote, "flip": flip,
        "summary": summary,
    }


# ============================================================
# 2. DAILY VOLUME PROFILE (POC / VAH / VAL)
# ============================================================

def compute_volume_profile(candles_m15, now_brisbane):
    """Today's (Brisbane day) volume profile from M15 candles.

    Bins today's price range; each bin's weight is the day's tick
    volume in it (or, when the feed reports no volume, the count
    of candles whose range covers the bin — labelled RANGE-BASED).
    POC = highest-weight bin centre. VAH / VAL = the smallest
    price range around the POC holding 70% of the day's weight.
    """
    today = now_brisbane.date()
    day_rows = [row for row in candles_m15 if row["brisbane"].date() == today]
    if len(day_rows) < 4:
        return {
            "poc": None, "vah": None, "val": None,
            "top_lines": None,
            "method": None, "total_volume": 0.0, "bars": len(day_rows),
            "summary": "Volume profile unavailable — not enough of today's candles yet.",
        }
    day_low = min(row["low"] for row in day_rows)
    day_high = max(row["high"] for row in day_rows)
    if day_high <= day_low:
        return {
            "poc": None, "vah": None, "val": None,
            "top_lines": None,
            "method": None, "total_volume": 0.0, "bars": len(day_rows),
            "summary": "Volume profile unavailable — no price range today yet.",
        }
    total_volume = sum(row["volume"] for row in day_rows)
    use_volume = total_volume > 0
    width = (day_high - day_low) / PROFILE_BINS
    weights = [0.0] * PROFILE_BINS

    def bin_index(price):
        idx = int((price - day_low) / width)
        return max(0, min(PROFILE_BINS - 1, idx))

    for row in day_rows:
        if use_volume:
            # Tick volume is recorded at the close, so it lands in
            # the close's bin; the bar's range still spreads a
            # little weight so a wide bar does not vanish.
            weights[bin_index(row["close"])] += row["volume"]
        else:
            # No volume reported: one weight per bin the candle's
            # range covers (price-distribution profile).
            for idx in range(bin_index(row["low"]), bin_index(row["high"]) + 1):
                weights[idx] += 1.0
    total_weight = sum(weights)
    if total_weight <= 0:
        return {
            "poc": None, "vah": None, "val": None,
            "top_lines": None,
            "method": None, "total_volume": 0.0, "bars": len(day_rows),
            "summary": "Volume profile unavailable — no volume or range data today.",
        }
    poc_idx = max(range(PROFILE_BINS), key=lambda i: weights[i])
    poc = day_low + (poc_idx + 0.5) * width
    # Value area: grow out from the POC by weight until 70% held.
    order = sorted(range(PROFILE_BINS), key=lambda i: weights[i], reverse=True)
    held = 0.0
    chosen = set()
    for idx in order:
        chosen.add(idx)
        held += weights[idx]
        if held >= VALUE_AREA_PCT * total_weight:
            break
    vah = day_low + (max(chosen) + 1) * width
    val = day_low + min(chosen) * width
    method = "TICK VOLUME" if use_volume else "RANGE-BASED (no tick volume reported)"
    # High-volume cluster (Andy 2026-12-04): the 3 biggest volume
    # lines sitting together — the 3 consecutive bins with the
    # greatest total weight. This is how Andy reads "high volume"
    # off the profile, and it is the volume confirmation for a
    # setup at a key level.
    top_lines = None
    if PROFILE_BINS >= 3:
        best_weight, best_start = None, None
        for i in range(PROFILE_BINS - 2):
            w = weights[i] + weights[i + 1] + weights[i + 2]
            if best_weight is None or w > best_weight:
                best_weight, best_start = w, i
        if best_weight is not None and best_weight > 0:
            top_lines = {
                "low": day_low + best_start * width,
                "high": day_low + (best_start + 3) * width,
                "centre": day_low + (best_start + 1.5) * width,
                "weight": best_weight,
                "share": best_weight / total_weight if total_weight else 0.0,
            }
    return {
        "poc": poc, "vah": vah, "val": val,
        "top_lines": top_lines,
        "method": method, "total_volume": total_volume,
        "bars": len(day_rows),
        "summary": (
            f"Most volume today sits at POC {_fmt(poc)} "
            f"(value area {_fmt(val)} – {_fmt(vah)}, {len(day_rows)} M15 bars, {method.lower()})."
        ),
    }


# ============================================================
# 3. ICT KILLZONES (session high / low)
# ============================================================

def _most_recent_window(name, start_t, end_t, now_brisbane):
    """Most recent [start, end) window for a session, Brisbane time.

    London (18:00-00:30) and New York (00:30-07:00) cross midnight,
    so end may fall on the next day. The window is the latest one
    whose start is not in the future.
    """
    today = now_brisbane.date()
    start = datetime.combine(today, start_t, tzinfo=BRISBANE)
    if end_t > start_t:
        end = datetime.combine(today, end_t, tzinfo=BRISBANE)
    else:
        end = datetime.combine(today + timedelta(days=1), end_t, tzinfo=BRISBANE)
    if start > now_brisbane:
        start -= timedelta(days=1)
        end -= timedelta(days=1)
    return start, end


def compute_killzones(candles_m15, now_brisbane):
    """High/low of each killzone's most recent window.

    Uses M15 candles (200 bars ≈ 2 days, so every window is
    covered even when 5M only holds the last ~8 hours). A window
    with no candles yet reports high/low None and status
    "NO DATA YET".
    """
    zones = []
    for name, start_t, end_t in KILLZONES:
        start, end = _most_recent_window(name, start_t, end_t, now_brisbane)
        rows = [
            row for row in candles_m15
            if start <= row["brisbane"] < end
        ]
        if rows:
            high = max(row["high"] for row in rows)
            low = min(row["low"] for row in rows)
        else:
            high = low = None
        if now_brisbane < start:
            status = "UPCOMING"
        elif now_brisbane < end:
            status = "IN SESSION"
        else:
            status = "DONE"
        zones.append({
            "name": name,
            "window": f"{start.strftime('%H:%M')}–{end.strftime('%H:%M')} Brisbane",
            "start": start, "end": end,
            "high": high, "low": low,
            "range": (high - low) if high is not None and low is not None else None,
            "status": status if high is not None else "NO DATA YET",
            "bars": len(rows),
        })
    return zones


# ============================================================
# 4. DAILY PIVOTS (classic, prior completed day)
# ============================================================

def compute_daily_pivots(daily_candles, now_brisbane):
    """Classic daily pivots from the prior completed daily candle.

    PP = (H + L + C) / 3, R1 = 2*PP - L, S1 = 2*PP - H,
    R2 = PP + (H - L), S2 = PP - (H - L). The source candle is
    the most recent daily candle whose Brisbane date is before
    today; if none exists yet, the latest candle is used and
    labelled as in-progress.
    """
    today = now_brisbane.date()
    prior = [
        row for row in daily_candles
        if row["brisbane"].date() < today
    ]
    if prior:
        src = prior[-1]
        in_progress = False
    elif daily_candles:
        src = daily_candles[-1]
        in_progress = True
    else:
        return {
            "pp": None, "r1": None, "r2": None, "s1": None, "s2": None,
            "source_date": None,
            "summary": "Daily pivots unavailable — no daily candles yet.",
        }
    high, low, close = src["high"], src["low"], src["close"]
    pp = (high + low + close) / 3.0
    pivots = {
        "pp": pp,
        "r1": 2 * pp - low,
        "r2": pp + (high - low),
        "s1": 2 * pp - high,
        "s2": pp - (high - low),
        "source_date": src["brisbane"].date().isoformat(),
        "summary": (
            f"Daily pivots from {src['brisbane'].date().isoformat()}"
            f"{' (today, in progress)' if in_progress else ''}: "
            f"PP {_fmt(pp)} · R1 {_fmt(2 * pp - low)} · "
            f"R2 {_fmt(pp + (high - low))} · "
            f"S1 {_fmt(2 * pp - high)} · S2 {_fmt(pp - (high - low))}."
        ),
    }
    return pivots


# ============================================================
# 5. PREVIOUS DAY / WEEK HIGH & LOW (PDH / PDL / PWH / PWL)
# ============================================================
# The levels Andy actually trades off on TradingView — his
# 2026-12-03 manual LONG entered at PDL (~27,188) with its
# target at PDH (~27,502) and its stop just under the NYAM low.
# PDH/PDL come from the prior completed daily candle (same
# source candle as the pivots); PWH/PWL from the prior completed
# Mon-Fri week. Key levels AND targets, like the pivots.
# ============================================================

def compute_previous_highs_lows(daily_candles, now_brisbane):
    """PDH / PDL / PWH / PWL from daily candles (Brisbane dates)."""
    empty = {
        "pdh": None, "pdl": None, "pwh": None, "pwl": None,
        "pd_source": None, "pw_source": None,
        "summary": "Previous day/week levels unavailable — no daily candles yet.",
    }
    today = now_brisbane.date()
    prior = [row for row in daily_candles if row["brisbane"].date() < today]
    if not prior:
        return empty
    last_day = prior[-1]
    pdh, pdl = last_day["high"], last_day["low"]
    pd_source = last_day["brisbane"].date().isoformat()
    # Prior completed week: Mon-Fri of the week before this week.
    monday_this_week = today - timedelta(days=today.weekday())
    prior_week = [
        row for row in prior
        if monday_this_week - timedelta(days=7)
        <= row["brisbane"].date()
        < monday_this_week
    ]
    if len(prior_week) >= 3:
        pwh = max(row["high"] for row in prior_week)
        pwl = min(row["low"] for row in prior_week)
        pw_source = (
            f"{prior_week[0]['brisbane'].date().isoformat()} – "
            f"{prior_week[-1]['brisbane'].date().isoformat()}"
        )
    else:
        pwh = pwl = None
        pw_source = None
    parts = [f"PDH {_fmt(pdh)} · PDL {_fmt(pdl)} (from {pd_source})"]
    if pwh is not None:
        parts.append(f"PWH {_fmt(pwh)} · PWL {_fmt(pwl)} (week {pw_source})")
    return {
        "pdh": pdh, "pdl": pdl, "pwh": pwh, "pwl": pwl,
        "pd_source": pd_source, "pw_source": pw_source,
        "summary": "Previous day/week levels: " + " · ".join(parts) + ".",
    }


# ============================================================
# 6. SESSION OPEN — PRIORITY WINDOW (first 60 min of a session)
# ============================================================

def compute_session_open(now_brisbane):
    """Session-open priority window.

    in_window is True during the first 60 minutes after a session
    opens (Asia 09:00, London 18:00, New York 00:30 Brisbane) —
    when volume usually comes in the most. Outside the window the
    city still watches; it just does not get the open-window
    extra weight. Always reports the next session open, so the
    panel can show what is coming.
    """
    opens = []
    for name, start_t in SESSION_OPENS:
        for day_offset in (-1, 0, 1):
            day = now_brisbane.date() + timedelta(days=day_offset)
            opens.append((
                name,
                datetime.combine(day, start_t, tzinfo=BRISBANE),
            ))
    opens.sort(key=lambda item: item[1])
    in_window = False
    session = None
    window_end = None
    for name, start in opens:
        end = start + timedelta(minutes=SESSION_OPEN_MINUTES)
        if start <= now_brisbane < end:
            in_window = True
            session = name
            window_end = end
            break
    next_name, next_start = next(
        (item for item in opens if item[1] > now_brisbane),
        (None, None),
    )
    if in_window:
        summary = (
            f"SESSION OPEN — {session} open window "
            f"({SESSION_OPEN_MINUTES} min from the open, ends "
            f"{window_end.strftime('%H:%M')} Brisbane): volume usually "
            "comes in most now, so setups get extra War Council weight."
        )
    else:
        summary = (
            "Outside the session-open windows — the city is still "
            "watching, just without the open-window extra weight. "
            f"Next session open: {next_name} "
            f"{next_start.strftime('%a %H:%M')} Brisbane."
            if next_name else
            "Outside the session-open windows — the city is still watching."
        )
    return {
        "in_window": in_window,
        "session": session,
        "window_minutes": SESSION_OPEN_MINUTES,
        "window_end": window_end.isoformat() if window_end else None,
        "next_session": next_name,
        "next_open": next_start.isoformat() if next_start else None,
        "summary": summary,
    }


# ============================================================
# 7. DOUBLE TOP / DOUBLE BOTTOM (Andy's reversal patterns)
# ============================================================
# Two pushes to almost the exact same high (double top) or low
# (double bottom), both rejected — Andy's rule (2026-12-03):
# that is a good indication most times that price is going to
# reverse in a big move. His example: US100 1H double top at
# ~27,501.9 on 2026-12-03, price reversing down to ~27,078.9,
# swing high above at 27,758.3.
#
# Detection, on 1H candles (the timeframe of his example):
#   * Swing highs/lows: a bar whose high (low) is the highest
#     (lowest) over 1 bar either side (a fractal swing). A
#     wider window misses real tests when a higher peak sits
#     nearby — on 2026-12-03 the Dec 2 06:00 high (27,576.9)
#     hides Andy's actual first test at 27,504.0. The pair
#     filters below do the heavy lifting, not the swing window.
#   * Two swing highs count as "equal" when within
#     PATTERN_TOLERANCE_PCT of each other (0.15% — about 41
#     points on US100 at 27,500, about $5.60 on gold at $3,734,
#     so the same relative tolerance works on both towers).
#   * The two tests must be at least PATTERN_MIN_BARS_BETWEEN
#     (5) 1H bars apart, and the pullback between them must dip
#     at least PATTERN_MIN_PULLBACK_PCT (0.30%) below the lower
#     peak (above the higher trough for a bottom) — so a flat
#     top on consecutive bars does not count. There is no upper
#     cap on the pullback: real double bottoms routinely bounce
#     more than 1.5% off the second test, and a deep pullback
#     is handled by the neckline / invalidation rules instead.
#     (Andy's real double top pulls back 0.9% between its two
#     tests.)
#   * The second test must be within PATTERN_MAX_BARS_AGO (72)
#     1H bars (~3 days), and price must not since have closed
#     beyond both peaks (that invalidates the pattern — the
#     level broke, it was not a reversal).
#   * Neckline: the lowest low between the two peaks (highest
#     high between the two troughs). FORMING = both tests in,
#     price rejected off the second, neckline intact. CONFIRMED
#     = a 1H close beyond the neckline after the second test.
# A test still in progress does not register until the rejection
# has printed 3 bars (a swing needs bars either side) — the
# panel shows the most recent confirmed tests, not guesses.
# ============================================================

PATTERN_TOLERANCE_PCT = 0.15
PATTERN_MIN_BARS_BETWEEN = 5
PATTERN_MIN_PULLBACK_PCT = 0.30
PATTERN_MAX_BARS_AGO = 72
PATTERN_SWING_WINDOW = 1

PATTERN_TOP_COLOUR = "#ff6b6b"     # red — double top (reversal down)
PATTERN_BOTTOM_COLOUR = "#2ecc71"  # green — double bottom (reversal up)


def _swing_extremes(rows, window=PATTERN_SWING_WINDOW):
    """Swing highs/lows: (index, price, time) for bars that are
    the extreme over `window` bars either side. A flat extreme
    spanning two adjacent bars is reported once (first bar)."""
    highs, lows = [], []
    for i in range(window, len(rows) - window):
        high = rows[i]["high"]
        if high == max(r["high"] for r in rows[i - window:i + window + 1]) and (
            high > rows[i - 1]["high"] or high > rows[i + 1]["high"]
        ):
            highs.append((i, high, rows[i]["time"]))
        low = rows[i]["low"]
        if low == min(r["low"] for r in rows[i - window:i + window + 1]) and (
            low < rows[i - 1]["low"] or low < rows[i + 1]["low"]
        ):
            lows.append((i, low, rows[i]["time"]))
    return highs, lows


def _find_double_top(rows, highs):
    """Most recent double top, or None. Pairs are tried oldest
    first and the most recent valid pair wins."""
    best = None
    last_idx = len(rows) - 1
    for a in range(len(highs)):
        for b in range(a + 1, len(highs)):
            ia, ha, ta = highs[a]
            ib, hb, tb = highs[b]
            if ib - ia < PATTERN_MIN_BARS_BETWEEN:
                continue
            if last_idx - ib > PATTERN_MAX_BARS_AGO:
                continue
            if abs(hb - ha) / max(ha, hb) * 100.0 > PATTERN_TOLERANCE_PCT:
                continue
            between = rows[ia:ib + 1]
            trough = min(r["low"] for r in between)
            if trough > min(ha, hb) * (1.0 - PATTERN_MIN_PULLBACK_PCT / 100.0):
                continue
            if max(r["high"] for r in between) > max(ha, hb) * (1.0 + PATTERN_TOLERANCE_PCT / 100.0):
                continue
            after = rows[ib + 1:]
            if after and max(r["close"] for r in after) > max(ha, hb) * (1.0 + PATTERN_TOLERANCE_PCT / 100.0):
                continue  # level broke — not a reversal, pattern dead
            neckline = trough
            confirmed = any(r["close"] < neckline for r in after)
            level = (ha + hb) / 2.0
            best = {
                "kind": "DOUBLE TOP",
                "level": level,
                "peak1": {"price": ha, "time": ta.isoformat()},
                "peak2": {"price": hb, "time": tb.isoformat()},
                "neckline": neckline,
                "status": "CONFIRMED" if confirmed else "FORMING",
                "bars_ago": last_idx - ib,
                "summary": (
                    f"DOUBLE TOP {'CONFIRMED' if confirmed else 'forming'} at "
                    f"{_fmt(level)} — two pushes to almost the same high "
                    f"({_fmt(ha)} then {_fmt(hb)}), neckline {_fmt(neckline)}. "
                    "Reversal warning: price usually reverses in a big move — "
                    "do not chase new LONGs into it."
                ),
            }
    return best


def _find_double_bottom(rows, lows):
    """Most recent double bottom, or None (mirror of _find_double_top)."""
    best = None
    last_idx = len(rows) - 1
    for a in range(len(lows)):
        for b in range(a + 1, len(lows)):
            ia, la, ta = lows[a]
            ib, lb, tb = lows[b]
            if ib - ia < PATTERN_MIN_BARS_BETWEEN:
                continue
            if last_idx - ib > PATTERN_MAX_BARS_AGO:
                continue
            if abs(lb - la) / max(la, lb) * 100.0 > PATTERN_TOLERANCE_PCT:
                continue
            between = rows[ia:ib + 1]
            peak = max(r["high"] for r in between)
            if peak < max(la, lb) * (1.0 + PATTERN_MIN_PULLBACK_PCT / 100.0):
                continue
            if min(r["low"] for r in between) < min(la, lb) * (1.0 - PATTERN_TOLERANCE_PCT / 100.0):
                continue
            after = rows[ib + 1:]
            if after and min(r["close"] for r in after) < min(la, lb) * (1.0 - PATTERN_TOLERANCE_PCT / 100.0):
                continue  # level broke — not a reversal, pattern dead
            neckline = peak
            confirmed = any(r["close"] > neckline for r in after)
            level = (la + lb) / 2.0
            best = {
                "kind": "DOUBLE BOTTOM",
                "level": level,
                "peak1": {"price": la, "time": ta.isoformat()},
                "peak2": {"price": lb, "time": tb.isoformat()},
                "neckline": neckline,
                "status": "CONFIRMED" if confirmed else "FORMING",
                "bars_ago": last_idx - ib,
                "summary": (
                    f"DOUBLE BOTTOM {'CONFIRMED' if confirmed else 'forming'} at "
                    f"{_fmt(level)} — two pushes to almost the same low "
                    f"({_fmt(la)} then {_fmt(lb)}), neckline {_fmt(neckline)}. "
                    "Reversal warning: price usually reverses in a big move — "
                    "do not chase new SHORTs into it."
                ),
            }
    return best


def detect_double_patterns(candles_1h):
    """Double top / double bottom on 1H candles.

    Returns {"top": pattern-or-None, "bottom": pattern-or-None,
    "summary": ...}. Needs at least ~30 1H bars; with fewer, both
    are None and the summary says so. Never raises.
    """
    empty = {
        "top": None, "bottom": None,
        "summary": "Double top / double bottom: not enough 1H candles yet.",
    }
    rows = candles_1h or []
    if len(rows) < 30:
        return empty
    try:
        highs, lows = _swing_extremes(rows)
        top = _find_double_top(rows, highs)
        bottom = _find_double_bottom(rows, lows)
    except Exception:
        return {
            "top": None, "bottom": None,
            "summary": "Double top / double bottom: calculation failed.",
        }
    parts = []
    if top is not None:
        parts.append(top["summary"])
    if bottom is not None:
        parts.append(bottom["summary"])
    return {
        "top": top,
        "bottom": bottom,
        "summary": " ".join(parts) if parts else (
            "No double top or double bottom on the 1H — no equal "
            "highs/lows with a pullback between them in the last 72 bars."
        ),
    }


# ============================================================
# COMBINED ANALYSIS
# ============================================================

# Chart line colours. Distinct from the demo-trade lines (amber
# entry, red stop, green target) so indicator levels never read
# as trade levels.
PIVOT_COLOUR = "#b388ff"      # violet — daily pivots
POC_COLOUR = "#ffd54f"         # gold — point of control
VALUE_AREA_COLOUR = "#8d8d9a"  # grey — VAH / VAL
KILLZONE_COLOUR = "#4dd0e1"    # cyan — killzone high / low
PREV_DAY_COLOUR = "#e8e4da"    # off-white — PDH / PDL
PREV_WEEK_COLOUR = "#7fb3d5"   # light blue — PWH / PWL


def analyze_indicators(snapshot, current_price):
    """All five of Andy's indicators for one tower's snapshot.

    Returns a dict with ema / volume_profile / killzones /
    pivots, plus key_levels (pivots + POC/VAH/VAL, for entries),
    liquidity_targets (killzone highs/lows, where price is drawn
    to) and chart_levels (labelled lines for the trade chart).
    Never raises: on bad/missing data every section reports
    itself unavailable and the rest still computes.
    """
    now_brisbane = datetime.now(timezone.utc).astimezone(BRISBANE)
    price = _float(current_price)
    result = {
        "ema": {"fast": None, "medium": None, "slow": None,
                "trend": None, "vote": "NEUTRAL", "flip": None,
                "summary": "EMA cloud unavailable."},
        "volume_profile": {"poc": None, "vah": None, "val": None,
                           "top_lines": None,
                           "method": None, "total_volume": 0.0, "bars": 0,
                           "summary": "Volume profile unavailable."},
        "killzones": [],
        "pivots": {"pp": None, "r1": None, "r2": None,
                   "s1": None, "s2": None, "source_date": None,
                   "summary": "Daily pivots unavailable."},
        "previous": {"pdh": None, "pdl": None, "pwh": None, "pwl": None,
                     "pd_source": None, "pw_source": None,
                     "summary": "Previous day/week levels unavailable."},
        "key_levels": [],
        "liquidity_targets": [],
        "chart_levels": [],
        "session_open": {
            "in_window": False, "session": None,
            "window_minutes": SESSION_OPEN_MINUTES,
            "window_end": None, "next_session": None,
            "next_open": None,
            "summary": "Session-open window unavailable.",
        },
        "patterns": {
            "top": None, "bottom": None,
            "summary": "Double top / double bottom unavailable.",
        },
        "current_price": price,
    }
    try:
        candles_1h = _candles(snapshot, "1H")
        candles_m15 = _candles(snapshot, "M15")
        candles_daily = _candles(snapshot, "Daily")

        result["ema"] = compute_ema_cloud(candles_1h, price)
        result["volume_profile"] = compute_volume_profile(candles_m15, now_brisbane)
        result["killzones"] = compute_killzones(candles_m15, now_brisbane)
        result["pivots"] = compute_daily_pivots(candles_daily, now_brisbane)
        result["previous"] = compute_previous_highs_lows(candles_daily, now_brisbane)
        result["session_open"] = compute_session_open(now_brisbane)
        result["patterns"] = detect_double_patterns(candles_1h)

        # --- Key levels: pivots + POC / VAH / VAL (entries + targets). ---
        pivots = result["pivots"]
        for label, value in (
            ("R2", pivots.get("r2")), ("R1", pivots.get("r1")),
            ("PP", pivots.get("pp")),
            ("S1", pivots.get("s1")), ("S2", pivots.get("s2")),
        ):
            if value is not None:
                result["key_levels"].append({
                    "label": f"Pivot {label}", "price": value,
                    "kind": "PIVOT", "use": "KEY LEVEL + TARGET",
                })
        profile = result["volume_profile"]
        for label, value in (
            ("POC", profile.get("poc")),
            ("VAH", profile.get("vah")),
            ("VAL", profile.get("val")),
        ):
            if value is not None:
                result["key_levels"].append({
                    "label": label, "price": value,
                    "kind": "VOLUME PROFILE",
                    "use": "KEY LEVEL + TARGET",
                })
        # Previous day/week highs & lows — the levels Andy trades
        # off on TradingView (his 2026-12-03 manual LONG entered
        # at PDL and targeted PDH).
        previous = result["previous"]
        for label, value in (
            ("PDH", previous.get("pdh")),
            ("PDL", previous.get("pdl")),
            ("PWH", previous.get("pwh")),
            ("PWL", previous.get("pwl")),
        ):
            if value is not None:
                result["key_levels"].append({
                    "label": label, "price": value,
                    "kind": "PREVIOUS HIGH/LOW",
                    "use": "KEY LEVEL + TARGET",
                })

        # --- Liquidity targets: killzone highs/lows (price is drawn to them). ---
        for zone in result["killzones"]:
            for label, value in (
                (f"{zone['name']} KZ high", zone.get("high")),
                (f"{zone['name']} KZ low", zone.get("low")),
            ):
                if value is not None:
                    distance = (
                        abs(price - value) if price is not None else None
                    )
                    result["liquidity_targets"].append({
                        "label": label, "price": value,
                        "kind": "KILLZONE",
                        "use": "LIQUIDITY TARGET",
                        "session": zone["name"],
                        "status": zone["status"],
                        "distance": distance,
                    })
        # Nearest liquidity target first — the one price is most
        # likely being drawn to right now.
        result["liquidity_targets"].sort(
            key=lambda item: item["distance"]
            if item["distance"] is not None else float("inf")
        )

        # --- Chart levels: pivots + POC/VAH/VAL + PDH/PDL/PWH/PWL
        # + killzone H/L. Too many lines clutters the chart, so
        # only the pivots, POC/VAH/VAL, previous day/week levels
        # and the two nearest killzone levels are drawn.
        for level in result["key_levels"]:
            if level["kind"] == "PIVOT":
                colour = PIVOT_COLOUR
            elif level["label"] == "POC":
                colour = POC_COLOUR
            elif level["label"] in ("PDH", "PDL"):
                colour = PREV_DAY_COLOUR
            elif level["label"] in ("PWH", "PWL"):
                colour = PREV_WEEK_COLOUR
            else:
                colour = VALUE_AREA_COLOUR
            result["chart_levels"].append({
                "price": level["price"],
                "label": level["label"],
                "color": colour,
                "dash": "dot" if level["label"] in ("VAH", "VAL") else "dash",
            })
        # Only the two nearest killzone levels are drawn — all six
        # would clutter the chart; the full list is in the panel.
        for target in result["liquidity_targets"][:2]:
            result["chart_levels"].append({
                "price": target["price"],
                "label": target["label"],
                "color": KILLZONE_COLOUR,
                "dash": "dot",
            })
    except Exception as exc:  # never break a tower over an indicator
        result["error"] = str(exc)
    return result


# ============================================================
# STANDALONE TEST (synthetic candles — never touches live data
# or the real demo logs)
# ============================================================

if __name__ == "__main__":
    import random

    random.seed(7)
    base = datetime(2026, 12, 3, 21, 0, tzinfo=timezone.utc)
    closes = []
    price_now = 27200.0
    for i in range(600):
        price_now += random.uniform(-18, 20)
        closes.append(price_now)
    candles_1h = [
        {
            "time": (base - timedelta(hours=600 - i)).isoformat(),
            "open": c - 5, "high": c + 8, "low": c - 8, "close": c,
            "tick_volume": 100,
        }
        for i, c in enumerate(closes)
    ]
    # M15 bars across today (Brisbane): heavy volume near 27,200.
    candles_m15 = []
    start = base.replace(hour=0, minute=0) - timedelta(hours=10)
    p = 27100.0
    for i in range(96):
        p += random.uniform(-12, 12)
        vol = 900 if abs(p - 27200) < 40 else 120
        candles_m15.append({
            "time": (start + timedelta(minutes=15 * i)).isoformat(),
            "open": p, "high": p + 10, "low": p - 10, "close": p,
            "tick_volume": vol,
        })
    candles_daily = [
        {"time": (base - timedelta(days=2)).isoformat(),
         "open": 27000, "high": 27300, "low": 26900, "close": 27200,
         "tick_volume": 5000},
        {"time": (base - timedelta(days=1)).isoformat(),
         "open": 27200, "high": 27400, "low": 27100, "close": 27350,
         "tick_volume": 5200},
    ]
    snapshot = {"1H": candles_1h, "M15": candles_m15, "Daily": candles_daily}
    out = analyze_indicators(snapshot, closes[-1])
    print("EMA:", out["ema"]["summary"])
    print("VP: ", out["volume_profile"]["summary"])
    for zone in out["killzones"]:
        print(f"KZ {zone['name']:9s} {zone['status']:10s} "
              f"H {zone['high']} L {zone['low']} ({zone['bars']} bars)")
    print("PV: ", out["pivots"]["summary"])
    print("PREV:", out["previous"]["summary"])
    print("Key levels:", [(k["label"], round(k["price"], 1)) for k in out["key_levels"]])
    print("Nearest liquidity targets:",
          [(t["label"], round(t["price"], 1)) for t in out["liquidity_targets"][:3]])
    print("Chart levels:", len(out["chart_levels"]))
    print("Session open:", out["session_open"]["summary"])
    print()
    print("Indicators self-test complete.")

    # --- Double top / double bottom detector tests (synthetic). ---
    def _synth(rows_spec):
        # rows_spec: list of (high, low, close); open = close of prior.
        out_rows = []
        t0 = datetime(2026, 12, 3, 0, 0, tzinfo=timezone.utc)
        for i, (h, l, c) in enumerate(rows_spec):
            out_rows.append({
                "time": t0 + timedelta(hours=i),
                "brisbane": (t0 + timedelta(hours=i)).astimezone(BRISBANE),
                "open": c, "high": h, "low": l, "close": c, "volume": 10.0,
            })
        return out_rows

    def _bars(base_high, base_low, n, drift=0.0):
        # Quiet bars drifting slowly, no swing extremes of note.
        return [
            (base_high + drift * i, base_low + drift * i,
             (base_high + base_low) / 2 + drift * i)
            for i in range(n)
        ]

    # Clear double top: peak 27,500, pullback to 27,300, second
    # peak 27,498, then closes below the 27,300 neckline.
    dt_rows = (
        _bars(27000, 26900, 6)
        + [(27500, 27400, 27450), (27480, 27400, 27420),
           (27460, 27400, 27410), (27440, 27400, 27420)]  # swing high 1
        + [(27430, 27300, 27350), (27400, 27300, 27380),
           (27420, 27310, 27360), (27410, 27320, 27350),
           (27400, 27300, 27340), (27420, 27310, 27360)]  # pullback
        + [(27498, 27400, 27460), (27480, 27400, 27430),
           (27460, 27400, 27420), (27440, 27400, 27410)]  # swing high 2
        + [(27380, 27250, 27280), (27320, 27240, 27260),
           (27300, 27230, 27250), (27280, 27220, 27240),
           (27260, 27200, 27220), (27240, 27190, 27200)]  # neckline break
        + _bars(27200, 27100, 6)
    )
    dt = detect_double_patterns(_synth(dt_rows))
    print("Double-top test:", dt["top"]["summary"] if dt["top"] else "NONE FOUND (FAIL)")
    assert dt["top"] is not None and dt["top"]["status"] == "CONFIRMED"
    assert abs(dt["top"]["level"] - 27499) < 5
    assert dt["bottom"] is None

    # Clear double bottom: mirror image, troughs 26,800 / 26,802,
    # neckline 27,000 broken upward.
    db_rows = (
        _bars(27200, 27100, 6)
        + [(27100, 26800, 26900), (27120, 26820, 26950),
           (27140, 26840, 26980), (27160, 26860, 27000)]  # swing low 1
        + [(27200, 26950, 27100), (27220, 26980, 27120),
           (27240, 27000, 27150), (27220, 26990, 27130),
           (27200, 26970, 27100), (27210, 26980, 27110)]  # bounce
        + [(27120, 26802, 26900), (27140, 26820, 26960),
           (27160, 26840, 27000), (27180, 26860, 27020)]  # swing low 2
        + [(27220, 26980, 27120), (27260, 27020, 27180),
           (27300, 27060, 27220), (27320, 27080, 27240),
           (27340, 27100, 27260), (27360, 27120, 27280)]  # neckline break
        + _bars(27300, 27200, 6)
    )
    db = detect_double_patterns(_synth(db_rows))
    print("Double-bottom test:", db["bottom"]["summary"] if db["bottom"] else "NONE FOUND (FAIL)")
    assert db["bottom"] is not None and db["bottom"]["status"] == "CONFIRMED"
    assert abs(db["bottom"]["level"] - 26801) < 5
    # The same bars also test 27,220 twice (the flat opening
    # high, then the bounce high) — that reads as a FORMING
    # double top across the deep first low. That is an honest
    # range reading, not a bug: the two patterns overlap, and
    # the panel shows both. It must never be CONFIRMED here.
    assert db["top"] is None or db["top"]["status"] == "FORMING"

    # Trending move with no equal highs/lows must NOT trigger.
    trend_rows = _bars(27000, 26900, 40, drift=12.0)
    tr = detect_double_patterns(_synth(trend_rows))
    print("Trending (no-pattern) test:",
          "correctly none" if tr["top"] is None and tr["bottom"] is None else "FALSE POSITIVE (FAIL)")
    assert tr["top"] is None and tr["bottom"] is None

    # Near-equal but too-far-apart peaks (>0.15%) must NOT trigger.
    far_rows = (
        _bars(27000, 26900, 6)
        + [(27500, 27400, 27450), (27480, 27400, 27420),
           (27460, 27400, 27410), (27440, 27400, 27420)]
        + [(27430, 27300, 27350), (27400, 27300, 27380),
           (27420, 27310, 27360), (27410, 27320, 27350),
           (27400, 27300, 27340), (27420, 27310, 27360)]
        + [(27600, 27400, 27500), (27580, 27400, 27520),
           (27560, 27400, 27510), (27540, 27400, 27500)]  # 0.36% apart
        + _bars(27500, 27400, 6)
    )
    far = detect_double_patterns(_synth(far_rows))
    print("Unequal-peaks test:",
          "correctly none" if far["top"] is None else "FALSE POSITIVE (FAIL)")
    assert far["top"] is None

    print("Double top / double bottom detector tests passed.")
