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

from execution import shadow_journal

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
        "open_signals": open_rows,
        "recent_signals": list(reversed(recent)),
        "recent_sweeps": recent_sweeps,
        "near_miss_counts": dict(near_miss.most_common(20)),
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
            due = (force or signature != state.get("signature")
                   or bool(summary.get("open_signals")))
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
