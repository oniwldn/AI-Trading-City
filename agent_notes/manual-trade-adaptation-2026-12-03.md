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

## Chart patterns — double top / double bottom (Andy's rule, 2026-12-03)

- **Rule, in his words:** "Those type of chart formations are a
  good indication most times that price is going to reverse in a big
  move." Two pushes to almost the exact same high (double top) or
  low (double bottom), both rejected.
- **Example that taught it:** US100 1H, 3 Dec 2026 — double top at
  ~27,501.9 (his TradingView 1H, Pepperstone), price then reversing
  down to ~27,078.9, swing high above at 27,758.3. Note the top was
  exactly his manual trade's target (London High / PDH, 27,501.9):
  price ran up, took the liquidity at the highs twice, and reversed.
- **Built into the city (2026-12-03):** `execution/indicators.py`
  detects double tops/bottoms on 1H candles (two swing highs/lows
  within 0.15% of each other, at least 5 bars apart, pullback of at
  least 0.30% between them; FORMING = both tests in, neckline
  intact; CONFIRMED = a 1H close beyond the neckline). Sanity-checked
  against his chart: the city finds the same double top on live
  OANDA 1H at 27,506.8 (peaks 27,513.5 and 27,500.0, neckline
  27,200.2) — within 5 points of his 27,501.9, the difference being
  the OANDA vs Pepperstone feed.
- **How it is used:** reversal warning, never a hard veto. It is
  shown as a banner in the INDICATORS panel, drawn on the trade
  chart (level + neckline), and in the War Council it votes against
  chasing new trades in the pattern's direction — a double top makes
  the indicators agent abstain from LONG, a double bottom from
  SHORT. It never flips the vote to the other side: a reversal
  warning is not itself a trade signal.

## How to use this as more manual trades arrive

- Each new manual trade gets a row in `data/manual_trades.csv` and a
  short pattern note here (setup family, session, entry trigger,
  target level, R).
- When a pattern repeats (same trigger, same target level, same
  session), that is the signal to promote it from "recorded learning"
  into a War Council weight or a key-level rule — agreed with Andy
  first, never silently.
- Manual trades stay MANUAL: never merged into demo-trade metrics.
