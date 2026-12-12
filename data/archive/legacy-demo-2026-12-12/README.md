# Legacy demo archive — closed chapter (12 Dec 2026)

Andy directed a fresh start with the R8 v2.1 build on 12 Dec 2026:
"We can throw that trade away. We don't need its data. We start
fresh with the new build."

Archived here, not destroyed:
- `demo_trades.csv` — legacy Nasdaq demo log, DEMO-001..DEMO-018.
  DEMO-018 (LONG, opened 11 Dec 20:57 Brisbane) had already
  recorded CLOSED_WIN +0.61R at 12 Dec 08:30 Brisbane before the
  rewire; it is voided for the new build and counts nowhere.
- `demo_trades_xauusd.csv` — legacy gold demo log,
  DEMO-001..DEMO-016 (DEMO-016 was still OPEN at archive time;
  voided with the fresh start).

The active logs at `data/demo_trades.csv` and
`data/demo_trades_xauusd.csv` restart empty (headers only) for the
new build. Nothing records into them while the city is off/on
hold; the living record is the R8 v2.1 shadow journal.
