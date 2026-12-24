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
    "V2.1-D": "D",
    "V2.1-E": "E",
    "V2.1-F": "F", "V2.1-G": "G",
}
VARIANT_ORDER = ("V2.1-A", "V2.1-B", "V2.1-B2", "V2.1-C", "V2.1-D", "V2.1-E", "V2.1-F", "V2.1-G")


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


def _trade_chart_svg(trade):
    """Chart-on-the-table: stop/entry/target lines + live marker."""
    lo = min(trade["stop"], trade["target"])
    hi = max(trade["stop"], trade["target"])
    span = (hi - lo) or 1.0

    def y(price):
        return 12 + (hi - price) / span * 116

    rows = []
    for label, price, colour in (
            ("TARGET", trade["target"], "#2ecc71"),
            ("ENTRY", trade["entry"], "#ffb347"),
            ("STOP", trade["stop"], "#ff6b5e")):
        rows.append(
            f'<line x1="46" x2="292" y1="{y(price):.1f}" '
            f'y2="{y(price):.1f}" stroke="{colour}" stroke-width="1.6" '
            f'stroke-dasharray="5 3"/>'
            f'<text x="42" y="{y(price) + 3:.1f}" fill="{colour}" '
            f'font-size="8" text-anchor="end" '
            f'letter-spacing="1">{label}</text>'
            f'<text x="296" y="{y(price) + 3:.1f}" fill="{colour}" '
            f'font-size="8">{_fmt(price)}</text>')
    marker = ""
    price = trade.get("current_price")
    if price is not None:
        cy = min(132.0, max(8.0, y(price)))
        marker = (
            f'<circle cx="170" cy="{cy:.1f}" r="5" fill="#ffe0a3" '
            f'stroke="#ff5a16" stroke-width="2"/>'
            f'<text x="182" y="{cy + 3:.1f}" fill="#ffe0a3" '
            f'font-size="9" font-weight="bold">NOW {_fmt(price)}</text>')
    return ('<svg class="ti-chart" viewBox="0 0 340 140" role="img" '
            'aria-label="Trade levels chart">'
            '<rect x="46" y="6" width="246" height="128" '
            'fill="rgba(20,10,5,.65)" stroke="rgba(190,120,70,.4)"/>'
            + "".join(rows) + marker + "</svg>")


def _sauron_svg():
    """Sauron seated at his table, watching the chart (silhouette)."""
    return (
        '<svg class="ti-sauron" viewBox="0 0 220 190" aria-hidden="true">'
        '<g fill="#050202" stroke="rgba(220,120,55,.75)" '
        'stroke-width="2" stroke-linejoin="round">'
        # spiked helm / crown
        '<path d="M96 62 L88 18 L102 44 L110 8 L118 44 L132 18 '
        'L124 62 C118 52 102 52 96 62 Z"/>'
        # head + shoulders / cloak
        '<path d="M94 66 C94 54 126 54 126 66 L138 96 '
        'C158 108 168 132 170 160 L50 160 C52 132 62 108 82 96 Z"/>'
        # arms reaching to the table
        '<path d="M84 104 C64 122 52 138 46 154 L66 158 '
        'C72 140 82 124 94 112 Z"/>'
        '<path d="M136 104 C156 122 168 138 174 154 L154 158 '
        'C148 140 138 124 126 112 Z"/>'
        '</g>'
        # glowing eyes under the helm
        '<circle cx="103" cy="68" r="2.6" fill="#ff4a16"/>'
        '<circle cx="117" cy="68" r="2.6" fill="#ff4a16"/>'
        # the table
        '<path d="M18 160 L202 160 L214 182 L6 182 Z" fill="#120806" '
        'stroke="rgba(220,120,55,.8)" stroke-width="2"/>'
        '<rect x="70" y="148" width="80" height="12" fill="#1d0d05" '
        'stroke="rgba(255,179,71,.7)"/>'
        '<path d="M76 154 L96 150 L112 155 L132 150 L146 154" '
        'fill="none" stroke="#ffb347" stroke-width="1.6"/>'
        '</svg>')


def render_tower_interior(trades, price_label=None, last_closed=None):
    """Tower-interior overlay HTML (hidden until the Eye is clicked).

    Andy (16 Dec 2026): clicking the Eye during a trade goes INTO
    the tower — Sauron at his table, chart and live numbers front
    and centre; exit returns to the city. Flat state shows the Eye
    watching (plus the last closed trade, never as live).
    """
    if trades:
        cards = []
        for trade in trades:
            direction = trade["direction"]
            arrow = "▲" if direction == "LONG" else "▼"
            live_r = trade.get("live_r")
            if live_r is None:
                live_text, live_class = "LIVE R —", "lt-flat"
            else:
                live_text = f"{live_r:+.2f}R LIVE"
                live_class = "lt-up" if live_r >= 0 else "lt-down"
            target_label = trade.get("target_label")
            target_text = _fmt(trade["target"]) + (
                f" · {_html.escape(str(target_label))}"
                if target_label else "")
            planned = trade.get("planned_rr")
            planned_text = (f"{planned:.2f}R"
                            if isinstance(planned, (int, float))
                            else "—")
            price = trade.get("current_price")
            now_text = _fmt(price) + (
                f" · {_html.escape(str(price_label))}"
                if price is not None and price_label else "")
            to_target = trade.get("to_target_points")
            to_stop = trade.get("to_stop_points")
            room = ""
            if to_target is not None and to_stop is not None:
                room = (f'<div class="ti-room">{_fmt(abs(to_stop))} pts '
                        f'to stop · {_fmt(abs(to_target))} pts '
                        f'to target</div>')
            progress = trade.get("progress_pct")
            entry_pct = trade.get("entry_pct")
            bar = ""
            if progress is not None:
                tick = (f'<span class="lt-entry-tick" '
                        f'style="left:{entry_pct:.1f}%"></span>'
                        if entry_pct is not None else "")
                bar = ('<div class="lt-bar ti-bar">'
                       f'<span class="lt-fill {live_class}" '
                       f'style="width:{progress:.1f}%"></span>{tick}</div>'
                       '<div class="lt-bar-labels"><span>STOP</span>'
                       '<span>ENTRY</span><span>TARGET</span></div>')
            origin = trade.get("origin_label")
            session = trade.get("session")
            sub = " · ".join(_html.escape(str(b)) for b in
                             (origin, session) if b) or "SHADOW ENTRY"
            cards.append(
                f'<div class="ti-trade ti-{direction.lower()}">'
                '<div class="ti-trade-head">'
                f'<span>{arrow} {direction} · VARIANT '
                f'{_html.escape(trade["variant_label"])}</span>'
                f'<span class="ti-live {live_class}">{live_text}</span>'
                '</div>'
                f'<div class="ti-sub">{sub} · SHADOW ONLY · '
                'NO TRADE PLACED</div>'
                + _trade_chart_svg(trade)
                + '<div class="ti-grid">'
                f'<div><span>ENTRY</span><b>{_fmt(trade["entry"])}</b></div>'
                f'<div><span>STOP</span><b class="lt-down">'
                f'{_fmt(trade["stop"])}</b></div>'
                f'<div><span>TARGET</span><b class="lt-up">'
                f'{target_text}</b></div>'
                f'<div><span>PLANNED</span><b>{planned_text}</b></div>'
                f'<div><span>NOW</span><b>{now_text}</b></div>'
                f'<div><span>RISK</span><b>'
                f'{_fmt(trade.get("risk_points"))} pts</b></div>'
                '</div>' + room + bar + '</div>')
        body = "".join(cards)
        state = "trade-open"
    else:
        closed = ""
        if isinstance(last_closed, dict) and last_closed.get("closed_at"):
            outcome = last_closed.get("outcome_r")
            outcome_text = (f"{outcome:+.2f}R"
                            if isinstance(outcome, (int, float))
                            else "closed")
            variant = VARIANT_SHORT.get(
                last_closed.get("variant"),
                str(last_closed.get("variant") or "—"))
            closed = (
                '<div class="ti-closed">LAST TRADE CLOSED · '
                f'{_html.escape(str(last_closed.get("direction") or ""))} '
                f'VARIANT {_html.escape(variant)} · {outcome_text}'
                '</div>')
        body = ('<div class="ti-flat">'
                '<div class="ti-flat-title">NO OPEN TRADE</div>'
                '<div class="ti-flat-sub">THE EYE WATCHES · '
                'SHADOW WATCHING FOR THE NEXT SWEEP</div>'
                + closed + '</div>')
        state = "flat"
    return (
        f'<div id="towerInterior" class="ti-{state}" hidden '
        'role="dialog" aria-label="Inside the Dark Tower">'
        '<div class="ti-arch" aria-hidden="true"></div>'
        '<button id="towerExitBtn" type="button" '
        'aria-label="Exit the tower, back to the city view">'
        '✕ EXIT TO CITY</button>'
        '<div class="ti-title">INSIDE THE DARK TOWER</div>'
        '<div class="ti-scene">' + _sauron_svg()
        + '<div class="ti-data">' + body + '</div></div>'
        '<div class="ti-foot">SAURON WATCHES THE TABLE · '
        'SHADOW ONLY · MORDOR OFF</div></div>')
