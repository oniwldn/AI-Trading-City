"""
AI Trading City
MORDOR V3 — THE LIVING CITY

WAR COUNCIL V5 — HISTORICAL FINGERPRINT + TRADE STUDY

This version keeps the existing trading agents and city while adding
historical setup fingerprinting to the Trade Journal.

The Trade Study layer compares feature combinations, shows why a case
matched or differed, and remains non-voting evidence.

Simulation only.
"""

import csv
import io
import json
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

try:
    # MetaTrader5 is Windows-only. Without it the live tick
    # bridge stays disconnected and the dashboard falls back
    # to market-closed mode; nothing here places orders.
    import MetaTrader5 as mt5
except ImportError:  # pragma: no cover - non-Windows
    mt5 = None


# ============================================================
# PROJECT PATH
# ============================================================
# app.py lives at the repo root, so PROJECT_ROOT is its own
# directory. (It was parent.parent, which pointed at the folder
# ABOVE the repo — the Trade Journal then read an empty
# historical_trades.csv outside the repo instead of data/.)
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# ============================================================
# TRADING CITY IMPORTS
# ============================================================

# (The combined dashboard does not use the auto-chain market_source:
# each tower has its own OANDA-only source — data/nasdaq_source.py
# and data/gold_source.py — wired in the tower configs at the bottom
# of this file. No Twelve Data fallback anywhere in this app.)
from agents.market_structure import analyze_market as analyze_structure
from agents.liquidity_sweep import analyze_liquidity
from agents.displacement import analyze_displacement
from agents.fvg_detector import analyze_fvgs
from agents.fvg_retest import analyze_fvg_retests
from agents.setup_engine import build_setup
from agents.entry_validator import validate_entry
from agents.trade_study import analyze_trade_study
from agents.trend_alignment import check_trend_alignment
from agents.key_level_engine import analyze_market as analyze_key_levels
from agents.reaction_structure_engine import analyze_market as analyze_reaction_structure
from agents.look_ahead_engine import analyze_look_ahead
from agents.execution_engine import analyze_execution
from agents.final_decision import evaluate_final_decision, get_strategy
from execution.demo_trader import (
    record_demo_trade,
    read_demo_rows,
    update_demo_trades,
    demo_summary,
    set_persist_hook,
    last_persist_status,
    retry_persist,
)
# Blend strategy (R8 + Socrates rewire, approved 12 Dec 2026).
# Display-only while STRATEGY=legacy (the default): the panel shows
# the magnet map and state machine, but the legacy chain still
# decides and records.  Optional at import time like the other
# modules — without it the tower renders as before.
try:
    from agents.blend_engine import evaluate_blend
except Exception:  # pragma: no cover - blend module missing
    evaluate_blend = None
# Persistent demo log (2026-12-03): the Streamlit deployment's
# local disk is wiped on sleep/redeploy, which lost DEMO-001.
# execution/github_log.py syncs each tower's log from the GitHub
# repo on startup and pushes it back after every write — the repo
# is the source of truth. Optional at import time like the chart
# and indicators modules: without it the app behaves as before
# (local log only).
try:
    from execution import github_log as _github_log
except Exception:  # pragma: no cover - persistence module missing
    _github_log = None
# Andy-directed pending orders ("tell the city when to trade",
# 2026-12-04): a pending order at a key level fills as a paper
# trade the moment live price touches it. Optional at import
# time like the other execution modules: without it the tower
# renders as before, just without the pending-orders panel.
try:
    from execution import pending_orders as _pending_orders
except Exception:  # pragma: no cover - pending orders missing
    _pending_orders = None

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
                # Pending orders use the same GitHub-backed persistence
                # as the demo logs: sync down on startup, push back
                # after every change (add / fill / cancel).
                if _pending_orders is not None:
                    try:
                        _pending_orders.sync_pending_orders_from_github(
                            PROJECT_ROOT, token=token
                        )
                    except Exception:
                        pass
                    def _orders_persist_hook(orders_path, _token=token):
                        try:
                            return _pending_orders.push_pending_orders_to_github(
                                orders_path, token=_token
                            )
                        except Exception as exc:
                            return False, f"persist push raised: {exc}"

                    _pending_orders.set_pending_orders_persist_hook(
                        _orders_persist_hook
                    )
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
# Trade chart is optional at import time: build_trade_chart() imports
# Plotly lazily and returns None when it is missing, so the app never
# crashes over a chart library. Plotly is a declared dependency
# (requirements.txt), so Streamlit Cloud installs it on deploy.
try:
    from execution.trade_chart import build_trade_chart
except Exception:  # pragma: no cover - chart module missing
    build_trade_chart = None
# Indicators are optional at import time too: analyze_indicators()
# is pure candle maths (no broker, no orders), but the tower must
# never fail to render because an indicator module is missing.
try:
    from execution.indicators import analyze_indicators
except Exception:  # pragma: no cover - indicators module missing
    analyze_indicators = None
# News calendar is optional at import time too: the tower must never
# fail to render because the news feed or module is missing. The feed
# is Forex Factory's free weekly calendar (no key); times are UTC in
# the feed and converted to Brisbane inside the module.
try:
    from execution.news_calendar import (
        BRISBANE_TZ,
        get_high_impact_events,
        next_event_within,
        past_today,
        upcoming_high_impact,
    )
except Exception:  # pragma: no cover - news module missing
    BRISBANE_TZ = None
    get_high_impact_events = None
    next_event_within = None
    past_today = None
    upcoming_high_impact = None
# Trade-history learning is optional at import time too: it only
# reads history CSVs and displays what was learned. The tower must
# never fail to render because the learning module is missing, and
# nothing it learns ever becomes a vote, rule or gate.
try:
    from execution.trade_history import (
        analyze_histories,
        load_all_histories,
        normalise_symbol,
    )
except Exception:  # pragma: no cover - trade-history module missing
    analyze_histories = None
    load_all_histories = None
    normalise_symbol = None
from data.city_state import is_city_on


# ============================================================
# PAGE
# ============================================================

st.set_page_config(
    page_title="AI Trading City — Mordor V3",
    page_icon="👁️",
    layout="wide",
    initial_sidebar_state="collapsed",
)


# ============================================================
# LIVE TICK BRIDGE — NON-DESTRUCTIVE CATHEDRAL DATA CHANNEL
# ============================================================

# The 3D Cathedral must never be rebuilt just to refresh a price.
# This small local HTTP bridge keeps a lightweight MT5 tick stream
# running in the Streamlit process. The browser-side Three.js scene
# polls this endpoint without triggering a Streamlit rerun.
#
# IMPORTANT: this bridge is DISPLAY DATA ONLY. It does not place,
# modify or close orders, and it does not change any trading engine.

LIVE_BRIDGE_HOST = "127.0.0.1"
LIVE_BRIDGE_PORT = 8765
LIVE_BRIDGE_URL = f"http://{LIVE_BRIDGE_HOST}:{LIVE_BRIDGE_PORT}/tick"
LIVE_BRIDGE_LOCK = threading.Lock()


@st.cache_resource
def start_live_tick_bridge():
    state = {
        "connected": False,
        "symbol": "NAS100.a",
        "bid": None,
        "ask": None,
        "spread": None,
        "tick_time": None,
        "account_pnl": None,
        "account_balance": None,
        "account_equity": None,
        "account_currency": None,
        "account_positions": 0,
        "updated_utc": None,
        "error": None,
    }

    class TickHandler(BaseHTTPRequestHandler):
        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self):
            if self.path.split("?", 1)[0] != "/tick":
                self.send_response(404)
                self.end_headers()
                return

            with LIVE_BRIDGE_LOCK:
                payload = dict(state)

            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            return

    server = ThreadingHTTPServer((LIVE_BRIDGE_HOST, LIVE_BRIDGE_PORT), TickHandler)

    def update_loop():
        while True:
            try:
                if mt5 is None:
                    with LIVE_BRIDGE_LOCK:
                        state.update({
                            "connected": False,
                            "error": (
                                "MetaTrader5 not available on this "
                                "machine (Windows-only). Live tick "
                                "bridge disabled."
                            ),
                        })
                    time.sleep(0.5)
                    continue
                with LIVE_BRIDGE_LOCK:
                    if mt5.initialize():
                        account = mt5.account_info()
                        account_update = {}
                        if account is not None:
                            account_update = {
                                "account_pnl": float(account.profit),
                                "account_balance": float(account.balance),
                                "account_equity": float(account.equity),
                                "account_currency": str(account.currency),
                            }
                            try:
                                positions = mt5.positions_get()
                                account_update["account_positions"] = len(positions) if positions is not None else 0
                            except Exception:
                                account_update["account_positions"] = 0
                        tick = mt5.symbol_info_tick("NAS100.a")
                        if tick is not None:
                            state.update({
                                "connected": True,
                                **account_update,
                                "symbol": "NAS100.a",
                                "bid": float(tick.bid),
                                "ask": float(tick.ask),
                                "spread": float(tick.ask - tick.bid),
                                "tick_time": int(tick.time),
                                "updated_utc": datetime.now(timezone.utc).isoformat(),
                                "error": None,
                            })
                        else:
                            state.update({
                                "connected": False,
                                **account_update,
                                "error": str(mt5.last_error()),
                            })
                        mt5.shutdown()
                    else:
                        state.update({
                            "connected": False,
                            "error": str(mt5.last_error()),
                        })
            except Exception as exc:
                with LIVE_BRIDGE_LOCK:
                    state.update({
                        "connected": False,
                        "error": str(exc),
                    })
            time.sleep(0.5)

    thread = threading.Thread(target=update_loop, name="AITradingCityLiveTick", daemon=True)
    thread.start()

    server_thread = threading.Thread(
        target=server.serve_forever,
        name="AITradingCityTickHTTP",
        daemon=True,
    )
    server_thread.start()

    return LIVE_BRIDGE_URL


LIVE_TICK_URL = start_live_tick_bridge()


# ============================================================
# TRADING DATA — LIVE BACKEND BUS
# ============================================================

# The Cathedral is a frontend for the existing backend engines.
# Trading logic remains in the backend modules; this file collects
# their outputs and presents them visually.
#
# Serialize the main market snapshot against the lightweight tick reader
# so the two MT5 connections never access the terminal simultaneously.
# (Each tower's snapshot comes from its own market source —
# OANDA practice by default. No Twelve Data fallback: both towers
# run on OANDA only, by Andy's call 2026-12-03.)


def _fvg_zones_with_status(candles, max_bars_back=100):
    """Nephew_Sam_-style FVG zones: detection + fill/inversion status.

    Detection is the same 3-candle gap as agents.fvg_detector
    (candle 1 high < candle 3 low = bullish, candle 1 low >
    candle 3 high = bearish), over at most the last
    ``max_bars_back`` candles per timeframe.

    Fill rule — candle CLOSE through only: a zone is OPEN until
    a later candle CLOSES through its near edge (bullish below
    its lower bound, bearish above its upper bound). A wick
    touching the zone does NOT fill it. A closed-through zone
    flips to an iFVG (support <-> resistance) and stays listed
    with its flipped role. If price later closes back through
    the far edge, the zone is FILLED (fully consumed) and is
    dropped from the list. Display-only: never feeds the setup
    engine, the trend gate or the War Council.
    """
    window = list(candles or [])[-max_bars_back:]
    zones = []
    for fvg in analyze_fvgs(window):
        lo, hi = fvg["lower_bound"], fvg["upper_bound"]
        bullish = fvg["type"] == "BULLISH_FVG"
        status = "OPEN"
        for c in window[fvg["candle"]:]:
            close = c.get("close") if isinstance(c, dict) else None
            if close is None:
                continue
            if status == "OPEN":
                if bullish and close < lo:
                    status = "IFVG"
                elif not bullish and close > hi:
                    status = "IFVG"
            elif status == "IFVG":
                if bullish and close > hi:
                    status = "FILLED"
                    break
                elif not bullish and close < lo:
                    status = "FILLED"
                    break
        if status == "OPEN":
            role = "SUPPORT" if bullish else "RESISTANCE"
        elif status == "IFVG":
            role = "RESISTANCE" if bullish else "SUPPORT"
        else:
            role = "—"
        zones.append({**fvg, "status": status, "role": role})
    return zones



def render_tower(cfg):
    """Render one tower of the combined city (one instrument).

    Runs the full backend pipeline for this tower's instrument —
    live snapshot, engines, War Council, demo trading — then renders
    the 3D city, AT A GLANCE and panels. Called once per tower
    (Nasdaq, then Gold) from the tabs at the bottom of this file.
    Engine calibration constants are set per tower before the engines
    run; the shared engine modules are otherwise identical.
    """
    # Persistent demo log: restore both towers' logs from the
    # GitHub repo before anything records or updates a trade
    # (once per process — no-op on later renders).
    _ensure_persistent_demo_logs()

    import agents.setup_engine as _setup_engine
    import agents.look_ahead_engine as _look_ahead_engine
    import agents.fvg_detector as _fvg_detector
    import agents.market_structure as _market_structure
    import agents.execution_engine as _execution_engine
    import agents.key_level_engine as _key_level_engine
    import agents.reaction_structure_engine as _reaction_engine

    # This tower's own demo log, passed explicitly to every
    # demo-trader call below. NEVER point the shared
    # execution.demo_trader module global at it: Streamlit runs
    # each visitor session in its own thread in one process, so
    # mutating that one global per tower raced across sessions —
    # on 2026-12-03 a Nasdaq plan (DEMO-001, LIVE_OANDA_US100)
    # was written into the gold log and instantly closed -1R by
    # a $3,731 gold bid against a ~27k stop. Explicit log_path
    # + symbol on every call makes the towers independent.

    # --- Per-tower calibration (strategy rules unchanged) ---
    _setup_engine.ZONE_BUFFER = cfg["zone_buffer"]
    _setup_engine.KEY_LEVEL_BUFFER = cfg["key_level_buffer"]
    _setup_engine.KEY_LEVEL_GUARD_POINTS = cfg["key_level_guard_points"]
    _setup_engine.MARKET = cfg["market"]
    _look_ahead_engine.MIN_STOP_BUFFER_POINTS = cfg["look_ahead_stop_buffer"]
    _look_ahead_engine.MIN_TP_BUFFER_POINTS = cfg["look_ahead_tp_buffer"]
    _look_ahead_engine.MARKET = cfg["market"]
    _fvg_detector.FVG_STRONG_MIN = cfg["fvg_strong_min"]
    _fvg_detector.FVG_MEDIUM_MIN = cfg["fvg_medium_min"]
    _market_structure.MARKET = cfg["market"]
    _execution_engine.MARKET = cfg["market"]
    _execution_engine.SYMBOL = cfg["mt5_symbol"]
    _key_level_engine.MARKET = cfg["market"]
    _reaction_engine.MARKET = cfg["market"]
    _reaction_engine.SYMBOL = cfg["mt5_symbol"]

    _demo_log_path = PROJECT_ROOT / "data" / cfg["demo_log"]
    _demo_symbol = cfg["symbol"]  # "US100" Nasdaq, "XAU/USD" gold

    # Master on/off switch (data/city_state.json). OFF by default:
    # the city watches live prices but records no new demo trades
    # until Andy says "fire up Mordor".
    city_on = is_city_on()

    with LIVE_BRIDGE_LOCK:
        snapshot = cfg["get_market_snapshot"]()

    active_source_label = cfg["get_active_source_label"]()

    # Weekend / market-closed mode:
    # The Cathedral must remain usable even when this tower has no live data.
    # We deliberately do NOT invent prices, candles, trends, setups or trade
    # permissions. The trading engines simply remain idle until live market data
    # is available again.
    market_closed_mode = not isinstance(snapshot, dict)

    if market_closed_mode:
        snapshot = {
            "market": cfg["market"],
            "symbol": cfg["symbol"],
            "source": f"{active_source_label} — MARKET CLOSED",
            "timestamp_utc": None,
            "current_price": {
                "bid": None,
                "ask": None,
                "spread": None,
                "utc_time": None,
                "brisbane_time": None,
            },
            "Daily": [],
            "4H": [],
            "1H": [],
            "M30": [],
            "M15": [],
            "5M": [],
        }

        structure = {
            "4H": {"bias": None},
            "1H": {"bias": None},
            "15M": {"bias": None},
        }
        setup = {}
        entry_validation = {}
        sweeps = []
        displacements = []
        fvgs = []
        retests = []
        historical_map = {}
        reaction_structure = {}
        look_ahead = {}
        execution_analysis = {}
        final_decision = {}
    else:
        structure = analyze_structure(snapshot)
        setup = build_setup(snapshot)
        entry_validation = validate_entry(snapshot)

        sweeps = analyze_liquidity(snapshot["15M"])
        displacements = analyze_displacement(snapshot["15M"])
        fvgs = analyze_fvgs(snapshot["15M"])
        retests = analyze_fvg_retests(snapshot["15M"])

        historical_map = analyze_key_levels(snapshot)
        reaction_structure = analyze_reaction_structure(snapshot)
        look_ahead = analyze_look_ahead(snapshot)
        execution_analysis = analyze_execution(snapshot, historical_map)
        # Final decision runs after indicators + blend evaluation
        # below, so the blend chain gets its full context in one
        # pass (no setup built twice).  Legacy ignores the context.
        final_decision = {}

    current_price_data = snapshot.get("current_price", {})
    current_bid = current_price_data.get("bid") if isinstance(current_price_data, dict) else current_price_data
    current_ask = current_price_data.get("ask") if isinstance(current_price_data, dict) else None
    spread = current_price_data.get("spread") if isinstance(current_price_data, dict) else None

    # Price sanity guard (2026-12-04 fix — the Nasdaq tower showed
    # 25,000.9 / 23,912.6 against a live ~27,609 from a stale
    # process state): if the bid jumps >2% from the last good bid
    # seen in this session, flag it in the UI instead of presenting
    # it as live. Display only — it never blocks a trade, and a
    # genuine >2% move (NFP night) trips it too.
    _price_stale = False
    if isinstance(current_bid, (int, float)):
        _last_good_key = f"_last_good_bid_{_demo_symbol}"
        try:
            _last_good_bid = st.session_state.get(_last_good_key)
        except Exception:
            _last_good_bid = None
        if _price_jump_flagged(current_bid, _last_good_bid):
            _price_stale = True
        else:
            try:
                st.session_state[_last_good_key] = current_bid
            except Exception:
                pass

    current_price = setup.get("current_price") or current_bid
    overall_bias = setup.get("overall_bias")
    direction = setup.get("direction")
    status = setup.get("status")
    action = setup.get("action")
    setup_type = setup.get("setup_type")
    setup_quality = setup.get("setup_quality")
    validation_status = entry_validation.get("validation_status")

    # market_structure.py returns 4H / 1H / 15M directly.
    four_hour = structure.get("4H", {})
    one_hour = structure.get("1H", {})
    fifteen_minute = structure.get("15M", {})
    active_zone = setup.get("active_zone")

    if market_closed_mode:
        trend_gate = {
            "aligned": False,
            "direction": None,
            "reason": "MARKET CLOSED — WAITING FOR LIVE DATA",
            "trend_4h": None,
            "trend_1h": None,
            "trend_15m": None,
        }
    else:
        trend_gate = check_trend_alignment(
            four_hour.get("bias"),
            one_hour.get("bias"),
            fifteen_minute.get("bias"),
        )

    # ============================================================
    # INDICATORS — ANDY'S AIDS (EMA cloud / volume profile /
    # ICT killzones / daily pivots). Pure candle maths on this
    # tower's own live OANDA candles; never raises, never places
    # an order, never touches the demo logs. The EMA cloud trend
    # becomes a War Council confirmation vote below; pivots +
    # POC/VAH/VAL become key levels and killzone highs/lows
    # become liquidity targets. The trend gate and Risk Vault
    # hard gates are untouched.
    # ============================================================
    if market_closed_mode or analyze_indicators is None:
        indicators = {
            "ema": {"fast": None, "medium": None, "slow": None,
                    "trend": None, "vote": "NEUTRAL", "flip": None,
                    "summary": "Indicators unavailable — market closed."},
            "volume_profile": {"poc": None, "vah": None, "val": None,
                               "method": None, "total_volume": 0.0, "bars": 0,
                               "summary": "Volume profile unavailable — market closed."},
            "killzones": [],
            "pivots": {"pp": None, "r1": None, "r2": None,
                       "s1": None, "s2": None, "source_date": None,
                       "summary": "Daily pivots unavailable — market closed."},
            "previous": {"pdh": None, "pdl": None, "pwh": None, "pwl": None,
                         "pd_source": None, "pw_source": None,
                         "summary": "Previous day/week levels unavailable — market closed."},
            "key_levels": [],
            "liquidity_targets": [],
            "chart_levels": [],
            "session_open": {
                "in_window": False, "session": None,
                "window_minutes": 60,
                "window_end": None, "next_session": None,
                "next_open": None,
                "summary": "Session-open window unavailable — market closed.",
            },
            "patterns": {
                "top": None, "bottom": None,
                "summary": "Double top / double bottom unavailable — market closed.",
            },
            "current_price": None,
        }
    else:
        try:
            indicators = analyze_indicators(snapshot, current_price)
        except Exception:
            indicators = {
                "ema": {"fast": None, "medium": None, "slow": None,
                        "trend": None, "vote": "NEUTRAL", "flip": None,
                        "summary": "Indicators unavailable — calculation failed."},
                "volume_profile": {"poc": None, "vah": None, "val": None,
                                   "method": None, "total_volume": 0.0, "bars": 0,
                                   "summary": "Volume profile unavailable."},
                "killzones": [],
                "pivots": {"pp": None, "r1": None, "r2": None,
                           "s1": None, "s2": None, "source_date": None,
                           "summary": "Daily pivots unavailable."},
                "previous": {"pdh": None, "pdl": None, "pwh": None, "pwl": None,
                             "pd_source": None, "pw_source": None,
                             "summary": "Previous day/week levels unavailable."},
                "key_levels": [],
                "liquidity_targets": [],
                "chart_levels": [],
                "session_open": {
                    "in_window": False, "session": None,
                    "window_minutes": 60,
                    "window_end": None, "next_session": None,
                    "next_open": None,
                    "summary": "Session-open window unavailable.",
                },
                "patterns": {
                    "top": None, "bottom": None,
                    "summary": "Double top / double bottom unavailable.",
                },
                "current_price": current_price,
            }

    # ============================================================
    # BLEND SETUP (R8 + SOCRATES) — display-only under legacy.
    # The magnet map + state machine evaluate every render so Andy
    # can watch the new setup form; while STRATEGY=legacy (default)
    # nothing here records or gates a trade.  When the flag flips
    # after backtest + shadow, the same result feeds the final
    # decision chain.  News is fetched once here and reused by the
    # OPEN NEWS panel below.
    # ============================================================
    blend_result = None
    blend_error = None
    _news_prefetched = None
    if not market_closed_mode:
        _blend_news_events = []
        if get_high_impact_events is not None:
            try:
                _news_prefetched = get_high_impact_events(PROJECT_ROOT)
                _blend_news_events = (_news_prefetched or {}).get("events") or []
            except Exception:
                _news_prefetched = None
                _blend_news_events = []
        try:
            _blend_demo_rows = read_demo_rows(
                log_path=_demo_log_path, symbol=_demo_symbol
            )
        except Exception:
            _blend_demo_rows = []
        _blend_context = {
            "structure": structure,
            "demo_rows": _blend_demo_rows,
            "news_events": _blend_news_events,
            "indicators": indicators,
            "supply_demand_zones": setup.get("supply_demand_zones") or [],
        }
        if evaluate_blend is not None:
            try:
                blend_result = evaluate_blend(snapshot, context=_blend_context)
            except Exception as _blend_exc:  # display must never crash the tower
                blend_error = str(_blend_exc)
                blend_result = None
        final_decision = evaluate_final_decision(
            snapshot,
            context={**_blend_context, "blend_result": blend_result},
        )

    look_ahead_scenarios = look_ahead.get("future_scenarios", []) or []
    look_ahead_top = look_ahead_scenarios[0] if look_ahead_scenarios else {}
    reaction_m30 = reaction_structure.get("M30", {})
    reaction_m15 = reaction_structure.get("M15", {})
    reaction_alignment = reaction_structure.get("M30_M15_alignment", {})
    best_reaction = reaction_structure.get("best_htf_reaction", {}) or {}
    execution_levels = execution_analysis.get("trade_levels", {}) or {}
    execution_direction = execution_analysis.get("execution_direction")
    execution_score = execution_analysis.get("execution_score")

    # Frontend trade state — single source: the final decision.
    # (The old header derived BLOCKED from the trend gate on its
    # own, so it could read BLOCKED while the backend had approved
    # a rejection/break-retest trade.  The trend gate still shows
    # in AT A GLANCE as information; it no longer owns the header.)
    if market_closed_mode:
        frontend_trade_state = "MARKET CLOSED — WAITING"
    elif final_decision.get("final_decision") == "TRADE_APPROVED" and city_on:
        frontend_trade_state = "TRADE APPROVED — MANUAL"
    elif not city_on:
        frontend_trade_state = "DORMANT — CITY OFF"
    elif get_strategy() == "blend" and final_decision.get("header_state"):
        frontend_trade_state = final_decision["header_state"]
    else:
        frontend_trade_state = final_decision.get("final_decision", "WAIT")


    # ============================================================
    # DEMO TRADING (PAPER)
    # ============================================================
    # DEMO ONLY — no real orders are ever placed. When the Final
    # Decision approves a plan, record it as a paper trade in
    # the tower demo log, then check any open demo trades against
    # the current bid. The dashboard re-runs this whole script on
    # every refresh; the recorder refuses duplicates (one open trade
    # at a time, plus a 60-minute same-plan guard).
    # ============================================================

    demo_recorded = None
    _demo_reason = ""
    demo_closed = []

    # Master switch: only record a new demo trade while the city is
    # ON. update_demo_trades() below still runs while OFF, so any
    # trade already open when the city is switched off closes out
    # normally instead of being stranded.
    if (
        city_on
        and not market_closed_mode
        and final_decision.get("final_decision") == "TRADE_APPROVED"
    ):
        demo_recorded, _demo_reason = record_demo_trade(
            final_decision.get("trade_plan") or {},
            source=cfg["get_demo_source"](),
            symbol=snapshot.get("symbol"),
            log_path=_demo_log_path,
            # Blend daily cap enforced again at recording time;
            # legacy passes None and records exactly as before.
            max_trades_per_day=2 if get_strategy() == "blend" else None,
        )

    # Andy-directed pending orders (2026-12-04, "tell the city
    # when to trade"): a pending order at a key level fills as a
    # paper trade the moment the live bid touches the level.
    # Master switch respected — no fills while the city is OFF.
    # update_demo_trades() below then tracks the filled trade
    # like any other demo trade. Never a real order.
    _pending_filled = []
    if (
        _pending_orders is not None
        and city_on
        and not market_closed_mode
        and isinstance(current_bid, (int, float))
    ):
        try:
            _pending_filled = _pending_orders.check_pending_orders(
                current_bid,
                symbol=_demo_symbol,
                log_path=_demo_log_path,
                demo_source=cfg["get_demo_source"](),
                orders_path=PROJECT_ROOT / "data" / "pending_orders.json",
            )
        except Exception:
            _pending_filled = []

    demo_price = (
        current_bid if isinstance(current_bid, (int, float)) else None
    )

    if demo_price is not None:
        demo_closed = update_demo_trades(
            demo_price, log_path=_demo_log_path, symbol=_demo_symbol
        )

    demo_stats = demo_summary(
        current_price=demo_price,
        log_path=_demo_log_path,
        symbol=_demo_symbol,
    )

    # Persistent-log retry (2026-12-03 fix): if the last push of
    # this tower's log failed, try again now — the local file still
    # holds the trade in this process, so a transient GitHub blip
    # no longer means a silently lost trade. Bounded by the same
    # push budget as the hook itself. Throttled to one retry a
    # minute (2026-12-12 save-loop fix): retrying on every render
    # turned a stale-read verification failure into a commit
    # every few seconds.
    _persist_status = last_persist_status(_demo_log_path)
    if _persist_status.get("ok") is False:
        _retry_due = True
        try:
            _last_try = datetime.fromisoformat(
                str(_persist_status.get("at") or "")
            )
            _retry_due = (
                datetime.now(timezone.utc) - _last_try
            ).total_seconds() >= 60
        except Exception:
            _retry_due = True
        if _retry_due:
            _retry_ok, _retry_detail = retry_persist(_demo_log_path)
            _persist_status = last_persist_status(_demo_log_path)


    # HELPERS
    # ============================================================

    def first_type(items, item_type):
        return next(
            (item for item in items if item.get("type") == item_type),
            None,
        )


    bullish_sweep = first_type(sweeps, "BULLISH_SWEEP")
    bearish_sweep = first_type(sweeps, "BEARISH_SWEEP")

    bullish_displacement = first_type(
        displacements,
        "BULLISH_DISPLACEMENT",
    )

    bearish_displacement = first_type(
        displacements,
        "BEARISH_DISPLACEMENT",
    )

    bullish_fvg = first_type(fvgs, "BULLISH_FVG")
    bearish_fvg = first_type(fvgs, "BEARISH_FVG")
    # ============================================================
    # TRADE STUDY AGENT — HISTORICAL FEATURE COMPARISON
    # ============================================================
    trade_study = analyze_trade_study({
        "instrument": snapshot.get("market", cfg["market"]),
        "direction": direction,
        "setup_type": setup_type,
        "htf_bias": overall_bias,
        "four_hour_bias": four_hour.get("bias"),
        "one_hour_bias": one_hour.get("bias"),
        "liquidity": bullish_sweep or bearish_sweep or {},
        "displacement": bullish_displacement or bearish_displacement or {},
        "fvg": bullish_fvg or bearish_fvg or {},
        "fvg_retest": retests[-1] if retests else {},
        "active_zone": active_zone or {},
        "action": action,
    })


    # ============================================================

    # Market Intelligence: deterministic summary of the current trading state.
    htf_aligned = (
        four_hour.get("bias") == one_hour.get("bias")
        and four_hour.get("bias") in {"BULLISH", "BEARISH"}
    )
    active_zone_text = (
        f"{active_zone.get('timeframe', 'NONE')} {active_zone.get('type', '')}"
        if active_zone else "NONE"
    )
    reaction_text = "NONE"
    if bullish_sweep:
        reaction_text = f"Bullish liquidity sweep · {bullish_sweep.get('strength', 'UNKNOWN')}"
    elif bearish_sweep:
        reaction_text = f"Bearish liquidity sweep · {bearish_sweep.get('strength', 'UNKNOWN')}"
    if bullish_displacement:
        reaction_text += f" · bullish displacement {bullish_displacement.get('strength', 'UNKNOWN')}"
    elif bearish_displacement:
        reaction_text += f" · bearish displacement {bearish_displacement.get('strength', 'UNKNOWN')}"

    market_assessment = (
        f"{overall_bias or 'MIXED'} bias with HTF alignment and a {setup_quality or 'NONE'} setup"
        if htf_aligned and setup_type
        else f"{overall_bias or 'MIXED'} bias; waiting for stronger alignment or confirmation"
    )
    market_watch = (
        "Continuation from the active zone and whether the 15M reaction holds"
        if active_zone
        else "A meaningful HTF supply/demand zone and a confirmed 15M reaction"
    )


    # ============================================================
    # HISTORICAL MEMORY — TRADE JOURNAL V1
    # ============================================================
    # The Journal can now load real historical trades from a CSV.
    # No synthetic win-rate data is created. Until the user loads
    # historical records, memory remains OFFLINE and does not alter
    # the Council verdict.

    HISTORY_PATH = PROJECT_ROOT / "data" / "historical_trades.csv"
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)

    HISTORY_FIELDS = [
        "date",
        "direction",
        "outcome",
        "r",
        "setup_type",
        "htf_bias",
        "zone_type",
        "liquidity_sweep",
        "displacement",
        "fvg",
        "fvg_retest",
        "record_status",
        "source",
    ]


    def normalize_history_value(value):
        return str(value or "").strip().upper().replace(" ", "_")


    def load_historical_trades():
        if not HISTORY_PATH.exists():
            return []
        try:
            with HISTORY_PATH.open("r", encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
            cleaned = []
            for row in rows:
                record = {field: str(row.get(field, "")).strip() for field in HISTORY_FIELDS}
                record["direction"] = normalize_history_value(record["direction"])
                record["outcome"] = normalize_history_value(record["outcome"])
                record["setup_type"] = normalize_history_value(record["setup_type"])
                record["htf_bias"] = normalize_history_value(record["htf_bias"])
                record["zone_type"] = normalize_history_value(record["zone_type"])
                record["liquidity_sweep"] = normalize_history_value(record["liquidity_sweep"])
                record["displacement"] = normalize_history_value(record["displacement"])
                record["fvg"] = normalize_history_value(record["fvg"])
                record["fvg_retest"] = normalize_history_value(record["fvg_retest"])
                record["record_status"] = normalize_history_value(record.get("record_status", ""))
                record["source"] = str(record.get("source", "")).strip()
                try:
                    record["r_value"] = float(record["r"]) if record["r"] else None
                except ValueError:
                    record["r_value"] = None
                cleaned.append(record)
            return cleaned
        except Exception:
            return []


    def classify_record_status(record):
        """Return an explicit evidence state; never infer verification from outcome alone."""
        status = normalize_history_value(record.get("record_status", ""))
        if status in {"VERIFIED", "VERIFIED_TRADE"}:
            return "VERIFIED"
        if status in {"STUDY", "STUDY_CASE", "UNVERIFIED", "UNKNOWN"}:
            return "STUDY"
        if record.get("outcome") or record.get("r"):
            return "OUTCOME_RECORDED"
        return "STUDY"


    def evidence_label(record):
        status = classify_record_status(record)
        if status == "VERIFIED":
            return "VERIFIED"
        if status == "OUTCOME_RECORDED":
            return "OUTCOME RECORDED"
        return "STUDY CASE"


    def save_uploaded_history(uploaded_file):
        raw = uploaded_file.getvalue()
        text = raw.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        rows = list(reader)
        with HISTORY_PATH.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=HISTORY_FIELDS)
            writer.writeheader()
            for row in rows:
                writer.writerow({
                    field: row.get(field, "")
                    for field in HISTORY_FIELDS
                })
        return len(rows)


    def current_memory_signature():
        sweep = bullish_sweep or bearish_sweep or {}
        displacement = bullish_displacement or bearish_displacement or {}
        fvg = bullish_fvg or bearish_fvg or {}
        zone_type = (active_zone or {}).get("type", "")
        return {
            "direction": normalize_history_value(direction),
            "setup_type": normalize_history_value(setup_type),
            "htf_bias": normalize_history_value(overall_bias),
            "zone_type": normalize_history_value(zone_type),
            "liquidity_sweep": normalize_history_value(sweep.get("type", "")),
            "displacement": normalize_history_value(displacement.get("strength", "")),
            "fvg": normalize_history_value(fvg.get("type", "")),
            "fvg_retest": "CONFIRMED" if retests else "NONE",
        }


    def historical_similarity(record, current):
        weights = {
            "direction": 25,
            "setup_type": 20,
            "htf_bias": 15,
            "zone_type": 10,
            "liquidity_sweep": 10,
            "displacement": 10,
            "fvg": 5,
            "fvg_retest": 5,
        }
        score = 0
        for key, weight in weights.items():
            rv = normalize_history_value(record.get(key, ""))
            cv = normalize_history_value(current.get(key, ""))
            if rv and cv and rv == cv:
                score += weight
        return score


    historical_trades = load_historical_trades()
    current_memory = current_memory_signature()

    memory_matches = []
    for record in historical_trades:
        score = historical_similarity(record, current_memory)
        if score >= 60:
            item = dict(record)
            item["similarity"] = score
            memory_matches.append(item)

    memory_matches.sort(key=lambda x: (x["similarity"], x.get("date", "")), reverse=True)

    match_wins = sum(1 for r in memory_matches if classify_record_status(r) == "VERIFIED" and r.get("outcome") in {"WIN", "WON", "PROFIT"})
    match_losses = sum(1 for r in memory_matches if classify_record_status(r) == "VERIFIED" and r.get("outcome") in {"LOSS", "LOST", "LOSING"})
    match_breakeven = sum(1 for r in memory_matches if classify_record_status(r) == "VERIFIED" and r.get("outcome") in {"BE", "BREAKEVEN", "BREAK_EVEN"})
    verified_matches = sum(1 for r in memory_matches if classify_record_status(r) == "VERIFIED")
    match_sample = len(memory_matches)
    match_win_rate = round((match_wins / verified_matches) * 100, 1) if verified_matches else None
    r_values = [r["r_value"] for r in memory_matches if classify_record_status(r) == "VERIFIED" and r.get("r_value") is not None]
    avg_match_r = round(sum(r_values) / len(r_values), 2) if r_values else None

    verified_records = [r for r in historical_trades if classify_record_status(r) == "VERIFIED"]
    outcome_recorded = [r for r in historical_trades if classify_record_status(r) == "OUTCOME_RECORDED"]
    study_records = [r for r in historical_trades if classify_record_status(r) == "STUDY"]
    verified_wins = sum(1 for r in verified_records if r.get("outcome") in {"WIN", "WON", "PROFIT"})
    verified_losses = sum(1 for r in verified_records if r.get("outcome") in {"LOSS", "LOST", "LOSING"})
    verified_be = sum(1 for r in verified_records if r.get("outcome") in {"BE", "BREAKEVEN", "BREAK_EVEN"})
    verified_decided = verified_wins + verified_losses
    verified_win_rate = round((verified_wins / verified_decided) * 100, 1) if verified_decided else None
    verified_r_values = [r["r_value"] for r in verified_records if r.get("r_value") is not None]
    verified_avg_r = round(sum(verified_r_values) / len(verified_r_values), 2) if verified_r_values else None

    # Historical memory is evidence only. It does not override deterministic
    # validation and does not manufacture a directional vote when no records exist.
    if verified_matches >= 5 and match_win_rate is not None:
        historical_signal = "LONG" if match_win_rate >= 55 and direction == "LONG" else "SHORT" if match_win_rate >= 55 and direction == "SHORT" else "NEUTRAL"
    else:
        historical_signal = "NEUTRAL"

    memory_status = "ONLINE" if historical_trades else "OFFLINE"
    memory_summary = (
        f"{verified_matches} verified similar setups · {match_win_rate}% win rate"
        if verified_matches and match_win_rate is not None else
        (f"{match_sample} similar setups · outcome evidence insufficient" if match_sample else "No historical matches loaded for this setup")
    )


    # ============================================================
    # HISTORICAL PATTERN ENGINE — V2.3.4 CITY BRIDGE
    # ============================================================
    # The standalone engine remains authoritative for historical study.
    # The Cathedral only reads its study output and never uses it as a trade gate.

    def load_historical_pattern_intelligence():
        result = {
            "engine": "HISTORICAL PATTERN ENGINE V2.3.4",
            "status": "STUDY ONLY",
            "records": len(historical_trades),
            "current_development": "Opening / Range Context → Liquidity Event → Displacement → FVG Formation → FVG Retest",
            "checkpoint": "Opening / Range Context → Liquidity Event → Displacement → FVG Formation",
            "continuations": [],
            "observation": "Historical evidence describes prior development only. It does NOT establish the same future outcome.",
        }
        try:
            completed = subprocess.run(
                [sys.executable, "-m", "agents.historical_pattern_engine"],
                cwd=str(PROJECT_ROOT),
                capture_output=True,
                text=True,
                timeout=12,
                check=False,
            )
            output = completed.stdout or ""
            if "HISTORICAL CONTINUATION INTELLIGENCE" in output:
                section = output.split("HISTORICAL CONTINUATION INTELLIGENCE", 1)[1]
                if "HISTORICAL STUDY OBSERVATION" in section:
                    continuation_text, observation_text = section.split("HISTORICAL STUDY OBSERVATION", 1)
                    obs_lines = [line.strip() for line in observation_text.splitlines() if line.strip()]
                    if obs_lines:
                        result["observation"] = " ".join(
                            line for line in obs_lines
                            if not line.startswith("=") and not line.startswith("STATUS:")
                        )
                current_match = re.search(r"CURRENT DEVELOPMENT:\s*\n\s*(.+)", section)
                checkpoint_match = re.search(r"LATEST MEANINGFUL HISTORICAL CHECKPOINT:\s*\n\s*(.+)", section)
                if current_match:
                    result["current_development"] = current_match.group(1).strip()
                if checkpoint_match:
                    result["checkpoint"] = checkpoint_match.group(1).strip()
                blocks = re.findall(
                    r"Historical next stage:\s*\n\s*(.+?)\s*\n\s*Examples:\s*(\d+)\s*\n\s*Average relevance:\s*([0-9.]+)\s*\n\s*Historical pathways:\s*\n(.*?)(?=\n\s*Historical next stage:|\n\s*STUDY OBSERVATION:)",
                    continuation_text,
                    flags=re.S,
                )
                for stage, count, relevance, paths in blocks:
                    path_rows = []
                    for path_line in paths.splitlines():
                        clean = path_line.strip()
                        if clean:
                            path_rows.append(clean)
                    result["continuations"].append({
                        "stage": stage.strip(),
                        "examples": int(count),
                        "relevance": float(relevance),
                        "pathways": path_rows,
                    })
                if result["continuations"]:
                    result["status"] = "ONLINE · STUDY ONLY"
        except Exception as exc:
            result["status"] = "STUDY ENGINE OFFLINE"
            result["error"] = str(exc)
        return result


    historical_pattern_intelligence = load_historical_pattern_intelligence()


    city_data = {
        "historical_pattern": historical_pattern_intelligence,
        "market": snapshot.get("market", cfg["market"]),
        "price": current_price,
        "bias": overall_bias,
        "direction": direction,
        "status": status,
        "action": action,
        "setup_type": setup_type,
        "setup_quality": setup_quality,
        "four_hour_bias": four_hour.get("bias"),
        "one_hour_bias": one_hour.get("bias"),
        "fifteen_minute_bias": fifteen_minute.get("bias"),
        "liquidity": bullish_sweep or bearish_sweep or {},
        "displacement": bullish_displacement or bearish_displacement or {},
        "fvg": bullish_fvg or bearish_fvg or {},
        "fvg_retest": retests[-1] if retests else {},
        "active_zone": active_zone or {},
        "validation_status": validation_status,
        "live_market": {
            "connected": not market_closed_mode,
            "market_closed": market_closed_mode,
            "symbol": snapshot.get("symbol", cfg["symbol"]),
            "source": snapshot.get("source", f"{cfg['market']} feed"),
            "bid": current_bid,
            "ask": current_ask,
            "spread": spread,
            "timestamp_utc": snapshot.get("timestamp_utc"),
            "utc_time": current_price_data.get("utc_time") if isinstance(current_price_data, dict) else None,
            "brisbane_time": current_price_data.get("brisbane_time") if isinstance(current_price_data, dict) else None,
        },
        "trend_gate": trend_gate,
        "historical_map": {
            "available": bool(historical_map.get("timeframes")),
            "timeframes": {
                tf: {
                    "support_count": len((historical_map.get("timeframes", {}).get(tf, {}) or {}).get("support_zones", []) or []),
                    "resistance_count": len((historical_map.get("timeframes", {}).get(tf, {}) or {}).get("resistance_zones", []) or []),
                    "nearest_support": (historical_map.get("timeframes", {}).get(tf, {}) or {}).get("nearest_support"),
                    "nearest_resistance": (historical_map.get("timeframes", {}).get(tf, {}) or {}).get("nearest_resistance"),
                }
                for tf in ("Daily", "4H", "1H")
            },
        },
        "reaction_structure": {
            "M30": reaction_m30,
            "M15": reaction_m15,
            "alignment": reaction_alignment,
            "best_reaction": best_reaction,
            "overall_state": reaction_structure.get("overall_reaction_state"),
        },
        "look_ahead": {
            "engine": look_ahead.get("engine"),
            "current_price": look_ahead.get("current_price"),
            "scenario_count": len(look_ahead_scenarios),
            "top_scenario": look_ahead_top,
            "scenarios": look_ahead_scenarios[:10],
            "live_order": False,
            "trade_permission": False,
            "execution_enabled": False,
        },
        "execution_analysis": {
            "direction": execution_direction,
            "score": execution_score,
            "setup_state": execution_analysis.get("setup_state"),
            "historical_key_level": execution_analysis.get("historical_key_level"),
            "trade_levels": execution_levels,
            "trade_permission": False,
            "live_order": False,
        },
        "final_decision": {
            "decision": final_decision.get("final_decision"),
            "reason": final_decision.get("reason"),
            "trend_gate": final_decision.get("trend_gate", {}),
            "manual_trade_required": final_decision.get("manual_trade_required", False),
            "trade_plan": final_decision.get("trade_plan"),
        },
        "demo_trading": {
            "mode": "DEMO / PAPER — no real orders",
            **demo_stats,
        },
        "frontend_trade_state": frontend_trade_state,
        "agents": {
            "market": {
                "name": "MARKET INTELLIGENCE",
                "role": "Current market context, location and setup state",
                "status": "ANALYSING",
                "signal": overall_bias or "MIXED",
                "confidence": setup_quality or "NONE",
                "assessment": market_assessment,
                "watching": market_watch,
                "details": [
                    f"Market: {snapshot.get('market', cfg['market'])} · Price: {current_price}",
                    f"HTF alignment: {'CONFIRMED' if htf_aligned else 'NOT CONFIRMED'}",
                    f"4H / 1H / 15M: {four_hour.get('bias')} / {one_hour.get('bias')} / {fifteen_minute.get('bias')}",
                    f"Active zone: {active_zone_text}",
                    f"Reaction: {reaction_text}",
                    f"Setup: {setup_type or 'NO SETUP'} · Quality: {setup_quality or 'NONE'}",
                    f"Action: {action or 'WAIT'}"
                ]
            },
            "structure": {
                "name": "MARKET STRUCTURE",
                "role": "4H / 1H / 15M structure, BOS and HTF alignment",
                "status": "ANALYSING",
                "signal": overall_bias or "MIXED",
                "details": [
                    f"4H: {four_hour.get('bias')} / {four_hour.get('confidence')}",
                    f"1H: {one_hour.get('bias')} / {one_hour.get('confidence')}",
                    f"15M: {fifteen_minute.get('bias')} / {fifteen_minute.get('confidence')}",
                    f"Active zone: {(active_zone or {}).get('timeframe', 'NONE')} {(active_zone or {}).get('type', '')}"
                ]
            },
            "liquidity": {
                "name": "LIQUIDITY HUNTER",
                "role": "Liquidity sweeps, grabs and rejection evidence",
                "status": "HUNTING",
                "signal": (bullish_sweep or bearish_sweep or {}).get('strength', 'NONE'),
                "details": [
                    f"Sweep: {(bullish_sweep or bearish_sweep or {}).get('type', 'NONE')}",
                    f"Strength: {(bullish_sweep or bearish_sweep or {}).get('strength', 'NONE')}",
                    f"Swept level: {(bullish_sweep or bearish_sweep or {}).get('swept_level', '—')}",
                    f"Sweep price: {(bullish_sweep or bearish_sweep or {}).get('sweep_price', '—')}"
                ]
            },
            "fvg": {
                "name": "FVG FORGE",
                "role": "Displacement and Fair Value Gap evidence",
                "status": "FORGING",
                "signal": (bullish_fvg or bearish_fvg or {}).get('strength', 'NONE'),
                "details": [
                    f"FVG: {(bullish_fvg or bearish_fvg or {}).get('type', 'NONE')}",
                    f"Bounds: {(bullish_fvg or bearish_fvg or {}).get('lower_bound', '—')} → {(bullish_fvg or bearish_fvg or {}).get('upper_bound', '—')}",
                    f"Size: {(bullish_fvg or bearish_fvg or {}).get('size', '—')}",
                    f"Displacement: {(bullish_displacement or bearish_displacement or {}).get('strength', 'NONE')}",
                    f"Retest: {'CONFIRMED' if retests else 'NONE / OPTIONAL'}"
                ]
            },
            "risk": {
                "name": "RISK VAULT",
                "role": "Entry validation, stop, target and exposure controls",
                "status": validation_status or "NOT_READY",
                "signal": validation_status or "NOT_READY",
                "details": [
                    "Simulation account: $100,000",
                    "Configured risk: 1% / $1,000 max",
                    f"Entry: {entry_validation.get('entry_price', 'NOT READY')}",
                    f"Stop: {entry_validation.get('stop_price', 'NOT READY')}",
                    f"Target: {entry_validation.get('target_price', 'NOT READY')}",
                    f"Risk distance: {entry_validation.get('risk_distance', '—')} points",
                    f"Reward:risk: 1:{entry_validation.get('risk_reward', 3)}"
                ]
            },
            "journal": {
                "name": "TRADE JOURNAL",
                "role": "Historical memory, Trade Study comparison and outcome statistics",
                "status": "STUDYING" if trade_study.get("status") == "ONLINE" else memory_status,
                "signal": historical_signal,
                "details": [
                    f"Historical trade records: {len(historical_trades)} · Verified: {len(verified_records)}",
                    f"Trade Study cases: {trade_study.get('records', 0)}",
                    f"Closest similarity: {trade_study.get('similarity', 0)}%",
                    f"Evidence scope: {trade_study.get('evidence_scope', 'NO DATA')}",
                    f"Closest case: {(trade_study.get('strongest_match') or {}).get('case_id', 'NONE')}",
                    f"Matched features: {', '.join((trade_study.get('strongest_match') or {}).get('matched_features', [])) or 'NONE'}",
                    f"Current-only evidence: {', '.join((trade_study.get('strongest_match') or {}).get('current_only_features', [])) or 'NONE'}",
                    f"Historical-only evidence: {', '.join((trade_study.get('strongest_match') or {}).get('historical_only_features', [])) or 'NONE'}",
                    f"Current setup: {setup_type or 'NONE'}",
                    "Trade Study is NON-VOTING historical evidence",
                    "Historical outcome/R data is not sufficient to claim a win rate"
                ]
            },
            "indicators": {
                "name": "INDICATORS",
                "role": "Andy's aids — EMA cloud 20/50/50, daily volume profile, ICT killzones, daily pivots",
                "status": indicators["ema"].get("trend") or "OFFLINE",
                "signal": indicators["ema"].get("trend") or "NEUTRAL",
                "details": [
                    f"EMA cloud 20/50/50: {indicators['ema'].get('summary', '—')}",
                    f"EMA cloud flip: {('FLIPPED TO ' + str((indicators['ema'].get('flip') or {}).get('direction')) + (' on the current 1H bar' if (indicators['ema'].get('flip') or {}).get('bars_ago') == 0 else ' ' + str((indicators['ema'].get('flip') or {}).get('bars_ago')) + ' 1H bar(s) ago') + ' — PRICE ACTION CHANGING') if (indicators['ema'].get('flip') or {}).get('recent') else 'no recent flip'}",
                    f"Volume profile: {indicators['volume_profile'].get('summary', '—')}",
                    f"Daily pivots: {indicators['pivots'].get('summary', '—')}",
                    f"Previous day/week: {indicators['previous'].get('summary', '—')}",
                    f"Key levels: {', '.join(str(k.get('label')) + ' ' + format(k.get('price'), ',.1f') for k in indicators.get('key_levels') or []) or 'NONE'}",
                    f"Nearest liquidity targets: {', '.join(str(t.get('label')) + ' ' + format(t.get('price'), ',.1f') for t in (indicators.get('liquidity_targets') or [])[:3]) or 'NONE'}",
                    f"Chart patterns: {(indicators.get('patterns') or {}).get('summary', '—')}",
                    "EMA cloud is a confirmation vote only — the trend gate and Risk Vault still decide",
                ]
            }
        },
        "indicators": json.loads(json.dumps(indicators, default=str)),
        "trade_study": trade_study,
    }

    # ============================================================
    # WAR COUNCIL — DEBATE + DELIBERATION + VERDICT
    # ============================================================

    def directional_signal(agent, default="NEUTRAL"):
        signal = (agent or {}).get("signal", "")
        text = str(signal).upper()
        if "BULL" in text or "LONG" in text:
            return "LONG"
        if "BEAR" in text or "SHORT" in text:
            return "SHORT"
        return default

    def strength_score(value):
        text = str(value or "").upper()
        return {
            "VERY_STRONG": 95, "STRONG": 85, "HIGH": 85,
            "MODERATE": 68, "MEDIUM": 65, "LOW": 45,
            "WEAK": 35, "NONE": 20, "NOT_READY": 15,
        }.get(text, 50)

    # ------------------------------------------------------------
    # PHASE 1 — INITIAL POSITIONS
    # ------------------------------------------------------------
    market_vote = directional_signal(city_data["agents"].get("market"))
    structure_vote = directional_signal(city_data["agents"].get("structure"))
    liquidity_vote = directional_signal(
        {"signal": "BULLISH" if bullish_sweep else "BEARISH" if bearish_sweep else "NONE"}
    )
    fvg_vote = directional_signal(
        {"signal": "BULLISH" if bullish_fvg else "BEARISH" if bearish_fvg else "NONE"}
    )
    risk_vote = (
        direction if validation_status == "ENTRY_VALIDATED" and direction in {"LONG", "SHORT"}
        else "NEUTRAL"
    )
    journal_vote = historical_signal if historical_signal in {"LONG", "SHORT"} else "NEUTRAL"
    # EMA cloud trend is a confirmation vote only: LONG when price
    # is above the 20/50 cloud, SHORT when below it, NEUTRAL inside
    # it. It can add conviction but can never override the trend
    # gate or the Risk Vault hard gate.
    indicators_vote = indicators["ema"].get("vote") if indicators["ema"].get("vote") in {"LONG", "SHORT"} else "NEUTRAL"

    # ------------------------------------------------------------
    # PHASE 2 — EVIDENCE / ARGUMENTS
    # ------------------------------------------------------------
    market_reason = (
        f"HTF alignment is confirmed and the active {active_zone_text} supports the current {overall_bias or 'MIXED'} context."
        if htf_aligned and active_zone else
        "Higher-timeframe alignment or a meaningful active zone is missing, so conviction is limited."
    )
    structure_reason = (
        f"4H {four_hour.get('bias')} and 1H {one_hour.get('bias')} structure are aligned; 15M is {fifteen_minute.get('bias')}."
        if four_hour.get('bias') == one_hour.get('bias') and four_hour.get('bias') in {"BULLISH", "BEARISH"}
        else "Higher-timeframe structure is not fully aligned."
    )
    liquidity_reason = (
        f"{(bullish_sweep or bearish_sweep).get('type','SWEEP')} detected with {(bullish_sweep or bearish_sweep).get('strength','UNKNOWN')} rejection."
        if (bullish_sweep or bearish_sweep) else
        "No confirmed liquidity sweep is present in the current 15M sample."
    )
    fvg_reason = (
        f"{(bullish_fvg or bearish_fvg).get('type','FVG')} is present after {(bullish_displacement or bearish_displacement or {}).get('strength','UNKNOWN')} displacement; retest is optional."
        if (bullish_fvg or bearish_fvg) else
        "No meaningful FVG is currently providing additional displacement evidence."
    )
    risk_reason = (
        f"Entry validation passed with structural stop/target controls; configured risk is 1% and the target is the next significant key level (3R only if no significant level lies in the trade's direction)."
        if validation_status == "ENTRY_VALIDATED" else
        "Risk controls have not approved an entry, so this agent refuses to support execution."
    )
    journal_reason = (
        f"Historical memory found {verified_matches} verified comparable setups with a {match_win_rate}% win rate; average verified matched result is {avg_match_r}R."
        if match_sample and avg_match_r is not None else
        f"Historical memory found {verified_matches} verified comparable setups with a {match_win_rate}% win rate."
        if match_sample else
        "No verified historical trade records are loaded yet, so the Journal will not manufacture a directional opinion."
    )
    indicators_reason = (
        indicators["ema"].get("summary", "EMA cloud unavailable.")
        if indicators["ema"].get("trend") else
        "EMA cloud has no trend reading right now, so this agent abstains."
    )
    # A recent cloud flip is Andy's price-action-changing signal:
    # surface it in the Council's reasoning, not just the panel.
    _ema_flip = indicators["ema"].get("flip") or {}
    if _ema_flip.get("recent"):
        _flip_when = (
            "on the current 1H bar"
            if _ema_flip.get("bars_ago") == 0
            else f"{_ema_flip.get('bars_ago')} 1H bar(s) ago"
        )
        indicators_reason += (
            f" The cloud flipped to {_ema_flip.get('direction')} "
            f"{_flip_when} — price action "
            "is changing, so treat the current direction as fresh."
        )

    # Session-open extra weight (Andy's rule): during the first
    # 60 minutes after a session opens, volume usually comes in
    # the most, so the city mainly watches then — the indicators
    # agent's vote carries extra weight (1.50 instead of 1.00)
    # and full confidence when it has a trend. This is a priority
    # only: outside the opens the vote still counts at normal
    # weight, and the trend gate / Risk Vault are untouched.
    _session_open = indicators.get("session_open") or {}
    _in_open_window = bool(_session_open.get("in_window"))
    _indicators_weight = 1.50 if _in_open_window else 1.00
    _indicators_confidence = (
        90 if _in_open_window and indicators["ema"].get("trend") in {"BULLISH", "BEARISH"}
        else 75 if indicators["ema"].get("trend") in {"BULLISH", "BEARISH"}
        else 40
    )
    if _in_open_window:
        indicators_reason += (
            f" This setup is inside the {_session_open.get('session')} "
            "session-open window, when volume usually comes in most, "
            "so this vote carries extra weight."
        )

    # Double top / double bottom — Andy's reversal warning. A
    # pattern votes AGAINST chasing new trades in its direction:
    # a double top argues against new LONGs, a double bottom
    # against new SHORTs. It does that by abstaining (NEUTRAL)
    # rather than flipping to the other side — a reversal warning
    # is not itself a trade signal — and the reasoning says so.
    # The trend gate and Risk Vault hard gates are untouched.
    _patterns = indicators.get("patterns") or {}
    _pattern_top = _patterns.get("top") or {}
    _pattern_bottom = _patterns.get("bottom") or {}
    if _pattern_top or _pattern_bottom:
        indicators_reason += (
            f" Chart patterns: {_patterns.get('summary', '')}"
        )
    if _pattern_top and indicators_vote == "LONG":
        indicators_vote = "NEUTRAL"
        indicators_reason += (
            f" A DOUBLE TOP ({_pattern_top.get('status')}) at "
            f"{format(_pattern_top.get('level'), ',.1f')} warns of a "
            "reversal down, so the indicators agent will not back a "
            "new LONG into it."
        )
    if _pattern_bottom and indicators_vote == "SHORT":
        indicators_vote = "NEUTRAL"
        indicators_reason += (
            f" A DOUBLE BOTTOM ({_pattern_bottom.get('status')}) at "
            f"{format(_pattern_bottom.get('level'), ',.1f')} warns of a "
            "reversal up, so the indicators agent will not back a "
            "new SHORT into it."
        )

    agent_arguments = {
        "market": {"vote": market_vote, "confidence": strength_score(setup_quality), "reason": market_reason, "objection": "If the active zone fails, the continuation thesis weakens."},
        "structure": {"vote": structure_vote, "confidence": max(strength_score(four_hour.get('confidence')), strength_score(one_hour.get('confidence'))), "reason": structure_reason, "objection": "A fresh structural break against the current bias would invalidate this view."},
        "liquidity": {"vote": liquidity_vote, "confidence": strength_score((bullish_sweep or bearish_sweep or {}).get('strength')), "reason": liquidity_reason, "objection": "A sweep without sustained follow-through can become a failed reversal."},
        "fvg": {"vote": fvg_vote, "confidence": max(strength_score((bullish_fvg or bearish_fvg or {}).get('strength')), strength_score((bullish_displacement or bearish_displacement or {}).get('strength'))), "reason": fvg_reason, "objection": "FVG evidence alone is not an entry trigger."},
        "risk": {"vote": risk_vote, "confidence": 90 if validation_status == "ENTRY_VALIDATED" else 20, "reason": risk_reason, "objection": "Risk approval is conditional on the deterministic validation remaining valid."},
        "journal": {"vote": journal_vote, "confidence": 70 if setup_type else 20, "reason": journal_reason, "objection": "The journal is a context/recording agent, not proof that a setup will win."},
        "indicators": {"vote": indicators_vote, "confidence": _indicators_confidence, "reason": indicators_reason, "objection": "The EMA cloud is a trend aid, not an entry trigger — price inside the cloud means no cloud trend."},
    }

    for key, argument in agent_arguments.items():
        city_data["agents"][key]["argument"] = argument["reason"]
        city_data["agents"][key]["objection"] = argument["objection"]
        city_data["agents"][key]["confidence_score"] = argument["confidence"]

    # ------------------------------------------------------------
    # PHASE 3 — INITIAL VOTE
    # ------------------------------------------------------------
    votes = [a["vote"] for a in agent_arguments.values()]
    long_votes = votes.count("LONG")
    short_votes = votes.count("SHORT")
    active_votes = long_votes + short_votes

    if long_votes >= 4 and long_votes > short_votes:
        initial_decision = "LONG"
    elif short_votes >= 4 and short_votes > long_votes:
        initial_decision = "SHORT"
    elif active_votes >= 3 and long_votes > short_votes:
        initial_decision = "LEAN LONG"
    elif active_votes >= 3 and short_votes > long_votes:
        initial_decision = "LEAN SHORT"
    else:
        initial_decision = "NO CONSENSUS"

    majority = "LONG" if long_votes > short_votes else "SHORT" if short_votes > long_votes else "NEUTRAL"

    # ------------------------------------------------------------
    # PHASE 4 — DELIBERATION
    # Weighted evidence means the Council does not blindly count heads.
    # Structure + liquidity carry more directional weight; FVG supports;
    # journal provides context; Risk Vault is a hard execution gate.
    # ------------------------------------------------------------
    weights = {
        "market": 1.00,
        "structure": 1.35,
        "liquidity": 1.30,
        "fvg": 1.00,
        "risk": 1.50,
        "journal": 0.75,
        "indicators": _indicators_weight,
    }

    long_score = 0.0
    short_score = 0.0
    for key, argument in agent_arguments.items():
        score = float(argument["confidence"]) * weights[key]
        if argument["vote"] == "LONG":
            long_score += score
        elif argument["vote"] == "SHORT":
            short_score += score

    score_total = long_score + short_score
    if score_total:
        weighted_long_pct = round((long_score / score_total) * 100)
        weighted_short_pct = round((short_score / score_total) * 100)
    else:
        weighted_long_pct = weighted_short_pct = 0

    # Strongest supporting and dissenting voices.
    supporters = [(k, v) for k, v in agent_arguments.items() if v["vote"] == majority]
    dissenters = [(k, v) for k, v in agent_arguments.items() if majority != "NEUTRAL" and v["vote"] not in {majority, "NEUTRAL"}]
    strongest_support = max(supporters, key=lambda x: x[1]["confidence"], default=(None, {"reason": "No majority argument."}))
    strongest_dissent = max(dissenters, key=lambda x: x[1]["confidence"], default=(None, {"reason": "No dissenting directional agent."}))

    # Build the actual deliberation statement.
    if majority in {"LONG", "SHORT"}:
        strongest_side_score = long_score if majority == "LONG" else short_score
        opposing_score = short_score if majority == "LONG" else long_score
        margin = strongest_side_score - opposing_score
        debate = (
            f"{strongest_dissent[0].upper()} challenges the {majority} majority: "
            f"{strongest_dissent[1]['reason']}"
            if strongest_dissent[0] else
            f"The strongest {majority} argument comes from {strongest_support[0].upper()}: "
            f"{strongest_support[1]['reason']}"
        )
        deliberation = (
            f"The Council weighs {majority} at {round(strongest_side_score)} evidence points "
            f"versus {round(opposing_score)} opposing points. "
            f"The evidence margin is {round(margin)} points."
        )
    else:
        debate = "No directional majority exists; the Council refuses to manufacture conviction."
        deliberation = "The evidence is too divided for the Council to form a directional thesis."

    # ------------------------------------------------------------
    # PHASE 5 — FINAL VERDICT
    # ------------------------------------------------------------
    # Risk Vault is a hard gate. A directional majority can never override it.
    if validation_status != "ENTRY_VALIDATED":
        final_verdict = "NO TRADE — RISK GATE"
        verdict_state = "BLOCKED"
        verdict_confidence = min(weighted_long_pct, weighted_short_pct) if score_total else 0
        verdict_reason = "Risk Vault has not approved the deterministic entry validation."
    elif majority == "NEUTRAL":
        final_verdict = "NO TRADE — NO CONSENSUS"
        verdict_state = "WAIT"
        verdict_confidence = 0
        verdict_reason = "The Council cannot establish a sufficiently clear directional majority."
    else:
        majority_pct = weighted_long_pct if majority == "LONG" else weighted_short_pct
        opposing_pct = weighted_short_pct if majority == "LONG" else weighted_long_pct
        confidence_gap = majority_pct - opposing_pct
        if majority_pct >= 65 and confidence_gap >= 20:
            final_verdict = majority
            verdict_state = "READY FOR VALIDATION"
            verdict_confidence = majority_pct
            verdict_reason = f"{majority} has the strongest weighted evidence and Risk Vault has passed."
        elif majority_pct >= 55:
            final_verdict = f"LEAN {majority}"
            verdict_state = "CAUTION"
            verdict_confidence = majority_pct
            verdict_reason = f"{majority} leads, but the evidence margin is not wide enough for a full Council conviction."
        else:
            final_verdict = "NO TRADE — WEAK EDGE"
            verdict_state = "WAIT"
            verdict_confidence = majority_pct
            verdict_reason = "A directional edge exists, but not strongly enough to justify Council conviction."

    # A final deterministic summary for the UI.
    city_data["war_council"] = {
        "decision": initial_decision,
        "state": "CONFLICT" if long_votes > 0 and short_votes > 0 else "CONSENSUS" if majority != "NEUTRAL" else "WAIT",
        "long_votes": long_votes,
        "short_votes": short_votes,
        "votes": {k: v["vote"] for k, v in agent_arguments.items()},
        "confidence": round(sum(v["confidence"] for v in agent_arguments.values()) / len(agent_arguments)),
        "debate": debate,
        "strongest_support": strongest_support[0].upper() if strongest_support[0] else "NONE",
        "strongest_dissent": strongest_dissent[0].upper() if strongest_dissent[0] else "NONE",
        "summary": (
            f"{long_votes} of 6 agents favour LONG." if long_votes > short_votes
            else f"{short_votes} of 6 agents favour SHORT." if short_votes > long_votes
            else "The council has no directional majority."
        ),
        "weights": weights,
        "weighted_long_score": round(long_score, 1),
        "weighted_short_score": round(short_score, 1),
        "weighted_long_pct": weighted_long_pct,
        "weighted_short_pct": weighted_short_pct,
        "deliberation": deliberation,
        "verdict": final_verdict,
        "verdict_state": verdict_state,
        "verdict_confidence": verdict_confidence,
        "verdict_reason": verdict_reason,
        "risk_gate": validation_status == "ENTRY_VALIDATED",
    }


    city_data["historical_memory"] = {
        "status": memory_status,
        "records": len(historical_trades),
        "matches": match_sample,
        "wins": match_wins,
        "losses": match_losses,
        "breakeven": match_breakeven,
        "win_rate": match_win_rate,
        "average_r": avg_match_r,
        "signal": historical_signal,
        "summary": memory_summary,
        "current_signature": current_memory,
        "top_matches": [
            {
                "date": r.get("date", ""),
                "direction": r.get("direction", ""),
                "outcome": r.get("outcome", ""),
                "r": r.get("r", ""),
                "similarity": r.get("similarity", 0),
            }
            for r in memory_matches[:5]
        ],
        "verified_records": len(verified_records),
        "outcome_recorded": len(outcome_recorded),
        "study_records": len(study_records),
        "verified_wins": verified_wins,
        "verified_losses": verified_losses,
        "verified_breakeven": verified_be,
        "verified_win_rate": verified_win_rate,
        "verified_avg_r": verified_avg_r,
        "verified_match_sample": verified_matches,
        "verified_match_win_rate": match_win_rate,
        "verified_match_avg_r": avg_match_r,
    }

    city_json = json.dumps(city_data)


    # ============================================================
    # MORDOR 3D HTML
    # ============================================================

    city_html = """
    <!DOCTYPE html>
    <html>
    <head>
    <meta charset="UTF-8">
    <link href="https://fonts.googleapis.com/css2?family=Cinzel:wght@700;900&display=swap" rel="stylesheet">
    <style>
    html,body{margin:0;width:100%;height:100%;overflow:hidden;background:#020202;font-family:Arial,Helvetica,sans-serif}
    #brand h1,.council-title,.council-decision,.live-title,.council-verdict-value,.agent-name,.readout-title,.historical-title{font-family:'Cinzel',Georgia,'Times New Roman',serif}
    #city{width:100%;height:100%;min-height:680px;position:relative;overflow:hidden;background:radial-gradient(circle at 50% 55%,rgba(135,43,10,.16),transparent 36%),linear-gradient(#020202,#0a0503)}
    canvas{display:block}
    #hud{position:absolute;inset:0;pointer-events:none;z-index:10}
    #liveBanner{position:absolute;top:4px;left:285px;right:360px;width:auto;padding:6px 8px;border:1px solid rgba(150,82,42,.72);background:linear-gradient(90deg,rgba(8,4,3,.97),rgba(28,10,5,.95),rgba(8,4,3,.97));box-shadow:0 0 30px rgba(0,0,0,.65),0 0 22px rgba(150,54,15,.14);backdrop-filter:blur(8px);z-index:20;box-sizing:border-box}#liveTop{display:flex;align-items:center;justify-content:space-between;gap:10px}.live-kicker{font-size:6px;letter-spacing:2px;color:#8e705d}.live-title{font-size:11px;letter-spacing:2.2px;font-weight:900;color:#e3c5aa}.live-status{font-size:7px;letter-spacing:1.3px;padding:4px 7px;border:1px solid #704125;color:#e0ad88;background:#110806;white-space:nowrap}.live-status.live{box-shadow:0 0 14px rgba(255,91,25,.18)}#liveGrid{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:4px;margin-top:5px}.live-cell{min-width:0;padding:4px 5px;border:1px solid rgba(112,65,37,.28);background:rgba(13,6,4,.66)}
     #liveGrid .live-cell:nth-child(1){grid-column:span 2}#liveGrid .live-cell:nth-child(2){grid-column:span 2}
    #liveLeftRail{position:absolute;left:28px;top:150px;width:240px;display:flex;flex-direction:column;gap:6px;z-index:19;pointer-events:none}.rail-card{padding:8px 9px;border:1px solid rgba(135,74,38,.62);background:rgba(7,4,3,.88);box-shadow:0 0 24px rgba(0,0,0,.55);backdrop-filter:blur(6px)}.rail-title{font-size:6px;letter-spacing:1.6px;color:#8e705d}.rail-value{margin-top:3px;font-size:10px;font-weight:800;letter-spacing:.6px;color:#d7bda6}.rail-sub{margin-top:2px;font-size:6.5px;line-height:1.35;color:#78665b}.rail-good{color:#d6c09f}.rail-bad{color:#c87557}.rail-neutral{color:#a28c7c}.live-cell.live-focus{border-color:rgba(170,89,37,.52);box-shadow:inset 0 0 16px rgba(120,45,14,.08)}.live-label{font-size:5.5px;letter-spacing:1.1px;color:#766257}.live-value{margin-top:2px;font-size:8px;letter-spacing:.5px;font-weight:800;color:#d4b59b;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.live-sub{margin-top:1px;font-size:5.5px;color:#756359;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.live-good{color:#d6c09f}.live-bad{color:#c87557}.live-neutral{color:#a28c7c}.live-scenario{border-color:rgba(170,89,37,.48)}.live-pulse{animation:livePulse 1.8s ease-in-out infinite}@keyframes livePulse{0%,100%{box-shadow:inset 0 0 0 rgba(190,90,30,0)}50%{box-shadow:inset 0 0 18px rgba(190,90,30,.10)}}@media(max-width:1200px){#liveBanner{left:260px;right:315px}#liveGrid{grid-template-columns:repeat(4,minmax(0,1fr))}.live-value{font-size:8px}#liveGrid .live-cell:nth-child(1),#liveGrid .live-cell:nth-child(8),#liveGrid .live-cell:nth-child(9){grid-column:span 2}#agentPanel{left:275px;width:290px}}@media(max-width:900px){#liveBanner{left:12px;right:12px;top:8px}#liveGrid{grid-template-columns:repeat(3,minmax(0,1fr))}.live-title{font-size:11px}.live-kicker{display:none}#liveLeftRail{display:none}#agentPanel{left:12px;right:12px;width:auto;top:110px;max-height:calc(100% - 125px)}}#brand{position:absolute;top:22px;left:28px;color:#d8c8b8;text-shadow:0 2px 15px #000}
    #brand h1{margin:0;font-size:22px;letter-spacing:6px;font-weight:800}
    #brand p{margin:6px 0 0;color:#7b6b5e;font-size:9px;letter-spacing:3px}
    #marketBadge{margin-top:14px;display:inline-block;padding:8px 12px;border:1px solid #704125;background:rgba(8,5,3,.84);color:#d1b49b;border-radius:4px;font-size:10px;letter-spacing:1.4px}
    #instructions{position:absolute;top:24px;right:28px;color:#76685e;font-size:9px;line-height:1.6;text-align:right;letter-spacing:1.5px}
    #eyeViewBtn{display:inline-block;margin-top:7px;padding:5px 10px;border:1px solid rgba(190,96,42,.8);background:rgba(8,4,3,.85);color:#e0ad88;font-size:9px;letter-spacing:1.6px;cursor:pointer;pointer-events:auto;font-family:inherit}
    #eyeViewBtn:hover{background:rgba(80,25,10,.85);color:#ead0b8;border-color:rgba(220,120,50,.9)}
    #towerReadout{display:none}
    .readout-title{color:#d0b79f;font-size:10px;letter-spacing:2px;margin-bottom:9px}
    .readout-row{display:flex;justify-content:space-between;gap:12px;margin-top:6px;font-size:9px;letter-spacing:.8px}
    .readout-row span:first-child{color:#716259}.readout-row span:last-child{color:#c5aa92;text-align:right}
    #councilPanel{position:absolute;right:28px;top:120px;width:300px;max-height:calc(100% - 145px);padding:14px 15px;border:1px solid rgba(135,74,38,.72);background:rgba(7,4,3,.9);box-shadow:0 0 38px rgba(0,0,0,.65);backdrop-filter:blur(7px);color:#c9b5a4;box-sizing:border-box;overflow-y:auto;overflow-x:hidden;scrollbar-width:thin;scrollbar-color:#704125 rgba(7,4,3,.35);pointer-events:auto;z-index:31;overscroll-behavior:contain}
    #councilPanel::-webkit-scrollbar{width:6px}#councilPanel::-webkit-scrollbar-track{background:rgba(7,4,3,.35)}#councilPanel::-webkit-scrollbar-thumb{background:#704125;border-radius:5px}#councilPanel::-webkit-scrollbar-thumb:hover{background:#8e502b}
    .council-head{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid rgba(112,65,37,.35);padding-bottom:9px;margin-bottom:9px}.war-gate{margin:8px 0 10px;padding:9px;border:1px solid rgba(112,65,37,.45);background:rgba(12,6,4,.72)}.war-gate-title{font-size:7px;letter-spacing:1.7px;color:#8e705d;text-align:center}.war-gate-state{margin-top:5px;text-align:center;font-size:14px;letter-spacing:2px;font-weight:900;color:#d9bda5}.war-gate-state.gate-pass{color:#d6c09f;text-shadow:0 0 12px rgba(220,166,104,.25)}.war-gate-state.gate-block{color:#c87557;text-shadow:0 0 12px rgba(180,65,35,.22)}.war-gate-state.gate-neutral{color:#a28c7c}.war-gate-row{display:grid;grid-template-columns:repeat(3,1fr);gap:4px;margin-top:7px}.war-gate-tf{padding:5px 3px;border:1px solid rgba(112,65,37,.3);text-align:center;background:rgba(18,9,6,.55)}.war-gate-tf-label{font-size:6px;letter-spacing:1px;color:#766257}.war-gate-tf-value{margin-top:3px;font-size:8px;font-weight:800;color:#a28c7c}.war-gate-tf-value.tf-bull{color:#d6c09f}.war-gate-tf-value.tf-bear{color:#c87557}.war-gate-reason{margin-top:7px;text-align:center;font-size:7px;line-height:1.35;color:#806e62}.council-title{font-size:10px;letter-spacing:2px;color:#e0c5ae;font-weight:800}.council-state{font-size:8px;letter-spacing:1.4px;padding:4px 7px;border:1px solid #704125;color:#d7ad8d;background:#100806}.council-decision{text-align:center;font-size:19px;letter-spacing:3px;font-weight:900;color:#e5cbb5;padding:7px 0 10px;text-shadow:0 0 14px rgba(218,91,31,.35)}.council-summary{text-align:center;color:#8d796c;font-size:9px;line-height:1.4;margin-bottom:10px}.council-agent{display:grid;grid-template-columns:1fr auto;gap:8px;padding:5px 0;border-top:1px solid rgba(112,65,37,.22);font-size:8px;letter-spacing:1px}.council-agent-name{color:#9d8979}.council-agent-vote{color:#d2b198;font-weight:700}.council-counts{display:flex;justify-content:center;gap:18px;margin-top:10px;color:#8e7768;font-size:8px;letter-spacing:1px}.council-counts b{color:#d1af95}.council-note{margin-top:9px;text-align:center;color:#5f5047;font-size:7px;letter-spacing:1.2px}.council-section{margin-top:9px;padding:8px 9px;border:1px solid rgba(112,65,37,.30);background:rgba(15,8,5,.48);font-size:8px;line-height:1.5;color:#aa9280}.council-section b{display:block;color:#8e705d;font-size:7px;letter-spacing:1.4px;margin-bottom:4px}.council-verdict{margin-top:10px;padding:10px;border:1px solid rgba(177,91,37,.62);background:rgba(35,13,6,.72);text-align:center}.council-verdict-label{font-size:7px;letter-spacing:2px;color:#8e705d}.council-verdict-value{margin-top:5px;font-size:16px;letter-spacing:2px;font-weight:900;color:#e6c8ad}.council-verdict-state{margin-top:5px;font-size:8px;letter-spacing:1.2px;color:#b8957d}.council-agent-vote{font-weight:700}.council-agent-confidence{color:#78675c;font-size:7px;text-align:right}.council-confidence{text-align:center;margin:8px 0;color:#c9a98d;font-size:8px;letter-spacing:1.2px}.council-debate{margin-top:9px;padding:8px 9px;border:1px solid rgba(112,65,37,.38);background:rgba(20,10,6,.58);color:#bda28f;font-size:8px;line-height:1.5}.council-debate b{display:block;color:#8e705d;font-size:7px;letter-spacing:1.4px;margin-bottom:4px}
    #historicalPanel{position:absolute;left:28px;bottom:58px;width:365px;max-height:250px;overflow:auto;padding:11px 12px;border:1px solid rgba(121,66,35,.65);background:rgba(7,4,3,.88);box-shadow:0 0 30px rgba(0,0,0,.65);backdrop-filter:blur(6px);color:#bda38e;pointer-events:none;z-index:18}.historical-title{font-size:8px;letter-spacing:1.7px;color:#d6b79d;font-weight:800}.historical-status{display:inline-block;margin-top:5px;padding:3px 6px;border:1px solid rgba(112,65,37,.5);font-size:7px;letter-spacing:1px;color:#c9a083}.historical-label{margin-top:8px;font-size:6.5px;letter-spacing:1.2px;color:#806a5b}.historical-path{margin-top:3px;font-size:8px;line-height:1.4;color:#cdb49f}.historical-cont{margin-top:4px;padding:5px 6px;border-top:1px solid rgba(112,65,37,.2);font-size:7.5px;line-height:1.35}.historical-cont b{color:#e0bea1}.historical-pathway{display:block;color:#846e5f;font-size:6.8px;margin-top:2px}.historical-note{margin-top:8px;padding-top:7px;border-top:1px solid rgba(112,65,37,.25);font-size:7px;line-height:1.45;color:#806f63}@media(max-width:900px){#historicalPanel{left:10px;bottom:20px;width:calc(100% - 20px);max-height:190px}}
    #legend{position:absolute;left:28px;bottom:27px;color:#716258;font-size:9px;letter-spacing:1.3px}
    #legend b{color:#9c7c64;font-weight:600}
    #vignette{position:absolute;inset:0;box-shadow:inset 0 0 170px rgba(0,0,0,.9),inset 0 -100px 140px rgba(0,0,0,.55);pointer-events:none}
    #agentPanel{position:absolute;left:330px;top:150px;width:300px;max-height:calc(100% - 180px);padding:16px;box-sizing:border-box;border:1px solid rgba(135,74,38,.72);background:rgba(7,4,3,.94);color:#c9b5a4;box-shadow:0 0 38px rgba(0,0,0,.7);backdrop-filter:blur(7px);pointer-events:auto;opacity:0;transform:translateX(-10px);transition:opacity .22s,transform .22s;overflow-y:auto;overflow-x:hidden;scrollbar-width:thin;scrollbar-color:#704125 rgba(7,4,3,.35);z-index:30;overscroll-behavior:contain}
    #agentPanel.visible{opacity:1;transform:translateX(0)}
    #agentPanel::-webkit-scrollbar{width:5px}#agentPanel::-webkit-scrollbar-track{background:rgba(7,4,3,.35)}#agentPanel::-webkit-scrollbar-thumb{background:#704125;border-radius:4px}
    .agent-kicker{font-size:9px;letter-spacing:2px;color:#8e705d;margin-bottom:7px}
    .agent-name{font-size:18px;letter-spacing:2px;color:#e1c9b3;font-weight:800;margin-bottom:5px}
    .agent-role{font-size:10px;line-height:1.5;color:#877568;margin-bottom:13px}
    .agent-status{display:inline-block;padding:5px 8px;border:1px solid #704125;background:#100806;color:#d9ad8c;font-size:9px;letter-spacing:1.2px;margin-bottom:12px}
    .agent-detail{font-size:10px;line-height:1.65;color:#b39a88;border-top:1px solid rgba(112,65,37,.35);padding-top:9px}
    .agent-detail div{margin:2px 0}
    .agent-assessment{margin-top:10px;padding:9px 10px;border:1px solid rgba(112,65,37,.38);background:rgba(20,10,6,.58);color:#d0b59f;font-size:10px;line-height:1.5}
    .agent-assessment b{display:block;color:#8e705d;font-size:8px;letter-spacing:1.5px;margin-bottom:4px}
    .agent-watch{margin-top:8px;color:#8d796c;font-size:9px;line-height:1.45}
    .trade-study-box{display:none;margin-top:10px;padding:9px 10px;border:1px solid rgba(177,91,37,.42);background:rgba(27,11,6,.62)}
    .trade-study-title{font-size:7px;letter-spacing:1.6px;color:#8e705d;margin-bottom:5px}
    .trade-study-score{font-size:16px;font-weight:900;letter-spacing:2px;color:#e3c2a8}
    .trade-study-scope{margin-top:4px;font-size:7px;letter-spacing:1px;color:#8d796c}
    .trade-study-match{margin-top:6px;font-size:8px;line-height:1.45;color:#bca18e}.trade-study-fingerprint{margin-top:9px;padding-top:8px;border-top:1px solid rgba(112,65,37,.28)}.trade-study-row-title{margin-top:7px;color:#8e705d;font-size:6.5px;letter-spacing:1.2px}.trade-study-list{margin-top:3px;color:#bca18e;font-size:7.5px;line-height:1.45}
    .agent-close{position:absolute;top:8px;right:9px;width:24px;height:24px;padding:0;border:1px solid rgba(135,74,38,.62);background:rgba(20,8,5,.78);color:#c9a98d;font-size:16px;line-height:20px;font-family:Arial,Helvetica,sans-serif;cursor:pointer;text-align:center;pointer-events:auto}.agent-close:hover{background:rgba(80,25,10,.82);color:#ead0b8;border-color:rgba(190,96,42,.82)}
    .agent-hint{margin-top:11px;font-size:8px;letter-spacing:1.2px;color:#5f5047}
    .agent-label{position:absolute;transform:translate(-50%,-50%);padding:5px 8px;border:1px solid rgba(137,76,39,.7);background:rgba(7,4,3,.82);color:#d1b49b;font-size:9px;letter-spacing:1.3px;white-space:nowrap;pointer-events:none;text-shadow:0 2px 8px #000;opacity:.86}
    
    /* ---- LAYOUT FIX 2026-12-03: HUD boxes were measured overlapping in headless Chrome ---- */
    /* Desktop: #liveBanner covered the tail of the #brand heading. Mid widths: banner also */
    /* clipped the top of #councilPanel. Phones: the full-width banner covered #brand and */
    /* #instructions and overlapped #councilPanel; #legend sat inside #historicalPanel; */
    /* #agentPanel's mobile rule was overridden by its later base rule. */
    #liveBanner{left:335px}
    @media(max-width:1200px){#liveBanner{left:300px;right:315px}#brand h1{font-size:18px;letter-spacing:3px}#councilPanel{top:200px;max-height:calc(100% - 215px)}}
    @media(max-width:900px){#brand{display:none}#instructions{display:none}#liveBanner{left:8px;right:8px;top:8px}#liveGrid{grid-template-columns:repeat(3,minmax(0,1fr))}#liveLeftRail{display:none}#historicalPanel{display:none}#legend{display:none}#councilPanel{top:auto;bottom:15px;left:12px;right:12px;width:auto;max-height:calc(100% - 275px)}#agentPanel{left:12px;right:12px;width:auto;top:auto;bottom:15px;max-height:calc(100% - 275px);z-index:32}}
</style>
    </head>
    <body>
    <div id="city">
    <div id="hud">
    <div id="liveBanner">
    <div id="liveTop"><div><div class="live-kicker">AI TRADING CITY · CENTRAL COMMAND</div><div class="live-title">WAR COUNCIL — LIVE MARKET COMMAND DECK</div></div><div class="live-status live" id="liveConnection">● MT5 LIVE</div></div>
    <div id="liveGrid">
    <div class="live-cell live-focus"><div class="live-label">__TOWER_LIVE_LABEL__</div><div class="live-value" id="livePrice">—</div><div class="live-sub" id="liveSpread">BID / ASK / SPREAD</div></div><div class="live-cell live-focus"><div class="live-label">ACCOUNT · LIVE FLOATING PNL</div><div class="live-value" id="livePnl">—</div><div class="live-sub" id="livePnlSub">BALANCE / EQUITY</div></div>
    <div class="live-cell"><div class="live-label">BRISBANE CLOCK</div><div class="live-value" id="liveTime">—</div><div class="live-sub" id="liveSession">MARKET SESSION</div></div>
    <div class="live-cell"><div class="live-label">4H TREND</div><div class="live-value" id="live4H">—</div><div class="live-sub">HARD TRADE GATE</div></div>
    <div class="live-cell"><div class="live-label">1H TREND</div><div class="live-value" id="live1H">—</div><div class="live-sub">HARD TRADE GATE</div></div>
    <div class="live-cell"><div class="live-label">15M TREND</div><div class="live-value" id="live15M">—</div><div class="live-sub">HARD TRADE GATE</div></div>
    <div class="live-cell live-focus"><div class="live-label">ALIGNMENT</div><div class="live-value" id="liveAlignment">—</div><div class="live-sub" id="liveAlignmentSub">4H + 1H + 15M</div></div>
    <div class="live-cell"><div class="live-label">M30 / M15 REACTION</div><div class="live-value" id="liveReaction">—</div><div class="live-sub">REACTION STRUCTURE</div></div>
    <div class="live-cell live-scenario live-focus"><div class="live-label">LOOK-AHEAD · FUTURE SCENARIO</div><div class="live-value" id="liveScenarios">—</div><div class="live-sub" id="liveScenarioTop">NO QUALIFIED SCENARIO</div></div>
    <div class="live-cell live-focus"><div class="live-label">WAR COUNCIL · FINAL STATE</div><div class="live-value" id="liveFinal">—</div><div class="live-sub" id="liveFinalSub">DETERMINISTIC DECISION</div></div>
    </div></div>
    <div id="brand"><h1>AI TRADING CITY</h1><p>MORDOR V3 · THE CITY AWAKENS</p><div id="marketBadge">LOADING MARKET</div></div>
    <div id="instructions">DRAG · ROTATE<br>SCROLL · ZOOM<br>THE CITY IS ALIVE<br>LIVE COMMAND DECK · SNAPSHOT<br>__TOWER_SPIRE__<br><button id="eyeViewBtn" type="button" title="Eye view — Eye centred, Mount Doom to the right of the tower">👁 EYE VIEW</button></div>
    <div id="liveLeftRail">
    <div class="rail-card"><div class="rail-title">LIVE MARKET</div><div class="rail-value" id="railPrice">—</div><div class="rail-sub" id="railSpread">BID / ASK / SPREAD</div></div><div class="rail-card"><div class="rail-title">ACCOUNT PNL</div><div class="rail-value" id="railPnl">—</div><div class="rail-sub" id="railPnlSub">FLOATING PNL · EQUITY</div></div>
    <div class="rail-card"><div class="rail-title">TREND GATE</div><div class="rail-value" id="railTrends">4H — · 1H — · 15M —</div><div class="rail-sub" id="railAlignment">WAITING FOR ALIGNMENT</div></div>
    <div class="rail-card"><div class="rail-title">REACTION</div><div class="rail-value" id="railReaction">M30 — · M15 —</div><div class="rail-sub">REACTION STRUCTURE</div></div>
    <div class="rail-card"><div class="rail-title">LOOK-AHEAD</div><div class="rail-value" id="railScenario">0 FUTURE SCENARIOS</div><div class="rail-sub" id="railScenarioDetail">NO QUALIFIED SCENARIO</div></div>
    <div class="rail-card"><div class="rail-title">FINAL STATE</div><div class="rail-value" id="railFinal">WAIT</div><div class="rail-sub" id="railFinalSub">DETERMINISTIC DECISION</div></div>
    </div>
    <div id="agentPanel">
    <button class="agent-close" id="agentClose" type="button" aria-label="Close agent tower panel">×</button>
    <div class="agent-kicker">AGENT TOWER</div>
    <div class="agent-name" id="agentName">SELECT A DISTRICT</div>
    <div class="agent-role" id="agentRole">Click one of the six AI towers to inspect its current state.</div>
    <div class="agent-status" id="agentStatus">IDLE</div>
    <div class="agent-detail" id="agentDetails"></div>
    <div class="agent-assessment" id="agentAssessment"><b>CURRENT ASSESSMENT</b>Awaiting agent selection.</div>
    <div class="agent-watch" id="agentWatch">Watching: —</div>
    <div class="trade-study-box" id="tradeStudyBox">
    <div class="trade-study-title">TRADE STUDY · NON-VOTING</div>
    <div class="trade-study-score" id="tradeStudyScore">NO MATCH</div>
    <div class="trade-study-scope" id="tradeStudyScope">Historical feature comparison only.</div>
    <div class="trade-study-match" id="tradeStudyMatch">Awaiting Journal selection.</div>
    <div class="trade-study-fingerprint">
    <div class="trade-study-row-title">MATCHED FEATURES</div>
    <div class="trade-study-list" id="tradeStudyMatched">—</div>
    <div class="trade-study-row-title">CURRENT SETUP FEATURES NOT IN CASE</div>
    <div class="trade-study-list" id="tradeStudyCurrentOnly">—</div>
    <div class="trade-study-row-title">CASE FEATURES NOT SEEN CURRENTLY</div>
    <div class="trade-study-list" id="tradeStudyHistoricalOnly">—</div>
    </div>
    </div>
    <div class="agent-hint">CLICK A TOWER · DRAG TO ROTATE</div>
    </div>
    <div id="agentLabels"></div>
    <div id="councilPanel">
    <div class="council-head"><div class="council-title">THE WAR COUNCIL</div><div class="council-state" id="councilState">WAIT</div></div>
    <div class="war-gate">
    <div class="war-gate-title">DETERMINISTIC TREND GATE · NON-OVERRIDABLE</div>
    <div class="war-gate-state gate-neutral" id="warGateState">ANALYSING</div>
    <div class="war-gate-row">
    <div class="war-gate-tf"><div class="war-gate-tf-label">4H</div><div class="war-gate-tf-value" id="warGate4H">—</div></div>
    <div class="war-gate-tf"><div class="war-gate-tf-label">1H</div><div class="war-gate-tf-value" id="warGate1H">—</div></div>
    <div class="war-gate-tf"><div class="war-gate-tf-label">15M</div><div class="war-gate-tf-value" id="warGate15M">—</div></div>
    </div>
    <div class="war-gate-reason" id="warGateReason">Waiting for 4H / 1H / 15M structure.</div>
    </div>
    <div class="council-decision" id="councilDecision">NO CONSENSUS</div>
    <div class="council-summary" id="councilSummary">Six agents are assessing the market.</div>
    <div id="councilAgents"></div>
    <div class="council-counts"><span>LONG <b id="longVotes">0</b></span><span>SHORT <b id="shortVotes">0</b></span></div>
    <div class="council-confidence" id="councilConfidence">COUNCIL CONFIDENCE · 0%</div>
    <div class="council-debate"><b>COUNCIL DEBATE</b><span id="councilDebate">Awaiting agent arguments.</span></div>
    <div class="council-section"><b>DELIBERATION</b><span id="councilDeliberation">The Council is weighing the evidence.</span></div>
    <div class="council-section"><b>EVIDENCE WEIGHT</b><span id="councilWeight">LONG 0% · SHORT 0%</span></div>
    <div class="council-verdict"><div class="council-verdict-label">FINAL COUNCIL VERDICT</div><div class="council-verdict-value" id="councilVerdict">WAIT</div><div class="council-verdict-state" id="councilVerdictState">AWAITING DELIBERATION</div></div>
    <div class="council-section"><b>VERDICT REASON</b><span id="councilVerdictReason">Awaiting Council deliberation.</span></div>
    <div class="council-note">THE COUNCIL ADVISES · DETERMINISTIC RULES DECIDE</div>
    </div>
    <div id="towerReadout">
    <div class="readout-title">THE WAR COUNCIL</div>
    <div class="readout-row"><span>MARKET</span><span id="rMarket">—</span></div>
    <div class="readout-row"><span>PRICE</span><span id="rPrice">—</span></div>
    <div class="readout-row"><span>BIAS</span><span id="rBias">—</span></div>
    <div class="readout-row"><span>SETUP</span><span id="rSetup">—</span></div>
    <div class="readout-row"><span>ACTION</span><span id="rAction">—</span></div>
    </div>
    <div id="historicalPanel">
    <div class="historical-title">HISTORICAL PATTERN ENGINE · V2.3.4</div>
    <div class="historical-status" id="historicalStatus">STUDY ONLY</div>
    <div class="historical-label">CURRENT DEVELOPMENT</div>
    <div class="historical-path" id="historicalCurrent">—</div>
    <div class="historical-label">LATEST MEANINGFUL CHECKPOINT</div>
    <div class="historical-path" id="historicalCheckpoint">—</div>
    <div class="historical-label">HISTORICAL CONTINUATIONS</div>
    <div id="historicalContinuations">—</div>
    <div class="historical-note" id="historicalObservation">Historical evidence describes prior development only.</div>
    </div>
    <div id="legend"><b>THE DISTRICTS</b> · MARKET · STRUCTURE · LIQUIDITY · FVG · RISK · JOURNAL</div>
    </div>
    <div id="vignette"></div>
    </div>
    <script src="https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.min.js"></script>
    <script>window.THREE||document.write('<script src="https://unpkg.com/three@0.160.0/build/three.min.js"><\/script>')</script>
    <script>window.THREE||document.write('<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/0.160.0/three.min.js"><\/script>')</script>
    <script>if(!window.THREE){var _mb=document.getElementById("marketBadge");if(_mb)_mb.textContent="3D SCENE OFFLINE \u2014 3D LIBRARY FAILED TO LOAD";}</script>
    <script>
    const DATA=__CITY_DATA__;
    const LIVE_TICK_URL=__LIVE_TICK_URL__;
    const root=document.getElementById("city");
    const scene=new THREE.Scene();
    scene.background=new THREE.Color(0x120c09);
    scene.fog=new THREE.FogExp2(0x241209,0.0031);
    // Initial view: fully zoomed out (Andy's call 2026-12-03) — the widest
    // field of view and the maximum orbit radius, so the whole city, both
    // trading towers, the Eye and Mount Doom are in frame on first load.
    // Drag / scroll still zooms and orbits in from here; the wheel clamp
    // below (100–300) means this IS the farthest the camera can go.
    const _cw=root.clientWidth||1,_ch=root.clientHeight||1;
    const camera=new THREE.PerspectiveCamera(52,_cw/_ch,.1,900);
    let renderer;
    try{renderer=new THREE.WebGLRenderer({antialias:true,powerPreference:"high-performance"});}
    catch(_e){try{renderer=new THREE.WebGLRenderer({antialias:false,powerPreference:"default"});}catch(_e2){var _mb2=document.getElementById("marketBadge");if(_mb2)_mb2.textContent="3D SCENE OFFLINE \u2014 WEBGL UNAVAILABLE";throw _e2;}}
    renderer.setPixelRatio(Math.min(window.devicePixelRatio||1,1.8));
    renderer.setSize(_cw,_ch);
    renderer.shadowMap.enabled=true;
    renderer.shadowMap.type=THREE.PCFSoftShadowMap;
    renderer.outputColorSpace=THREE.SRGBColorSpace;
    renderer.toneMapping=THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure=3.0;
    root.insertBefore(renderer.domElement,root.firstChild);
    renderer.domElement.addEventListener("webglcontextlost",function(e){e.preventDefault();});
    renderer.domElement.addEventListener("webglcontextrestored",function(){const w=root.clientWidth||1,h=root.clientHeight||1;camera.aspect=w/h;camera.updateProjectionMatrix();renderer.setSize(w,h);});

    // ---- MORDOR SKY — blood moon + horizon glow (runtime canvas sprites, no assets) ----
    function glowSprite(inner,outer,size,opacity){
     const c=document.createElement("canvas");c.width=c.height=256;
     const g=c.getContext("2d");const grad=g.createRadialGradient(128,128,0,128,128,128);
     grad.addColorStop(0,inner);grad.addColorStop(.45,outer);grad.addColorStop(1,"rgba(0,0,0,0)");
     g.fillStyle=grad;g.fillRect(0,0,256,256);
     const tex=new THREE.CanvasTexture(c);
     const sp=new THREE.Sprite(new THREE.SpriteMaterial({map:tex,transparent:true,opacity:opacity,depthWrite:false,blending:THREE.AdditiveBlending}));
     sp.scale.set(size,size,1);return sp;
    }
    // Low ember glow on the northern horizon, behind the mountains.
    const horizonGlow=glowSprite("rgba(255,80,10,0.55)","rgba(120,20,0,0.28)",460,0.5);
    horizonGlow.position.set(0,24,-215);scene.add(horizonGlow);
    // Blood moon — a plain sphere so it stays round from any orbit angle.
    const bloodMoon=new THREE.Mesh(new THREE.SphereGeometry(14,32,16),new THREE.MeshBasicMaterial({color:0xd83a12,fog:false}));
    bloodMoon.position.set(-155,150,-265);scene.add(bloodMoon);
    const bloodMoonHalo=glowSprite("rgba(255,70,20,0.5)","rgba(120,15,0,0.22)",130,0.85);
    bloodMoonHalo.position.copy(bloodMoon.position);scene.add(bloodMoonHalo);
    const bloodMoonLight=new THREE.PointLight(0xff3a10,40,430,2);bloodMoonLight.position.set(-155,150,-245);scene.add(bloodMoonLight);

    scene.add(new THREE.HemisphereLight(0xd9bda2,0x4a2d1e,6.0));
    const moon=new THREE.DirectionalLight(0xffe1c7,6.0);
    moon.position.set(-90,160,90);moon.castShadow=true;moon.shadow.mapSize.set(2048,2048);scene.add(moon);
    const cityLight=new THREE.PointLight(0xff7040,82,380,2);cityLight.position.set(0,30,0);scene.add(cityLight);

    // High city fill: this is deliberately strong so the architecture never disappears into black.
    const cityFill=new THREE.PointLight(0xffc29d,112,540,2);
    cityFill.position.set(0,85,20);
    scene.add(cityFill);

    // Broad cool/warm separation light for readable silhouettes.
    const skylineFill=new THREE.DirectionalLight(0xc9b5a5,3.5);
    skylineFill.position.set(-120,160,90);
    skylineFill.target.position.set(0,0,0);
    scene.add(skylineFill);
    // Cold moonlight rim from the far side — silhouettes against the warm lava.
    const moonRim=new THREE.DirectionalLight(0x8a97b8,1.1);
    moonRim.position.set(140,120,-160);
    scene.add(moonRim);
    const lavaLight=new THREE.PointLight(__LAVA_ACCENT__,155,390,2);lavaLight.position.set(0,-1,0);scene.add(lavaLight);
    const northLight=new THREE.PointLight(0xffb48a,70,280,2);
    northLight.position.set(0,24,-75);scene.add(northLight);
    const southLight=new THREE.PointLight(0xff8755,58,280,2);
    southLight.position.set(0,20,75);scene.add(southLight);
    const eastLight=new THREE.PointLight(0xffa06d,50,250,2);
    eastLight.position.set(70,18,0);scene.add(eastLight);
    const westLight=new THREE.PointLight(0xff7b50,50,250,2);
    westLight.position.set(-70,18,0);scene.add(westLight);


    const MAT={
    stone:new THREE.MeshStandardMaterial({color:0x665047,roughness:.78,metalness:.08}),
    stone2:new THREE.MeshStandardMaterial({color:0x806456,roughness:.72,metalness:.12}),
    black:new THREE.MeshStandardMaterial({color:0x3b302b,roughness:.92}),
    iron:new THREE.MeshStandardMaterial({color:0x080808,metalness:.8,roughness:.35}),
    road:new THREE.MeshStandardMaterial({color:0x2d211c,roughness:.96}),
    lava:new THREE.MeshStandardMaterial({color:0xd84a16,emissive:0xb73508,emissiveIntensity:4.2,roughness:.4}),
    lava2:new THREE.MeshStandardMaterial({color:0xe54a0d,emissive:0xd02d05,emissiveIntensity:4.8,roughness:.32}),
    window:new THREE.MeshStandardMaterial({color:0xffd49b,emissive:0xff7020,emissiveIntensity:9,roughness:.2}),
    windowDim:new THREE.MeshStandardMaterial({color:0xd47a3d,emissive:0x9a320c,emissiveIntensity:4.5,roughness:.38})
    };

    // ---- BARAD-DUR STONE — procedural cracked obsidian (runtime canvas, no assets) ----
    // Near-black basalt flecked with ash and split by hairline lava cracks, so the
    // towers read as real weathered rock instead of flat colour.
    function basaltTexture(){
     const c=document.createElement("canvas");c.width=c.height=256;
     const g=c.getContext("2d");
     g.fillStyle="#0b0908";g.fillRect(0,0,256,256);
     for(let i=0;i<2600;i++){
       const v=Math.random();
       g.fillStyle=v>.82?"rgba(70,52,40,0.5)":(v>.5?"rgba(28,22,19,0.6)":"rgba(4,3,3,0.55)");
       g.fillRect(Math.random()*256,Math.random()*256,1+Math.random()*2.2,1+Math.random()*2.2);
     }
     // Vertical strata lines.
     for(let i=0;i<26;i++){
       g.strokeStyle="rgba(0,0,0,0.55)";g.lineWidth=.6+Math.random()*1.4;g.beginPath();
       const x=Math.random()*256;g.moveTo(x,0);
       g.bezierCurveTo(x+8,85,x-8,170,x+4,256);g.stroke();
     }
     // Hairline glowing cracks.
     for(let i=0;i<14;i++){
       g.strokeStyle=i%3===0?"rgba(255,80,15,0.85)":"rgba(120,30,5,0.7)";g.lineWidth=.7+Math.random()*.8;g.beginPath();
       let x=Math.random()*256,y=Math.random()*120;g.moveTo(x,y);
       for(let k=0;k<5;k++){x+=(Math.random()-.5)*22;y+=14+Math.random()*22;g.lineTo(x,y);}
       g.stroke();
     }
     const tex=new THREE.CanvasTexture(c);
     tex.wrapS=tex.wrapT=THREE.RepeatWrapping;tex.repeat.set(2,3);
     return tex;
    }
    const basaltTex=basaltTexture();
    const basaltMat=new THREE.MeshStandardMaterial({map:basaltTex,color:0x9a938c,roughness:.82,metalness:.22});
    const obsidianMat=new THREE.MeshStandardMaterial({color:0x070606,roughness:.28,metalness:.62});
    const blackRock=new THREE.MeshStandardMaterial({color:0x100d0b,roughness:.9,metalness:.12});
    const ironBand=new THREE.MeshStandardMaterial({color:0x171512,metalness:.85,roughness:.32});
    const lavaCrackMat=new THREE.MeshStandardMaterial({color:0xff4a08,emissive:0xd02a02,emissiveIntensity:7,roughness:.3});
    const eyeGlowMat=new THREE.MeshStandardMaterial({color:0x2a0601,emissive:0xff2a05,emissiveIntensity:11,roughness:.2});

    const animatedWindows=[];
    const agentBuildings=[];
    const agentOrbs=[];
    const orcAgents=[];

    function box(w,h,d,mat,x,y,z){
     const m=new THREE.Mesh(new THREE.BoxGeometry(w,h,d),mat);
     m.position.set(x,y,z);m.castShadow=true;m.receiveShadow=true;scene.add(m);return m;
    }
    function cyl(rt,rb,h,mat,x,y,z,seg=16){
     const m=new THREE.Mesh(new THREE.CylinderGeometry(rt,rb,h,seg),mat);
     m.position.set(x,y,z);m.castShadow=true;m.receiveShadow=true;scene.add(m);return m;
    }
    function addWindows(building,w,h,d,rows,cols){
     for(let r=0;r<rows;r++)for(let c=0;c<cols;c++){
       if(Math.random()>.72)continue;
       const px=building.position.x+(c-(cols-1)/2)*(w/Math.max(cols,2));
       const py=building.position.y-h/2+(r+.65)*(h/(rows+1));
       const pz=building.position.z+d/2+.07;
       const win=box(Math.max(.28,w/cols*.34),Math.max(.35,h/rows*.24),.12,Math.random()>.35?MAT.windowDim:MAT.window,px,py,pz);
       win.userData.phase=Math.random()*Math.PI*2;animatedWindows.push(win);
     }
    }
    function addSideWindows(x,y,z,w,h,d,rows,cols){
     for(let r=0;r<rows;r++)for(let c=0;c<cols;c++){
       if(Math.random()>.68)continue;
       const win=box(.1,Math.max(.35,h/rows*.24),Math.max(.25,d/cols*.3),MAT.windowDim,x+w/2+.06,y-h/2+(r+.65)*(h/(rows+1)),z+(c-(cols-1)/2)*(d/Math.max(cols,2)));
       win.userData.phase=Math.random()*Math.PI*2;animatedWindows.push(win);
     }
    }

    // Ground
    const ground=new THREE.Mesh(new THREE.CircleGeometry(220,128),new THREE.MeshStandardMaterial({color:0x0a0706,roughness:1}));
    ground.rotation.x=-Math.PI/2;ground.position.y=-.55;ground.receiveShadow=true;scene.add(ground);

    function flatRing(inner,outer,mat,y){
     const r=new THREE.Mesh(new THREE.RingGeometry(inner,outer,128),mat);
     r.rotation.x=-Math.PI/2;r.position.y=y;scene.add(r);return r;
    }
    flatRing(145,151,MAT.lava,-.25);
    flatRing(118,121,MAT.iron,-.18);
    flatRing(86,90,MAT.lava2,-.04);
    flatRing(65,74,MAT.lava,.02);

    // Roads
    for(let i=0;i<20;i++){
     const a=i/20*Math.PI*2;
     const road=box(4.2,.28,154,MAT.road,Math.sin(a)*73,.08,Math.cos(a)*73);
     road.rotation.y=a;
     // road edge lights
     for(let q=18;q<145;q+=18){
       const x=Math.sin(a)*q,z=Math.cos(a)*q;
       const light=box(.45,.18,1.4,MAT.windowDim,x,.3,z);
       light.rotation.y=a;
     }
    }

    // Inner fortress wall
    for(let i=0;i<56;i++){
     const a=i/56*Math.PI*2,r=83;
     const h=7+Math.random()*4;
     const b=box(3.6,h,4.2,MAT.stone2,Math.sin(a)*r,h/2,Math.cos(a)*r);
     b.rotation.y=-a;
    }
    for(let i=0;i<24;i++){
     const a=i/24*Math.PI*2,r=83;
     cyl(1.7,2.1,14,MAT.black,Math.sin(a)*r,7,Math.cos(a)*r,8);
    }

    // Districts
    const districts=[
     {name:"MARKET",key:"market",angle:.25,r:53,h:31},
     {name:"STRUCTURE",key:"structure",angle:1.30,r:55,h:38},
     {name:"LIQUIDITY",key:"liquidity",angle:2.35,r:54,h:34},
     {name:"FVG",key:"fvg",angle:3.40,r:56,h:29},
     {name:"RISK",key:"risk",angle:4.45,r:53,h:42},
     {name:"JOURNAL",key:"journal",angle:5.50,r:55,h:32}
    ];

    districts.forEach((d,idx)=>{
     const x=Math.sin(d.angle)*d.r,z=Math.cos(d.angle)*d.r;
     const w=10+Math.random()*4,dep=10+Math.random()*4,h=d.h+Math.random()*8;
     const b=box(w,h,dep,basaltMat,x,h/2,z);
     addWindows(b,w,h,dep,10,4);addSideWindows(x,h/2,z,w,h,dep,9,3);
     // Iron tier band + a crown of black spikes (Barad-dur silhouette).
     box(w*.78,1.6,w*.78,ironBand,x,h+.8,z);
     for(let k=0;k<4;k++){
       const a=k*Math.PI/2+Math.PI/4;
       const sx=x+Math.cos(a)*w*.32,sz=z+Math.sin(a)*w*.32;
       const spike=new THREE.Mesh(new THREE.ConeGeometry(1.1,7+Math.random()*3,5),obsidianMat);
       spike.position.set(sx,h+5,sz);spike.castShadow=true;scene.add(spike);
     }
     const crown=new THREE.Mesh(new THREE.ConeGeometry(w*.34,9,4),obsidianMat);
     crown.position.set(x,h+6,z);crown.rotation.y=Math.PI/4;crown.castShadow=true;scene.add(crown);
     // Thin lava crack running up the front face.
     const crack=box(.5,h*.7,.15,lavaCrackMat,x,h*.42,z+dep/2+.08);
     b.userData.agentKey=d.key;agentBuildings.push({mesh:b,name:d.name,key:d.key});
    });

    // ============================================================
    // TOWER TOP FIRES — every major AI tower burns at its crown
    // ============================================================
    const towerTopFires=[];
    function createTowerTopFire(x,z,y,scale=1){
     const g=new THREE.Group();g.position.set(x,y,z);g.scale.setScalar(scale);scene.add(g);
     const bowl=new THREE.Mesh(new THREE.CylinderGeometry(1.05,1.35,.5,12),MAT.black);bowl.position.y=.15;g.add(bowl);
     const outer=new THREE.Mesh(new THREE.ConeGeometry(2.2,8.5,10),new THREE.MeshBasicMaterial({color:0xff4b08,transparent:true,opacity:.88,blending:THREE.AdditiveBlending,depthWrite:false}));outer.position.y=4.6;g.add(outer);
     const inner=new THREE.Mesh(new THREE.ConeGeometry(1.15,6.0,9),new THREE.MeshBasicMaterial({color:0xffd45a,transparent:true,opacity:.95,blending:THREE.AdditiveBlending,depthWrite:false}));inner.position.y=4.5;g.add(inner);
     const light=new THREE.PointLight(0xff4a08,18,95,2);light.position.y=2.2;g.add(light);
     const emberMat=new THREE.MeshBasicMaterial({color:0xff8a20,transparent:true,opacity:.9,blending:THREE.AdditiveBlending,depthWrite:false});
     const emberGroup=new THREE.Group();g.add(emberGroup);
     for(let i=0;i<7;i++){const e=new THREE.Mesh(new THREE.SphereGeometry(.09+Math.random()*.08,5,5),emberMat);e.position.set((Math.random()-.5)*1.5,4+Math.random()*5,(Math.random()-.5)*1.5);e.userData.phase=Math.random()*6.28;e.userData.baseY=e.position.y;emberGroup.add(e);}
     towerTopFires.push({g,outer,inner,light,embers:emberGroup,phase:Math.random()*6.28});
    }

    // Six AI district towers.
    districts.forEach(d=>{
     const x=Math.sin(d.angle)*d.r,z=Math.cos(d.angle)*d.r;
     createTowerTopFire(x,z,d.h+9.5,1.0);
    });

    // Barad-dur twin trading towers (Nasdaq / Gold) — crown fires at their spires.
    // (The central tower carries the Eye, not a fire.)
    createTowerTopFire(-20,0,72,1.35);
    createTowerTopFire(20,0,72,1.35);
    for(const x of [-28,28,-12,12]) createTowerTopFire(x,0,69,0.65);

    // ============================================================
    // VISIBLE SURFACE LAVA — broad molten rivers and pools
    // ============================================================
    const surfaceLavaMat=new THREE.MeshStandardMaterial({color:0xff3205,emissive:0xff1600,emissiveIntensity:22,roughness:.22,metalness:.02});
    const surfaceLavaHot=new THREE.MeshBasicMaterial({color:0xffb51f,transparent:true,opacity:1,blending:THREE.AdditiveBlending,depthWrite:false});
    const surfaceLavaGlow=new THREE.MeshBasicMaterial({color:0xff4b0a,transparent:true,opacity:.38,blending:THREE.AdditiveBlending,depthWrite:false});
    const surfaceLava=[];

    function lavaRiver(points,width=3.8){
     const curve=new THREE.CatmullRomCurve3(points.map(p=>new THREE.Vector3(p[0],1.35,p[1])));
     const body=new THREE.Mesh(new THREE.TubeGeometry(curve,90,width*1.35,10,false),surfaceLavaMat);scene.add(body);surfaceLava.push(body);
     const hot=new THREE.Mesh(new THREE.TubeGeometry(curve,90,width*.52,8,false),surfaceLavaHot);scene.add(hot);surfaceLava.push(hot);
     const glow=new THREE.Mesh(new THREE.TubeGeometry(curve,90,width*2.6,8,false),surfaceLavaGlow);scene.add(glow);
    }

    // Prominent arteries that visibly cross the city floor.
    lavaRiver([[-78,-18],[-58,-12],[-42,4],[-22,-4],[0,10],[22,4],[45,-8],[70,-18],[96,-12]],4.8);
    lavaRiver([[-14,-82],[-10,-62],[3,-44],[-2,-22],[8,-2],[2,20],[-10,42],[-4,63],[8,88]],4.4);
    lavaRiver([[78,28],[58,35],[40,24],[22,32],[4,25],[-16,35],[-38,28],[-60,42],[-88,34]],3.8);
    lavaRiver([[-72,-48],[-54,-38],[-38,-48],[-18,-42],[2,-50],[26,-40],[48,-52],[72,-44]],3.4);

    // Large molten pools so the lava is unmistakable from the camera.
    for(const p of [[-70,-15,10],[62,30,12],[-18,70,9],[28,-62,11],[-46,48,8]]){
     const [x,z,r]=p;
     const pool=new THREE.Mesh(new THREE.CylinderGeometry(r*1.25,r*1.35,1.8,40),surfaceLavaMat);pool.position.set(x,1.15,z);scene.add(pool);surfaceLava.push(pool);
     const core=new THREE.Mesh(new THREE.CylinderGeometry(r*.72,r*.72,.35,36),surfaceLavaHot);core.position.set(x,2.15,z);scene.add(core);surfaceLava.push(core);
    }

    // Extra broad surface molten plates — deliberately oversized and unmistakable.
    const moltenPlateMat=new THREE.MeshBasicMaterial({color:0xff2400,transparent:true,opacity:.98,blending:THREE.AdditiveBlending,depthWrite:false});
    const moltenCoreMat=new THREE.MeshBasicMaterial({color:0xffd02a,transparent:true,opacity:.92,blending:THREE.AdditiveBlending,depthWrite:false});
    function moltenPlate(x,z,w,h,rot=0){
     const g=new THREE.PlaneGeometry(w,h,1,8);
     const m=new THREE.Mesh(g,moltenPlateMat);m.rotation.x=-Math.PI/2;m.rotation.z=rot;m.position.set(x,1.05,z);scene.add(m);surfaceLava.push(m);
     const c=new THREE.Mesh(new THREE.PlaneGeometry(w*.55,h*.16),moltenCoreMat);c.rotation.x=-Math.PI/2;c.rotation.z=rot;c.position.set(x,1.08,z);scene.add(c);surfaceLava.push(c);
    }
    moltenPlate(0,0,150,10,-.12);
    moltenPlate(-20,0,10,170,.05);
    moltenPlate(0,55,120,8,.18);
    moltenPlate(45,-42,95,7,-.22);

    // ============================================================
    // MOUNTAIN LAVA — removed with the mountain ring (Andy: strip the
    // surrounding peaks back). Only Mount Doom keeps lava flows now;
    // its streams push into mountainLava below, so the array stays.
    // ============================================================
    const mountainLavaMat=new THREE.MeshStandardMaterial({color:0xff3005,emissive:0xff1700,emissiveIntensity:24,roughness:.18});
    const mountainLavaHot=new THREE.MeshBasicMaterial({color:0xffbd28,transparent:true,opacity:.96,blending:THREE.AdditiveBlending,depthWrite:false});
    const mountainLava=[];

    // ============================================================
    // TORCH NETWORK — FIRE THROUGHOUT THE CITY
    // ============================================================

    const torchFlames = [];

    function createTorch(x, z, scale=1) {
     const group = new THREE.Group();
     group.position.set(x, 0, z);
     group.scale.setScalar(scale);

     const pole = new THREE.Mesh(
       new THREE.CylinderGeometry(.12,.18,2.8,8),
       MAT.iron
     );
     pole.position.y=1.4;
     pole.castShadow=true;
     group.add(pole);

     const cup = new THREE.Mesh(
       new THREE.CylinderGeometry(.38,.22,.42,8),
       MAT.iron
     );
     cup.position.y=2.72;
     group.add(cup);

     const flame = new THREE.Mesh(
       new THREE.ConeGeometry(.48,1.45,12),
       new THREE.MeshBasicMaterial({
         color:0xff5a12,
         transparent:true,
         opacity:.94
       })
     );
     flame.position.y=3.45;
     group.add(flame);

     const core = new THREE.Mesh(
       new THREE.ConeGeometry(.21,.78,10),
       new THREE.MeshBasicMaterial({
         color:0xffd28a
       })
     );
     core.position.y=3.34;
     group.add(core);

     const light = new THREE.PointLight(0xff7b35,8.5,42,2);
     light.position.y=3.1;
     group.add(light);

     scene.add(group);

     torchFlames.push({
       flame,
       core,
       light,
       phase:Math.random()*Math.PI*2
     });
    }

    // Grand avenues — strong, visible fire.
    for(let i=0;i<32;i++){
     const a=i/32*Math.PI*2;
     const r=30+(i%2)*8;
     createTorch(Math.sin(a)*r,Math.cos(a)*r,.95);
    }

    // Fortress wall — evenly spaced torches.
    for(let i=0;i<48;i++){
     const a=i/48*Math.PI*2;
     const r=81.5;
     createTorch(Math.sin(a)*r,Math.cos(a)*r,.72);
    }

    // Each AI district gets its own fire-lit entrance.
    districts.forEach((d)=>{
     const x=Math.sin(d.angle)*d.r;
     const z=Math.cos(d.angle)*d.r;
     const sx=Math.cos(d.angle)*8;
     const sz=-Math.sin(d.angle)*8;

     createTorch(x+sx,z+sz,.85);
     createTorch(x-sx,z-sz,.85);
    });

    // ============================================================
    // LAVA MOAT / RIVERS — molten perimeter around the city
    // ============================================================
    const lavaMat=new THREE.MeshStandardMaterial({color:0xff3b06,emissive:0xff1700,emissiveIntensity:7.2,roughness:.28,metalness:.03});
    const lavaHot=new THREE.MeshStandardMaterial({color:0xffb52e,emissive:0xff3b00,emissiveIntensity:11,roughness:.2});
    const lavaDark=new THREE.MeshStandardMaterial({color:0x8e1706,emissive:0x5d0b00,emissiveIntensity:3.5,roughness:.4});
    const lavaRings=[];
    const lavaGlow=[];

    // Broad concentric lava moat around the entire fortress.
    for(let i=0;i<4;i++){
     const radius=86+i*8;
     const width=2.6+(i===1?1.4:0);
     const ring=new THREE.Mesh(new THREE.TorusGeometry(radius,width,12,220),i===1?lavaHot:lavaMat);
     ring.rotation.x=Math.PI/2; ring.position.y=.18+i*.055; scene.add(ring); lavaRings.push(ring);
    }

    // Broken dark crust beneath the glowing surface.
    for(let i=0;i<22;i++){
     const a=i/22*Math.PI*2;
     const r=96+Math.random()*18;
     const crust=box(5+Math.random()*7,.16,2.5+Math.random()*3,lavaDark,Math.sin(a)*r,.12,Math.cos(a)*r);
     crust.rotation.y=a+Math.random()*.35;
    }

    // Major lava channels cutting through the districts.
    for(let i=0;i<14;i++){
     const a=i/14*Math.PI*2;
     const r=48+Math.random()*15;
     const len=34+Math.random()*34;
     const river=box(3.2+Math.random()*2.6,.42,len,lavaMat,Math.sin(a)*r,.24,Math.cos(a)*r);
     river.rotation.y=a; lavaRings.push(river);
     const core=box(.7+Math.random()*.7,.18,len*.92,lavaHot,Math.sin(a)*r,.49,Math.cos(a)*r);
     core.rotation.y=a; lavaGlow.push(core);
    }

    // Volcanic lava pools at key intersections.
    for(let i=0;i<9;i++){
     const a=i/9*Math.PI*2+.2;
     const r=52+Math.random()*35;
     const pool=new THREE.Mesh(new THREE.CylinderGeometry(3.5+Math.random()*3.5,4.2+Math.random()*4.5,.42,24),lavaMat);
     pool.position.set(Math.sin(a)*r,.3,Math.cos(a)*r);
     scene.add(pool); lavaRings.push(pool);
    }

    // Small lavafalls spilling from the outer fortress into the moat.
    for(let i=0;i<12;i++){
     const a=i/12*Math.PI*2+.12;
     const r=88; const h=2.5+Math.random()*5;
     const fall=box(1.1+Math.random()*.8,h,.8,lavaHot,Math.sin(a)*r,h/2,Math.cos(a)*r);
     fall.rotation.y=a; lavaRings.push(fall);
    }

    // Outer city perimeter fires.
    for(let i=0;i<34;i++){
     const a=Math.random()*Math.PI*2;
     const r=106+Math.random()*30;
     createTorch(Math.sin(a)*r,Math.cos(a)*r,.55);
    }

    // Dense outer city — black spiked rooftops, not brown boxes.
    for(let i=0;i<48;i++){
     const a=Math.random()*Math.PI*2,r=92+Math.random()*45;
     const h=8+Math.random()*26,w=4+Math.random()*7,d=4+Math.random()*7;
     const b=box(w,h,d,Math.random()>.45?basaltMat:blackRock,Math.sin(a)*r,h/2,Math.cos(a)*r);
     addWindows(b,w,h,d,6,3);
     if(Math.random()>.45){
       const sp=new THREE.Mesh(new THREE.ConeGeometry(Math.min(w,d)*.32,5+Math.random()*4,4),obsidianMat);
       sp.position.set(b.position.x,h+2.5,b.position.z);sp.rotation.y=Math.PI/4;sp.castShadow=true;scene.add(sp);
     } else if(Math.random()>.6)cyl(.1,.8,h*.35,MAT.iron,b.position.x,h+.8,b.position.z,8);
    }

    // Bridges / elevated causeways
    for(let i=0;i<6;i++){
     const a=i/6*Math.PI*2;
     const bridge=box(8,1.4,55,MAT.stone2,Math.sin(a)*52,.9,Math.cos(a)*52);
     bridge.rotation.y=a;
     for(let q=0;q<5;q++){
       const x=Math.sin(a)*(30+q*9),z=Math.cos(a)*(30+q*9);
       box(1.2,2,1.2,MAT.iron,x,1.8,z);
     }
    }

    // ============================================================
    // MORDOR TERRAIN — peaks stripped back (Andy). No mountain ring:
    // just two very low, far, dark ridges on the horizon so the skyline
    // stays clean around the city. Only Mount Doom rises behind it.
    // ============================================================
    const mountainMat=new THREE.MeshStandardMaterial({color:0x18110e,roughness:1,metalness:.02});
    const mountainRock=new THREE.MeshStandardMaterial({color:0x2b1c17,roughness:.95});
    for(let i=0;i<3;i++){
      const a=2.6+i*1.9, r=265+Math.random()*20;
      const ridge=new THREE.Mesh(new THREE.ConeGeometry(55+Math.random()*25,14+Math.random()*8,7),mountainMat);
      ridge.position.set(Math.sin(a)*r,5,Math.cos(a)*r);
      ridge.rotation.y=Math.random()*Math.PI;ridge.castShadow=true;scene.add(ridge);
    }
    // A few jagged broken black spires on the outer plain — ruins, not peaks.
    for(let i=0;i<8;i++){
      const a=i/8*Math.PI*2+.3, r=112+Math.random()*22;
      const h=9+Math.random()*16;
      const x=Math.sin(a)*r,z=Math.cos(a)*r;
      const spire=new THREE.Mesh(new THREE.ConeGeometry(2.2+Math.random()*1.6,h,5),blackRock);
      spire.position.set(x,h/2,z);spire.rotation.set((Math.random()-.5)*.22,Math.random()*Math.PI,(Math.random()-.5)*.22);
      spire.castShadow=true;scene.add(spire);
      const tip=new THREE.Mesh(new THREE.ConeGeometry(.7,4,5),obsidianMat);
      tip.position.set(x,h+1.5,z);tip.rotation.z=(Math.random()-.5)*.3;scene.add(tip);
    }

    // ============================================================
    // MOUNT DOOM — the volcano on the northern horizon
    // ============================================================
    const doomGroup=new THREE.Group();scene.add(doomGroup);
    const doomRock=new THREE.MeshStandardMaterial({color:0x140d0a,roughness:1,metalness:.02});
    const doom=new THREE.Mesh(new THREE.ConeGeometry(58,132,9),doomRock);
    doom.position.set(12,64,-198);doom.rotation.y=.4;doom.castShadow=true;doomGroup.add(doom);
    // Glowing crater — a molten cap straddling the summit point.
    const doomCrater=new THREE.Mesh(new THREE.SphereGeometry(9,24,16),new THREE.MeshStandardMaterial({color:0xff3205,emissive:0xff1600,emissiveIntensity:22,roughness:.22}));
    doomCrater.scale.y=.35;doomCrater.position.set(12,126,-198);doomGroup.add(doomCrater);
    const doomCore=new THREE.Mesh(new THREE.CylinderGeometry(5,5,1.2,20),new THREE.MeshBasicMaterial({color:0xffc22a,transparent:true,opacity:.95,blending:THREE.AdditiveBlending,depthWrite:false}));
    doomCore.position.set(12,128.6,-198);doomGroup.add(doomCore);
    const doomLight=new THREE.PointLight(0xff3a08,90,260,2);doomLight.position.set(12,132,-198);scene.add(doomLight);
    // Lava streams down the volcano's flanks.
    [[-14,-178],[26,-186],[4,-168]].forEach(([sx,sz],k)=>{
     const curve=new THREE.CatmullRomCurve3([
       new THREE.Vector3(12,124,-198),
       new THREE.Vector3(sx*.6+6,86,-198+(sz+198)*.4),
       new THREE.Vector3(sx,48,sz),
       new THREE.Vector3(sx*1.15,6,sz*1.05)
     ]);
     const flow=new THREE.Mesh(new THREE.TubeGeometry(curve,36,2.4,8,false),mountainLavaMat);scene.add(flow);mountainLava.push(flow);
     const hot=new THREE.Mesh(new THREE.TubeGeometry(curve,36,.8,7,false),mountainLavaHot);scene.add(hot);mountainLava.push(hot);
    });
    // Slow smoke column rising from the crater.
    const doomSmoke=[];
    const smokeMat=new THREE.MeshBasicMaterial({color:0x191210,transparent:true,opacity:.26,depthWrite:false});
    for(let i=0;i<9;i++){
     const s=new THREE.Mesh(new THREE.SphereGeometry(6+Math.random()*5,10,8),smokeMat);
     s.position.set(12+(Math.random()-.5)*8,132+i*9,-198+(Math.random()-.5)*8);
     s.userData={baseY:132+i*9,baseX:12+(Math.random()-.5)*8,phase:Math.random()*Math.PI*2,speed:.5+Math.random()*.5};
     scene.add(s);doomSmoke.push(s);
    }
    // Eruption: a lava fountain jetting from the crater, plus bursting embers.
    const doomFountain=new THREE.Mesh(new THREE.ConeGeometry(7,42,12),new THREE.MeshBasicMaterial({color:0xff5a10,transparent:true,opacity:.8,blending:THREE.AdditiveBlending,depthWrite:false}));
    doomFountain.position.set(12,148,-198);scene.add(doomFountain);
    const doomFountainCore=new THREE.Mesh(new THREE.ConeGeometry(3.2,30,10),new THREE.MeshBasicMaterial({color:0xffd02a,transparent:true,opacity:.95,blending:THREE.AdditiveBlending,depthWrite:false}));
    doomFountainCore.position.set(12,142,-198);scene.add(doomFountainCore);
    const doomEruption=[];
    for(let i=0;i<26;i++){
     const e=new THREE.Mesh(new THREE.SphereGeometry(.5+Math.random()*.7,6,6),new THREE.MeshBasicMaterial({color:0xff7a20,transparent:true,opacity:.9,blending:THREE.AdditiveBlending,depthWrite:false}));
     e.position.set(12+(Math.random()-.5)*10,130+Math.random()*8,-198+(Math.random()-.5)*10);
     e.userData={phase:Math.random()*Math.PI*2,speed:.6+Math.random()*1.1,baseY:e.position.y,baseX:e.position.x,baseZ:e.position.z};
     scene.add(e);doomEruption.push(e);
    }

    // Watchtower spires — slim black silhouettes on the outer ring,
    // each crowned with a single ember beacon (emissive only, no light).
    const watchBeaconMat=new THREE.MeshStandardMaterial({color:0xff5a14,emissive:0xff2d05,emissiveIntensity:8,roughness:.3});
    [[.6,124],[2.2,124],[3.8,124],[5.4,124]].forEach(([a,r])=>{
     const x=Math.sin(a)*r,z=Math.cos(a)*r;
     const spire=new THREE.Mesh(new THREE.CylinderGeometry(.9,2.6,36,6),MAT.black);
     spire.position.set(x,18,z);spire.castShadow=true;scene.add(spire);
     const beacon=new THREE.Mesh(new THREE.SphereGeometry(.85,10,8),watchBeaconMat);
     beacon.position.set(x,37.5,z);scene.add(beacon);
    });

    // ============================================================
    // BARAD-DUR — THE DARK TOWER, HEADQUARTERS OF AI TRADING CITY
    // Black spiked towers in the Eye of Sauron style, carved and
    // ornamented at the same density as Oni's avatar work: layered
    // stonework, filigree bands, fine spikes, glowing cracks.
    // ============================================================
    const cathedral=new THREE.Group();scene.add(cathedral);

    // Ornate black stonework: basalt texture, obsidian, iron filigree.
    const cathedralStone=basaltMat;
    const cathedralDark=blackRock;
    const cathedralTrim=ironBand;
    const cathedralGold=new THREE.MeshStandardMaterial({color:0x8b3d18,emissive:0x351005,emissiveIntensity:2.2,roughness:.45});
    const cathedralWindow=new THREE.MeshStandardMaterial({color:0xffc07a,emissive:0xff4d12,emissiveIntensity:10,roughness:.18});
    const cathedralWindowDim=new THREE.MeshStandardMaterial({color:0xff9a4c,emissive:0xd83b08,emissiveIntensity:6,roughness:.25});
    const filigreeMat=new THREE.MeshStandardMaterial({color:0x1c1713,metalness:.85,roughness:.3,emissive:0x1a0802,emissiveIntensity:1.4});
    const carveMat=new THREE.MeshStandardMaterial({color:0x241a14,roughness:.7,metalness:.3});

    function cadd(g,mat,x=0,y=0,z=0){
     const m=new THREE.Mesh(g,mat);m.position.set(x,y,z);m.castShadow=true;m.receiveShadow=true;cathedral.add(m);return m;
    }
    function cwindow(x,y,z,w,h,rot=0,mat=cathedralWindow){
     const m=cadd(new THREE.BoxGeometry(w,h,.22),mat,x,y,z);m.rotation.y=rot;animatedWindows.push(m);m.userData.phase=Math.random()*Math.PI*2;return m;
    }
    function pointedWindow(x,y,z,w,h,rot=0){
     const base=cwindow(x,y,z,w,h*.68,rot,cathedralWindow);
     const top=cadd(new THREE.ConeGeometry(w*.5,h*.34,3),cathedralWindow,x,y+h*.48,z);top.rotation.y=Math.PI/2+rot;return [base,top];
    }
    // Carved filigree band: a thin iron ring studded with tiny spikes,
    // wrapped around a tower tier like a bracelet.
    function filigreeBand(x,y,z,r,seg=8){
     const ring=cadd(new THREE.TorusGeometry(r,.35,8,48),filigreeMat,x,y,z);
     ring.rotation.x=Math.PI/2;ring.rotation.y=0;
     for(let k=0;k<seg;k++){
       const a=k/seg*Math.PI*2;
       const s=cadd(new THREE.ConeGeometry(.5,2.6,4),obsidianMat,x+Math.cos(a)*r,y+1.2,z+Math.sin(a)*r);
       s.rotation.z=-Math.cos(a)*.25;s.rotation.x=Math.sin(a)*.25;
     }
     return ring;
    }
    // Vertical rib: a raised fin running up a tower face.
    function towerRib(x,y,z,h,w=.9,rot=0){
     const rib=cadd(new THREE.BoxGeometry(w,h,.7),carveMat,x,y,z);
     rib.rotation.y=rot;return rib;
    }
    // Glowing lava crack running up a tower face.
    function lavaCrack(x,y,z,h,rot=0){
     const c=cadd(new THREE.BoxGeometry(.42,h,.18),lavaCrackMat,x,y,z);
     c.rotation.y=rot;c.rotation.z=(Math.random()-.5)*.06;return c;
    }
    // Ring of fine spikes crowning a tower.
    function spikeCrown(x,y,z,r,n=10,h=6){
     for(let k=0;k<n;k++){
       const a=k/n*Math.PI*2;
       const s=cadd(new THREE.ConeGeometry(.85,h+Math.random()*2.5,5),obsidianMat,x+Math.cos(a)*r,y+h/2,z+Math.sin(a)*r);
       s.rotation.z=-Math.cos(a)*.18;s.rotation.x=Math.sin(a)*.18;
     }
    }
    function buttress(x,z,rot){
     const g=new THREE.Group();g.position.set(x,0,z);g.rotation.y=rot;
     const b=new THREE.Mesh(new THREE.BoxGeometry(2.8,16,4.2),cathedralStone);b.position.y=8;b.rotation.z=-.12;b.castShadow=true;g.add(b);
     const cap=new THREE.Mesh(new THREE.ConeGeometry(2.1,4.8,4),cathedralTrim);cap.position.y=18.2;cap.rotation.y=Math.PI/4;g.add(cap);
     cathedral.add(g);
    }
    function cathedralTorch(x,z,s=1){createTorch(x,z,s);}

    // ---- BARAD-DUR BASE — stepped black plinth, buttress fins, carved frieze ----
    cadd(new THREE.CylinderGeometry(34,40,6,8),cathedralDark,0,3,0).rotation.y=Math.PI/8;
    cadd(new THREE.CylinderGeometry(30,35,5,8),basaltMat,0,8,0).rotation.y=Math.PI/8;
    cadd(new THREE.TorusGeometry(31,1.1,8,64),filigreeMat,0,10.6,0).rotation.x=Math.PI/2;
    cadd(new THREE.CylinderGeometry(26,30,5,8),cathedralDark,0,13,0).rotation.y=Math.PI/8;
    // Buttress fins splayed around the base, each tipped with a spike.
    for(let k=0;k<8;k++){
     const a=k/8*Math.PI*2+Math.PI/8;
     const fin=cadd(new THREE.BoxGeometry(3.2,20,7),carveMat,Math.cos(a)*28,10,Math.sin(a)*28);
     fin.rotation.y=-a+Math.PI/2;fin.rotation.z=Math.cos(a)*.16;fin.rotation.x=-Math.sin(a)*.16;
     cadd(new THREE.ConeGeometry(1.4,6,4),obsidianMat,Math.cos(a)*28,22,Math.sin(a)*28).rotation.y=Math.PI/4;
    }
    // Carved frieze: a ring of small pointed arches around the plinth.
    for(let k=0;k<16;k++){
     const a=k/16*Math.PI*2;
     const arch=cadd(new THREE.BoxGeometry(2.2,4.5,.5),cathedralWindowDim,Math.cos(a)*30.5,6,Math.sin(a)*30.5);
     arch.rotation.y=-a+Math.PI/2;
     const tip=cadd(new THREE.ConeGeometry(1.1,2.2,3),cathedralWindow,Math.cos(a)*30.5,9.2,Math.sin(a)*30.5);
     tip.rotation.y=-a;
    }

    // ---- THE DARK TOWER — five tapering tiers, ribs, filigree, lava cracks ----
    const tiers=[
     {rt:15.5,rb:19,h:22,y:25},
     {rt:12.5,rb:15.5,h:22,y:47},
     {rt:9.5,rb:12.5,h:22,y:69},
     {rt:7,rb:9.5,h:20,y:90},
     {rt:5,rb:7,h:18,y:109},
    ];
    tiers.forEach((t,i)=>{
     cadd(new THREE.CylinderGeometry(t.rt,t.rb,t.h,8),basaltMat,0,t.y,0).rotation.y=Math.PI/8;
     filigreeBand(0,t.y+t.h/2,0,t.rb+.4,8);
     // Vertical ribs around the shaft.
     for(let k=0;k<8;k++){
       const a=k/8*Math.PI*2+Math.PI/8;
       towerRib(Math.cos(a)*(t.rt+t.rb)/2*.92,t.y,Math.sin(a)*(t.rt+t.rb)/2*.92,t.h*.96,.8,-a+Math.PI/2);
     }
     // Glowing lava cracks on two faces per tier.
     lavaCrack(Math.sin(.5)*(t.rt+t.rb)/2*.95,t.y,Math.cos(.5)*(t.rt+t.rb)/2*.95,t.h*.8,0);
     lavaCrack(-Math.sin(2.4)*(t.rt+t.rb)/2*.95,t.y,-Math.cos(2.4)*(t.rt+t.rb)/2*.95,t.h*.7,0);
     // Slit windows spiralling up the shaft.
     for(let r=0;r<3;r++){
       const a=.6+i*.9+r*2.1;
       cwindow(Math.sin(a)*t.rt*.98,t.y-6+r*6,Math.cos(a)*t.rt*.98,1.1,4.5,-a+Math.PI,cathedralWindowDim);
     }
    });
    // Crown platform + ring of great spikes.
    cadd(new THREE.CylinderGeometry(6.5,5.5,4,8),ironBand,0,120,0).rotation.y=Math.PI/8;
    spikeCrown(0,122,0,5.6,12,9);
    cadd(new THREE.ConeGeometry(2.2,10,6),obsidianMat,0,127,0);

    // ---- TWIN TRADING TOWERS — Nasdaq (left) and Gold (right), black spiked spires ----
    const towerXs=[-20,20];
    towerXs.forEach((x,idx)=>{
     // Stepped base + tapering shaft.
     cadd(new THREE.CylinderGeometry(8.5,10,5,8),cathedralDark,x,2.5,0).rotation.y=Math.PI/8;
     cadd(new THREE.CylinderGeometry(6.2,8.2,26,8),basaltMat,x,18,0).rotation.y=Math.PI/8;
     cadd(new THREE.CylinderGeometry(4.8,6.2,22,8),basaltMat,x,42,0).rotation.y=Math.PI/8;
     filigreeBand(x,31,0,8.4,8);
     filigreeBand(x,53,0,6.4,8);
     // Ribs + lava cracks.
     for(let k=0;k<6;k++){
       const a=k/6*Math.PI*2+Math.PI/6;
       towerRib(x+Math.cos(a)*7.4,18,Math.sin(a)*7.4,26*.9,.7,-a+Math.PI/2);
     }
     lavaCrack(x+3.2,30,6.4,20,0);
     lavaCrack(x-3.2,44,-5.6,16,Math.PI);
     // Warm slit windows up the shaft, front face, hugging the taper.
     [[10,8.0],[17,7.6],[24,7.2],[31,6.8],[38,6.4],[45,6.0]].forEach(([y,z])=>pointedWindow(x,y,z,2.6,5,0));
     // Bell openings near the crown.
     for(let side=-1;side<=1;side+=2){
       pointedWindow(x+side*5.6,48,0,3.2,8,Math.PI/2);
     }
     // Spiked crown.
     cadd(new THREE.CylinderGeometry(5.6,4.9,3.5,8),ironBand,x,54.5,0).rotation.y=Math.PI/8;
     spikeCrown(x,56,0,4.9,8,8);
     cadd(new THREE.ConeGeometry(2.4,11,6),obsidianMat,x,62,0);
    });

    // Smaller spiked pinnacles flanking the Dark Tower.
    for(const x of [-28,28,-12,12]){
     cadd(new THREE.CylinderGeometry(2.6,3.6,16,6),basaltMat,x,8,0);
     spikeCrown(x,16,0,3,5,5);
     cadd(new THREE.ConeGeometry(1.2,6,5),obsidianMat,x,21,0);
    }

    // ---- THE GREAT GATE — black doors with lava-lit seams, pointed arch ----
    cadd(new THREE.BoxGeometry(14,20,2),cathedralDark,0,10,33.5);
    cadd(new THREE.BoxGeometry(5.2,15,.5),lavaCrackMat,-2.9,8,34.6);
    cadd(new THREE.BoxGeometry(5.2,15,.5),lavaCrackMat,2.9,8,34.6);
    cadd(new THREE.BoxGeometry(.5,15,.6),cathedralWindow,-0,8,34.7);
    // Pointed arch over the gate, ringed with filigree studs.
    const gateArch=cadd(new THREE.TorusGeometry(7.2,1.1,10,32,Math.PI),filigreeMat,0,19,34.2);
    gateArch.rotation.z=Math.PI;
    for(let k=0;k<7;k++){
     const a=Math.PI*(k/6);
     cadd(new THREE.ConeGeometry(.7,2.8,4),obsidianMat,Math.cos(a)*7.2,19+Math.sin(a)*7.2,34.4).rotation.z=-Math.cos(a)*.3;
    }
    // Eye sigil above the gate: a small flaming eye in an iron ring.
    const sigil=new THREE.Group();sigil.position.set(0,30,17.6);cathedral.add(sigil);
    const sigilRing=new THREE.Mesh(new THREE.TorusGeometry(3.4,.5,10,40),eyeGlowMat);sigil.add(sigilRing);
    const sigilEye=new THREE.Mesh(new THREE.SphereGeometry(1.7,20,12),eyeGlowMat);sigilEye.scale.set(1,.45,.4);sigil.add(sigilEye);
    const sigilPupil=new THREE.Mesh(new THREE.SphereGeometry(.5,12,8),new THREE.MeshBasicMaterial({color:0xffe0a0}));sigilPupil.scale.set(.35,1,.3);sigilPupil.position.z=1.1;sigil.add(sigilPupil);
    // Ornate facade panels: carved diamond inlay flanking the gate.
    for(const sx of [-1,1]){
     for(let r=0;r<3;r++){
       const dia=cadd(new THREE.BoxGeometry(2.4,2.4,.4),carveMat,sx*11,8+r*6,33.8);
       dia.rotation.z=Math.PI/4;
       const gem=cadd(new THREE.BoxGeometry(.9,.9,.5),cathedralWindowDim,sx*11,8+r*6,34.1);
       gem.rotation.z=Math.PI/4;
     }
    }
    // Tall pointed windows up the Dark Tower's front, hugging the taper.
    const towerFrontZ=[[22,17.5],[32,16],[42,14.5],[52,13],[62,11.5],[72,10],[82,8.8],[92,7.6],[102,6.6]];
    towerFrontZ.forEach(([y,z])=>{
     pointedWindow(-4.5,y,z,3.2,6,0);
     pointedWindow(4.5,y,z,3.2,6,0);
    });

    // Dark Tower firelight: torches along the gate approach, entrance glow and a warm halo.
    for(const x of [-14,-7,7,14]){cathedralTorch(x,40,.9);cathedralTorch(x,-33,.9);}
    cathedralTorch(-10,41,1.05);cathedralTorch(10,41,1.05);
    cathedralTorch(-6,40,1.1);cathedralTorch(6,40,1.1);
    const cathedralLight=new THREE.PointLight(0xff6a22,105,150,2);cathedralLight.position.set(0,20,20);scene.add(cathedralLight);
    const cathedralRoofLight=new THREE.PointLight(0xff8b3d,80,130,2);cathedralRoofLight.position.set(0,58,0);scene.add(cathedralRoofLight);

    // Gothic war banners on the tower face above the gate — dark red, gently swaying.
    const bannerMat=new THREE.MeshStandardMaterial({color:0x4a0f08,emissive:0x200402,emissiveIntensity:1.2,roughness:.9});
    const bannerTrimMat=new THREE.MeshStandardMaterial({color:0x8b5a22,emissive:0x2a1204,emissiveIntensity:1.5,roughness:.6});
    const warBanners=[];
    [-9,0,9].forEach((x,i)=>{
     const ban=new THREE.Mesh(new THREE.BoxGeometry(2.4,10,.18),bannerMat);
     ban.position.set(x,20,17.8);ban.geometry.translate(0,-5,0);ban.position.y=25;
     ban.userData.phase=i*2.1;cathedral.add(ban);warBanners.push(ban);
     const trim=new THREE.Mesh(new THREE.BoxGeometry(2.6,.5,.2),bannerTrimMat);
     trim.position.set(x,25.1,17.9);cathedral.add(trim);
    });

    // Central forge — a molten pool in the plaza before the Cathedral,
    // with glowing cracks radiating across the flagstones.
    const forgePool=new THREE.Mesh(new THREE.CylinderGeometry(6,7,1.6,28),surfaceLavaMat);
    forgePool.position.set(0,1.1,48);scene.add(forgePool);surfaceLava.push(forgePool);
    const forgeCore=new THREE.Mesh(new THREE.CylinderGeometry(3.4,3.4,.4,24),surfaceLavaHot);
    forgeCore.position.set(0,2.05,48);scene.add(forgeCore);surfaceLava.push(forgeCore);
    const forgeFlame=new THREE.Mesh(new THREE.ConeGeometry(2.6,9,10),new THREE.MeshBasicMaterial({color:0xff5a10,transparent:true,opacity:.85,blending:THREE.AdditiveBlending,depthWrite:false}));
    forgeFlame.position.set(0,6.5,48);scene.add(forgeFlame);
    const forgeLight=new THREE.PointLight(0xff5a14,36,90,2);forgeLight.position.set(0,6,48);scene.add(forgeLight);
    for(let i=0;i<10;i++){
     const a=i/10*Math.PI*2+.3;
     const crack=box(.55,.14,13+Math.random()*7,lavaHot,Math.sin(a)*13,.12,48+Math.cos(a)*13);
     crack.rotation.y=a;
    }

    // THE EYE OF SAURON — seated on the Dark Tower's crown, watching the city.
    // A great flaming eye, rebuilt to read like the film Eye: a dark veined
    // sclera, a fiery radial-fibre iris, a black vertical slit pupil, a
    // molten rim and flame tongues licking around it. The face is turned
    // toward the default Eye-view camera (orbit theta 0.35) so it meets
    // the viewer head-on; fibres are drawn bold so they still read from
    // the fully zoomed-out load view (radius 300) and on phones.
    function eyeFaceTexture(){
     const c=document.createElement("canvas");c.width=c.height=512;
     const g=c.getContext("2d");const cx=256,cy=256;
     // Sclera — dark smoky red, brightest near the iris.
     const sg=g.createRadialGradient(cx,cy,10,cx,cy,256);
     sg.addColorStop(0,"#571207");sg.addColorStop(.5,"#2c0803");sg.addColorStop(.85,"#140302");sg.addColorStop(1,"#0a0100");
     g.fillStyle=sg;g.beginPath();g.arc(cx,cy,256,0,Math.PI*2);g.fill();
     // Sclera veins — faint dark-red strokes radiating from behind the iris.
     let seed=7;const rnd=()=>{seed=(seed*16807)%2147483647;return seed/2147483647;};
     g.lineCap="round";
     for(let i=0;i<46;i++){
      const a=rnd()*Math.PI*2,r0=150+rnd()*30,r1=225+rnd()*30;
      g.strokeStyle="rgba(120,20,5,"+(0.12+rnd()*0.22)+")";g.lineWidth=1+rnd()*2.2;
      g.beginPath();g.moveTo(cx+Math.cos(a)*r0,cy+Math.sin(a)*r0);
      g.quadraticCurveTo(cx+Math.cos(a+.06)*(r0+28),cy+Math.sin(a+.06)*(r0+28),cx+Math.cos(a)*r1,cy+Math.sin(a)*r1);g.stroke();
     }
     // Iris — fiery gradient, hottest at the pupil, deep red at the edge.
     const irisR=168;
     const ig=g.createRadialGradient(cx,cy,8,cx,cy,irisR);
     ig.addColorStop(0,"#ffe98a");ig.addColorStop(.28,"#ffb62e");ig.addColorStop(.62,"#ff5a0a");ig.addColorStop(.88,"#c81e02");ig.addColorStop(1,"#6e0a00");
     g.fillStyle=ig;g.beginPath();g.arc(cx,cy,irisR,0,Math.PI*2);g.fill();
     // Iris radial fibres — bold alternating hot/dark strokes so they read at distance.
     for(let i=0;i<170;i++){
      const a=rnd()*Math.PI*2,r0=26+rnd()*22,r1=irisR-4-rnd()*14;
      const hot=rnd()>.42;
      g.strokeStyle=hot?"rgba(255,"+(190+Math.floor(rnd()*60))+","+(40+Math.floor(rnd()*60))+","+(0.35+rnd()*0.5)+")":"rgba(90,8,0,"+(0.3+rnd()*0.45)+")";
      g.lineWidth=hot?2+rnd()*2.4:1.4+rnd()*2;
      g.beginPath();g.moveTo(cx+Math.cos(a)*r0,cy+Math.sin(a)*r0);
      g.lineTo(cx+Math.cos(a+(rnd()-.5)*.05)*r1,cy+Math.sin(a+(rnd()-.5)*.05)*r1);g.stroke();
     }
     // Limbal ring — dark rim where iris meets sclera.
     g.strokeStyle="rgba(38,3,0,0.95)";g.lineWidth=14;
     g.beginPath();g.arc(cx,cy,irisR-7,0,Math.PI*2);g.stroke();
     g.strokeStyle="rgba(255,120,20,0.5)";g.lineWidth=3;
     g.beginPath();g.arc(cx,cy,irisR-16,0,Math.PI*2);g.stroke();
     // Pupil — black vertical slit, pointed top and bottom (drawn in the
     // texture; a 3D slit mesh sits on top of it for depth).
     g.fillStyle="#000000";
     g.beginPath();g.moveTo(cx,cy-128);
     g.quadraticCurveTo(cx+20,cy-40,cx+17,cy);
     g.quadraticCurveTo(cx+20,cy+40,cx,cy+128);
     g.quadraticCurveTo(cx-20,cy+40,cx-17,cy);
     g.quadraticCurveTo(cx-20,cy-40,cx,cy-128);g.fill();
     // Upper / lower lid shadow — the eye opening, not a flat disc.
     const lid=g.createLinearGradient(0,0,0,512);
     lid.addColorStop(0,"rgba(5,0,0,0.85)");lid.addColorStop(.22,"rgba(5,0,0,0)");
     lid.addColorStop(.78,"rgba(5,0,0,0)");lid.addColorStop(1,"rgba(5,0,0,0.85)");
     g.fillStyle=lid;g.beginPath();g.arc(cx,cy,256,0,Math.PI*2);g.fill();
     // Hot rim where the face meets the iron ring.
     g.strokeStyle="rgba(255,90,15,0.85)";g.lineWidth=5;
     g.beginPath();g.arc(cx,cy,250,0,Math.PI*2);g.stroke();
     const tex=new THREE.CanvasTexture(c);tex.colorSpace=THREE.SRGBColorSpace;return tex;
    }
    const eyeGroup=new THREE.Group();eyeGroup.position.set(0,141,0);
    // Face the default Eye-view camera (orbit theta 0.35) head-on.
    eyeGroup.rotation.y=.35;scene.add(eyeGroup);
    const eyeRing=new THREE.Mesh(new THREE.TorusGeometry(13,1.8,18,80),new THREE.MeshStandardMaterial({color:0xff5618,emissive:0xff2f05,emissiveIntensity:9}));eyeGroup.add(eyeRing);
    const eyeInnerRing=new THREE.Mesh(new THREE.TorusGeometry(9.5,1.1,14,64),new THREE.MeshStandardMaterial({color:0x2a0601,emissive:0xff3a08,emissiveIntensity:7}));eyeGroup.add(eyeInnerRing);
    const eyeCore=new THREE.Mesh(new THREE.SphereGeometry(6.8,36,18),new THREE.MeshStandardMaterial({color:0x1a0401,emissive:0xff3507,emissiveIntensity:9}));eyeCore.scale.set(1,.62,.32);eyeGroup.add(eyeCore);
    // The face itself — sclera, fibre iris and slit pupil painted on one
    // canvas, unlit so the fire reads even from 300 units away.
    const eyeFace=new THREE.Mesh(new THREE.CircleGeometry(10.5,48),new THREE.MeshBasicMaterial({map:eyeFaceTexture(),transparent:true,toneMapped:false}));
    eyeFace.position.z=2.8;eyeGroup.add(eyeFace);
    // Black vertical slit pupil, raised off the face for depth, with a
    // thin molten edge glowing around it.
    const slitShape=new THREE.Shape();
    slitShape.moveTo(0,-5.1);slitShape.quadraticCurveTo(1.15,-1.6,0.95,0);
    slitShape.quadraticCurveTo(1.15,1.6,0,5.1);slitShape.quadraticCurveTo(-1.15,1.6,-0.95,0);
    slitShape.quadraticCurveTo(-1.15,-1.6,0,-5.1);
    const pupilEdge=new THREE.Mesh(new THREE.ShapeGeometry(slitShape,24),new THREE.MeshBasicMaterial({color:0xff7a10,toneMapped:false}));
    pupilEdge.scale.set(1.45,1.06,1);pupilEdge.position.z=3.2;eyeGroup.add(pupilEdge);
    const eyePupil=new THREE.Mesh(new THREE.ShapeGeometry(slitShape,24),new THREE.MeshBasicMaterial({color:0x000000}));
    eyePupil.position.z=3.6;eyeGroup.add(eyePupil);
    // Flame tongues licking around the rim — no halo, the Eye is ringed
    // by fire instead: 28 tongues, taller and varied, each flickering
    // at its own speed and amplitude.
    const eyeFlames=[];
    const fireCols=[0xff6a10,0xffa02a,0xff3a05];
    for(let i=0;i<28;i++){
     const a=i/28*Math.PI*2+.26;
     const h=6.2+Math.random()*3.6;
     const flame=new THREE.Mesh(new THREE.ConeGeometry(1.7,h,8),new THREE.MeshBasicMaterial({color:fireCols[i%3],transparent:true,opacity:.85,blending:THREE.AdditiveBlending,depthWrite:false}));
     const rr=14.2+Math.random()*.9;
     flame.position.set(Math.sin(a)*rr,Math.cos(a)*rr,0.4);flame.rotation.z=-a;
     flame.userData.phase=i*.9;flame.userData.speed=7+Math.random()*6;flame.userData.amp=.16+Math.random()*.22;eyeGroup.add(flame);eyeFlames.push(flame);
    }
    const eyeLight=new THREE.PointLight(0xff3a0a,70,230,2);eyeLight.position.set(0,141,10);scene.add(eyeLight);

    // Eye beams fall around the Dark Tower like searchlights.
    for(let i=0;i<9;i++){
     const beam=new THREE.Mesh(new THREE.CylinderGeometry(.06,.9,140,12,1,true),new THREE.MeshBasicMaterial({color:0xe9430d,transparent:true,opacity:.052,side:THREE.DoubleSide,depthWrite:false}));
     beam.position.set(0,71,0);beam.rotation.z=(i-4)*.075;beam.rotation.x=(i%2?.08:-.08);scene.add(beam);
    }

    // Lava rivers — long arteries flowing between the districts.
    for(let i=0;i<8;i++){
     const a=i/8*Math.PI*2+.18;
     const stream=box(4.5+Math.random()*2.5,.5,118+Math.random()*28,MAT.lava2,Math.sin(a)*38,.26,Math.cos(a)*38);
     stream.rotation.y=a; lavaRings.push(stream);
     const hot=box(1.0+Math.random()*.6,.2,106+Math.random()*22,lavaHot,Math.sin(a)*38,.56,Math.cos(a)*38);
     hot.rotation.y=a; lavaGlow.push(hot);
    }

    // Extra visual fire — illumination only, no gameplay or trading logic.
    for(let i=0;i<26;i++){
     const a=Math.random()*Math.PI*2;
     const r=32+Math.random()*58;
     createTorch(Math.sin(a)*r,Math.cos(a)*r,.45+Math.random()*.28);
    }

    // Floating volcanic embers.
    const emberGroup=new THREE.Group(); scene.add(emberGroup);
    const emberMat=new THREE.MeshBasicMaterial({color:0xff7a24,transparent:true,opacity:.85});
    const embers=[];
    for(let i=0;i<140;i++){
     const e=new THREE.Mesh(new THREE.SphereGeometry(.06+Math.random()*.09,5,5),emberMat);
     e.position.set((Math.random()-.5)*190,1+Math.random()*65,(Math.random()-.5)*190);
     e.userData={phase:Math.random()*Math.PI*2,speed:.25+Math.random()*.7,baseY:e.position.y};
     emberGroup.add(e); embers.push(e);
    }

    // ============================================================
    // ORC AGENTS — LIVING WORKERS OF THE CITY
    // ============================================================
    const orcSkin=new THREE.MeshStandardMaterial({color:0x3f4a32,roughness:.9});
    const orcDark=new THREE.MeshStandardMaterial({color:0x17120f,roughness:.95});
    const orcLeather=new THREE.MeshStandardMaterial({color:0x4a2b1c,roughness:.95});
    const orcMetal=new THREE.MeshStandardMaterial({color:0x24211e,metalness:.75,roughness:.42});
    const orcEye=new THREE.MeshStandardMaterial({color:0xff8b35,emissive:0xff3a08,emissiveIntensity:8});

    function createOrcAgent(index){
      const g=new THREE.Group();
      const body=new THREE.Mesh(new THREE.CylinderGeometry(.9,1.15,2.7,8),orcLeather);body.position.y=3.2;g.add(body);
      const head=new THREE.Mesh(new THREE.SphereGeometry(1.05,10,8),orcSkin);head.position.y=5.15;g.add(head);
      head.scale.set(1.05,.9,.92);
      const earL=new THREE.Mesh(new THREE.ConeGeometry(.35,.9,5),orcSkin);earL.position.set(-1.05,5.25,0);earL.rotation.z=-Math.PI/2.4;g.add(earL);
      const earR=earL.clone();earR.position.x=1.05;earR.rotation.z=Math.PI/2.4;g.add(earR);
      const eyeL=new THREE.Mesh(new THREE.SphereGeometry(.11,6,6),orcEye);eyeL.position.set(-.36,5.25,.93);g.add(eyeL);
      const eyeR=eyeL.clone();eyeR.position.x=.36;g.add(eyeR);
      const tuskL=new THREE.Mesh(new THREE.ConeGeometry(.11,.55,6),orcMetal);tuskL.position.set(-.3,4.55,.9);tuskL.rotation.x=Math.PI;g.add(tuskL);
      const tuskR=tuskL.clone();tuskR.position.x=.3;g.add(tuskR);
      const helmet=new THREE.Mesh(new THREE.ConeGeometry(1.18,.75,8),orcMetal);helmet.position.y=5.85;g.add(helmet);
      const armL=new THREE.Mesh(new THREE.CylinderGeometry(.23,.3,2.2,7),orcSkin);armL.position.set(-1.15,3.25,0);armL.rotation.z=-.28;g.add(armL);
      const armR=armL.clone();armR.position.x=1.15;armR.rotation.z=.28;g.add(armR);
      const legL=new THREE.Mesh(new THREE.CylinderGeometry(.28,.34,1.8,7),orcDark);legL.position.set(-.48,1.0,0);g.add(legL);
      const legR=legL.clone();legR.position.x=.48;g.add(legR);
      const banner=new THREE.Mesh(new THREE.BoxGeometry(.08,1.8,.9),orcLeather);banner.position.set(0,4.15,-1.0);g.add(banner);
      g.scale.setScalar(.75+Math.random()*.22);
      const lane=(index%12)*Math.PI/6;
      g.userData={radius:22+(index%6)*9,angle:lane+Math.random()*.22,speed:.00045+Math.random()*.00038,height:.1,phase:Math.random()*Math.PI*2,turn:Math.random()>.5?1:-1};
      scene.add(g);orcAgents.push(g);
    }
    for(let i=0;i<22;i++)createOrcAgent(i);


    // Agent orbs
    for(let i=0;i<16;i++){
     const orb=new THREE.Mesh(new THREE.SphereGeometry(.62+Math.random()*.4,16,12),new THREE.MeshStandardMaterial({color:0xff8a3d,emissive:0xff3c08,emissiveIntensity:5}));
     orb.userData={radius:32+Math.random()*62,angle:Math.random()*Math.PI*2,speed:.00025+Math.random()*.00055,height:3+Math.random()*13,phase:Math.random()*Math.PI*2};
     scene.add(orb);agentOrbs.push(orb);
    }

    // Ash
    const particleCount=1100,pos=new Float32Array(particleCount*3);
    for(let i=0;i<particleCount;i++){
     const a=Math.random()*Math.PI*2,r=12+Math.random()*190;
     pos[i*3]=Math.sin(a)*r;pos[i*3+1]=Math.random()*120;pos[i*3+2]=Math.cos(a)*r;
    }
    const ashBaseX=pos.slice(0); // ash sway is deterministic around its start x
    const pg=new THREE.BufferGeometry();pg.setAttribute("position",new THREE.BufferAttribute(pos,3));
    const ashPoints=new THREE.Points(pg,new THREE.PointsMaterial({color:0xa56f51,size:.42,transparent:true,opacity:.52,depthWrite:false}));
    scene.add(ashPoints);

    // HUD
    function setText(id,v){const e=document.getElementById(id);if(e)e.textContent=v??"—";}
    function fmtPrice(v){return (typeof v === "number" && isFinite(v)) ? v.toLocaleString(undefined,{minimumFractionDigits:1,maximumFractionDigits:1}) : "—";}
    function fmtMoney(v,currency){if(v===null||v===undefined||v==="")return "—";const n=Number(v);if(!Number.isFinite(n))return String(v);const sign=n>0?"+":n<0?"−":"";return `${sign}${Math.abs(n).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2})} ${currency||""}`.trim();}
    function stateClass(el,good,bad){if(!el)return;el.classList.remove("live-good","live-bad","live-neutral");el.classList.add(good?"live-good":bad?"live-bad":"live-neutral");}
    function applyLiveTick(tick){
      if(!tick || typeof tick !== "object")return;
      const live=DATA.live_market||{};
      if(typeof tick.bid === "number")live.bid=tick.bid;
      if(typeof tick.ask === "number")live.ask=tick.ask;
      if(typeof tick.spread === "number")live.spread=tick.spread;
      live.connected=!!tick.connected;
      live.updated_utc=tick.updated_utc||live.updated_utc;
      setText("livePrice",fmtPrice(live.bid));
      setText("liveSpread",`BID ${fmtPrice(live.bid)} · ASK ${fmtPrice(live.ask)} · SPREAD ${fmtPrice(live.spread)}`);
      const pnl=live.account_pnl;
      const pnlEl=document.getElementById("livePnl");
      setText("livePnl",fmtMoney(pnl,live.account_currency));
      setText("livePnlSub",`BAL ${fmtMoney(live.account_balance,live.account_currency)} · EQ ${fmtMoney(live.account_equity,live.account_currency)} · POS ${live.account_positions??0}`);
      if(pnlEl){pnlEl.classList.remove("live-good","live-bad","live-neutral");pnlEl.classList.add(Number(pnl)>0?"live-good":Number(pnl)<0?"live-bad":"live-neutral");}
      if(tick.updated_utc) setText("liveTime",formatBrisbaneTime(tick.updated_utc));
      const conn=document.getElementById("liveConnection");
      if(conn){
        conn.textContent=live.market_closed?"● MARKET CLOSED":(live.connected?"● MT5 LIVE":"● MT5 OFFLINE");
        stateClass(conn,!!live.connected && !live.market_closed,!live.market_closed || !live.connected);
      }
    }

    function formatBrisbaneTime(iso){
      try{
        return new Intl.DateTimeFormat("en-AU",{timeZone:"Australia/Brisbane",hour:"2-digit",minute:"2-digit",second:"2-digit",hour12:false}).format(new Date(iso));
      }catch(_){return "—";}
    }

    function marketSession(iso){
      try{
        const d=new Date(iso); const h=d.getUTCHours()+d.getUTCMinutes()/60;
        if(h>=22 || h<7) return "ASIA / SYDNEY";
        if(h>=7 && h<12) return "LONDON";
        if(h>=12 && h<22) return "NEW YORK";
        return "—";
      }catch(_){return "—";}
    }

    async function pollLiveTick(){
      try{
        const response=await fetch(`${LIVE_TICK_URL}?t=${Date.now()}`,{cache:"no-store"});
        if(!response.ok)throw new Error(`HTTP ${response.status}`);
        const tick=await response.json();
        applyLiveTick(tick);
      }catch(_){
        const conn=document.getElementById("liveConnection");
        if(conn){conn.textContent="● TICK BRIDGE OFFLINE";stateClass(conn,false,true);}
      }
    }

    function updateWarCouncilGate(){
      const gate=DATA.trend_gate||{};
      const values=[gate.trend_4h,gate.trend_1h,gate.trend_15m];
      const state=document.getElementById("warGateState");
      const reason=document.getElementById("warGateReason");
      const direction=gate.direction||null;
      const allKnown=values.every(v=>v==="BULLISH"||v==="BEARISH");
      ["4H","1H","15M"].forEach((tf,i)=>{
        const el=document.getElementById(`warGate${tf}`);
        if(!el)return;
        const v=values[i]||"—";
        el.textContent=v;
        el.classList.remove("tf-bull","tf-bear");
        if(v==="BULLISH")el.classList.add("tf-bull");
        if(v==="BEARISH")el.classList.add("tf-bear");
      });
      if(!state)return;
      state.classList.remove("gate-pass","gate-block","gate-neutral");
      if(allKnown && gate.aligned){
        state.textContent=`TRADE READY · ${direction||"—"}`;
        state.classList.add("gate-pass");
        if(reason)reason.textContent="4H + 1H + 15M aligned. War Council may assess the setup.";
      }else if(allKnown){
        state.textContent="BLOCKED";
        state.classList.add("gate-block");
        if(reason)reason.textContent=gate.reason||"Timeframes disagree. No trade permission.";
      }else{
        state.textContent="ANALYSING";
        state.classList.add("gate-neutral");
        if(reason)reason.textContent=gate.reason||"Waiting for valid 4H / 1H / 15M trend data.";
      }
    }

    function populateLiveBanner(){
      const live=DATA.live_market||{};
      const gate=DATA.trend_gate||{};
      const reaction=DATA.reaction_structure||{};
      const la=DATA.look_ahead||{};
      const top=la.top_scenario||{};
      const fd=DATA.final_decision||{};
      const status=DATA.frontend_trade_state||"WAIT";
      const nowIso=live.updated_utc||null;

      setText("livePrice",fmtPrice(live.bid));
      setText("liveSpread",`BID ${fmtPrice(live.bid)} · ASK ${fmtPrice(live.ask)} · SPREAD ${fmtPrice(live.spread)}`);
      setText("liveTime",live.brisbane_time|| (nowIso?formatBrisbaneTime(nowIso):"—"));
      setText("liveSession",nowIso?marketSession(nowIso):"MARKET SESSION");

      setText("live4H",gate.trend_4h||DATA.four_hour_bias||"—");
      setText("live1H",gate.trend_1h||DATA.one_hour_bias||"—");
      setText("live15M",gate.trend_15m||DATA.fifteen_minute_bias||"—");
      setText("liveAlignment",gate.aligned?`PASS · ${gate.direction||"—"}`:"BLOCKED");
      setText("liveAlignmentSub",gate.reason||"HARD GATE");
      setText("liveReaction",`${(reaction.M30||{}).bias||"—"} / ${(reaction.M15||{}).bias||"—"}`);

      setText("liveScenarios",`${la.scenario_count||0} FUTURE`);
      if(top.direction){
        const rr=top.projected_rr??top.risk_reward??"—";
        const entry=top.entry_price??top.entry??"—";
        const sl=top.stop_loss??top.sl??"—";
        const tp=top.take_profit??top.tp??"—";
        setText("liveScenarioTop",`${top.direction} · ${top.timeframe||"LEVEL"} · ENTRY ${fmtPrice(entry)} · SL ${fmtPrice(sl)} · TP ${fmtPrice(tp)} · RR ${rr}`);
      }else{
        setText("liveScenarioTop","NO QUALIFIED SCENARIO");
      }

      setText("liveFinal",status);
      setText("liveFinalSub",fd.reason||"DETERMINISTIC DECISION");

      // Left command rail mirrors the key command-deck state without covering the city.
      setText("railPrice",fmtPrice(live.bid));
      setText("railSpread",`BID ${fmtPrice(live.bid)} · ASK ${fmtPrice(live.ask)} · SPREAD ${fmtPrice(live.spread)}`);
      setText("railPnl",fmtMoney(live.account_pnl,live.account_currency));
      setText("railPnlSub",`FLOATING PNL · EQ ${fmtMoney(live.account_equity,live.account_currency)}`);
      const railPnl=document.getElementById("railPnl");
      if(railPnl){railPnl.classList.remove("rail-good","rail-bad","rail-neutral");railPnl.classList.add(Number(live.account_pnl)>0?"rail-good":Number(live.account_pnl)<0?"rail-bad":"rail-neutral");}
      setText("railTrends",`4H ${gate.trend_4h||"—"} · 1H ${gate.trend_1h||"—"} · 15M ${gate.trend_15m||"—"}`);
      setText("railAlignment",gate.aligned?`ALIGNMENT PASS · ${gate.direction||"—"}`:(gate.reason||"ALIGNMENT BLOCKED"));
      setText("railReaction",`M30 ${(reaction.M30||{}).bias||"—"} · M15 ${(reaction.M15||{}).bias||"—"}`);
      setText("railScenario",`${la.scenario_count||0} FUTURE SCENARIOS`);
      setText("railScenarioDetail",top.direction?`${top.direction} · ENTRY ${fmtPrice(top.entry_price??top.entry)} · RR ${top.projected_rr??top.risk_reward??"—"}`:"NO QUALIFIED SCENARIO");
      setText("railFinal",status);
      setText("railFinalSub",fd.reason||"DETERMINISTIC DECISION");

      const conn=document.getElementById("liveConnection");
      if(conn){
        conn.textContent=live.market_closed?"● MARKET CLOSED":(live.connected?"● MT5 LIVE":"● MT5 OFFLINE");
        stateClass(conn,!!live.connected && !live.market_closed,!live.market_closed || !live.connected);
      }

      stateClass(document.getElementById("live4H"),gate.trend_4h==="BULLISH",gate.trend_4h==="BEARISH");
      stateClass(document.getElementById("live1H"),gate.trend_1h==="BULLISH",gate.trend_1h==="BEARISH");
      stateClass(document.getElementById("live15M"),gate.trend_15m==="BULLISH",gate.trend_15m==="BEARISH");
      stateClass(document.getElementById("liveAlignment"),!!gate.aligned,!gate.aligned);
      stateClass(document.getElementById("liveFinal"),status.includes("APPROVED")||status.includes("TRADE READY"),status.includes("BLOCKED")||status.includes("NO_TRADE")||status.includes("NO TRADE"));
      document.getElementById("liveAlignment")?.classList.toggle("live-pulse",!!gate.aligned);
      document.getElementById("liveFinal")?.classList.toggle("live-pulse",status.includes("APPROVED")||status.includes("TRADE READY"));
    }
    populateLiveBanner();

    function populateHistoricalPattern(){
      const hp=DATA.historical_pattern||{};
      setText("historicalStatus",hp.status||"STUDY ONLY");
      setText("historicalCurrent",hp.current_development||"—");
      setText("historicalCheckpoint",hp.checkpoint||"—");
      const list=document.getElementById("historicalContinuations");
      if(list){
        const rows=hp.continuations||[];
        list.innerHTML=rows.length ? rows.slice(0,3).map(x=>{
          const paths=(x.pathways||[]).slice(0,2).map(p=>`<span class="historical-pathway">${p}</span>`).join("");
          return `<div class="historical-cont"><b>${x.stage}</b> · ${x.examples} example(s) · relevance ${Number(x.relevance||0).toFixed(1)}${paths}</div>`;
        }).join("") : `<div class="historical-cont">No continuation intelligence available.</div>`;
      }
      setText("historicalObservation",hp.observation||"Historical evidence describes prior development only.");
    }
    populateHistoricalPattern();
    updateWarCouncilGate();
    pollLiveTick();
    setInterval(pollLiveTick,500);

    // The 3D Cathedral deliberately does NOT force Streamlit page reloads.
    // Live ticks arrive through the lightweight local bridge above, so the
    // WebGL scene remains alive while price data updates independently.

    setText("marketBadge",`${DATA.market} · ${Number(DATA.price||0).toLocaleString()} · ${DATA.bias||"MIXED"} · ${DATA.direction||"WAIT"}`);
    setText("rMarket",DATA.market||"—");setText("rPrice",Number(DATA.price||0).toLocaleString());
    setText("rBias",DATA.bias||"—");setText("rSetup",DATA.setup_type||"NO SETUP");setText("rAction",DATA.action||"WAIT");

    // War Council summary
    const council=DATA.war_council||{};
    setText("councilState",council.state||"WAIT");
    setText("councilDecision",council.decision||"NO CONSENSUS");
    setText("councilSummary",council.summary||"Six agents are assessing the market.");
    setText("longVotes",council.long_votes??0);
    setText("shortVotes",council.short_votes??0);
    setText("councilConfidence",`COUNCIL CONFIDENCE · ${council.confidence??0}%`);
    setText("councilDebate",council.debate||"Awaiting agent arguments.");
    setText("councilDeliberation",council.deliberation||"The Council is weighing the evidence.");
    setText("councilWeight",`LONG ${council.weighted_long_pct??0}% · SHORT ${council.weighted_short_pct??0}%`);
    setText("councilVerdict",council.verdict||"WAIT");
    setText("councilVerdictState",council.verdict_state||"AWAITING DELIBERATION");
    setText("councilVerdictReason",council.verdict_reason||"Awaiting Council deliberation.");
    const councilAgents=document.getElementById("councilAgents");
    const councilNames={market:"MARKET INTELLIGENCE",structure:"MARKET STRUCTURE",liquidity:"LIQUIDITY HUNTER",fvg:"FVG FORGE",risk:"RISK VAULT",journal:"TRADE JOURNAL"};
    const tradeStudy=DATA.trade_study||{};
    const tradeStudyBox=document.getElementById("tradeStudyBox");
    const tradeStudyScore=document.getElementById("tradeStudyScore");
    const tradeStudyScope=document.getElementById("tradeStudyScope");
    const tradeStudyMatch=document.getElementById("tradeStudyMatch");
    const tradeStudyMatched=document.getElementById("tradeStudyMatched");
    const tradeStudyCurrentOnly=document.getElementById("tradeStudyCurrentOnly");
    const tradeStudyHistoricalOnly=document.getElementById("tradeStudyHistoricalOnly");
    const strongestMatch=tradeStudy.strongest_match||((tradeStudy.top_matches||[])[0]||{});
    if(tradeStudyScore) setText("tradeStudyScore", tradeStudy.records ? `${tradeStudy.similarity||0}% MATCH` : "NO MATCH");
    if(tradeStudyScope) setText("tradeStudyScope", tradeStudy.evidence_scope||"NO DATA");
    if(tradeStudyMatch) setText("tradeStudyMatch", tradeStudy.records ? `${strongestMatch.case_id||"NO CASE"} · ${strongestMatch.instrument||"UNKNOWN"} · ${strongestMatch.setup_family||"UNKNOWN SETUP"}` : (tradeStudy.assessment||"No historical comparison available."));
    if(tradeStudyMatched) setText("tradeStudyMatched", (strongestMatch.matched_features||[]).join(" · ") || "NONE");
    if(tradeStudyCurrentOnly) setText("tradeStudyCurrentOnly", (strongestMatch.current_only_features||[]).join(" · ") || "NONE");
    if(tradeStudyHistoricalOnly) setText("tradeStudyHistoricalOnly", (strongestMatch.historical_only_features||[]).join(" · ") || "NONE");
    if(councilAgents){councilAgents.innerHTML=Object.entries(councilNames).map(([key,name])=>{const a=(DATA.agents&&DATA.agents[key])||{}; return `<div class="council-agent"><span class="council-agent-name">${name}</span><span class="council-agent-vote">${(council.votes&&council.votes[key])||"NEUTRAL"} <span class="council-agent-confidence">${a.confidence_score??0}%</span></span></div>`;}).join("");}


    // ============================================================
    // AGENT TOWER INTERACTION
    // ============================================================
    const agentPanel=document.getElementById("agentPanel");
    const agentName=document.getElementById("agentName");
    const agentRole=document.getElementById("agentRole");
    const agentStatus=document.getElementById("agentStatus");
    const agentDetails=document.getElementById("agentDetails");
    const agentAssessment=document.getElementById("agentAssessment");
    const agentWatch=document.getElementById("agentWatch");
    const agentLabels=document.getElementById("agentLabels");
    const raycaster=new THREE.Raycaster();
    const pointer=new THREE.Vector2();
    let selectedAgent=null;
    let pointerDownX=0,pointerDownY=0;

    function hideAgent(){
      selectedAgent=null;
      agentPanel.classList.remove("visible");
      if(tradeStudyBox) tradeStudyBox.style.display="none";
      agentBuildings.forEach(a=>a.mesh.scale.setScalar(1));
    }

    function showAgent(key){
      const data=DATA.agents&&DATA.agents[key];
      if(!data)return;
      if(tradeStudyBox) tradeStudyBox.style.display = key === "journal" ? "block" : "none";
      selectedAgent=key;
      agentName.textContent=data.name||key.toUpperCase();
      agentRole.textContent=data.role||"Agent subsystem";
      agentStatus.textContent=data.status||"ACTIVE";
      agentDetails.innerHTML=(data.details||[]).map(x=>`<div>• ${x}</div>`).join("");
      if(agentAssessment){
        agentAssessment.innerHTML=`<b>ARGUMENT</b>${data.argument||data.assessment||"Agent is monitoring its assigned domain."}<br><br><b>OBJECTION</b>${data.objection||"No specific objection raised."}`;
      }
      if(agentWatch){
        agentWatch.textContent=`Watching: ${data.watching||"Assigned market conditions"}`;
      }
      if(key === "journal" && tradeStudyMatch){
        const best=tradeStudy.strongest_match || ((tradeStudy.top_matches||[])[0] || {});
        tradeStudyMatch.textContent = tradeStudy.records
          ? `${best.case_id||"NO CASE"} · ${best.instrument||"UNKNOWN"} · ${best.setup_family||"UNKNOWN SETUP"}`
          : (tradeStudy.assessment || "No historical comparison available.");
        tradeStudyScore.textContent = tradeStudy.records ? `${tradeStudy.similarity||0}% MATCH` : "NO MATCH";
        tradeStudyScope.textContent = tradeStudy.evidence_scope || "NO DATA";
        if(tradeStudyMatched) tradeStudyMatched.textContent = (best.matched_features||[]).join(" · ") || "NONE";
        if(tradeStudyCurrentOnly) tradeStudyCurrentOnly.textContent = (best.current_only_features||[]).join(" · ") || "NONE";
        if(tradeStudyHistoricalOnly) tradeStudyHistoricalOnly.textContent = (best.historical_only_features||[]).join(" · ") || "NONE";
      }
      agentPanel.classList.add("visible");
      agentBuildings.forEach(a=>{a.mesh.scale.setScalar(a.key===key?1.08:1);});
    }

    document.getElementById("agentClose")?.addEventListener("click",e=>{e.stopPropagation();hideAgent();});

    function buildAgentLabels(){
      agentLabels.innerHTML="";
      agentBuildings.forEach(a=>{
        const label=document.createElement("div");
        label.className="agent-label";
        label.textContent=a.name;
        label.dataset.key=a.key;
        agentLabels.appendChild(label);
        a.label=label;
      });
    }

    function updateAgentLabels(){
      const w=root.clientWidth,h=root.clientHeight;
      agentBuildings.forEach(a=>{
        if(!a.label)return;
        const p=a.mesh.position.clone();p.y+=a.mesh.geometry.parameters.height/2+7;
        p.project(camera);
        const visible=p.z>-1&&p.z<1;
        a.label.style.display=visible?"block":"none";
        if(visible){a.label.style.left=((p.x*.5+.5)*w)+"px";a.label.style.top=((-p.y*.5+.5)*h)+"px";}
      });
    }

    function pickAgent(e){
      const rect=renderer.domElement.getBoundingClientRect();
      pointer.x=((e.clientX-rect.left)/rect.width)*2-1;
      pointer.y=-((e.clientY-rect.top)/rect.height)*2+1;
      raycaster.setFromCamera(pointer,camera);
      const hits=raycaster.intersectObjects(agentBuildings.map(a=>a.mesh),false);
      if(hits.length){showAgent(hits[0].object.userData.agentKey);return true;}
      return false;
    }

    buildAgentLabels();
    renderer.domElement.addEventListener("pointerdown",e=>{pointerDownX=e.clientX;pointerDownY=e.clientY;});
    renderer.domElement.addEventListener("pointerup",e=>{
      if(Math.hypot(e.clientX-pointerDownX,e.clientY-pointerDownY)<6)pickAgent(e);
    });

    // Camera — the EYE VIEW: theta 0.35 (~20 deg) puts the camera
    // south-east of the tower looking north-west, so the Eye (0,141,0)
    // stays dead centre in frame while Mount Doom (12,126,-198) sits
    // ~10 deg to the RIGHT of the tower — visible beside it, not hidden
    // behind it (at theta 0.06 Doom was only ~3 deg off the Eye, i.e.
    // directly behind it). Target raised to y=100 so the Eye sits near
    // the centre of frame (at y=62 it rode ~16 deg above the view axis);
    // the whole city still fits, phones included (Doom at +10 deg is
    // inside the ~15.6 deg horizontal half-FOV of a phone screen, tower
    // bases ~24 deg below the axis, inside the 26 deg vertical half-FOV).
    // Radius 300 is the wheel-zoom maximum: fully zoomed out on first load.
    const EYE_VIEW={radius:300,theta:.35,phi:1.02,targetY:100};
    let spherical={radius:EYE_VIEW.radius,theta:EYE_VIEW.theta,phi:EYE_VIEW.phi};
    const target=new THREE.Vector3(0,EYE_VIEW.targetY,0);
    let dragging=false,lastX=0,lastY=0;
    function updateCamera(){
     const x=spherical.radius*Math.sin(spherical.phi)*Math.sin(spherical.theta);
     const y=spherical.radius*Math.cos(spherical.phi);
     const z=spherical.radius*Math.sin(spherical.phi)*Math.cos(spherical.theta);
     camera.position.set(x,y+28,z);camera.lookAt(target);
    }
    updateCamera();
    // Eye view reset — button in the HUD and double-click both return here.
    function resetEyeView(){spherical.radius=EYE_VIEW.radius;spherical.theta=EYE_VIEW.theta;spherical.phi=EYE_VIEW.phi;target.set(0,EYE_VIEW.targetY,0);updateCamera();}
    const eyeBtn=document.getElementById("eyeViewBtn");if(eyeBtn)eyeBtn.addEventListener("click",resetEyeView);
    renderer.domElement.addEventListener("dblclick",resetEyeView);
    renderer.domElement.addEventListener("pointerdown",e=>{dragging=true;lastX=e.clientX;lastY=e.clientY;renderer.domElement.setPointerCapture(e.pointerId)});
    renderer.domElement.addEventListener("pointermove",e=>{
     if(!dragging)return;const dx=e.clientX-lastX,dy=e.clientY-lastY;
     spherical.theta-=dx*.0045;spherical.phi-=dy*.0035;spherical.phi=Math.max(.56,Math.min(1.36,spherical.phi));updateCamera();lastX=e.clientX;lastY=e.clientY;
    });
    renderer.domElement.addEventListener("pointerup",e=>{dragging=false;try{renderer.domElement.releasePointerCapture(e.pointerId)}catch(_){}});
    renderer.domElement.addEventListener("pointercancel",()=>dragging=false);
    renderer.domElement.addEventListener("wheel",e=>{e.preventDefault();spherical.radius+=e.deltaY*.075;spherical.radius=Math.max(100,Math.min(300,spherical.radius));updateCamera()},{passive:false});

    // Animation
    const clock=new THREE.Clock();
    function animate(){
     requestAnimationFrame(animate);const t=clock.getElapsedTime();

     // Every torch flickers independently.
     for(let i=0;i<torchFlames.length;i++){
       const f=torchFlames[i];
       const w=Math.sin(t*9+f.phase);
       const w2=Math.sin(t*14+f.phase*1.7);

       f.flame.scale.x=1+w*.11+w2*.04;
       f.flame.scale.z=.92+w2*.08;
       f.flame.scale.y=1+w*.12;

       f.core.scale.x=.94+w2*.08;
       f.core.scale.z=.94+w*.05;

       f.light.intensity=8.5+
         (Math.sin(t*11+f.phase)+1)*1.5+
         Math.sin(t*17+f.phase)*.45;
     }

     const s=1+Math.sin(t*2.1)*.05;eyeGroup.scale.set(s,s,s);
     eyeRing.rotation.z=Math.sin(t*.4)*.08;
     // The Eye is alive: flames lick around the rim and the slit pupil
     // slowly widens and narrows, like a cat's eye adjusting to the dark.
     eyeFlames.forEach((f,i)=>{const sp=f.userData.speed||9,am=f.userData.amp||.22;const w=Math.sin(t*sp+f.userData.phase);f.scale.set(1+w*.12,1+Math.sin(t*(sp+4)+f.userData.phase)*am,1);f.material.opacity=.68+Math.sin(t*9+f.userData.phase)*.17;});
     eyePupil.scale.x=1+Math.sin(t*.9)*.16;eyePupil.scale.y=1+Math.sin(t*.9)*.04;
     pupilEdge.scale.set(1.45*(1+Math.sin(t*.9)*.16),1.06*(1+Math.sin(t*.9)*.04),1);
     eyeLight.intensity=70+Math.sin(t*2.6)*16;
     agentOrbs.forEach(o=>{const d=o.userData;d.angle+=d.speed*12;o.position.x=Math.sin(d.angle)*d.radius;o.position.z=Math.cos(d.angle)*d.radius;o.position.y=d.height+Math.sin(t*1.8+d.phase)*1.8});
      orcAgents.forEach(o=>{
        const d=o.userData;
        d.angle += d.speed*12*d.turn;
        o.position.x=Math.sin(d.angle)*d.radius;
        o.position.z=Math.cos(d.angle)*d.radius;
        o.position.y=d.height+Math.abs(Math.sin(t*5.5+d.phase))*.12;
        o.rotation.y=d.angle + (d.turn>0?Math.PI/2:-Math.PI/2);
        const stride=Math.sin(t*8+d.phase);
        if(o.children[9])o.children[9].rotation.z=-.28+stride*.18;
        if(o.children[10])o.children[10].rotation.z=.28-stride*.18;
        if(o.children[11])o.children[11].rotation.x=stride*.35;
        if(o.children[12])o.children[12].rotation.x=-stride*.35;
      });
     for(let i=0;i<animatedWindows.length;i+=4){const w=animatedWindows[i];w.material.emissiveIntensity=2+(Math.sin(t*2+w.userData.phase)+1)*1.5}
     cityLight.intensity=38+Math.sin(t*1.4)*6;
     cathedralLight.intensity=105+Math.sin(t*7.5)*18+Math.sin(t*13.2)*7;
     cathedralRoofLight.intensity=80+Math.sin(t*4.3)*12;
     lavaLight.intensity=44+Math.sin(t*2.2)*9;
     updateAgentLabels();
      lavaRings.forEach((r,i)=>{r.material.emissiveIntensity=6.2+Math.sin(performance.now()*.0022+i)*2.0;r.rotation.z+=i%3===0?.0008:0});
       lavaGlow.forEach((r,i)=>{r.material.emissiveIntensity=8.5+Math.sin(performance.now()*.003+i*1.7)*3.0});
      embers.forEach((e,i)=>{
        const d=e.userData;
        e.position.y=d.baseY+Math.sin(t*d.speed+d.phase)*2.4;
        e.position.x+=Math.sin(t*.35+d.phase)*.006;
        e.material.opacity=.45+.35*(Math.sin(t*2.2+d.phase)+1)/2;
      });

     towerTopFires.forEach((f,i)=>{
       const pulse=1+Math.sin(t*8+f.phase)*.12;
       f.outer.scale.set(1,pulse,1);f.inner.scale.set(1,1+Math.sin(t*11+f.phase)*.16,1);
       f.light.intensity=7.5+Math.sin(t*9+f.phase)*2.2;
       f.embers.children.forEach((e,j)=>{e.position.y=e.userData.baseY+Math.sin(t*(1.8+j*.12)+e.userData.phase)*.7;e.position.x+=Math.sin(t*.9+j)*.002;});
     });
     surfaceLava.forEach((m,i)=>{if(m.material.emissiveIntensity!==undefined)m.material.emissiveIntensity=20+Math.sin(t*4+i)*5.0;});
     lavaLight.intensity=155+Math.sin(t*1.1)*22;
     mountainLava.forEach((m,i)=>{if(m.material.emissiveIntensity!==undefined)m.material.emissiveIntensity=24+Math.sin(t*3.2+i*.7)*6.0;});
     // ---- Mordor sky life: blood moon breathes, Doom smokes, ash falls ----
     bloodMoon.scale.setScalar(1+Math.sin(t*.5)*.02);
     bloodMoonHalo.material.opacity=.7+Math.sin(t*.5)*.15;
     doomLight.intensity=90+Math.sin(t*2.4)*20;
     doomCore.material.opacity=.8+Math.sin(t*3)*.15;
     doomSmoke.forEach((s,i)=>{
       const rise=((t*s.userData.speed+s.userData.phase*3)%81);
       s.position.y=s.userData.baseY+rise;
       s.position.x=s.userData.baseX+Math.sin(t*.3+s.userData.phase)*2;
       s.scale.setScalar(1+rise/55);
     });
     // Doom eruption: fountain pulses, embers burst up and rain back down.
     doomFountain.scale.set(1+Math.sin(t*3.1)*.12,1+Math.sin(t*5.2)*.22,1+Math.sin(t*3.1)*.12);
     doomFountainCore.scale.set(1+Math.sin(t*4.3)*.15,1+Math.sin(t*6.1)*.25,1+Math.sin(t*4.3)*.15);
     doomEruption.forEach((e,i)=>{
       const d=e.userData;
       const cyc=((t*d.speed+d.phase)%3)/3;
       e.position.y=d.baseY+cyc*38;
       e.position.x=d.baseX+Math.sin(t*.8+d.phase)*3*cyc;
       e.position.z=d.baseZ+Math.cos(t*.7+d.phase)*3*cyc;
       e.material.opacity=.9*(1-cyc);
     });
     const ashPos=pg.attributes.position;
     for(let i=0;i<particleCount;i++){
       let y=ashPos.getY(i)-(.05+(i%7)*.012);
       if(y<0)y=118;
       ashPos.setY(i,y);
       ashPos.setX(i,ashBaseX[i*3]+Math.sin(t*.5+i)*1.2);
     }
     ashPos.needsUpdate=true;
     warBanners.forEach((b,i)=>{b.rotation.x=Math.sin(t*.8+b.userData.phase)*.06;});
     forgeFlame.scale.set(1+Math.sin(t*6)*.08,1+Math.sin(t*9)*.15,1+Math.sin(t*6)*.08);
     forgeLight.intensity=36+Math.sin(t*5)*8;
    renderer.render(scene,camera);
    }
    animate();

    function _resizeScene(){const w=root.clientWidth,h=root.clientHeight;if(!w||!h)return;camera.aspect=w/h;camera.updateProjectionMatrix();renderer.setSize(w,h);}
    window.addEventListener("resize",_resizeScene);
    if(window.ResizeObserver){new ResizeObserver(_resizeScene).observe(root);}
    </script>
    </body>
    </html>
    """


    city_html = city_html.replace("__CITY_DATA__", city_json)
    city_html = city_html.replace("__LIVE_TICK_URL__", json.dumps(LIVE_TICK_URL))
    city_html = city_html.replace("__LAVA_ACCENT__", cfg["lava_accent"])
    city_html = city_html.replace("__TOWER_LIVE_LABEL__", f"{cfg['live_label']} · LIVE PRICE")
    city_html = city_html.replace("__TOWER_SPIRE__", cfg["tower_spire"])


    # ============================================================
    # STREAMLIT CSS
    # ============================================================

    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Cinzel:wght@700;800;900&display=swap');

        .stApp {
            background: #050403;
            color: #cfc6bb;
        }

        .main .block-container {
            padding-top: 0.8rem;
            max-width: 1600px;
        }

        header[data-testid="stHeader"] {
            background: transparent;
        }

        .city-title {
            text-align: center;
            font-family: 'Cinzel', Georgia, serif;
            font-size: 2rem;
            font-weight: 800;
            letter-spacing: 0.28em;
            color: #cfc6bb;
            margin-bottom: 0;
        }

        .city-subtitle {
            text-align: center;
            color: #675c54;
            font-size: 0.65rem;
            letter-spacing: 0.2em;
            text-transform: uppercase;
            margin-bottom: 0.7rem;
        }

        .info-card {
            background: linear-gradient(180deg, #121009 0%, #0d0b0a 18%, #0d0b0a 100%);
            border: 1px solid #30221b;
            border-top: 2px solid #7a4a22;
            border-radius: 5px;
            padding: 0.7rem 0.9rem;
            min-height: 75px;
            box-shadow: 0 2px 14px rgba(0, 0, 0, 0.55), inset 0 0 18px rgba(120, 45, 14, 0.05);
        }

        .info-label {
            color: #62584f;
            font-size: 0.62rem;
            letter-spacing: 0.13em;
            text-transform: uppercase;
        }

        .info-value {
            color: #cfc6bb;
            font-size: 1.05rem;
            font-weight: 750;
            margin-top: 0.25rem;
        }

        .info-detail {
            color: #766b62;
            font-size: 0.7rem;
            margin-top: 0.15rem;
        }

        .decision {
            text-align: center;
            border: 1px solid #493025;
            background: #100d0b;
            padding: 0.75rem;
            border-radius: 5px;
            color: #bba68e;
            letter-spacing: 0.14em;
            text-transform: uppercase;
            font-weight: 700;
            font-family: 'Cinzel', Georgia, serif;
            box-shadow: inset 0 0 22px rgba(120, 45, 14, 0.10);
        }


        /* ---- LAVA ---- */
        .lava-divider {
            height: 6px;
            border-radius: 3px;
            margin: 0.4rem 0 0.9rem 0;
            background: linear-gradient(90deg, #1a0b06, #ff5a00, #ffc44d, #ff2d00, #1a0b06);
            background-size: 200% 100%;
            animation: lavaflow 6s linear infinite;
            box-shadow: 0 0 14px rgba(255, 90, 0, 0.45);
        }
        @keyframes lavaflow {
            from { background-position: 0% 0; }
            to { background-position: 200% 0; }
        }
        .tower-banner {
            padding: 0.35rem 0.2rem 0.1rem 0.2rem;
        }
        .city-state-banner {
            text-align: center;
            font-weight: 800;
            letter-spacing: 0.12em;
            padding: 0.55rem 0.5rem;
            border-radius: 8px;
            margin: 0.5rem 0 0.2rem 0;
        }
        .city-state-dormant {
            color: #8f8a80;
            background: rgba(120, 110, 100, 0.12);
            border: 1px solid rgba(160, 150, 135, 0.35);
        }
        .city-state-live {
            color: #ffd9a0;
            background: rgba(255, 90, 0, 0.12);
            border: 1px solid rgba(255, 90, 0, 0.55);
            box-shadow: 0 0 18px rgba(255, 90, 0, 0.35);
            text-shadow: 0 0 14px rgba(255, 90, 0, 0.65);
        }
        .tower-name {
            font-family: 'Cinzel', Georgia, serif;
            font-size: 1.5rem;
            font-weight: 800;
            letter-spacing: 0.14em;
            color: #ffd9a0;
            text-shadow: 0 0 18px rgba(255, 90, 0, 0.65), 0 0 42px rgba(255, 45, 0, 0.35);
        }
        .tower-sub {
            font-size: 0.85rem;
            letter-spacing: 0.08em;
            color: #c98a4b;
            margin-left: 0.6rem;
        }
        div[data-testid="stTabs"] button[aria-selected="true"] {
            color: #ffd9a0 !important;
            border-bottom: 2px solid #ff5a00 !important;
            text-shadow: 0 0 12px rgba(255, 90, 0, 0.55);
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


    # ============================================================
    # HEADER
    # ============================================================

    st.markdown(
        "<div class='lava-divider'></div>"
        f"<div class='tower-banner'><span class='tower-name'>{cfg['tower_name']}</span>"
        f"<span class='tower-sub'>{cfg['tower_sub']}</span></div>",
        unsafe_allow_html=True,
    )

    if city_on:
        st.markdown(
            "<div class='city-state-banner city-state-live'>"
            "🔥 MORDOR LIVE — LOOKING FOR TRADES"
            "</div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            "<div class='city-state-banner city-state-dormant'>"
            "🌑 MORDOR DORMANT — SAY 'FIRE UP MORDOR' TO START LOOKING FOR TRADES"
            "</div>",
            unsafe_allow_html=True,
        )

    st.markdown(
        '<div class="city-title">THE CATHEDRAL</div>',
        unsafe_allow_html=True,
    )

    st.markdown(
        '<div class="city-subtitle">AI TRADING CITY · MORDOR V5 · LIVE BACKEND COMMAND CENTRE</div>',
        unsafe_allow_html=True,
    )


    # ============================================================
    # AT A GLANCE — PHONE-FRIENDLY SUMMARY
    # ============================================================
    # The 3D city is wide and heavy on a phone screen. This plain-text
    # summary sits at the top so the key numbers — live price, bias,
    # setup, War Council verdict, demo trades — are readable on a small
    # screen without scrolling. It deliberately duplicates the status
    # strip and demo panel further down: those are the desktop view,
    # this is the phone view. Refreshing the page re-runs the whole
    # dashboard against the live OANDA feed.
    # ============================================================

    _glance_price = (
        f"{current_bid:,.1f}" if isinstance(current_bid, (int, float)) else "—"
    )
    _glance_war_council = city_data.get("war_council", {}) or {}
    _glance_verdict = (
        _glance_war_council.get("verdict")
        or _glance_war_council.get("decision")
        or "—"
    )
    _glance_demo = (
        f"{demo_stats['total']} taken · {demo_stats['open']} open · "
        f"{demo_stats['wins']}W / {demo_stats['losses']}L · "
        f"{demo_stats['total_r']}R total"
    )
    if blend_result:
        _glance_blend = (
            f"Blend setup ({'live' if get_strategy() == 'blend' else 'display only'}): "
            f"**{blend_result.get('state') or '—'}**"
            + (f" {blend_result['direction']}" if blend_result.get("direction") else "")
            + f" · waiting on: {blend_result.get('waiting_for') or '—'}"
            + f" · trades today {blend_result.get('trades_today', 0)}/{blend_result.get('daily_cap', 2)}"
        )
    elif blend_error:
        _glance_blend = "Blend setup: unavailable this render (see OPEN BLEND SETUP)."
    else:
        _glance_blend = "Blend setup: — (market closed)"
    st.markdown(
        f"**{snapshot.get('market', cfg['market'])} {_glance_price}** · feed: {snapshot.get('source', active_source_label)}  \n"
        f"Bias: **{overall_bias or '—'}** · direction: {direction or '—'} · "
        f"setup: {setup_type or '—'} ({setup_quality or '—'})  \n"
        f"Trend gate 4H/1H/15M: **{'PASS' if trend_gate.get('aligned') else 'BLOCKED'}** · "
        f"War Council: **{_glance_verdict}**  \n"
        f"Final decision: **{frontend_trade_state}**  \n"
        f"{_glance_blend}  \n"
        f"Demo paper trades: **{_glance_demo}** (paper only — no real orders)"
        + (
            "  \n⚠️ **PRICE LOOKS STALE** — bid moved >2% since the last check; verify against the live feed before acting."
            if _price_stale
            else ""
        ),
    )
    if st.button("↻ Refresh market data", key=f"refresh_market_data_{cfg['key']}"):
        st.rerun()


    # ============================================================
    # 3D CITY
    # ============================================================

    components.html(
        city_html,
        height=780,
        scrolling=False,
    )


    # ============================================================
    # LIVE BACKEND STATUS
    # ============================================================

    backend_cols = st.columns(8)
    backend_items = [
        (active_source_label, "MARKET CLOSED" if market_closed_mode else "CONNECTED"),
        ("4H / 1H / 15M", "PASS" if trend_gate.get("aligned") else "BLOCKED"),
        ("KEY LEVELS", "ONLINE" if historical_map.get("timeframes") else "OFFLINE"),
        ("M30 / M15", reaction_structure.get("overall_reaction_state", "—")),
        ("LOOK-AHEAD", f"{len(look_ahead_scenarios)} SCENARIOS"),
        ("5M EXECUTION", execution_analysis.get("setup_state", "—")),
        ("FINAL DECISION", final_decision.get("final_decision", "—")),
        ("LIVE ORDER", "DISABLED"),
    ]
    for col, (label, value) in zip(backend_cols, backend_items):
        with col:
            st.markdown(
                f'<div class="info-card"><div class="info-label">{label}</div><div class="info-value">{value}</div><div class="info-detail">LIVE BACKEND</div></div>',
                unsafe_allow_html=True,
            )


    # ============================================================
    # TRADE CHART — CANDLESTICKS + DEMO-TRADE LINES
    # ============================================================
    # Candlestick chart of the tower's live OANDA candles, with the
    # tower's demo (paper) trades drawn on it: entry (molten amber),
    # stop (red) and target (green) dashed lines, entry triangles
    # and close dots. 5M by default; 15M / 1H / 4H
    # selectable. The default / Reset view shows the last 60
    # candles with the y-axis fitted to them, so the chart fills
    # the panel instead of looking squished (2026-12-03 fix).
    # When there are no candles yet (market closed) or Plotly is
    # missing, the chart is skipped with a plain note — the rest
    # of the tower still renders.
    # ============================================================

    st.markdown("### 📊 TRADE CHART · CANDLESTICKS + DEMO TRADES")
    _chart_tf = st.selectbox(
        "Chart timeframe",
        ["5M", "M15", "1H", "4H"],
        index=0,
        key=f"trade_chart_tf_{cfg['key']}",
    )
    # --- Easy zoom: preset range buttons + Reset. ---
    # Plotly's drag-zoom is easy to tangle (Andy got stuck zoomed
    # in on 2026-12-03), so each tower gets plain buttons that set
    # the visible range server-side via session state — the chart
    # re-renders at exactly that range, every time. Changing the
    # timeframe resets the zoom to the fitted default view (last
    # 60 candles). The buttons are
    # in two rows of three so they stack cleanly on a phone.
    # TradingView-style interaction (Andy's call, 2026-12-03):
    # scroll wheel over the chart zooms in/out around the cursor
    # (scrollZoom True in the chart config below — it was off
    # before because scrolling the page accidentally zoomed the
    # chart; Andy explicitly wants wheel-zoom back), drag pans
    # the chart (dragmode "pan" in trade_chart.py, like
    # TradingView — the modebar's Zoom button still gives
    # box-zoom), axis drag handles let the price axis be dragged
    # to stretch/squash it, and double-click still resets.
    # Plotly has NO native "scroll on the price axis stretches
    # only the price scale" — the wheel always zooms both axes —
    # so the vertical stretch is also given as plain ⇕ buttons
    # below (a guaranteed control, and the one that works on a
    # phone, where axis dragging is fiddly). Reset zoom also
    # resets the stretch to 1:1.
    _zoom_key = f"trade_chart_zoom_{cfg['key']}"
    _zoom_tf_key = f"trade_chart_zoom_tf_{cfg['key']}"
    _ystretch_key = f"trade_chart_ystretch_{cfg['key']}"
    if _zoom_key not in st.session_state:
        st.session_state[_zoom_key] = "ALL"
    if _ystretch_key not in st.session_state:
        st.session_state[_ystretch_key] = 1.0
    if st.session_state.get(_zoom_tf_key) != _chart_tf:
        st.session_state[_zoom_tf_key] = _chart_tf
        st.session_state[_zoom_key] = "ALL"
        st.session_state[_ystretch_key] = 1.0
    _zoom_presets = [
        ("1H", "Last 1 hour"),
        ("4H", "Last 4 hours"),
        ("12H", "Last 12 hours"),
        ("TODAY", "Today"),
        ("ALL", "All"),
        ("RESET", "↺ Reset zoom"),
    ]
    for _row in range(2):
        _cols = st.columns(3)
        for _col, (_preset, _label) in zip(
            _cols, _zoom_presets[_row * 3:(_row + 1) * 3]
        ):
            with _col:
                if st.button(
                    _label,
                    key=f"trade_chart_zoom_btn_{_preset}_{cfg['key']}",
                    use_container_width=True,
                ):
                    st.session_state[_zoom_key] = (
                        "ALL" if _preset == "RESET" else _preset
                    )
                    if _preset == "RESET":
                        st.session_state[_ystretch_key] = 1.0
    # Vertical stretch — the TradingView price-axis stretch as
    # buttons: each tap stretches (×1.25) or squashes (÷1.25) the
    # price scale around the current price, clamped 0.5×–3×.
    _stretch_cols = st.columns(3)
    with _stretch_cols[0]:
        if st.button(
            "⇕ Stretch +",
            key=f"trade_chart_ystretch_plus_{cfg['key']}",
            use_container_width=True,
        ):
            st.session_state[_ystretch_key] = round(
                min(3.0, st.session_state[_ystretch_key] * 1.25), 2
            )
    with _stretch_cols[1]:
        if st.button(
            "⇕ Stretch −",
            key=f"trade_chart_ystretch_minus_{cfg['key']}",
            use_container_width=True,
        ):
            st.session_state[_ystretch_key] = round(
                max(0.5, st.session_state[_ystretch_key] / 1.25), 2
            )
    with _stretch_cols[2]:
        st.caption(
            f"Price stretch: {st.session_state[_ystretch_key]:.2f}×"
        )
    _chart_zoom = st.session_state[_zoom_key]
    _chart_ystretch = st.session_state[_ystretch_key]
    _zoom_caption = {
        "ALL": "Zoom: default — last 60 candles, fitted to price",
        "1H": "Zoom: last 1 hour",
        "4H": "Zoom: last 4 hours",
        "12H": "Zoom: last 12 hours",
        "TODAY": "Zoom: today (from midnight Brisbane time)",
    }[_chart_zoom]
    st.caption(
        f"{_zoom_caption} · Price stretch {_chart_ystretch:.2f}× · "
        "Scroll on the chart to zoom · Drag the chart to pan · "
        "Drag the price-axis handles (right) to stretch the price "
        "scale, or use ⇕ Stretch +/− · Double-click to reset. "
        "Your zoom/pan survives the page re-running until you tap "
        "a preset or ↺ Reset zoom."
    )
    _chart_fig = None
    if build_trade_chart is not None and not market_closed_mode:
        # uirevision changes only when the preset, timeframe or
        # stretch changes, so a preset/Reset lands exactly where
        # asked while Andy's own wheel-zoom/pan survives ordinary
        # re-renders of the page.
        _chart_fig = build_trade_chart(
            snapshot.get(_chart_tf) or [],
            demo_stats.get("recent_trades") or [],
            f"{cfg['tower_name']} · {_chart_tf} · {cfg['symbol']}",
            accent=cfg.get("lava_accent_hex", "#ffb347"),
            levels=indicators.get("chart_levels") or [],
            zoom_preset=_chart_zoom,
            patterns=indicators.get("patterns") or {},
            y_stretch=_chart_ystretch,
            uirevision=(
                f"{cfg['key']}-{_chart_tf}-{_chart_zoom}-"
                f"{_chart_ystretch:.2f}"
            ),
        )
    if _chart_fig is not None:
        st.plotly_chart(
            _chart_fig,
            use_container_width=True,
            # TradingView-style controls (Andy's call 2026-12-03):
            # scrollZoom True — the wheel over the chart zooms
            # in/out around the cursor; the page still scrolls
            # normally everywhere else. showAxisDragHandles True
            # — drag handles on the axes, so the price axis can
            # be dragged to stretch/squash the price scale.
            # doubleClick "reset" keeps double-click-to-reset.
            # dragmode "pan" is set in the figure layout, so
            # dragging the chart pans it like TradingView.
            config={
                "scrollZoom": True,
                "doubleClick": "reset",
                "displaylogo": False,
                "showAxisDragHandles": True,
            },
        )
        st.caption(
            "Candles: live OANDA. Dashed lines: demo trades — amber = entry, "
            "red = stop, green = target. Triangles mark entries, dots mark closes. "
            "Orange line = EMA 20, violet line = EMA 50. Violet dotted lines = daily "
            "pivots, gold = POC, grey dotted = value-area high/low, cyan dotted = "
            "nearest killzone high/low, off-white = previous day high/low (PDH/PDL), "
            "light blue = previous week high/low (PWH/PWL). "
            "Red dashed line = double top level (dotted = its neckline), "
            "green dashed line = double bottom level (dotted = its neckline)."
        )
    elif market_closed_mode:
        st.info("Trade chart unavailable — market closed, no live candles.")
    else:
        st.info("Trade chart unavailable — chart library not installed.")
    # ============================================================
    # NEWS — HIGH-IMPACT ECONOMIC CALENDAR (DISPLAY-ONLY)
    # ============================================================
    # Forex Factory weekly calendar (free, no key): high-impact USD
    # events only — CPI, NFP, FOMC, that sort of thing — shown in
    # Brisbane time. No rule, gate or vote reads this; the city never
    # avoids or takes a trade because of news unless Andy explicitly
    # asks for that later (Saturday decision, not this build).
    # ============================================================

    # Fetched once in the blend block above; reused here.
    _news = _news_prefetched
    if _news is None and get_high_impact_events is not None:
        try:
            _news = get_high_impact_events(PROJECT_ROOT)
        except Exception:
            _news = None

    # Warning banner — always visible, like the EMA flip banner:
    # a high-impact event within 30 minutes either side of now.
    if _news is not None and _news.get("events") and next_event_within is not None:
        try:
            _news_hit = next_event_within(_news["events"], datetime.now(timezone.utc), minutes=30)
        except Exception:
            _news_hit = None
        if _news_hit is not None:
            _news_ev, _news_mins = _news_hit
            if _news_mins >= 0:
                st.warning(
                    f"⚠️ HIGH-IMPACT NEWS — {_news_ev['title']} in {_news_mins} min — expect volatility."
                )
            else:
                st.warning(
                    f"⚠️ HIGH-IMPACT NEWS — {_news_ev['title']} released {abs(_news_mins)} min ago — expect volatility."
                )

    with st.expander("OPEN NEWS · HIGH-IMPACT EVENTS", expanded=False):
        if _news is None:
            st.caption("News calendar unavailable right now — the tower is unaffected.")
        elif _news.get("source") == "unavailable":
            st.caption("High-impact news feed unavailable — no events to show; try again later.")
        else:
            _news_now = datetime.now(timezone.utc)
            _news_upcoming = upcoming_high_impact(_news["events"], _news_now, hours=48) if upcoming_high_impact else []
            _news_done = past_today(_news["events"], _news_now) if past_today else []
            if _news_upcoming:
                st.write("**Coming up — next 48 hours (Brisbane time)**")
                st.dataframe(
                    [
                        {
                            "When (Brisbane)": _e["when_brisbane"].strftime("%a %d %b %H:%M"),
                            "Event": _e["title"],
                            "Currency": _e.get("country") or "USD",
                            "Forecast": _e.get("forecast") or "—",
                            "Previous": _e.get("previous") or "—",
                        }
                        for _e in _news_upcoming
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.caption("No high-impact USD events in the next 48 hours.")
            if _news_done:
                st.write("**Already released today**")
                st.dataframe(
                    [
                        {
                            "When (Brisbane)": _e["when_brisbane"].strftime("%a %d %b %H:%M"),
                            "Event": _e["title"],
                            "Currency": _e.get("country") or "USD",
                            "Forecast": _e.get("forecast") or "—",
                            "Previous": _e.get("previous") or "—",
                            "Status": "RELEASED",
                        }
                        for _e in _news_done
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
            _news_src = {
                "feed": "Forex Factory weekly calendar",
                "feed-cache": "Forex Factory weekly calendar (cached)",
                "manual": "manual file data/news_events.csv",
            }.get(_news.get("source"), "unavailable")
            _news_fetched = ""
            try:
                _news_fetched = datetime.fromtimestamp(_news["fetched_at"], tz=timezone.utc).astimezone(BRISBANE_TZ).strftime("%a %d %b %H:%M")
            except Exception:
                _news_fetched = ""
            st.caption(
                f"Source: {_news_src} · high-impact USD only (CPI, NFP, FOMC, PPI, GDP, retail sales, ISM) · "
                f"fetched {_news_fetched} Brisbane"
                + (" · STALE — showing the last good fetch" if _news.get("stale") else "")
                + ". The blend setup sits out 30 min before to 15 min after "
                "high-impact USD releases; legacy trading is unaffected."
            )


    # ============================================================
    # BLEND SETUP — R8 + SOCRATES STATE MACHINE (display-only
    # while STRATEGY=legacy).  One setup, repeated: sweep the
    # origin magnet, displacement, retracement into the 15M FVG,
    # 5M displacement trigger, target the nearest opposing magnet.
    # ============================================================

    with st.expander("OPEN BLEND SETUP · R8 + SOCRATES", expanded=False):
        if market_closed_mode:
            st.caption("Blend setup unavailable — market closed, no live candles.")
        elif blend_result is None:
            st.caption(
                "Blend setup unavailable this render"
                + (f" ({blend_error})" if blend_error else "")
                + " — the tower is unaffected."
            )
        else:
            _b = blend_result
            _b_bias = _b.get("bias") or {}
            st.write(
                f"**State: {_b.get('state') or '—'}**"
                + (f" · {_b['direction']}" if _b.get("direction") else "")
                + f" · strategy flag: {get_strategy()}"
                + (" (display only — legacy still decides)" if get_strategy() != "blend" else "")
            )
            st.write(
                f"Bias (4H + 1H): **{_b_bias.get('direction') or '—'}** "
                f"({_b_bias.get('confidence') or '—'}) — {_b_bias.get('reason') or ''}"
            )

            def _magnet_line(_label, _magnet):
                if not _magnet:
                    return f"{_label}: —"
                _structural = ", ".join(_magnet.get("structural_labels") or [])
                return (
                    f"{_label}: **{_magnet.get('label')}** "
                    f"{_magnet['lower']:,.1f}–{_magnet['upper']:,.1f} "
                    f"(centre {_magnet['centre']:,.1f}, {_magnet.get('timeframe')}, "
                    f"{_magnet.get('touches')} touches"
                    + (f", {_structural}" if _structural else "")
                    + f", {_magnet.get('distance', 0):,.1f} away)"
                )

            st.write(_magnet_line("Origin magnet", _b.get("origin_magnet")))
            st.write(_magnet_line("Target magnet", _b.get("target_magnet")))
            st.write(f"Waiting on: {_b.get('waiting_for') or '—'}")
            st.write(f"Why: {_b.get('reason') or '—'}")
            if _b.get("invalid_reason"):
                st.write(f"Invalidated: {_b['invalid_reason']}")
            _b_conf = _b.get("confirmation") or {}
            st.write(
                f"Confirmation (Phase 4 hook): {_b_conf.get('state') or 'ABSTAIN'}"
                + (f" — {_b_conf['detail']}" if _b_conf.get("detail") else "")
            )
            st.write(
                f"Trades opened today: {_b.get('trades_today', 0)}/{_b.get('daily_cap', 2)}"
                + (f" · cooldown until {_b['cooldown_until']}" if _b.get("cooldown_until") else "")
                + (" · NEWS SIT-OUT" if _b.get("news_pause") else "")
                + (f" · session {_b['session']}" if _b.get("session") else "")
            )
            if _b.get("entry") is not None:
                st.write(
                    f"Plan: entry {_b['entry']:,.1f} · stop {_b['stop']:,.1f} · "
                    f"target {_b['target']:,.1f} · {_b.get('risk_reward')}R · "
                    f"{_b.get('setup_quality') or ''}"
                )
            for _warning in _b.get("warnings") or []:
                st.caption(f"⚠️ {_warning} (warning only — never blocks)")
            st.caption(
                "Full sequence or no trade: sweep → displacement → FVG "
                "retracement → 5M trigger. Target is the nearest opposing "
                "magnet, minimum 1.5R, no skipping. Demo/paper only."
            )


    # ============================================================
    # KEY ZONES — FVGs (1H/4H), high-volume levels, potential
    # liquidity sweep zones. Display-only: no gate, no vote, no
    # rule — the same live data the Indicators section already
    # computes, gathered in one place above it.
    # ============================================================

    with st.expander("OPEN KEY ZONES", expanded=False):
        _kz_price = current_price if isinstance(current_price, (int, float)) else None

        def _kz_where(_level):
            if _kz_price is None or _level is None:
                return "—"
            if _kz_price > _level:
                return "BELOW"
            if _kz_price < _level:
                return "ABOVE"
            return "AT"

        def _kz_dist(_level):
            if _kz_price is None or _level is None:
                return "—"
            return f"{abs(_kz_price - _level):,.1f}"

        def _kz_zone_where(_lo, _hi):
            if _kz_price is None or _lo is None or _hi is None:
                return "—"
            if _kz_price > _hi:
                return "BELOW"
            if _kz_price < _lo:
                return "ABOVE"
            return "AT"

        def _kz_zone_dist(_lo, _hi):
            if _kz_price is None or _lo is None or _hi is None:
                return "—"
            if _lo <= _kz_price <= _hi:
                return "INSIDE"
            return f"{min(abs(_kz_price - _lo), abs(_kz_price - _hi)):,.1f}"

        # --- Armed plans (Andy 2026-12-04): trades pre-decided at
        # key levels — the city thinks ahead, the trigger is price
        # arriving at the zone. Not limit orders.
        _armed = setup.get("armed_plans") or []
        if _armed:
            st.write("**Armed plans — trades the city has pre-planned at key levels**")
            _armed_rows = []
            for _p in _armed:
                _armed_rows.append({
                    "Level": _p.get("name") or "—",
                    "Price": f"{_p['price']:,.1f}" if isinstance(_p.get("price"), (int, float)) else "—",
                    "Direction": _p.get("direction") or "—",
                    "Trigger": _p.get("trigger") or "—",
                    "Distance": f"{_p['distance']:,.1f}" if isinstance(_p.get("distance"), (int, float)) else "—",
                    "Status": _p.get("status") or "—",
                    "With bias": "YES" if _p.get("with_bias") is True else ("NO" if _p.get("with_bias") is False else "—"),
                })
            st.dataframe(_armed_rows, use_container_width=True, hide_index=True)
            _bias = setup.get("daily_bias") or {}
            st.caption(f"Daily bias: {_bias.get('direction') or '—'} ({_bias.get('confidence') or '—'}) — {_bias.get('reason') or ''}")

        # --- Fair Value Gaps, 1H and 4H (Nephew_Sam_ style) ---
        st.write("**Fair Value Gaps — 1H / 4H (most recent 3 open or inverted per timeframe)**")
        st.caption(
            "Nephew_Sam_ style: a gap fills only when a candle CLOSES through it — a wick touching it does not fill it. "
            "A closed-through zone flips to an iFVG (support ↔ resistance); a zone price closes back through is filled and removed. "
            "Last 100 bars per timeframe."
        )
        _fvg_rows = []
        for _tf in ("4H", "1H"):
            try:
                _tf_zones = _fvg_zones_with_status(snapshot.get(_tf) or [])
            except Exception:
                _tf_zones = []
            _tf_zones = [z for z in _tf_zones if z.get("status") != "FILLED"]
            for _f in _tf_zones[-3:]:
                _lo, _hi = _f.get("lower_bound"), _f.get("upper_bound")
                _fvg_rows.append({
                    "TF": _tf,
                    "Direction": "BULLISH" if _f.get("type") == "BULLISH_FVG" else "BEARISH",
                    "Zone": f"{_lo:,.1f} – {_hi:,.1f}" if isinstance(_lo, (int, float)) and isinstance(_hi, (int, float)) else "—",
                    "Size": f"{_f['size']:,.1f}" if isinstance(_f.get("size"), (int, float)) else "—",
                    "Strength": _f.get("strength") or "—",
                    "Status": "iFVG" if _f.get("status") == "IFVG" else "OPEN",
                    "Role": _f.get("role") or "—",
                    "Where": _kz_zone_where(_lo, _hi),
                    "Distance": _kz_zone_dist(_lo, _hi),
                })
        if _fvg_rows:
            st.dataframe(_fvg_rows, use_container_width=True, hide_index=True)
        else:
            st.caption("No open or inverted 1H / 4H FVGs on the candles in hand.")

        # --- High-volume levels (today's volume profile) ---
        st.write("**High-volume levels — today's volume profile**")
        _vp = indicators.get("volume_profile") or {}
        _vp_rows = []
        for _label, _value in (("POC", _vp.get("poc")), ("VAH", _vp.get("vah")), ("VAL", _vp.get("val"))):
            if isinstance(_value, (int, float)):
                _vp_rows.append({
                    "Level": _label,
                    "Price": f"{_value:,.1f}",
                    "Where": _kz_where(_value),
                    "Distance": _kz_dist(_value),
                })
        if _vp_rows:
            st.dataframe(_vp_rows, use_container_width=True, hide_index=True)
            if _vp.get("method"):
                st.caption(f"Volume profile: {_vp['method'].lower()} · {_vp.get('bars', 0)} M15 bars today.")
        else:
            st.caption("Volume profile unavailable — not enough of today's candles yet.")

        # --- Potential liquidity sweep zones ---
        st.write("**Potential liquidity sweep zones — nearest levels price could run to and sweep**")
        _sweep = []
        for _t in indicators.get("liquidity_targets") or []:
            _p = _t.get("price")
            if isinstance(_p, (int, float)):
                _sweep.append({"Level": _t.get("label"), "Price": _p, "Kind": "KILLZONE", "Session": _t.get("session") or "—"})
        for _k in indicators.get("key_levels") or []:
            if _k.get("kind") == "PREVIOUS HIGH/LOW":
                _p = _k.get("price")
                if isinstance(_p, (int, float)):
                    _sweep.append({"Level": _k.get("label"), "Price": _p, "Kind": "PREV HIGH/LOW", "Session": "—"})
        _above = sorted([r for r in _sweep if _kz_price is not None and r["Price"] > _kz_price], key=lambda r: r["Price"])[:3]
        _below = sorted([r for r in _sweep if _kz_price is not None and r["Price"] < _kz_price], key=lambda r: -r["Price"])[:3]
        _sweep_rows = []
        for _r in _above + _below:
            _sweep_rows.append({
                "Level": _r["Level"],
                "Price": f"{_r['Price']:,.1f}",
                "Where": "ABOVE" if _r["Price"] > _kz_price else "BELOW",
                "Distance": _kz_dist(_r["Price"]),
                "Kind": _r["Kind"],
                "Session": _r["Session"],
            })
        if _sweep_rows:
            st.dataframe(_sweep_rows, use_container_width=True, hide_index=True)
        else:
            st.caption("No sweep-zone levels in hand — killzone and previous high/low levels unavailable.")
        st.caption("Display only — these zones are not gates, votes or rules; the city never trades off them alone.")





    # ============================================================
    # INDICATORS — ANDY'S AIDS
    # ============================================================
    # Flow layout (columns + metrics + tables) so the panel can
    # never overlap another box. EMA cloud 20/50/50, daily volume
    # profile (POC / VAH / VAL), ICT killzone highs/lows, daily
    # pivots — each tower's own live OANDA candles.
    # ============================================================

    with st.expander("OPEN INDICATORS", expanded=False):

        _ema = indicators.get("ema") or {}
        _profile = indicators.get("volume_profile") or {}
        _pivots = indicators.get("pivots") or {}

        ind_col1, ind_col2, ind_col3, ind_col4 = st.columns(4)
        with ind_col1:
            st.metric(
                "EMA CLOUD 20/50/50",
                _ema.get("trend") or "—",
                f"EMA20 {_ema['fast']:,.1f}" if isinstance(_ema.get("fast"), (int, float)) else "—",
            )
        with ind_col2:
            st.metric(
                "POC (MOST VOLUME TODAY)",
                f"{_profile['poc']:,.1f}" if isinstance(_profile.get("poc"), (int, float)) else "—",
                _profile.get("method") or "",
            )
        with ind_col3:
            st.metric(
                "VALUE AREA",
                f"{_profile['val']:,.1f} – {_profile['vah']:,.1f}" if isinstance(_profile.get("val"), (int, float)) and isinstance(_profile.get("vah"), (int, float)) else "—",
                f"{_profile.get('bars', 0)} M15 bars today",
            )
        with ind_col4:
            st.metric(
                "DAILY PIVOT (PP)",
                f"{_pivots['pp']:,.1f}" if isinstance(_pivots.get("pp"), (int, float)) else "—",
                f"from {_pivots.get('source_date')}" if _pivots.get("source_date") else "",
            )

        st.caption(_ema.get("summary", ""))
        # EMA cloud flip — Andy's price-action-changing signal. Shown
        # as a banner, not buried in a table, when the cloud flipped
        # direction within the last 12 1H bars.
        _ema_flip = _ema.get("flip") or {}
        if _ema_flip.get("recent"):
            _flip_when = (
                "on the current 1H bar"
                if _ema_flip.get("bars_ago") == 0
                else f"{_ema_flip.get('bars_ago')} 1H bar(s) ago"
            )
            st.warning(
                f"⚠️ EMA CLOUD FLIP — price action changing: cloud flipped to "
                f"{_ema_flip.get('direction')} {_flip_when}."
            )
        # Double top / double bottom — Andy's reversal warning
        # (2026-12-03): two pushes to almost the same high/low, both
        # rejected, usually means price reverses in a big move. Shown
        # as a banner per pattern, with its level and neckline.
        _patterns = indicators.get("patterns") or {}
        _pattern_top = _patterns.get("top") or {}
        _pattern_bottom = _patterns.get("bottom") or {}
        if _pattern_top:
            st.warning(
                f"🔻 DOUBLE TOP {_pattern_top.get('status')} — "
                f"two pushes to {_pattern_top.get('level', 0):,.1f} "
                f"(neckline {_pattern_top.get('neckline', 0):,.1f}). "
                "Reversal warning: do not chase new LONGs into it."
            )
        if _pattern_bottom:
            st.success(
                f"🔺 DOUBLE BOTTOM {_pattern_bottom.get('status')} — "
                f"two pushes to {_pattern_bottom.get('level', 0):,.1f} "
                f"(neckline {_pattern_bottom.get('neckline', 0):,.1f}). "
                "Reversal warning: do not chase new SHORTs into it."
            )
        if not _pattern_top and not _pattern_bottom:
            st.caption(
                "Chart patterns: no double top or double bottom on the 1H "
                "— no equal highs/lows with a pullback between them in the "
                "last 72 bars."
            )
        # Session-open priority window — Andy's rule: the city mainly
        # watches during session opens, when volume usually comes in
        # the most. Flagged here during the first 60 minutes after an
        # open; outside the window the city still watches, and the
        # next open is shown so Andy knows what is coming.
        _session_open = indicators.get("session_open") or {}
        if _session_open.get("in_window"):
            st.success(
                f"🔥 SESSION OPEN — {_session_open.get('session')} open window "
                f"(first {_session_open.get('window_minutes', 60)} min after the open, "
                f"ends {_session_open.get('window_end', '')[11:16]} Brisbane): volume "
                "usually comes in most now — setups get extra War Council weight."
            )
        else:
            _next_open = str(_session_open.get("next_open") or "")
            _next_text = (
                f"Next session open: {_session_open.get('next_session')} "
                f"{_next_open[5:16].replace('T', ' ')} Brisbane."
                if _next_open else ""
            )
            st.caption(
                "Outside the session-open windows — the city is still watching, "
                f"just without the open-window extra weight. {_next_text}"
            )
        st.caption(_profile.get("summary", ""))
        st.caption(_pivots.get("summary", ""))
        st.caption(indicators.get("previous", {}).get("summary", ""))

        _kz = indicators.get("killzones") or []
        if _kz:
            with st.expander("OPEN ICT KILLZONES", expanded=False):
                st.write("**ICT Killzones — session high / low (price is usually drawn to these)**")
                st.dataframe(
                    [
                        {
                            "Session": z.get("name"),
                            "Window": z.get("window"),
                            "Status": z.get("status"),
                            "High": f"{z['high']:,.1f}" if isinstance(z.get("high"), (int, float)) else "—",
                            "Low": f"{z['low']:,.1f}" if isinstance(z.get("low"), (int, float)) else "—",
                            "Range": f"{z['range']:,.1f}" if isinstance(z.get("range"), (int, float)) else "—",
                        }
                        for z in _kz
                    ],
                    use_container_width=True,
                    hide_index=True,
                )

        _key_levels = indicators.get("key_levels") or []
        _magnets = []
        if blend_result:
            _magnet_map = blend_result.get("magnet_map") or {}
            _magnets = (_magnet_map.get("above") or []) + (_magnet_map.get("below") or [])
        if _key_levels or _magnets:
            with st.expander("OPEN KEY LEVELS", expanded=False):
                if _magnets:
                    st.write("**Blend magnets — Daily/4H pivots + PDH/PDL/PWH/PWL + session extremes (nearest first)**")
                    st.dataframe(
                        [
                            {
                                "Magnet": m.get("label"),
                                "Zone": f"{m['lower']:,.1f}–{m['upper']:,.1f}",
                                "Centre": f"{m['centre']:,.1f}",
                                "TF": m.get("timeframe"),
                                "Touches": m.get("touches"),
                                "Rank": m.get("rank"),
                                "Side": m.get("side"),
                                "Distance": f"{m.get('distance', 0):,.1f}",
                                "Structural": ", ".join(m.get("structural_labels") or []) or "—",
                            }
                            for m in _magnets
                        ],
                        use_container_width=True,
                        hide_index=True,
                    )
                if _key_levels:
                    st.write("**Key levels — daily pivots + POC / value area (entries validate against these; also targets)**")
                    st.dataframe(
                        [
                            {
                                "Level": k.get("label"),
                                "Price": f"{k['price']:,.1f}" if isinstance(k.get("price"), (int, float)) else "—",
                                "Kind": k.get("kind"),
                                "Use": k.get("use"),
                            }
                            for k in _key_levels
                        ],
                        use_container_width=True,
                        hide_index=True,
                    )

        _liq = indicators.get("liquidity_targets") or []
        if _liq:
            with st.expander("OPEN LIQUIDITY TARGETS", expanded=False):
                st.write("**Liquidity targets — killzone highs/lows, nearest first**")
                st.dataframe(
                    [
                        {
                            "Target": t.get("label"),
                            "Price": f"{t['price']:,.1f}" if isinstance(t.get("price"), (int, float)) else "—",
                            "Session": t.get("session"),
                            "Status": t.get("status"),
                        }
                        for t in _liq[:4]
                    ],
                    use_container_width=True,
                    hide_index=True,
                )


        # ============================================================
    # DEMO TRADING (PAPER)
    # ============================================================
    # Paper trades only — the city never places real orders. Every
    # plan the Final Decision approves is recorded in
    # the tower demo log and tracked to target (+R) or stop (-1R).
    # ============================================================



    # ============================================================
    # PENDING ORDERS — "TELL THE CITY WHEN TO TRADE" (2026-12-04)
    # ============================================================
    # Andy-directed orders at key levels: the city watches the
    # level and fills the paper trade when live price touches it.
    # Demo only — never a real order. Orders are never deleted:
    # FILLED and CANCELLED stay in the file as history.
    # ============================================================

    with st.expander("OPEN PENDING ORDERS", expanded=False):
        st.caption(
            "Tell the city when to trade: set a level and the city "
            "fills the paper trade the moment live price touches "
            "it — SHORT fills when price trades up to the level, "
            "LONG when it trades down to it. Demo only, never a "
            "real order. One open demo trade per tower at a time: "
            "if the tower is already in a trade, the fill waits."
        )
        if _pending_orders is None:
            st.info("Pending orders are unavailable right now — the tower is unaffected.")
        else:
            _po_path = PROJECT_ROOT / "data" / "pending_orders.json"
            _po_all = _pending_orders.load_orders(_po_path)
            _po_tower = _pending_orders.orders_for_symbol(
                _po_all, _demo_symbol
            )
            _po_pending = [
                o for o in _po_tower if o.get("status") == "PENDING"
            ]
            _po_done = [
                o for o in _po_tower if o.get("status") != "PENDING"
            ]

            for _filled in _pending_filled:
                _fo = _filled.get("order") or {}
                if _filled.get("status") == "filled":
                    st.success(
                        f"Pending order {_fo.get('id')} filled: "
                        f"{_fo.get('direction')} at "
                        f"{_fo.get('fill_price')} "
                        f"({_filled.get('trade_id')}, paper only)."
                    )

            _po_persist = _pending_orders.last_persist_status_orders(
                _po_path
            )
            if _po_persist.get("ok") is False:
                st.caption(
                    "⚠️ Pending orders NOT saved to GitHub yet "
                    f"({_po_persist.get('detail', 'push failed')}) — "
                    "saved locally, retrying next refresh."
                )

            if _po_pending:
                st.write("**Waiting at a level**")
                for _po in sorted(
                    _po_pending,
                    key=lambda o: str(o.get("created_at_utc") or ""),
                ):
                    _c1, _c2, _c3, _c4, _c5 = st.columns([1, 1, 1, 1, 1])
                    with _c1:
                        st.write(
                            f"**{_po.get('id')}** "
                            f"{_po.get('direction')}"
                        )
                    with _c2:
                        st.write(f"Entry {_po.get('entry'):,.2f}")
                    with _c3:
                        st.write(f"Stop {_po.get('stop'):,.2f}")
                    with _c4:
                        st.write(f"Target {_po.get('target'):,.2f}")
                    with _c5:
                        if st.button(
                            "Cancel",
                            key=f"cancel_po_{_po.get('id')}_{cfg['key']}",
                        ):
                            _ok, _why = _pending_orders.cancel_pending_order(
                                _po.get("id"), _po_path
                            )
                            if _ok:
                                st.rerun()
                            else:
                                st.error(f"Could not cancel: {_why}")
                    if _po.get("note"):
                        st.caption(f"Note: {_po.get('note')}")
            else:
                st.info("No pending orders for this tower yet.")

            if _po_done:
                st.write("**Filled / cancelled**")
                st.dataframe(
                    [
                        {
                            "ID": o.get("id"),
                            "Direction": o.get("direction"),
                            "Entry": o.get("entry"),
                            "Stop": o.get("stop"),
                            "Target": o.get("target"),
                            "Status": o.get("status"),
                            "Trade": o.get("trade_id") or "—",
                            "Fill price": o.get("fill_price") or "—",
                        }
                        for o in sorted(
                            _po_done,
                            key=lambda o: str(
                                o.get("updated_at_utc") or ""
                            ),
                            reverse=True,
                        )[:10]
                    ],
                    use_container_width=True,
                    hide_index=True,
                )

            with st.form(key=f"pending_order_form_{cfg['key']}"):
                st.write("**Add a pending order**")
                _f1, _f2 = st.columns(2)
                with _f1:
                    _new_direction = st.selectbox(
                        "Direction", ["SHORT", "LONG"]
                    )
                    _new_entry = st.number_input(
                        "Entry level",
                        min_value=0.0,
                        value=(
                            float(current_bid)
                            if isinstance(current_bid, (int, float))
                            else 0.0
                        ),
                        format="%.2f",
                    )
                with _f2:
                    _new_stop = st.number_input(
                        "Stop", min_value=0.0, value=0.0, format="%.2f"
                    )
                    _new_target = st.number_input(
                        "Target", min_value=0.0, value=0.0, format="%.2f"
                    )
                _new_note = st.text_input(
                    "Note (optional)",
                    value="",
                    placeholder="e.g. short the premium at the double-bottom neckline",
                )
                _add_po = st.form_submit_button("ADD PENDING ORDER")
                if _add_po:
                    _new_order, _why = _pending_orders.add_pending_order(
                        cfg["tower_name"],
                        _demo_symbol,
                        _new_direction,
                        _new_entry,
                        _new_stop,
                        _new_target,
                        called_by="Andy",
                        note=_new_note,
                        orders_path=_po_path,
                    )
                    if _new_order is None:
                        st.error(f"Order not added: {_why}")
                    else:
                        st.success(
                            f"Pending order {_new_order['id']} added: "
                            f"{_new_direction} at {_new_entry:,.2f} — "
                            "the city fills it when price touches "
                            "the level."
                        )
                        st.rerun()


    with st.expander("OPEN DEMO TRADING", expanded=False):

        st.caption(
            "Every plan the Final Decision approves is recorded as a demo "
            "trade and tracked against live price. This is the Stage 1 "
            "data-collection record — wins, losses and open trades are "
            "what gets tweaked for Stage 2."
        )

        # Persistent-log status: the log lives in the GitHub repo, so
        # it survives app sleeps and redeploys — but only once a
        # GitHub token is in Streamlit Secrets (GITHUB_TOKEN). Until
        # then the log is local-only and a redeploy can still wipe it.
        # A failed push is now shown, not hidden (2026-12-03 fix —
        # the Nasdaq SHORT at 23:01 was lost to a silent push failure).
        # Demo-log sync status (2026-12-04 fix): GitHub is the
        # source of truth. If the last sync failed, the table below
        # is the last known log (or empty after a failed first
        # sync) — never silently present it as current. The saved
        # record lives in the GitHub repo.
        _sync_status = _PERSISTENT_LOG_STATE.get("status", {}).get(
            cfg["demo_log"], {}
        )
        if str(_sync_status.get("status") or "") == "error":
            _sync_when = (
                _PERSISTENT_LOG_STATE.get("last_attempt_brisbane")
                or "?"
            )
            st.warning(
                "⚠️ DEMO LOG STALE — last sync failed "
                f"{_sync_when} Brisbane — showing last known log. "
                "The saved record lives in the GitHub repo; the "
                "table below is NOT verified current."
            )
        elif not _PERSISTENT_LOG_STATE.get("token"):
            st.caption(
                "⚠️ Demo log is local-only until a GitHub token "
                "(GITHUB_TOKEN) is added in Streamlit Secrets — "
                "trades recorded now can be lost on a redeploy."
            )
        elif _persist_status.get("ok") is False:
            st.caption(
                "⚠️ Demo log NOT saved to GitHub yet "
                f"({_persist_status.get('detail', 'push failed')}) — "
                "recorded locally, retrying next refresh. If the app "
                "restarts before it saves, this trade can be lost."
            )
        else:
            st.caption(
                "💾 Demo log saved to GitHub — survives app sleeps "
                "and redeploys."
            )

        demo_col1, demo_col2, demo_col3, demo_col4, demo_col5, demo_col6, demo_col7 = st.columns(7)
        with demo_col1:
            st.metric("TOTAL", demo_stats["total"])
        with demo_col2:
            st.metric("OPEN", demo_stats["open"])
        with demo_col3:
            st.metric("WINS", demo_stats["wins"])
        with demo_col4:
            st.metric("LOSSES", demo_stats["losses"])
        with demo_col5:
            st.metric("WIN RATE", f"{demo_stats['win_rate']}%" if demo_stats["win_rate"] is not None else "—")
        with demo_col6:
            st.metric("AVG R", f"{demo_stats['avg_r']}R" if demo_stats["avg_r"] is not None else "—")
        with demo_col7:
            st.metric("TOTAL R", f"{demo_stats['total_r']}R")

        if demo_recorded:
            if "GitHub push FAILED" in str(_demo_reason):
                st.warning(
                    f"New demo trade recorded: {demo_recorded} (paper "
                    f"only) — but {_demo_reason}."
                )
            else:
                st.success(
                    f"New demo trade recorded: {demo_recorded} "
                    "(paper only)."
                )

        for closed_trade in demo_closed:
            st.info(
                f"Demo trade {closed_trade['trade_id']} closed: "
                f"{closed_trade['status']} "
                f"({closed_trade['outcome_r']}R, "
                f"{closed_trade['close_reason']})."
            )

        if demo_stats["open_trades"]:
            st.write("**Open demo trades**")
            st.dataframe(
                [
                    {
                        "ID": t.get("trade_id"),
                        "Opened": t.get("opened_at_brisbane", "")[:16],
                        "Direction": t.get("direction"),
                        "Setup": t.get("setup_type"),
                        "Entry": t.get("entry"),
                        "Stop": t.get("stop"),
                        "Target": t.get("target"),
                        "Current R": t.get("current_r"),
                        "Source": t.get("source"),
                    }
                    for t in demo_stats["open_trades"]
                ],
                use_container_width=True,
                hide_index=True,
            )

        if demo_stats["recent_trades"]:
            with st.expander(f"OPEN DEMO TRADE LOG ({cfg['demo_log_label']})"):
                st.dataframe(
                    [
                        {
                            "ID": t.get("trade_id"),
                            "Opened": t.get("opened_at_brisbane", "")[:16],
                            "Direction": t.get("direction"),
                            "Setup": t.get("setup_type"),
                            "Entry": t.get("entry"),
                            "Stop": t.get("stop"),
                            "Target": t.get("target"),
                            "Status": t.get("status"),
                            "R": t.get("outcome_r"),
                            "Reason": t.get("close_reason"),
                            "Source": t.get("source"),
                        }
                        for t in demo_stats["recent_trades"]
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
        else:
            st.info("No demo trades recorded yet — one is recorded automatically when the Final Decision approves a plan.")


    # ============================================================
    # LIVE SCENARIO SUMMARY
    # ============================================================

    with st.expander("OPEN LIVE MARKET INTELLIGENCE", expanded=False):
        s1, s2, s3, s4 = st.columns(4)
        with s1:
            st.metric("BID", f"{current_bid:,.1f}" if isinstance(current_bid, (int, float)) else "—")
        with s2:
            st.metric("ASK", f"{current_ask:,.1f}" if isinstance(current_ask, (int, float)) else "—")
        with s3:
            st.metric("SPREAD", f"{spread:,.1f}" if isinstance(spread, (int, float)) else "—")
        with s4:
            st.metric("LOOK-AHEAD", len(look_ahead_scenarios))

        if _price_stale:
            st.warning(
                "⚠️ PRICE LOOKS STALE — bid moved >2% since the last "
                "check; verify against the live feed before acting."
            )

        st.write("**Trend Alignment Gate**")
        st.json(trend_gate)

        st.write("**M30 / M15 Reaction**")
        st.json({
            "M30": reaction_m30,
            "M15": reaction_m15,
            "alignment": reaction_alignment,
            "best_reaction": best_reaction,
        })

        if look_ahead_scenarios:
            st.write("**Top Look-Ahead Scenarios**")
            st.dataframe(
                [
                    {
                        "Direction": x.get("direction"),
                        "Timeframe": x.get("timeframe"),
                        "Entry": x.get("entry"),
                        "SL": x.get("stop"),
                        "TP": x.get("target"),
                        "RR": x.get("projected_rr", x.get("risk_reward")),
                        "Quality": x.get("quality_score"),
                        "Detected": x.get("detected"),
                    }
                    for x in look_ahead_scenarios[:10]
                ],
                use_container_width=True,
                hide_index=True,
            )


    # ============================================================
    # HISTORICAL MEMORY CONTROL
    # ============================================================
    with st.expander("OPEN HISTORICAL MEMORY", expanded=False):

        memory_col1, memory_col2, memory_col3, memory_col4 = st.columns([2.5, 1, 1, 1])
        with memory_col1:
            uploaded_history = st.file_uploader(
                "LOAD HISTORICAL TRADES",
                type=["csv"],
                help="Add record_status=VERIFIED only when the trade/outcome is genuinely verified. Study cases remain non-statistical.",
                key=f"historical_trade_uploader_{cfg['key']}",
            )
            if uploaded_history is not None:
                upload_signature = f"{uploaded_history.name}:{len(uploaded_history.getvalue())}"
                if st.session_state.get("history_upload_signature") != upload_signature:
                    try:
                        count = save_uploaded_history(uploaded_history)
                        st.session_state["history_upload_signature"] = upload_signature
                        st.success(f"Historical memory loaded: {count} records. Reloading Council memory…")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Could not load historical CSV: {exc}")

        with memory_col2:
            st.metric("TOTAL", len(historical_trades))
        with memory_col3:
            st.metric("VERIFIED", len(verified_records))
        with memory_col4:
            st.metric("STUDY", len(study_records))

        stat1, stat2, stat3, stat4, stat5 = st.columns(5)
        with stat1:
            st.metric("VERIFIED WINS", verified_wins)
        with stat2:
            st.metric("VERIFIED LOSSES", verified_losses)
        with stat3:
            st.metric("VERIFIED WIN RATE", f"{verified_win_rate}%" if verified_win_rate is not None else "—")
        with stat4:
            st.metric("VERIFIED AVG R", f"{verified_avg_r}R" if verified_avg_r is not None else "—")
        with stat5:
            st.metric("SIMILAR SETUPS", match_sample)

        if memory_matches:
            with st.expander("OPEN HISTORICAL MATCHES"):
                display_rows = []
                for row in memory_matches[:15]:
                    display_rows.append({
                        "Date": row.get("date", ""),
                        "Evidence": evidence_label(row),
                        "Direction": row.get("direction", ""),
                        "Outcome": row.get("outcome", ""),
                        "R": row.get("r", ""),
                        "Similarity": f"{row.get('similarity', 0)}%",
                        "Setup": row.get("setup_type", ""),
                    })
                st.dataframe(display_rows, use_container_width=True, hide_index=True)
        else:
            st.info("No historical records are similar enough to the current setup yet.")

        if verified_matches:
            st.success(
                f"Verified evidence for this setup: {verified_matches} comparable records · "
                f"{match_win_rate}% win rate · "
                f"average {avg_match_r}R."
            )
        elif match_sample:
            st.warning(
                f"{match_sample} similar historical records found, but none are explicitly marked VERIFIED. "
                "No historical win rate is being calculated from them."
            )
        else:
            st.info(
                "Historical memory is online but has no comparable records. "
                "The Journal will not manufacture historical statistics."
            )


        with st.expander("HISTORICAL CSV FORMAT"):
            st.code(
                "date,direction,outcome,r,setup_type,htf_bias,zone_type,liquidity_sweep,displacement,fvg,fvg_retest,record_status,source\n"
                "2026-01-15,LONG,WIN,3.0,LIQUIDITY_SWEEP,BULLISH,DEMAND,BULLISH_SWEEP,VERY_STRONG,BULLISH_FVG,NONE,VERIFIED,TradingView trade export",
                language="csv",
            )


    # ============================================================
    # LEARNING FROM TRADE HISTORY
    # ============================================================
    # Recorded learning only (Andy, 2026-12-03): the city studies
    # trade histories — his manual trades and histories shared by
    # other traders — and displays what they teach. Nothing learned
    # here becomes a rule, gate or veto, and the War Council never
    # reads this section for a vote. Demo (paper) trades are the
    # city's own history and are never included in these stats.

    with st.expander("OPEN LEARNING FROM TRADE HISTORY", expanded=False):

        st.caption(
            "What past trades teach about setups — not a rule, not a gate. "
            "Win rates are only shown once at least 5 decided trades exist; "
            "until then the sample size is shown instead. "
            "Demo (paper) trades are never counted here."
        )

        _history = None
        _history_stats = None
        if load_all_histories is not None:
            try:
                _history = load_all_histories(PROJECT_ROOT)
                _history_stats = analyze_histories(_history["records"])
            except Exception:
                _history = None
                _history_stats = None

        if _history is None or _history_stats is None:
            st.info("Trade-history learning is unavailable right now — the tower is unaffected.")
        else:
            _tower_family = normalise_symbol(cfg["symbol"]) if normalise_symbol else cfg["symbol"]
            _tower_records = [r for r in _history["records"] if r["symbol_family"] == _tower_family]
            _tower_stats = analyze_histories(_tower_records) if _tower_records else None
            _overall = _history_stats["overall"]

            _learn1, _learn2, _learn3, _learn4 = st.columns(4)
            with _learn1:
                st.metric("TOTAL RECORDS", _overall["n"])
            with _learn2:
                st.metric("WITH OUTCOME", _overall["decided"])
            with _learn3:
                st.metric(
                    "WIN RATE (ALL)",
                    f"{_overall['win_rate']}%" if _overall["win_rate"] is not None else "—",
                    help=f"Decided trades: {_overall['decided']} (need 5+ for a rate)",
                )
            with _learn4:
                st.metric(
                    "AVG R (ALL)",
                    f"{_overall['avg_r']}R" if _overall["avg_r"] is not None else "—",
                    help=f"Trades with R recorded: {_overall['avg_r_n']}",
                )

            if _tower_stats is not None:
                _ts = _tower_stats["overall"]
                _ts_wr = f"{_ts['win_rate']}%" if _ts["win_rate"] is not None else "— (too few decided)"
                _ts_r = f"{_ts['avg_r']}R (n={_ts['avg_r_n']})" if _ts["avg_r"] is not None else "—"
                st.write(
                    f"**{cfg['symbol']} in this library:** {_ts['n']} record(s) · "
                    f"{_ts['decided']} decided · win rate {_ts_wr} · avg R {_ts_r}"
                )
                _tag_rows = []
                for _tag, _tstat in _tower_stats["by_setup_tag"].items():
                    _tag_rows.append({
                        "Setup pattern": _tag,
                        "Trades": _tstat["n"],
                        "Decided": _tstat["decided"],
                        "Win rate": f"{_tstat['win_rate']}%" if _tstat["win_rate"] is not None else "—",
                        "Avg R": f"{_tstat['avg_r']}R" if _tstat["avg_r"] is not None else "—",
                    })
                if _tag_rows:
                    st.write("**Setup patterns — this tower's symbol**")
                    st.dataframe(_tag_rows, use_container_width=True, hide_index=True)
                _sess_rows = []
                for _sess, _sstat in _tower_stats["by_session"].items():
                    _sess_rows.append({
                        "Session": _sess,
                        "Trades": _sstat["n"],
                        "Decided": _sstat["decided"],
                        "Win rate": f"{_sstat['win_rate']}%" if _sstat["win_rate"] is not None else "—",
                        "Avg R": f"{_sstat['avg_r']}R" if _sstat["avg_r"] is not None else "—",
                    })
                if _sess_rows:
                    st.write("**By session — this tower's symbol**")
                    st.dataframe(_sess_rows, use_container_width=True, hide_index=True)
            else:
                st.info(f"No {_tower_family} trades in the history library yet — learning for this tower is setup patterns from other symbols only.")

            if _history_stats["target_levels"]:
                _levels = ", ".join(
                    f"{item['level']} (×{item['n']})" for item in _history_stats["target_levels"]
                )
                st.write(f"**Most common targets:** {_levels}")

            for _gap in _history["gaps"]:
                st.warning(_gap)

            _source_line = " · ".join(
                f"{name}: {count}" for name, count in _history["sources"].items()
            )
            st.caption(
                f"Sources — {_source_line}. "
                "Add more with the template (data/trade_history_template.csv) "
                "in data/trade_histories/. Demo trades are never included."
            )
            if _history["errors"]:
                with st.expander("IMPORT NOTES"):
                    for _err in _history["errors"]:
                        st.write(f"- {_err}")


    # ============================================================
    # LIVE SYSTEM STRIP
    # ============================================================

    st.markdown("<br>", unsafe_allow_html=True)

    c1, c2, c3, c4, c5 = st.columns(5)

    with c1:
        st.markdown(
            f"""
            <div class="info-card">
                <div class="info-label">Market</div>
                <div class="info-value">{snapshot.get("market")}</div>
                <div class="info-detail">Current price {current_price}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with c2:
        st.markdown(
            f"""
            <div class="info-card">
                <div class="info-label">4H Tower</div>
                <div class="info-value">{four_hour.get("bias")}</div>
                <div class="info-detail">{four_hour.get("confidence")}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with c3:
        st.markdown(
            f"""
            <div class="info-card">
                <div class="info-label">1H Tower</div>
                <div class="info-value">{one_hour.get("bias")}</div>
                <div class="info-detail">{one_hour.get("confidence")}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with c4:
        st.markdown(
            f"""
            <div class="info-card">
                <div class="info-label">15M Tower</div>
                <div class="info-value">{fifteen_minute.get("bias")}</div>
                <div class="info-detail">{fifteen_minute.get("confidence")}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with c5:
        st.markdown(
            f"""
            <div class="info-card">
                <div class="info-label">War Council</div>
                <div class="info-value">{action}</div>
                <div class="info-detail">{setup_type or "NO SETUP"}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )


    # ============================================================
    # EVIDENCE
    # ============================================================

    with st.expander("OPEN THE WAR COUNCIL DATA"):

        st.json(setup)


    with st.expander("OPEN COMPLETE BACKEND DIAGNOSTICS", expanded=False):
        st.json({
            "live_market": city_data.get("live_market"),
            "trend_gate": city_data.get("trend_gate"),
            "look_ahead": city_data.get("look_ahead"),
            "execution_analysis": city_data.get("execution_analysis"),
            "final_decision": city_data.get("final_decision"),
            "frontend_trade_state": city_data.get("frontend_trade_state"),
        })

    st.caption(
        f"MORDOR V5 · living 3D command centre · {cfg['market']} · "
        "Look-Ahead is scenario preparation only · no live orders · the machines observe, the rules decide."
    )


# ============================================================
# TWO TOWERS — ONE APP
# ============================================================
# One Streamlit app, two towers: the Nasdaq tower (US100) and the
# gold tower (XAU/USD). Each tab runs the full pipeline for its own
# instrument on its own OANDA feed; both towers share one OANDA
# practice token. No Twelve Data anywhere (Andy's call 2026-12-03).
# ============================================================

from data import gold_source as _gold_source
from data import nasdaq_source as _nasdaq_source

NASDAQ_TOWER = {
    "key": "nasdaq",
    "market": "US100",
    "symbol": "US100",
    "mt5_symbol": "NAS100.a",
    "live_label": "US100",
    "tower_name": "NASDAQ TOWER",
    "tower_sub": "US100 · E-mini Nasdaq 100 · OANDA live",
    "tower_spire": "NASDAQ TOWER · US100",
    "lava_accent": "0xff7335",
    "lava_accent_hex": "#ff7335",
    "zone_buffer": 25,
    "key_level_buffer": 10,
    "key_level_guard_points": 100,
    "look_ahead_stop_buffer": 3.0,
    "look_ahead_tp_buffer": 2.0,
    "fvg_strong_min": 50,
    "fvg_medium_min": 20,
    "demo_log": "demo_trades.csv",
    "demo_log_label": "data/demo_trades.csv",
    "get_market_snapshot": _nasdaq_source.get_market_snapshot,
    "get_active_source_label": _nasdaq_source.get_active_source_label,
    "get_demo_source": _nasdaq_source.get_demo_source,
}

GOLD_TOWER = {
    "key": "gold",
    "market": "XAU/USD",
    "symbol": "XAU/USD",
    "mt5_symbol": "XAUUSD",
    "live_label": "XAU/USD",
    "tower_name": "GOLD TOWER",
    "tower_sub": "XAU/USD · Spot gold · OANDA live",
    "tower_spire": "GOLD TOWER · XAU/USD",
    "lava_accent": "0xffb51f",
    "lava_accent_hex": "#ffb51f",
    "zone_buffer": 3.7,
    "key_level_buffer": 1.5,
    "key_level_guard_points": 15,
    "look_ahead_stop_buffer": 0.44,
    "look_ahead_tp_buffer": 0.30,
    "fvg_strong_min": 7.4,
    "fvg_medium_min": 3.0,
    "demo_log": "demo_trades_xauusd.csv",
    "demo_log_label": "data/demo_trades_xauusd.csv",
    "get_market_snapshot": _gold_source.get_market_snapshot,
    "get_active_source_label": _gold_source.get_active_source_label,
    "get_demo_source": _gold_source.get_demo_source,
}

def render_journal():
    """Render the weekly trading journal tab (shared, not per-tower).

    Reads JOURNAL.md from the repo root and renders it in the app so
    Andy can read the journal from his phone. The Saturday coaching
    review appends a new entry to this file (and to the same journal
    as a document in Muse) each week — entries are appended, never
    rewritten. Read-only here: the app never edits the journal.
    """
    st.markdown("### 📖 WEEKLY JOURNAL · EVERY DEMO TRADE, BROKEN DOWN TOGETHER")
    st.caption(
        "The shared record for the Saturday-morning sit-down (~08:20 Brisbane, "
        "after the Friday New York close). Demo / paper trading only — "
        "nothing here is a live trade. New entries are appended weekly; "
        "earlier weeks are never rewritten."
    )
    _journal_path = PROJECT_ROOT / "JOURNAL.md"
    try:
        _journal_text = _journal_path.read_text(encoding="utf-8")
    except Exception:
        st.warning("Journal file (JOURNAL.md) could not be read right now — try reloading the app.")
        return
    st.markdown(_journal_text)


_tab_nasdaq, _tab_gold, _tab_journal = st.tabs(["NASDAQ TOWER · US100", "GOLD TOWER · XAU/USD", "📖 JOURNAL"])
with _tab_nasdaq:
    render_tower(NASDAQ_TOWER)
with _tab_gold:
    render_tower(GOLD_TOWER)
with _tab_journal:
    render_journal()
