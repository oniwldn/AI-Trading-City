"""
AI Trading City — MORDOR · R8 V2.1 SHADOW WATCH

Rewired 12 Dec 2026 around the pure-R8 v2.1 build (Andy-primary
Asia-range structure + R8 discipline).  The city is OFF / on HOLD;
the shadow evaluator observes and logs only.  This dashboard is
display-only: it never records shadow or demo trades.  The only
write it can still make is the pre-existing demo close-out
(update_demo_trades on render) for any demo trade already open —
and the demo logs restarted fresh/empty on 12 Dec 2026 (legacy
logs archived under data/archive/legacy-demo-2026-12-12/), so
there is nothing legacy left to close or resurrect.

Shadow state reaches this app via data/shadow_summary.json,
published to the repo by the VM shadow evaluator (throttled).
Live DOL map / variant state is computed here from the OANDA
snapshot for display; recording remains the evaluator's job.

Simulation / shadow observation only.  No real orders, ever.
"""

import csv
import html as _html
import json
import sys
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import streamlit as st
import streamlit.components.v1 as components

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data.city_state import is_city_on
from execution.demo_trader import (
    demo_summary,
    last_persist_status,
    read_demo_rows,
    retry_persist,
    set_persist_hook,
    update_demo_trades,
)

try:
    from execution import github_log as _github_log
except Exception:  # pragma: no cover
    _github_log = None

try:
    from execution.nazgul_state import nazgul_state
except Exception:  # pragma: no cover
    nazgul_state = None

try:
    from execution.trade_chart import build_trade_chart
except Exception:  # pragma: no cover
    build_trade_chart = None

try:
    from execution.live_trade import (
        build_live_trades, render_live_trade_panel,
        render_tower_interior)
except Exception:  # pragma: no cover
    build_live_trades = None
    render_live_trade_panel = None
    render_tower_interior = None

try:
    from execution.news_calendar import (
        BRISBANE_TZ,
        get_high_impact_events,
        past_today,
        upcoming_high_impact,
    )
except Exception:  # pragma: no cover
    BRISBANE_TZ = ZoneInfo("Australia/Brisbane")
    get_high_impact_events = None
    past_today = None
    upcoming_high_impact = None

try:
    from agents.dol_map import build_dol_map
    from agents.r8v2_config import VARIANTS
    from agents.r8v2_engine import evaluate_r8v2
except Exception:  # pragma: no cover
    build_dol_map = None
    VARIANTS = {}
    evaluate_r8v2 = None

# Fresh start (Andy, 12 Dec 2026): demo rows opened before this
# instant are legacy, archived, and must never reappear in the
# new build — prune them from local logs after any sync/merge.
# 06:00 UTC: also voids a gold demo trade the stale legacy app
# recorded at 05:14 UTC on 12 Dec before the rewire deployed.
FRESH_START_UTC = "2026-12-12T06:00:00+00:00"
SHADOW_SUMMARY_URL = (
    "https://raw.githubusercontent.com/oniwldn/AI-Trading-City/"
    "master/data/shadow_summary.json"
)
VARIANT_LABELS = {
    "V2.1-A": "A · ANDY FULL-TO-DOL",
    "V2.1-B": "B · ANDY + PARTIAL/BE @ +2R",
    "V2.1-B2": "B2 · ANDY + BE @ EXTERNAL LEVEL",
    "V2.1-C": "C · R8 FX4 JAMES",
    "V2.1-D": "D · CONTINUATION TRIGGER",
    "V2.1-E": "E · TIGHT STOP (RETRACE)",
    "V2.1-F": "F · FVG LIMIT",
    "V2.1-G": "G · SESSION CONTINUATION",
}
VARIANT_KEYS = ("V2.1-A", "V2.1-B", "V2.1-B2", "V2.1-C", "V2.1-D", "V2.1-E", "V2.1-F", "V2.1-G")
FACTOR_NAMES = {
    "H1": "H1 displacement quality", "H2": "H2 direction context",
    "H3": "H3 entry precision", "H4": "H4 stop width",
    "H5": "H5 second sweep", "H6": "H6 session timing",
    "H7": "H7 zone quality", "H8": "H8 cost/session/news",
    "H9": "H9 range budget", "H10": "H10 overnight inventory",
    "H11": "H11 daily trend regime", "H12": "H12 volatility tercile",
    "H13": "H13 ES concordance",
    "H14": "H14 PD-EQ bias", "H15": "H15 entry model",
    "H16": "H16 stacked DOL", "H17": "H17 macro window",
    "H18": "H18 premium/discount",
}
# Journal bucket key -> hypothesis (factor splits display).
FACTOR_BUCKET_HYPOTHESIS = {
    "displacement_expansion": "H1", "displacement_body_ratio": "H1",
    "sweep_to_trigger_candles": "H1", "direction_context": "H2",
    "ema_reclaim_1h": "H2", "entry_distance_stop_widths": "H3",
    "stop_width": "H4", "second_sweep": "H5",
    "session_hour": "H6", "session_phase": "H6",
    "zone_freshness": "H7", "zone_size_atr15": "H7",
    "zone_sweep_depth_fraction": "H7", "spread_stop_ratio": "H8",
    "cost_pass": "H8", "news_proximity": "H8",
    "target_distance_adr20": "H9", "travelled_adr20": "H9",
    "range_budget_pass": "H9",
    "overnight_return_adr20_signed": "H10",
    "prior_close_location": "H10", "prior_day_type": "H10",
    "daily_trend_regime": "H11", "volatility_tercile": "H12",
    "es_concordance": "H13", "es_sweep_reclaim": "H13",
    "pd_eq_alignment": "H14", "pd_eq_distance_fraction": "H14",
    "entry_model": "H15",
    "stacked_dol_count": "H16", "htf_gap_stacked": "H16",
    "retracement_to_draw_ratio": "H16",
    "macro_window": "H17", "in_macro_window": "H17",
    "premium_discount": "H18",
    "bos_confirmed": "H1", "v_reaction": "H1",
    "zone_grade": "H7", "zone_institutional": "H7",
    "zone_created_bos": "H7", "liquidity_in_front": "H7",
    "target_classification": "H16",
}


# Persistent-log state (2026-12-04 fix — the dashboard showed
# phantom trades from a stale local file, e.g. Nasdaq LONGs at
# ~24,884–25,017 and a gold SHORT at 3,825.35 that never existed
# in the repo):
#   * GitHub is the source of truth for the demo logs. The local
#     files are deleted once per process BEFORE the first sync, so
#     a failed sync can never resurrect rows written by an earlier
#     code/feed era and left in the container's working directory.
#     A failed first sync leaves an EMPTY log plus a visible stale
#     warning — never a phantom one.
#   * The sync is re-attempted at most every _SYNC_TTL_SECS (5
#     min), not just once per process. The old code set
#     synced=True BEFORE the sync ran and never retried, so one
#     failed fetch at startup poisoned the process for its life.
#   * "synced" is True only when the most recent attempt succeeded
#     for both files ("synced", "up-to-date" or "no-remote" — a
#     file not in the repo yet is a fresh start, not a failure).
#     "error" leaves synced False so a later render retries, and
#     the demo section shows a stale warning with the time of the
#     last failed attempt.
_SYNC_TTL_SECS = 300
_PERSISTENT_LOG_STATE = {
    "started": False,
    "synced": False,
    "token": None,
    "status": {},
    "last_attempt": None,
    "last_attempt_brisbane": None,
}
_PERSISTENT_LOG_LOCK = threading.Lock()


def _ensure_persistent_demo_logs():
    """Restore both demo logs from GitHub, with retries.

    Downloads data/demo_trades.csv and data/demo_trades_xauusd.csv
    from the repo (public raw URL — no token needed to READ) and
    merges them into the local files demo_trader reads, so a fresh
    deploy starts from the last saved log. When a GitHub token is
    configured (Streamlit Secrets: GITHUB_TOKEN), registers a hook
    so every later local write is pushed back to the repo
    SYNCHRONOUSLY, with retries and a read-back verification
    (2026-12-03 fix — the old daemon-thread hook failed silently
    and lost the Nasdaq SHORT at 23:01). Without a token the log
    stays local-only and the demo section says so.

    The sync runs at most every _SYNC_TTL_SECS per process: a
    failed attempt is retried on a later render, never silently
    accepted as done. The local files are deleted once per process
    before the first sync (see the state comment above), so a
    failed sync yields an empty log plus a stale warning — never
    rows from a dead process.
    """
    if _github_log is None:
        return
    with _PERSISTENT_LOG_LOCK:
        state = _PERSISTENT_LOG_STATE
        if not state.get("started"):
            state["started"] = True
            for _name in _github_log.DEMO_LOG_FILES:
                try:
                    (PROJECT_ROOT / "data" / _name).unlink(
                        missing_ok=True
                    )
                except Exception:
                    pass
            try:
                token = _github_log.get_github_token()
            except Exception:
                token = None
            state["token"] = token
            if token:
                def _persist_hook(log_path, _token=token):
                    # SYNCHRONOUS, verified push (2026-12-03 fix): the
                    # old daemon-thread hook failed silently and lost
                    # the Nasdaq SHORT at 23:01 while gold landed.
                    # A slow network can stall this render briefly,
                    # but only on a trade open/close, and a failed
                    # push is now visible and retried — never silent.
                    try:
                        return _github_log.push_log_to_github(
                            log_path,
                            f"data/{Path(log_path).name}",
                            token=_token,
                            message=(
                                "Demo log update: "
                                f"{Path(log_path).name}"
                            ),
                        )
                    except Exception as exc:
                        return False, f"persist push raised: {exc}"

                set_persist_hook(_persist_hook)
        now_mono = time.monotonic()
        last_attempt = state.get("last_attempt")
        if (
            last_attempt is not None
            and (now_mono - last_attempt) < _SYNC_TTL_SECS
        ):
            return
        state["last_attempt"] = now_mono
        try:
            if BRISBANE_TZ is not None:
                state["last_attempt_brisbane"] = datetime.now(
                    BRISBANE_TZ
                ).strftime("%H:%M")
            else:
                state["last_attempt_brisbane"] = datetime.now(
                    timezone.utc
                ).strftime("%H:%M UTC")
        except Exception:
            state["last_attempt_brisbane"] = None
        try:
            state["status"] = _github_log.ensure_persistent_logs(
                PROJECT_ROOT, token=state.get("token")
            )
            state["synced"] = bool(state["status"]) and all(
                str(_s.get("status") or "")
                in ("synced", "up-to-date", "no-remote")
                for _s in state["status"].values()
            )
        except Exception:
            state["synced"] = False
            state["status"] = {
                _name: {"status": "error", "rows": 0}
                for _name in _github_log.DEMO_LOG_FILES
            }


def _price_jump_flagged(current_bid, last_good_bid, threshold=0.02):
    """True when the bid moved more than `threshold` (2%) from the
    last good bid. Pure comparison — display only, never a trade
    input. A genuine >2% move (e.g. NFP night) trips it too, so the
    flag reads 'looks stale — verify', never 'is stale'."""
    try:
        current = float(current_bid)
        last_good = float(last_good_bid)
    except (TypeError, ValueError):
        return False
    if last_good <= 0:
        return False
    return abs(current - last_good) / last_good > threshold

st.set_page_config(
    page_title="AI Trading City — Mordor · R8 v2.1 Shadow Watch",
    page_icon="👁️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Cinzel:wght@700;800;900&display=swap');
.stApp { background: #050403; color: #cfc6bb; }
.main .block-container { padding-top: 0.8rem; max-width: 1600px; }
header[data-testid="stHeader"] { background: transparent; }
.city-title { text-align:center; font-family:'Cinzel',Georgia,serif;
  font-size:2rem; font-weight:800; letter-spacing:0.28em;
  color:#cfc6bb; margin-bottom:0; }
.city-subtitle { text-align:center; color:#675c54; font-size:0.65rem;
  letter-spacing:0.2em; text-transform:uppercase; margin-bottom:0.7rem; }
.info-card { background:linear-gradient(180deg,#121009 0%,#0d0b0a 18%,#0d0b0a 100%);
  border:1px solid #30221b; border-top:2px solid #7a4a22; border-radius:5px;
  padding:0.7rem 0.9rem; min-height:75px;
  box-shadow:0 2px 14px rgba(0,0,0,.55), inset 0 0 18px rgba(120,45,14,.05); }
.info-label { color:#62584f; font-size:0.62rem; letter-spacing:0.13em;
  text-transform:uppercase; }
.info-value { color:#cfc6bb; font-size:1.05rem; font-weight:750;
  margin-top:0.25rem; }
.info-detail { color:#766b62; font-size:0.7rem; margin-top:0.15rem; }
.lava-divider { height:6px; border-radius:3px; margin:0.4rem 0 0.9rem 0;
  background:linear-gradient(90deg,#1a0b06,#ff5a00,#ffc44d,#ff2d00,#1a0b06);
  background-size:200% 100%; animation:lavaflow 6s linear infinite;
  box-shadow:0 0 14px rgba(255,90,0,.45); }
@keyframes lavaflow { from{background-position:0% 0} to{background-position:200% 0} }
.tower-banner { padding:0.35rem 0.2rem 0.1rem 0.2rem; }
.city-state-banner { text-align:center; font-weight:800;
  letter-spacing:0.12em; padding:0.55rem 0.5rem; border-radius:8px;
  margin:0.5rem 0 0.2rem 0; }
.city-state-dormant { color:#8f8a80; background:rgba(120,110,100,.12);
  border:1px solid rgba(160,150,135,.35); }
.city-state-shadow { color:#ffd9a0; background:rgba(255,90,0,.12);
  border:1px solid rgba(255,90,0,.55);
  box-shadow:0 0 18px rgba(255,90,0,.35);
  text-shadow:0 0 14px rgba(255,90,0,.65); }
.tower-name { font-family:'Cinzel',Georgia,serif; font-size:1.5rem;
  font-weight:800; letter-spacing:0.14em; color:#ffd9a0;
  text-shadow:0 0 18px rgba(255,90,0,.65),0 0 42px rgba(255,45,0,.35); }
.tower-sub { font-size:0.85rem; letter-spacing:0.08em; color:#c98a4b;
  margin-left:0.6rem; }
div[data-testid="stTabs"] button[aria-selected="true"] {
  color:#ffd9a0 !important; border-bottom:2px solid #ff5a00 !important;
  text-shadow:0 0 12px rgba(255,90,0,.55); }
</style>
"""


def _prune_legacy_demo_rows():
    """Remove pre-fresh-start rows from local demo logs.

    The legacy logs were archived 12 Dec 2026 and restarted empty.
    A stale app process or merge must never resurrect DEMO-018 or
    any legacy row into the new build.
    """
    for name in ("demo_trades.csv", "demo_trades_xauusd.csv"):
        path = PROJECT_ROOT / "data" / name
        try:
            if not path.exists():
                continue
            with path.open(newline="", encoding="utf-8-sig") as handle:
                rows = list(csv.DictReader(handle))
                fields = rows and list(rows[0].keys())
            if not rows:
                continue
            kept = [r for r in rows
                    if str(r.get("opened_at_utc") or "") >= FRESH_START_UTC]
            if len(kept) != len(rows):
                with path.open("w", newline="", encoding="utf-8") as handle:
                    writer = csv.DictWriter(
                        handle, fieldnames=fields or list(kept[0].keys())
                        if kept else fields)
                    writer.writeheader()
                    writer.writerows(kept)
        except Exception:
            pass


@st.cache_data(ttl=60, show_spinner=False)
def _fetch_shadow_summary():
    """Shadow summary published by the VM evaluator to the repo."""
    local = PROJECT_ROOT / "data" / "shadow_summary.json"
    try:
        request = urllib.request.Request(
            SHADOW_SUMMARY_URL,
            headers={"User-Agent": "ai-trading-city-dashboard"})
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read())
    except Exception:
        try:
            return json.loads(local.read_text(encoding="utf-8"))
        except Exception:
            return None


def _fmt(value, digits=1):
    if isinstance(value, (int, float)):
        return f"{value:,.{digits}f}"
    return "—"


def _brisbane_now():
    return datetime.now(BRISBANE_TZ)


def _session_label(now=None):
    now = now or _brisbane_now()
    hour = now.hour + now.minute / 60
    if now.weekday() < 5 and 9 <= hour < 18:
        return "ASIA — ENTRIES WATCHED"
    if now.weekday() < 5 and hour >= 18:
        return "LONDON — ENTRIES WATCHED"
    if now.weekday() in (1, 2, 3, 4, 5) and hour < 0.5:
        return "LONDON — ENTRIES WATCHED"
    if now.weekday() in (1, 2, 3, 4, 5) and 0.75 <= hour < 7:
        return "NEW YORK — A+ SETUPS ONLY"
    if now.weekday() >= 5:
        return "WEEKEND — SHADOW IDLE"
    return "OVERNIGHT — SHADOW IDLE"


def _variant_line(summary, variant):
    bucket = ((summary or {}).get("variants") or {}).get(variant) or {}
    closed = bucket.get("closed") or 0
    wins = bucket.get("wins") or 0
    losses = bucket.get("losses") or 0
    win_rate = bucket.get("win_rate")
    wr = f"{win_rate * 100:.0f}%" if isinstance(win_rate, (int, float)) \
        else "—"
    line = (f"{bucket.get('signals') or 0} signals · {closed} closed · "
            f"{wins}W/{losses}L · win {wr} · "
            f"{bucket.get('total_r') or 0:+.2f}R")
    # Simulated live A$50k account per tower (Andy 23 Dec 2026).
    tower = (((summary or {}).get("sim_account") or {})
             .get("towers") or {}).get(variant) or {}
    fwd = tower.get("forward") or {}
    if fwd:
        line += (f" · sim A${_fmt(fwd.get('equity'), 0)} "
                 f"({fwd.get('total_pnl_dollars') or 0:+,.0f}, "
                 f"DD A${_fmt(fwd.get('drawdown_from_peak_dollars'), 0)})")
    return line


def _scene_html(cfg, city_data, summary=None):
    template_path = PROJECT_ROOT / "dashboard" / "mordor_scene.html"
    try:
        html = template_path.read_text(encoding="utf-8")
    except Exception:
        return None
    html = html.replace("__CITY_DATA__", json.dumps(city_data))
    nazgul = city_data.get("nazgul") or {}
    naz_mode = nazgul.get("mode") if nazgul.get("mode") in (
        "watch", "sweep", "long", "short", "hidden") else "watch"
    html = html.replace("__NAZGUL_MODE__", naz_mode)
    html = html.replace(
        "__NAZGUL_LABEL__",
        _html.escape(str(nazgul.get("label") or
                         "THE EYE WATCHES · NAZGÛL CIRCLING")))
    html = html.replace(
        "__NAZGUL_DETAIL__",
        _html.escape(str(nazgul.get("detail") or "")))
    # Live open-trade panel (Andy, 16 Dec 2026): server-rendered
    # so it shows even if scene JS fails; empty when flat, and
    # never on the gold tower (strategy deferred).
    live_trades = city_data.get("live_trades") or []
    panel = ""
    if cfg.get("key") != "gold" and render_live_trade_panel is not None:
        panel = render_live_trade_panel(
            live_trades,
            price_label=city_data.get("live_trade_price_label"))
    html = html.replace("__LIVE_TRADE_PANEL__", panel)
    # Tower interior (Andy, 16 Dec 2026): clicking the Eye goes
    # inside the tower — Sauron at his table with the live trade
    # chart/numbers; flat shows the Eye watching + last closed.
    # Never on the gold tower (strategy deferred).
    interior = ""
    if cfg.get("key") != "gold" and render_tower_interior is not None:
        interior = render_tower_interior(
            live_trades,
            price_label=city_data.get("live_trade_price_label"),
            last_closed=city_data.get("last_closed_signal"))
        # Eye command centre inside the tower (Andy 24 Dec):
        # clicking the Eye opens the terminal panel first.
        if interior and summary is not None:
            panel = eye_panel_html(summary, price=city_data.get("price"))
            interior = interior.replace(
                '<div class="ti-scene">',
                '<div style="position:relative;max-width:1100px;'
                'margin:14px auto 0;text-align:left">' + panel +
                '</div><div class="ti-scene">', 1)
    html = html.replace("__TOWER_INTERIOR__", interior)
    html = html.replace(
        "__EYE_ENTER_CLASS__", "" if interior else "eye-hidden")
    html = html.replace(
        "__NAZGUL_EXTRA_CLASS__",
        "trade-open" if panel else "")
    html = html.replace(
        "__CITY_EXTRA_CLASS__",
        "trade-open" if panel else "")
    # Live updater URLs (Andy, 17 Dec): scene JS polls these
    # every 20s and rewrites banner/tower in place.  Gold tower
    # gets empty URLs (Nasdaq tick must never show there).
    if cfg.get("key") == "gold":
        tick_url = summary_url = ""
    else:
        tick_url = ("https://raw.githubusercontent.com/oniwldn/"
                    "AI-Trading-City/master/data/live_tick.json")
        summary_url = SHADOW_SUMMARY_URL
    html = html.replace("__LIVE_TICK_URL__", json.dumps(tick_url))
    html = html.replace("__SHADOW_SUMMARY_URL__",
                        json.dumps(summary_url))
    html = html.replace("__LAVA_ACCENT__", cfg["lava_accent"])
    html = html.replace("__TOWER_LIVE_LABEL__",
                        f"{cfg['live_label']} · LIVE PRICE")
    html = html.replace("__TOWER_SPIRE__", cfg["tower_spire"])
    # HUD labels: Nasdaq keeps the shadow-watch wording; the gold
    # tower (strategy deferred) gets honest gold wording in the
    # same scene (Andy, 13 Dec 2026 — gold tab looked empty).
    if cfg.get("key") == "gold":
        labels = {
            "__HUD_TITLE__": "GOLD TOWER — STRATEGY DEFERRED",
            "__HUD_PNL_LABEL__": "DEMO · TOTAL R (FRESH START)",
            "__HUD_PNL_SUB__": "NOTHING RECORDS WHILE DEFERRED",
            "__HUD_CELL1_LABEL__": "STRATEGY",
            "__HUD_CELL2_LABEL__": "SHADOW WATCH",
            "__HUD_CELL3_LABEL__": "DEMO RECORD",
            "__HUD_CELL_SUB__": "GOLD TOWER",
            "__HUD_ALIGN_LABEL__": "V2.1 FOCUS",
            "__HUD_ALIGN_SUB__": "NASDAQ SHADOW FIRST",
            "__HUD_SEQ_LABEL__": "KEY LEVELS",
            "__HUD_SCEN_LABEL__": "LEVEL MAP · CONTEXT ONLY",
            "__HUD_FINAL_LABEL__": "GOLD TOWER · STATE",
            "__HUD_BRAND_SUB__": "MORDOR · GOLD TOWER DEFERRED",
            "__HUD_COUNCIL_TITLE__": "THE GOLD TOWER",
            "__HUD_GATE_TITLE__": "STRATEGY GATE · DEFERRED — NO GOLD TRADES",
        }
    else:
        labels = {
            "__HUD_TITLE__": "R8 V2.1 — SHADOW WATCH COMMAND DECK",
            "__HUD_PNL_LABEL__":
                "SHADOW · TOTAL R (ALL VARIANTS LOGGED SEPARATELY)",
            "__HUD_PNL_SUB__": "PER-VARIANT IN PANELS BELOW",
            "__HUD_CELL1_LABEL__": "VARIANT A · ANDY",
            "__HUD_CELL2_LABEL__": "VARIANT B · ANDY+PARTIAL",
            "__HUD_CELL3_LABEL__": "VARIANT C · R8 1:1",
            "__HUD_CELL_SUB__": "SHADOW VARIANT",
            "__HUD_ALIGN_LABEL__": "WIN RATE vs 35% TARGET",
            "__HUD_ALIGN_SUB__": "VARIANT A · FORWARD SHADOW",
            "__HUD_SEQ_LABEL__": "M30 / M15 SEQUENCE",
            "__HUD_SCEN_LABEL__": "NEAR-MISS AUDIT · FUTURE SCENARIO",
            "__HUD_FINAL_LABEL__": "WAR COUNCIL · SHADOW STATE",
            "__HUD_BRAND_SUB__": "MORDOR · R8 V2.1 SHADOW WATCH",
            "__HUD_COUNCIL_TITLE__": "THE SHADOW WATCH",
            "__HUD_GATE_TITLE__":
                "VARIANT GATE · SHADOW ONLY — NO DEMO RECORDING",
        }
    for placeholder, label in labels.items():
        html = html.replace(placeholder, label)
    return html


def _demo_closeout(cfg, current_bid):
    """Preserved demo behaviour, fresh logs only.

    update_demo_trades still runs on render so any demo trade
    already open closes normally.  Nothing new is recorded here:
    recording requires city_on and a live strategy decision, and
    the city is off/on hold with shadow observation only.
    """
    log_path = PROJECT_ROOT / "data" / cfg["demo_log"]
    closed = []
    if isinstance(current_bid, (int, float)):
        try:
            closed = update_demo_trades(
                current_bid, log_path=log_path, symbol=cfg["symbol"])
        except Exception:
            closed = []
    try:
        stats = demo_summary(current_price=current_bid,
                             log_path=log_path, symbol=cfg["symbol"])
    except Exception:
        stats = {"total": 0, "open": 0, "wins": 0, "losses": 0,
                 "win_rate": None, "avg_r": None, "total_r": 0,
                 "open_trades": [], "recent_trades": []}
    return closed, stats


def _render_demo_fresh(cfg, demo_closed, demo_stats):
    with st.expander("OPEN DEMO TRADING · FRESH START 12 DEC 2026",
                     expanded=False):
        st.caption(
            "Fresh start with the new build (Andy, 12 Dec 2026). "
            "Legacy demo logs are archived under "
            "data/archive/legacy-demo-2026-12-12/ and count nowhere. "
            "Nothing records here while Mordor is off/on hold — the "
            "living record is the shadow journal above.")
        cols = st.columns(len(VARIANT_KEYS))
        cols[0].metric("TOTAL", demo_stats.get("total", 0))
        cols[1].metric("OPEN", demo_stats.get("open", 0))
        cols[2].metric("WINS / LOSSES",
                       f"{demo_stats.get('wins', 0)} / "
                       f"{demo_stats.get('losses', 0)}")
        cols[3].metric("TOTAL R", f"{demo_stats.get('total_r', 0)}R")
        for closed_trade in demo_closed or []:
            st.info(
                f"Demo trade {closed_trade.get('trade_id')} closed: "
                f"{closed_trade.get('status')} "
                f"({closed_trade.get('outcome_r')}R).")
        if demo_stats.get("recent_trades"):
            st.dataframe(demo_stats["recent_trades"],
                         use_container_width=True, hide_index=True)
        else:
            st.caption("No new-build demo trades yet — clean slate.")


def _render_news():
    with st.expander("OPEN NEWS · HIGH-IMPACT EVENTS", expanded=False):
        if get_high_impact_events is None:
            st.caption("News calendar unavailable right now.")
            return
        try:
            result = get_high_impact_events(PROJECT_ROOT)
            events = (result or {}).get("events") or []
            upcoming = upcoming_high_impact(events) \
                if upcoming_high_impact else []
            released = past_today(events) if past_today else []
        except Exception:
            st.caption("High-impact news feed unavailable right now.")
            return
        if upcoming:
            st.write("**Coming up — next 48 hours (Brisbane time)**")
            st.dataframe(upcoming, use_container_width=True,
                         hide_index=True)
        else:
            st.caption("No high-impact USD events in the next 48 hours.")
        if released:
            st.write("**Already released today**")
            st.dataframe(released, use_container_width=True,
                         hide_index=True)


def render_nasdaq(cfg):
    _ensure_persistent_demo_logs()
    _prune_legacy_demo_rows()
    city_on = is_city_on()
    summary = _fetch_shadow_summary()

    try:
        snapshot = cfg["get_market_snapshot"]()
    except Exception:
        snapshot = None
    market_closed = not isinstance(snapshot, dict)
    if market_closed:
        snapshot = {"market": cfg["market"], "symbol": cfg["symbol"],
                    "source": "MARKET CLOSED", "current_price": {},
                    "Daily": [], "4H": [], "1H": [], "M15": [], "5M": []}
    price_data = snapshot.get("current_price") or {}
    current_bid = price_data.get("bid") if isinstance(price_data, dict) \
        else None
    current_ask = price_data.get("ask") if isinstance(price_data, dict) \
        else None
    spread = price_data.get("spread") if isinstance(price_data, dict) \
        else None

    demo_closed, demo_stats = _demo_closeout(cfg, current_bid)

    # Live v2.1 display evaluation (recording is the evaluator's job).
    dol_map = None
    variant_states = {}
    if not market_closed and build_dol_map is not None:
        try:
            dol_map = build_dol_map(snapshot)
        except Exception:
            dol_map = None
    if not market_closed and evaluate_r8v2 is not None:
        for variant, config in (VARIANTS or {}).items():
            try:
                variant_states[variant] = evaluate_r8v2(
                    snapshot, context={"now": datetime.now(timezone.utc)},
                    config=config)
            except Exception:
                variant_states[variant] = {"state": "UNAVAILABLE"}

    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(
        "<div class='lava-divider'></div>"
        f"<div class='tower-banner'><span class='tower-name'>"
        f"{cfg['tower_name']}</span><span class='tower-sub'>"
        f"{cfg['tower_sub']}</span></div>",
        unsafe_allow_html=True)
    if city_on:
        st.markdown(
            "<div class='city-state-banner city-state-shadow'>"
            "🔥 MORDOR LIVE</div>", unsafe_allow_html=True)
    else:
        st.markdown(
            "<div class='city-state-banner city-state-dormant'>"
            "🌑 MORDOR DORMANT — CITY OFF / ON HOLD</div>"
            "<div class='city-state-banner city-state-shadow'>"
            "👁️ SHADOW WATCHING — R8 V2.1 OBSERVATION ONLY · "
            "NOTHING TRADES</div>",
            unsafe_allow_html=True)
    st.markdown('<div class="city-title">THE CATHEDRAL</div>',
                unsafe_allow_html=True)
    st.markdown(
        '<div class="city-subtitle">AI TRADING CITY · MORDOR · '
        'R8 V2.1 SHADOW WATCH</div>', unsafe_allow_html=True)

    # AT A GLANCE — phone first.
    last_poll = (summary or {}).get("last_poll_at") or "—"
    glance = [
        f"**US100 {_fmt(current_bid)}** · {_session_label()} · "
        f"feed: {snapshot.get('source', '—')}",
        f"Shadow: **ON** · last poll {last_poll} · "
        f"status {(summary or {}).get('poll_status') or '—'}",
    ]
    pd_eq = (dol_map or {}).get("pd_eq") or {}
    if pd_eq.get("available"):
        glance.append(
            f"PD-EQ bias: **{pd_eq.get('bias')}** "
            f"(price {'below' if (pd_eq.get('price_minus_pd_eq_points') or 0) < 0 else 'above'} "
            f"EQ {_fmt(pd_eq.get('pd_eq'), 1)} · PDH "
            f"{_fmt(pd_eq.get('pdh'), 1)} / PDL "
            f"{_fmt(pd_eq.get('pdl'), 1)}) · logging only, never gates")
    else:
        glance.append("PD-EQ bias: **—** (no prior-day levels yet)")
    for variant in VARIANT_KEYS:
        state = (variant_states.get(variant) or {}).get("state") or "—"
        glance.append(
            f"Variant {VARIANT_LABELS[variant]}: **{state}** · "
            f"{_variant_line(summary, variant)}")
    a_bucket = ((summary or {}).get("variants") or {}).get("V2.1-A") or {}
    a_wr = a_bucket.get("win_rate")
    glance.append(
        "Variant A win rate vs 35% target: **"
        + (f"{a_wr * 100:.0f}%**" if isinstance(a_wr, (int, float))
           else "— (no closed shadow trades yet)**"))
    sim = (summary or {}).get("sim_account") or {}
    if sim:
        agg = sim.get("city_aggregate_forward") or {}
        glance.append(
            "Simulated live A$50k accounts (1% = A$500/R, each "
            "tower separate, no prop rules): city aggregate "
            f"**{agg.get('total_pnl_dollars') or 0:+,.0f}** · "
            f"today {agg.get('today_pnl_dollars') or 0:+,.0f}")
    open_signals = (summary or {}).get("open_signals") or []
    glance.append(f"Open shadow signals: **{len(open_signals)}** · "
                  "demo: fresh start, nothing recorded while off/hold")
    st.markdown("  \n".join(glance))
    if st.button("↻ Refresh", key="refresh_nasdaq"):
        _fetch_shadow_summary.clear()
        st.rerun()

    # 3D Mordor scene, fed v2.1 state.
    near_miss = (summary or {}).get("near_miss_counts") or {}
    top_gate = next(iter(near_miss.items()), (None, 0))
    total_r = sum(
        ((summary or {}).get("variants") or {}).get(v, {}).get(
            "total_r") or 0 for v in VARIANT_KEYS)
    agents = {}
    agent_keys = {"V2.1-A": "market", "V2.1-B": "structure",
                  "V2.1-C": "liquidity", "V2.1-D": "continuation",
                  "V2.1-E": "tightstop", "V2.1-F": "fvglimit",
                  "V2.1-G": "sessioncont"}
    for variant, key in agent_keys.items():
        state = variant_states.get(variant) or {}
        agents[key] = {
            "name": VARIANT_LABELS[variant],
            "role": "Pre-registered shadow variant — observation only",
            "status": state.get("state") or "WAITING",
            "signal": state.get("direction") or "NEUTRAL",
            "confidence": "SHADOW",
            "confidence_score": 0,
            "assessment": _variant_line(summary, variant),
            "argument": _variant_line(summary, variant),
            "objection": "Forward shadow evidence decides; "
                         "spent-window numbers prove nothing.",
            "watching": state.get("waiting_for")
                        or "Sweep + displacement at a marked origin",
            "details": [
                f"State: {state.get('state') or '—'}",
                _variant_line(summary, variant),
                f"Waiting on: {state.get('waiting_for') or '—'}",
            ],
        }
    agents["fvg"] = {
        "name": "DOL MAP", "role": "Draw-on-liquidity levels",
        "status": "MARKED" if dol_map else "OFFLINE",
        "signal": "NEUTRAL", "confidence_score": 0,
        "assessment": (dol_map or {}).get("summary") or "No live map.",
        "argument": (dol_map or {}).get("summary") or "No live map.",
        "objection": "Levels are context; sequence confirms.",
        "watching": "Asia High/Low · PDH/PD-EQ/PDL · NWOG/NDOG · swings · HTF FVG context",
        "details": [
            f"{lv.get('label')}: {_fmt(lv.get('price'), 2)} "
            f"({lv.get('relation') or ''})"
            for lv in ((dol_map or {}).get("levels") or [])[:10]
        ] or ["No levels in hand."],
    }
    agents["risk"] = {
        "name": "FACTOR WATCH H1–H18",
        "role": "Pre-registered factor hypotheses, logging only",
        "status": "LOGGING", "signal": "NEUTRAL", "confidence_score": 0,
        "assessment": "Factors judge on forward shadow splits.",
        "argument": "Eighteen hypotheses frozen before shadow data (H14-H18 added 13 Dec, pre-first-session).",
        "objection": "No factor gates until evidence earns it.",
        "watching": "Displacement · PD-EQ bias · failure swing · cost",
        "details": list(FACTOR_NAMES.values()),
    }
    agents["journal"] = {
        "name": "SHADOW JOURNAL",
        "role": "Living record — signals, outcomes, near-misses",
        "status": "WATCHING", "signal": "NEUTRAL", "confidence_score": 0,
        "assessment": f"Last poll {last_poll}.",
        "argument": f"{(summary or {}).get('counts', {}).get('signals', 0)} "
                    "signals logged forward.",
        "objection": "Small samples prove nothing yet.",
        "watching": "Saturday review splits",
        "details": [f"Last poll: {last_poll}",
                    f"Near-misses: {sum(near_miss.values())}"],
    }
    city_data = {
        "market": cfg["market"], "price": current_bid,
        "bias": _session_label(), "direction": "SHADOW",
        "setup_type": "R8 V2.1", "action": "OBSERVE",
        "four_hour_bias": _variant_line(summary, "V2.1-A"),
        "one_hour_bias": _variant_line(summary, "V2.1-B"),
        "fifteen_minute_bias": _variant_line(summary, "V2.1-C"),
        "frontend_trade_state": "SHADOW WATCHING — NOTHING TRADES",
        "live_market": {
            "connected": not market_closed,
            "market_closed": market_closed,
            "bid": current_bid, "ask": current_ask, "spread": spread,
            "timestamp_utc": snapshot.get("timestamp_utc"),
            "brisbane_time": _brisbane_now().strftime("%H:%M"),
            "account_pnl": round(total_r, 2),
            "account_equity": None, "account_currency": "R",
        },
        "trend_gate": {
            "aligned": False, "direction": None,
            "trend_4h": (variant_states.get("V2.1-A") or {}).get("state"),
            "trend_1h": (variant_states.get("V2.1-B") or {}).get("state"),
            "trend_15m": (variant_states.get("V2.1-C") or {}).get("state"),
            "reason": "Shadow only — no demo recording while off/hold.",
        },
        "reaction_structure": {
            "M30": {"bias": (variant_states.get("V2.1-A") or {}).get("state")},
            "M15": {"bias": (variant_states.get("V2.1-C") or {}).get("state")},
        },
        "look_ahead": {
            "scenario_count": sum(near_miss.values()),
            "top_scenario": (
                {"direction": top_gate[0], "timeframe": f"{top_gate[1]}x"}
                if top_gate[0] else {}),
        },
        "final_decision": {
            "decision": "SHADOW", "reason": "Observation only."},
        "war_council": {
            "state": "WATCHING",
            "decision": "SHADOW WATCH",
            "summary": "Five variants watch the same market. "
                       "Nothing trades.",
            "long_votes": sum(
                1 for s in (summary or {}).get("recent_signals") or []
                if s.get("direction") == "LONG"),
            "short_votes": sum(
                1 for s in (summary or {}).get("recent_signals") or []
                if s.get("direction") == "SHORT"),
            "votes": {k: (v.get("signal") or "NEUTRAL")
                      for k, v in agents.items()},
            "confidence": 0,
            "debate": f"Top near-miss gate: {top_gate[0] or 'none yet'} "
                      f"({top_gate[1]}).",
            "deliberation": "Forward shadow evidence accumulates; "
                            "Saturday review reads the splits.",
            "weighted_long_pct":
                ((summary or {}).get("variants") or {}).get(
                    "V2.1-A", {}).get("signals") or 0,
            "weighted_short_pct":
                ((summary or {}).get("variants") or {}).get(
                    "V2.1-C", {}).get("signals") or 0,
            "verdict": "OBSERVE",
            "verdict_state": _session_label(),
            "verdict_reason": "Mordor dormant/hold; shadow watching.",
        },
        "historical_pattern": {
            "status": "PRE-REGISTERED",
            "current_development": "H1–H15 factor hypotheses frozen "
                                   "12-13 Dec 2026, before shadow data.",
            "checkpoint": f"Last poll {last_poll}",
            "continuations": [
                {"stage": name, "examples": 0, "relevance": 0,
                 "pathways": ["judged on forward splits"]}
                for name in list(FACTOR_NAMES.values())[:3]
            ],
            "observation": "No factor gates until shadow evidence "
                           "earns it.",
        },
        "trade_study": {"records": 0},
        "agents": agents,
        # Nazgûl lore overlay (Andy, 15 Dec 2026): Eye watches,
        # entry is the wraith diving in. Display only.
        "nazgul": (nazgul_state(summary, variant_states)
                   if nazgul_state is not None else
                   {"mode": "watch",
                    "label": "THE EYE WATCHES · NAZGÛL CIRCLING",
                    "detail": "Shadow watching", "signal_id": None}),
        # Live open-trade visual (Andy, 16 Dec 2026): deduped
        # open shadow signals with live R vs the snapshot price.
        "live_trades": (build_live_trades(open_signals, current_bid)
                        if build_live_trades is not None else []),
        "live_trade_price_label": (
            f"{_brisbane_now().strftime('%H:%M')} BNE"),
        "last_closed_signal": next(
            (r for r in (summary or {}).get("recent_signals") or []
             if isinstance(r, dict) and r.get("closed_at")), None),
    }
    scene = _scene_html(cfg, city_data, summary=summary)
    if scene:
        components.html(scene, height=780, scrolling=False)
    else:
        st.caption("3D Mordor scene unavailable — panels below are live.")

    # Variant cards.
    st.markdown("### 👁️ SHADOW VARIANTS · PRE-REGISTERED, NEVER POOLED")
    cols = st.columns(len(VARIANT_KEYS))
    for col, variant in zip(cols, VARIANT_KEYS):
        bucket = ((summary or {}).get("variants") or {}).get(variant) or {}
        state = (variant_states.get(variant) or {}).get("state") or "—"
        with col:
            st.markdown(
                f"<div class='info-card'><div class='info-label'>"
                f"VARIANT {VARIANT_LABELS[variant]}</div>"
                f"<div class='info-value'>{state}</div>"
                f"<div class='info-detail'>"
                f"{_variant_line(summary, variant)}</div></div>",
                unsafe_allow_html=True)
            if variant == "V2.1-A":
                wr = bucket.get("win_rate")
                st.caption(
                    "Win rate vs 35% target: "
                    + (f"{wr * 100:.0f}%"
                       if isinstance(wr, (int, float))
                       else "— no closed trades yet"))

    # Trade chart first among the dropdowns (Andy, 12 Dec 2026).
    # Open shadow trades draw on it and auto-open the chart
    # (Andy, 16 Dec 2026 — see the trade in real time).
    with st.expander("OPEN TRADE CHART · US100 CANDLES",
                     expanded=bool(open_signals)):
        chart_tf = st.selectbox(
            "Chart timeframe", ["5M", "M15", "1H", "4H"], index=0,
            key="trade_chart_tf_nasdaq")
        candles = snapshot.get(chart_tf) or snapshot.get("5M") or []
        if build_trade_chart is not None and candles:
            try:
                all_levels = (dol_map or {}).get("levels") or []
                pd_levels = [lv for lv in all_levels
                             if lv.get("label") in
                             ("PDH", "PD-EQ", "PDL")
                             or lv.get("kind") == "OPENING_GAP"]
                other_levels = [lv for lv in all_levels
                                if lv not in pd_levels][:9]
                levels = [
                    {"price": lv.get("price"), "label": lv.get("label"),
                     "color": ("#e8c15a" if lv.get("label") == "PD-EQ"
                               else "#c98a4b"),
                     "dash": "dash" if lv.get("label") == "PD-EQ"
                     else "dot"}
                    for lv in pd_levels + other_levels
                    if isinstance(lv.get("price"), (int, float))
                ]
                chart_trades = []
                if build_live_trades is not None:
                    for trade in build_live_trades(
                            open_signals, current_bid):
                        chart_trades.append({
                            "trade_id": (
                                f"{trade['variant_label']} "
                                f"{trade['direction']}"),
                            "direction": trade["direction"],
                            "entry": trade["entry"],
                            "stop": trade["stop"],
                            "target": trade["target"],
                            "status": "OPEN",
                            "opened_at_utc": trade.get("opened_at"),
                        })
                figure = build_trade_chart(
                    candles,
                    chart_trades
                    + (demo_stats.get("recent_trades") or []),
                    "NASDAQ TOWER · US100", levels=levels,
                    uirevision=f"trade-chart-{chart_tf}")
                if figure is not None:
                    # TradingView-style control (Andy, 12 Dec 2026):
                    # scroll wheel / trackpad over the chart zooms
                    # around the cursor, drag pans (dragmode="pan"
                    # in the figure layout), double-click resets.
                    # Streamlit defaults scrollZoom off, so it must
                    # be turned on explicitly here.
                    st.plotly_chart(
                        figure, use_container_width=True,
                        config={
                            "scrollZoom": True,
                            "doubleClick": "reset",
                            "displaylogo": False,
                            "modeBarButtonsToRemove": [
                                "lasso2d", "select2d"],
                        })
                    st.caption(
                        "Scroll to zoom · drag to pan · "
                        "double-click to reset")
                else:
                    st.caption("Chart unavailable right now.")
            except Exception:
                st.caption("Chart unavailable right now.")
        else:
            st.caption("Chart unavailable — market closed or no candles.")

    with st.expander("OPEN SHADOW SIGNALS · OPEN + RECENT",
                     expanded=False):
        if open_signals:
            st.write("**Open shadow signals**")
            st.dataframe(open_signals, use_container_width=True,
                         hide_index=True)
        else:
            st.caption("No open shadow signals.")
        recent = (summary or {}).get("recent_signals") or []
        if recent:
            st.write("**Recent shadow signals (factor tags in labels)**")
            st.dataframe(recent, use_container_width=True,
                         hide_index=True)
        else:
            st.caption(
                "No shadow signals yet — first in-session poll "
                "Monday Asia. Summary publishes from the evaluator "
                "as signals land.")

    with st.expander("OPEN NEAR-MISS AUDIT · WHICH GATES BITE",
                     expanded=False):
        if near_miss:
            st.dataframe(
                [{"Gate": gate, "Count": count}
                 for gate, count in near_miss.items()],
                use_container_width=True, hide_index=True)
        else:
            st.caption("No near-miss audit events yet.")

    with st.expander("OPEN DOL MAP · DRAW ON LIQUIDITY", expanded=False):
        if dol_map and dol_map.get("levels"):
            st.caption(dol_map.get("summary") or "")
            _pd = dol_map.get("pd_eq") or {}
            if _pd.get("available"):
                st.caption(
                    f"PD-EQ {_fmt(_pd.get('pd_eq'), 2)} · bias "
                    f"{_pd.get('bias')} (below EQ = LONG bias, above "
                    f"= SHORT; H14 logging only, never a target/gate)")
            _gaps = dol_map.get("opening_gaps") or []
            if _gaps:
                st.caption(
                    "NWOG/NDOG opening gaps (context/confluence "
                    "only, never targets): " + " · ".join(
                        f"{g.get('label')} {_fmt(g.get('price'), 2)}"
                        for g in _gaps))
            st.dataframe(
                [{"Level": lv.get("label"),
                  "Price": lv.get("price"),
                  "Side": lv.get("side"),
                  "Relation": lv.get("relation"),
                  "Distance": _fmt(lv.get("distance"), 1),
                  "Priority": lv.get("priority"),
                  "Untapped": lv.get("untapped")}
                 for lv in dol_map["levels"]],
                use_container_width=True, hide_index=True)
        else:
            st.caption("DOL map unavailable — market closed or no feed.")

    with st.expander("OPEN FACTOR SPLITS · H1–H18", expanded=False):
        st.caption(
            "Pre-registered 12 Dec 2026 (H14-H18 added 13 Dec, "
            "pre-first-session; video blend). Counts only "
            "below minimum "
            "sample (variant ≥30 closed, buckets ≥15); no factor "
            "gates until forward evidence earns it.")
        shown = False
        for variant in VARIANT_KEYS:
            factors = (((summary or {}).get("variants") or {})
                       .get(variant) or {}).get("factors") or {}
            if not factors:
                continue
            shown = True
            st.write(f"**Variant {variant}**")
            rows = []
            for factor, buckets in sorted(factors.items()):
                for bucket_name, split in sorted(buckets.items()):
                    closed = split.get("closed") or 0
                    rows.append({
                        "Factor": FACTOR_NAMES.get(
                            FACTOR_BUCKET_HYPOTHESIS.get(factor, factor),
                            factor) + f" ({factor})",
                        "Bucket": bucket_name,
                        "Closed": closed,
                        "Wins": split.get("wins") or 0,
                        "Win rate": (
                            f"{split['win_rate'] * 100:.0f}%"
                            if closed >= 15 and isinstance(
                                split.get("win_rate"), (int, float))
                            else "counts only"),
                        "Total R": _fmt(split.get("total_r"), 2),
                    })
            st.dataframe(rows, use_container_width=True, hide_index=True)
        if not shown:
            st.caption("No closed shadow trades yet — splits appear "
                       "as outcomes land.")

    _render_news()
    _render_demo_fresh(cfg, demo_closed, demo_stats)


def render_gold(cfg):
    """Gold Tower: full visual presence, strategy deferred.

    Andy, 13 Dec 2026: the tab existed but looked empty — it was
    only a banner, one line and a collapsed demo panel, with no
    scene, chart or glance.  Gold now renders like a tower (scene
    with gold accent, AT A GLANCE, chart first dropdown, level
    map, fresh demo record) while staying honest: v2.1 is
    Nasdaq-only, no gold signals, nothing trades or records.
    """
    _ensure_persistent_demo_logs()
    _prune_legacy_demo_rows()
    try:
        snapshot = cfg["get_market_snapshot"]()
    except Exception:
        snapshot = None
    market_closed = not isinstance(snapshot, dict)
    if market_closed:
        snapshot = {"market": cfg["market"], "symbol": cfg["symbol"],
                    "source": "MARKET CLOSED", "current_price": {},
                    "Daily": [], "4H": [], "1H": [], "M15": [],
                    "5M": []}
    price_data = snapshot.get("current_price") or {}
    current_bid = price_data.get("bid") if isinstance(price_data, dict) \
        else None
    current_ask = price_data.get("ask") if isinstance(price_data, dict) \
        else None
    spread = price_data.get("spread") if isinstance(price_data, dict) \
        else None
    demo_closed, demo_stats = _demo_closeout(cfg, current_bid)

    # Display-only level map from the same DOL machinery (context
    # only — gold has no strategy, signals or targets in v2.1).
    dol_map = None
    if not market_closed and build_dol_map is not None:
        try:
            dol_map = build_dol_map(snapshot)
        except Exception:
            dol_map = None

    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(
        "<div class='lava-divider'></div>"
        f"<div class='tower-banner'><span class='tower-name'>"
        f"{cfg['tower_name']}</span><span class='tower-sub'>"
        f"{cfg['tower_sub']}</span></div>",
        unsafe_allow_html=True)
    st.markdown(
        "<div class='city-state-banner city-state-dormant'>"
        "🌑 GOLD DEFERRED — R8 V2.1 IS NASDAQ-ONLY</div>"
        "<div class='city-state-banner city-state-shadow'>"
        "👁️ SHADOW WATCH RUNS ON THE NASDAQ TOWER</div>",
        unsafe_allow_html=True)
    st.markdown('<div class="city-title">THE VAULT</div>',
                unsafe_allow_html=True)
    st.markdown(
        '<div class="city-subtitle">AI TRADING CITY · MORDOR · '
        'GOLD TOWER · STRATEGY DEFERRED</div>',
        unsafe_allow_html=True)

    # AT A GLANCE — phone first, consistent with the Nasdaq tab.
    pd_eq = (dol_map or {}).get("pd_eq") or {}
    glance = [
        f"**XAU/USD {_fmt(current_bid, 2)}** · {_session_label()} · "
        f"Brisbane {_brisbane_now().strftime('%H:%M')} · "
        f"feed: {snapshot.get('source', '—')}",
        "Strategy: **DEFERRED** · v2.1 shadow proves itself on "
        "Nasdaq first · no gold signals, nothing trades",
    ]
    if pd_eq.get("available"):
        glance.append(
            f"PD-EQ context: **{pd_eq.get('bias')}** "
            f"(EQ {_fmt(pd_eq.get('pd_eq'), 2)} · PDH "
            f"{_fmt(pd_eq.get('pdh'), 2)} / PDL "
            f"{_fmt(pd_eq.get('pdl'), 2)}) · display only")
    else:
        glance.append("PD-EQ context: **—** (no prior-day levels yet)")
    glance.append(
        f"Demo record: **{demo_stats.get('total', 0)} trades · "
        f"{demo_stats.get('total_r', 0)}R** · fresh start 12 Dec "
        "2026, legacy gold history archived")
    st.markdown("  \n".join(glance))
    if st.button("↻ Refresh", key="refresh_gold"):
        st.rerun()

    # 3D Mordor scene, gold accent, honest deferred state.
    levels = (dol_map or {}).get("levels") or []
    agents = {
        "market": {
            "name": "STRATEGY · DEFERRED",
            "role": "Gold strategy deferred while v2.1 Nasdaq "
                    "shadow proves itself",
            "status": "DEFERRED", "signal": "NEUTRAL",
            "confidence": "DEFERRED", "confidence_score": 0,
            "assessment": "No gold signals in v2.1.",
            "argument": "Andy-vs-James arbitration runs on Nasdaq "
                        "first; gold follows only on evidence.",
            "objection": "Deferred is not abandoned — the tower "
                         "watches price and levels.",
            "watching": "Nasdaq shadow verdict",
            "details": ["State: DEFERRED",
                        "Signals: none — display only"],
        },
        "structure": {
            "name": "LEVEL MAP",
            "role": "Draw-on-liquidity levels, context only",
            "status": "MARKED" if dol_map else "OFFLINE",
            "signal": "NEUTRAL", "confidence_score": 0,
            "assessment": (dol_map or {}).get("summary")
                          or "No live map.",
            "argument": (dol_map or {}).get("summary")
                        or "No live map.",
            "objection": "Levels are context, never gold targets "
                         "while deferred.",
            "watching": "Asia High/Low · PDH/PD-EQ/PDL · swings",
            "details": [
                f"{lv.get('label')}: {_fmt(lv.get('price'), 2)} "
                f"({lv.get('relation') or ''})"
                for lv in levels[:10]
            ] or ["No levels in hand."],
        },
        "liquidity": {
            "name": "DEMO RECORD",
            "role": "Fresh-start gold demo book",
            "status": "FRESH", "signal": "NEUTRAL",
            "confidence_score": 0,
            "assessment": f"{demo_stats.get('total', 0)} trades · "
                          f"{demo_stats.get('total_r', 0)}R since "
                          "12 Dec 2026.",
            "argument": "Legacy gold history archived, counts "
                        "nowhere.",
            "objection": "Nothing records while deferred.",
            "watching": "Clean slate",
            "details": [f"Open: {demo_stats.get('open', 0)}",
                        f"Wins/losses: {demo_stats.get('wins', 0)}/"
                        f"{demo_stats.get('losses', 0)}"],
        },
        "fvg": {
            "name": "PD-EQ CONTEXT",
            "role": "Previous-day equilibrium, display only",
            "status": "MARKED" if pd_eq.get("available")
                      else "OFFLINE",
            "signal": "NEUTRAL", "confidence_score": 0,
            "assessment": f"Bias context: {pd_eq.get('bias') or '—'}",
            "argument": "Below EQ long context, above EQ short "
                        "context — logging language only.",
            "objection": "Context never gates or targets.",
            "watching": "PDH · PD-EQ · PDL",
            "details": [f"PDH {_fmt(pd_eq.get('pdh'), 2)}",
                        f"PD-EQ {_fmt(pd_eq.get('pd_eq'), 2)}",
                        f"PDL {_fmt(pd_eq.get('pdl'), 2)}"],
        },
        "risk": {
            "name": "RISK · DORMANT",
            "role": "No gold risk while deferred",
            "status": "DORMANT", "signal": "NEUTRAL",
            "confidence_score": 0,
            "assessment": "City off/on hold; gold deferred.",
            "argument": "1% risk rules apply when a tower trades; "
                        "gold does not.",
            "objection": "No exceptions while deferred.",
            "watching": "Mordor hold",
            "details": ["City: OFF / ON HOLD", "Gold: DEFERRED"],
        },
        "journal": {
            "name": "LEGACY CHAPTER",
            "role": "Archived gold demo history",
            "status": "ARCHIVED", "signal": "NEUTRAL",
            "confidence_score": 0,
            "assessment": "Legacy gold logs archived 12 Dec 2026.",
            "argument": "Closed chapter; living record is the "
                        "Nasdaq shadow journal.",
            "objection": "Archived numbers prove nothing forward.",
            "watching": "Saturday review",
            "details": ["Archive: data/archive/"
                        "legacy-demo-2026-12-12/"],
        },
    }
    city_data = {
        "market": cfg["market"], "price": current_bid,
        "bias": _session_label(), "direction": "DEFERRED",
        "setup_type": "GOLD DEFERRED", "action": "OBSERVE",
        "four_hour_bias": "DEFERRED",
        "one_hour_bias": "NASDAQ SHADOW",
        "fifteen_minute_bias": f"{demo_stats.get('total', 0)} DEMO",
        "frontend_trade_state": "GOLD DEFERRED — NOTHING TRADES",
        "live_market": {
            "connected": not market_closed,
            "market_closed": market_closed,
            "bid": current_bid, "ask": current_ask,
            "spread": spread,
            "timestamp_utc": snapshot.get("timestamp_utc"),
            "brisbane_time": _brisbane_now().strftime("%H:%M"),
            "account_pnl": round(
                float(demo_stats.get("total_r") or 0), 2),
            "account_equity": None, "account_currency": "R",
        },
        "trend_gate": {
            "aligned": False, "direction": None,
            "trend_4h": "DEFERRED", "trend_1h": "NASDAQ SHADOW",
            "trend_15m": "DISPLAY ONLY",
            "reason": "Gold strategy deferred in v2.1.",
        },
        "reaction_structure": {
            "M30": {"bias": "LEVELS"},
            "M15": {"bias": "CONTEXT"},
        },
        "look_ahead": {
            "scenario_count": len(levels),
            "top_scenario": (
                {"direction": levels[0].get("label"),
                 "timeframe": "context"} if levels else {}),
        },
        "final_decision": {
            "decision": "DEFERRED",
            "reason": "Nasdaq shadow first."},
        "war_council": {
            "state": "DEFERRED",
            "decision": "GOLD DEFERRED",
            "summary": "The Gold Tower watches price and levels. "
                       "Nothing trades.",
            "long_votes": 0, "short_votes": 0,
            "votes": {k: (v.get("signal") or "NEUTRAL")
                      for k, v in agents.items()},
            "confidence": 0,
            "debate": "Strategy deferred while v2.1 Nasdaq shadow "
                      "proves itself.",
            "deliberation": "Gold returns only on forward evidence "
                            "and Andy's word.",
            "weighted_long_pct": 0,
            "weighted_short_pct": 0,
            "verdict": "OBSERVE",
            "verdict_state": _session_label(),
            "verdict_reason": "Gold deferred; Mordor dormant/hold.",
        },
        "historical_pattern": {
            "status": "ARCHIVED",
            "current_development": "Legacy gold demo history "
                                   "archived 12 Dec 2026.",
            "checkpoint": "Fresh start",
            "continuations": [
                {"stage": "Gold deferred", "examples": 0,
                 "relevance": 0,
                 "pathways": ["judged after Nasdaq shadow"]}
            ],
            "observation": "Deferred is not abandoned.",
        },
        "trade_study": {"records": 0},
        "agents": agents,
        # Gold is deferred: no Nazgûl dive on the gold tower.
        "nazgul": {"mode": "hidden", "label": "", "detail": "",
                   "signal_id": None},
    }
    scene = _scene_html(cfg, city_data, summary=None)
    if scene:
        components.html(scene, height=780, scrolling=False)
    else:
        st.caption("3D Mordor scene unavailable — panels below "
                   "are live.")

    # Trade chart first among the dropdowns, same control as
    # Nasdaq (scroll zoom / drag pan / double-click reset).
    with st.expander("OPEN TRADE CHART · XAU/USD CANDLES",
                     expanded=False):
        chart_tf = st.selectbox(
            "Chart timeframe", ["5M", "M15", "1H", "4H"], index=0,
            key="trade_chart_tf_gold")
        candles = snapshot.get(chart_tf) or snapshot.get("5M") or []
        if build_trade_chart is not None and candles:
            try:
                pd_levels = [lv for lv in levels
                             if lv.get("label") in
                             ("PDH", "PD-EQ", "PDL")
                             or lv.get("kind") == "OPENING_GAP"]
                other_levels = [lv for lv in levels
                                if lv not in pd_levels][:9]
                chart_levels = [
                    {"price": lv.get("price"),
                     "label": lv.get("label"),
                     "color": ("#e8c15a"
                               if lv.get("label") == "PD-EQ"
                               else "#c98a4b"),
                     "dash": "dash" if lv.get("label") == "PD-EQ"
                     else "dot"}
                    for lv in pd_levels + other_levels
                    if isinstance(lv.get("price"), (int, float))
                ]
                figure = build_trade_chart(
                    candles, demo_stats.get("recent_trades") or [],
                    "GOLD TOWER · XAU/USD", levels=chart_levels,
                    uirevision=f"gold-trade-chart-{chart_tf}")
                if figure is not None:
                    st.plotly_chart(
                        figure, use_container_width=True,
                        config={
                            "scrollZoom": True,
                            "doubleClick": "reset",
                            "displaylogo": False,
                            "modeBarButtonsToRemove": [
                                "lasso2d", "select2d"],
                        })
                    st.caption(
                        "Scroll to zoom · drag to pan · "
                        "double-click to reset · levels are "
                        "context only while gold is deferred")
                else:
                    st.caption("Chart unavailable right now.")
            except Exception:
                st.caption("Chart unavailable right now.")
        else:
            st.caption("Chart unavailable — market closed or no "
                       "candles.")

    with st.expander("OPEN LEVEL MAP · KEY LEVELS (CONTEXT ONLY)",
                     expanded=False):
        if dol_map and levels:
            st.caption(dol_map.get("summary") or "")
            if pd_eq.get("available"):
                st.caption(
                    f"PD-EQ {_fmt(pd_eq.get('pd_eq'), 2)} · bias "
                    f"context {pd_eq.get('bias')} (display only, "
                    "never a gold target/gate while deferred)")
            st.dataframe(
                [{"Level": lv.get("label"),
                  "Price": lv.get("price"),
                  "Side": lv.get("side"),
                  "Relation": lv.get("relation"),
                  "Distance": _fmt(lv.get("distance"), 2),
                  "Priority": lv.get("priority"),
                  "Untapped": lv.get("untapped")}
                 for lv in levels],
                use_container_width=True, hide_index=True)
        else:
            st.caption("Level map unavailable — market closed or "
                       "no feed.")

    _render_news()
    _render_demo_fresh(cfg, demo_closed, demo_stats)
    st.caption(
        "Legacy gold demo history is archived under "
        "data/archive/legacy-demo-2026-12-12/ (closed chapter).")

def render_journal():
    st.markdown("### 📖 JOURNAL · LEGACY CHAPTER + LIVING SHADOW RECORD")
    st.caption(
        "Below is the legacy weekly journal — a closed chapter, "
        "entries never rewritten. The living record is now the "
        "R8 v2.1 shadow journal (signals, outcomes, near-misses, "
        "factor splits), summarised on the Nasdaq tower and read "
        "together at the Saturday review.")
    summary = _fetch_shadow_summary()
    if summary:
        st.write(
            f"**Shadow so far:** "
            f"{summary.get('counts', {}).get('signals', 0)} signals · "
            f"{summary.get('counts', {}).get('outcomes', 0)} outcomes · "
            f"last poll {summary.get('last_poll_at') or '—'}")
        for variant in VARIANT_KEYS:
            st.write(f"- Variant {VARIANT_LABELS[variant]}: "
                     f"{_variant_line(summary, variant)}")
    journal_path = PROJECT_ROOT / "JOURNAL.md"
    try:
        st.markdown(journal_path.read_text(encoding="utf-8"))
    except Exception:
        st.warning("Journal file (JOURNAL.md) could not be read.")


def _money(v):
    return f"A${v:,.0f}" if isinstance(v,(int,float)) else "—"

# --- EYE COMMAND CENTRE (Andy 24 Dec 2026) ---
# Kruksi-reel style terminal panel, our real shadow numbers.
# Shown: phone lite first screen, PC first tab, and inside the
# tower when the Eye is clicked. Inline styles so it renders
# identically in Streamlit markdown and the 3D scene overlay.
EYE_BUILD = "eye-command-centre-2026-12-24-v8"

# Eye of Sauron mark (Andy 24 Dec 2026): original inline SVG drawn
# here — flaming almond eye, vertical slit pupil, lava gradient.
# No downloaded/copyrighted artwork.
SAURON_EYE_SVG = (
    '<svg width="72" height="72" viewBox="0 0 120 120" '
    'role="img" aria-label="Eye of Sauron" '
    'style="flex:none;filter:drop-shadow(0 0 10px rgba(255,90,0,.75))">'
    '<defs>'
    '<radialGradient id="sauronIris" cx="50%" cy="50%" r="55%">'
    '<stop offset="0%" stop-color="#fff3b0"/>'
    '<stop offset="35%" stop-color="#ffc44d"/>'
    '<stop offset="70%" stop-color="#ff5a00"/>'
    '<stop offset="100%" stop-color="#8f1d00"/>'
    '</radialGradient>'
    '<linearGradient id="sauronFlame" x1="0" y1="1" x2="0" y2="0">'
    '<stop offset="0%" stop-color="#c22e00"/>'
    '<stop offset="55%" stop-color="#ff5a00"/>'
    '<stop offset="100%" stop-color="#ffd23e"/>'
    '</linearGradient>'
    '</defs>'
    # outer flame tongues
    '<g fill="url(#sauronFlame)" opacity=".95">'
    '<path d="M60 2 C66 16 78 20 76 36 C84 24 92 28 90 42 '
    'C100 34 106 44 100 56 C110 54 112 68 102 76 '
    'C110 84 102 96 90 92 C94 104 82 110 72 102 '
    'C70 114 54 116 48 104 C38 112 26 104 30 92 '
    'C18 96 10 84 18 76 C8 68 10 54 20 56 '
    'C14 44 20 34 30 42 C28 28 36 24 44 36 '
    'C42 20 54 16 60 2 Z"/>'
    '</g>'
    '<g fill="#ff8a1e" opacity=".8">'
    '<path d="M60 16 C64 26 72 30 70 40 C78 32 84 38 80 48 '
    'C88 46 90 56 82 62 C88 70 82 80 72 78 '
    'C74 88 64 92 58 84 C50 90 42 84 46 76 '
    'C36 80 30 70 38 62 C30 56 32 46 40 48 '
    'C36 38 42 32 50 40 C48 30 56 26 60 16 Z"/>'
    '</g>'
    # almond eye
    '<path d="M18 60 Q60 22 102 60 Q60 98 18 60 Z" '
    'fill="url(#sauronIris)" stroke="#ffd23e" stroke-width="2.5"/>'
    # iris + vertical slit pupil
    '<ellipse cx="60" cy="60" rx="15" ry="24" fill="#ff7a00" '
    'stroke="#7a1c00" stroke-width="1.5"/>'
    '<ellipse cx="60" cy="60" rx="3.6" ry="21" fill="#120400"/>'
    '<ellipse cx="54" cy="46" rx="2.4" ry="5" fill="#fff8d6" '
    'opacity=".9"/>'
    '</svg>')

def _esc(v):
    return _html.escape(str(v if v is not None else "—"))

def _signed_money(v):
    if isinstance(v, (int, float)):
        sign = "+" if v >= 0 else "−"
        return f"{sign}A${abs(v):,.0f}"
    return "—"

def _pnl_colour(v):
    if isinstance(v, (int, float)):
        return "#2ee66b" if v >= 0 else "#ff4d4d"
    return "#9aa4b2"

def _sparkline(points, colour):
    pts = [p[1] for p in (points or [])
           if isinstance(p, list) and len(p) > 1
           and isinstance(p[1], (int, float))]
    if len(pts) < 2:
        pts = [50000, pts[0] if pts else 50000]
    lo, hi = min(pts), max(pts)
    span = (hi - lo) or 1
    coords = " ".join(
        f"{i / (len(pts) - 1) * 100:.1f},{26 - (p - lo) / span * 22:.1f}"
        for i, p in enumerate(pts))
    return (f'<svg viewBox="0 0 100 28" preserveAspectRatio="none" '
            f'style="width:100%;height:28px;display:block">'
            f'<polyline points="{coords}" fill="none" '
            f'stroke="{colour}" stroke-width="2" '
            f'vector-effect="non-scaling-stroke"/></svg>')

def _pct(v):
    return f"{v*100:.0f}%" if isinstance(v,(int,float)) else "—"

def _bar(pct, colour):
    pct = max(0.0, min(100.0, pct or 0))
    return (f'<div style="height:8px;background:#1a0b06;border-radius:99px;'
            f'overflow:hidden;margin-top:4px"><div style="height:100%;'
            f'width:{pct:.0f}%;background:{colour}"></div></div>')

def eye_panel_html(summary, price=None):
    """Eye command centre v6 (Andy 24 Dec 2026).

    Visual language matched to the kruksi reel dashboard frame:
    near-black panels, Mordor lava accents, big
    balance header with trades/wins/losses, left AGENTS column of
    stacked cards, right LIVE FLOW chips + central stage with big
    circular icons, four stat boxes, trade-details chart beside
    activity, session-result strip and trade log. Style only --
    every number is our real shadow data, labelled as such.
    """
    summary = summary or {}
    dash = summary.get("dashboard") or {}
    sim = summary.get("sim_account") or {}
    towers = sim.get("towers") or {}
    variants = summary.get("variants") or {}
    stats = dash.get("variant_stats") or {}
    open_signals = (dash.get("open_signals") or summary.get("open_signals") or [])
    if price is None:
        live = summary.get("live_price") or {}
        price = live.get("bid") if isinstance(live, dict) else live
    if price is None:
        price = (dash.get("feed") or {}).get("bid")
    bias = dash.get("bias") or {}
    regime = dash.get("regime") or {}
    feed = dash.get("feed") or {}
    agg = sim.get("city_aggregate_forward") or {}
    counts = summary.get("counts") or {}
    pending = dash.get("pending_limits") or []
    open_by_variant = {}
    for sig in open_signals:
        if isinstance(sig, dict):
            open_by_variant.setdefault(sig.get("variant"), []).append(sig)

    GOLD = "#ff5a00"; GOLD2 = "#ffc44d"; INK = "#cfc6bb"
    MUT = "#c98a4b"; DIM = "#766b62"; RED = "#ff5a4e"; GRN = "#3ddc74"
    PANEL = ("background:linear-gradient(180deg,#121009,#0d0b0a);"
             "border:1px solid #30221b;border-top:2px solid #7a4a22;border-radius:12px;"
             "padding:12px 14px;box-sizing:border-box")
    LAB = ("font-size:10px;letter-spacing:2px;color:%s;"
           "text-transform:uppercase;font-weight:700" % MUT)
    MONO = "font-family:ui-monospace,Menlo,Consolas,monospace"

    def pnl_c(v):
        return GRN if isinstance(v, (int, float)) and v >= 0 else RED

    # --- totals across towers (scale only, never pooled) ---
    equities = [((towers.get(v) or {}).get("forward") or {}).get("equity")
                for v in VARIANT_KEYS]
    total_equity = sum(e for e in equities if isinstance(e, (int, float)))
    start_equity = 50000 * len(VARIANT_KEYS)
    wins = sum((stats.get(v) or {}).get("wins") or 0 for v in VARIANT_KEYS)
    losses = sum((stats.get(v) or {}).get("losses") or 0
                 for v in VARIANT_KEYS)
    scratches = sum((stats.get(v) or {}).get("scratches") or 0 for v in VARIANT_KEYS)
    trades = wins + losses + scratches
    win_rate = (wins / trades) if trades else None
    today_pnl = agg.get("today_pnl_dollars")
    total_pnl = agg.get("total_pnl_dollars")
    if not isinstance(total_pnl, (int, float)):
        total_pnl = total_equity - start_equity
    last_poll = feed.get("last_poll_at") or summary.get("last_poll_at") or "—"
    session = bias.get("sub_session") or "—"
    bias_score = bias.get("session_bias_score")

    # --- header (reel: logo ring, title, balance, T/W/L) ---
    def hstat(value, label, colour=INK):
        return (f'<div style="text-align:center;min-width:54px">'
                f'<div style="font-size:26px;font-weight:800;color:{colour};'
                f'line-height:1">{value}</div>'
                f'<div style="font-size:10px;color:{MUT};margin-top:3px">'
                f'{label}</div></div>')

    header = (
        '<div style="display:flex;justify-content:space-between;'
        'align-items:flex-start;gap:14px;flex-wrap:wrap">'
        '<div style="display:flex;gap:14px;align-items:flex-start;'
        'min-width:250px;flex:1">'
        # Eye of Sauron SVG mark (v7, Andy 24 Dec 2026)
        + SAURON_EYE_SVG
        + '<div>'
        f'<div style="font-family:Cinzel,Georgia,serif;font-size:30px;font-weight:900;letter-spacing:.14em;text-shadow:0 0 18px rgba(255,90,0,.65);'
        f'line-height:1.05;color:#ffd9a0">MORDOR <span style="color:{GOLD}">'
        f'Eye</span></div>'
        f'<div style="font-size:12px;color:{MUT};margin-top:5px;{MONO}">'
        f'<span style="color:{GOLD}">●</span> shadow running · {session} · '
        f'US100 {_fmt(price)}</div>'
        f'<div style="display:inline-block;margin-top:7px;border:1px solid '
        f'{GOLD};color:{GOLD2};border-radius:6px;padding:2px 10px;'
        f'font-size:10px;letter-spacing:2px;font-weight:800">EXECUTOR · '
        f'MORDOR OFF</div>'
        f'<div style="font-size:11px;color:{DIM};margin-top:6px;'
        f'font-style:italic">every trade gets a reason</div>'
        '</div></div>'
        '<div style="display:flex;gap:18px;align-items:flex-start;'
        'flex-wrap:wrap">'
        f'<div style="text-align:right"><div style="font-size:32px;'
        f'font-weight:900;color:#fff;line-height:1">{_money(total_equity)}'
        f'</div><div style="font-size:10px;color:{MUT};margin-top:3px">'
        f'closed forward equity · {len(VARIANT_KEYS)} towers × A$50k</div>'
        f'<div style="font-size:12px;font-weight:800;color:{pnl_c(total_pnl)};'
        f'margin-top:2px">{_signed_money(total_pnl)} all-time</div></div>'
        + hstat(trades, "fwd closed")
        + hstat(wins, "wins", GOLD)
        + hstat(losses, "losses", RED)
        + '</div></div>'
        f'<div style="font-size:10px;color:{DIM};margin-top:8px;{MONO}">'
        f'Build {EYE_BUILD} · data as of {_esc(str(summary.get("generated_at") or last_poll)[:19])} UTC · simulated A$500/R · shadow only · '
        f'{counts.get("signals", 0)} signals · {counts.get("outcomes", 0)} '
        f'outcomes (incl. research-tag) · last poll {_esc(str(last_poll)[:19])} · '
        f'aggregate is scale only, variants never pooled</div>')

    # --- left AGENTS column (reel stacked cards) ---
    agent_icons = [("EYE", "◎", "FEED"), ("GUARDIAN", "▲", "CHECK"),
                   ("SCANNER", "⌖", "SCAN"), ("RESEARCH", "✦", "TAG"),
                   ("SIZER", "◐", "SIZE"), ("LOGGER", "▤", "WRITE"),
                   ("EXECUTOR", "»", "FILL")]
    agents = dash.get("agents") or []
    agent_cards = ""
    for a in agents:
        name = str(a.get("name") or "AGENT")
        icon, tag = "●", "LIVE"
        for key, ic, tg in agent_icons:
            if key in name.upper():
                icon, tag = ic, tg
                break
        tag = str(a.get("kind") or tag)
        agent_cards += (
            f'<div style="{PANEL};margin-bottom:9px">'
            f'<div style="display:flex;align-items:center;gap:9px">'
            f'<span style="width:30px;height:30px;border-radius:50%;flex:none;'
            f'border:2px solid {GOLD};color:{GOLD2};display:flex;'
            f'align-items:center;justify-content:center;font-size:15px;'
            f'font-weight:900">{icon}</span>'
            f'<span style="font-size:14px;font-weight:900;letter-spacing:1px;'
            f'color:{GOLD};flex:1">{_esc(name)}</span>'
            f'<span style="border:1px solid #7a4a22;color:{GOLD2};'
            f'border-radius:5px;padding:1px 7px;font-size:9px;'
            f'letter-spacing:1.5px;font-weight:800">{tag}</span></div>'
            f'<div style="font-size:11.5px;color:{INK};margin-top:6px">'
            f'{_esc(a.get("role"))}</div>'
            f'<div style="font-size:12.5px;font-weight:800;color:{GOLD2};'
            f'margin-top:3px">{_esc(a.get("status"))}</div>'
            f'<div style="font-size:11px;color:{MUT};margin-top:2px;{MONO}">'
            f'{_esc(a.get("detail"))}</div></div>')
    if not agent_cards:
        agent_cards = (f'<div style="{PANEL};color:{MUT};font-size:12px">'
                       'Agent status arrives with the next summary '
                       'publish.</div>')
    left_col = (
        f'<div style="display:flex;justify-content:space-between;'
        f'align-items:center;margin-bottom:9px"><span style="{LAB}">'
        f'Agents</span><span style="font-size:11px;color:{MUT};{MONO}">'
        f'{len(agents)} roles · 1 live poll</span></div>' + agent_cards)

    # --- LIVE FLOW chips (reel ticker chips) ---
    chips_src = []
    for sig in open_signals[:4]:
        chips_src.append((
            f'{str(sig.get("variant") or "").replace("V2.1-", "")} '
            f'{str(sig.get("direction") or "").upper()}',
            f'@ {_fmt(sig.get("entry"))} · {_esc(sig.get("dol_label"))}' + (" · RETROACTIVE" if sig.get("retroactive") else ""),
            RED))
    for p in pending:
        if len(chips_src) >= 4:
            break
        chips_src.append((
            f'{str(p.get("variant") or "").replace("V2.1-", "")} '
            f'{str(p.get("direction") or "").upper()}',
            f'{_esc(p.get("level"))} @ {_fmt(p.get("limit_price"))} · '
            f'{_fmt(p.get("planned_rr"), 2)}R', GOLD))
    while len(chips_src) < 4:
        chips_src.append(("WATCHING", "no limit armed", DIM))
    chips = "".join(
        f'<div style="{PANEL};padding:8px 11px;flex:1;min-width:118px">'
        f'<div style="font-size:14px;font-weight:900;color:#fff">{t} '
        f'<span style="color:{c};font-size:10px">●</span></div>'
        f'<div style="font-size:10.5px;color:{MUT};{MONO};margin-top:2px">'
        f'{s}</div></div>' for t, s, c in chips_src[:4])
    flow = (
        f'<div style="display:flex;justify-content:space-between;'
        f'align-items:center;margin-bottom:8px"><span style="{LAB}">'
        f'Live flow · scan &gt; check &gt; size &gt; exec &gt; log</span>'
        f'<span style="font-size:11px;color:{MUT};{MONO}">'
        f'{len(pending)} armed · {len(open_signals)} open shadow</span></div>'
        f'<div style="display:flex;gap:8px;flex-wrap:wrap">{chips}</div>')

    # --- central stage (reel big circles + dotted field) ---
    bias_txt = ("—" if bias_score is None else
                f"{bias_score:+d}" if isinstance(bias_score, (int, float))
                else str(bias_score))
    bias_word = ("SHORT BIAS (established)" if isinstance(bias_score, (int, float)) and bias_score <= -2 else "LONG BIAS (established)" if isinstance(bias_score, (int, float)) and bias_score >= 2 else "lean only · not established (|score|<2, no disarm)" if isinstance(bias_score, (int, float)) and bias_score != 0 else "NEUTRAL")
    stage = (
        f'<div style="{PANEL};margin-top:9px;position:relative;'
        f'background-image:radial-gradient(rgba(255,90,0,.20) 1px,'
        f'transparent 1.4px);background-size:26px 26px">'
        '<div style="display:flex;justify-content:space-around;'
        'align-items:center;gap:10px;flex-wrap:wrap;padding:8px 0">'
        f'<div style="text-align:center">'
        f'<div style="width:84px;height:84px;border-radius:50%;margin:auto;'
        f'border:3px solid {GOLD};display:flex;align-items:center;'
        f'justify-content:center;font-size:30px;font-weight:900;'
        f'color:{GOLD2};box-shadow:0 0 22px rgba(255,90,0,.30)">'
        f'{bias_txt}</div>'
        f'<div style="font-size:11px;font-weight:900;letter-spacing:1.5px;'
        f'color:{GOLD};margin-top:7px">SESSION BIAS</div>'
        f'<div style="font-size:10.5px;color:{MUT};{MONO}">{bias_word} · '
        f'EMA {_esc(bias.get("ema_trend"))}</div></div>'
        f'<div style="text-align:center;color:{DIM};font-size:11px;{MONO}">'
        f'US100 {_fmt(price)}<br><span style="color:{MUT}">pass &gt; size '
        f'&gt; enter</span><br>{_esc(regime.get("composite"))} / '
        f'{_esc(regime.get("vol_bucket"))} vol</div>'
        f'<div style="text-align:center">'
        f'<div style="width:84px;height:84px;border-radius:50%;margin:auto;'
        f'border:3px solid {GOLD};display:flex;align-items:center;'
        f'justify-content:center;box-shadow:0 0 22px rgba(255,90,0,.35)">'
        f'<div style="width:38px;height:38px;border-radius:50%;'
        f'border:3px solid {GOLD2};display:flex;align-items:center;'
        f'justify-content:center"><div style="width:12px;height:12px;'
        f'border-radius:50%;background:{GOLD}"></div></div></div>'
        f'<div style="font-size:11px;font-weight:900;letter-spacing:1.5px;'
        f'color:{GOLD};margin-top:7px">EXECUTOR</div>'
        f'<div style="font-size:10.5px;color:{MUT};{MONO}">'
        f'{"OPEN " + str(len(open_signals)) if open_signals else "FLAT"} · '
        f'MORDOR OFF</div></div>'
        '</div></div>')

    # --- four stat boxes (reel blocked/allocation/journal/last pnl) ---
    log = dash.get("trade_log") or dash.get("recent_outcomes") or []
    last = log[0] if log else {}
    near = summary.get("near_miss_counts") or {}
    blocked = (dash.get("audit_counts") or {}).get("blocked_gate")
    if not isinstance(blocked, (int, float)):
        blocked = sum(v for v in near.values() if isinstance(v, (int, float)))
    stat_boxes = [
        ("⚠ BLOCKED", f"{blocked:,}", "gate-block audits (excl. sweeps/pending flags)"),
        ("◐ ALLOCATION", "A$500", "1% risk per 1R, per tower"),
        ("▤ JOURNAL", f"#{counts.get('outcomes', 0)}",
         f"{counts.get('signals', 0)} signals logged"),
        ("↗ LAST P&L",
         _signed_money(last.get("pnl_dollars")) if last else "—",
         (f"{str(last.get('variant') or '').replace('V2.1-', '')} "
          f"{last.get('outcome_r', 0):+.2f}R closed" if last
          else "no closed trade yet")),
    ]
    stats_row = (
        '<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:9px">'
        + "".join(
            f'<div style="{PANEL};flex:1;min-width:118px;padding:9px 11px">'
            f'<div style="{LAB}">{t}</div>'
            f'<div style="font-size:19px;font-weight:900;color:#fff;'
            f'margin-top:3px">{v}</div>'
            f'<div style="font-size:10.5px;color:{MUT};{MONO}">{s}</div>'
            f'</div>' for t, v, s in stat_boxes)
        + '</div>')

    # --- trade details chart + activity (reel lower split) ---
    curves = dash.get("equity_curves_aud") or {}
    colours = [GOLD, "#ffd9a0", "#c98a4b", GOLD2, "#7a4a22", RED,
               "#ffd9a0", MUT]
    series, allpts = [], []
    for i, v in enumerate(VARIANT_KEYS):
        pts = [pt[1] for pt in (curves.get(v) or [])
               if isinstance(pt, list) and len(pt) > 1
               and isinstance(pt[1], (int, float))]
        if len(pts) > 1:
            series.append((VARIANT_LABELS[v].split(" ·")[0], pts,
                           colours[i % len(colours)]))
            allpts += pts
    if series:
        lo, hi = min(allpts), max(allpts)
        span = (hi - lo) or 1
        lines = ""
        for name, pts, col in series:
            coords = " ".join(
                f"{j / (len(pts) - 1) * 600:.0f},"
                f"{138 - (p - lo) / span * 126:.0f}"
                for j, p in enumerate(pts))
            wdt = "2.6" if col == GOLD else "1.4"
            lines += (f'<polyline points="{coords}" fill="none" '
                      f'stroke="{col}" stroke-width="{wdt}" '
                      f'vector-effect="non-scaling-stroke" opacity="0.95"/>')
        legend = " · ".join(
            f'<span style="color:{c}">■ {n} {_money(p[-1])}</span>'
            for n, p, c in series)
        chart_svg = (
            f'<svg viewBox="0 0 600 150" preserveAspectRatio="none" '
            f'style="width:100%;height:150px;display:block;margin-top:6px;'
            f'background:rgba(0,0,0,.45);border-radius:8px">{lines}</svg>'
            f'<div style="font-size:10.5px;color:{MUT};{MONO};margin-top:5px">'
            f'{legend}</div>')
    else:
        chart_svg = (f'<div style="font-size:12px;color:{MUT};padding:22px 0">'
                     'Equity curves draw after the first forward closes.'
                     '</div>')
    activity_rows = "".join(
        f'<div style="font-size:11.5px;color:{INK};{MONO};padding:4px 0;'
        f'border-top:1px solid #1a0b06">'
        f'{_esc(str(o.get("closed_at") or "")[11:16])} '
        f'<b style="color:{GOLD2}">'
        f'{_esc(str(o.get("variant") or "").replace("V2.1-", ""))}</b> '
        f'{_esc(o.get("direction"))} {_esc(o.get("exit_reason"))} '
        f'<b style="color:{pnl_c(o.get("pnl_dollars"))}">'
        f'{(o.get("outcome_r") or 0):+.2f}R</b></div>'
        for o in log[:6]) or (
        f'<div style="font-size:12px;color:{MUT};{MONO}">'
        'Initializing eight towers…</div>')
    details = (
        '<div style="display:flex;gap:9px;flex-wrap:wrap;margin-top:9px">'
        f'<div style="{PANEL};flex:1.35;min-width:260px">'
        f'<div style="display:flex;justify-content:space-between">'
        f'<span style="{LAB}">Trade details · equity A$</span>'
        f'<span style="font-size:10.5px;color:{MUT};{MONO}">forward · '
        f'per close</span></div>{chart_svg}</div>'
        f'<div style="{PANEL};flex:1;min-width:220px">'
        f'<div style="display:flex;justify-content:space-between">'
        f'<span style="{LAB}">Eye / activity</span>'
        f'<span style="font-size:10.5px;color:{MUT};{MONO}">'
        f'{len(log)} events</span></div>{activity_rows}</div>'
        '</div>')

    # --- session result strip (reel) ---
    prog = 50.0
    if total_equity and start_equity:
        prog = max(2.0, min(98.0, 50 + (total_equity - start_equity)
                            / start_equity * 500))
    session_result = (
        f'<div style="{PANEL};margin-top:9px">'
        f'<div style="display:flex;justify-content:space-between">'
        f'<span style="{LAB}">Session result</span>'
        f'<span style="font-size:10.5px;color:{MUT};{MONO}">{session} · '
        f'feed {_esc(feed.get("poll_status"))} · '
        f'{_esc(feed.get("cadence"))}</span></div>'
        f'<div style="display:flex;justify-content:space-between;'
        f'font-size:12px;{MONO};margin-top:7px"><span style="color:{MUT}">'
        f'START</span><b style="color:#fff">{_money(start_equity)}</b></div>'
        f'<div style="display:flex;justify-content:space-between;'
        f'font-size:12px;{MONO}"><span style="color:{MUT}">NOW</span>'
        f'<b style="color:#fff">{_money(total_equity)}</b></div>'
        f'<div style="position:relative;height:3px;background:#1a0b06;'
        f'border-radius:99px;margin:10px 0 8px">'
        f'<span style="position:absolute;left:{prog:.0f}%;top:-4px;'
        f'width:11px;height:11px;border-radius:50%;background:{GOLD};'
        f'box-shadow:0 0 10px rgba(255,90,0,.8)"></span></div>'
        f'<div style="display:flex;justify-content:space-between;'
        f'flex-wrap:wrap;gap:8px;font-size:11.5px;{MONO};color:{MUT}">'
        f'<span>{wins} W / {losses} L · '
        f'{_pct(win_rate)} win rate</span>'
        f'<span style="color:{pnl_c(today_pnl)}">today '
        f'{_signed_money(today_pnl)}</span>'
        f'<span style="color:{GOLD2}">real shadow data</span></div></div>')

    right_col = flow + stage + stats_row + details + session_result

    # --- variant trade cards (Mordor terminal) ---
    variant_cards = ""
    for v in VARIANT_KEYS:
        short = VARIANT_LABELS[v].split(" ·")[0]
        fwd = (towers.get(v) or {}).get("forward") or {}
        bucket = variants.get(v) or {}
        st = stats.get(v) or {}
        opens = open_by_variant.get(v) or []
        badge = (
            f'<span style="background:{RED};color:#fff;font-size:9.5px;'
            f'font-weight:900;padding:2px 8px;border-radius:99px;'
            f'letter-spacing:1px">● {"RETROACTIVE OPEN" if all(x.get("retroactive") for x in opens) else "LIVE IN TRADE"}</span>' if opens else
            f'<span style="border:1px solid #7a4a22;color:{MUT};'
            f'font-size:9.5px;font-weight:800;padding:2px 8px;'
            f'border-radius:99px;letter-spacing:1px">WATCHING</span>')
        trade_lines = ""
        for sig in opens:
            entry = sig.get("entry")
            stop = sig.get("original_stop") or sig.get("stop")
            active_stop = sig.get("active_stop") or stop
            target = sig.get("target") or sig.get("dol_price")
            direction = str(sig.get("direction") or "").upper()
            live_r = None
            if all(isinstance(x, (int, float))
                   for x in (price, entry, stop)) and entry != stop:
                sign = 1 if direction == "LONG" else -1
                live_r = sign * (price - entry) / abs(entry - stop)
            live_text = (
                f'<b style="color:{pnl_c(live_r)}">{live_r:+.2f}R / '
                f'{_signed_money(live_r * 500)}</b>'
                if live_r is not None else "live R —")
            prog_html = ""
            if all(isinstance(x, (int, float))
                   for x in (price, entry, active_stop, target)) and target != active_stop:
                if direction == "SHORT":
                    pct = ((active_stop - price) / (active_stop - target) * 100
                           if active_stop != target else 0)
                else:
                    pct = (price - active_stop) / (target - active_stop) * 100
                pct = max(0.0, min(100.0, pct))
                prog_html = (
                    f'<div style="font-size:10px;color:{MUT};{MONO};'
                    f'margin-top:5px">ACTIVE STOP {_fmt(active_stop)} → TARGET '
                    f'{_fmt(target)} · {pct:.0f}% of way</div>'
                    f'<div style="height:7px;background:#1a0b06;'
                    f'border-radius:99px;overflow:hidden;margin-top:3px">'
                    f'<div style="height:100%;width:{pct:.0f}%;'
                    f'background:{GOLD}"></div></div>')
            trade_lines += (
                f'<div style="font-size:12px;color:{INK};margin-top:7px;'
                f'border-top:1px solid #30221b;padding-top:7px">'
                f'<b style="color:{GOLD2}">{direction}</b> @ {_fmt(entry)} · '
                f'active stop {_fmt(active_stop)}'
                + (f' (orig {_fmt(stop)}, hybrid +{sig.get("hybrid_lock_floor_r")}R locked)' if active_stop != stop else '')
                + f' · target {_fmt(target)} ({_esc(sig.get("dol_label"))})'
                + (f' · 50% partial @ {_fmt(sig.get("eq_partial_price"))} PD EQ' if sig.get("eq_partial_price") else '')
                + (' · RETROACTIVE fill, excluded from forward equity' if sig.get("retroactive") else '')
                + '<br>'
                f'<span style="{MONO};font-size:11px;color:{MUT}">planned '
                f'{_fmt(sig.get("planned_rr"), 2)}R · </span>{live_text}'
                f'{prog_html}</div>')
        if not opens:
            pend = [p for p in pending if p.get("variant") == v]
            if pend:
                p = pend[0]
                dist = ""
                if isinstance(price, (int, float)) and isinstance(
                        p.get("limit_price"), (int, float)):
                    dist = f' · {abs(p["limit_price"] - price):.0f}pt away'
                trade_lines = (
                    f'<div style="font-size:11.5px;color:{MUT};{MONO};'
                    f'margin-top:7px">Limit armed: {_esc(p.get("direction"))} '
                    f'{_esc(p.get("level"))} @ {_fmt(p.get("limit_price"))}'
                    f'{dist} · {_fmt(p.get("planned_rr"), 2)}R</div>')
        pnl = fwd.get("total_pnl_dollars")
        variant_cards += (
            f'<div style="{PANEL}">'
            f'<div style="display:flex;justify-content:space-between;'
            f'align-items:center;gap:8px">'
            f'<span style="font-size:15px;font-weight:900;letter-spacing:1px;'
            f'color:{GOLD}">VARIANT {_esc(short)}</span>{badge}</div>'
            f'<div style="font-size:10.5px;color:{DIM};{MONO}">'
            f'{_esc(VARIANT_LABELS[v])}</div>'
            f'<div style="font-size:25px;font-weight:900;color:#fff;'
            f'margin-top:5px">{_money(fwd.get("equity"))}</div>'
            f'<div style="font-size:12px;font-weight:800;'
            f'color:{pnl_c(pnl)}">{_signed_money(pnl)} total · today '
            f'{_signed_money(fwd.get("today_pnl_dollars"))}</div>'
            + _sparkline((curves or {}).get(v), GOLD if (pnl or 0) >= 0
                         else RED)
            + f'<div style="font-size:11px;color:{MUT};{MONO};'
            f'line-height:1.65">DD '
            f'{_money(fwd.get("drawdown_from_peak_dollars"))} · '
            f'{st.get("wins") or 0}W/{st.get("losses") or 0}L fwd · '
            f'WR {_pct(st.get("win_rate"))} · PF '
            f'{_fmt(st.get("profit_factor"), 2)}<br>avg '
            f'{_fmt(st.get("avg_r"), 2)}R · best '
            f'{_fmt(st.get("best_r"), 2)}R · worst '
            f'{_fmt(st.get("worst_r"), 2)}R · total '
            f'{st.get("total_r") or 0:+.2f}R fwd</div>{trade_lines}</div>')

    # --- levels / leaderboard / pending / trade log ---
    levels = [("PDH", bias.get("pdh")), ("VAH", bias.get("vah")),
              ("POC", bias.get("poc")), ("PD EQ", bias.get("pd_eq")),
              ("VAL", bias.get("val")), ("PDL", bias.get("pdl"))]
    lv = [(n, val) for n, val in levels if isinstance(val, (int, float))]
    level_rows = ""
    if lv and isinstance(price, (int, float)):
        lo = min([val for _, val in lv] + [price])
        hi = max([val for _, val in lv] + [price])
        span = (hi - lo) or 1
        for n, val in sorted(lv, key=lambda x: -x[1]):
            pos = (val - lo) / span * 100
            dist = val - price
            level_rows += (
                f'<div style="display:grid;grid-template-columns:52px 1fr '
                f'118px;gap:8px;align-items:center;font-size:11px;{MONO};'
                f'padding:2px 0"><span style="color:{GOLD2}">{n}</span>'
                f'<span style="position:relative;height:6px;'
                f'background:#1a0b06;border-radius:99px">'
                f'<span style="position:absolute;left:{pos:.0f}%;top:-3px;'
                f'width:3px;height:12px;background:{GOLD}"></span></span>'
                f'<span style="color:{INK}">{_fmt(val)} '
                f'<span style="color:{pnl_c(dist)}">({dist:+.0f}pt)</span>'
                f'</span></div>')
    board = dash.get("leaderboard") or []
    if not board:
        board = [{"variant": v,
                  "pnl_dollars": ((towers.get(v) or {}).get("forward")
                                  or {}).get("total_pnl_dollars") or 0}
                 for v in VARIANT_KEYS]
        board.sort(key=lambda d: d["pnl_dollars"], reverse=True)
    board_rows = ""
    for i, d in enumerate(board):
        v = d.get("variant")
        st = stats.get(v) or d
        fwd = (towers.get(v) or {}).get("forward") or {}
        board_rows += (
            f'<div style="display:grid;grid-template-columns:26px 52px 1fr '
            f'auto;gap:8px;font-size:11.5px;{MONO};padding:5px 0;'
            f'border-top:1px solid #1a0b06;align-items:center">'
            f'<span style="color:{GOLD};font-weight:900">#{i + 1}</span>'
            f'<b style="color:#fff">'
            f'{_esc(str(v).replace("V2.1-", ""))}</b>'
            f'<span style="color:{MUT}">WR {_pct(st.get("win_rate"))} · PF '
            f'{_fmt(st.get("profit_factor"), 2)} · avg '
            f'{_fmt(st.get("avg_r"), 2)}R</span>'
            f'<b style="color:{pnl_c(d.get("pnl_dollars"))}">'
            f'{_money(fwd.get("equity"))} · '
            f'{_signed_money(d.get("pnl_dollars"))}</b></div>')
    pending_lines = "".join(
        f'<div style="font-size:11.5px;color:{INK};{MONO};padding:4px 0;'
        f'border-top:1px solid #1a0b06"><b style="color:{GOLD2}">'
        f'{_esc(p.get("variant"))} {_esc(p.get("direction"))}</b> '
        f'{_esc(p.get("level"))} @ {_fmt(p.get("limit_price"))} · stop '
        f'{_fmt(p.get("stop"))} · target {_fmt(p.get("target"))} · '
        f'{_fmt(p.get("planned_rr"), 2)}R'
        + (f' · {abs(p["limit_price"] - price):.0f}pt away'
           if isinstance(price, (int, float))
           and isinstance(p.get("limit_price"), (int, float)) else '')
        + '</div>' for p in pending[:16]) or (
        f'<div style="font-size:12px;color:{MUT}">None armed.</div>')
    log_rows = "".join(
        f'<div style="display:grid;grid-template-columns:44px 62px 1fr auto;'
        f'gap:8px;font-size:11px;{MONO};padding:5px 0;'
        f'border-top:1px solid #1a0b06;align-items:center">'
        f'<b style="color:{GOLD2}">'
        f'{_esc(str(o.get("variant") or "").replace("V2.1-", ""))}</b>'
        f'<span style="color:{MUT}">{_esc(o.get("direction"))}</span>'
        f'<span style="color:{MUT}">{_esc(o.get("origin_label"))} · '
        f'{_fmt(o.get("entry"))}→{_fmt(o.get("exit_price"))} · '
        f'{_esc(o.get("exit_reason"))} · '
        f'{_esc(str(o.get("closed_at") or "")[:16])}</span>'
        f'<b style="color:{pnl_c(o.get("pnl_dollars"))}">'
        f'{(o.get("outcome_r") or 0):+.2f}R / '
        f'{_signed_money(o.get("pnl_dollars"))}</b></div>'
        for o in log[:20]) or (
        f'<div style="font-size:12px;color:{MUT};{MONO}">'
        'Watching key levels…</div>')

    head = (f'<div style="font-size:12px;font-weight:900;letter-spacing:2px;'
            f'color:{GOLD};margin:16px 0 8px">%s</div>')
    style_tag = (
        "<style>"
        "@media (max-width:820px){.eye4-body{grid-template-columns:1fr!important}"
        ".eye4-agents{display:grid;grid-template-columns:1fr 1fr;gap:9px}"
        ".eye4-agents>div{margin-bottom:0!important}}"
        "@media (max-width:520px){.eye4-agents{grid-template-columns:1fr}}"
        "</style>")
    return (
        style_tag
        + '<div id="eyeCommandCentre" style="background:#050403;'
        'border:1px solid #30221b;border-radius:16px;padding:14px 16px;'
        'font-family:-apple-system,BlinkMacSystemFont,Inter,Segoe UI,'
        'Roboto,sans-serif;color:#cfc6bb;box-sizing:border-box;width:100%;'
        'box-shadow:0 0 32px rgba(255,90,0,.08)">'
        # top bar (mac dots removed v6, Andy 24 Dec 2026)
        f'<div style="display:flex;align-items:center;'
        f'padding-bottom:10px;border-bottom:1px solid #1a0b06;'
        f'margin-bottom:12px">'
        f'<span style="flex:1;text-align:center;font-size:11px;'
        f'color:{DIM};{MONO}">Mordor Eye · eight towers · log first</span>'
        f'</div>'
        + header
        + '<div class="eye4-body" style="display:flex;flex-wrap:wrap;'
        'gap:12px;margin-top:14px;align-items:flex-start">'
        + f'<div style="flex:0 1 292px;min-width:min(292px,100%)">'
        + f'<div style="display:flex;justify-content:space-between;'
        + f'align-items:center;margin-bottom:9px"><span style="{LAB}">'
        + f'Agents</span><span style="font-size:11px;color:{MUT};{MONO}">'
        + f'{len(agents)} roles · 1 live poll</span></div>'
        + f'<div class="eye4-agents">{agent_cards}</div></div>'
        + f'<div style="flex:1 1 430px;min-width:min(430px,100%)">'
        + f'{right_col}</div>'
        + '</div>'
        + (head % "VARIANTS · LIVE &amp; EQUITY")
        + '<div style="display:grid;grid-template-columns:'
        'repeat(auto-fit,minmax(228px,1fr));gap:9px">'
        + variant_cards + '</div>'
        + '<div style="display:flex;gap:9px;flex-wrap:wrap;margin-top:12px">'
        + f'<div style="{PANEL};flex:1;min-width:260px">'
        + f'<div style="{LAB}">Levels map · price {_fmt(price)} · '
        + f'{_esc(bias.get("price_vs_value"))}</div>{level_rows}</div>'
        + f'<div style="{PANEL};flex:1;min-width:260px">'
        + f'<div style="{LAB}">Leaderboard</div>{board_rows}</div>'
        + f'<div style="{PANEL};flex:1;min-width:260px">'
        + f'<div style="{LAB}">Pending queue ({len(pending)})</div>'
        + f'{pending_lines}</div></div>'
        + (head % "TRADE LOG")
        + f'<div style="{PANEL}"><div style="display:flex;'
        + f'justify-content:space-between"><span style="{LAB}">'
        + f'Last 20 forward closes (corrections applied)</span><span style="font-size:10.5px;'
        + f'color:{MUT};{MONO}">Mordor Eye / {trades} fwd closed</span></div>'
        + f'{log_rows}</div>'
        + '</div>')

def render_command_centre(summary):
    """Agent/equity command centre (Andy 24 Dec 2026, kruksi-style
    information density, our real shadow data)."""
    summary = summary or {}
    dash = summary.get("dashboard") or {}
    sim = summary.get("sim_account") or {}
    towers = sim.get("towers") or {}
    st.markdown("#### 🏰 COMMAND CENTRE · AGENTS & EQUITY")
    st.markdown(eye_panel_html(summary), unsafe_allow_html=True)
    st.caption("Build " + EYE_BUILD + " · simulated live "
               "A$50k per tower · A$500/R · shadow only · Mordor off")
    # Agent team status
    agents = dash.get("agents") or []
    if agents:
        cols = st.columns(2)
        for i, a in enumerate(agents):
            with cols[i % 2]:
                st.markdown(
                    f"**{a.get('name')}** · {a.get('status')}  \n"
                    f"{a.get('role')} — {a.get('detail')}")
    else:
        st.write("Agent status arrives with the next summary publish.")
    # Bias / regime / feed strip
    bias = dash.get("bias") or {}; regime = dash.get("regime") or {}
    feed = dash.get("feed") or {}
    st.markdown(
        f"**Session** {bias.get('sub_session') or '—'} · "
        f"**bias score** {bias.get('session_bias_score')} · "
        f"**EMA** {bias.get('ema_trend') or '—'} · "
        f"**regime** {regime.get('composite') or '—'}/"
        f"{regime.get('vol_bucket') or '—'} vol · "
        f"**Asia** {regime.get('asia_bucket') or '—'}  \n"
        f"PDH {_fmt(bias.get('pdh'))} · EQ {_fmt(bias.get('pd_eq'))} · "
        f"PDL {_fmt(bias.get('pdl'))} · POC {_fmt(bias.get('poc'))} · "
        f"{bias.get('price_vs_value') or ''}  \n"
        f"**Feed** {feed.get('poll_status') or '—'} · "
        f"{feed.get('cadence') or ''} · last poll "
        f"{feed.get('last_poll_at') or summary.get('last_poll_at') or '—'}")
    # Tower equity table
    st.markdown("#### Towers · equity / today / drawdown")
    rows = []
    for v in VARIANT_KEYS:
        fwd = (towers.get(v) or {}).get("forward") or {}
        bucket = ((summary.get("dashboard") or {}).get("variant_stats") or {}).get(v) or {}
        rows.append({
            "Tower": VARIANT_LABELS[v].split(" ·")[0],
            "Equity": _money(fwd.get("equity")),
            "P&L": (f"{fwd.get('total_pnl_dollars'):+,.0f}"
                    if isinstance(fwd.get("total_pnl_dollars"),(int,float)) else "—"),
            "Today": (f"{fwd.get('today_pnl_dollars'):+,.0f}"
                      if isinstance(fwd.get("today_pnl_dollars"),(int,float)) else "—"),
            "Drawdown": _money(fwd.get("drawdown_from_peak_dollars")),
            "W/L fwd": f"{bucket.get('wins') or 0}/{bucket.get('losses') or 0}",
            "R": f"{bucket.get('total_r') or 0:+.2f}",
        })
    st.dataframe(rows, use_container_width=True, hide_index=True)
    # Equity curves (forward, A$)
    curves = dash.get("equity_curves_aud") or {}
    series = {}
    for v in VARIANT_KEYS:
        pts = [pt[1] for pt in (curves.get(v) or [])
               if isinstance(pt, list) and len(pt) > 1
               and isinstance(pt[1], (int, float))]
        if len(pts) > 1:
            series[VARIANT_LABELS[v].split(" ·")[0]] = pts
    if series:
        st.markdown("#### Equity curves · A$ (forward, per closed trade)")
        longest = max(len(v) for v in series.values())
        chart = {k: v + [v[-1]] * (longest - len(v))
                 for k, v in series.items()}
        st.line_chart(chart, height=220)
    # Pending limits
    pending = dash.get("pending_limits") or []
    st.markdown(f"#### Pending limits ({len(pending)})")
    if not pending:
        st.write("None armed right now.")
    for row in pending:
        st.write(f"- **{row.get('variant')} {row.get('direction')}** "
                 f"{row.get('level')} @ {_fmt(row.get('limit_price'))} · "
                 f"stop {_fmt(row.get('stop'))} · target "
                 f"{_fmt(row.get('target'))} · "
                 f"{_fmt(row.get('planned_rr'),2)}R")
    # Recent outcomes with dollars
    outcomes = dash.get("recent_outcomes") or []
    st.markdown("#### Recent outcomes")
    if not outcomes:
        st.write("None yet in this summary.")
    for o in outcomes[:10]:
        st.write(f"- {o.get('variant')} {o.get('direction')} "
                 f"{o.get('origin_label') or ''} "
                 f"**{o.get('outcome_r'):+.2f}R / "
                 f"A${o.get('pnl_dollars'):+,.0f}** · "
                 f"{o.get('exit_reason') or ''} · "
                 f"{str(o.get('closed_at') or '')[:16]}")


def render_lite():
    """Phone-lite dashboard: numbers only, no 3D scene or live evaluation.

    Reached via ?lite=1. Reads only the published shadow summary so it
    loads fast on a phone. Desktop view is untouched.
    """
    st.markdown(
        "<style>*{box-sizing:border-box}"
        ".stApp{background:#050403;color:#cfc6bb;overflow-x:hidden}"
        ".block-container{padding:0.6rem 0.8rem;width:100%;max-width:min(640px,100vw);"
        "font-size:17px;line-height:1.55;overflow-wrap:break-word}"
        "iframe{max-width:100%!important;width:100%!important}"
        "button{min-height:52px;width:100%;font-size:17px}"
        "h3{color:#ffd9a0}</style>", unsafe_allow_html=True)
    summary = _fetch_shadow_summary() or {}
    now = _brisbane_now()
    st.markdown("### 👁️ MORDOR LITE")
    st.caption(f"{now:%a %d %b %H:%M} Brisbane · {_session_label(now)} · "
               "shadow only, nothing trades · Mordor off")
    live = summary.get("live_price") or {}
    bid = live.get("bid") if isinstance(live, dict) else live
    st.markdown(f"**US100 {_fmt(bid)}** · last poll "
                f"{summary.get('last_poll_at') or '—'} · "
                f"{summary.get('poll_status') or '—'}")
    if st.button("↻ Refresh", key="refresh_lite"):
        _fetch_shadow_summary.clear()
        st.rerun()
    # Eye command centre FIRST on phone (Andy 24 Dec: could not
    # find it below the banner). Big tap target, open by default.
    if "eye_open" not in st.session_state:
        st.session_state.eye_open = True
    if st.button("👁 ENTER THE EYE · COMMAND CENTRE",
                 key="eye_toggle_lite"):
        st.session_state.eye_open = not st.session_state.eye_open
    if st.session_state.eye_open:
        st.markdown(eye_panel_html(summary, price=bid),
                    unsafe_allow_html=True)

    # Live trade banner (Andy, 18 Dec): numbers only, ticks in place
    # by polling the published live_tick.json — no 3D scene/canvas.
    components.html(
        """
<style>*{box-sizing:border-box}html,body{margin:0;padding:0 0 6px;width:100%;
 max-width:100vw;overflow-x:hidden;overflow-y:visible;height:auto}
.lt-bar{position:relative;height:10px;margin:6px 0 2px;border:1px solid rgba(190,120,70,.55);border-radius:5px;background:linear-gradient(90deg,rgba(255,82,82,.35),rgba(255,179,71,.25) 45%,rgba(46,204,113,.35))}
.lt-fill{position:absolute;left:0;top:0;bottom:0;border-radius:5px;background:rgba(255,224,163,.55);transition:width .6s ease}
.lt-fill.down{background:rgba(255,107,94,.55)}
.lt-fill.up{background:rgba(46,204,113,.55)}
.lt-entry-tick{position:absolute;top:-3px;bottom:-3px;width:2px;background:#ffd9a0}
.lt-marker{position:absolute;top:50%;width:12px;height:12px;border-radius:50%;background:#fff;border:2px solid #7a4a22;transform:translate(-50%,-50%);transition:left .6s ease}
.lt-bar-labels{display:flex;justify-content:space-between;font-size:11px;letter-spacing:1px;color:#a68a6d}
.lt-chart{width:100%;height:130px;display:block;margin:8px 0 2px;background:rgba(0,0,0,.35);border:1px solid rgba(190,120,70,.35);border-radius:8px}
.lt-chart-legend{display:flex;flex-wrap:wrap;gap:4px 12px;font-size:11px;letter-spacing:1px;color:#a68a6d}</style>
<div id="lite-banner" style="font-family:system-ui,sans-serif;width:100%;
 max-width:100%;overflow-wrap:break-word;word-break:break-word;
 background:linear-gradient(180deg,#1a0f06,#0d0b0a);border:1px solid #7a4a22;
 border-radius:10px;padding:12px 14px 16px;color:#cfc6bb;font-size:17px;
 line-height:1.5">👁️ Live banner loading…</div>
<script>
const TICK="https://raw.githubusercontent.com/oniwldn/AI-Trading-City/master/data/live_tick.json";
const fmt=(v,d=1)=>(v==null||isNaN(v))?"—":Number(v).toLocaleString(undefined,{minimumFractionDigits:d,maximumFractionDigits:d});
// Lightweight live chart (Andy, 18 Dec): plain SVG line from the
// published M1 closes, entry/stop/target lines per open trade,
// redrawn on each 20s tick. No charting library.
function chart(hist,open,bid){
 const pts=hist.filter(p=>Array.isArray(p)&&isFinite(p[0])&&isFinite(p[1]))
               .map(p=>[Number(p[0]),Number(p[1])]);
 if(bid!=null&&isFinite(bid)){
  const nowS=Date.now()/1000;
  if(!pts.length||nowS>pts[pts.length-1][0])pts.push([nowS,Number(bid)]);
  else pts[pts.length-1][1]=Number(bid);
 }
 if(pts.length<2)return "";
 const levels=[];const seen=new Set();
 for(const s of open){
  for(const [kind,val,col] of [["ENTRY",s.entry,"#ffd9a0"],
      ["STOP",s.stop,"#ff7b72"],["TARGET",s.target??s.dol_price,"#7ee787"]]){
   if(val==null||!isFinite(val))continue;
   const key=kind+":"+Number(val).toFixed(1);
   if(seen.has(key))continue;seen.add(key);
   levels.push({kind,val:Number(val),col});
  }
 }
 let lo=Math.min(...pts.map(p=>p[1])),hi=Math.max(...pts.map(p=>p[1]));
 for(const l of levels){lo=Math.min(lo,l.val);hi=Math.max(hi,l.val);}
 const pad=Math.max((hi-lo)*0.08,1);lo-=pad;hi+=pad;
 const t0=pts[0][0],t1=Math.max(pts[pts.length-1][0],t0+60);
 const X=t=>((t-t0)/(t1-t0)*100).toFixed(2);
 const Y=v=>((hi-v)/(hi-lo)*100).toFixed(2);
 const line=pts.map((p,i)=>(i?"L":"M")+X(p[0])+" "+Y(p[1])).join(" ");
 const up=pts[pts.length-1][1]>=pts[0][1];
 let svg='<svg class="lt-chart" viewBox="0 0 100 100" preserveAspectRatio="none" aria-label="US100 live chart">';
 for(const l of levels){
  svg+='<line x1="0" x2="100" y1="'+Y(l.val)+'" y2="'+Y(l.val)+'" stroke="'+l.col+
       '" stroke-width="1" stroke-dasharray="3 2" vector-effect="non-scaling-stroke" opacity="0.85"/>';
 }
 svg+='<path d="'+line+'" fill="none" stroke="'+(up?"#7ee787":"#ff7b72")+
      '" stroke-width="1.6" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>';
 const last=pts[pts.length-1];
 svg+='<circle cx="'+X(last[0])+'" cy="'+Y(last[1])+'" r="1.6" fill="#fff" vector-effect="non-scaling-stroke"/></svg>';
 const mins=Math.round((t1-t0)/60);
 let legend='<div class="lt-chart-legend"><span>US100 · last '+mins+'m</span>'+
   '<span>HI '+fmt(hi-pad)+'</span><span>LO '+fmt(lo+pad)+'</span>';
 for(const l of levels){
  legend+='<span style="color:'+l.col+'">'+l.kind+' '+fmt(l.val)+'</span>';
 }
 return svg+legend+"</div>";
}
async function tick(){
 try{
  const r=await fetch(TICK+"?t="+Date.now(),{cache:"no-store"});
  const d=await r.json();
  const lp=d.live_price||{}; const bid=(typeof lp==="object")?(lp.bid??lp.price):lp;
  const open=d.open_signals||[];
  let h="<b>US100 "+fmt(bid)+"</b> · live banner · shadow only";
  h+=chart(d.price_history||[],open,bid);
  if(!open.length){h+="<br>No open shadow trade — city watching.";}
  for(const s of open){
   const dir=(s.direction||"").toUpperCase();
   const risk=Math.abs(s.entry-s.stop);
   let liveR=null;
   if(bid!=null&&risk>0){liveR=((dir==="LONG"?bid-s.entry:s.entry-bid)/risk);}
   const col=liveR==null?"#cfc6bb":(liveR>=0?"#7ee787":"#ff7b72");
   const tgt=(s.target??s.dol_price);
   h+="<br><b>"+(s.variant||"")+" "+dir+"</b> entry "+fmt(s.entry)+
      " · stop "+fmt(s.stop)+" · target "+fmt(tgt)+
      " ("+(s.dol_label||"—")+") · planned "+fmt(s.planned_rr,2)+"R"+
      (liveR==null?"":" · <b style='color:"+col+"'>"+(liveR>=0?"+":"")+liveR.toFixed(2)+"R live</b>");
   // Live stop→entry→target progress bar (Andy, 18 Dec), same
   // design as the city popup: gradient track, fill to live price,
   // entry tick, price marker moving on each 20s tick.
   const span=tgt-s.stop;
   if(bid!=null&&span){
    const clamp=v=>Math.min(100,Math.max(0,v));
    const prog=clamp((bid-s.stop)/span*100);
    const entryPct=clamp((s.entry-s.stop)/span*100);
    const cls=liveR==null?"":(liveR>=0?"up":"down");
    h+='<div class="lt-bar"><span class="lt-fill '+cls+'" style="width:'+prog.toFixed(1)+'%"></span>'+
       '<span class="lt-entry-tick" style="left:'+entryPct.toFixed(1)+'%"></span>'+
       '<span class="lt-marker" style="left:'+prog.toFixed(1)+'%"></span></div>'+
       '<div class="lt-bar-labels"><span>STOP '+fmt(s.stop)+'</span><span>ENTRY '+fmt(s.entry)+'</span><span>TARGET '+fmt(tgt)+'</span></div>';
   }
  }
  document.getElementById("lite-banner").innerHTML=h;
  resize();
  requestAnimationFrame(resize);
  setTimeout(resize,80); setTimeout(resize,350);
 }catch(e){/* keep last banner */}
}
// Auto-size the iframe to the banner (Andy, 19 Dec: box cut off
// again after the chart landed). Measure the rendered box incl.
// border, add breathing room, and re-check whenever layout moves
// (font swap, text autosizing, rotation) so nothing clips.
let lastH=0;
function resize(){
 const el=document.getElementById("lite-banner");
 if(!el)return;
 const h=Math.ceil(el.getBoundingClientRect().height)+22;
 if(Math.abs(h-lastH)<2)return;
 lastH=h;
 window.parent.postMessage({isStreamlitMessage:true,
  type:"streamlit:setFrameHeight",height:h},"*");
}
window.addEventListener("resize",resize);
if(window.ResizeObserver){
 const ro=new ResizeObserver(resize);
 ro.observe(document.getElementById("lite-banner"));
}
if(document.fonts&&document.fonts.ready)document.fonts.ready.then(resize);
// Re-post periodically even if unchanged: if an early resize was
// missed before the parent was listening, the iframe would stay
// at its starting height with a giant black gap (Andy, 19 Dec).
setInterval(()=>{lastH=0;resize();},2000);
resize();
tick(); setInterval(tick,20000);
</script>
""", height=285 + 125 * len(summary.get("open_signals") or []),
        scrolling=False)

    open_signals = summary.get("open_signals") or []
    st.markdown(f"#### Open shadow trades ({len(open_signals)})")
    if not open_signals:
        st.write("None — city is watching.")
    for sig in open_signals:
        st.write(
            f"- **{sig.get('variant')} {sig.get('direction')}** "
            f"entry {_fmt(sig.get('entry'))} · stop "
            f"{_fmt(sig.get('stop'))} · target "
            f"{_fmt(sig.get('target') or sig.get('dol_price'))} "
            f"({sig.get('dol_label') or '—'}) · planned "
            f"{_fmt(sig.get('planned_rr'), 2)}R")

    st.markdown("#### Variants")
    for variant in VARIANT_KEYS:
        st.write(f"- **{VARIANT_LABELS[variant]}** — "
                 f"{_variant_line(summary, variant)}")

    recent = summary.get("recent_signals") or []
    day_start = now.replace(hour=9, minute=0, second=0, microsecond=0)
    if now < day_start:
        day_start -= timedelta(days=1)
    todays = []
    for sig in recent:
        closed = sig.get("closed_at")
        if not closed:
            continue
        try:
            when = datetime.fromisoformat(
                str(closed).replace("Z", "+00:00")).astimezone(BRISBANE_TZ)
        except Exception:
            continue
        if when >= day_start and isinstance(sig.get("outcome_r"),
                                            (int, float)):
            todays.append((when, sig))
    st.markdown("#### Today (from 9am Brisbane)")
    if not todays:
        st.write("No closed shadow trades yet today.")
    for when, sig in sorted(todays, key=lambda item: item[0]):
        st.write(f"- {when:%H:%M} {sig.get('variant')} "
                 f"{sig.get('direction')} **{sig['outcome_r']:+.2f}R**")

    sweeps = summary.get("recent_sweeps") or []
    st.markdown("#### Recent sweeps")
    if not sweeps:
        st.write("None recorded.")
    for sweep in sweeps[:8]:
        st.write(f"- {sweep.get('origin_label')} "
                 f"{_fmt(sweep.get('origin_price'))} — looking "
                 f"{sweep.get('direction')}")

    st.markdown("#### Recent signals")
    for sig in recent[:10]:
        outcome = sig.get("outcome_r")
        tail = (f" → {outcome:+.2f}R"
                if isinstance(outcome, (int, float)) else " → open")
        st.write(f"- {sig.get('variant')} {sig.get('direction')} "
                 f"@ {_fmt(sig.get('entry'))}{tail}")
    st.caption("Full 3D city: add ?full=1 to the address. "
               "Phones get this lite view automatically.")


from data import gold_source as _gold_source
from data import nasdaq_source as _nasdaq_source

NASDAQ_TOWER = {
    "key": "nasdaq", "market": "US100", "symbol": "US100",
    "live_label": "US100", "tower_name": "NASDAQ TOWER",
    "tower_sub": "US100 · R8 v2.1 shadow watch · OANDA live",
    "tower_spire": "NASDAQ TOWER · US100", "lava_accent": "0xff7335",
    "demo_log": "demo_trades.csv",
    "get_market_snapshot": _nasdaq_source.get_market_snapshot,
}
GOLD_TOWER = {
    "key": "gold", "market": "XAU/USD", "symbol": "XAU/USD",
    "live_label": "XAU/USD", "tower_name": "GOLD TOWER",
    "tower_sub": "XAU/USD · deferred in v2.1",
    "tower_spire": "GOLD TOWER · XAU/USD", "lava_accent": "0xffb51f",
    "demo_log": "demo_trades_xauusd.csv",
    "get_market_snapshot": _gold_source.get_market_snapshot,
}

def _is_mobile_ua():
    """True for phone browsers (Andy, 18 Dec: Chrome app/bookmark
    strips ?lite=1, so phones must get lite by default)."""
    try:
        ua = str(st.context.headers.get("User-Agent", "")).lower()
    except Exception:
        return False
    return any(token in ua for token in (
        "iphone", "android", "mobile", "ipod"))


_qp = st.query_params
_lite_param = str(_qp.get("lite", "")).lower() in ("1", "true", "yes")
_full_param = str(_qp.get("full", "")).lower() in ("1", "true", "yes")
if _lite_param or (_is_mobile_ua() and not _full_param):
    render_lite()
    st.stop()

_tab_cmd, _tab_nasdaq, _tab_gold, _tab_journal = st.tabs(
    ["👁 EYE · COMMAND CENTRE", "NASDAQ TOWER · US100",
     "GOLD TOWER · XAU/USD", "📖 JOURNAL"])
with _tab_cmd:
    render_command_centre(_fetch_shadow_summary() or {})
with _tab_nasdaq:
    render_nasdaq(NASDAQ_TOWER)
with _tab_gold:
    render_gold(GOLD_TOWER)
with _tab_journal:
    render_journal()
