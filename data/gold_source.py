# AI Trading City — gold tower market data source (combined app)
#
# OANDA ONLY — no Twelve Data fallback, by Andy's call 2026-12-03.
# The gold tower runs on OANDA v20 practice XAU_USD ("Gold/USD"),
# same practice token as the Nasdaq tower (OANDA_API_TOKEN).
# If OANDA has no data, the tower shows MARKET CLOSED — it never
# invents prices and never falls back to another feed.
#
# Same snapshot shape as data/market_source.py (market, symbol,
# source, timestamp_utc, current_price{bid,ask,spread}, Daily / 4H /
# 1H / M30 / M15 / 5M candle lists, oldest first) or None.

import os

SOURCE_LABELS = {
    "oanda": "OANDA XAU/USD",
}

DEMO_SOURCES = {
    "oanda": "LIVE_OANDA_XAUUSD",
}

_LAST_SOURCE = None


def resolve_source(requested=None):
    """Resolve which source to use. Returns "oanda" or None."""
    name = (requested or os.environ.get("GOLD_MARKET_DATA_SOURCE", "auto")).strip().lower()
    if name in ("oanda", "oanda_xauusd", "xauusd", "xau/usd", "gold"):
        return "oanda"
    if name not in ("auto", ""):
        print(f"UNKNOWN GOLD_MARKET_DATA_SOURCE {name!r} — treating as auto.")
        name = "auto"
    if os.environ.get("OANDA_API_TOKEN"):
        return "oanda"
    return None


def get_active_source(requested=None):
    """The source key that would be used right now (may be None)."""
    return resolve_source(requested)


def get_active_source_label(requested=None):
    """Short display label, e.g. "OANDA XAU/USD" (or "NONE")."""
    source = resolve_source(requested)
    return SOURCE_LABELS.get(source, "NONE")


def get_demo_source(requested=None):
    """Demo-trade log source value for the active source."""
    source = _LAST_SOURCE or resolve_source(requested)
    return DEMO_SOURCES.get(source, "LIVE")


def get_market_snapshot(source=None):
    """
    Fetch a market snapshot from OANDA XAU_USD.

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

    print("NO MARKET DATA SOURCE AVAILABLE FOR GOLD")
    print("Set OANDA_API_TOKEN for the XAU/USD live feed.")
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
