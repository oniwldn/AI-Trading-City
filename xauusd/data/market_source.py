# AI Trading City — market data source abstraction
#
# One front door for market data, so the engines never care where the
# candles came from. Sources:
#
#   "oanda"      — OANDA v20 practice API, XAU_USD Gold/USD (PRIMARY
#                  for this gold agent since 2026-12-03, when Andy
#                  chose to move gold to OANDA too so both agents run
#                  on OANDA). Real-time practice candles, real spread.
#                  Needs OANDA_API_TOKEN (same practice token as the
#                  Nasdaq agent).
#   "twelvedata" — Twelve Data cloud API, XAU/USD Gold Spot (FALLBACK
#                  since 2026-12-03; was primary before that).
#                  Needs TWELVE_DATA_API_KEY.
#   "mt5"        — Pepperstone MT5 terminal, XAUUSD (optional,
#                  Windows only; needs the MT5 terminal running).
#   "simulated"  — fixed simulated candles (testing only, never live).
#
# Selection: MARKET_DATA_SOURCE env var ("auto" by default).
#   auto: OANDA when OANDA_API_TOKEN is set, else Twelve Data when
#         TWELVE_DATA_API_KEY is set, else MT5 when MetaTrader5 is
#         importable, else no source (market-closed).
#   NOTE: there is no iTick source here — iTick feeds NQ1! only, and
#   this is the separate gold agent (see ../repo for NQ1!).
#   NOTE: "auto" deliberately never falls back to "simulated" — the
#   dashboard must never present the fixed test scenario as live data.
#   Simulated is only used when explicitly requested, or by main.py,
#   which imports data/market_data.py directly.
#
# Every source returns the same snapshot shape (market, symbol,
# source, timestamp_utc, current_price{bid,ask,spread}, Daily / 4H /
# 1H / M30 / M15 / 5M candle lists, oldest first) or None when no
# live data is available. No source ever invents prices.

import os

# Short display labels for the dashboard status strip.
SOURCE_LABELS = {
    "oanda": "OANDA XAU/USD",
    "twelvedata": "TWELVE DATA XAU/USD",
    "mt5": "MT5",
    "simulated": "SIMULATED",
}

# Demo-trade log source values (execution/demo_trader.py).
DEMO_SOURCES = {
    "oanda": "LIVE_OANDA_XAUUSD",
    "twelvedata": "LIVE_TWELVE_DATA_XAUUSD",
    "mt5": "LIVE_MT5",
    "simulated": "SIMULATED",
}

_LAST_SOURCE = None


def resolve_source(requested=None):
    """
    Resolve which source to use. `requested` overrides the env var.
    Returns "oanda" / "twelvedata" / "mt5" / "simulated" / None.
    """
    name = (requested or os.environ.get("MARKET_DATA_SOURCE", "auto")).strip().lower()

    if name in ("oanda", "oanda_xauusd", "xauusd_oanda"):
        return "oanda"
    if name in ("twelvedata", "twelve_data", "twelve-data", "xauusd", "xau/usd", "gold"):
        return "twelvedata"
    if name == "mt5":
        return "mt5"
    if name == "simulated":
        return "simulated"
    if name not in ("auto", ""):
        print(f"UNKNOWN MARKET_DATA_SOURCE {name!r} — treating as auto.")
        name = "auto"

    # auto: OANDA XAU/USD first, then Twelve Data, then MT5, then
    # nothing (never simulated).
    if os.environ.get("OANDA_API_TOKEN"):
        return "oanda"
    if os.environ.get("TWELVE_DATA_API_KEY"):
        return "twelvedata"
    try:
        import MetaTrader5  # noqa: F401 — Windows-only; import test only
        return "mt5"
    except ImportError:
        return None


def get_active_source(requested=None):
    """The source key that would be used right now (may be None)."""
    return resolve_source(requested)


def get_active_source_label(requested=None):
    """Short display label, e.g. "TWELVE DATA" (or "NONE")."""
    source = resolve_source(requested)
    return SOURCE_LABELS.get(source, "NONE")


def get_demo_source(requested=None):
    """Demo-trade log source value for the active source."""
    source = _LAST_SOURCE or resolve_source(requested)
    return DEMO_SOURCES.get(source, "LIVE")


def get_market_snapshot(source=None):
    """
    Fetch a market snapshot from the resolved source.

    Returns the snapshot dict, or None when no live data is available
    (dashboard: market-closed mode). Records which source served it so
    get_demo_source() labels demo trades correctly.
    """
    global _LAST_SOURCE

    resolved = resolve_source(source)
    _LAST_SOURCE = resolved

    if resolved == "oanda":
        from data.oanda_xauusd import get_market_snapshot as fetch

        return fetch()
    if resolved == "twelvedata":
        from data.twelve_data import get_market_snapshot as fetch

        return fetch()
    if resolved == "mt5":
        from data.mt5_market_data import get_market_snapshot as fetch

        return fetch()
    if resolved == "simulated":
        from data.market_data import get_market_snapshot as fetch

        return fetch()

    print("NO MARKET DATA SOURCE AVAILABLE")
    print("Set OANDA_API_TOKEN for the OANDA XAU/USD feed, or")
    print("TWELVE_DATA_API_KEY for the Twelve Data XAU/USD feed, or run")
    print("MT5 on Windows. Market-closed mode until a source is available.")
    return None


if __name__ == "__main__":
    print("Active source:", get_active_source())
    snapshot = get_market_snapshot()
    if snapshot is None:
        print("NO MARKET SNAPSHOT AVAILABLE")
    else:
        print(f"Market: {snapshot['market']}  Symbol: {snapshot['symbol']}")
        print(f"Source: {snapshot['source']}")
        print(f"Bid:    {snapshot['current_price']['bid']}")
