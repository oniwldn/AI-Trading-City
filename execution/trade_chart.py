# AI Trading City — Trade Chart (candlesticks + demo-trade overlays)
#
# DEMO / PAPER TRADING ONLY — this module only DRAWS charts. It never
# places, modifies or closes a real broker order.
#
# One Plotly candlestick chart per tower, built from the live OANDA
# candles the tower already fetches, with the tower's demo (paper)
# trades drawn on it:
#   * entry line  — molten orange (the tower accent), dashed
#   * stop line   — red, dashed
#   * target line — green, dashed
#   * entry marker — triangle (up = LONG, down = SHORT) at open time
#   * close marker — circle at close time/price (green = win,
#     red = loss); open trades have no close marker yet.
#
# Lines span the trade's own lifetime (opened -> closed, or opened ->
# last candle for an open trade), clipped to the candles shown, so
# old trades do not stretch lines across the whole chart.
#
# Plotly is imported lazily inside build_trade_chart(): if Plotly is
# not installed the function returns None and the dashboard falls
# back to a plain close-price line chart, so the app never crashes
# over a missing chart library. Plotly is a declared dependency
# (requirements.txt), so Streamlit Cloud installs it on deploy.
#
# Mordor look: dark background, lava accents, Cinzel is the
# dashboard's heading font — the chart itself uses a clean sans
# face so prices stay readable on phone and PC.

from datetime import datetime, timedelta, timezone

# Brisbane is UTC+10 all year (Queensland has no daylight saving),
# so "Today" on the chart means from midnight Brisbane time.
BRISBANE_TZ = timezone(timedelta(hours=10))

# Zoom presets for the buttons under each chart. "ALL" is the
# fitted default view (last 60 candles — see DEFAULT_BARS), which
# is also what Reset returns to. The hour presets count back
# from the latest candle; "TODAY" starts at midnight Brisbane time.
ZOOM_PRESETS = ("ALL", "1H", "4H", "12H", "TODAY")
ZOOM_PRESET_HOURS = {"1H": 1, "4H": 4, "12H": 12}

# Colours (Mordor palette, kept readable on a dark background).
ENTRY_COLOUR = "#ffb347"   # molten amber — entry
STOP_COLOUR = "#ff5252"    # red — stop
TARGET_COLOUR = "#2ecc71"  # green — target
UP_COLOUR = "#ff8c42"      # molten orange — up candle
DOWN_COLOUR = "#c0392b"    # dark red — down candle
GRID_COLOUR = "#2a2a33"
TEXT_COLOUR = "#e8e4da"

MAX_BARS = 120        # candles shown (5M default -> last ~10 hours)
MAX_TRADES_DRAWN = 6  # most recent trades drawn, to avoid clutter
DEFAULT_BARS = 60     # candles in the default / Reset view
# Default / Reset view: the last 60 candles only. Showing all 120
# left the chart squished — at 5M that is 10 hours, at 1H five
# days, at 4H twenty days, and the y-axis then spans the whole
# window's high-low, so the recent candles filled only ~15% of
# the chart height (measured 2026-12-03). Sixty candles fill the
# panel on phone and PC; the y-axis is fitted to them (below).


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


def _candle_time(candle):
    """Best timestamp for one city candle dict."""
    for key in ("raw_timestamp", "utc_time", "time", "server_time"):
        parsed = _parse_time(candle.get(key))
        if parsed is not None:
            return parsed
    return None


def _ema(values, period):
    """Classic EMA (seeded on the first value), same length as values."""
    if not values or period < 1:
        return []
    k = 2.0 / (period + 1)
    out = [values[0]]
    for value in values[1:]:
        out.append(value * k + out[-1] * (1.0 - k))
    return out


def build_trade_chart(candles, trades, title, accent=ENTRY_COLOUR, levels=None,
                      zoom_preset="ALL", patterns=None, y_stretch=1.0,
                      uirevision=None):
    """Build the candlestick + demo-trade Plotly figure.

    candles: list of city candle dicts (open/high/low/close, oldest
        first) — e.g. snapshot["5M"] from the tower's OANDA feed.
    trades: list of demo-trade dicts (entry/stop/target, direction,
        opened_at_utc, closed_at_utc, close_price, status, trade_id)
        — e.g. demo_summary()["recent_trades"].
    title: chart title (tower name).
    accent: molten accent colour for the entry lines / up candles.
    levels: optional indicator levels to draw — list of dicts
        {price, label, color, dash} (daily pivots, POC / VAH /
        VAL, killzone highs/lows from execution.indicators).
        Levels wildly outside the candles' price range are
        skipped, like cross-instrument trades.
    zoom_preset: easy-zoom range for the visible x-axis — "ALL"
        (the fitted default view: last 60 candles, y-axis fitted
        to them — this is also what Reset returns to), "1H" /
        "4H" / "12H" (that many hours back from the latest candle)
        or "TODAY" (from midnight Brisbane time). The range is
        applied server-side on every render, so a preset button —
        or Reset — always lands the chart exactly where Andy asked,
        and a stray drag-zoom is undone by the next render /
        double-click. Unknown values fall back to "ALL".

    The y-axis is fitted to the candles actually visible, plus
        ~6% padding — not to all 120 fetched candles. Before this,
        "ALL" left the axis on autorange over the whole window, so
        the recent candles filled only ~15% of the chart height.
        Trade / indicator / pattern lines that cross the visible
        window and sit near the candles' range are included in the
        fit so a target just above the recent highs stays visible;
        far-away levels (e.g. a weekly low hundreds of points off)
        are left out, so they can never stretch the axis again.
    patterns: optional double top / double bottom dict from
        execution.indicators ({"top": pattern-or-None, "bottom":
        pattern-or-None}) — the two equal highs/lows and the
        neckline are drawn (red for a top, green for a bottom),
        clipped to the candles on screen. A pattern whose level
        is wildly outside the candles' range is skipped, like
        the trade lines.
    y_stretch: vertical stretch factor for the fitted y-axis
        (TradingView-style price-axis stretch — Andy's control).
        1.0 is the fitted view; >1 stretches the axis (candles
        look shorter / more room above and below), <1 squashes it
        (candles fill more of the height). Clamped to 0.5–3.0.
        Applied around the centre of the fitted range, so the
        price stays centred while it stretches.
    uirevision: Plotly "UI revision" string. While it stays the
        same across re-renders, Plotly keeps the user's own
        wheel-zoom / pan instead of snapping back to the
        server-side ranges — so Andy's zoom survives the app
        re-running (e.g. after tapping another button). The
        dashboard passes one that changes whenever the preset,
        timeframe or stretch changes, so a preset button or
        Reset still lands exactly where asked.

    Interaction (TradingView-style, set in app.py's plotly
    config + layout): scroll wheel over the chart zooms in/out
    around the cursor, drag pans the chart (dragmode "pan"),
    the modebar still offers box-zoom, axis drag handles let
    the price axis be dragged to stretch/squash it, and
    double-click resets to the preset view.

    Returns a plotly.graph_objects.Figure, or None when there are no
    usable candles or Plotly is not installed.
    """
    rows = []
    for candle in candles or []:
        stamp = _candle_time(candle)
        open_ = _float(candle.get("open"))
        high = _float(candle.get("high"))
        low = _float(candle.get("low"))
        close = _float(candle.get("close"))
        if stamp is None or None in (open_, high, low, close):
            continue
        rows.append((stamp, open_, high, low, close))
    rows = rows[-MAX_BARS:]
    if len(rows) < 2:
        return None

    try:
        import plotly.graph_objects as go
    except ImportError:
        return None

    times = [row[0] for row in rows]
    first_time, last_time = times[0], times[-1]

    # --- Easy zoom: visible x-range from the preset. ---
    # "ALL" is the fitted default view: the last DEFAULT_BARS
    # candles. Hour presets count back from the latest candle;
    # "TODAY" starts at midnight Brisbane time. The start is
    # clamped to the first candle, so a preset can never show an
    # empty chart. The x-range is always set explicitly now, so
    # double-click-to-reset in the browser restores this same
    # good view instead of the old squished full-window one.
    _zoom = str(zoom_preset or "ALL").upper()
    _x_range = None
    if _zoom == "ALL":
        _x_range = [times[max(0, len(times) - DEFAULT_BARS)], last_time]
    elif _zoom in ZOOM_PRESET_HOURS:
        _start = last_time - timedelta(hours=ZOOM_PRESET_HOURS[_zoom])
        _x_range = [max(_start, first_time), last_time]
    elif _zoom == "TODAY":
        _brisbane_now = last_time.astimezone(BRISBANE_TZ)
        _midnight_brisbane = _brisbane_now.replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        _start = _midnight_brisbane.astimezone(timezone.utc)
        _x_range = [max(_start, first_time), last_time]
    if _x_range is None:
        # Unknown preset: fall back to the fitted default, same as ALL.
        _x_range = [times[max(0, len(times) - DEFAULT_BARS)], last_time]

    # Prices from trade / indicator / pattern lines, collected
    # while they are drawn below as (price, x_start, x_end).
    # They feed the fitted y-axis: a line that crosses the
    # visible window and sits near the candles' range is included
    # so it stays on screen; far-away lines are ignored.
    _y_extra = []

    fig = go.Figure(
        data=[
            go.Candlestick(
                x=times,
                open=[row[1] for row in rows],
                high=[row[2] for row in rows],
                low=[row[3] for row in rows],
                close=[row[4] for row in rows],
                increasing_line_color=UP_COLOUR,
                decreasing_line_color=DOWN_COLOUR,
                increasing_fillcolor=UP_COLOUR,
                decreasing_fillcolor=DOWN_COLOUR,
                name="Price",
            )
        ]
    )

    # --- Demo trades, most recent first (dedupe by trade_id). ---
    # Scale guard: skip any trade whose entry is wildly outside
    # the candles on screen (more than 5x above the highest high
    # or below the lowest low). That is a trade from another
    # instrument's price scale — on 2026-12-03 a ~27k Nasdaq
    # trade leaked into the gold chart and squashed the $3,731
    # candles to the bottom of a 5,000–25,000 axis. A real trade
    # for this tower always sits inside its own candle range.
    _hi = max(row[2] for row in rows)
    _lo = min(row[3] for row in rows)
    seen = set()
    drawn = 0
    for trade in trades or []:
        if drawn >= MAX_TRADES_DRAWN:
            break
        trade_id = str(trade.get("trade_id") or "")
        if trade_id in seen:
            continue
        seen.add(trade_id)
        entry = _float(trade.get("entry"))
        stop = _float(trade.get("stop"))
        target = _float(trade.get("target"))
        if entry is None or stop is None or target is None:
            continue
        if _hi > 0 and (entry > _hi * 5.0 or entry < _lo / 5.0):
            continue
        opened = _parse_time(trade.get("opened_at_utc"))
        closed = _parse_time(trade.get("closed_at_utc"))
        if opened is None:
            continue
        # Clip the line span to the candles actually shown.
        x0 = max(opened, first_time)
        x1 = closed if closed is not None else last_time
        if x1 < x0:
            x1 = last_time
        x1 = min(x1, last_time)
        if x1 <= x0:
            # Trade opened before the visible window: still draw its
            # levels across the visible window so the levels show.
            x0, x1 = first_time, last_time

        direction = str(trade.get("direction") or "").upper()
        status = str(trade.get("status") or "").upper()
        is_open = status == "OPEN"
        label = trade_id or ("OPEN" if is_open else "TRADE")

        # Shaded risk/reward box for open trades (Andy, 16 Dec
        # 2026): red entry->stop, green entry->target, drawn
        # under the lines. Shapes only — pan/zoom/reset are
        # untouched.
        if is_open:
            for y0, y1, fill in (
                (min(entry, stop), max(entry, stop),
                 "rgba(255,82,82,0.13)"),
                (min(entry, target), max(entry, target),
                 "rgba(46,204,113,0.13)"),
            ):
                fig.add_shape(
                    type="rect", x0=x0, x1=x1, y0=y0, y1=y1,
                    fillcolor=fill, line=dict(width=0),
                    layer="below", xref="x", yref="y")

        for price, colour, name in (
            (entry, accent, f"{label} entry"),
            (stop, STOP_COLOUR, f"{label} stop"),
            (target, TARGET_COLOUR, f"{label} target"),
        ):
            _y_extra.append((price, x0, x1))
            fig.add_shape(
                type="line",
                x0=x0,
                x1=x1,
                y0=price,
                y1=price,
                line=dict(color=colour, width=2, dash="dash"),
                xref="x",
                yref="y",
            )
            # Label the entry line always; open trades also label
            # stop/target so exits read at a glance (16 Dec 2026).
            if name.endswith("entry") or is_open:
                kind = name.rsplit(" ", 1)[-1].upper()
                fig.add_annotation(
                    x=x1,
                    y=price,
                    text=f"{label} · {kind} {price:,.1f}",
                    showarrow=False,
                    xanchor="right",
                    yanchor="bottom",
                    font=dict(color=colour, size=10),
                    bgcolor="rgba(0,0,0,0.55)",
                )

        # Entry marker: triangle up for LONG, down for SHORT.
        fig.add_trace(
            go.Scatter(
                x=[opened if opened >= first_time else first_time],
                y=[entry],
                mode="markers",
                marker=dict(
                    symbol="triangle-up" if direction == "LONG" else "triangle-down",
                    size=12,
                    color=accent,
                    line=dict(color="#000000", width=1),
                ),
                name=f"{label} entry",
                showlegend=False,
                hovertemplate=f"{label} {direction} entry %{{y:,.1f}}<extra></extra>",
            )
        )

        # Close marker, only for closed trades with a close price.
        close_price = _float(trade.get("close_price"))
        if not is_open and closed is not None and close_price is not None:
            outcome = _float(trade.get("outcome_r"))
            close_colour = (
                TARGET_COLOUR
                if (outcome or 0) > 0
                else STOP_COLOUR
            )
            fig.add_trace(
                go.Scatter(
                    x=[closed],
                    y=[close_price],
                    mode="markers",
                    marker=dict(
                        symbol="circle",
                        size=10,
                        color=close_colour,
                        line=dict(color="#000000", width=1),
                    ),
                    name=f"{label} close",
                    showlegend=False,
                    hovertemplate=(
                        f"{label} closed {close_price:,.1f} "
                        f"({trade.get('close_reason') or ''})<extra></extra>"
                    ),
                )
            )
        drawn += 1

    # Current (live) price line across the chart.
    last_close = rows[-1][4]
    fig.add_shape(
        type="line",
        x0=first_time,
        x1=last_time,
        y0=last_close,
        y1=last_close,
        line=dict(color="#e8e4da", width=1, dash="dot"),
        xref="x",
        yref="y",
    )

    # --- EMA cloud lines (Andy's Fast 20 / Medium 50 / Slow 50). ---
    # Computed from the candles on screen, so the cloud you see
    # matches the chart timeframe. The two 50s coincide, so one
    # slow line is drawn.
    _closes = [row[4] for row in rows]
    _ema_fast = _ema(_closes, 20)
    _ema_slow = _ema(_closes, 50)
    if len(_ema_fast) >= 20:
        fig.add_trace(
            go.Scatter(
                x=times, y=_ema_fast, mode="lines",
                line=dict(color="#ff9f43", width=1.5),
                name="EMA 20", showlegend=False,
                hovertemplate="EMA 20 %{y:,.1f}<extra></extra>",
            )
        )
    if len(_ema_slow) >= 50:
        fig.add_trace(
            go.Scatter(
                x=times, y=_ema_slow, mode="lines",
                line=dict(color="#9d7bff", width=1.5),
                name="EMA 50", showlegend=False,
                hovertemplate="EMA 50 %{y:,.1f}<extra></extra>",
            )
        )

    # --- Indicator levels (daily pivots, POC / VAH / VAL, nearest
    # killzone highs/lows). Same scale guard as the trade lines:
    # a level wildly outside the candles on screen is skipped.
    for level in levels or []:
        _price = _float(level.get("price"))
        if _price is None:
            continue
        if _hi > 0 and (_price > _hi * 5.0 or _price < _lo / 5.0):
            continue
        _label = str(level.get("label") or "")
        _colour = str(level.get("color") or "#b388ff")
        _dash = str(level.get("dash") or "dash")
        _y_extra.append((_price, first_time, last_time))
        fig.add_shape(
            type="line",
            x0=first_time,
            x1=last_time,
            y0=_price,
            y1=_price,
            line=dict(color=_colour, width=1, dash=_dash),
            xref="x",
            yref="y",
        )
        fig.add_annotation(
            x=last_time,
            y=_price,
            text=f"{_label} {_price:,.1f}",
            showarrow=False,
            xanchor="right",
            yanchor="bottom",
            font=dict(color=_colour, size=9),
            bgcolor="rgba(0,0,0,0.55)",
        )

    # --- Double top / double bottom (Andy's reversal patterns). ---
    # The two equal highs/lows and the neckline, drawn in red for
    # a top and green for a bottom. Lines start at the first test
    # (clipped to the candles on screen) and run to the latest
    # candle, so a pattern formed before the visible window still
    # shows its level and neckline. Same scale guard as the trade
    # lines: a level wildly outside the candles on screen is
    # skipped.
    for _pattern in ((patterns or {}).get("top"), (patterns or {}).get("bottom")):
        if not _pattern:
            continue
        _is_top = _pattern.get("kind") == "DOUBLE TOP"
        _colour = "#ff6b6b" if _is_top else "#2ecc71"
        _level = _float(_pattern.get("level"))
        _neck = _float(_pattern.get("neckline"))
        if _level is None:
            continue
        if _hi > 0 and (_level > _hi * 5.0 or _level < _lo / 5.0):
            continue
        _peak1_time = _parse_time((_pattern.get("peak1") or {}).get("time"))
        _peak2_time = _parse_time((_pattern.get("peak2") or {}).get("time"))
        _x0 = _peak1_time if _peak1_time is not None else first_time
        _x0 = max(_x0, first_time)
        _label = (
            f"{'DOUBLE TOP' if _is_top else 'DOUBLE BOTTOM'} "
            f"{_pattern.get('status', '')} {_level:,.1f}"
        )
        _y_extra.append((_level, _x0, last_time))
        fig.add_shape(
            type="line", x0=_x0, x1=last_time,
            y0=_level, y1=_level,
            line=dict(color=_colour, width=2, dash="dash"),
            xref="x", yref="y",
        )
        fig.add_annotation(
            x=last_time, y=_level, text=_label, showarrow=False,
            xanchor="right", yanchor="bottom",
            font=dict(color=_colour, size=10),
            bgcolor="rgba(0,0,0,0.55)",
        )
        if _neck is not None and not (
            _hi > 0 and (_neck > _hi * 5.0 or _neck < _lo / 5.0)
        ):
            _y_extra.append((_neck, _x0, last_time))
            fig.add_shape(
                type="line", x0=_x0, x1=last_time,
                y0=_neck, y1=_neck,
                line=dict(color=_colour, width=1, dash="dot"),
                xref="x", yref="y",
            )
            fig.add_annotation(
                x=last_time, y=_neck,
                text=f"NECKLINE {_neck:,.1f}", showarrow=False,
                xanchor="right", yanchor="bottom",
                font=dict(color=_colour, size=9),
                bgcolor="rgba(0,0,0,0.55)",
            )
        # Markers on the two tests, when they fall inside the
        # visible window.
        for _peak in ((_pattern.get("peak1") or {}), (_pattern.get("peak2") or {})):
            _pt = _parse_time(_peak.get("time"))
            _pp = _float(_peak.get("price"))
            if _pt is None or _pp is None:
                continue
            if not (first_time <= _pt <= last_time):
                continue
            fig.add_trace(
                go.Scatter(
                    x=[_pt], y=[_pp], mode="markers",
                    marker=dict(
                        symbol="circle", size=11, color=_colour,
                        line=dict(color="#000000", width=1),
                    ),
                    name=_label, showlegend=False,
                    hovertemplate=f"{_label} test %{{y:,.1f}}<extra></extra>",
                )
            )

    # --- Fitted y-axis for the visible window. ---
    # Plotly's autorange spans every trace over all 120 fetched
    # candles (candlesticks + EMA lines + trade markers), which is
    # what made Reset look squished: the recent candles filled
    # only ~15% of the height. Fit to the candles actually in the
    # visible x-range instead, plus 6% padding, and extend the fit
    # only to nearby line prices that cross the visible window
    # (a target just above the recent highs stays on screen; a
    # weekly low hundreds of points away is ignored, so it can
    # never stretch the axis). Explicit ranges also mean the
    # browser's double-click reset restores this same good view.
    _vis_rows = [
        row for row in rows
        if _x_range[0] <= row[0] <= _x_range[1]
    ] or rows
    _vis_lo = min(row[3] for row in _vis_rows)
    _vis_hi = max(row[2] for row in _vis_rows)
    _vis_span = _vis_hi - _vis_lo
    _y_lo, _y_hi = _vis_lo, _vis_hi
    _tol = 0.5 * _vis_span if _vis_span > 0 else 0.0
    for _p, _a, _b in _y_extra:
        if _b < _x_range[0] or _a > _x_range[1]:
            continue  # line does not cross the visible window
        if _vis_lo - _tol <= _p <= _vis_hi + _tol:
            _y_lo = min(_y_lo, _p)
            _y_hi = max(_y_hi, _p)
    _fit_span = _y_hi - _y_lo
    if _fit_span <= 0:
        _fit_span = abs(_y_hi) * 0.001 or 1.0
    _fit_pad = 0.06 * _fit_span
    _y_range = [_y_lo - _fit_pad, _y_hi + _fit_pad]

    # Vertical stretch (TradingView price-axis stretch, driven by
    # the ⇕ buttons under the chart in app.py). Expands the
    # fitted range around its centre so the price stays centred
    # while the scale stretches (>1) or squashes (<1).
    try:
        _stretch = float(y_stretch or 1.0)
    except (TypeError, ValueError):
        _stretch = 1.0
    _stretch = min(3.0, max(0.5, _stretch))
    if _stretch != 1.0:
        _centre = (_y_range[0] + _y_range[1]) / 2.0
        _half = (_y_range[1] - _y_range[0]) / 2.0 * _stretch
        _y_range = [_centre - _half, _centre + _half]

    fig.update_layout(
        title=dict(text=title, font=dict(color=TEXT_COLOUR, size=14)),
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="#121218",
        font=dict(color=TEXT_COLOUR, size=11),
        height=420,
        margin=dict(l=8, r=8, t=40, b=8),
        # dragmode "pan": TradingView-style — dragging the chart
        # pans it (the modebar's Zoom button still gives
        # box-zoom when Andy wants it). uirevision keeps Andy's
        # own wheel-zoom/pan across re-renders while it is
        # unchanged; the dashboard changes it whenever a preset,
        # timeframe or stretch changes, so those still land
        # exactly where asked.
        dragmode="pan",
        **({"uirevision": uirevision} if uirevision else {}),
        xaxis=dict(
            gridcolor=GRID_COLOUR,
            rangeslider=dict(visible=False),
            showspikes=True,
            # Explicit range for every preset, including the
            # fitted default — so Reset and double-click always
            # land on the good view.
            range=_x_range,
        ),
        yaxis=dict(
            gridcolor=GRID_COLOUR,
            tickformat=",.1f",
            side="right",
            # Fitted to the visible candles (see above) — never
            # autorange over the whole fetched window.
            range=_y_range,
        ),
        hovermode="x unified",
        showlegend=False,
    )
    return fig
