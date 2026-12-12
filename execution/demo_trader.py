# NQ AI Trading System
# Demo Trade Recorder
#
# DEMO / PAPER TRADING ONLY.
#
# When the Final Decision engine approves a trade plan, this module
# records it as a DEMO (paper) trade in data/demo_trades.csv and tracks
# its outcome against later prices: target hit (+R), stop hit (-1R),
# or still open. It NEVER places, modifies or closes a real broker
# order — there is no broker/order code path anywhere in this repo.
#
# The log is the Stage 1 data-collection record: every approved plan
# becomes one row, so Andy can see what the city would have traded
# and compile what needs tweaking for Stage 2.
#
# Sources:
#   "SIMULATED"        — fixed simulated candles (data/market_data.py)
#   "LIVE_OANDA_US100" — live OANDA practice US100 CFD candles
#                         (data/oanda_us100.py, PRIMARY since 2026-12-03)
#   "LIVE_ITICK_NQ1"    — live iTick NQ1! futures candles (data/itick_nq.py)
#   "LIVE_TWELVE_DATA" — live Twelve Data QQQ candles (data/twelve_data.py, fallback)
#   "LIVE_MT5"         — live MT5 candles on Windows (data/mt5_market_data.py)
#
# Outcome checks use the current bid price only. On Windows the
# dashboard passes the live bid; a trade is closed when the bid
# reaches its target or its stop. Candle high/low tracking is a
# Stage 2 improvement.
#
# SESSION TAGGING (Stage 2 data collection only):
# Every demo trade is tagged with the session it opened in —
# Asia / London / New York / Closed — by Brisbane time, so Andy
# can compare how the strategy performs per session. The city
# NEVER filters entries by session: it trades any session where
# a setup shows itself. Asia/London are simply available alongside
# New York (better while Andy is awake in Brisbane), and his
# strategy has historically done best in Asia and London.
#   Asia     09:00–18:00 Brisbane (Globex opens 09:00 Mon)
#   London   18:00–00:30 Brisbane
#   New York 00:30–07:00 Brisbane (US cash session)
#   Closed   07:00–09:00 Brisbane (after NY close; includes the
#            08:00–09:00 daily Globex maintenance break)

import csv
import os
import threading
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

# ============================================================
# LOCATION
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEMO_TRADES_PATH = PROJECT_ROOT / "data" / "demo_trades.csv"

SYMBOL = "NQ1!"
BRISBANE = ZoneInfo("Australia/Brisbane")

DEMO_FIELDS = [
    "trade_id",
    "mode",
    "opened_at_utc",
    "opened_at_brisbane",
    "session",
    "symbol",
    "direction",
    "setup_type",
    "setup_quality",
    "entry",
    "stop",
    "target",
    "risk_reward",
    "position_size",
    "risk_amount",
    "status",
    "closed_at_utc",
    "closed_at_brisbane",
    "close_price",
    "outcome_r",
    "close_reason",
    "source",
]


# ============================================================
# HELPERS
# ============================================================

def _now():
    """Return (utc_iso, brisbane_iso) timestamps for now."""
    utc_now = datetime.now(timezone.utc)
    return (
        utc_now.isoformat(),
        utc_now.astimezone(BRISBANE).isoformat(),
    )


def session_for_time(brisbane_dt):
    """
    Session label for a Brisbane-aware datetime. Tagging only —
    the city never filters entries by session.
    """
    try:
        hour = brisbane_dt.hour + brisbane_dt.minute / 60.0
    except (AttributeError, TypeError):
        return "Unknown"
    if 9.0 <= hour < 18.0:
        return "Asia"
    if hour >= 18.0 or hour < 0.5:
        return "London"
    if 0.5 <= hour < 7.0:
        return "New York"
    return "Closed"  # 07:00-09:00 Brisbane


def _resolve_path(log_path=None):
    """Log file to use: explicit path, else the module default.

    The combined dashboard must NEVER rely on the module-global
    DEMO_TRADES_PATH being pointed at the right file: Streamlit
    runs each visitor session in its own thread in one process,
    so two sessions rendering different towers at the same time
    used to race on that one shared global — a Nasdaq plan got
    written into the gold log (2026-12-03: DEMO-001, source
    LIVE_OANDA_US100, in data/demo_trades_xauusd.csv, then
    instantly closed -1R when the gold price was checked against
    a ~27k stop). Callers pass log_path explicitly; the global
    stays only as the default for single-tower callers (main.py).
    """
    if log_path is None:
        return DEMO_TRADES_PATH
    return Path(log_path)


def _rows_for_symbol(rows, symbol=None):
    """Rows belonging to one instrument, or all rows when unfiltered.

    A row belongs to a tower when its recorded symbol matches
    (e.g. "US100" for Nasdaq, "XAU/USD" for gold). Rows recorded
    under another symbol — e.g. a Nasdaq row that leaked into the
    gold log during the 2026-12-03 race — are ignored by that
    tower's counts, updates and chart, never deleted here.
    """
    if symbol is None:
        return list(rows)
    wanted = str(symbol).strip().upper()
    return [
        row for row in rows
        if str(row.get("symbol") or "").strip().upper() == wanted
    ]


def _read_rows(log_path=None, symbol=None):
    """Read demo-trade rows; return [] if the log is missing."""
    path = _resolve_path(log_path)
    if not path.exists():
        return []
    with path.open(
        "r", encoding="utf-8", newline=""
    ) as handle:
        rows = list(csv.DictReader(handle))
    return _rows_for_symbol(rows, symbol)


def read_demo_rows(log_path=None, symbol=None):
    """Public read-only access to demo rows for one tower.

    The blend state machine reads history for its daily cap,
    cooldown and no-flip/recycled-target guards.  This never writes.
    """
    return _read_rows(log_path=log_path, symbol=symbol)


def _read_all_rows(log_path=None):
    """Read every row in a log, unfiltered (for rewriting)."""
    path = _resolve_path(log_path)
    if not path.exists():
        return []
    with path.open(
        "r", encoding="utf-8", newline=""
    ) as handle:
        return list(csv.DictReader(handle))


# Process-wide re-entrant write lock (2026-12-03 fix): Streamlit
# runs each visitor session in its own thread, and two sessions
# writing the same log at once interleaved truncate/write and lost
# rows (repro: 8 concurrent writers kept 1 of 8 rows). Every
# read-modify-write in this module holds this lock across the read
# AND the write, so a second session can never read a half-written
# file or overwrite a row it never saw.
_WRITE_LOCK = threading.RLock()


def _write_rows(rows, log_path=None):
    """Rewrite the whole log (creates data/ and the header)."""
    with _WRITE_LOCK:
        _write_rows_locked(rows, log_path)


def _write_rows_locked(rows, log_path=None):
    """_write_rows body; runs under _WRITE_LOCK (re-entrant)."""
    path = _resolve_path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=DEMO_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {field: row.get(field, "") for field in DEMO_FIELDS}
            )
    # PERSISTENT LOG (2026-12-03): the Streamlit deployment's
    # local disk is wiped on sleep/redeploy, which lost DEMO-001.
    # The dashboard registers a hook (execution/github_log) that
    # pushes the file back to the repo after every local write.
    # The hook runs SYNCHRONOUSLY and returns (ok, detail); the
    # result is stored per file so the dashboard can show it and
    # retry a failed push on the next render. A failed hook must
    # never break recording — but it must never be silent either
    # (the 23:01 Nasdaq SHORT was lost exactly that way: the old
    # daemon-thread hook failed unnoticed and nothing retried it).
    _hook = _PERSIST_HOOK
    if _hook is not None:
        try:
            result = _hook(path)
        except Exception as exc:
            result = (False, f"persist hook raised: {exc}")
        _LAST_PERSIST[str(path)] = _persist_result(result)


def _persist_result(result):
    """Normalise a hook return to {"ok", "detail", "at"}."""
    utc_now, _ = _now()
    if isinstance(result, tuple) and len(result) == 2:
        ok, detail = bool(result[0]), str(result[1])
    elif result is None:
        # Old-style hook: fired and forgot. Treat as unverified,
        # never as confirmed — success must be proven, not assumed.
        ok, detail = None, "push started in background (unverified)"
    else:
        ok, detail = bool(result), str(result)
    return {"ok": ok, "detail": detail, "at": utc_now}


# --- Persistent-log hook (see execution/github_log.py) --------
# Set by the dashboard (app.py) only. main.py / local runs leave
# it unset and behave exactly as before: local file only.
_PERSIST_HOOK = None

# Last persist-hook result per log file: {"ok": True/False/None,
# "detail": str, "at": utc iso}. The dashboard reads this to show
# whether the last write actually reached GitHub, and retries a
# failed push on the next render.
_LAST_PERSIST = {}


def last_persist_status(log_path=None):
    """Last persist result for a log file ({} when never written)."""
    return dict(_LAST_PERSIST.get(str(_resolve_path(log_path)), {}))


def retry_persist(log_path=None):
    """Re-run the persist hook synchronously for the current local
    file (used by the dashboard when the last push failed).

    Returns (ok, detail); (False, reason) when no hook is set or
    the local file does not exist. Never raises.
    """
    path = _resolve_path(log_path)
    if _PERSIST_HOOK is None:
        return False, "no persist hook registered"
    if not path.exists():
        return False, "local log file does not exist"
    try:
        result = _PERSIST_HOOK(path)
    except Exception as exc:
        result = (False, f"persist hook raised: {exc}")
    _LAST_PERSIST[str(path)] = _persist_result(result)
    status = _LAST_PERSIST[str(path)]
    return bool(status["ok"]), status["detail"]


def set_persist_hook(fn):
    """Register a callable run after every local log write.

    fn receives the log Path. It must never raise; _write_rows
    already guards the call, but the hook itself should also be
    defensive (the app's hook pushes to GitHub in a daemon
    thread so a slow network never stalls a page render).
    """
    global _PERSIST_HOOK
    _PERSIST_HOOK = fn


def _float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# ============================================================
# RECORD A DEMO TRADE
# ============================================================

def record_demo_trade(trade_plan, source="SIMULATED", symbol=None,
                      log_path=None, max_trades_per_day=None):
    """
    Record one approved trade plan as a DEMO (paper) trade.

    trade_plan is the dict returned by evaluate_final_decision()
    under "trade_plan" (or the equivalent dict built by main.py):
    direction, setup_type, setup_quality, entry, stop, target,
    risk_reward, risk_amount, position_size. `symbol` overrides the
    default NQ1! (e.g. the feed's own symbol when MT5 is the source).

    `log_path` is the exact log file to write (the combined
    dashboard passes its tower's own file — never rely on the
    shared module global, which races across Streamlit sessions).
    The open-trade and same-plan guards only consider rows of
    this symbol, so a stray row from another instrument can
    never block this tower. Rows of other symbols already in
    the file are preserved untouched on rewrite.

    Returns (trade_id, "recorded") on success, or
    (None, reason) when nothing was recorded — e.g. a demo trade
    is already open (the city trades one plan at a time), or the
    plan is missing entry/stop/target.

    Never raises for a bad plan; it just refuses to record.
    """
    if not isinstance(trade_plan, dict):
        return None, "no trade plan supplied"

    direction = str(trade_plan.get("direction") or "").upper()
    entry = _float(trade_plan.get("entry"))
    stop = _float(trade_plan.get("stop"))
    target = _float(trade_plan.get("target"))

    if direction not in ("LONG", "SHORT"):
        return None, "trade plan has no LONG/SHORT direction"
    if entry is None or stop is None or target is None:
        return None, "trade plan is missing entry/stop/target"
    if entry == stop:
        return None, "entry equals stop (zero risk distance)"

    # Hold the write lock across read + append + write: two
    # sessions approving at once must not read the same empty log
    # and overwrite each other's row (see _WRITE_LOCK).
    with _WRITE_LOCK:
        return _record_demo_trade_locked(
            trade_plan, source, symbol, log_path,
            direction, entry, stop, target,
            max_trades_per_day=max_trades_per_day,
        )


def _record_demo_trade_locked(trade_plan, source, symbol, log_path,
                              direction, entry, stop, target,
                              max_trades_per_day=None):
    """record_demo_trade body; runs under _WRITE_LOCK."""
    all_rows = _read_all_rows(log_path)
    rows = _rows_for_symbol(all_rows, symbol)

    for row in rows:
        if row.get("status") == "OPEN":
            return (
                None,
                f"demo trade {row.get('trade_id')} already open",
            )

    # Blend daily cap (opt-in via max_trades_per_day; legacy calls
    # pass None and are unchanged).  Trading day = 08:00-00:30
    # Brisbane, counted on opened trades for this tower.
    if max_trades_per_day is not None:
        now_brisbane = datetime.now(timezone.utc).astimezone(BRISBANE)
        day_start = datetime.combine(now_brisbane.date(), dtime(8, 0), tzinfo=BRISBANE)
        if now_brisbane < day_start and now_brisbane.time() < dtime(0, 30):
            day_start -= timedelta(days=1)
        day_end = day_start + timedelta(hours=16, minutes=30)
        opened_today = 0
        for row in rows:
            try:
                opened = datetime.fromisoformat(str(row.get("opened_at_utc") or ""))
            except ValueError:
                continue
            if opened.tzinfo is None:
                opened = opened.replace(tzinfo=timezone.utc)
            if day_start <= opened.astimezone(BRISBANE) < day_end:
                opened_today += 1
        if opened_today >= int(max_trades_per_day):
            return (
                None,
                f"daily cap reached ({opened_today}/{int(max_trades_per_day)} opened today)",
            )

    # Refresh guard: the dashboard re-runs the whole script on
    # every refresh, so the same approved plan would otherwise
    # be recorded again and again. Skip it when the most recent
    # trade has the identical plan and was opened < 60 min ago.
    if rows:
        last = rows[-1]
        try:
            opened = datetime.fromisoformat(
                str(last.get("opened_at_utc") or "")
            )
            same_plan = (
                str(last.get("direction") or "").upper() == direction
                and _float(last.get("entry")) == entry
                and _float(last.get("stop")) == stop
                and _float(last.get("target")) == target
            )
            if same_plan and opened.tzinfo is not None:
                age = (
                    datetime.now(timezone.utc) - opened
                ).total_seconds()
                if age < 3600:
                    return (
                        None,
                        f"same plan already recorded as "
                        f"{last.get('trade_id')} "
                        f"({int(age // 60)} min ago)",
                    )
        except ValueError:
            pass

    utc_now, brisbane_now = _now()
    trade_id = f"DEMO-{len(rows) + 1:03d}"

    all_rows.append(
        {
            "trade_id": trade_id,
            "mode": "DEMO",
            "opened_at_utc": utc_now,
            "opened_at_brisbane": brisbane_now,
            "session": session_for_time(
                datetime.now(timezone.utc).astimezone(BRISBANE)
            ),
            "symbol": symbol or SYMBOL,
            "direction": direction,
            "setup_type": str(trade_plan.get("setup_type") or ""),
            "setup_quality": str(
                trade_plan.get("setup_quality") or ""
            ),
            "entry": entry,
            "stop": stop,
            "target": target,
            "risk_reward": trade_plan.get("risk_reward", ""),
            "position_size": trade_plan.get("position_size", ""),
            "risk_amount": trade_plan.get("risk_amount", ""),
            "status": "OPEN",
            "closed_at_utc": "",
            "closed_at_brisbane": "",
            "close_price": "",
            "outcome_r": "",
            "close_reason": "",
            "source": source,
        }
    )

    _write_rows(all_rows, log_path)
    persist = _LAST_PERSIST.get(str(_resolve_path(log_path)), {})
    if persist.get("ok") is True:
        return trade_id, "recorded; GitHub push verified"
    if persist.get("ok") is False:
        return (
            trade_id,
            "recorded locally; GitHub push FAILED "
            f"({persist.get('detail', 'unknown')}) — will retry",
        )
    return trade_id, "recorded"


# ============================================================
# UPDATE OPEN DEMO TRADES
# ============================================================

def update_demo_trades(current_price, timestamp=None, log_path=None,
                       symbol=None):
    """
    Check every OPEN demo trade against the current bid price.

    LONG:  price >= target -> WIN (+risk_reward R)
           price <= stop   -> LOSS (-1R)
    SHORT: price <= target -> WIN (+risk_reward R)
           price >= stop   -> LOSS (-1R)

    `log_path` is the exact log file (see record_demo_trade).
    `symbol` limits updates to this tower's own trades. Price-scale
    guard: a trade is never closed when the price is more than
    2x away from its entry — that means the price belongs to a
    different instrument (2026-12-03: a ~27k Nasdaq trade sitting
    in the gold log was instantly closed -1R by a $3,731 gold bid,
    7.3x away; a real price for the same instrument never moves
    2x from a same-day entry). Rows of other symbols are left
    untouched.

    Returns a list of the trades closed by this update
    (each as a dict), or [] when nothing closed.
    """
    price = _float(current_price)
    if price is None:
        return []

    if timestamp is None:
        utc_now, brisbane_now = _now()
    else:
        utc_now = str(timestamp)
        brisbane_now = utc_now

    with _WRITE_LOCK:
        return _update_demo_trades_locked(
            price, utc_now, brisbane_now, log_path, symbol
        )


def _update_demo_trades_locked(price, utc_now, brisbane_now,
                               log_path, symbol):
    """update_demo_trades body; runs under _WRITE_LOCK."""
    rows = _read_all_rows(log_path)
    closed = []
    changed = False

    for row in rows:
        if row.get("status") != "OPEN":
            continue
        if symbol is not None and (
            str(row.get("symbol") or "").strip().upper()
            != str(symbol).strip().upper()
        ):
            continue

        direction = str(row.get("direction") or "").upper()
        entry = _float(row.get("entry"))
        stop = _float(row.get("stop"))
        target = _float(row.get("target"))
        risk_reward = _float(row.get("risk_reward")) or 3.0

        if entry is None or stop is None or target is None:
            continue

        # Price-scale guard: never close a trade against a price
        # from another instrument's scale (see docstring above).
        if entry > 0 and (price < entry / 2.0 or price > entry * 2.0):
            continue

        outcome = None
        if direction == "LONG":
            if price >= target:
                outcome = ("CLOSED_WIN", risk_reward, "TARGET_HIT")
            elif price <= stop:
                outcome = ("CLOSED_LOSS", -1.0, "STOP_HIT")
        elif direction == "SHORT":
            if price <= target:
                outcome = ("CLOSED_WIN", risk_reward, "TARGET_HIT")
            elif price >= stop:
                outcome = ("CLOSED_LOSS", -1.0, "STOP_HIT")

        if outcome is None:
            continue

        status, outcome_r, reason = outcome
        row["status"] = status
        row["closed_at_utc"] = utc_now
        row["closed_at_brisbane"] = brisbane_now
        row["close_price"] = price
        row["outcome_r"] = outcome_r
        row["close_reason"] = reason
        closed.append(dict(row))
        changed = True

    if changed:
        _write_rows(rows, log_path)

    return closed


# ============================================================
# SUMMARY (FOR THE DASHBOARD)
# ============================================================

def demo_summary(current_price=None, log_path=None, symbol=None):
    """
    Summary of the demo-trade log, for display.

    `log_path` is the exact log file and `symbol` limits the
    summary to this tower's own trades — a stray row from another
    instrument (e.g. the 2026-12-03 Nasdaq row in the gold log)
    is not counted, not listed and not drawn on the chart.

    Returns a dict with counts, win rate and average R over
    closed trades, total R, and the open trades (with their
    current unrealised R when a price is supplied).
    """
    rows = _read_rows(log_path=log_path, symbol=symbol)
    price = _float(current_price)

    closed = [r for r in rows if r.get("status") in (
        "CLOSED_WIN", "CLOSED_LOSS",
    )]
    wins = [r for r in closed if r.get("status") == "CLOSED_WIN"]
    losses = [r for r in closed if r.get("status") == "CLOSED_LOSS"]
    open_trades = [r for r in rows if r.get("status") == "OPEN"]

    outcome_rs = [
        _float(r.get("outcome_r"))
        for r in closed
    ]
    outcome_rs = [r for r in outcome_rs if r is not None]

    open_rows = []
    for row in open_trades:
        item = dict(row)
        entry = _float(row.get("entry"))
        stop = _float(row.get("stop"))
        direction = str(row.get("direction") or "").upper()
        item["current_r"] = None
        if price is not None and entry is not None and stop is not None:
            risk_distance = abs(entry - stop)
            if risk_distance > 0:
                if direction == "LONG":
                    item["current_r"] = round(
                        (price - entry) / risk_distance, 2
                    )
                elif direction == "SHORT":
                    item["current_r"] = round(
                        (entry - price) / risk_distance, 2
                    )
        open_rows.append(item)

    return {
        "total": len(rows),
        "open": len(open_trades),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": (
            round(len(wins) / len(closed) * 100, 1)
            if closed else None
        ),
        "avg_r": (
            round(sum(outcome_rs) / len(outcome_rs), 2)
            if outcome_rs else None
        ),
        "total_r": (
            round(sum(outcome_rs), 2) if outcome_rs else 0.0
        ),
        "by_session": _session_breakdown(rows),
        "open_trades": open_rows,
        "recent_trades": list(reversed(rows))[:10],
    }


def _session_breakdown(rows):
    """Per-session totals for Stage 2 analysis (tagging only)."""
    breakdown = {}
    for row in rows:
        session = row.get("session") or "Unknown"
        entry = breakdown.setdefault(
            session, {"total": 0, "wins": 0, "losses": 0, "total_r": 0.0}
        )
        entry["total"] += 1
        outcome_r = _float(row.get("outcome_r"))
        if row.get("status") == "CLOSED_WIN":
            entry["wins"] += 1
        elif row.get("status") == "CLOSED_LOSS":
            entry["losses"] += 1
        if outcome_r is not None:
            entry["total_r"] = round(entry["total_r"] + outcome_r, 2)
    for entry in breakdown.values():
        closed = entry["wins"] + entry["losses"]
        entry["win_rate"] = (
            round(entry["wins"] / closed * 100, 1) if closed else None
        )
        entry["avg_r"] = (
            round(entry["total_r"] / closed, 2) if closed else None
        )
    return breakdown


# ============================================================
# STANDALONE TEST
# ============================================================

if __name__ == "__main__":
    # Demo the recorder against the fixed simulated scenario
    # without touching the real log: point it at a temp file.
    import tempfile

    DEMO_TRADES_PATH = Path(tempfile.gettempdir()) / "demo_trades_test.csv"
    if DEMO_TRADES_PATH.exists():
        DEMO_TRADES_PATH.unlink()

    plan = {
        "direction": "LONG",
        "setup_type": "LIQUIDITY_SWEEP",
        "setup_quality": "HIGH",
        "entry": 24810,
        "stop": 24760,
        "target": 24960,
        "risk_reward": 3,
        "position_size": 1.0,
        "risk_amount": 1000.0,
    }

    print("record:", record_demo_trade(plan, source="SIMULATED"))
    print("record again (dedupe):",
          record_demo_trade(plan, source="SIMULATED"))
    print("update @24850 (still open):",
          update_demo_trades(24850))
    print("update @24960 (target hit):",
          update_demo_trades(24960))
    print("summary:", demo_summary(current_price=24960))
    print("sessions:", [session_for_time(
        datetime(2026, 12, 3, h, 0, tzinfo=BRISBANE))
        for h in (10, 20, 2, 8)])
    print()
    print("DEMO recorder self-test complete.")
    print("Log was written to a temp file, not data/demo_trades.csv.")
