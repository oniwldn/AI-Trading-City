"""Live visual chart mapping payload (Andy 26 Dec 2026).

Display only: M15 candles, key levels as formed, FVG boxes,
EMA trend lines. Derived from the same OANDA snapshot the
engine reads; never gates or trades.
"""
from datetime import datetime, time as dtime, timedelta, timezone
from zoneinfo import ZoneInfo

BRISBANE = ZoneInfo("Australia/Brisbane")

SESSIONS = [
    ("NYAM", dtime(0, 30), dtime(3, 30)),
    ("NYPM", dtime(3, 30), dtime(7, 0)),
    ("ASIA", dtime(9, 0), dtime(18, 0)),
    ("LONDON", dtime(18, 0), dtime(23, 59, 59)),
]


def _ts(c):
    raw = c.get("raw_timestamp")
    if isinstance(raw, (int, float)):
        return int(raw)
    for k in ("utc_time", "time", "timestamp"):
        v = c.get(k)
        if isinstance(v, str):
            try:
                return int(datetime.fromisoformat(
                    v.replace("Z", "+00:00")).timestamp())
            except ValueError:
                pass
    return None


def _ema(closes, period):
    if not closes:
        return []
    k = 2.0 / (period + 1)
    out, val = [], closes[0]
    for c in closes:
        val = c * k + val * (1 - k)
        out.append(round(val, 2))
    return out


def _prior_session_pd_levels(m15, ref_ts):
    """PDH/PDL from prior 08:00-08:00 Brisbane session (engine source).

    Daily[-2] lags one session at the 08:00 rollover (29 Dec 2026
    guardian: chart labelled Monday levels while engine had rolled).
    """
    if ref_ts is None:
        return None
    local = datetime.fromtimestamp(ref_ts, timezone.utc).astimezone(BRISBANE)
    start = local.replace(hour=8, minute=0, second=0, microsecond=0)
    if local < start:
        start -= timedelta(days=1)
    lo = int((start - timedelta(days=1)).timestamp())
    hi = int(start.timestamp())
    prior = [c for c in m15
             if (ts := _ts(c)) is not None and lo <= ts < hi]
    if len(prior) < 40:
        return None
    pdh = max(c["high"] for c in prior)
    pdl = min(c["low"] for c in prior)
    return {"pdh": pdh, "pdl": pdl, "pd_eq": (pdh + pdl) / 2}


def build_chart_map(snapshot, now=None, candle_cap=96, pd_levels=None):
    snap = snapshot or {}
    m15 = [c for c in (snap.get("M15") or [])
           if all(isinstance(c.get(k), (int, float))
                  for k in ("open", "high", "low", "close"))]
    candles = []
    for c in m15[-candle_cap:]:
        ts = _ts(c)
        if ts is None:
            continue
        candles.append({
            "t": ts,
            "o": round(c["open"], 2), "h": round(c["high"], 2),
            "l": round(c["low"], 2), "c": round(c["close"], 2),
        })
    if not candles:
        return None
    closes = [c["c"] for c in candles]
    # Key levels: engine PD levels, else prior 08:00-08:00 M15
    # session; Daily[-2] only as last-resort fallback.
    levels = []
    pd = None
    if pd_levels and all(isinstance(pd_levels.get(k), (int, float))
                         for k in ("pdh", "pdl")):
        pd = {"pdh": pd_levels["pdh"], "pdl": pd_levels["pdl"],
              "pd_eq": pd_levels.get("pd_eq")
              or (pd_levels["pdh"] + pd_levels["pdl"]) / 2}
    if pd is None:
        ref = int(now.timestamp()) if isinstance(now, datetime) else candles[-1]["t"]
        pd = _prior_session_pd_levels(m15, ref)
    if pd is None:
        daily = [c for c in (snap.get("Daily") or [])
                 if isinstance(c.get("high"), (int, float))
                 and isinstance(c.get("low"), (int, float))]
        if len(daily) >= 2:
            d = daily[-2]
            pd = {"pdh": d["high"], "pdl": d["low"],
                  "pd_eq": (d["high"] + d["low"]) / 2}
    if pd is not None:
        levels += [
            {"label": "PDH", "price": round(pd["pdh"], 2), "kind": "pd"},
            {"label": "PD EQ", "price": round(pd["pd_eq"], 2), "kind": "eq"},
            {"label": "PDL", "price": round(pd["pdl"], 2), "kind": "pd"},
        ]
    # Session highs/lows as formed (most recent occurrence each)
    by_session = {}
    for c in candles:
        local = datetime.fromtimestamp(c["t"], timezone.utc).astimezone(BRISBANE)
        for name, start, end in SESSIONS:
            if start <= local.time() <= end:
                key = (name, local.date().isoformat())
                cur = by_session.setdefault(key, {"hi": c, "lo": c})
                if c["h"] > cur["hi"]["h"]:
                    cur["hi"] = c
                if c["l"] < cur["lo"]["l"]:
                    cur["lo"] = c
    latest = {}
    for (name, day), v in sorted(by_session.items()):
        latest[name] = (day, v)
    for name in ("NYAM", "NYPM", "ASIA", "LONDON"):
        if name in latest:
            day, v = latest[name]
            levels.append({"label": f"{name} HIGH", "price": v["hi"]["h"],
                           "kind": "session", "formed_t": v["hi"]["t"]})
            levels.append({"label": f"{name} LOW", "price": v["lo"]["l"],
                           "kind": "session", "formed_t": v["lo"]["t"]})
    # Round 500s near price
    price = closes[-1]
    base = round(price / 500) * 500
    for p in (base - 500, base, base + 500):
        levels.append({"label": f"ROUND {p:,}", "price": float(p), "kind": "round"})
    # FVG boxes: 3-candle gaps, unfilled since formation
    fvgs = []
    for i in range(2, len(candles)):
        a, b = candles[i - 2], candles[i]
        box = None
        if b["l"] > a["h"]:
            box = {"direction": "bullish", "bottom": a["h"], "top": b["l"]}
        elif b["h"] < a["l"]:
            box = {"direction": "bearish", "bottom": b["h"], "top": a["l"]}
        if not box or box["top"] - box["bottom"] < 5:
            continue
        filled = any(
            (box["direction"] == "bullish" and c["l"] <= box["bottom"]) or
            (box["direction"] == "bearish" and c["h"] >= box["top"])
            for c in candles[i + 1:])
        if not filled:
            fvgs.append({**box, "t": candles[i - 1]["t"],
                         "size": round(box["top"] - box["bottom"], 2)})
    return {
        "timeframe": "M15",
        "candles": candles,
        "ema12": _ema(closes, 12),
        "ema25": _ema(closes, 25),
        "levels": levels,
        "fvgs": fvgs[-10:],
        "note": "tick-driven eval 5s; dashboard publish <=30s",
    }
