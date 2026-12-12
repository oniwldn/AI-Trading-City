"""Historical high-impact USD release times for the backtest.

The live news feed (execution/news_calendar.py) only carries the
current week, so historical releases are hand-listed here per the
approved design: CPI and Employment Situation (NFP) release dates
for 2026, all 08:30 America/New_York, from the BLS release
schedules (checked 12 Dec 2026 via BLS schedule pages and
cross-checked against two independent calendars — dates agreed).

FOMC statements (14:00 ET = 04:00/05:00 Brisbane) fall outside
the Asia/London entry windows, so they cannot block a blend
entry and are not listed.  PPI / jobless claims / PCE are not
listed either — this is the design's stated approximation, and
the runner also reports results with the news filter off so the
difference is visible rather than hidden.
"""

from __future__ import annotations

from datetime import datetime, time as dtime, timezone
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")

# BLS Consumer Price Index release dates, 2026 (08:30 ET).
CPI_DATES_2026 = (
    "2026-01-13", "2026-02-13", "2026-03-11", "2026-04-10",
    "2026-05-12", "2026-06-10", "2026-07-14", "2026-08-12",
    "2026-09-11", "2026-10-14", "2026-11-10", "2026-12-10",
)

# BLS Employment Situation (nonfarm payrolls) release dates,
# 2026 (08:30 ET).  Feb 11 / Jul 2 are the shutdown / holiday
# shifts, per the BLS schedule.
NFP_DATES_2026 = (
    "2026-01-09", "2026-02-11", "2026-03-06", "2026-04-03",
    "2026-05-08", "2026-06-05", "2026-07-02", "2026-08-07",
    "2026-09-04", "2026-10-02", "2026-11-06", "2026-12-04",
)


def high_impact_usd_events():
    """Event dicts in the shape blend_engine._news_pause reads."""
    events = []
    for title, dates in (
        ("CPI m/m", CPI_DATES_2026),
        ("Non-Farm Employment Change", NFP_DATES_2026),
    ):
        for date_text in dates:
            day = datetime.strptime(date_text, "%Y-%m-%d").date()
            when_ny = datetime.combine(day, dtime(8, 30), tzinfo=NEW_YORK)
            events.append(
                {
                    "title": title,
                    "country": "USD",
                    "impact": "High",
                    "when_utc": when_ny.astimezone(timezone.utc).isoformat(),
                }
            )
    events.sort(key=lambda event: event["when_utc"])
    return events
