# Learning from trade histories — what the city learned (2026-12-03)

Andy picked "Learn from trade histories" (2026-12-03): the city should
learn from trade histories the way it learned from his manual trade.
Built 2026-12-03: `execution/trade_history.py` (stdlib only),
`data/trade_history_template.csv`, `data/trade_histories/` (drop-box
for new histories + README), `data/learned_patterns.json` (generated),
and the "LEARNING FROM TRADE HISTORY" panel in the dashboard
(per tower, stats filtered to that tower's symbol).

## Andy's rule — recorded learning only

Nothing learned here changes a live trading rule or gate. No learned
pattern becomes a hard block or veto, and the War Council never reads
this module for a vote. Same reason as double top / double bottom
staying a soft warning: too many hard filters stop the city trading.
Any rule change that follows from this learning is a separate, agreed
decision — never silent.

Demo (paper) trades are the city's own history and are NEVER mixed
into learned-history stats. They live in `data/demo_trades*.csv` and
the learning module never opens them.

## What the city learned from the seeded histories (day one)

18 records: 1 manual trade + 17 screenshot study cases (Jan 2026).

- **Only 1 decided trade** — Andy's manual US100 LONG, 3 Dec 2026,
  +3.12R WIN (entry 27,188.3, stop 27,087.8, target 27,501.9 London
  High, Asia session, sweep off the lows). So **no win rate is shown
  anywhere yet** — win rates need at least 5 decided trades.
- **Avg R: 3.12R (n=1)** — one trade, shown with its n, not as a claim.
- **Most common setup pattern: FVG** — 12 of 18 records. Then opening
  range (4), retest (4), zone / order block / fibonacci / fvg_retest (3
  each). All setup-only counts: none of the 17 study cases has an
  outcome, so these are pattern frequencies, not performance.
- **Most common target: London High** (×1 — the manual trade).
- **Per tower:** Nasdaq (US100) library is 6 records (manual + 5 NAS100
  study cases), 1 decided. Gold (XAUUSD) library is 6 records (study
  cases only), 0 decided — gold learning is setup-only for now.
  The other 6 records are EURUSD/EURJPY study cases; they count in
  the all-symbol totals only.

## Gaps (shown in the panel, honestly)

- 17 of 18 records have no recorded outcome — setup patterns only.
- Only 1 decided trade in the whole library.
- No decided gold trade yet.
- `data/historical_trades.csv` is NOT loaded as a learning source: it
  is the same 17 study cases in the Trade Journal's legacy format, and
  loading both would double-count them. The Trade Journal still reads
  it for its own similarity matching; that is separate.
- Note: `data/manual_trades.csv` was previously only in the CSV + this
  note series — no code ever read it and the dashboard never showed
  it. The learning panel is the first place the manual trade is
  actually displayed.

## How to add more histories

Copy `data/trade_history_template.csv`, one row per trade, save it in
`data/trade_histories/`. Columns: date, symbol, direction, entry,
stop, target, target_level, r, outcome, session, setup_tags, source,
trader, notes. Broker statements / MT5 history exports can be
re-typed into the template; screenshots need the trade typed in (or
sent to Oni). The importer does not read images. Bad rows are
reported in the panel's IMPORT NOTES, never silently dropped or
guessed. Regenerate `data/learned_patterns.json` with
`python3 execution/trade_history.py` from the repo root.

The weekly coaching review (Saturday mornings ~08:20 Brisbane, from
5 Dec 2026) reviews the week's demo trades and these learned
histories, and brings at most 1–2 suggestions. Suggestions only —
nothing changes without Andy's approval.
