# Trade histories — drop files here

Put standard-format history CSVs in this folder and the city will learn
from them. Copy `../trade_history_template.csv`, fill in one row per
trade, save it here as `<trader-or-source>.csv`.

**Columns** (see the template for examples):

| Column | What to put |
|---|---|
| `date` | YYYY-MM-DD, or `unknown` |
| `symbol` | US100, XAUUSD, EURUSD, EURJPY… (US100 / NAS100 / NQ all count as US100; XAU / GOLD count as XAUUSD) |
| `direction` | LONG or SHORT (BULLISH → LONG, BEARISH → SHORT; leave blank if unknown) |
| `entry` / `stop` / `target` | Prices, or blank |
| `target_level` | What the target was, in words — e.g. `London High`, `PDH`, `session high`, `3R` |
| `r` | R multiple, e.g. `3.12` — or blank |
| `outcome` | WIN, LOSS or BE — or blank if not known |
| `session` | ASIA, LNDN, NYAM or NYPM |
| `setup_tags` | Semicolon-separated tags, e.g. `liquidity_sweep;fvg` — or describe the setup in `notes` and the tags are picked up from the words |
| `source` | Where the trade came from — e.g. `MT5 history export`, `TradingView screenshot`, `eToro` |
| `trader` | Who took it — `Andy`, or the trader's name |
| `notes` | Anything else — setup description, levels in play, what happened |

**Rules the city follows with these files:**

- Rows with no outcome are kept as **setup-only** cases: they teach
  setup patterns but never feed win-rate or average-R numbers.
- Bad rows are reported, never silently dropped and never guessed.
- Nothing learned here changes a trading rule or gate. Learning only.
- Demo (paper) trades are never put in here — they are the city's own
  history and live in `data/demo_trades*.csv`.

**What else works:** a broker statement or MT5 history export can be
re-typed into this format (a few minutes per trade); screenshots work
too — type the trade into the template, or send the screenshot to Oni
and he will log it. The importer does not read images.
