# AI Trading City

AI-assisted trading system and virtual trading city for **US100** — OANDA's
"US Nas 100" CFD, tracking the Nasdaq 100. Andy chose OANDA practice on
2026-12-03 for a LIVE candle feed: the earlier iTick NQ1! feed turned out
to be quote-only on the free plan, with its candles ~10-min delayed via
Yahoo Finance. US100 trades nearly 24 hours (Asia + London + New York),
like NQ1! did. The city was first built for NAS100, then retargeted to
QQQ, then to NQ1!, then to US100 CFD — see
[OANDA US100](#oanda-us100-2026-12-03) below.

> **Simulation only. This system does NOT place trades.**
> When all gates pass, the final decision is `TRADE_APPROVED`, which means
> **manual trade required** — no broker orders are ever sent automatically.
> There is no live-trading code path in this repo.
>
> **Stage 1 (2026-12-03):** backend + frontend run end-to-end on a cloud
> market-data feed — no PC and no MT5 terminal needed. The command
> centre (`main.py`) and the Streamlit dashboard (`app.py`) both run, and
> approved plans are recorded as **demo (paper) trades** in
> `data/demo_trades.csv` — see [Demo trading](#demo-trading-paper)
> below. Cosmetic / visual design of the 3D city is still to be finished.

## Licence

This project is licensed under the MIT License — see [LICENSE](LICENSE).
You are free to use it, build your own version from it, and change it
however you want, as long as you keep the copyright and licence notices
in any copies or substantial portions.

## How it works

- **Market data** — OANDA v20 practice API, US100 CFD (`data/oanda_us100.py`),
  behind a source abstraction (`data/market_source.py`). The iTick/Yahoo
  hybrid NQ1! feed (`data/itick_nq.py`) is the fallback when no OANDA token
  is set, Twelve Data QQQ (`data/twelve_data.py`) is the second fallback,
  and MT5 (`data/mt5_market_data.py`, symbol `NAS100.a`) remains an optional
  source on Windows; a hardcoded simulated scenario
  (`data/market_data.py`, ~24,800 scale) is for testing only and
  is never presented as live data. The feed produces the same snapshot
  shape (Daily / 4H / 1H / M30 / M15 / 5M candles + current bid/ask,
  UTC + Brisbane times) whichever source is used, so the engines do
  not change. US100 trades nearly 24h: OANDA US Nas 100 Sun–Fri
  17:01–15:59 Chicago time — in Brisbane, roughly Mon 09:01 to
  Sat 07:59, daily break roughly 07:59–09:01.
- **Agents** (`agents/`) — market structure (4H / 1H / 15M), liquidity sweeps,
  displacement, fair value gaps (FVG) and FVG retests, key levels, trend
  alignment, look-ahead scenarios, historical pattern matching and trade study.
- **Hard gates** — a trade can only be approved when 4H + 1H + 15M trends all
  agree, price is at a valid higher-timeframe zone, it reacts from a required
  key level, and at least 2 confirmations are present.
- **War Council** (`app.py`) — the seven agents vote with weighted evidence;
  the Risk Vault is a hard gate that a majority can never override. The
  seventh agent is Indicators (Andy's EMA cloud trend vote, with extra
  weight during session opens) — see [Indicators](#indicators--andys-aids-ema-cloud--volume-profile--killzones--pivots).
- **Risk** (`risk/`) — simulated $100,000 account, 1% risk per trade,
  level-based targets (3R only as a fallback — see "Level-based
  targets" below), US100 price-unit position sizing (1 unit = $1 per point,
  demo units — not CFD units or futures contracts; 1 NQ contract =
  $20/point).
- **Dashboard** (`app.py`, Streamlit, "Mordor V3") — a 3D city visualisation
  of the current market state, plus a phone-friendly "AT A GLANCE" summary
  at the top (live price, bias, setup, War Council verdict, demo trades).
  The old MT5-only live tick bridge on `http://127.0.0.1:8765/tick`
  (display data only) is still there but disabled without MT5.
- **Demo trading** (`execution/demo_trader.py`) — every plan the Final
  Decision approves is recorded as a paper trade in `data/demo_trades.csv`
  and tracked to its target (+R) or stop (−1R). See below.
- **Notifications** (`agents/Notifications/`) — Telegram alerts and a
  TradingView webhook receiver (local only, execution disabled).

## Setup

Requires Python 3.12.

```bash
# from the repo root
python -m venv venv
venv/bin/pip install -r requirements.txt        # Linux / macOS
venv\Scripts\pip install -r requirements.txt   # Windows
```

**MetaTrader5 is Windows-only and is not in `requirements.txt`.**
It is now optional: the default live feed is the OANDA practice API,
which needs no PC and no terminal. On Windows, install MetaTrader5
separately only if you want the MT5 feed instead:

```bash
pip install MetaTrader5
```

### OANDA practice key (the live feed — US100 CFD)

1. Open a free OANDA practice (demo) account, then generate a token
   for that practice account in OANDA Manage API Access. A token
   generated for a live account does NOT work on the practice host.
2. Copy `.env.example` to `.env` and set `OANDA_API_TOKEN` — or set the
   variable in the shell that starts the app. Never paste the token in
   chat or commit it; `.env` is git-ignored. On Streamlit Community Cloud,
   paste it in the app's Secrets field instead (see below).
3. `OANDA_INSTRUMENT` defaults to `NAS100_USD` (OANDA's "US Nas 100"
   CFD). The candles endpoint needs no account ID.

Without a token the city falls back to the iTick/Yahoo NQ1! hybrid,
then Twelve Data QQQ, then market-closed mode — it never falls back to
the simulated scenario silently. `MARKET_DATA_SOURCE` selects the feed:
`auto` (default: OANDA when its token is set, else iTick when its key
is set, else Twelve Data when its key is set, else MT5 when available,
else market-closed), `oanda`, `itick`, `twelvedata`, `mt5`, or
`simulated` (testing only).

### iTick key (fallback feed — NQ1!)

1. Sign up free at https://itick.org (no card) and copy your API token
   from the dashboard. Free plan: $0/month, time-limited, personal use.
2. Copy `.env.example` to `.env` and set `ITICK_API_KEY` — or set the
   variable in the shell that starts the app. Never paste the key in
   chat or commit it; `.env` is git-ignored. On Streamlit Community Cloud,
   paste it in the app's Secrets field instead (see below).
3. `ITICK_CODE` defaults to `NQ` (E-mini Nasdaq 100, US region); the
   city's display symbol is `NQ1!`, the continuous front-month contract.

**Free-tier reality, checked live 2026-12-03:** iTick Free is $0 — but
the free API host is `api-free.itick.org`, NOT `api.itick.org` (the
paid host rejects free tokens with 401). The free host's live quote
is REAL-TIME: NQ $27,480.75, timestamped 07:39 UTC = the minute of
the call. BUT `/future/kline` returns EMPTY data on the free host
for NQ and for the specific contract NQZ26 (all kTypes 1/2/5/8,
limits up to 500) — iTick free is quote-only in practice. So the
feed is now a HYBRID, free and needing no new account: the live
price comes from iTick (real-time), and the candles come from the
Yahoo Finance chart API (`NQ=F`, public, no key), which is ~10-min
delayed (tested live: all intervals 1m/5m/15m/30m/60m/1d return full
bars; last bar 10.0 min behind the clock; 5m range 5d = 966 bars,
1H range 1mo = 583 bars, Daily range 6mo = 128 bars). One snapshot
refresh costs 1 iTick call + 3 Yahoo calls, cached 5 minutes. The
snapshot labels the hybrid and records `candle_delay_minutes`, so
the dashboard never hides the delay. Paid iTick plans start at
$79/month (Base, 120 calls/min) if real-time candles are ever
wanted. The full comparison is in
`agent_notes/free-nasdaq-workaround-2026-12-03.md`.

### Twelve Data key (second fallback feed — QQQ)

Only used when no OANDA token and no iTick key is set. Sign up free at
https://twelvedata.com and set `TWELVE_DATA_API_KEY` (symbol defaults
to `QQQ`). Twelve Data does **not** carry NQ futures — NQ, NQ-1 and
NQ1! all return HTTP 404 (tested live 2026-12-03) — and its US100 is
a European ETF, not the Nasdaq 100. Free tier: 800 credits/day, one
QQQ snapshot refresh costs 6 credits.

## Run

Simulated command centre (no MT5 needed, works on Linux):

```bash
venv/bin/python main.py        # Linux / macOS
venv\Scripts\python main.py    # Windows
```

Streamlit dashboard (local only — do not expose it publicly):

```bash
venv/bin/streamlit run app.py --server.headless true --server.address 127.0.0.1 --server.port 8501
```

Then open http://127.0.0.1:8501 in a browser on the same machine.

### Phone + PC access (hosted, not localhost)

One dashboard, two towers — the Nasdaq tower (US100) and the gold
tower (XAU/USD) live in the same app as two tabs. It can be opened
on a phone and a PC from one link via
**Streamlit Community Cloud (free)** — deploy it from this GitHub repo:

1. Push this repo to GitHub (branch `master`, `app.py` at the root).
2. Sign in at https://share.streamlit.io with GitHub, create an app from
   the repo (main file `app.py`), and in Advanced settings paste your
   secret (`OANDA_API_TOKEN` — the only one the app needs, shared by
   both towers — plus `TELEGRAM_BOT_TOKEN` / `WEBHOOK_SECRET` if you
   use them). Community Cloud makes secrets available as environment
   variables, which is how the app reads them. There is no Twelve Data
   fallback: both towers run on OANDA only.
3. Open the resulting `https://<your-app>.streamlit.app` link on phone
   and PC. The "AT A GLANCE" block at the top shows live price, bias,
   setup, War Council verdict and the demo-trade summary in plain text,
   so it reads fine on a small screen.

Limits to know (checked Dec 2026): free tier, one private app at a time
— deploy from the **public** repo and the app is public; deploy from a
**private** repo (or invite viewers by email, who sign in with Google or
an emailed link) to keep it private. This dashboard shows demo-trade and
simulated-account data, so keep it private. Apps sleep after 12 hours
without a visitor (30–60s to wake) — it is not true 24/7 always-on. The
demo-trade log is now stored in the GitHub repo itself (see
\"Persistent demo log\" under Demo trading), so it survives sleeps and
redeploys once a GitHub token is added in Streamlit Secrets. The local
run above stays the durable record.

Other entry points (all simulation only):

```bash
venv/bin/python execution/trade_engine.py   # position-size a test trade
venv/bin/python risk/position_sizer.py      # position sizer test
venv/bin/python agents/final_decision.py    # full decision chain on simulated data
venv/bin/python agents/setup_engine.py      # setup engine on simulated data
  # (falls back to simulated data automatically when MT5 is unavailable)
venv/bin/python agents/market_structure.py  # market structure, same fallback
venv/bin/python execution/demo_trader.py    # demo-trade recorder self-test
```

## City on/off switch — "fire up Mordor"

The city is **OFF by default**. It only records demo trades when Andy
turns it on.

- **Turn it on:** Andy says **"fire up Mordor"** — Oni flips
  `data/city_state.json` to `{"city_on": true}` and pushes to GitHub;
  Streamlit redeploys and the dashboard shows
  "🔥 MORDOR LIVE — LOOKING FOR TRADES".
- **Turn it off:** Andy says **"shut down Mordor"** — Oni flips the
  flag back to `false` and pushes; the dashboard shows
  "🌑 MORDOR DORMANT — SAY 'FIRE UP MORDOR' TO START LOOKING FOR TRADES".
- While OFF the dashboard still shows live prices, bias, War Council
  and the 3D city — it just never records a new demo trade, even on
  `TRADE_APPROVED`. A demo trade already open when the city is switched
  off still closes out normally against the live bid, so nothing is
  stranded mid-trade. `main.py` obeys the same flag.
- The flag lives in the repo (`data/city_state.py` reads it) because
  Oni cannot change Streamlit Secrets — a GitHub push is how Oni flips
  it. If the file is missing or unreadable the city defaults to OFF.

## Look — the Mordor visuals

The dashboard is a living 3D Mordor city (Three.js, `app.py`): **Barad-dûr**,
the Dark Tower — five tapering tiers of cracked black basalt, iron
filigree bands, vertical ribs, glowing lava cracks and slit windows,
crowned with a ring of great spikes and the **Eye of Sauron** itself
seated on top — rebuilt as a proper film Eye: a dark veined sclera, a
fiery iris with bold radial fibres (yellow-hot at the pupil, deep red
at the edge, dark limbal ring), a **black vertical slit pupil** with a
thin molten edge, raised off the face for depth, a molten rim ring and
twenty-eight taller flame tongues licking around it — the halo is gone,
the Eye is ringed by fire instead, each tongue flickering at its own
speed — all turned to face the default
Eye-view camera head-on. The slit slowly widens and narrows and the
flames flicker, so the Eye is alive. Sweeping searchlight beams fall
around the tower below it. Flanking it, the two **black spiked trading towers**
(Nasdaq left, Gold right) with spiked crowns, and six black spiked AI
district towers with crown fires, orc agents walking the lanes, and
lava everywhere — rivers, molten pools and a lava moat. The surrounding
mountain peaks were stripped back on purpose: the skyline is clean
around the city, with only **Mount Doom** left on the northern horizon,
now properly erupting — lava fountain jetting from the crater, bursting
embers, a glowing summit and a slow smoke column. On top of that (Dec
2026 visuals pass): a **blood moon** with an ember halo, cold moonlight
rim-light for silhouette depth, **falling ash** that drifts down over
the city, swaying war banners on the tower face above the Great Gate,
an Eye sigil above the gate, and a **central forge** pool in the plaza
with glowing cracks radiating across the flagstones. The city view loads
fully zoomed out (widest field of view, maximum orbit radius), so the
whole city, both trading towers, the Eye and Mount Doom are in frame on
first load — drag or scroll to zoom in from there. Per-tower lava
accent light (molten orange Nasdaq / molten gold), a breathing lava
pulse, an animated lava divider and ember-glow banners in the Streamlit
chrome. Headings use the Cinzel display face (Google Fonts, falls back
to Georgia serif if it cannot load). All of it is low-poly primitives
plus two runtime canvas sprites — no heavy assets — so load time is
unchanged. Data panels (price, bias, War Council, AT A GLANCE, demo
summary) are DOM overlays and stay fully legible over the scene. The
HUD layout was fixed 2026-12-03 after boxes were found overlapping in
headless-Chrome measurements (desktop + phone widths): the live command
banner now clears the brand heading, the War Council panel sits clear
of the banner at mid widths, and on phones the banner, council panel
and agent panel are reflowed into a single column (brand, instructions,
historical panel and legend hidden inside the scene on small screens —
their content is already shown in the Streamlit panels above/below).

## Trade chart — candlesticks + demo trades

Each tower has a **Trade Chart** panel (`execution/trade_chart.py`,
Plotly — a declared dependency in `requirements.txt`): candlesticks
from the tower's live OANDA candles, 5M by default (last ~10 hours)
with 15M / 1H / 4H selectable from the dropdown above the chart.
The tower's demo (paper) trades are drawn on the candles — the most
recent six: dashed **entry** line in the tower's molten accent
(orange Nasdaq / gold), dashed **stop** line in red, dashed **target**
line in green, spanning each trade's own lifetime (opened → closed,
or opened → latest candle for an open trade), plus a triangle marker
at each entry (up = LONG, down = SHORT) and a dot at each close
(green = win, red = loss). A dotted line marks the current live
price. With no trades yet the chart shows clean candles only; with
no live candles (market closed) or no Plotly installed, the panel
shows a plain note instead of a chart — the rest of the tower still
renders.

The chart also draws **Andy's indicators** (see below): EMA 20
(orange line) and EMA 50 (violet line) from the candles on screen,
plus labelled dotted/dashed level lines — daily pivots (violet),
POC (gold), value-area high/low (grey dotted) and the two nearest
killzone highs/lows (cyan dotted). Levels wildly outside the
candles' price range are skipped, so a level from another
instrument can never squash the chart axis.

### Zooming the chart — TradingView-style controls

Each chart has plain buttons underneath it: **Last 1 hour**,
**Last 4 hours**, **Last 12 hours**, **Today** (from midnight
Brisbane time), **All**, and **↺ Reset zoom**. Tapping one
re-renders the chart at exactly that range — the buttons set
the range server-side, they are not decoration. **All / ↺ Reset
zoom is the fitted default view: the last 60 candles, with the
y-axis fitted tightly to them (about 6% padding), so the chart
fills the panel.** Before this fix, Reset showed all 120 fetched
candles with the y-axis on autorange over the whole window, and
the recent candles filled only ~15% of the chart height — at 1H
that is five days of candles, at 4H twenty days. Nearby
trade/level lines (a target just above the recent highs) are
included in the fit so they stay visible; far-away levels are
left out, so they can never stretch the axis again. Changing the
timeframe resets the zoom to the default view.

On top of the buttons, the chart itself now works like
TradingView (Andy's call, 2026-12-03):

- **Scroll wheel over the chart zooms in/out** around the
  cursor. The wheel is captured only while hovering the chart —
  the page still scrolls normally everywhere else. (This was
  switched off before because scrolling the page accidentally
  zoomed the chart; Andy explicitly asked for it back.)
- **Drag the chart to pan** — dragging pans instead of
  box-zooming, like TradingView. The modebar's Zoom button
  (top-right of the chart) still gives box-zoom when wanted.
- **Stretch the price scale:** drag the price-axis handles on
  the right-hand side to stretch/squash the price axis, or use
  the **⇕ Stretch + / ⇕ Stretch −** buttons under the chart —
  each tap stretches (×1.25) or squashes (÷1.25) the price scale
  around the current price, clamped 0.5×–3×, per tower. Reset
  zoom also resets the stretch to 1:1.
- **Double-click the chart to reset** it to the fitted default
  view, and the modebar (top-right) is kept.

One honest Plotly limit: Plotly has no native "scroll while
hovering the price axis stretches only the price scale" — the
wheel always zooms both axes. The axis drag handles and the ⇕
Stretch buttons are the closest equivalents, and they do the
same job. Your wheel-zoom and pan also survive the page
re-running (e.g. after tapping another button) until you tap a
preset or ↺ Reset zoom — the chart keeps a per-tower revision
marker that only changes when the preset, timeframe or stretch
changes.

## Indicators — Andy's aids (EMA cloud / volume profile / killzones / pivots / chart patterns)

`execution/indicators.py` computes all five of Andy's indicators per
tower from that tower's own live OANDA candles, and each tower shows
them in an **INDICATORS** panel plus on the trade chart:

- **EMA cloud — Fast 20 / Medium 50 / Slow 50** (Andy's settings;
  the two 50s coincide, so the cloud is the band between EMA 20 and
  EMA 50). Computed on 1H candles. Price above the cloud with EMA 20
  over EMA 50 is a bullish cloud (LONG vote); below it is bearish
  (SHORT vote); inside it is neutral. The cloud trend is a
  **trend-confirmation vote in the War Council** (weight 1.00, same
  as the other supporting agents) — it can add conviction but can
  never override the trend gate (4H + 1H + 15M must agree) or the Risk
  Vault hard gate.
- **EMA cloud flip — price action changing.** When the cloud flips
  direction — EMA 20 crossing EMA 50, long-to-short or short-to-long
  (Andy's rule: that is his indication price action is changing) —
  the panel shows a ⚠️ **EMA CLOUD FLIP** banner and the War Council
  reasoning says so too. A flip is "recent" within the last 12 1H
  bars; older flips are reported without the banner. The flip is
  read from the candle history itself, so no state file is needed.
  (Price merely dipping below a still-bullish cloud is *not* a flip
  — the cloud has not changed direction until EMA 20 crosses EMA 50.)
- **Volume Profile — where the most volume is sitting for the day.**
  Daily profile from today's M15 candles: **POC** (point of control,
  the highest-volume price) and **VAH / VAL** (value-area high/low,
  the 70% value area). OANDA candles carry tick volume, so the panel
  labels it as such; if a feed ever reports no volume, the profile
  falls back to a price-distribution profile and labels itself
  RANGE-BASED. POC / VAH / VAL are **key levels** (entries validate
  against them) and targets, drawn on the chart.
- **ICT Killzones — session high / low areas price is usually drawn
  to.** High/low of each session's most recent killzone window,
  named exactly as on Andy's TradingView chart — **ASIA** 09:00–18:00,
  **LNDN** 18:00–00:30, **NYAM** 00:30–03:30, **NYPM** 03:30–07:00
  Brisbane (the New York session split at its midpoint). The panel
  shows each session's range too, like his chart's session table.
  Killzone highs/lows are **liquidity targets**, listed
  nearest-first in the panel; the two nearest are drawn on the chart.
- **Daily Pivots — key levels (not targets since 2026-12-04).** Classic pivots (PP, R1,
  R2, S1, S2) from the prior completed daily candle, drawn on the
  chart and listed as key levels. **Previous day/week highs and lows
  (PDH / PDL / PWH / PWL)** are computed the same way and used the
  same way — his 2026-12-03 manual LONG entered at PDL (~27,188)
  and targeted PDH (~27,502), so those levels are in the city as
  key levels and chart lines (off-white for PDH/PDL, light blue for
  PWH/PWL). Sanity-checked against his TradingView screenshot that
  day: city PDH 27,513.9 vs his 27,501.9, PDL 27,198.7 vs 27,188.3,
  PWH 27,045.2 vs ~27,040, NYAM range 313.2 vs 313, NYPM range 133.2
  vs 133.2 — all within feed/day-boundary noise (OANDA US100 CFD vs
  his Pepperstone US100 Cash CFD). The city's POC (27,442.9, OANDA
  tick volume) sits ~90 points above his TV POC (~27,350, Pepperstone
  volume) — same high-volume area, different volume feed.
- **Session opens — priority window, not a filter.** The city mainly
  watches during session opens, because that is usually when the
  volume comes in the most. During the first **60 minutes** after a
  session opens (Asia 09:00, London 18:00, New York 00:30 Brisbane)
  the panel shows a 🔥 **SESSION OPEN** banner and the indicators
  vote carries extra War Council weight (1.50 instead of 1.00, full
  confidence when it has a trend). Outside the opens the city still
  watches — it just prioritises the opens — and the panel shows the
  next session open time.
- **Chart patterns — double top / double bottom (reversal warning).**
  Andy's rule (2026-12-03): two pushes to almost the exact same
  high or low, both rejected, are a good indication most times that
  price is going to reverse in a big move. Detected on **1H**
  candles in `execution/indicators.py`: two swing highs/lows within
  **0.15%** of each other, at least **5 bars** apart, with a pullback
  of at least **0.30%** between them, the second test within the last
  **72 bars**. **FORMING** = both tests in, price rejected off the
  second, neckline intact; **CONFIRMED** = a 1H close beyond the
  neckline after the second test. Sanity-checked against his
  TradingView 1H screenshot: the city finds his 3 Dec 2026 US100
  double top on live OANDA 1H at **27,506.8** (peaks 27,513.5 and
  27,500.0, neckline 27,200.2) — within 5 points of his 27,501.9
  (OANDA vs Pepperstone feed). Gold found a double bottom the same
  day at **3,638.1**. Patterns are a **reversal warning, never a
  hard veto**: a banner in the INDICATORS panel, the level and
  neckline drawn on the trade chart (red = top, green = bottom), and
  in the War Council the indicators agent **abstains** (votes
  NEUTRAL) rather than backing a new trade into the pattern — a
  double top argues against new LONGs, a double bottom against new
  SHORTs. It never flips the vote to the other side.

## KEY ZONES dropdown (above INDICATORS — display only)

A collapsed **OPEN KEY ZONES** dropdown sits directly above the
INDICATORS panel on each tower, gathering the levels that matter
in one place. It changes nothing about trading — no gate, no vote,
no rule — it only shows what the city already computes:

- **Fair Value Gaps — 1H / 4H**, Nephew_Sam_ style: the same
  3-candle gap the FVG detector finds (candle 1 high < candle 3
  low = bullish, candle 1 low > candle 3 high = bearish), most
  recent 3 open or inverted per timeframe, last **100 bars** per
  timeframe. A gap fills only when a candle **closes** through
  it — a wick touching it does not fill it. A closed-through zone
  flips to an **iFVG** (support ↔ resistance) and stays listed
  with its flipped role; a zone price closes back through is
  filled and removed from the list. Each row shows timeframe,
  direction, zone bounds, size, strength, status (OPEN / iFVG),
  role, and distance from current price.
- **High-volume levels** — today's POC / VAH / VAL from the
  volume profile, with distance from current price.
- **Potential liquidity sweep zones** — the nearest killzone
  highs/lows and previous day/week highs/lows above and below
  price (3 each), the levels price could run to and sweep.

## Key-level guard, rejection setups, settle window (added 2026-12-04)

After Nasdaq DEMO-003 (a long taken 2026-12-04 00:41 right into
the London high and a confirmed 1H double top, which then dumped
~365 points), the levels Key Zones already computed are now wired
into the trading path — reused, not duplicated — in
`agents/setup_engine.py` (same code in `xauusd/agents/`):

- **Key-level proximity guard.** A trend long does not form if
  its entry sits within **100 points** (Nasdaq; **15** on gold,
  same relative size) below a known resistance level — killzone
  highs, PDH, double-top level, VAH/POC, pivots, session/HTF
  swing levels — and a trend short mirrors it against support.
  The setup stays `WAIT`ing (`KEY_LEVEL_GUARD`) unless price has
  closed through the level and retested it as support/resistance
  (break-and-retest exception). The threshold is the named
  constant `KEY_LEVEL_GUARD_POINTS`, easy to tune. The guard is a
  WAIT on setup formation, not a veto — the double-top/bottom
  soft-warning rule is untouched (still an abstention only).
- **Rejection-at-a-high/low setups.** A sweep of a known high
  (or low) + the most recent closed 15M candle closing back
  below (above) it on a displacement candle + a fresh FVG in the
  trade's direction = `REJECTION_SHORT` / `REJECTION_LONG`, with
  its own label in the demo log and dashboard. The sweep must be
  within the last 4 closed candles. It is allowed even while
  4H/1H are still aligned the other way — the rejection is the
  evidence they have not caught up with — so it bypasses the
  hard trend gate in `agents/final_decision.py` (recorded on the
  trade as `bypassed_for_rejection`); the entry validator and
  Risk Vault still apply. The stop is the sweep extreme beyond
  the level. A confirmed double bottom arguing against a new
  short (or double top against a new long) downgrades the setup
  to GOOD quality instead of blocking it — abstention, not a
  block, same as the double-top rule.
- **Post-open settle window.** No new trade in the first
  **15 minutes** after a session open (Asia 09:00, London 18:00,
  New York 00:30 Brisbane). A setup that would have formed stays
  `WAIT`ing (`SESSION_OPEN_SETTLE`). This is a timing pause in
  the deterministic chain (`build_setup`), not a directional
  veto; the session-open extra-weight rule in the
  indicators/council is untouched.
- **Stale-confirmation fix (correctness, not a strategy
  change).** Confirmations now pick the **freshest** matching
  signal in the window (`last_matching`), not the oldest
  (`first_matching`). DEMO-003 had been "confirmed" by signals
  from 1 Dec, ~51 hours old, while the fresh NY-open sweep was
  never selected. The ≥2-of-3 confirmation rule and the
  12-candle key-level lookback are unchanged.

Replay-verified 2026-12-04 on real OANDA candles: DEMO-003's
long now WAITs (guard); the midday rejection short fires at
12:15 (entry ~27,501.7, stop 27,689.4 above the sweep high,
target toward 27,217.45); the gold DEMO-003 liquidity-sweep
long still forms unchanged (entry 3,742.35, stop 3,735.30,
target 3,763.50); a trade 11 minutes after a session open
WAITs under the settle window.

## Supply / demand zones + anticipation layer (added 2026-12-04)

Andy: the city must not overtrade or take every FVG setup — it
breaks down market structure, pinpoints supply/demand zones,
balances them with volume profiles and other indicators to
confirm trend and move, looks ahead and anticipates the trade
before the big move. New modules `agents/supply_demand.py` and
`agents/daily_bias.py` (same code in `xauusd/agents/`), wired
into `agents/setup_engine.py`:

- **Supply/demand zones (1H + 4H).** A zone is the price range
  of the base candles (up to 2) before a displacement candle —
  an area, not a line; the base must be tight (≤ half the
  impulse range and ≤ 1% of price, otherwise it is a range, not
  a zone). Each zone tracks tests (fresh = untested is strongest,
  each test weakens it) and **flips** when price closes through
  its far side twice in a row (supply becomes demand and vice
  versa, tests reset, re-labelled). Zones live ~12 days on 1H
  (300-bar lookback) — until filled or broken, not until the
  window slides past them. The zone type sets the direction to
  look for (demand → longs, supply → shorts).
- **Positive key-level rule.** A trend setup only forms **at**
  a key level: session/daily/weekly highs and lows, 4H/1H swing
  highs and lows, 4H/1H FVG zones, volume (POC/VAH/VAL), and
  supply/demand zones. A setup forming mid-range with no key
  level stays `WAIT`ing (`NO_KEY_LEVEL`). Tolerance is the guard
  distance (100 Nasdaq / 15 gold) for line levels; zones use
  their own bounds. Note from the 15-day walk: the rule fired
  9 times per tower, but every instance was also within guard
  distance of an opposing level, so the existing guard would
  have blocked them too — the rule is a genuine safety net for
  a mid-range setup in a level gap, and no such gap occurred in
  the window.
- **Daily bias.** Read from 4H then 1H: the direction price is
  heading, whether price is close to a previous swing high/low,
  and whether price just filled an unfilled previous high/low
  (a previous extreme only counts as filled if the latest swing
  had not already taken it out). Agree → that direction;
  disagree → NEUTRAL. Trend setups only form with the bias
  (`COUNTER_BIAS`); a neutral bias does not block. Honest note:
  the bias and the trend gate read the same 4H/1H structure, so
  in the trend branch the bias check is redundant with the trend
  gate and `COUNTER_BIAS` never fired in 1,978 evaluations —
  the bias genuinely decides the **break-retest** direction
  (which bypasses the trend gate) and the armed plans.
- **Volume + EMA + FVG confirmations feed quality, not gates.**
  High volume = the 3 biggest adjacent volume-profile lines
  (the cluster around POC, from the existing profile);
  EMA cloud (20/50/50) aligned with the direction confirms it,
  a recent cross signals a switch; 1H/4H FVG zones are the key
  level areas and FVGs confirm the strength of the move off the
  level. These feed `setup_quality` only: a stale zone (≥2
  tests) or an EMA against the direction drops one tier;
  volume-cluster overlap AND FVG strength together lift one
  tier (capped at HIGH); below GOOD the setup does not form
  (the existing minimum quality). Only the key-level rule and
  the bias rule are new hard rules — no extra gates, per Andy's
  no-over-complication rule. One correction made during
  verification: the EMA-against downgrade is NOT applied to
  rejection or break-retest setups — they are counter-trend by
  design, and it was killing the 12:15 rejection short when the
  1H EMA cloud had not flipped yet.
- **Break-and-retest entry (mode b).** Price breaks past the
  last held resistance/support (close beyond the level), then
  retests it (returns to the level zone and closes on the trade
  side on a displacement candle, with an FVG in the break
  direction) — `BREAK_RETEST_LONG` / `BREAK_RETEST_SHORT`. It
  bypasses the trend gate (the break IS the trend change) but
  only **with** the daily bias. The result carries
  `held_bar_time`, `break_bar_time` and `retest_bar_time` so the
  setup is auditable. Fired 4 Dec 10:45: break-and-retest of
  the Session High 27,621.2 (held 06:45, broke 07:15, retested
  10:30), entry 27,612.7, stop 27,538.8, target 27,834.4, HIGH
  — near-identical to the live 10:50 approval that morning.
- **Anticipation — armed plans, NOT limit orders.** The city
  pre-computes the nearest key levels on each side with the
  direction to look for and the trigger (rejection off the
  level, or break + retest) BEFORE price arrives; the entry
  fires when price enters the zone and the trigger conditions
  are met. Shown label-only at the top of the OPEN KEY ZONES
  expander (level, price, direction, trigger, distance, status
  AT_ZONE / APPROACHING / ARMED, with-bias) plus the daily-bias
  caption. No resting orders are placed — the held
  auto-pending-orders build stays parked.

Backtest (7-day one-open-trade walk, 27 Nov–4 Dec 2026, same
method as the auto-orders backtest): Nasdaq 8 closed, 3W/5L,
+4.0R, 37.5% win rate, +0.50R expectancy; gold 11 closed,
4W/7L, +5.0R, 36.4%, +0.45R; combined 19 closed, 7W/12L,
**+9.0R, 36.8% win rate vs 25% breakeven at 1:3, +0.47R
expectancy** — not losing, so it pushed live. The new layer is
P&L-neutral on that window: the old code (12fa45da) produces
the identical 19 trades — all rejections, which bypass the new
trend-branch rules by design. Caveats for the Saturday review:
the 15-day signal-level walk (every approval as a trade, which
double-counts persistent rejection approvals) is below
breakeven at −12.0R / 23.8% — pre-existing (old code −8.0R),
not caused by this layer; the 4 break-retest signals in it all
lost (−1R each, n=4, too small to judge); `COUNTER_BIAS` and
`LOW_CONFLUENCE` never fired in 1,978 evaluations (both are
safety nets, not live gates, in this data).

## Level-based targets — significant levels only (added 2026-12-04)

The take-profit is the next SIGNIFICANT key level in the
direction of the trade, not a mechanical 3R (Andy 2026-12-04:
the DEMO-004 target 26,630 was a big ask after the move had
already happened — it was entry minus 3× the stop, not a
level). `agents/entry_validator.py: select_level_target()`
(same code in `xauusd/agents/`):

- **Significant levels only.** Targets are supply/demand zones
  (near edge), swing highs/lows, session highs/lows, daily
  highs/lows (PDH/PDL), weekly highs/lows (PWH/PWL), and
  double-top/double-bottom patterns. The nearest one beyond
  entry is the target.
- **FVGs are resistance areas only.** An FVG is an area where
  price meets resistance — never a destination to aim at, so no
  FVG (open or inverted) is ever a target, in either direction.
  FVGs keep their existing roles as strength confirmation (for
  example the rejection setup's FVG leg). Pivots and POC/VAH/VAL
  are waypoints, not destinations, and are excluded too. They
  all stay in the level set for the guard, armed plans and
  display — only target selection excludes them.
- **Minimum target distance.** A level must sit at least
  0.5× the guard distance from entry to be a target (50 pts
  Nasdaq / 7.5 pts gold), so a level 1–2 pts from entry can
  never be one. In-session killzone extremes within guard
  distance of the entry are also excluded (they are where price
  already is, not a destination).
- **3R fallback.** When no significant level lies in the
  trade's direction within 10× the guard distance (1,000 pts
  Nasdaq / 150 pts gold), the target falls back to the old
  mechanical 3R. Stops are unchanged, position sizing is
  unchanged (1% risk), and already-open trades keep their
  recorded targets — the rule applies to new trades only.
  `risk_reward` is stored as the actual level-based R, so the
  demo close logic pays the real R instead of assuming 3.0.
  No minimum-R gate was added — a late entry honestly produces
  a poor level-based R (DEMO-004's would be ~0.5R), and that is
  reported for the Saturday review, not hidden.

First version ("nearest key level", same day) was built,
verified and HELD, not pushed: it made the city a
micro-scalper (7-day walk 76 closed, 68W/8L, +5.19R, but
median win 0.10R Nasdaq / 0.11R gold, 66 of 68 wins under 1R,
several 0.00–0.01R wins on targets 1–2 pts from entry, 77
trades/week vs 21 with 3R) and the ideal-trade replay proved
the mismatch — a short at 27,656 targeted a 1H FVG at
27,557.35, not the 26,964 low.

Backtest (7-day one-open-trade walk, 27 Nov–4 Dec 2026, same
method): Nasdaq 20 closed, 12W/8L, 60.0% win rate, +9.18R,
+0.46R expectancy, median win 0.90R, zero near-zero wins;
gold 24 trades (23 closed), 11W/12L, 47.8%, +7.62R, +0.33R
expectancy, median win 0.74R, zero near-zero wins; combined
43 closed, 23W/20L, **+16.80R, +0.39R expectancy**. Zero 3R
fallbacks — every trade found a significant level. Trade count
(44/week vs 21 with 3R) is higher because level targets close
sooner than 3R targets — the R distribution shows real moves,
not scalps. Replays: DEMO-004 targets the LNDN KZ low
26,971.55 (R 0.49); gold DEMO-005 targets the LNDN KZ low
3,647.81 (R 0.92); gold DEMO-003's control target is 3,778.105
(LNDN KZ high, R 5.99) — never reached (max high 3,772.08),
so it would have stopped out at −1R instead of the live +3R
win; level targets cut both ways. Open questions for
Saturday: an FVG sat between entry and target on 23 of 44
trades (12W/10L, +4.81R combined) — no evidence it needs a
rule, reported not guessed. And the ideal trade (short 27,656)
now targets the in-session Asia low 27,538.8 (R ~3.5 with the
stop above the Asia high at 27,689.4), not the 26,964 day low
— "nearest significant level" still picks the closest session
extreme, so reaching the day low needs a skip-to-major-level
rule if Andy wants it.

## 5M entry trigger — first 5M rejection at the armed level (added 2026-12-04)

The city was still missing the moves: it shorted at 27,035,
~620 pts below the top (Andy 2026-12-04: "Right now it's still
missing any of the moves"). Cause was confirmation lag — the
rejection setup waited for the 15M close back + displacement,
which only arrives after price has left the level (replay fired
12:15 at 27,501.7; live fired 15:14 at 27,035). The fix moves
the TRIGGER down a timeframe while the plan stays armed on the
higher ones. `agents/setup_engine.py` (same code in
`xauusd/agents/`): `detect_5m_rejection_setup()` and the 5M
retest leg of `detect_break_retest_setup()`:

- **Arming is unchanged.** The plan is pre-decided at the level
  (level + direction + daily bias) with 4H/1H/15M agreement.
  The 15M stays as the strength confirmation for ARMING the
  plan — including the FVG leg (the freshest FVG in the trade
  direction must sit on the far side of the rejection) — it
  stops being the TRIGGER.
- **The trigger is the first 5M rejection at the armed level:**
  a 5M candle that sweeps the level and closes back, or prints
  displacement in the trade direction. Only plans price is AT
  or APPROACHING fire (that is the staleness guard). The trigger
  stays live for `FIVE_MIN_TRIGGER_LOOKBACK = 3` closed 5M
  candles (15 minutes — the live engine evaluates about every
  15 minutes on watch visits). 5M is entry timing only (Andy's
  timeframe rule). Applies to both entry modes at armed levels:
  rejection setups and break-retest setups (for break-retest
  the break is still read on 15M; only the retest is timed
  on 5M, and the break may be the latest 15M candle). The
  15M rejection / break-retest paths stay as fallbacks for
  rejections the 5M trigger misses. The trend branch, the
  key-level proximity guard and the 15-minute post-open settle
  window are unchanged — a 5M trigger inside the settle window
  still waits. Stops are unchanged (beyond the level); targets
  use the live level-based rule. The setup result carries
  `trigger_timeframe` ("5M" / "15M" / None for trend setups)
  so entries can be measured against their levels.
- **No skip-to-major-level logic.** The ideal trade's TARGET
  (26,964) is a separate Saturday decision: a short at 27,656
  targets the in-session Asia low 27,538.8, not the day low.
  This build fixes the ENTRY only.

Replays (real OANDA candles, 4 Dec 2026): the morning's first
5M short fires 10:05 — Session High 27,594.8, entry 27,556.5,
stop 27,641.25, target 27,489.35 (R 0.79) — a false start, it
stops out when price makes 27,688 at 11:15. The top rejection
fires 11:40 — 1H Bullish FVG (IFVG) 27,639.15, entry 27,584.7,
stop 27,697.4, target 27,507.45 (NYPM KZ low, R 0.69) — 83 pts
better and 35 minutes earlier than the old 12:15 entry
(27,500.3), 71 pts below Andy's ideal 27,656. The Asia low
27,538.8 was skipped as the target because it sits only 45.9
pts below the entry — under the 50-pt minimum target distance.
The 00:41 DEMO-003 long still WAITs (a 5M rejection long
formed but the settle window held it — 11 minutes after the
New York open). Gold DEMO-003's control still forms as an
FVG_RETEST LONG (entry 3,757.56, stop 3,749.025, target
3,778.105, R 2.41); the +3R → −1R outcome change is from the
level-targets build, not this one.

Backtest (7-day one-open-trade walk, 27 Nov–4 Dec 2026,
level-based targets throughout). 5M cadence (the trigger as
designed): Nasdaq 51 closed, 27W/24L, +8.58R, +0.17R
expectancy, median win 0.84R, median entry-to-level 34.7 pts,
false-start rate 47.1%; gold 43 closed, 24W/19L, +12.29R,
+0.29R expectancy, median win 0.91R, median entry-to-level
7.08, false-start rate 44.2%; combined 94 closed, 51W/43L,
**+20.87R, +0.22R expectancy**, zero re-fires. 15M cadence
(the live deployment cadence): combined 80 closed, 36W/44L,
+18.11R, +0.23R expectancy. Old trigger at the same 5M
cadence: combined 61 closed, 38W/23L, +21.83R, +0.36R
expectancy, median entry-to-level 89.3 pts Nasdaq / 14.33
gold. Entries are measurably closer with the 5M trigger —
Nasdaq 34.7 vs 89.3 pts (5M-triggered subset 29.8), gold 7.08
vs 14.33 (subset 4.98) — about 2–3× closer. Honest trade-off:
total R is flat vs the old trigger (+20.87R vs +21.83R) and
expectancy per trade is lower (+0.22 vs +0.36), because the
faster trigger takes more trades (94 vs 61) at a lower win
rate (54% vs 62%) — the extra false starts (47%/44% vs
37%/38%) roughly eat the earlier entries' edge. The 5M-
triggered trades themselves are profitable on both towers
(Nasdaq +9.65R, gold +12.72R). The gain is entry quality —
entries at the level instead of 150–600 pts late — not P&L.
Push gate passed (not losing; entries measurably closer).

## NEWS — high-impact economic calendar (display only, added 2026-12-04)

A collapsed **OPEN NEWS · HIGH-IMPACT EVENTS** dropdown sits directly
above the KEY ZONES panel on each tower (same shared calendar on both).
It changes nothing about trading — no gate, no vote, no rule — it only
shows what is coming, so the city (and Andy) are never blind-sided by
a CPI or NFP print:

- **Source:** Forex Factory's free weekly calendar XML
  (`nfs.faireconomy.media/ff_calendar_thisweek.xml`, no API key).
  The forexfactory.com host is Cloudflare-blocked from the server
  and the cdn-nfs host does not answer — verified live 2026-12-04.
  Feed times are UTC (verified: NFP reads 1:30pm = 8:30am US Eastern)
  and are converted to Brisbane time for display.
- **High-impact USD only** — CPI, Core CPI, PPI, NFP, unemployment,
  GDP, FOMC decisions/minutes, Fed speakers, retail sales, ISM. No
  medium/low clutter. Upcoming events for the next 48 hours, plus
  today's already-released events marked RELEASED. Forecast and
  previous shown where the feed provides them.
- **Warning banner (always visible, above the dropdown):** when a
  high-impact event is within 30 minutes either side of now —
  "⚠️ HIGH-IMPACT NEWS — Non-Farm Employment Change in 25 min —
  expect volatility."
- **Caching / failure:** the feed is fetched at most every 30 minutes
  (in-process cache); a failed fetch serves the cache while it is
  under an hour old, then the manual file `data/news_events.csv`
  (hand-maintained, header-only unless Andy adds a row), and
  otherwise shows "news feed unavailable" — never a crash, never
  stale events presented as current. Whether the city should avoid
  trading into news is a separate decision for Andy, not this build.
  Module: `execution/news_calendar.py` (stdlib only).

## Demo trading (paper)

**Demo only — no real orders, ever.** When the city is ON and the Final
Decision returns `TRADE_APPROVED`, the plan is recorded as a demo trade in
the tower's own log — `data/demo_trades.csv` (Nasdaq) or
`data/demo_trades_xauusd.csv` (gold) — and shown in the dashboard
("DEMO TRADING" panel, with totals, win rate and average R). While the
city is OFF, nothing is recorded even on `TRADE_APPROVED` — see "City
on/off switch" above.

**One log per tower, enforced in code.** Each tower passes its own log
file and symbol (`US100` / `XAU/USD`) explicitly to the demo recorder,
and the recorder only counts, updates and charts rows of that tower's
symbol. This matters because Streamlit runs each visitor session in its
own thread in one process: the original code pointed one shared module
global at "the current tower's log", and on 2026-12-03 two sessions
racing wrote a Nasdaq plan (DEMO-001, `LIVE_OANDA_US100`, ~27k prices)
into the gold log, where a $3,731 gold bid instantly closed it -1R and
its lines squashed the gold chart. The fix also refuses to close a
trade against a price more than 2x from its entry, and the chart
skips any trade more than 5x outside its candles' price range, so a
stray cross-instrument row can never corrupt a tower's counts or
chart again. A stray row already in a deployed log is ignored by
that tower (not counted, not closed, not drawn) rather than deleted.

Log format (`data/demo_trades.csv`):

```csv
trade_id,mode,opened_at_utc,opened_at_brisbane,session,symbol,direction,setup_type,setup_quality,entry,stop,target,risk_reward,position_size,risk_amount,status,closed_at_utc,closed_at_brisbane,close_price,outcome_r,close_reason,source
DEMO-001,DEMO,2026-12-03T06:05:33+00:00,2026-12-03T16:05:33+10:00,Asia,NQ1!,LONG,LIQUIDITY_SWEEP,HIGH,24810,24760,24960,3,20.0,1000.0,CLOSED_WIN,2026-12-03T06:05:33+00:00,2026-12-03T16:05:33+10:00,24960,3.0,TARGET_HIT,SIMULATED
```

### Pending orders — "tell the city when to trade" (added 2026-12-04)

Andy can tell the city a trade he wants taken at a key level — for
example SHORT at 27,280, stop 27,330, target 26,987. The order lives
in `data/pending_orders.json` (same GitHub-backed persistence as the
demo logs) and the city watches the live price: a SHORT fills when
the bid trades up to the entry level, a LONG when it trades down to
it. On fill the paper trade is recorded in the tower's demo log
through the existing recorder — setup `ANDY_CALL`, source
`PENDING_ORDER_<id>_<feed>` — and the order is marked FILLED with
the fill time/price and the demo trade id. A fill is never recorded
twice (reconciled against the demo log by order id), and if the
tower already has an open demo trade the fill waits and retries.
Orders are added and cancelled from the "OPEN PENDING ORDERS"
dropdown on each tower (direction, entry, stop, target, note; the
stop must sit on the correct side of the entry and the target on
the opposite side, or the order is refused). Cancelling marks an
order CANCELLED — orders are never deleted. Fills respect the
city on/off switch (no fills while the city is OFF). Demo only —
a pending order can never place a real order. First directed
trade: Nasdaq DEMO-002, SHORT entered live 00:17 on 4 Dec 2026
(entry 27,233, stop 27,330, target 26,987), called by Andy after
price touched the 27,280 zone.

### Persistent demo log (hardened 2026-12-03 — see History below)

The log files live in this repo (`data/demo_trades.csv`,
`data/demo_trades_xauusd.csv`) and the repo is the source of truth
(`execution/github_log.py`, pure stdlib, no new dependency):

- **On startup** the app downloads each log from the repo's public
  raw URL (no secret needed to read) and merges it into the local
  file, so a fresh deploy starts from the last saved log instead
  of an empty one.
- **On every write** (a trade recorded or closed) a hook pushes the
  merged log back to the repo via the GitHub Contents API,
  synchronously, with up to 3 attempts (1s, 2s backoff) and a
  read-back verification that every local trade is present in the
  repo afterwards. A push that cannot be verified reports failure
  — it never claims success on an unverified write.
- **Writes are serialised:** a process-wide lock spans each
  read-modify-write in `execution/demo_trader.py`, so two
  Streamlit sessions approving at the same moment cannot
  overwrite each other's rows.
- **Merge, never overwrite:** local and remote rows are unioned by
  `trade_id` (a CLOSED row wins over an OPEN row for the same id),
  so one session can never wipe another session's trade, and each
  tower pushes only its own file.
- **A failed push is visible and retried:** the dashboard shows
  the persist status under each tower's DEMO TRADING panel and
  retries a failed push on the next render, so a transient GitHub
  blip no longer means a silently lost trade.

**One thing Andy must add for this to work end to end:** a GitHub
token in Streamlit Secrets. Without it the app can still *read* the
committed log, but it cannot *write* new trades back, so trades
recorded between pushes are still at risk on a redeploy. In the
Streamlit Cloud dashboard for this app: Settings → Secrets, add

```toml
GITHUB_TOKEN = "<his fine-grained PAT>"
```

— the same fine-grained PAT already used for pushing code to this
repo (Contents: Read and write on `oniwldn/AI-Trading-City`),
straight double quotes like `OANDA_API_TOKEN`. Then reboot the app.
The dashboard shows a line under each tower's DEMO TRADING panel:
"💾 Demo log saved to GitHub" once the token is present and the
last push verified, a "⚠️ Demo log NOT saved to GitHub yet"
warning while a push has failed and is being retried, or a
local-only warning while no token is set. The token is never
written to the repo, never logged, never printed.

History: on 2026-12-03 the log lived only in Streamlit's
per-deployment storage and a wake from sleep wiped it — the first
real demo trade, DEMO-001 (Nasdaq LONG 21:02, entry 27213.6, closed
−1.0R STOP_HIT), vanished from the dashboard. Andy chose a fresh
start rather than restoring it, so both logs start at 0 trades.

The same day the first version of this persistent log lost a
second trade: a Nasdaq SHORT approved at 23:01 (entry 27033.5,
stop 27039.565, target 27014.31, FVG_RETEST, 6/6 SHORT 80%) was
never recorded, while the gold LONG from the same minute landed.
Diagnosis (reproduced with mocked HTTP, no network): the push ran
fire-and-forget in a daemon thread with failures swallowed; three
concrete bugs — (1) the up-to-date check compared raw strings, so
an empty local read against a CRLF remote reported "already up to
date" while pushing nothing; (2) no write lock, so 8 concurrent
writes kept 1 of 8 rows; (3) only 409s were retried, so a single
transient GitHub 500 ended the push silently. The fix (same day):
synchronous verified pushes with retries on any failure, a
write lock across each read-modify-write, an empty-read guard, and
a visible persist status with retry-on-render in the dashboard.
The lost trade was restored as CLOSED_LOSS −1.0R STOP_HIT
(close = stop 27039.565, breach verified: M15 23:00–23:15 high
27156.3, live bid 27149.2 observed 23:14), clearly marked
RECONSTRUCTED in its source field. It belongs in the Week 1
journal record for the Saturday coaching review.

### Demo-log sync fix (2026-12-04 — display only)

On 2026-12-04 the dashboard showed phantom demo trades (Nasdaq LONGs
around 24,884–25,017, a 2.0R win, a gold SHORT at 3,825.35) that never
existed in this repo: the app rendered the container's local log files
verbatim, and the once-per-process GitHub sync marked itself done
*before* running, so one failed fetch at startup poisoned that process
for its life and the stale local file rendered with no warning. The fix:
the app deletes the local demo logs at process start, re-syncs from
GitHub on every render (at most every 5 minutes), retries on failure,
and shows a visible "⚠️ DEMO LOG STALE — last sync failed HH:MM"
banner instead of presenting unverified rows. A failed fetch is now
reported as a failure, not as "no remote log" (`fetch_remote_csv`
returns None only on HTTP 404 and raises on other errors). A price
sanity guard also flags a tower bid more than 2% from the last good bid
("⚠️ PRICE LOOKS STALE") — display only, it never blocks trading.
No trading logic changed.

Rules:

- One demo trade open at a time. A second plan is not recorded while
  one is open, and the same plan is not re-recorded within 60 minutes
  (the dashboard re-runs the script on every refresh).
- An open trade closes when the current bid reaches its target
  (`CLOSED_WIN`, +risk-reward R — the level-based R, no longer always +3R) or its stop (`CLOSED_LOSS`,
  −1R). Outcomes use the bid price only — candle high/low tracking is a
  Stage 2 improvement.
- `source` is `SIMULATED` (fixed simulated candles), `LIVE_OANDA_US100`
  (live OANDA practice US100 CFD candles), `LIVE_ITICK_NQ1`
  (live iTick NQ1! futures candles), `LIVE_TWELVE_DATA` (live Twelve
  Data QQQ candles, fallback) or `LIVE_MT5` (live MT5 candles on
  Windows).
- `session` tags the session the trade opened in — Asia (09:00–18:00
  Brisbane), London (18:00–00:30), New York (00:30–07:00) or Closed
  (07:00–09:00) — so Stage 2 can compare sessions. **Tagging only:**
  the city never filters entries by session; it trades any session
  where a setup shows itself. Andy's strategy has historically done
  best in Asia and London, which US100 covers (nearly 24h) and QQQ did not.
- The log is the Stage 1 data-collection record: it is what gets
  reviewed to decide what needs tweaking for Stage 2. The log file is
  git-ignored runtime state — keep a copy outside the repo if it matters.

## Learning from trade histories (added 2026-12-03)

The city learns from trade histories — Andy's manual trades, and
histories shared by other traders — the same way it learned from his
manual +3.12R trade. **Learning only, by Andy's rule: nothing learned
here changes a trading rule or gate, no learned pattern becomes a hard
block or veto, and the War Council never reads it for a vote.** The
dashboard shows it in the "LEARNING FROM TRADE HISTORY" panel on each
tower (stats filtered to that tower's symbol, with sample sizes shown).

How it works (`execution/trade_history.py`, stdlib only):

- **Standard format** — `data/trade_history_template.csv`. One row per
  trade: `date,symbol,direction,entry,stop,target,target_level,r,outcome,`
  `session,setup_tags,source,trader,notes`. Copy the template, fill it
  in, drop the file in `data/trade_histories/` (see
  `data/trade_histories/README.md` for the column guide).
- **Seeded sources** — `data/manual_trades.csv` (Andy's manual trades)
  and `data/trade_study_cases.csv` (the 17 screenshot study cases from
  Jan 2026). `data/historical_trades.csv` is deliberately NOT loaded
  here: it is the same 17 cases in the Trade Journal's legacy format,
  and loading both would double-count them.
- **Demo trades are never included** — they are the city's own history
  (`data/demo_trades*.csv`) and stay separate, labelled DEMO.
- **Setup-only cases** — rows with no recorded outcome are kept: they
  teach setup patterns (what the trade looked like) but are excluded
  from every win-rate and average-R number.
- **Honest sample sizes** — win rate is only shown once at least 5
  decided trades exist; until then the panel shows the count instead,
  so a 1-trade "100% win rate" is never overstated. Every stat carries
  its n.
- **Bad rows are reported, never silently dropped or guessed** — a row
  with no usable symbol is dropped and reported; a bad number or
  direction keeps the row with that field blank and a note in the
  import report (shown in the panel's IMPORT NOTES expander).
- **Output** — `data/learned_patterns.json` (regenerated by running
  `python3 execution/trade_history.py` from the repo root), plus a
  human-readable note in `agent_notes/trade-history-learning-2026-12-03.md`.

What else works as a history source: a broker statement or MT5 history
export re-typed into the template (a few minutes per trade), or
screenshots — type the trade into the template, or send the screenshot
to Oni and he will log it. The importer does not read images.

Seeded learning (2026-12-03, day one): 18 records (1 manual + 17 study
cases). Only 1 decided trade — Andy's manual US100 LONG, +3.12R WIN —
so no win rate is shown anywhere yet. Most common setup pattern: FVG
(12 of 18 records). Most common target: London High (1). Gaps: 17 of 18
records have no recorded outcome, and no decided gold trade exists yet.

## Weekly journal — in the app (added 2026-12-03)

The trading journal lives in the app as a third tab, **📖 JOURNAL**,
next to the two towers. It reads `JOURNAL.md` at the repo root and
renders it in the app, so Andy can read it from his phone. It is the
same journal as the document in Muse — the Saturday coaching review
appends a new entry to **both** (this file and the Muse document) each
week, and never rewrites earlier entries.

Each entry covers one Monday-to-Friday trading week: the week's trades
in a table (date, tower, direction, setup, entry, stop, target, close,
result in R), a breakdown of every trade (what went right, what went
wrong), the week's lessons, and tweaks proposed / agreed / not taken.
Andy's manual trades appear only in a separate comparison section and
never count in the city's record. Standing rules: suggestions only
(nothing changes without Andy's approval), double top/bottom stays a
soft warning, do not over-filter, towers judged separately, every stat
carries its sample size.

Week 1 (starting Thu 3 Dec 2026) is seeded in the file: DEMO-001,
Nasdaq LONG opened 21:02 Brisbane, entry 27,213.6, stop 27,192.95,
target 27,275.55, closed stop-hit −1.0R (planned 3.0R), with the honest
note that its detailed setup evidence was lost in the dashboard log
wipe that night — the journal is the record from here on. The journal
is public, like the rest of the repo and the dashboard: trade records
only, no personal details.

## OANDA US100 (2026-12-03)

Andy wanted a LIVE candle feed: the iTick NQ1! feed turned out to be
quote-only on the free plan — its `/future/kline` returns empty data —
so its candles came from Yahoo Finance, ~10-min delayed. He chose
**OANDA practice** instead: free, real-time candles for **US100**, OANDA's
"US Nas 100" CFD (`NAS100_USD`), which trades nearly 24h (Sun–Fri
17:01–15:59 Chicago — roughly Mon 09:01 to Sat 07:59 Brisbane, daily
break roughly 07:59–09:01 Brisbane).

- **Feed:** OANDA v20 practice API (`data/oanda_us100.py`, free practice
  token from OANDA Manage API Access, practice host
  `api-fxpractice.oanda.com` — the live host is deliberately not
  supported). Candles endpoint
  `/v3/instruments/NAS100_USD/candles?granularity=<D|H4|H1|M30|M15|M5>&price=BA&count=<n>`
  needs only the token, no account ID; the live price is the latest 5M
  bar's bid/ask close (a real spread, not estimated). The snapshot
  measures `candle_delay_minutes` on every refresh so the delay is
  proven, not assumed. The iTick/Yahoo NQ1! hybrid stays as the
  fallback, then Twelve Data QQQ.
- **Instrument change, not a strategy change:** NQ1! futures → US100 CFD.
  Same ~27k price level and same chart shape, so the price scale is
  unchanged (simulated snapshot ~24,810, buffers 25/10, FVG ≥50/≥20,
  spread now real instead of 0.5 estimated). Strategy rules unchanged
  ($100k sim, 1% risk, 3R, War Council gates). Real execution route for
  a CFD is a Stage 2 decision; the city stays demo/paper only, practice
  account only, no real trades ever.
- **Live-verified 2026-12-03 17:57 Brisbane:** Andy's free OANDA practice
  token works (practice account 101-011-41182038-001). Correct symbol is
  **`NAS100_USD`** — `US100_USD` returns HTTP 400. Live pricing bid
  27,426.9 at 07:57:19 UTC; M5 last complete bar 07:50 UTC, current bar
  07:55 UTC; city's own feed parsed all 6 timeframes (D 300 / H4 300 /
  H1 500 / M30 200 / M15 200 / M5 100), bid 27,428.5, spread 2.1, measured
  `candle_delay_minutes` **2.87** (latest 5M bar in progress — effectively
  real-time). Live engines: 4H/1H/5M all BULLISH, setup LONG,
  KEY_LEVEL_REACTION_REQUIRED, entry NOT_VALIDATED → WAIT / NO TRADE.
  Demo test (temp log only): LONG recorded, Asia session, TARGET_HIT
  +3.0R. See `agent_notes/oanda-us100-2026-12-03.md`.

## NQ1! retarget (2026-12-03)

QQQ only trades US hours (00:30–07:00 Brisbane), so it could not cover
the Asia and London sessions where Andy's strategy does best. Andy
chose **NQ1!** — the continuous front-month E-mini Nasdaq 100 futures
contract (CME, ~24,800) — which trades nearly 24h (Mon 09:00 to Sat
08:00 Brisbane, 1h break 08:00–09:00 daily).

- **Feed:** Twelve Data does NOT carry NQ futures — NQ, NQ-1 and NQ1!
  all return HTTP 404 on /quote and /time_series (tested live with
  Andy's Twelve Data key). The feed is now **iTick** (`data/itick_nq.py`,
  free token from itick.org, $0/month time-limited, 5 REST calls/min):
  quote + 5M/1H/Daily kline per refresh (4 calls, 5-min cache), with
  15M/30M aggregated from 5M bars and 4H from 1H bars (iTick has no 4H
  kType). Twelve Data QQQ stays as the fallback. OANDA US100 CFD was
  the agreed fallback if no NQ1! route existed — it was NOT used,
  because iTick supplies genuine NQ1!.
- **Price scale restored:** the QQQ rescale (×0.026854) is reversed —
  simulated snapshot back to ~24,810, setup buffers 25/10 points, FVG
  STRONG ≥50 / MODERATE ≥20 points, look-ahead buffers 3.0/2.0, spread
  0.5 pts estimated (NQ tick is 0.25; iTick /quote has no bid/ask).
  Position sizer back to a 500-unit cap, 1 unit = $1 per point (demo
  units, not futures contracts — 1 NQ contract = $20/point).
- **Session tagging:** every demo trade is tagged Asia / London /
  New York / Closed by Brisbane time, for Stage 2 comparison. Entries
  are NOT filtered by session.
- **Still to prove:** live NQ1! data needs Andy's free iTick token —
  no token exists yet, so the live feed is implemented and tested
  against mocked iTick-format data, not yet against the real API.
  Real-time (vs delayed) is also unproven until that first live run.
  See `agent_notes/nq1-retarget-2026-12-03.md`.

## QQQ retarget (2026-12-03)

The city was built for NAS100 (~24,810) and first retargeted to US100,
but Twelve Data's US100 is a European ETF and its NDX is a German
company — neither is the Nasdaq 100. Andy chose **QQQ** (Invesco QQQ
Trust, Nasdaq 100 ETF, ~$666) instead. Everything price-scale dependent
was rescaled by the same factor, **666.26 / 24810 = 0.026854**, so the
relative geometry is unchanged:

- Simulated snapshot (`data/market_data.py`): all candle prices scaled
  by 0.026854 (last 5M close 24810 → 666.26); spread 2.0 points → $0.01.
- Twelve Data feed (`data/twelve_data.py`): symbol QQQ, estimated spread
  $0.01 (QQQ's typical 1-cent spread).
- Setup engine: zone buffer 25 → $0.67, key-level buffer 10 → $0.27.
- FVG strength: STRONG ≥50 points → ≥$1.34, MODERATE ≥20 → ≥$0.54.
- Look-ahead engine: minimum stop buffer 3.0 → $0.08, minimum target
  buffer 2.0 → $0.05 (the ATR multipliers dominate anyway).
- Everything else (key levels, displacement, liquidity sweep, trend
  alignment) is ratio- or ATR-based, so it scales automatically and was
  not changed.

**Strategy rules unchanged:** simulated $100,000 account, 1% risk,
3R targets, War Council gates. **Position sizing changed in form, not
in risk:** the sizer now works in QQQ *price units* — 1 unit = $1 per
$1 move in QQQ — with a 10,000-unit cap (the old 500-lot NAS100 cap
would reject every valid QQQ plan: 1% risk on a $1.34 stop needs ~746
units). These are demo units, **not shares**: a real QQQ share trade is
capped by account value (~150 shares on $100k at ~$666), so real share
sizing would risk far less than 1% on a $1.34 stop. Real execution
(CFD / futures / options / shares) is a Stage 2 decision. R outcomes
in the demo log are unaffected by position size.

## Files

| Path | What it is |
| --- | --- |
| `main.py` | Command-centre CLI on simulated data |
| `app.py` | Streamlit dashboard (Mordor V3) — the only dashboard; see below |
| `agents/` | Analysis engines (structure, liquidity, FVG, setup, War Council…) |
| `data/` | Market data (OANDA US100 CFD primary, iTick/Yahoo NQ1! hybrid fallback, Twelve Data QQQ fallback, MT5, simulated), source abstraction (`market_source.py`), historical trade CSVs, demo-trade log |
| `execution/` | Trade-plan builder, trade manager (simulation only), demo-trade recorder |
| `risk/` | Risk manager, position sizer, trade validator |
| `strategy/` | NQ supply & demand strategy rules |
| `dashboard/AI_Trading_City_Dark_Tower.glb` | 3D city model (not currently referenced by `app.py`) |

> The old `dashboard/app.py` was a near-duplicate of `app.py` (identical
> Python, only embedded 3D lava/lighting constants differed) and
> `dashboard/app_BACKUP.py` was stale and broken — both were removed in
> Stage 1. What differed, for the cosmetic work later: the duplicate used
> a lower tone-mapping exposure (1.55 vs 3.0), darker self-lit lava
> materials, extra hot pools and point lights between the towers, lava
> placed on the inner faces of the mountains, and dark raised banks
> around the molten channels.

## Security notes

- **No credentials are needed to run this.** Do not add broker logins,
  passwords, API keys or tokens to the code. API keys live in environment
  variables or `.env` (git-ignored), or in Streamlit Community Cloud's
  Secrets field when hosted. `OANDA_API_TOKEN` is the key the live feed
  needs; `ITICK_API_KEY` and `TWELVE_DATA_API_KEY` are the fallback
  feeds' keys.
- The repo used to contain hardcoded values (Telegram bot token in
  `agents/Notifications/telegram_alerts.py` and `telegram_bot.py`, webhook
  secret in `agents/Notifications/tradingview_webhook.py`). Those were
  removed in Dec 2026 and now read from environment variables
  (`TELEGRAM_BOT_TOKEN`, `WEBHOOK_SECRET`). The Telegram token was rotated
  via @BotFather; the webhook secret still needs rotating — pick a new one
  and update TradingView to match. The old values remain in the public
  repo's git history; rotation is what protects them.
- The TradingView webhook binds to `127.0.0.1` only.

## Known limitations (as of 2026-12-03, Stage 1)

- The OANDA US100 live feed is verified live 2026-12-03 17:57 Brisbane:
  practice token works, symbol is `NAS100_USD` (`US100_USD` returns
  HTTP 400), all 6 timeframes parse, measured candle delay 2.87 min
  (5M bar in progress — effectively real-time), live engines give
  WAIT / NO TRADE. Demo test in a temp log: +3.0R, Asia session.
  Real `data/demo_trades.csv` still does not exist (0 real demo trades).
- The iTick NQ1! fallback feed's quote is real-time (tested live:
  NQ $27,480.75 at 07:39 UTC), but its candles come from Yahoo Finance
  and are ~10-min delayed. Its spread is estimated (0.5 pts; NQ tick
  is 0.25) — iTick /quote has no bid/ask. 4H candles are aggregated
  from 1H bars and 15M/30M from 5M bars, so their history is shorter
  than the old Twelve Data feed.
- Live data via MT5 still needs Windows; on Linux/macOS only the iTick
  / Twelve Data feeds, the simulated path and market-closed dashboard
  mode work.
- On Streamlit Community Cloud the app sleeps after 12 hours without a
  visitor and the demo-trade log can reset on restart/redeploy — it is
  not a durable database. See the hosted-access section above.
- `agents/mt5_connection_test.py` and `agents/mt5_time_diagnostic.py` import
  MetaTrader5 directly, so they only run on Windows with MT5 installed.
- `data/rule_extraction.csv` is empty (0 rows); `historical_trades.csv` and
  `trade_study_cases.csv` each hold 17 records, none marked VERIFIED.
- Demo-trade outcomes use the current bid price only; candle high/low
  tracking is not done yet.
- The simulated scenario in `data/market_data.py` is one fixed bullish
  setup — it is not a backtest. Nothing has been backtested end-to-end
  against real historical data.
- No tests or CI in the repo yet (ad-hoc test scripts live in /tmp, not
  committed).
- Streamlit 1.68 warns that `st.components.v1.html` (used for the 3D
  city) will be removed in a future version — the city embed will need
  migrating to `st.iframe` before then.
- Cosmetic / visual design of the 3D city is unfinished (Stage 1 was
  functional fixes only). Outstanding cosmetic items: 3D lava/lighting
  tuning (see the `dashboard/app.py` note above), tower/building polish,
  and the unreferenced `dashboard/AI_Trading_City_Dark_Tower.glb` model.
