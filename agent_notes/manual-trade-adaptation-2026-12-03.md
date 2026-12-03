# What the city learns from Andy's manual trades

Recorded 2026-12-03. Andy's manual trades (taken by hand, TradingView /
Pepperstone demo) are logged in `data/manual_trades.csv` and shown in the
dashboard's MANUAL TRADES panel. They are learning data only: they never
change the city's demo-trade counts, and nothing in this note changes a
live trading rule or gate. Any rule change that follows from this learning
is a separate, agreed Stage 2 decision.

## Trade 1 — 2026-12-03, US100 LONG, +3.12R, WIN

- Entry 27,188.3, stop 27,087.8 (risk 100.5 pts), target 27,501.9
  (reward 313.6 pts), R 3.12, closed PnL +313.6, Qty 2.
- Entered ~10:00 Brisbane, exited ~15:00 — Asia session.
- Setup: long off the lows after a liquidity sweep; target was the
  London High (PDH area).
- Levels in play on his chart: Asia High, London High/Low, PDH/PDL,
  PWH/PWL, POC ~27,340–27,360, NYAM High/Low, NYPM.
- Session ranges that day: Asia 328.3, London 326.1, NYAM 313,
  NYPM 133.2, PD 429.7, PW 848.2.

## Pattern to weight in future work

1. **Sweep off session lows → long.** Entry came after price swept
   the lows and reclaimed — the same liquidity-sweep family the city's
   setup engine already looks for. Weight sweep entries that reclaim
   a session low more heavily than sweeps elsewhere.
2. **Target at a session high.** The target was the London High, not
   an arbitrary 3R extension — and the trade still banked 3.12R.
   Session highs (London High / PDH) are natural targets; pivots and
   killzone highs/lows should be offered as targets alongside the
   fixed 3R target.
3. **Asia session, session-open volume.** Entered an hour after the
   Asia open, in the window when volume comes in. Supports the
   session-open priority already built into the indicators: the city
   watches hardest in the first hour after each session open.
4. **POC as a waypoint, not a wall.** Price passed through the
   ~27,340–27,360 POC area on the way to target. POC/VAH/VAL are
   reference levels for the trade's path, not automatic
   reversal zones.
5. **~3R with a tight stop.** 100.5 pts of risk for 313.6 pts of
   reward — the same 3R shape the city's risk model targets. His
   manual sizing (Qty 2, $750 risk) is his own; the city keeps its
   simulated $100,000 / 1% risk model.

## How to use this as more manual trades arrive

- Each new manual trade gets a row in `data/manual_trades.csv` and a
  short pattern note here (setup family, session, entry trigger,
  target level, R).
- When a pattern repeats (same trigger, same target level, same
  session), that is the signal to promote it from "recorded learning"
  into a War Council weight or a key-level rule — agreed with Andy
  first, never silently.
- Manual trades stay MANUAL: never merged into demo-trade metrics.
