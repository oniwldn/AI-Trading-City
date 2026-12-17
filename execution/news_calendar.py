"""High-impact economic calendar — display-only news awareness.

Source: Forex Factory's weekly calendar XML, served from its CDN host
``https://nfs.faireconomy.media/ff_calendar_thisweek.xml`` (the
forexfactory.com host itself is Cloudflare-blocked from this server, and
the cdn-nfs host does not answer — verified live 2026-12-04). The feed is
free and needs no API key.

Feed facts (verified live against the file):
- One XML document for the current week (Sun–Sat), ~100 events.
- Each event carries title, country, date (MM-DD-YYYY), time (e.g.
  "1:30pm"), impact (High/Medium/Low), forecast, previous, url.
- Times are UTC: the 4 Dec 2026 Non-Farm Payrolls entry reads 1:30pm,
  which is 8:30am US Eastern — the real release time. All times are
  converted to Australia/Brisbane for display (UTC+10, no DST).
- Only high-impact USD events are shown. No events, forecasts or times
  are ever invented: if the feed cannot be fetched, the module falls
  back to the in-repo cache (< 1h old), then to the manual file
  ``data/news_events.csv``, and otherwise reports the feed as
  unavailable. Stale data is never presented as current.

Display-only: nothing in this module touches a trading rule, gate,
vote, entry or stop. Whether the city should avoid trading into news
is a separate decision for Andy (Saturday review), not this module.
"""

from __future__ import annotations

import csv
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover - very old Python
    ZoneInfo = None

FEED_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.xml"
FEED_TIMEOUT_SECONDS = 10
CACHE_TTL_SECONDS = 30 * 60          # refetch at most every 30 minutes
STALE_AFTER_SECONDS = 60 * 60        # cache older than this is not trusted
BRISBANE_TZ = ZoneInfo("Australia/Brisbane") if ZoneInfo is not None else timezone(timedelta(hours=10))

# In-process cache: {events, fetched_at (epoch), source}. Shared across
# Streamlit sessions in the same process, so renders do not hammer the
# feed. Never written to disk by this module.
_CACHE: dict = {"events": [], "fetched_at": 0.0, "source": "unavailable"}


def _parse_event_time(date_text: str, time_text: str):
    """Parse a feed date+time pair into an aware UTC datetime.

    Date is MM-DD-YYYY, time is e.g. "1:30pm" / "10:15am" (UTC).
    Returns None when there is no precise time (all-day / tentative
    entries), so they are never shown as timed events.
    """
    if not date_text or not time_text:
        return None
    cleaned = time_text.strip().lower()
    if not cleaned or cleaned in ("all day", "tentative", "tba"):
        return None
    try:
        naive = datetime.strptime(f"{date_text.strip()} {cleaned}", "%m-%d-%Y %I:%M%p")
    except ValueError:
        return None
    return naive.replace(tzinfo=timezone.utc)


def parse_calendar_xml(xml_text: str) -> list:
    """Parse Forex Factory weekly-calendar XML into event dicts."""
    events = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return events
    for node in root.findall("event"):
        title = (node.findtext("title") or "").strip()
        country = (node.findtext("country") or "").strip()
        impact = (node.findtext("impact") or "").strip()
        when_utc = _parse_event_time(node.findtext("date") or "", node.findtext("time") or "")
        if not title or when_utc is None:
            continue
        events.append({
            "title": title,
            "country": country,
            "impact": impact,
            "when_utc": when_utc,
            "when_brisbane": when_utc.astimezone(BRISBANE_TZ),
            "forecast": (node.findtext("forecast") or "").strip(),
            "previous": (node.findtext("previous") or "").strip(),
            "url": (node.findtext("url") or "").strip(),
        })
    events.sort(key=lambda e: e["when_utc"])
    return events


def fetch_calendar_xml(url: str = FEED_URL, timeout: int = FEED_TIMEOUT_SECONDS) -> str | None:
    """Fetch the weekly calendar XML. Returns the raw text or None."""
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if response.status != 200:
                return None
            return response.read().decode("utf-8", errors="replace")
    except Exception:
        return None


def load_manual_events(project_root) -> list:
    """Read the manual fallback file data/news_events.csv.

    Columns: title,country,date,time,impact,forecast,previous
    date is YYYY-MM-DD, time is HH:MM 24-hour UTC. Only rows with a
    parseable time and a title are kept. This file is the fallback
    when the feed is down — it is maintained by hand, never auto-filled.
    """
    path = Path(project_root) / "data" / "news_events.csv"
    events = []
    try:
        with open(path, newline="", encoding="utf-8") as handle:
            # Skip comment lines: the commented example row was
            # being parsed as a real event (stale CPI 10 Dec was
            # that example, not a maintained calendar -- 17 Dec).
            rows = [line for line in handle
                    if not line.lstrip().startswith("#")]
            for row in csv.DictReader(rows):
                title = (row.get("title") or "").strip()
                when_text = f"{(row.get('date') or '').strip()} {(row.get('time') or '').strip()}"
                try:
                    naive = datetime.strptime(when_text, "%Y-%m-%d %H:%M")
                except ValueError:
                    continue
                if not title:
                    continue
                when_utc = naive.replace(tzinfo=timezone.utc)
                events.append({
                    "title": title,
                    "country": (row.get("country") or "").strip(),
                    "impact": (row.get("impact") or "").strip(),
                    "when_utc": when_utc,
                    "when_brisbane": when_utc.astimezone(BRISBANE_TZ),
                    "forecast": (row.get("forecast") or "").strip(),
                    "previous": (row.get("previous") or "").strip(),
                    "url": "",
                })
    except (OSError, ValueError):
        return []
    events.sort(key=lambda e: e["when_utc"])
    return events


def high_impact_usd(events: list) -> list:
    """Keep high-impact USD events only — no medium/low clutter."""
    return [e for e in events if e.get("impact") == "High" and e.get("country") == "USD"]


def get_high_impact_events(project_root, now: datetime | None = None) -> dict:
    """Return the high-impact USD calendar with provenance.

    Returns {"events", "source", "fetched_at", "stale"} where source is
    one of "feed" / "feed-cache" / "manual" / "unavailable" and stale is
    True when the data is older than STALE_AFTER_SECONDS. The cache is
    refreshed at most every CACHE_TTL_SECONDS; a failed fetch serves
    the cache while it is fresh, then the manual file.
    """
    now = now or datetime.now(timezone.utc)
    now_epoch = now.timestamp()
    if now_epoch - _CACHE["fetched_at"] < CACHE_TTL_SECONDS and _CACHE["events"]:
        return {
            "events": high_impact_usd(_CACHE["events"]),
            "source": _CACHE["source"],
            "fetched_at": _CACHE["fetched_at"],
            "stale": now_epoch - _CACHE["fetched_at"] > STALE_AFTER_SECONDS,
        }

    xml_text = fetch_calendar_xml()
    if xml_text:
        events = parse_calendar_xml(xml_text)
        _CACHE["events"] = events
        _CACHE["fetched_at"] = now_epoch
        _CACHE["source"] = "feed"
        return {"events": high_impact_usd(events), "source": "feed",
                "fetched_at": now_epoch, "stale": False}

    if _CACHE["events"] and now_epoch - _CACHE["fetched_at"] < STALE_AFTER_SECONDS:
        return {"events": high_impact_usd(_CACHE["events"]), "source": "feed-cache",
                "fetched_at": _CACHE["fetched_at"], "stale": False}

    manual = load_manual_events(project_root)
    if manual:
        # Manual fallback is only current while it still holds a
        # future event; an all-past file is stale, never current.
        stale = max(e["when_utc"] for e in manual) < now
        return {"events": high_impact_usd(manual), "source": "manual",
                "fetched_at": now_epoch, "stale": stale}

    return {"events": [], "source": "unavailable", "fetched_at": now_epoch, "stale": True}


def upcoming_high_impact(events: list, now: datetime, hours: int = 48) -> list:
    """High-impact events from now until now + hours."""
    horizon = now + timedelta(hours=hours)
    return [e for e in events if now <= e["when_utc"] <= horizon]


def past_today(events: list, now: datetime) -> list:
    """High-impact events already released today (Brisbane day)."""
    brisbane_now = now.astimezone(BRISBANE_TZ)
    start_of_day = brisbane_now.replace(hour=0, minute=0, second=0, microsecond=0)
    return [e for e in events
            if start_of_day <= e["when_brisbane"] < brisbane_now]


def next_event_within(events: list, now: datetime, minutes: int = 30):
    """The nearest high-impact event within +/- minutes of now.

    Returns (event, delta_minutes) where delta is negative after the
    release and positive before it, or None when nothing is that close.
    """
    window = timedelta(minutes=minutes)
    best = None
    best_delta = None
    for event in events:
        delta = event["when_utc"] - now
        if abs(delta) <= window and (best_delta is None or abs(delta) < abs(best_delta)):
            best, best_delta = event, delta
    if best is None:
        return None
    return best, int(best_delta.total_seconds() // 60)
