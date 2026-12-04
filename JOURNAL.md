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

## Week 1 — the full week (Thu 3 Dec – Fri 4 Dec 2026)

*Added Sat 5 Dec 2026 at the first Saturday coaching review. This completes the Week 1 record started above: the starter entry covered only the first trade as logged on the night of Thu 3 Dec; this entry covers every demo trade in the repo logs for the whole week, Thu 3 Dec evening through the Fri 4 Dec New York close (Sat 5 Dec 06:46 Brisbane). The starter entry is left exactly as written.*

*One record-keeping flag before the numbers: the starter entry's Nasdaq DEMO-001 (long, opened 21:02, entry 27,213.6) does not match the Nasdaq DEMO-001 now in the repo log (short FVG retest, opened 23:01, entry 27,033.5, marked RECONSTRUCTED after the log wipe). Both closed at −1R, so the week's net result is the same either way, and the tables below count the repo log as it now stands. The mismatch is recorded here rather than tidied away.*

### Week 1 at a glance (full week)

| Measure | Nasdaq Tower | Gold Tower |
| --- | --- | --- |
| City demo trades | 9 (8 closed, 1 open) | 8 (7 closed, 1 open) |
| Wins / losses (closed) | 1 win / 7 losses | 2 wins / 5 losses |
| Net result (R) | −5.5R | +1.43R |
| Best / worst trade (R) | +1.5R / −1.0R | +3.43R / −1.0R |
| Most common setup | Rejection short (4 of 9) | FVG retest (3 of 8) |
| Most common session | New York (5 of 9) | New York (4 of 8) |
| Open trades carried into Week 2 | DEMO-009 short, opened Sat 5 Dec 06:30 | DEMO-008 long, opened Sat 5 Dec 06:46 |

*Combined: 17 city demo trades, 15 closed — 3 wins, 12 losses, net −4.07R, win rate 20%. Average win +2.64R, average loss −1.0R, expectancy −0.27R per closed trade. Every trade risked $1,000 (demo). Two trades were still open at review time and are not counted in the totals above; they will be closed out in the Week 2 entry.*

*Sample size warning: fifteen decided trades is the city's whole record so far. It is enough to describe, not enough to condemn or crown anything.*

### The week's trades

| Trade | Opened (Brisbane) | Tower | Dir | Setup | Entry | Stop | Target | Closed | Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DEMO-001 | Thu 3 Dec 23:01 | Nasdaq / London | SHORT | FVG retest | 27,033.5 | 27,039.565 | 27,014.31 | 23:14, stop hit | −1.0R |
| DEMO-002 | Fri 4 Dec 00:17 | Nasdaq / London | SHORT | ANDY_CALL (directed) | 27,233 | 27,330 | 26,987 | 00:38, stop hit | −1.0R |
| DEMO-003 | Fri 4 Dec 00:41 | Nasdaq / New York | LONG | FVG retest | 27,432.6 | 27,217.45 | 28,078.05 | Fri 4 Dec 13:01, stop hit | −1.0R |
| DEMO-004 | Fri 4 Dec 15:14 | Nasdaq / Asia | SHORT | Rejection short | 27,035 | 27,170 | 26,630 | 22:30, stop hit | −1.0R |
| DEMO-005 | Fri 4 Dec 23:41 | Nasdaq / London | LONG | Break-retest long | 27,216.5 | 27,131.65 | 27,507.45 | Sat 5 Dec 00:13, stop hit | −1.0R |
| DEMO-006 | Sat 5 Dec 01:30 | Nasdaq / New York | SHORT | Rejection short | 26,882.5 | 27,059.4 | 26,697.75 | 03:01, stop hit | −1.0R |
| DEMO-007 | Sat 5 Dec 03:17 | Nasdaq / New York | SHORT | Rejection short | 27,031.8 | 27,109.9 | 26,914.4 | 04:15, target hit | +1.5R |
| DEMO-008 | Sat 5 Dec 05:19 | Nasdaq / New York | LONG | Rejection long | 27,004.1 | 26,882.25 | 27,137 | 06:03, stop hit | −1.0R |
| DEMO-009 | Sat 5 Dec 06:30 | Nasdaq / New York | SHORT | Rejection short | 26,846.6 | 26,938 | 26,697.75 | Still open | — |
| DEMO-001 | Thu 3 Dec 23:01 | Gold / London | LONG | FVG retest | 3,758.17 | 3,752.105 | 3,776.365 | 23:47, stop hit | −1.0R |
| DEMO-002 | Thu 3 Dec 23:50 | Gold / London | LONG | FVG retest | 3,753.43 | 3,749.025 | 3,766.645 | Fri 4 Dec 00:12, stop hit | −1.0R |
| DEMO-003 | Fri 4 Dec 00:12 | Gold / London | LONG | Liquidity sweep | 3,742.35 | 3,735.3 | 3,763.5 | 00:38, target hit | +3.0R |
| DEMO-004 | Fri 4 Dec 00:41 | Gold / New York | LONG | FVG retest | 3,766.44 | 3,735.3 | 3,859.86 | 07:44, stop hit | −1.0R |
| DEMO-005 | Fri 4 Dec 15:00 | Gold / Asia | SHORT | Rejection short | 3,673.2 | 3,693.17 | 3,613.29 | 23:41, stop hit | −1.0R |
| DEMO-006 | Sat 5 Dec 00:49 | Gold / New York | LONG | Break-retest long | 3,722.53 | 3,706.33 | 3,778.105 | 05:19, target hit | +3.43R |
| DEMO-007 | Sat 5 Dec 06:18 | Gold / New York | LONG | Rejection long | 3,785.79 | 3,781.52 | 3,845.8 | 06:30, stop hit | −1.0R |
| DEMO-008 | Sat 5 Dec 06:46 | Gold / New York | LONG | Break-retest long | 3,785.33 | 3,778.605 | 3,845.8 | Still open | — |

### Breakdown — Nasdaq DEMO-001, short FVG retest

**The numbers first:** risk was 6.07 points (entry 27,033.5 to stop 27,039.565) against 19.19 points to the target (27,014.31) — a planned 3.0R trade. It closed at the stop 13 minutes after entry for −1.0R.

**What went right**

- The loss was contained at exactly −1.0R; the plan had a defined stop and target before entry.

**What went wrong**

- A 6-point stop on Nasdaq is noise — price only had to breathe to take it out, and it did within one 15-minute candle. This is the same tight-stop shape as the starter entry's first trade (20.65 points), only tighter.

**One honest line:** stop placement decided this trade, not the setup.

### Breakdown — Nasdaq DEMO-002, short, Andy-directed

**The numbers first:** risk was 97 points (entry 27,233 to stop 27,330) against 246 points to the target (26,987) — a planned 2.54R trade, directed by Andy rather than a city setup. It closed at the stop 21 minutes after entry for −1.0R.

**What went right**

- The widest Nasdaq stop of the early week gave the idea room; the plan was Andy's own call, not the city's.

**What went wrong**

- Price ran straight through the stop in 21 minutes — a fast loss on a directed trade.

**One honest line:** not a city setup — excluded from the setup stats below, counted in the tower total because it sits in the demo log.

### Breakdown — Nasdaq DEMO-003, long FVG retest

**The numbers first:** risk was 215.15 points (entry 27,432.6 to stop 27,217.45) against 645.45 points to the target (28,078.05) — a planned 3.0R trade. It closed at the stop after about 12 hours 20 minutes for −1.0R.

**What went right**

- The plan aimed at a proper level-to-level move — the biggest planned reward of the week on this tower.

**What went wrong**

- The 215-point stop is the other end of the week's stop-size problem — 35 times the DEMO-001 stop on the same tower, same week. The trade then spent twelve hours grinding against the idea before stopping out; a retest that never confirmed.

**One honest line:** stop distance swung from 6 points to 215 points in a day — the city has no consistent answer for how much room a trade gets.

### Breakdown — Nasdaq DEMO-004, short rejection

**The numbers first:** risk was 135 points (entry 27,035 to stop 27,170) against 405 points to the target (26,630) — a planned 3.0R trade. It closed at the stop after about 7 hours 16 minutes for −1.0R.

**What went right**

- A clean rejection setup off a key level, the first live rejection trade on this tower; the stop was structure-sized, not noise-sized.

**What went wrong**

- The level did not hold — price pushed through the rejection zone and kept going. Seven hours of patience ended at the stop.

**One honest line:** the setup was right in shape; the level was wrong.

### Breakdown — Nasdaq DEMO-005, long break-retest

**The numbers first:** risk was 84.85 points (entry 27,216.5 to stop 27,131.65) against 290.95 points to the target (27,507.45) — a planned 3.43R trade. It closed at the stop 32 minutes after entry for −1.0R.

**What went right**

- Break-and-retest is Andy's second entry mode, and the trade followed it — break, retest, enter.

**What went wrong**

- It opened 11 minutes after the NFP release (23:30 Brisbane) — the only trade of the week inside 15 minutes of a major release — and the retest failed fast. Andy's own lesson from the week was to let an open settle about 15 minutes; this trade didn't.

**One honest line:** timing decided this one — the setup never got a fair test.

### Breakdown — Nasdaq DEMO-006, short rejection

**The numbers first:** risk was 176.9 points (entry 26,882.5 to stop 27,059.4) against 184.75 points to the target (26,697.75) — a planned 1.04R trade. It closed at the stop after about 1 hour 31 minutes for −1.0R.

**What went right**

- The stop was wide enough to survive noise; the trade had time to work.

**What went wrong**

- A planned 1.04R on a 177-point stop is a poor trade on paper — nearly two hundred points of risk for barely more reward. It lost, but even a win would have paid little for the risk.

**One honest line:** the risk-to-reward was the problem here, not the direction.

### Breakdown — Nasdaq DEMO-007, short rejection

**The numbers first:** risk was 78.1 points (entry 27,031.8 to stop 27,109.9) against 117.4 points to the target (26,914.4) — a planned 1.5R trade. Target hit after about 58 minutes for +1.5R. The Nasdaq tower's only win of the week.

**What went right**

- The rejection held this time, the target was a reachable next level, and the trade paid out in under an hour — the rejection setup working as designed.

**What went wrong**

- Little — the planned 1.5R is modest, and one win does not make the setup proven (rejections went 1-for-4 on this tower this week).

**One honest line:** the week's proof that the rejection setup can work — and that it needs the level to hold.

### Breakdown — Nasdaq DEMO-008, long rejection

**The numbers first:** risk was 121.85 points (entry 27,004.1 to stop 26,882.25) against 132.9 points to the target (27,137) — a planned 1.09R trade. It closed at the stop after about 44 minutes for −1.0R.

**What went right**

- The entry was at a level with a defined plan; the stop did its job.

**What went wrong**

- Another about-1.1R plan — the reward barely exceeds the risk, so the setup has to be right almost every time to make money. It wasn't.

**One honest line:** same lesson as DEMO-006 — thin planned R makes every loss expensive in expectancy terms.

### Breakdown — Nasdaq DEMO-009, short rejection — OPEN

Entry 26,846.6, stop 26,938, target 26,697.75 (planned 1.63R), opened Sat 5 Dec 06:30. No breakdown yet — the trade is live. It will be closed out in the Week 2 entry.

### Breakdown — Gold DEMO-001, long FVG retest

**The numbers first:** risk was 6.07 (entry 3,758.17 to stop 3,752.105) against 18.2 to the target (3,776.365) — a planned 3.0R trade. It closed at the stop after about 46 minutes for −1.0R.

**What went right**

- A defined plan with a 3R target.

**What went wrong**

- This is the trade Andy flagged on the night — a long chased into an extended run at 3,758.17 instead of waiting for the pullback into the 3,691–3,720 zone. Price pulled back; the 6-point stop had no room for it.

**One honest line:** entry timing, exactly as Andy called it on the night.

### Breakdown — Gold DEMO-002, long FVG retest

**The numbers first:** risk was 4.4 (entry 3,753.43 to stop 3,749.025) against 13.22 to the target (3,766.645) — a planned 3.0R trade. It closed at the stop after about 22 minutes for −1.0R.

**What went right**

- Nothing to add beyond the plan being defined.

**What went wrong**

- A second long into the same extended move, 49 minutes after DEMO-001, with an even tighter stop (4.4). Same mistake, twice in an hour.

**One honest line:** the city re-entered the same idea before the market had shown it was wrong to — no patience between trades.

### Breakdown — Gold DEMO-003, long liquidity sweep

**The numbers first:** risk was 7.05 (entry 3,742.35 to stop 3,735.3) against 21.15 to the target (3,763.5) — a planned 3.0R trade. Target hit after about 26 minutes for +3.0R. Gold's first win.

**What went right**

- The sweep off the lows, then long — the closest the city came all week to Andy's manual trade, and it paid the same way: a level-to-level move off swept liquidity.

**What went wrong**

- The stop was still only 7 points — it survived this time, but the same stop size killed the two trades before it. The win says the setup was right, not that the stop was.

**One honest line:** the setup did the work — sweep first, then the move.

### Breakdown — Gold DEMO-004, long FVG retest

**The numbers first:** risk was 31.14 (entry 3,766.44 to stop 3,735.3) against 93.42 to the target (3,859.86) — a planned 3.0R trade. It closed at the stop after about 7 hours 3 minutes for −1.0R.

**What went right**

- The widest gold stop of the week — the trade had real room, and the target was a genuine level-to-level move (93 points).

**What went wrong**

- It held for seven hours and still stopped out; the FVG retest never turned into the move. This is the trade-size question Andy flagged for Saturday: 31 points of risk for 93 of reward is fine on paper, but the position was small (32.11 units) and the idea never confirmed.

**One honest line:** a fair test of the FVG retest — and it failed on the idea, not the stop.

### Breakdown — Gold DEMO-005, short rejection

**The numbers first:** risk was 19.97 (entry 3,673.2 to stop 3,693.17) against 59.91 to the target (3,613.29) — a planned 3.0R trade. It closed at the stop after about 8 hours 41 minutes for −1.0R.

**What went right**

- A clean 3R plan off a rejection in the Asia session, the session Andy trades most.

**What went wrong**

- Asia was the city's worst session this week (0-for-2 across both towers), and this short fought the move for nearly nine hours before stopping out. The rejection level did not hold.

**One honest line:** the level was wrong, and the trade was left to grind for most of the session.

### Breakdown — Gold DEMO-006, long break-retest

**The numbers first:** risk was 16.2 (entry 3,722.53 to stop 3,706.33) against 55.58 to the target (3,778.105) — a planned 3.43R trade. Target hit after about 4 hours 30 minutes for +3.43R. The week's best trade.

**What went right**

- Break, retest, then the move — Andy's second entry mode, executed cleanly, and the biggest R win of the week. It also opened 19 minutes after the New York open, just outside Andy's about-15-minute settle window.

**What went wrong**

- Little on the trade itself. The open question is whether the same setup works as well away from the post-NFP volatility.

**One honest line:** the week's best example of what the city is supposed to do — wait for the break, take the retest, ride to the next level.

### Breakdown — Gold DEMO-007, long rejection

**The numbers first:** risk was 4.27 (entry 3,785.79 to stop 3,781.52) against 60.01 to the target (3,845.8) — a planned 14.05R trade. It closed at the stop after about 12 minutes for −1.0R.

**What went right**

- The target was a real level (3,845.8, the same target as the open DEMO-008).

**What went wrong**

- A 4.27-point stop under a 60-point target is a lottery ticket, not a trade — gold moves 4 points in a breath. It was stopped in twelve minutes. A 14R plan means nothing if the stop cannot survive the first candle.

**One honest line:** stop placement decided this trade before the idea was ever tested.

### Breakdown — Gold DEMO-008, long break-retest — OPEN

Entry 3,785.33, stop 3,778.605, target 3,845.8 (planned 8.99R), opened Sat 5 Dec 06:46. No breakdown yet — the trade is live. It will be closed out in the Week 2 entry. Note the planned 8.99R: same target as DEMO-007, same thin-stop shape.

### The week's lessons

- **FVG retests went 0-for-5 (−5R).** Nasdaq DEMO-001 and DEMO-003, gold DEMO-001, DEMO-002 and DEMO-004 — every FVG retest the city took this week lost. n=5, so this is a pattern to watch, not a verdict — but it is the clearest pattern in the week's record, and it is the setup the city leans on most (FVG is also the most common tag in the learned-history library, 12 of 18 records — though none of those 17 study cases has a recorded outcome, so the library cannot confirm or deny FVG quality yet).
- **The wins all came from level-to-level moves with a sweep or a break behind them.** Gold DEMO-003 (sweep long, +3.0R), gold DEMO-006 (break-retest long, +3.43R) and Nasdaq DEMO-007 (rejection short, +1.5R). When the city won, it won 3R or near it; the problem this week is win rate (20%), not payoff shape.
- **Stop size is the week's messiest number.** Nasdaq stops ran from 6.07 to 215.15 points in a single week; gold from 4.27 to 31.14. Five of the fifteen closed trades were stopped within about half an hour of entry. The tightest stops (Nasdaq 001, gold 001/002/007) died on noise; the widest (Nasdaq 003, 215 points) still lost after twelve hours. No consistent rule for how much room a trade gets is visible in the record.
- **Thin planned R is a quiet leak.** Nasdaq DEMO-006 (1.04R) and DEMO-008 (1.09R) risked about 120–177 points to make about 133–185. At that shape the city has to be right most of the time to break even, and it was right once in eight on this tower.
- **The rejection setup's first live week: 1 win from 6 (−3.5R).** It went live on both towers on 4 Dec. One week, n=6 — no verdict. The one win (Nasdaq 007) shows it can work when the level holds; the five losses show how often the level doesn't.
- **New York was the least-bad session; Asia the worst.** Asia 0-for-2 (−2R), London 1-for-6 (−2R), New York 2-for-7 (−0.07R). Small samples — stated, not celebrated.
- **NFP: the city stayed on, as Andy decided, and the reaction was mixed.** The only trade inside 15 minutes of the release — Nasdaq DEMO-005, 11 minutes after NFP — lost in 32 minutes. Gold DEMO-006 opened 19 minutes after the New York open and won +3.43R. Two data points, opposite directions: consistent with Andy's settle lesson, not proof of it.
- **What the city missed this week:** not knowable from the record — there is no log of setups the city passed on, so a passed setup cannot be judged. If Andy wants missed setups tracked, that is a logging addition for later, not a trading change.
- **What the city did well that should not be tweaked away:** it traded — 17 trades in its first two days on, across both towers and all three sessions, without a single loss bigger than −1R. The $1,000 fixed risk held on every trade. The permissive design is working as intended; the week's problem is selection and stop placement, not a lack of activity.

### What the research says — one concept: the full FVG sequence

The week's gap is FVG retests, so the one concept researched is the ICT 2022 entry model — the sequence a FVG trade is supposed to follow: (1) price sweeps a known liquidity pool (a swing high/low, session high/low, previous day high/low); (2) a sharp displacement move breaks market structure the other way and leaves a fair value gap; (3) price returns into that gap, and the entry is taken on the return. And the stop goes beyond the swing that made the sweep — beyond the three candles of the gap, or beyond the swing behind the shift when that is further away — not tight against the gap itself. Targets are the opposing liquidity: the level price is drawn to on the higher timeframe.

Sources: The DT Terminal, "ICT 2022 model" (https://www.thedtterminal.com/academy/strategies/ict_2022_model); TradingView, "ICT 2022 Model — Liquidity Sweep, MSS & FVG Entry" (https://www.tradingview.com/script/Doc312Ae-ICT-2022-Model-Liquidity-Sweep-MSS-FVG-Entry/).

How it fits Andy's rules: it adds no new gate and no hard filter — the city keeps taking FVG retests. It is a quality read on a setup the city already trades: grade each FVG retest by whether the sweep and the displacement came first, and set the stop from the swing behind the sweep rather than from the gap edge. It also lines up with Andy's own call that FVGs are resistance areas only, never targets — in this model the FVG is the entry zone, and the target is the opposing liquidity. The week's evidence fits the model uncomfortably well: the two gold wins (DEMO-003 sweep, DEMO-006 break-retest) both had the sequence in front of them; the five FVG retest losses were retests taken without a recorded sweep-and-displacement in front of them, several on stops of 4–6 points.

### Tweaks

| Tweak | Why | Status |
| --- | --- | --- |
| Grade FVG retests by the full sequence (sweep → displacement → FVG return) and place stops beyond the sweep swing, not tight to the gap | FVG retests went 0-for-5 this week; the research model and the week's own wins both point the same way | Proposed — for the Saturday sit-down; nothing changes without Andy's approval |
| Decide the stop-distance question at the sit-down: Nasdaq stops ran 6–215 points in one week — should stops be set from structure, and is a 4–6 point stop on either tower ever wide enough to survive noise? | The week's messiest number; Andy already flagged trade size for Saturday | Proposed — for the Saturday sit-down |
| No change to entries, gates, weights or warnings this week | Suggestions only; the city keeps trading as built while the above are decided | Agreed — nothing changed |

### Andy's manual trades this week (for comparison only)

No new manual trades in the log this week. The Thu 3 Dec manual US100 long (+3.12R, sweep off the lows, target the London High) is already recorded in the starter entry above — and the week's closest city analogue, gold DEMO-003 (sweep long, +3.0R), won the same way.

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
