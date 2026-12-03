# AI Trading City — Andy-directed pending orders ("tell the city
# when to trade")
#
# DEMO / PAPER TRADING ONLY. Nothing here places, modifies or
# closes a real broker order — there is no broker/order code path
# anywhere in this repo. A pending order is Andy telling the city
# a trade he wants taken at a key level (e.g. SHORT at 27,280,
# stop 27,330, target 26,987); the city watches the live price
# and, the moment it touches the level, records the paper trade
# in the tower's demo log through the existing record_demo_trade()
# path — exactly as if the engine had approved it. That is the
# pre-timing fix Andy asked for on 2026-12-04: sit ready at the
# level instead of reacting after the move (or jumping in early
# on the wrong side of it).
#
# STORAGE: data/pending_orders.json in the repo — the same
# GitHub-backed persistence as the demo logs (the repo is the
# source of truth; the app syncs it down on startup and pushes
# it back after every change, with retries and read-back
# verification). Orders are never deleted: FILLED and CANCELLED
# stay in the file as history.
#
# FILL RULES (checked on every app render per tower, and on
# main.py runs): a SHORT fills when the live bid trades up to
# its entry level (price >= entry); a LONG fills when the bid
# trades down to it (price <= entry). An order created when
# price is already at or beyond its level fills immediately.
# One open demo trade per tower at a time (record_demo_trade
# refuses when a trade is already open), so a pending order
# stays PENDING and retries on the next render if the tower is
# busy. A filled order never fills twice: the fill is reconciled
# against the demo log by order id before recording.
#
# This module is stdlib only and never raises for bad input —
# bad orders are refused with a reason, never recorded.

import csv
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BRISBANE = ZoneInfo("Australia/Brisbane")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PENDING_ORDERS_PATH = PROJECT_ROOT / "data" / "pending_orders.json"
PENDING_ORDERS_REMOTE = "data/pending_orders.json"

# Risk convention for Andy-directed fills, same as the city's
# own demo trades: $1,000 risk (1% of the $100,000 simulated
# account). Position size = 1000 / risk distance, as in the
# demo log (e.g. 97 pts risk -> 10.31).
RISK_AMOUNT = 1000.0

_ORDER_LOCK = threading.RLock()

# Persist hook (see execution/github_log.py): set by the app
# only. Local runs leave it unset and behave exactly as before:
# local file only.
_PERSIST_HOOK = None

# Last persist-hook result for the orders file: {"ok", "detail",
# "at"}. The app reads this to show whether the last change
# actually reached GitHub.
_LAST_PERSIST = {}

_STATUS_RANK = {"PENDING": 0, "FILLED": 1, "CANCELLED": 1}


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


def _resolve_path(orders_path=None):
    if orders_path is None:
        return PENDING_ORDERS_PATH
    return Path(orders_path)


def _float(value):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if result != result or result in (float("inf"), float("-inf")):
        return None
    return result


def _orders_of(data):
    """Order list from a parsed pending-orders payload."""
    if not isinstance(data, dict):
        return []
    orders = data.get("orders")
    return list(orders) if isinstance(orders, list) else []


# ============================================================
# LOAD / SAVE
# ============================================================

def load_orders(orders_path=None):
    """All pending orders; [] when the file is missing/corrupt.

    Never raises — a corrupt file must never break a render.
    """
    path = _resolve_path(orders_path)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    return [
        order for order in _orders_of(data)
        if isinstance(order, dict) and str(order.get("id") or "").strip()
    ]


def _save_orders_locked(orders, orders_path=None):
    """Write the orders file; runs under _ORDER_LOCK."""
    path = _resolve_path(orders_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"orders": list(orders)}
    path.write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8"
    )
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
        ok, detail = None, "push started in background (unverified)"
    else:
        ok, detail = bool(result), str(result)
    return {"ok": ok, "detail": detail, "at": utc_now}


def set_pending_orders_persist_hook(fn):
    """Register a callable run after every orders-file write.

    fn receives the orders Path. It must never raise; the save
    already guards the call. Mirrors demo_trader.set_persist_hook.
    """
    global _PERSIST_HOOK
    _PERSIST_HOOK = fn


def last_persist_status_orders(orders_path=None):
    """Last persist result for the orders file ({} if never written)."""
    return dict(_LAST_PERSIST.get(str(_resolve_path(orders_path)), {}))


def retry_persist_orders(orders_path=None):
    """Re-run the persist hook for the current orders file.

    Returns (ok, detail); (False, reason) when no hook is set or
    the file does not exist. Never raises.
    """
    path = _resolve_path(orders_path)
    if _PERSIST_HOOK is None:
        return False, "no persist hook registered"
    if not path.exists():
        return False, "orders file does not exist"
    try:
        result = _PERSIST_HOOK(path)
    except Exception as exc:
        result = (False, f"persist hook raised: {exc}")
    _LAST_PERSIST[str(path)] = _persist_result(result)
    status = _LAST_PERSIST[str(path)]
    return bool(status["ok"]), status["detail"]


def orders_for_symbol(orders, symbol):
    """Orders belonging to one tower's instrument.

    symbol=None returns every order. "US100" and "NQ1!" match
    each other (same Nasdaq instrument under two names).
    """
    if symbol is None:
        return list(orders)
    return [
        order for order in orders
        if _symbols_match(order.get("symbol"), symbol)
    ]


# ============================================================
# VALIDATION
# ============================================================

def validate_order(direction, entry, stop, target):
    """Validate a pending order's numbers.

    Returns (True, "") or (False, reason). The stop must sit on
    the correct side of the entry for the direction, and the
    target on the opposite side — a SHORT needs stop > entry >
    target, a LONG needs stop < entry < target. All numbers must
    be positive. Bad input is refused, never recorded.
    """
    direction = str(direction or "").upper()
    entry = _float(entry)
    stop = _float(stop)
    target = _float(target)
    if direction not in ("LONG", "SHORT"):
        return False, "direction must be LONG or SHORT"
    if entry is None or stop is None or target is None:
        return False, "entry, stop and target must all be numbers"
    if entry <= 0 or stop <= 0 or target <= 0:
        return False, "entry, stop and target must all be positive"
    if entry == stop:
        return False, "entry equals stop (zero risk distance)"
    if direction == "SHORT":
        if not stop > entry > target:
            return (
                False,
                "for a SHORT the stop must be above the entry "
                "and the target below it",
            )
    else:
        if not stop < entry < target:
            return (
                False,
                "for a LONG the stop must be below the entry "
                "and the target above it",
            )
    return True, ""


# ============================================================
# ADD / CANCEL
# ============================================================

def _next_order_id(orders):
    """Next sequential id (PO-001, PO-002, ...)."""
    highest = 0
    for order in orders:
        order_id = str(order.get("id") or "")
        if order_id.startswith("PO-"):
            try:
                highest = max(highest, int(order_id[3:]))
            except ValueError:
                continue
    return f"PO-{highest + 1:03d}"


def add_pending_order(tower, symbol, direction, entry, stop, target,
                      called_by="Andy", note="", orders_path=None):
    """Add a pending order. Returns (order, "") or (None, reason).

    Never raises for bad input; it just refuses to record.
    """
    ok, reason = validate_order(direction, entry, stop, target)
    if not ok:
        return None, reason
    utc_now, brisbane_now = _now()
    with _ORDER_LOCK:
        orders = load_orders(orders_path)
        order = {
            "id": _next_order_id(orders),
            "tower": str(tower or ""),
            "symbol": str(symbol or "").strip().upper(),
            "direction": str(direction).upper(),
            "entry": float(entry),
            "stop": float(stop),
            "target": float(target),
            "called_by": str(called_by or ""),
            "note": str(note or ""),
            "created_at_utc": utc_now,
            "created_at_brisbane": brisbane_now,
            "updated_at_utc": utc_now,
            "status": "PENDING",
            "filled_at_utc": "",
            "filled_at_brisbane": "",
            "fill_price": "",
            "trade_id": "",
            "cancelled_at_utc": "",
        }
        orders.append(order)
        _save_orders_locked(orders, orders_path)
        return dict(order), ""


def cancel_pending_order(order_id, orders_path=None):
    """Cancel a PENDING order. Returns (True, "") or (False, reason).

    Only PENDING orders can be cancelled; FILLED orders stay as
    history. Cancelling never deletes the order.
    """
    with _ORDER_LOCK:
        orders = load_orders(orders_path)
        for order in orders:
            if str(order.get("id")) == str(order_id):
                if order.get("status") != "PENDING":
                    return (
                        False,
                        f"order {order_id} is "
                        f"{order.get('status')}, not PENDING",
                    )
                utc_now, _ = _now()
                order["status"] = "CANCELLED"
                order["cancelled_at_utc"] = utc_now
                order["updated_at_utc"] = utc_now
                _save_orders_locked(orders, orders_path)
                return True, ""
        return False, f"order {order_id} not found"


# ============================================================
# FILL CHECK
# ============================================================

def _format_rr(entry, stop, target):
    """Risk:reward as the demo log writes it ("1:3", "1:2.54")."""
    risk = abs(float(entry) - float(stop))
    reward = abs(float(target) - float(entry))
    if risk <= 0:
        return ""
    ratio = reward / risk
    text = f"{ratio:.2f}".rstrip("0").rstrip(".")
    return f"1:{text}"


def _position_size(entry, stop):
    """$1,000 risk / risk distance, as in the demo log."""
    risk = abs(float(entry) - float(stop))
    if risk <= 0:
        return ""
    return round(RISK_AMOUNT / risk, 2)


def _symbols_match(order_symbol, symbol):
    """True when an order belongs to a tower's instrument.

    "US100" and "NQ1!" are the same Nasdaq instrument under two
    names (the demo log uses US100, the engine default is NQ1!).
    symbol=None matches any instrument (local main.py runs).
    """
    if symbol is None:
        return True
    wanted = str(symbol).strip().upper()
    got = str(order_symbol or "").strip().upper()
    if got == wanted:
        return True
    return {got, wanted} == {"US100", "NQ1!"}


def _find_fill_in_log(order, log_path):
    """Trade id already recorded for this order, or None.

    Reconciliation: the demo log row for a pending-order fill
    carries the order id in its source, so a fill recorded by
    another process/session is found here instead of being
    recorded a second time.
    """
    if log_path is None:
        return None
    path = Path(log_path)
    if not path.exists():
        return None
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
    except Exception:
        return None
    marker = f"PENDING_ORDER_{order.get('id')}"
    for row in rows:
        if marker in str(row.get("source") or ""):
            return str(row.get("trade_id") or "") or None
    return None


def check_pending_orders(price, symbol=None, log_path=None,
                         demo_source="LIVE", orders_path=None):
    """Check PENDING orders against the live price; fill any whose
    level has been touched.

    SHORT fills when price >= entry (price traded up to the
    level); LONG fills when price <= entry (price traded down
    to it). A fill records a demo trade through the existing
    record_demo_trade() path — setup_type ANDY_CALL, source
    PENDING_ORDER_<id>_<demo source> — and marks the order
    FILLED with the fill time/price and the demo trade id.
    When the tower already has an open demo trade, the fill is
    refused by record_demo_trade and the order stays PENDING to
    retry on the next render. Returns a list of
    {"order", "trade_id", "status", "reason"} for every order
    that was triggered (filled, already-recorded, or refused).
    Never raises.
    """
    try:
        price = float(price)
    except (TypeError, ValueError):
        return []
    if price <= 0:
        return []

    try:
        from execution.demo_trader import record_demo_trade
    except Exception:
        return []

    filled = []
    with _ORDER_LOCK:
        orders = load_orders(orders_path)
        changed = False
        for order in orders:
            if order.get("status") != "PENDING":
                continue
            if not _symbols_match(order.get("symbol"), symbol):
                continue
            direction = str(order.get("direction") or "").upper()
            entry = _float(order.get("entry"))
            stop = _float(order.get("stop"))
            target = _float(order.get("target"))
            if direction not in ("LONG", "SHORT"):
                continue
            if entry is None or stop is None or target is None:
                continue
            triggered = (
                (direction == "SHORT" and price >= entry)
                or (direction == "LONG" and price <= entry)
            )
            if not triggered:
                continue

            # Idempotency: another process/session may already
            # have recorded this fill — reconcile, never double.
            existing = _find_fill_in_log(order, log_path)
            utc_now, brisbane_now = _now()
            if existing:
                order["status"] = "FILLED"
                order["trade_id"] = existing
                order["fill_price"] = entry
                order["updated_at_utc"] = utc_now
                changed = True
                filled.append({
                    "order": dict(order),
                    "trade_id": existing,
                    "status": "already-recorded",
                    "reason": (
                        "fill already in the demo log "
                        f"as {existing}"
                    ),
                })
                continue

            plan = {
                "direction": direction,
                "setup_type": "ANDY_CALL",
                "setup_quality": "HIGH",
                "entry": entry,
                "stop": stop,
                "target": target,
                "risk_reward": _format_rr(entry, stop, target),
                "position_size": _position_size(entry, stop),
                "risk_amount": RISK_AMOUNT,
            }
            trade_id, reason = record_demo_trade(
                plan,
                source=(
                    f"PENDING_ORDER_{order.get('id')}_{demo_source}"
                ),
                symbol=(
                    str(order.get("symbol") or "").strip().upper()
                    or None
                ),
                log_path=log_path,
            )
            if not trade_id:
                filled.append({
                    "order": dict(order),
                    "trade_id": None,
                    "status": "refused",
                    "reason": reason,
                })
                continue
            order["status"] = "FILLED"
            order["trade_id"] = trade_id
            order["fill_price"] = price
            order["filled_at_utc"] = utc_now
            order["filled_at_brisbane"] = brisbane_now
            order["updated_at_utc"] = utc_now
            changed = True
            filled.append({
                "order": dict(order),
                "trade_id": trade_id,
                "status": "filled",
                "reason": reason,
            })
        if changed:
            _save_orders_locked(orders, orders_path)
    return filled


# ============================================================
# GITHUB PERSISTENCE (repo is the source of truth)
# ============================================================

def merge_orders_texts(local_text, remote_text):
    """Union two pending-orders JSON texts by order id.

    A FILLED/CANCELLED order wins over a PENDING one for the
    same id (the fill/cancel is the newer fact); on equal status
    the later updated_at_utc wins. Orders unique to either side
    are kept. Sorted by created time, then id.
    """
    def _parse(text):
        try:
            return _orders_of(json.loads(text or ""))
        except Exception:
            return []

    merged = {}
    for order in _parse(local_text) + _parse(remote_text):
        order_id = str(order.get("id") or "").strip()
        if not order_id:
            continue
        existing = merged.get(order_id)
        if existing is None:
            merged[order_id] = order
            continue
        if _STATUS_RANK.get(
            str(order.get("status") or ""), 0
        ) > _STATUS_RANK.get(
            str(existing.get("status") or ""), 0
        ):
            merged[order_id] = order
        elif _STATUS_RANK.get(
            str(order.get("status") or ""), 0
        ) == _STATUS_RANK.get(
            str(existing.get("status") or ""), 0
        ) and str(order.get("updated_at_utc") or "") >= str(
            existing.get("updated_at_utc") or ""
        ):
            merged[order_id] = order
    orders = sorted(
        merged.values(),
        key=lambda o: (
            str(o.get("created_at_utc") or ""),
            str(o.get("id") or ""),
        ),
    )
    return json.dumps({"orders": orders}, indent=2) + "\n"


def _orders_cover(local_text, remote_text):
    """True when every local order is in the remote file at least
    as advanced (a local FILLED/CANCELLED needs a remote
    FILLED/CANCELLED). The push verification check."""
    def _by_id(text):
        try:
            return {
                str(o.get("id")): o
                for o in _orders_of(json.loads(text or ""))
                if str(o.get("id") or "").strip()
            }
        except Exception:
            return {}

    local = _by_id(local_text)
    remote = _by_id(remote_text)
    for order_id, order in local.items():
        other = remote.get(order_id)
        if other is None:
            return False
        if _STATUS_RANK.get(
            str(order.get("status") or ""), 0
        ) > _STATUS_RANK.get(
            str(other.get("status") or ""), 0
        ):
            return False
    return True


def sync_pending_orders_from_github(project_root, token=None):
    """Merge the repo copy of pending_orders.json into the local
    file (startup, once per process). Returns {"status", "orders"}
    where status is "synced", "up-to-date", "no-remote" or
    "error". Never raises.
    """
    try:
        from execution import github_log as _github_log
    except Exception:
        return {"status": "error", "orders": 0}
    local_path = Path(project_root) / "data" / "pending_orders.json"
    try:
        remote_text = _github_log.fetch_remote_csv(
            PENDING_ORDERS_REMOTE, token=token
        )
    except Exception:
        return {"status": "error", "orders": 0}
    if remote_text is None:
        return {"status": "no-remote", "orders": 0}
    local_text = ""
    if local_path.exists():
        try:
            local_text = local_path.read_text(encoding="utf-8")
        except Exception:
            local_text = ""
    merged = merge_orders_texts(local_text, remote_text)
    count = len(_orders_of(json.loads(merged)))
    if merged != local_text:
        try:
            local_path.parent.mkdir(parents=True, exist_ok=True)
            local_path.write_text(merged, encoding="utf-8")
        except Exception:
            return {"status": "error", "orders": count}
        return {"status": "synced", "orders": count}
    return {"status": "up-to-date", "orders": count}


def push_pending_orders_to_github(local_path, token, message=None):
    """Push the local pending-orders file to the repo (Contents
    API). Synchronous, retried, read-back verified — the same
    discipline as the demo-log push (2026-12-03 fix). Merges the
    repo copy in first, so a concurrent push can never wipe an
    order. Returns (True, detail) or (False, detail). Never
    raises.
    """
    try:
        from execution import github_log as _github_log
    except Exception:
        return False, "github_log module unavailable"
    return _github_log.push_file_to_github(
        local_path,
        PENDING_ORDERS_REMOTE,
        token,
        message=message or "Pending orders update: pending_orders.json",
        merge_texts=merge_orders_texts,
        covers=_orders_cover,
    )
