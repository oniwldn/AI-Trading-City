"""Nazgûl dashboard lore state: display only, never a trading input."""

from datetime import datetime, timezone

from execution.nazgul_state import nazgul_state

NOW = datetime(2026, 12, 15, 0, 55, tzinfo=timezone.utc)


def test_watch_by_default():
    state = nazgul_state({}, {}, now=NOW)
    assert state["mode"] == "watch"
    assert "NAZGÛL CIRCLING" in state["label"]


def test_open_long_signal_dives_from_long_side():
    summary = {"open_signals": [{
        "signal_id": "SH-test", "variant": "V2.1-A",
        "direction": "LONG", "origin_label": "NYAM LOW",
        "entry": 26090.0, "target": 26290.0,
    }]}
    state = nazgul_state(summary, {}, now=NOW)
    assert state["mode"] == "long"
    assert state["signal_id"] == "SH-test"
    assert "LONG ENTRY" in state["label"]


def test_open_short_signal_dives_from_short_side():
    summary = {"open_signals": [{
        "variant": "V2.1-A", "direction": "SHORT",
        "origin_label": "ASIA HIGH", "entry": 26110.0,
        "target": 25910.0,
    }]}
    assert nazgul_state(summary, {}, now=NOW)["mode"] == "short"


def test_triggered_display_state_counts_as_entry():
    variant_states = {"V2.1-B": {
        "state": "TRIGGERED", "direction": "LONG",
        "trade_plan": {"origin_label": "ASIA LOW", "entry": 26337.7},
    }}
    state = nazgul_state({}, variant_states, now=NOW)
    assert state["mode"] == "long"
    assert "V2.1-B" in state["detail"]


def test_fresh_sweep_flares_eye_without_entry():
    variant_states = {"V2.1-A": {"audit_events": [{
        "reason": "SWEEP_FLAGGED", "direction": "LONG",
        "origin_label": "NYAM LOW",
        "trigger_time": "2026-12-15T00:40:00+00:00",
    }]}}
    state = nazgul_state({}, variant_states, now=NOW)
    assert state["mode"] == "sweep"
    assert "NYAM LOW" in state["label"]
    assert "LOOKING LONG" in state["label"]


def test_stale_sweep_returns_to_watch():
    variant_states = {"V2.1-A": {"audit_events": [{
        "reason": "SWEEP_FLAGGED", "direction": "SHORT",
        "origin_label": "ASIA HIGH",
        "trigger_time": "2026-12-14T22:00:00+00:00",
    }]}}
    assert nazgul_state({}, variant_states, now=NOW)["mode"] == "watch"


def test_open_signal_beats_sweep():
    summary = {"open_signals": [{
        "variant": "V2.1-A", "direction": "SHORT",
        "origin_label": "ASIA HIGH",
    }]}
    variant_states = {"V2.1-A": {"audit_events": [{
        "reason": "SWEEP_FLAGGED", "direction": "LONG",
        "origin_label": "NYAM LOW",
        "trigger_time": "2026-12-15T00:50:00+00:00",
    }]}}
    assert nazgul_state(summary, variant_states, now=NOW)["mode"] == "short"


def test_summary_recent_sweep_flares_without_display_audit():
    summary = {"recent_sweeps": [{
        "direction": "SHORT", "origin_label": "ASIA HIGH",
        "trigger_time": "2026-12-15T00:30:00+00:00",
    }]}
    state = nazgul_state(summary, {}, now=NOW)
    assert state["mode"] == "sweep"
    assert "ASIA HIGH" in state["label"]
    assert "LOOKING SHORT" in state["label"]
