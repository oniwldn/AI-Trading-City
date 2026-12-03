# AI Trading City — persistent demo-trade log (GitHub-backed)
#
# PROBLEM (proven live 2026-12-03): the demo-trade CSVs lived only
# in Streamlit Cloud's per-deployment storage. When the app woke
# from sleep the storage reset to 0 trades and DEMO-001 (Nasdaq
# LONG 21:02, closed -1.0R STOP_HIT) vanished from the dashboard.
# Andy chose a fresh start rather than restoring it — but the log
# must never be losable again.
#
# SOLUTION: the GitHub repo itself is the source of truth for the
# two demo logs (data/demo_trades.csv and data/demo_trades_xauusd.csv).
#
#   * STARTUP (read, no secret needed): the app downloads each log
#     from the repo's public raw URL and merges it into the local
#     file. A fresh deploy therefore starts from the last committed
#     log instead of an empty one.
#   * ON EVERY WRITE (needs a token): after demo_trader writes a
#     log locally, a hook pushes the merged log back to the repo
#     through the GitHub Contents API, so the next deploy finds it.
#   * MERGE, never overwrite: local and remote rows are unioned by
#     trade_id (a CLOSED row wins over an OPEN row for the same id),
#     so a push from one session can never wipe a trade recorded by
#     another session, and the two towers stay separate — each hook
#     call pushes only its own file (b577c63c separation kept).
#
# THE ONE THING ANDY MUST ADD: a GitHub token in Streamlit Secrets.
# Without it the app can still READ the committed log (public repo),
# but it cannot WRITE new trades back, so trades recorded between
# pushes are still at risk on a redeploy. Add, in the Streamlit
# Cloud dashboard for this app (Settings -> Secrets):
#
#     GITHUB_TOKEN = "<his fine-grained PAT>"
#
# The same fine-grained PAT already used for pushing code to this
# repo (Contents: Read and write on oniwldn/AI-Trading-City).
# Straight double quotes, as with OANDA_API_TOKEN. Then reboot the
# app. The token is never written to the repo, never logged, and
# never printed — it lives only in Streamlit Secrets.
#
# This module is pure stdlib (urllib) — no new dependency — and
# every function fails soft (returns None/False) so the dashboard
# never breaks because GitHub is unreachable. Demo trading is
# simulation only; nothing here places a real order.

import base64
import csv
import io
import json
import os
import threading
import urllib.error
import urllib.request
from pathlib import Path

GITHUB_OWNER = "oniwldn"
GITHUB_REPO = "AI-Trading-City"
GITHUB_REF = "master"

DEMO_LOG_FILES = ("demo_trades.csv", "demo_trades_xauusd.csv")

_PUSH_LOCK = threading.Lock()
_TIMEOUT_SECS = 15


# ============================================================
# TOKEN
# ============================================================

def get_github_token():
    """GitHub token for log writes, or None.

    Read from Streamlit Secrets (GITHUB_TOKEN) when running in the
    app, else from the GITHUB_TOKEN environment variable (local
    runs / tests). Never raises — returns None when absent.
    """
    try:
        import streamlit as st  # lazy: this module is stdlib-only

        try:
            token = st.secrets.get("GITHUB_TOKEN")
        except Exception:
            token = None
        if token:
            return str(token).strip() or None
    except Exception:
        pass
    token = os.environ.get("GITHUB_TOKEN")
    return str(token).strip() or None if token else None


# ============================================================
# LOW-LEVEL GITHUB CALLS (urllib, no new dependency)
# ============================================================

def _http_get_json(url, token=None):
    """GET a GitHub API URL; return (status, parsed JSON or None)."""
    request = urllib.request.Request(url)
    request.add_header("Accept", "application/vnd.github+json")
    request.add_header("User-Agent", "ai-trading-city-demo-log")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(
            request, timeout=_TIMEOUT_SECS
        ) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as err:
        return err.code, None
    except Exception:
        return None, None


def _http_put_json(url, payload, token):
    """PUT a GitHub API URL; return (status, parsed JSON or None)."""
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="PUT")
    request.add_header("Accept", "application/vnd.github+json")
    request.add_header("Content-Type", "application/json")
    request.add_header("User-Agent", "ai-trading-city-demo-log")
    request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(
            request, timeout=_TIMEOUT_SECS
        ) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as err:
        return err.code, None
    except Exception:
        return None, None


# ============================================================
# READ: fetch a log from the public repo (no token needed)
# ============================================================

def fetch_remote_csv(remote_path, token=None):
    """Download a CSV log from the repo; return its text or None.

    Reads the public raw URL, so it works with no token at all.
    Returns None when the file does not exist yet (404) or the
    fetch fails — the caller treats that as 'no remote log'.
    """
    url = (
        f"https://raw.githubusercontent.com/{GITHUB_OWNER}/"
        f"{GITHUB_REPO}/{GITHUB_REF}/{remote_path}"
    )
    request = urllib.request.Request(url)
    request.add_header("User-Agent", "ai-trading-city-demo-log")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(
            request, timeout=_TIMEOUT_SECS
        ) as response:
            return response.read().decode("utf-8")
    except Exception:
        return None


# ============================================================
# MERGE: union of two CSV texts by trade_id (never overwrite)
# ============================================================

def _parse_csv(text):
    """Parse CSV text -> (fieldnames, [rows]); [] when empty."""
    if not text or not text.strip():
        return [], []
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        return [], []
    return list(reader.fieldnames), [
        {field: (row.get(field) or "") for field in reader.fieldnames}
        for row in reader
    ]


def merge_csv_texts(local_text, remote_text):
    """Union local + remote rows by trade_id.

    A CLOSED row wins over an OPEN row for the same trade_id
    (the close is the newer fact); otherwise the remote row wins
    ties. Rows unique to either side are kept. Sorted by
    opened_at_utc, then trade_id, so the log stays in order.
    """
    local_fields, local_rows = _parse_csv(local_text)
    remote_fields, remote_rows = _parse_csv(remote_text)

    fieldnames = list(local_fields)
    for field in remote_fields:
        if field not in fieldnames:
            fieldnames.append(field)
    if not fieldnames:
        return ""

    def _closed_rank(row):
        return 1 if str(row.get("status") or "").startswith("CLOSED") else 0

    merged = {}
    for row in local_rows + remote_rows:
        trade_id = str(row.get("trade_id") or "").strip()
        if not trade_id:
            continue
        existing = merged.get(trade_id)
        if existing is None:
            merged[trade_id] = row
        elif _closed_rank(row) > _closed_rank(existing):
            merged[trade_id] = row
        elif _closed_rank(row) == _closed_rank(existing):
            # Same state: keep the row that carries more facts
            # (e.g. a close price / outcome) — remote is the
            # already-pushed copy, so it wins ties.
            merged[trade_id] = row

    rows = sorted(
        merged.values(),
        key=lambda r: (
            str(r.get("opened_at_utc") or ""),
            str(r.get("trade_id") or ""),
        ),
    )
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {field: row.get(field, "") for field in fieldnames}
        )
    return buffer.getvalue()


# ============================================================
# SYNC: startup — restore the local log from the repo
# ============================================================

def sync_log_from_github(local_path, remote_path, token=None):
    """Merge the repo copy of a log into the local file.

    Runs once per app process, before any tower renders. The
    local file is the one demo_trader reads, so after this the
    dashboard shows the trades already committed — a fresh deploy
    starts from the last saved log, not an empty one.

    Returns {"status": ..., "rows": n} where status is one of:
    "synced" (remote merged in), "up-to-date", "no-remote"
    (file not in the repo yet — fresh start, nothing to restore),
    or "error" (fetch failed; local log left untouched).
    """
    local_path = Path(local_path)
    try:
        remote_text = fetch_remote_csv(remote_path, token=token)
    except Exception:
        return {"status": "error", "rows": 0}
    if remote_text is None:
        return {"status": "no-remote", "rows": 0}

    local_text = ""
    if local_path.exists():
        try:
            local_text = local_path.read_text(encoding="utf-8")
        except Exception:
            local_text = ""
    merged = merge_csv_texts(local_text, remote_text)
    _, merged_rows = _parse_csv(merged)
    if merged != local_text:
        try:
            local_path.parent.mkdir(parents=True, exist_ok=True)
            local_path.write_text(merged, encoding="utf-8")
        except Exception:
            return {"status": "error", "rows": len(merged_rows)}
        return {"status": "synced", "rows": len(merged_rows)}
    return {"status": "up-to-date", "rows": len(merged_rows)}


# ============================================================
# PUSH: after a local write — save the log back to the repo
# ============================================================

def push_log_to_github(local_path, remote_path, token, message=None):
    """Push the local log file to the repo (Contents API).

    Merges the repo copy in first, so a concurrent push from
    another session can never wipe a trade. Retries once on a
    sha conflict (409). Returns (True, detail) on success,
    (False, detail) otherwise. Never raises.
    """
    if not token:
        return False, "no GitHub token configured"
    local_path = Path(local_path)
    if not local_path.exists():
        return False, "local log file does not exist"
    try:
        local_text = local_path.read_text(encoding="utf-8")
    except Exception as exc:
        return False, f"cannot read local log: {exc}"

    contents_url = (
        f"https://api.github.com/repos/{GITHUB_OWNER}/"
        f"{GITHUB_REPO}/contents/{remote_path}"
    )

    with _PUSH_LOCK:
        for attempt in range(2):
            try:
                remote_text = fetch_remote_csv(
                    remote_path, token=token
                )
            except Exception:
                remote_text = None
            merged = merge_csv_texts(local_text, remote_text or "")
            if remote_text is not None and merged == remote_text:
                return True, "already up to date on GitHub"

            status, current = _http_get_json(contents_url, token=token)
            sha = None
            if status == 200 and current:
                sha = current.get("sha")
            elif status not in (200, 404):
                return False, f"GitHub read failed (HTTP {status})"

            payload = {
                "message": message
                or f"Demo log update: {remote_path}",
                "content": base64.b64encode(
                    merged.encode("utf-8")
                ).decode("ascii"),
                "branch": GITHUB_REF,
            }
            if sha:
                payload["sha"] = sha
            status, _ = _http_put_json(contents_url, payload, token)
            if status in (200, 201):
                return True, "pushed to GitHub"
            if status == 409 and attempt == 0:
                continue  # sha moved under us — refetch and retry
            return False, f"GitHub write failed (HTTP {status})"
    return False, "GitHub write failed after retry"


# ============================================================
# ONE-SHOT: sync both towers' logs (called once per process)
# ============================================================

def ensure_persistent_logs(project_root, token=None):
    """Sync both demo logs from the repo; return per-file status."""
    project_root = Path(project_root)
    results = {}
    for name in DEMO_LOG_FILES:
        results[name] = sync_log_from_github(
            project_root / "data" / name,
            f"data/{name}",
            token=token,
        )
    return results
