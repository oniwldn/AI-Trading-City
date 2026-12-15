"""Nazgûl dashboard state — display lore only, never a trading input.

Andy's framing (15 Dec 2026): the Eye of Sauron watches the
liquidity battle; the entry is the wraith on the Nazgûl sweeping
in to catch momentum.  This module only translates existing
shadow state into an animation mode for the Mordor scene:

- ``watch``  — no fresh sweep/entry: Nazgûl circles overhead.
- ``sweep``  — a key level was swept + reclaimed recently: the
  Eye flares and the Nazgûl tightens its circle.
- ``long`` / ``short`` — a shadow entry is open (or the display
  evaluation has just triggered): the Nazgûl dives in from the
  long/short side and perches over the city.

Nothing here gates, records or places anything.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

SWEEP_FRESH_MINUTES = 60


def _parse_time(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _entry_state(direction, detail, signal_id=None):
    direction = str(direction or "").upper()
    if direction not in ("LONG", "SHORT"):
        return None
    return {
        "mode": direction.lower(),
        "label": f"{direction} ENTRY — NAZGÛL DIVES",
        "detail": detail,
        "signal_id": signal_id,
    }


def nazgul_state(summary=None, variant_states=None, now=None):
    """Return {mode, label, detail, signal_id} for the scene."""
    summary = summary or {}
    variant_states = variant_states or {}
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    # 1) An open shadow signal is the entry moment: dive + perch.
    for signal in summary.get("open_signals") or []:
        if not isinstance(signal, dict):
            continue
        detail_bits = [
            signal.get("variant"),
            signal.get("origin_label"),
            (f"entry {signal.get('entry'):,.1f}"
             if isinstance(signal.get("entry"), (int, float)) else None),
            (f"target {signal.get('target'):,.1f}"
             if isinstance(signal.get("target"), (int, float)) else None),
        ]
        state = _entry_state(
            signal.get("direction"),
            " · ".join(str(b) for b in detail_bits if b),
            signal_id=signal.get("signal_id"),
        )
        if state:
            return state

    # 2) Display evaluation triggered before the summary catches up.
    for variant, state_row in variant_states.items():
        if not isinstance(state_row, dict):
            continue
        if state_row.get("state") != "TRIGGERED":
            continue
        plan = state_row.get("trade_plan") or {}
        detail_bits = [
            variant,
            plan.get("origin_label")
            or (state_row.get("origin") or {}).get("label"),
            (f"entry {plan.get('entry'):,.1f}"
             if isinstance(plan.get("entry"), (int, float)) else None),
        ]
        state = _entry_state(
            state_row.get("direction") or plan.get("direction"),
            " · ".join(str(b) for b in detail_bits if b),
        )
        if state:
            return state

    # 3) Fresh sweep: Eye flares, Nazgûl tightens its circle.
    fresh_after = now - timedelta(minutes=SWEEP_FRESH_MINUTES)
    sweeps = []
    # Journal sweep flags published in the summary are the
    # primary source; display-evaluation audit is a fallback.
    for event in summary.get("recent_sweeps") or []:
        if not isinstance(event, dict):
            continue
        when = (_parse_time(event.get("trigger_time"))
                or _parse_time(event.get("sweep_time")))
        if when is not None and when >= fresh_after:
            sweeps.append((when, event))
    for state_row in variant_states.values():
        if not isinstance(state_row, dict):
            continue
        for event in state_row.get("audit_events") or []:
            if not isinstance(event, dict):
                continue
            if event.get("reason") != "SWEEP_FLAGGED":
                continue
            when = (_parse_time(event.get("trigger_time"))
                    or _parse_time(event.get("sweep_time")))
            if when is not None and when >= fresh_after:
                sweeps.append((when, event))
    if sweeps:
        _, event = max(sweeps, key=lambda item: item[0])
        origin = event.get("origin_label") or "KEY LEVEL"
        direction = str(event.get("direction") or "").upper()
        looking = f" · LOOKING {direction}" if direction else ""
        return {
            "mode": "sweep",
            "label": f"SWEEP FLAGGED — {origin}{looking}",
            "detail": "Eye flares · Nazgûl hunting the decider",
            "signal_id": None,
        }

    # 4) Default: circling over the battlefield.
    return {
        "mode": "watch",
        "label": "THE EYE WATCHES · NAZGÛL CIRCLING",
        "detail": "Waiting for displacement + 1m retrace failure",
        "signal_id": None,
    }
