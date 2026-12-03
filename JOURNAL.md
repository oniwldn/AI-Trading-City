# Trading City Weekly Journal

**MORDOR · DEMO TRADING ONLY**

Every demo trade the city takes — broken down together, week by week: where it went right, where it went wrong, and what we tweak next.

> This file is the journal as it appears in the app (JOURNAL tab). The same journal also lives as a document in Muse. Each Saturday morning (~08:20 Brisbane), after the Friday New York close, the coaching review appends a new entry to **both** — this file in the repo and the document in Muse — and never rewrites earlier entries.

| About | Detail |
| --- | --- |
| Towers covered | Nasdaq Tower (NAS100_USD on OANDA practice) and Gold Tower (XAU_USD on OANDA practice) — kept separate, each with its own record |
| Review rhythm | Trading week runs Monday to Friday. Review and new entry on Saturday morning (~08:20 Brisbane), after the New York close on Friday, alongside the coaching review |
| Journal rule | Entries are appended, never rewritten. A week with no trades still gets an entry — and says so |
| Money rule | Demo / paper trading only. Nothing in this journal is a live trade |

## How the weekly sit-down works

This journal is the shared record for the weekly review. Each week adds one entry with the same shape, so weeks can be compared like-for-like:

1. **The week's trades, in a table.** Date and time (Brisbane), tower, direction, setup, entry, stop, target, how it closed, and the result in R.
2. **A breakdown for every trade.** Two short parts — what went right and what went wrong — written plainly enough to argue with at the sit-down.
3. **The week's lessons.** Only patterns that actually showed up in the trades. One lucky trade is not a system, and the sample size is always stated.
4. **Tweaks: proposed, agreed, not taken.** Every suggestion is recorded with its outcome, so a rejected idea is not quietly re-proposed next week.

The coaching review and this journal run together on Saturday morning (~08:20 Brisbane), after the New York market closes on Friday night, so the full Monday-to-Friday week is in before anything is judged: the review brings at most one or two suggestions, and this journal is where the decision on each one is kept. The rest of the weekend is off.

## Standing rules for tweaks

- **Suggestions only.** Nothing in the city changes without Andy's approval first.
- **Warnings stay warnings.** A double top or double bottom is a condition of a structured candle formation — it makes part of the council abstain on trades heading into the level. It is not a hard block or a veto.
- **Do not over-filter.** Adding too many rules risks the city trading rarely, or not at all. Keep it permissive: the main gate stays 4H + 1H + 15M trend alignment, with 5M used only for entry timing.
- **Separate the towers.** Nasdaq and gold are judged on their own records, never blended into one score.
- **Count honestly.** Every statistic carries its sample size. Small samples get described, not celebrated.

## Week 1 — Week starting Thursday 3 December 2026

The city's first journal week. Mordor was fired up on the night of Thursday 3 December, and the city took its first recorded demo trade that evening. One honest gap in this week's record: the dashboard demo log was wiped when the app woke from sleep that night, so the detailed setup notes for the trade did not survive. Andy chose a fresh start rather than restoring it, so this journal is the record from here on — and Week 1 is deliberately thin where the evidence is thin.

### Week 1 at a glance

| Measure | Nasdaq Tower | Gold Tower |
| --- | --- | --- |
| City demo trades | 1 | 0 |
| Wins / losses | 0 wins / 1 loss | — |
| Net result | −1.0R | — |
| Best planned R on offer | 3.0R (DEMO-001 target) | — |
| City state at week start | On — fired up Thu 3 Dec evening | On — same switch, both towers |

*Sample size warning: one trade proves nothing in either direction. Week 1 is a starting line for the record, not a verdict on the city.*

### Week 1 trades — the city

| Trade | Opened | Tower | Dir | Entry | Stop | Target | Closed | Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DEMO-001 | Thu 3 Dec 2026, 21:02 | Nasdaq / London session | LONG | 27,213.6 | 27,192.95 | 27,275.55 | Stop hit | −1.0R |

#### Breakdown — DEMO-001, Nasdaq long

**The numbers first:** risk was 20.65 points (entry 27,213.6 to stop 27,192.95) against 61.95 points to the target (27,275.55) — a planned 3.0R trade. It closed at the stop for −1.0R.

**What went right**

- The plan itself was disciplined: a defined entry, stop and target before the trade ran, with the target set at three times the risk rather than a hopeful distance.
- The loss was contained at exactly −1.0R. The stop did its job — a wrong idea cost one unit, not more.
- It traded. In its first evening on, the city found a setup it was willing to take instead of sitting idle — the permissive design working as intended.

**What went wrong**

- The stop was hit, so on this occasion the entry or the stop placement was wrong for the move that followed — with a 20.65-point stop on Nasdaq, there is very little room for ordinary noise before the trade is over.
- The detailed setup evidence did not survive the night: the dashboard log wipe took the sweep, displacement, fair value gap (FVG) and War Council detail with it, so this breakdown cannot say which part of the setup failed. That is a record-keeping failure, not just a trading one.

**Questions for the sit-down**

- Is a stop around 20 points on Nasdaq too tight for the London session, or was this entry simply early?
- Now that the journal exists, is the per-trade capture (see the checklist at the back) enough that the next stopped trade can be broken down properly?

### For comparison — Andy's manual trade, same day

Not a city trade, and not counted in the city's record. It is kept here because it is the standard the city is learning from, and because the contrast with DEMO-001 is the most useful thing in Week 1: Andy's win came off a sweep of the lows with a wide, level-based target, while the city's first trade was stopped on a much tighter leash.

| Trade | Date | Market | Dir | Entry | Stop | Target | Result | Session |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Manual | Thu 3 Dec 2026 | US100 | LONG | 27,188.3 | 27,087.8 | 27,501.9 | +3.12R (win, +313.6) | Asia |

- **Setup:** long off the lows after a liquidity sweep, entered around 10:00 Brisbane and closed at target around 15:00.
- **Target logic:** the London High (previous day high area). Levels in play were the Asia High, London High/Low, previous day and week highs/lows, and the volume-profile point of control around 27,340–27,360.
- **Risk shape:** 100.5 points of risk for 313.6 points of reward — roughly five times the stop distance the city used on DEMO-001, on a trade in the same market on the same day.

### Week 1 lessons and tweaks

| Item | Detail | Status |
| --- | --- | --- |
| Lesson | A −1R stop-out with the setup detail lost cannot be coached. Capturing the full setup at entry matters as much as the trade itself. | Recorded |
| Lesson | Stop distance is the clearest difference between the city's first trade (20.65 pts) and Andy's manual win (100.5 pts). One trade each — an observation to watch, not a rule to write. | Watch in Week 2 |
| Tweak | This journal itself: a weekly entry per week, appended by the Saturday coaching review, so no future week's detail is lost with a dashboard log. | Agreed — created 3 Dec 2026 |
| Tweak | No change to entries, stops, gates or warnings this week. | Agreed — nothing changed |

## Template — copy this block for every new week

Each Saturday morning, after the Friday New York close, add the new week above this template (or below the last entry — one consistent order, kept every week), fill in every section, and leave a section honestly empty rather than filling it with guesses. Delete this instruction paragraph from the copied block.

### Week N — Monday [date] to Friday [date]

#### At a glance

| Measure | Nasdaq Tower | Gold Tower |
| --- | --- | --- |
| City demo trades |  |  |
| Wins / losses |  |  |
| Net result (R) |  |  |
| Best / worst trade (R) |  |  |
| Most common setup |  |  |
| Most common session |  |  |

#### The week's trades

| Trade | Opened | Tower | Dir | Setup | Entry | Stop | Target | Closed | Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
|  |  |  |  |  |  |  |  |  |  |

#### Breakdown — [trade ID]

Repeat this block once per trade.

**What went right**

- …

**What went wrong**

- …

**Questions for the sit-down**

- …

#### The week's lessons

- Lesson — and the trades that show it (name the trade IDs, and state the sample size).
- What the city missed this week — setups it let pass, and whether passing was right.
- What the city did well that should not be tweaked away.

#### Tweaks

| Tweak | Why | Status |
| --- | --- | --- |
|  |  | Proposed |
|  |  | Agreed |
|  |  | Not taken — and why |

#### Andy's manual trades this week (for comparison only)

Manual trades never count in the city's record. Note any here only where the comparison teaches the city something, with instrument, direction, entry, stop, target, result in R, session and the setup in one line.

## What to capture for every trade

A breakdown is only as good as what was recorded when the trade opened. Every city trade in this journal should carry:

- **When and where:** date and open/close times in Brisbane, tower and instrument, and the session — Asia, London, New York AM or New York PM — including whether it fell in the first hour after a session open.
- **The plan:** direction, setup type, entry, stop and target, the planned risk-to-reward, and the key level the target was aimed at (for example a session high/low, previous day/week high or low, daily pivot, or the volume-profile point of control).
- **The evidence:** 4H, 1H and 15M trend alignment; whether there was a liquidity sweep, displacement and a fair value gap; any warning in play, such as a double top or bottom, and which way it pointed.
- **The outcome:** close price and reason (target hit, stop hit, or closed another way), the result in R, and how long the trade ran.
- **One honest line:** in the breakdown, name the single thing that most decided the result — entry timing, stop placement, target choice, session, or the setup itself.

*Journal started Thursday 3 December 2026. Week 1 is the first entry — a short starter week; from here on weeks run Monday to Friday, and the next entry is added at the Saturday morning coaching review (first one Saturday 5 December 2026).*
