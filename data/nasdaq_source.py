# AI Trading City — Nasdaq tower market data source (combined app)
#
# OANDA ONLY — no iTick/Yahoo hybrid, no Twelve Data fallback, by
# Andy's call 2026-12-03. The Nasdaq tower runs on OANDA v20
# practice NAS100_USD ("US Nas 100"). If OANDA has no data, the
# tower shows MARKET CLOSED — it never invents prices and never
# falls back to another feed.
#
# (The backend market_source.py auto chain — OANDA, then iTick/Yahoo,
# then Twelve Data QQQ — still exists for main.py and local runs.
# The combined dashboard deliberately does not use it.)
#
# Same snapshot shape as data/market_source.py (market, symbol,
# source, timestamp_utc, current_price{bid,ask,spread}, Daily / 4H /
# 1H / M30 / M15 / 5M candle lists, oldest first) or None.

import os

SOURCE_LABELS = {
    "oanda": "OANDA US100",
}

DEMO_SOURCES = {
    "oanda": "LIVE_OANDA_US100",
}

_LAST_SOURCE = None


def resolve_source(requested=None):
    """Resolve which source to use. Returns "oanda" or None."""
    name = (requested or os.environ.get("NASDAQ_MARKET_DATA_SOURCE", "auto")).strip().lower()
    if name in ("oanda", "oanda_us100", "us100", "nas100", "nas100_usd"):
        return "oanda"
    if name not in ("auto", ""):
        print(f"UNKNOWN NASDAQ_MARKET_DATA_SOURCE {name!r} — treating as auto.")
        name = "auto"
    if os.environ.get("OANDA_API_TOKEN"):
        return "oanda"
    return None


def get_active_source(requested=None):
    """The source key that would be used right now (may be None)."""
    return resolve_source(requested)


def get_active_source_label(requested=None):
    """Short display label, e.g. "OANDA US100" (or "NONE")."""
    source = resolve_source(requested)
    return SOURCE_LABELS.get(source, "NONE")


def get_demo_source(requested=None):
    """Demo-trade log source value for the active source."""
    source = _LAST_SOURCE or resolve_source(requested)
    return DEMO_SOURCES.get(source, "LIVE")


def get_market_snapshot(source=None):
    """
    Fetch a market snapshot from OANDA NAS100_USD.

    Returns the snapshot dict, or None when no live data is available
    (dashboard: market-closed mode). Records which source served it so
    get_demo_source() labels demo trades correctly.
    """
    global _LAST_SOURCE

    resolved = resolve_source(source)
    _LAST_SOURCE = resolved

    if resolved == "oanda":
        from data.oanda_us100 import get_market_snapshot as fetch

        return fetch()

    print("NO MARKET DATA SOURCE AVAILABLE FOR US100")
    print("Set OANDA_API_TOKEN for the US100 live feed.")
    print("Market-closed mode until a source is available.")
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
