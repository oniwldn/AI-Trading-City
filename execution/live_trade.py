"""Live open-trade visual for the Mordor scene — display only.

Andy (16 Dec 2026) asked to see, on the city view itself, what the
city is doing while a shadow trade is open: where it entered, where
it exits (stop/target), and how the trade is tracking in real time.

This module turns the summary's ``open_signals`` plus the current
snapshot price into deduped trade panels (A/B/B2 sharing one entry
are one panel; a different entry such as variant C is its own) and
renders the panel HTML server-side, so it shows even if the scene
JS fails.  Nothing here gates, records or places anything; the
price is the dashboard snapshot price at render time.
"""

from __future__ import annotations

import html as _html

VARIANT_SHORT = {
    "V2.1-A": "A", "V2.1-B": "B", "V2.1-B2": "B2", "V2.1-C": "C",
}
VARIANT_ORDER = ("V2.1-A", "V2.1-B", "V2.1-B2", "V2.1-C")


def _num(value):
    return float(value) if isinstance(value, (int, float)) else None


def build_live_trades(open_signals, current_price=None):
    """Dedupe open shadow signals into live trade panels.

    Returns a list of dicts with entry/stop/target, planned RR and,
    when a current price is available, live unrealised R plus
    progress between stop (0%) and target (100%).
    """
    price = _num(current_price)
    panels = {}
    order = []
    for signal in open_signals or []:
        if not isinstance(signal, dict):
            continue
        direction = str(signal.get("direction") or "").upper()
        entry = _num(signal.get("entry"))
        stop = _num(signal.get("stop"))
        target = _num(signal.get("target"))
        if direction not in ("LONG", "SHORT") or None in (
                entry, stop, target) or entry == stop:
            continue
        key = (direction, entry, stop, target,
               signal.get("opened_at") or signal.get("trigger_time"))
        if key not in panels:
            panels[key] = {
                "direction": direction,
                "entry": entry,
                "stop": stop,
                "target": target,
                "variants": [],
                "origin_label": signal.get("origin_label"),
                "target_label": signal.get("dol_label"),
                "session": signal.get("session"),
                "opened_at": key[4],
                "planned_rr": _num(signal.get("planned_rr")),
                "signal_ids": [],
            }
            order.append(key)
        panel = panels[key]
        variant = signal.get("variant")
        if variant and variant not in panel["variants"]:
            panel["variants"].append(variant)
        if signal.get("signal_id"):
            panel["signal_ids"].append(signal["signal_id"])
        if panel["planned_rr"] is None:
            panel["planned_rr"] = _num(signal.get("planned_rr"))

    trades = []
    for key in order:
        panel = panels[key]
        panel["variants"].sort(
            key=lambda v: VARIANT_ORDER.index(v)
            if v in VARIANT_ORDER else len(VARIANT_ORDER))
        panel["variant_label"] = "/".join(
            VARIANT_SHORT.get(v, str(v)) for v in panel["variants"]
        ) or "—"
        risk = abs(panel["entry"] - panel["stop"])
        reward = abs(panel["target"] - panel["entry"])
        if panel["planned_rr"] is None and risk:
            panel["planned_rr"] = reward / risk
        panel["risk_points"] = risk
        panel["current_price"] = price
        panel["live_r"] = None
        panel["progress_pct"] = None
        panel["entry_pct"] = None
        panel["to_target_points"] = None
        panel["to_stop_points"] = None
        span = panel["target"] - panel["stop"]
        if span:
            panel["entry_pct"] = min(100.0, max(0.0, (
                panel["entry"] - panel["stop"]) / span * 100.0))
        if price is not None and risk:
            sign = 1.0 if panel["direction"] == "LONG" else -1.0
            panel["live_r"] = sign * (price - panel["entry"]) / risk
            if span:
                panel["progress_pct"] = min(100.0, max(0.0, (
                    price - panel["stop"]) / span * 100.0))
            panel["to_target_points"] = sign * (panel["target"] - price)
            panel["to_stop_points"] = sign * (price - panel["stop"])
        trades.append(panel)
    return trades


def _fmt(value, digits=1):
    return f"{value:,.{digits}f}" if isinstance(value, (int, float)) \
        else "—"


def render_live_trade_panel(trades, price_label=None):
    """Server-rendered scene overlay HTML; empty when flat."""
    if not trades:
        return ""
    cards = []
    for trade in trades:
        direction = trade["direction"]
        arrow = "▲" if direction == "LONG" else "▼"
        live_r = trade.get("live_r")
        if live_r is None:
            live_text = "LIVE R —"
            live_class = "lt-flat"
        else:
            live_text = f"{live_r:+.2f}R LIVE"
            live_class = "lt-up" if live_r >= 0 else "lt-down"
        progress = trade.get("progress_pct")
        entry_pct = trade.get("entry_pct")
        bar = ""
        if progress is not None:
            entry_tick = (
                f'<span class="lt-entry-tick" '
                f'style="left:{entry_pct:.1f}%"></span>'
                if entry_pct is not None else "")
            bar = (
                '<div class="lt-bar">'
                f'<span class="lt-fill {live_class}" '
                f'style="width:{progress:.1f}%"></span>'
                f"{entry_tick}</div>"
                '<div class="lt-bar-labels"><span>STOP</span>'
                "<span>ENTRY</span><span>TARGET</span></div>")
        target_label = trade.get("target_label")
        target_text = _fmt(trade["target"])
        if target_label:
            target_text += f" · {_html.escape(str(target_label))}"
        origin = trade.get("origin_label")
        session = trade.get("session")
        sub_bits = [b for b in (origin, session) if b]
        sub = (" · ".join(_html.escape(str(b)) for b in sub_bits)
               if sub_bits else "SHADOW ENTRY")
        price = trade.get("current_price")
        now_text = (
            f"NOW {_fmt(price)}"
            + (f" · {_html.escape(str(price_label))}"
               if price_label else "")
            if price is not None else "PRICE —")
        planned = trade.get("planned_rr")
        planned_text = (f"PLANNED {planned:.2f}R"
                        if isinstance(planned, (int, float))
                        else "PLANNED —")
        cards.append(
            f'<div class="lt-card lt-{direction.lower()}">'
            '<div class="lt-head">'
            f'<span class="lt-title">{arrow} {direction} · '
            f'VARIANT {_html.escape(trade["variant_label"])}</span>'
            f'<span class="lt-live {live_class}">{live_text}</span>'
            "</div>"
            f'<div class="lt-sub">{sub} · SHADOW ONLY</div>'
            '<div class="lt-grid">'
            f'<div><span>ENTRY</span><b>{_fmt(trade["entry"])}</b></div>'
            f'<div><span>STOP</span><b class="lt-down">'
            f'{_fmt(trade["stop"])}</b></div>'
            f'<div><span>TARGET</span><b class="lt-up">'
            f"{target_text}</b></div>"
            f"<div><span>{planned_text}</span><b>{now_text}</b></div>"
            "</div>"
            f"{bar}</div>")
    return ('<div id="liveTradePanel" aria-label="Open shadow trade">'
            + "".join(cards) + "</div>")
