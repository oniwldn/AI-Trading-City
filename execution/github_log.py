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
#     through the GitHub Contents API — synchronously, with retries
#     on ANY failure and a read-back verification that the trade is
#     actually in the repo before success is reported. A failed push
#     is surfaced visibly in the app and retried on the next render,
#     never swallowed silently. (2026-12-03: the old fire-and-forget
#     daemon-thread push lost the Nasdaq SHORT at 23:01 while the
#     gold LONG landed one second later — a transient failure the
#     code never retried, never verified and never logged.)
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
import time
import urllib.error
import urllib.request
from pathlib import Path

GITHUB_OWNER = "oniwldn"
GITHUB_REPO = "AI-Trading-City"
GITHUB_REF = "master"

DEMO_LOG_FILES = ("demo_trades.csv", "demo_trades_xauusd.csv")

_PUSH_LOCK = threading.Lock()
_TIMEOUT_SECS = 15
# Push budget (2026-12-03 fix): pushes are synchronous and verified,
# so each attempt gets its own short timeout and the whole push is
# bounded — a GitHub outage stalls one render for ~30s at most, and
# only on a trade open/close, never on an ordinary refresh.
_PUSH_TIMEOUT_SECS = 10
_PUSH_MAX_ATTEMPTS = 3
_PUSH_BACKOFF_SECS = (1, 2)


def _rows_by_id(text):
    """trade_id -> row for a CSV text ({} when empty)."""
    _, rows = _parse_csv(text)
    out = {}
    for row in rows:
        trade_id = str(row.get("trade_id") or "").strip()
        if trade_id:
            out[trade_id] = row
    return out


def _closed_rank_for(row):
    return 1 if str(row.get("status") or "").startswith("CLOSED") else 0


def _remote_covers(local_rows, remote_rows):
    """True when every local trade is in the remote log at least as
    advanced (a local CLOSED row needs a remote CLOSED row).

    This is the up-to-date / verification check. It compares parsed
    rows, never raw strings: the old string comparison could report
    "already up to date" while pushing nothing (2026-12-03: a local
    file read mid-truncate came back empty, merged to exactly the
    remote text, and the push returned success having pushed
    nothing — the Nasdaq SHORT was lost that way).
    """
    for trade_id, local in local_rows.items():
        remote = remote_rows.get(trade_id)
        if remote is None:
            return False
        if _closed_rank_for(local) > _closed_rank_for(remote):
            return False
    return True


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

def _http_get_json(url, token=None, timeout=_TIMEOUT_SECS):
    """GET a GitHub API URL; return (status, parsed JSON or None)."""
    request = urllib.request.Request(url)
    request.add_header("Accept", "application/vnd.github+json")
    request.add_header("User-Agent", "ai-trading-city-demo-log")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(
            request, timeout=timeout
        ) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as err:
        return err.code, None
    except Exception:
        return None, None


def _http_put_json(url, payload, token, timeout=_TIMEOUT_SECS):
    """PUT a GitHub API URL; return (status, parsed JSON or None)."""
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="PUT")
    request.add_header("Accept", "application/vnd.github+json")
    request.add_header("Content-Type", "application/json")
    request.add_header("User-Agent", "ai-trading-city-demo-log")
    request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(
            request, timeout=timeout
        ) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as err:
        return err.code, None
    except Exception:
        return None, None


# ============================================================
# READ: fetch a log from the public repo (no token needed)
# ============================================================

def fetch_remote_csv(remote_path, token=None, timeout=_TIMEOUT_SECS):
    """Download a CSV log from the repo; return its text or None.

    Reads the public raw URL, so it works with no token at all.
    Returns None ONLY when the file does not exist yet (HTTP 404)
    — the caller treats that as 'no remote log'. Any other failure
    (network error, timeout, HTTP 5xx, ...) RAISES, so callers can
    tell 'fetch failed' apart from 'file not there yet': the old
    code returned None for both, which made the startup sync report
    a failed fetch as 'no-remote' (success) and the dashboard
    silently rendered a stale local log (2026-12-04 fix).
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
            request, timeout=timeout
        ) as response:
            return response.read().decode("utf-8")
    except urllib.error.HTTPError as err:
        if err.code == 404:
            return None
        raise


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

    Synchronous and verified (2026-12-03 fix — the old fire-and-
    forget daemon-thread push silently lost the Nasdaq SHORT at
    23:01 while the gold LONG landed one second later):
      * retries on ANY failure (not just 409) — up to 3 attempts
        with backoff, so one transient GitHub 500 can no longer
        drop a trade;
      * after a PUT it re-fetches the remote file and verifies
        every local trade_id is present at least as advanced —
        the push only reports success when the trade is confirmed
        in the repo;
      * "already up to date" is decided on parsed rows, never on
        raw-string equality.
    Merges the repo copy in first, so a concurrent push from
    another session can never wipe a trade. Returns (True, detail)
    on verified success, (False, detail) otherwise. Never raises.
    Callers must surface a False result visibly — a failed push
    must never again be silent.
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
    if not local_text.strip():
        # A file this hook just wrote always has at least a header.
        # An empty read means it was caught mid-truncate by a
        # concurrent writer — reporting "already up to date" here
        # used to silently drop the trade (2026-12-03). Fail
        # loudly instead; the dashboard retries on the next render.
        return False, (
            "local log read empty — refusing to report success "
            "(possible concurrent truncate)"
        )

    contents_url = (
        f"https://api.github.com/repos/{GITHUB_OWNER}/"
        f"{GITHUB_REPO}/contents/{remote_path}"
    )

    last_error = "unknown error"
    with _PUSH_LOCK:
        for attempt in range(_PUSH_MAX_ATTEMPTS):
            try:
                remote_text = fetch_remote_csv(
                    remote_path, token=token,
                    timeout=_PUSH_TIMEOUT_SECS,
                )
            except Exception:
                remote_text = None
            local_rows = _rows_by_id(local_text)
            remote_rows = (
                _rows_by_id(remote_text) if remote_text else {}
            )
            if remote_text is not None and _remote_covers(
                local_rows, remote_rows
            ):
                return True, "already up to date on GitHub"

            merged = merge_csv_texts(local_text, remote_text or "")

            status, current = _http_get_json(
                contents_url, token=token,
                timeout=_PUSH_TIMEOUT_SECS,
            )
            sha = None
            if status == 200 and current:
                sha = current.get("sha")
            elif status not in (200, 404):
                last_error = f"GitHub read failed (HTTP {status})"
                if attempt < _PUSH_MAX_ATTEMPTS - 1:
                    time.sleep(_PUSH_BACKOFF_SECS[attempt])
                    continue
                return False, last_error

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
            status, _ = _http_put_json(
                contents_url, payload, token,
                timeout=_PUSH_TIMEOUT_SECS,
            )
            if status not in (200, 201):
                last_error = f"GitHub write failed (HTTP {status})"
                if attempt < _PUSH_MAX_ATTEMPTS - 1:
                    time.sleep(_PUSH_BACKOFF_SECS[attempt])
                    continue
                return False, last_error

            # VERIFY: re-fetch and confirm every local trade is
            # in the repo at least as advanced. A PUT that returns
            # 200 but somehow did not land must not report success.
            try:
                check_text = fetch_remote_csv(
                    remote_path, token=token,
                    timeout=_PUSH_TIMEOUT_SECS,
                )
            except Exception:
                check_text = None
            if check_text is not None and _remote_covers(
                local_rows, _rows_by_id(check_text)
            ):
                return True, "pushed to GitHub (verified)"
            last_error = (
                "GitHub write not confirmed on re-read "
                f"(HTTP {status} but trade missing)"
            )
            if attempt < _PUSH_MAX_ATTEMPTS - 1:
                time.sleep(_PUSH_BACKOFF_SECS[attempt])
                continue
            return False, last_error
    return False, f"GitHub write failed after retry: {last_error}"


# ============================================================
# GENERIC FILE PUSH (pending orders — same discipline as the
# demo-log push above, but with caller-supplied merge/verify
# so non-CSV files can use it too)
# ============================================================

def push_file_to_github(local_path, remote_path, token, message=None,
                        merge_texts=None, covers=None):
    """Push any local text file to the repo (Contents API).

    Synchronous and verified, same discipline as
    push_log_to_github (2026-12-03 fix): retries on ANY failure
    (up to 3 attempts with backoff), merges the repo copy in
    first via merge_texts(local, remote) so a concurrent push
    can never wipe a change, and after a PUT re-fetches and
    verifies with covers(local, remote) before reporting
    success. merge_texts/covers default to plain text (local
    wins on merge, exact equality on verify). Returns
    (True, detail) on verified success, (False, detail)
    otherwise. Never raises.
    """
    if not token:
        return False, "no GitHub token configured"
    local_path = Path(local_path)
    if not local_path.exists():
        return False, "local file does not exist"
    try:
        local_text = local_path.read_text(encoding="utf-8")
    except Exception as exc:
        return False, f"cannot read local file: {exc}"
    if not local_text.strip():
        return False, (
            "local file read empty — refusing to report success "
            "(possible concurrent truncate)"
        )

    if merge_texts is None:
        def merge_texts(local, remote):
            return local
    if covers is None:
        def covers(local, remote):
            return local == remote

    contents_url = (
        f"https://api.github.com/repos/{GITHUB_OWNER}/"
        f"{GITHUB_REPO}/contents/{remote_path}"
    )

    last_error = "unknown error"
    with _PUSH_LOCK:
        for attempt in range(_PUSH_MAX_ATTEMPTS):
            try:
                remote_text = fetch_remote_csv(
                    remote_path, token=token,
                    timeout=_PUSH_TIMEOUT_SECS,
                )
            except Exception:
                remote_text = None
            if remote_text is not None and covers(
                local_text, remote_text
            ):
                return True, "already up to date on GitHub"

            merged = merge_texts(local_text, remote_text or "")

            status, current = _http_get_json(
                contents_url, token=token,
                timeout=_PUSH_TIMEOUT_SECS,
            )
            sha = None
            if status == 200 and current:
                sha = current.get("sha")
            elif status not in (200, 404):
                last_error = f"GitHub read failed (HTTP {status})"
                if attempt < _PUSH_MAX_ATTEMPTS - 1:
                    time.sleep(_PUSH_BACKOFF_SECS[attempt])
                    continue
                return False, last_error

            payload = {
                "message": message or f"File update: {remote_path}",
                "content": base64.b64encode(
                    merged.encode("utf-8")
                ).decode("ascii"),
                "branch": GITHUB_REF,
            }
            if sha:
                payload["sha"] = sha
            status, _ = _http_put_json(
                contents_url, payload, token,
                timeout=_PUSH_TIMEOUT_SECS,
            )
            if status not in (200, 201):
                last_error = f"GitHub write failed (HTTP {status})"
                if attempt < _PUSH_MAX_ATTEMPTS - 1:
                    time.sleep(_PUSH_BACKOFF_SECS[attempt])
                    continue
                return False, last_error

            # VERIFY: re-fetch and confirm the merged content is
            # in the repo before reporting success.
            try:
                check_text = fetch_remote_csv(
                    remote_path, token=token,
                    timeout=_PUSH_TIMEOUT_SECS,
                )
            except Exception:
                check_text = None
            if check_text is not None and covers(merged, check_text):
                return True, "pushed to GitHub (verified)"
            last_error = (
                "GitHub write not confirmed on re-read "
                f"(HTTP {status} but content missing)"
            )
            if attempt < _PUSH_MAX_ATTEMPTS - 1:
                time.sleep(_PUSH_BACKOFF_SECS[attempt])
                continue
            return False, last_error
    return False, f"GitHub write failed after retry: {last_error}"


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
