"""Compact shadow summary published to the repo for the dashboard.

The shadow journal lives on the VM; the Mordor dashboard runs on
Streamlit Cloud and cannot read it.  After in-session polls the
evaluator publishes ``data/shadow_summary.json`` to the repo via
the registered custom.github helper (credential surrogate — no
token in code, arguments or logs), throttled to at most one push
per 15 minutes unless signal/outcome/near-miss counts changed.

Summary contents are display-only measurements: per-variant
counts/W-L/R, open shadow signals, recent signals with factor
tags, near-miss gate counts, last poll time, factor bucket
splits.  No secrets, no orders, no demo trades.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from execution import shadow_journal, sim_account

REPO_SLUG = "oniwldn/AI-Trading-City"
REMOTE_PATH = "data/shadow_summary.json"
TICK_REMOTE_PATH = "data/live_tick.json"
DEFAULT_HELPER = "~/workspace/custom-connectors/custom.github/bin/github.py"
PUBLISH_INTERVAL_SECONDS = 900
VARIANT_ORDER = ("V2.1-A", "V2.1-B", "V2.1-B2", "V2.1-C", "V2.1-D", "V2.1-E", "V2.1-F", "V2.1-G")


def _round(value, digits=3):
    return round(value, digits) if isinstance(value, (int, float)) else value


def _signal_row(signal, outcome=None):
    row = {
        "signal_id": signal.get("signal_id"),
        "variant": signal.get("variant"),
        "direction": signal.get("direction"),
        "opened_at": signal.get("opened_at") or signal.get("trigger_time"),
        "trigger_time": signal.get("trigger_time"),
        "session": signal.get("session"),
        "entry": _round(signal.get("entry"), 2),
        "stop": _round(signal.get("stop"), 2),
        "target": _round(signal.get("target"), 2),
        "planned_rr": _round(signal.get("planned_rr"), 2),
        "origin_label": signal.get("origin_label"),
        "dol_label": signal.get("dol_label"),
        "dol_price": _round(signal.get("dol_price"), 2),
        "labels": list(signal.get("labels") or []),
        "retroactive": "SR_RETROACTIVE_FILL" in (signal.get("labels") or []),
        "original_stop": _round(signal.get("stop"), 2),
        "active_stop": _round(signal.get("active_stop"), 2),
        "hybrid_lock_floor_r": signal.get("hybrid_lock_floor_r"),
        "eq_partial_price": _round(signal.get("eq_partial_price"), 2),
        "eq_partial_label": signal.get("eq_partial_label"),
        "eq_partial_fraction": signal.get("eq_partial_fraction"),
        "entry_model": signal.get("entry_model") or (
            (signal.get("factor_metrics") or {}).get(
                "entry_model") or {}).get("model"),
        "pd_eq_bias": signal.get("pd_eq_bias") or (
            (signal.get("factor_metrics") or {}).get(
                "pd_eq") or {}).get("bias"),
        "pd_eq_aligned": signal.get("pd_eq_aligned"),
        # H16-H18 tags (13 Dec video blend; display only).
        "stacked_dol_count": (
            (signal.get("factor_metrics") or {}).get(
                "stacked_dol") or {}).get("stacked_count"),
        "macro_window": (
            (signal.get("factor_metrics") or {}).get(
                "macro_window") or {}).get("window"),
        "premium_discount": (
            (signal.get("factor_metrics") or {}).get(
                "premium_discount") or {}).get("location"),
        # Brad sub-fields (13 Dec; display only).
        "bos_confirmed": (
            (signal.get("factor_metrics") or {}).get(
                "bos_confirmation") or {}).get("bos_confirmed"),
        "zone_fresh": (
            (signal.get("factor_metrics") or {}).get(
                "zone") or {}).get("fresh"),
        "target_classification": (
            (signal.get("factor_metrics") or {}).get(
                "stacked_dol") or {}).get("target_classification"),
    }
    if outcome is not None:
        row["outcome_r"] = _round(outcome.get("outcome_r"), 3)
        row["closed_at"] = outcome.get("closed_at")
        row["would_have_reached_dol"] = bool(
            outcome.get("would_have_reached_dol"))
    return row


def _dashboard_block(records, signals, outcomes, now, poll_status,
                     last_poll_at, log_path):
    """Command-centre payload (Andy 24 Dec 2026): agents, equity
    curves, pending limits, bias/regime, feed health, recent
    outcomes. Display only, derived from journal + city-now."""
    # Equity curves: forward only (exclude retroactive/research),
    # corrections supersede originals.
    # Corrections supersede originals via effective_records
    # (corrected_outcome_r, not outcome_r -- reading the raw
    # correction record dropped corrected trades entirely,
    # Andy audit 24 Dec v8).
    eff_outcomes = {
        r.get("signal_id"): r
        for r in shadow_journal.effective_records(records)
        if r.get("record_type") == "outcome"}
    corrected = {}
    sig_by_id = {s.get("signal_id"): s for s in signals}
    curves = {v: [[None, 50000.0]] for v in VARIANT_ORDER}
    running = {v: 50000.0 for v in VARIANT_ORDER}
    recent_outcomes = []
    closed_rows = []
    for sid, outcome in outcomes.items():
        sig = sig_by_id.get(sid) or {}
        variant = sig.get("variant") or outcome.get("variant")
        labels = sig.get("labels") or []
        if variant not in curves or "SR_RETROACTIVE_FILL" in labels:
            continue
        eff = eff_outcomes.get(sid, outcome)
        r_val = eff.get("outcome_r")
        if not isinstance(r_val, (int, float)):
            continue
        closed_at = eff.get("closed_at") or outcome.get("closed_at")
        closed_rows.append((str(closed_at or ""), variant, sig, eff,
                            r_val))
    for closed_at, variant, sig, eff, r_val in sorted(closed_rows, key=lambda x: (x[0], x[1])):
        running[variant] = round(running[variant] + r_val * 500.0, 2)
        curves[variant].append([closed_at, running[variant]])
        recent_outcomes.append({
            "variant": variant, "direction": sig.get("direction"),
            "entry": _round(sig.get("entry"), 2),
            "origin_label": sig.get("origin_label"),
            "outcome_r": _round(r_val, 3),
            "pnl_dollars": _round(r_val * 500.0, 2),
            "exit_reason": eff.get("exit_reason")
                or eff.get("close_reason") or eff.get("reason"),
            "closed_at": closed_at,
        })
    # --- v3 detail (Andy 24 Dec): stats/leaderboard/log/sessions ---
    from collections import defaultdict as _dd
    stats = {}
    session_pnl = _dd(lambda: {"trades":0,"r":0.0,"pnl":0.0,"wins":0})
    trade_log = []
    for closed_at, variant, sig, eff, r_val in sorted(closed_rows, key=lambda x: (x[0], x[1])):
        st = stats.setdefault(variant, {"rs":[]})
        st["rs"].append(r_val)
        sess = sig.get("session") or eff.get("session") or "UNTAGGED"
        sp = session_pnl[str(sess)]
        sp["trades"] += 1; sp["r"] = round(sp["r"]+r_val,3)
        sp["pnl"] = round(sp["pnl"]+r_val*500.0,2)
        sp["wins"] += 1 if r_val > 0 else 0
        trade_log.append({
            "variant": variant, "direction": sig.get("direction"),
            "session": sess, "origin_label": sig.get("origin_label"),
            "entry": _round(sig.get("entry"),2),
            "exit_price": _round(eff.get("exit_price"),2),
            "stop": _round(sig.get("stop"),2),
            "target": _round(sig.get("target"),2),
            "planned_rr": _round(sig.get("planned_rr"),2),
            "outcome_r": _round(r_val,3),
            "pnl_dollars": _round(r_val*500.0,2),
            "exit_reason": eff.get("exit_reason") or eff.get("close_reason") or eff.get("reason"),
            "opened_at": sig.get("opened_at") or sig.get("trigger_time"),
            "closed_at": closed_at,
            "hold_minutes": eff.get("hold_minutes"),
            "mfe_r": _round(eff.get("mfe_r"),2),
            "mae_r": _round(eff.get("mae_r"),2),
        })
    variant_stats = {}
    for v in VARIANT_ORDER:
        rs = (stats.get(v) or {}).get("rs") or []
        wins = [r for r in rs if r > 0]; losses = [r for r in rs if r < 0]
        scratches = [r for r in rs if r == 0]
        gross_w = sum(wins); gross_l = abs(sum(losses))
        variant_stats[v] = {
            "closed": len(rs), "wins": len(wins), "losses": len(losses),
            "scratches": len(scratches),
            "win_rate": _round(len(wins)/len(rs),4) if rs else None,
            "profit_factor": _round(gross_w/gross_l,3) if gross_l else None,
            "avg_r": _round(sum(rs)/len(rs),3) if rs else None,
            "avg_win_r": _round(gross_w/len(wins),3) if wins else None,
            "avg_loss_r": _round(-gross_l/len(losses),3) if losses else None,
            "best_r": _round(max(rs),3) if rs else None,
            "worst_r": _round(min(rs),3) if rs else None,
            "total_r": _round(sum(rs),3),
            "pnl_dollars": _round(sum(rs)*500.0,2),
        }
    leaderboard = sorted(
        ({"variant": v, **variant_stats[v]} for v in VARIANT_ORDER),
        key=lambda d: d["pnl_dollars"], reverse=True)
    # city-now snapshot (pending/bias/regime/feed) if beside journal
    city = {}
    try:
        city_path = Path(log_path).resolve().parent / "city-now.json"
        if city_path.exists():
            city = json.loads(city_path.read_text(encoding="utf-8"))
    except Exception:
        city = {}
    research = city.get("research_team") or {}
    regime = research.get("regime") or {}
    profile = city.get("market_profile_prior_session") or {}
    pending = []
    for row in (city.get("pending_limits") or [])[:24]:
        pending.append({
            "variant": row.get("variant"),
            "direction": row.get("direction"),
            "level": row.get("level"),
            "limit_price": _round(row.get("limit_price"), 2),
            "stop": _round(row.get("stop"), 2),
            "target": _round(row.get("target"), 2),
            "planned_rr": _round(row.get("planned_rr"), 2),
            "eq_targets": row.get("eq_targets"),
            "detail": row.get("detail"),
        })
    bias = city.get("session_bias_score")
    agents = [
        {"name": "EYE · FEED POLL", "kind": "LIVE POLL", "role": "tick-driven evaluator · 5s in stream window",
         "status": poll_status or city.get("poll_status") or "—",
         "detail": f"last poll {last_poll_at or city.get('written_at_brisbane') or '—'}"},
        {"name": "GUARDIAN", "kind": "SCHEDULED", "role": "Asia/London/NY pre-session checks (cron, not always-on)",
         "status": "SCHEDULED",
         "detail": "08:50 / 17:50 / 00:35 Brisbane, silent unless wrong"},
        {"name": "SCANNER · S/R LIMITS", "kind": "ENGINE RULE", "role": "resting limits at key levels (in evaluator)",
         "status": f"{len(pending)} ARMED",
         "detail": "EQ direction + bias disarm"},
        {"name": "RESEARCH TEAM", "kind": "LOGGING CODE", "role": "regime/approach/gap tags (not separate agents)",
         "status": "LOGGING",
         "detail": (research.get("phase_tag") or "+research-team-logging") + f" · {len(trade_log)} forward closes scored"},
        {"name": "SIZER", "kind": "RULE", "role": "simulated live A$50k per tower",
         "status": "A$500 / 1R", "detail": "1% risk, no prop rules"},
        {"name": "LOGGER", "kind": "JOURNAL", "role": "shadow journal",
         "status": f"{len(signals)} SIGNALS",
         "detail": f"{len(outcomes)} outcomes recorded"},
        {"name": "EXECUTOR", "kind": "OFF", "role": "orders",
         "status": "MORDOR OFF", "detail": "shadow only, no trades placed"},
    ]
    _info_reasons = {"SWEEP_FLAGGED", "SR_LIMIT_PENDING",
                     "F_ANTICIPATORY_PENDING", "R8_WAITING_RESWEEP",
                     "R8_SETUP_PENDING", "MARKET_CLOSED"}
    _audit_reasons = [r.get("reason") for r in records
                      if r.get("record_type") == "invalidation"]
    audit_counts = {
        "audit_total": len(_audit_reasons),
        "blocked_gate": sum(1 for r in _audit_reasons
                            if r not in _info_reasons),
        "informational": sum(1 for r in _audit_reasons
                             if r in _info_reasons),
    }
    # Open trades enriched with resolver active stop from
    # city-now (hybrid floors), retroactive + EQ partial.
    _city_open = {r.get("signal_id"): r
                  for r in (city.get("open_shadow_trades") or [])}
    open_enriched = []
    for sig in signals:
        if sig.get("signal_id") in outcomes:
            continue
        row = _signal_row(sig)
        co = _city_open.get(sig.get("signal_id")) or {}
        if co.get("active_stop") is not None:
            row["active_stop"] = _round(co.get("active_stop"), 2)
        row["hybrid_lock_floor_r"] = co.get("hybrid_lock_floor_r")
        row["eq_partial_taken"] = co.get("eq_partial_taken")
        open_enriched.append(row)
    # Engine PD levels (pending eq_targets) beat profile
    # prior-session levels, which differed by ~0.4pt.
    _eqt = next((p.get("eq_targets") for p in pending
                 if p.get("eq_targets")), None) or {}

    # Thinking panel (Andy 26 Dec): why armed / why blocked,
    # latest deduped audit reasons with plan detail.
    _seen=set(); thinking=[]
    for r in reversed(records):
        if r.get("record_type")!="invalidation": continue
        reason=r.get("reason")
        if reason in ("SWEEP_FLAGGED",): continue
        # ARMED rows (inserted from pending below) already state
        # resting limits; pending flags are duplicates (28 Dec).
        if pending and reason in ("SR_LIMIT_PENDING",
                                  "F_ANTICIPATORY_PENDING"):
            continue
        key=(r.get("variant"),reason,r.get("origin_label"))
        if key in _seen: continue
        _seen.add(key)
        thinking.append({"variant":r.get("variant"),"reason":reason,
          "direction":r.get("direction"),"level":r.get("origin_label"),
          "entry":_round(r.get("entry"),2),"detail":str(r.get("detail") or "")[:220],
          "at":r.get("trigger_time") or r.get("logged_at") or r.get("timestamp")})
        if len(thinking)>=14: break
    for p_ in pending:
        thinking.insert(0,{"variant":p_.get("variant"),"reason":"ARMED",
          "direction":p_.get("direction"),"level":p_.get("level"),
          "entry":p_.get("limit_price"),
          "detail":str(p_.get("detail") or "resting limit at key level")[:220],"at":None})
    return {
        "chart_map": city.get("chart_map"),
        "thinking": thinking[:18],
        "build_marker": "eye-phone-readable-2026-12-28-v11",
        "audit_counts": audit_counts,
        "open_signals": open_enriched,
        "agents": agents,
        "equity_curves_aud": curves,
        "recent_outcomes": list(reversed(recent_outcomes[-15:])),
        "pending_limits": pending,
        "bias": {
            "session_bias_score": bias,
            "sub_session": city.get("sub_session"),
            "session": city.get("session"),
            "ema_trend": (city.get("bigbeluga_ema_trend") or {}).get("trend"),
            "pdh": _eqt.get("pdh") or profile.get("pdh"),
            "pdl": _eqt.get("pdl") or profile.get("pdl"),
            "pd_eq": _eqt.get("pd_eq") or profile.get("pd_eq"),
            "levels_source": ("engine PD levels" if _eqt else
                              "prior-session profile"),
            "profile_pdh": profile.get("pdh"),
            "poc": profile.get("poc"), "vah": profile.get("vah"), "val": profile.get("val"),
            "price_vs_value": profile.get("price_vs_value"),
        },
        "regime": {
            "composite": regime.get("composite"),
            "vol_bucket": regime.get("vol_bucket"),
            "vol_ratio": regime.get("vol_ratio"),
            "adx14_d": regime.get("adx14_d"),
            "atr14_15m": regime.get("atr14_15m"),
            "asia_bucket": (research.get("asia_daytype") or {}).get("asia_bucket"),
            "gap_tag": (research.get("gap") or {}).get("gap_tag"),
        },
        "feed": {
            "poll_status": poll_status or city.get("poll_status"),
            "last_poll_at": last_poll_at,
            "cadence": "tick-driven eval 5s in stream window (~52s on / ~8s reconnect) · publish \u226430s",
            "written_at_brisbane": city.get("written_at_brisbane"),
            "bid": (city.get("price") or {}).get("bid"),
            "ask": (city.get("price") or {}).get("ask"),
            "spread": _round((city.get("price") or {}).get("spread"),2),
            "source": (city.get("price") or {}).get("source"),
            "latest_5m": city.get("latest_5m_candle"),
        },
        "variant_stats": variant_stats,
        "leaderboard": leaderboard,
        "session_pnl": dict(session_pnl),
        "trade_log": list(reversed(trade_log[-30:])),
    }


def build_summary(log_path=shadow_journal.DEFAULT_SHADOW_LOG,
                  last_poll_at=None, poll_status=None, now=None,
                  live_price=None):
    """Build the compact dashboard summary from the shadow journal."""
    now = now or datetime.now(timezone.utc)
    records = shadow_journal.read_records(log_path)
    signals = [r for r in records if r.get("record_type") == "signal"]
    outcomes = {
        r.get("signal_id"): r for r in records
        if r.get("record_type") == "outcome"
    }
    invalidations = [
        r for r in records if r.get("record_type") == "invalidation"
    ]
    raw = shadow_journal.summarise(log_path)

    variants = {}
    for variant in VARIANT_ORDER:
        bucket = (raw.get("variants") or {}).get(variant) or {}
        closed = bucket.get("closed") or 0
        wins = bucket.get("wins") or 0
        variants[variant] = {
            "signals": sum(1 for s in signals
                           if s.get("variant") == variant),
            "open": sum(1 for s in signals
                        if s.get("variant") == variant
                        and s.get("signal_id") not in outcomes),
            "closed": closed,
            "wins": wins,
            "losses": closed - wins,
            "win_rate": _round(bucket.get("win_rate"), 4),
            "total_r": _round(bucket.get("total_r") or 0.0, 3),
            "expectancy_r": _round(bucket.get("expectancy_r"), 3),
            "reached_dol": bucket.get("reached_dol") or 0,
            "directions": bucket.get("directions") or {},
            "labels": bucket.get("labels") or {},
            "factors": bucket.get("factors") or {},
        }

    open_rows = [
        _signal_row(s) for s in signals
        if s.get("signal_id") not in outcomes
    ]
    recent = [
        _signal_row(s, outcomes.get(s.get("signal_id")))
        for s in signals[-20:]
    ]
    near_miss = Counter()
    for event in invalidations:
        reason = event.get("reason") or event.get("invalid_reason") \
            or "UNKNOWN"
        near_miss[str(reason)] += 1

    # Recent sweep flags (deduped across variants) so the
    # dashboard Nazgûl overlay flares on the journal's actual
    # flags, not the display evaluation (Andy, 15 Dec 2026).
    recent_sweeps = []
    seen_sweeps = set()
    for event in reversed(invalidations):
        if event.get("reason") != "SWEEP_FLAGGED":
            continue
        key = (event.get("direction"), event.get("origin_label"),
               event.get("trigger_time") or event.get("sweep_time"))
        if key in seen_sweeps:
            continue
        seen_sweeps.add(key)
        recent_sweeps.append({
            "direction": event.get("direction"),
            "origin_label": event.get("origin_label"),
            "origin_price": _round(event.get("origin_price"), 2),
            "sweep_time": event.get("sweep_time"),
            "trigger_time": event.get("trigger_time"),
        })
        if len(recent_sweeps) >= 12:
            break

    return {
        "schema_version": 1,
        "generated_at": now.isoformat(),
        "last_poll_at": last_poll_at,
        "poll_status": poll_status,
        "shadow_on": True,
        "live_price": live_price,
        "variants": variants,
        "sim_account": sim_account.account_block(records, now=now),
        "open_signals": open_rows,
        "recent_signals": list(reversed(recent)),
        "recent_sweeps": recent_sweeps,
        "near_miss_counts": dict(near_miss.most_common(20)),
        "dashboard": _dashboard_block(
            records, signals, outcomes, now, poll_status,
            last_poll_at, log_path),
        "counts": {
            "signals": len(signals),
            "outcomes": len(outcomes),
            "near_miss": len(invalidations),
            "open": len(open_rows),
        },
    }


def _counts_signature(summary):
    counts = summary.get("counts") or {}
    return (counts.get("signals"), counts.get("outcomes"),
            counts.get("near_miss"))


def _helper_path():
    return os.path.expanduser(os.environ.get("GITHUB_HELPER", DEFAULT_HELPER))


def _run_helper(method, path, body=None):
    cmd = [sys.executable, _helper_path(), method, path]
    tmp = None
    try:
        if body is not None:
            tmp = tempfile.NamedTemporaryFile(
                "w", suffix=".json", delete=False)
            json.dump(body, tmp)
            tmp.close()
            cmd.append(tmp.name)
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=60)
        if proc.returncode != 0:
            raise RuntimeError(
                f"github helper {method} rc={proc.returncode} "
                f"{proc.stderr.strip()[:200]}")
        return json.loads(proc.stdout) if proc.stdout.strip() else {}
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp.name)
            except OSError:
                pass


def publish_json(payload, remote_path, message, helper_runner=None):
    """PUT a JSON file to the repo via the GitHub helper.

    Returns (ok, detail).  Never raises.
    """
    run = helper_runner or _run_helper
    content = json.dumps(payload, indent=1, sort_keys=True) + "\n"
    try:
        sha = None
        try:
            existing = run(
                "get", f"/repos/{REPO_SLUG}/contents/{remote_path}")
            sha = (existing or {}).get("sha")
            remote_b64 = (existing or {}).get("content") or ""
            remote_text = base64.b64decode(
                remote_b64.replace("\n", "")).decode("utf-8", "replace")
            if remote_text == content:
                return True, "already up to date"
        except Exception:
            sha = None  # file may not exist yet; PUT creates it
        body = {
            "message": message,
            "content": base64.b64encode(
                content.encode("utf-8")).decode("ascii"),
            "branch": "master",
        }
        if sha:
            body["sha"] = sha
        run("put", f"/repos/{REPO_SLUG}/contents/{remote_path}", body)
        return True, "published"
    except Exception as exc:  # dashboard freshness must never break polling
        return False, str(exc)[:200]


def publish_summary(summary, helper_runner=None):
    return publish_json(
        summary, REMOTE_PATH,
        "Shadow summary update: data/shadow_summary.json",
        helper_runner=helper_runner)


def _clean_price_history(price_history, cap=240):
    """[[epoch, close], ...] sanitised for the lite chart."""
    rows = []
    for row in price_history or []:
        try:
            ts, close = row[0], row[1]
        except (TypeError, IndexError):
            continue
        if isinstance(ts, (int, float)) and \
                isinstance(close, (int, float)):
            rows.append([int(ts), round(float(close), 2)])
    rows.sort(key=lambda r: r[0])
    return rows[-cap:]


def build_live_tick(log_path=shadow_journal.DEFAULT_SHADOW_LOG,
                    live_price=None, now=None, price_history=None):
    """Small live-tick payload the scene JS polls (Andy, 17 Dec).

    Published about once a minute while a shadow trade is open so
    the live trade banner + tower interior update in place without
    a page refresh.  Display only; no secrets, no orders.
    """
    now = now or datetime.now(timezone.utc)
    records = shadow_journal.read_records(log_path)
    outcomes = {r.get("signal_id") for r in records
                if r.get("record_type") == "outcome"}
    open_rows = [
        _signal_row(r) for r in records
        if r.get("record_type") == "signal"
        and r.get("signal_id") not in outcomes]
    recent = [r for r in records if r.get("record_type") == "signal"]
    outcome_rows = {
        r.get("signal_id"): r for r in records
        if r.get("record_type") == "outcome"}
    last_closed = None
    for signal in reversed(recent):
        outcome = outcome_rows.get(signal.get("signal_id"))
        if outcome is not None:
            last_closed = _signal_row(signal, outcome)
            break
    return {
        "schema_version": 1,
        "generated_at": now.isoformat(),
        "live_price": live_price,
        "price_history": _clean_price_history(price_history),
        "open_signals": open_rows,
        "last_closed_signal": last_closed,
    }


def publish_live_tick(tick, helper_runner=None):
    return publish_json(
        tick, TICK_REMOTE_PATH,
        "Live tick update: data/live_tick.json",
        helper_runner=helper_runner)


class SummaryPublisher:
    """Throttled publisher: max 1 push/15min unless counts changed."""

    def __init__(self, log_path=shadow_journal.DEFAULT_SHADOW_LOG,
                 state_path=None, publish_fn=None,
                 interval_seconds=PUBLISH_INTERVAL_SECONDS):
        self.log_path = Path(log_path)
        self.state_path = Path(state_path) if state_path else \
            self.log_path.with_suffix(".summary_state.json")
        self.publish_fn = publish_fn or publish_summary
        self.interval_seconds = interval_seconds

    def _read_state(self):
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _write_state(self, state):
        try:
            self.state_path.write_text(
                json.dumps(state), encoding="utf-8")
        except Exception:
            pass

    def maybe_publish(self, poll_status=None, now=None, force=False,
                      live_price=None):
        """Publish if due.  Returns (published, detail).  Never raises."""
        now = now or datetime.now(timezone.utc)
        try:
            summary = build_summary(
                self.log_path, last_poll_at=now.isoformat(),
                poll_status=poll_status, now=now,
                live_price=live_price)
            state = self._read_state()
            signature = list(_counts_signature(summary))
            last_at = state.get("last_published_at")
            # Publish every poll (Andy audit 24 Dec): price/
            # bias/pending must not sit up to 15min stale
            # when flat. Build already ran every poll.
            due = True
            if not due and last_at:
                try:
                    elapsed = (now - datetime.fromisoformat(
                        last_at)).total_seconds()
                    due = elapsed >= self.interval_seconds
                except Exception:
                    due = True
            if not due:
                return False, "throttled"
            ok, detail = self.publish_fn(summary)
            if ok:
                self._write_state({
                    "last_published_at": now.isoformat(),
                    "signature": signature,
                })
            return ok, detail
        except Exception as exc:
            return False, str(exc)[:200]
