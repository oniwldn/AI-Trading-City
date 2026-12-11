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

## Week 2 — Monday 7 December to Friday 11 December 2026

*Added Sat 12 Dec 2026 at the second Saturday coaching review. This entry covers the full trading week Mon 7 Dec – Fri 11 Dec 2026, plus the two trades left open at the Week 1 review (Nasdaq DEMO-009 and gold DEMO-008, both opened Sat 5 Dec and closed Mon 7 Dec). One trade is still open at review time — Nasdaq DEMO-018, opened Fri 11 Dec 20:57 — and will be closed out in the Week 3 entry.*

*Context for the week: the city ran Asia and London sessions only, weekdays only, per the rescheduled watch. It was shut down for CPI as Andy decided — the two open trades (Nasdaq DEMO-016 and gold DEMO-012) were left to close out normally, and the city restarted Fri 11 Dec 08:00. The restart produced Nasdaq DEMO-017 and gold DEMO-013, both Asia shorts. There were no new manual trades this week, and learned_patterns.json is unchanged since 3 Dec (still 18 records, 1 decided trade) — the learning library has not yet absorbed any of the 32 decided demo trades.*

### Week 2 at a glance

| Measure | Nasdaq Tower | Gold Tower |
| --- | --- | --- |
| City demo trades | 10 (9 closed, 1 open) | 8 (all closed) |
| Wins / losses (closed) | 2 wins / 7 losses | 1 win / 7 losses |
| Net result (R) | −5.92R | −3.37R |
| Best / worst trade (R) | +0.67R / −1.0R | +3.63R / −1.0R |
| Most common setup | Rejection short (5 of 10) | Rejection short (4 of 8) |
| Most common session | Asia (4 of 10) | Asia (4 of 8) |
| Open trades carried into Week 3 | DEMO-018 long, opened Fri 11 Dec 20:57 | — |

*Combined: 18 city demo trades in the week's log, 17 closed — 3 wins, 14 losses, net −9.29R, win rate 17.6%. Average win +1.57R, average loss −1.0R, expectancy −0.55R per closed trade. Every trade risked $1,000 (demo).*

*All-time (through Fri 11 Dec): 33 trades logged, 32 closed — 6 wins, 26 losses, net −13.36R, win rate 18.75%.*

*Sample size warning: seventeen decided trades this week, thirty-two all-time. Enough to describe, not enough to condemn or crown anything — but two weeks of the same shape is now a pattern to argue with at the sit-down, not a single bad day.*

### The week's trades

| Trade | Opened (Brisbane) | Tower | Dir | Setup | Entry | Stop | Target | Closed | Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DEMO-009 | Sat 5 Dec 06:30 | Nasdaq / New York | SHORT | Rejection short | 26,846.6 | 26,938 | 26,697.75 | Mon 7 Dec 10:09, stop hit | −1.0R |
| DEMO-010 | Mon 7 Dec 10:54 | Nasdaq / Asia | SHORT | Rejection short | 26,870 | 27,082.55 | 26,783.75 | Tue 8 Dec 09:14, target hit | +0.41R |
| DEMO-011 | Tue 9 Dec 12:12 | Nasdaq / Asia | LONG | Rejection long | 26,588.9 | 26,512.85 | 26,694.3 | 13:00, stop hit | −1.0R |
| DEMO-012 | Tue 9 Dec 13:07 | Nasdaq / Asia | SHORT | Rejection short | 26,434.1 | 26,466.7 | 26,264.35 | 17:30, stop hit | −1.0R |
| DEMO-013 | Tue 9 Dec 18:00 | Nasdaq / London | LONG | Rejection long | 26,480.9 | 26,397.7 | 26,560.25 | 19:27, stop hit | −1.0R |
| DEMO-014 | Tue 9 Dec 19:32 | Nasdaq / London | SHORT | Rejection short | 26,415.2 | 26,494.35 | 26,362.65 | 22:41, stop hit | −1.0R |
| DEMO-015 | Tue 9 Dec 22:49 | Nasdaq / London | LONG | Rejection long | 26,557.6 | 26,401.05 | 26,663.1 | Wed 10 Dec 00:54, target hit | +0.67R |
| DEMO-016 | Wed 10 Dec 07:57 | Nasdaq / Closed | LONG | FVG retest | 26,880.1 | 26,335.05 | 27,026.4 | Fri 11 Dec 07:57, stop hit | −1.0R |
| DEMO-017 | Fri 11 Dec 09:31 | Nasdaq / Asia | SHORT | Rejection short | 25,876.4 | 25,990.15 | 25,535.15 | 20:30, stop hit | −1.0R |
| DEMO-018 | Fri 11 Dec 20:57 | Nasdaq / London | LONG | Rejection long | 26,045.9 | 25,838.9 | 26,172.95 | Still open | — |
| DEMO-008 | Sat 5 Dec 06:46 | Gold / New York | LONG | Break-retest long | 3,785.33 | 3,778.605 | 3,845.8 | Mon 7 Dec 11:34, stop hit | −1.0R |
| DEMO-009 | Mon 8 Dec 16:32 | Gold / Asia | LONG | Rejection long | 3,785 | 3,777.365 | 3,891.26 | 22:18, stop hit | −1.0R |
| DEMO-010 | Mon 8 Dec 22:25 | Gold / London | SHORT | Rejection short | 3,774.89 | 3,787.515 | 3,574.3 | Wed 10 Dec 00:31, stop hit | −1.0R |
| DEMO-011 | Wed 10 Dec 09:57 | Gold / Asia | LONG | Liquidity sweep | 3,826.05 | 3,815.705 | 3,891.26 | 10:24, stop hit | −1.0R |
| DEMO-012 | Wed 10 Dec 10:55 | Gold / Asia | SHORT | Rejection short | 3,814.865 | 3,830.79 | 3,757.045 | Fri 11 Dec 07:57, target hit | +3.63R |
| DEMO-013 | Fri 11 Dec 09:27 | Gold / Asia | SHORT | Rejection short | 3,683.41 | 3,690.385 | 3,574.3 | 17:57, stop hit | −1.0R |
| DEMO-014 | Fri 11 Dec 19:08 | Gold / London | LONG | Rejection long | 3,718.415 | 3,712.15 | 3,795.79 | 23:00, stop hit | −1.0R |
| DEMO-015 | Fri 11 Dec 23:03 | Gold / London | SHORT | Rejection short | 3,711.05 | 3,719.91 | 3,641.615 | 23:26, stop hit | −1.0R |

### Breakdown — Nasdaq DEMO-009, short rejection (carried over from Week 1)

**The numbers first:** risk was 91.4 points (entry 26,846.6 to stop 26,938) against 148.85 points to the target (26,697.75) — a planned 1.63R trade. It closed at the stop Mon 7 Dec 10:09, about 51 hours 39 minutes after entry, for −1.0R. The close price, 27,024.1, ran 86 points past the stop.

**What went right**

- The plan was structure-sized, not noise-sized, and the trade was given the weekend to work.

**What went wrong**

- The level never held — price pushed through the rejection zone over the weekend and kept going. A rejection that grinds against you for two days is a level that was wrong, not an entry that was early.

**One honest line:** the level was wrong, and the trade was left to grind for most of the weekend.

### Breakdown — Nasdaq DEMO-010, short rejection — WIN +0.41R

**The numbers first:** risk was 212.55 points (entry 26,870 to stop 27,082.55) against 86.25 points to the target (26,783.75) — a planned 0.41R trade. Target hit Tue 8 Dec 09:14, after about 22 hours 20 minutes, for +0.41R. The close price, 26,486.4, ran well past the target.

**What went right**

- The rejection held, the wide stop survived the noise, and price ran past the target — the move was real, and bigger than the target asked for.

**What went wrong**

- A planned 0.41R is the thinnest win of the week: 212 points of risk for 86 of reward. The trade was right and still paid less than half a unit. The target was set far too close to the entry for the risk taken.

**One honest line:** the setup worked and the target wasted it — the move ran 384 points past the entry and the plan only banked 86.

### Breakdown — Nasdaq DEMO-011, long rejection

**The numbers first:** risk was 76.05 points (entry 26,588.9 to stop 26,512.85) against 105.4 points to the target (26,694.3) — a planned 1.39R trade. It closed at the stop after about 48 minutes for −1.0R. The close price, 26,415.1, fell 98 points past the stop.

**What went right**

- A defined plan with a reasonable risk-to-reward on paper, taken in the Asia session.

**What went wrong**

- Price ran straight through the stop in under an hour — the rejection level failed fast, and the move against it was decisive, not noise.

**One honest line:** the level failed fast; the idea was tested and lost quickly.

### Breakdown — Nasdaq DEMO-012, short rejection

**The numbers first:** risk was 32.6 points (entry 26,434.1 to stop 26,466.7) against 169.75 points to the target (26,264.35) — a planned 5.21R trade. It closed at the stop after about 4 hours 23 minutes for −1.0R.

**What went right**

- The planned reward was the biggest on this tower this week — a genuine level-to-level idea, not a scalp.

**What went wrong**

- A 32.6-point stop under a 170-point target is the same thin-stop shape as Week 1's DEMO-001 (6 points). The stop was hit, then price ran to 26,498.4 — the idea may have been right, but the stop never gave it a chance to prove it.

**One honest line:** stop placement decided this trade, not the setup — same lesson as Week 1, same shape, a week later.

### Breakdown — Nasdaq DEMO-013, long rejection

**The numbers first:** risk was 83.2 points (entry 26,480.9 to stop 26,397.7) against 79.35 points to the target (26,560.25) — a planned 0.95R trade. It closed at the stop after about 1 hour 27 minutes for −1.0R. The close price, 26,397.4, was 0.3 points past the stop.

**What went right**

- The trade opened right on the London open (18:00 Brisbane), in the session the city is built to trade.

**What went wrong**

- Stopped out by three-tenths of a point. A stop placed exactly where price probes is a stop placed on the level itself, not beyond it. And the plan was 0.95R — even a win would have paid less than the risk.

**One honest line:** the stop was on the level, not beyond it — and the plan paid less than 1R anyway.

### Breakdown — Nasdaq DEMO-014, short rejection

**The numbers first:** risk was 79.15 points (entry 26,415.2 to stop 26,494.35) against 52.55 points to the target (26,362.65) — a planned 0.66R trade. It closed at the stop after about 3 hours 9 minutes for −1.0R. The close price, 26,530.7, ran 36 points past the stop.

**What went right**

- Little to add beyond the plan being defined before entry.

**What went wrong**

- A 0.66R plan: 79 points of risk for 53 of reward. The city has to be right nearly two times in three at this shape just to break even, and it was right twice in nine on this tower this week. This is the thin-R leak from Week 1, still running.

**One honest line:** the risk-to-reward was the problem here, not the direction.

### Breakdown — Nasdaq DEMO-015, long rejection — WIN +0.67R

**The numbers first:** risk was 156.55 points (entry 26,557.6 to stop 26,401.05) against 105.5 points to the target (26,663.1) — a planned 0.67R trade. Target hit Wed 10 Dec 00:54, after about 2 hours 5 minutes, for +0.67R. The close price, 26,831.6, ran 168 points past the target.

**What went right**

- The rejection held and the target hit in two hours — the setup working as designed, and the second Nasdaq win of the week.

**What went wrong**

- It opened 8 minutes after DEMO-014 stopped out, in the opposite direction — a fast flip after a loss, with no pause between ideas. And again the win paid 0.67R on 157 points of risk while price ran far past the target.

**One honest line:** a win that proves the setup can work — and proves the targets are set too close when it does.

### Breakdown — Nasdaq DEMO-016, long FVG retest (through CPI)

**The numbers first:** risk was 545.05 points (entry 26,880.1 to stop 26,335.05) against 146.3 points to the target (27,026.4) — a planned 0.27R trade, the worst planned R of the week on either tower. It closed at the stop Fri 11 Dec 07:57, exactly 24 hours after entry, for −1.0R as recorded in the log. But the close price, 25,922.7, was 412 points beyond the stop — price gapped through it during CPI, so the price move from entry was −957 points, or about −1.76R on the stop distance. The log's −1.0R is the demo accounting, not what the move cost in price terms.

**What went right**

- The city was shut down for CPI as Andy decided, and the trade was left to close out normally rather than interfered with.

**What went wrong**

- A 545-point stop for a 146-point target is not a trade — it is a 0.27R plan that needed to be right almost every time to make money, and it was the one trade of the week sitting open through CPI. The gap-through-stop is also a record-keeping flag: in a live account this loss would have been bigger than −1R, and the demo log hides that.

**One honest line:** the plan was the problem before CPI ever happened — 0.27R with the widest stop of the week.

### Breakdown — Nasdaq DEMO-017, short rejection (restart morning)

**The numbers first:** risk was 113.75 points (entry 25,876.4 to stop 25,990.15) against 341.25 points to the target (25,535.15) — a planned 3.0R trade. It closed at the stop Fri 11 Dec 20:30, after about 11 hours, for −1.0R. The close price, 26,010.8, ran 21 points past the stop.

**What went right**

- The first trade after the Fri 08:00 restart, and a clean 3R plan — the shape Andy wants: a real level-to-level move, not a scalp.

**What went wrong**

- The rejection level did not hold in the Asia session, and the trade ground against the idea for eleven hours before stopping out.

**One honest line:** the right shape, the wrong level — the restart trade tested the idea properly and it failed on the level.

### Breakdown — Nasdaq DEMO-018, long rejection — OPEN

Entry 26,045.9, stop 25,838.9, target 26,172.95 (planned 0.61R), opened Fri 11 Dec 20:57 in the London session. No breakdown yet — the trade is live. It will be closed out in the Week 3 entry. Note the planned 0.61R: another sub-1R plan.

### Breakdown — Gold DEMO-008, long break-retest (carried over from Week 1)

**The numbers first:** risk was 6.72 (entry 3,785.33 to stop 3,778.605) against 60.47 to the target (3,845.8) — a planned 8.99R trade. It closed at the stop Mon 7 Dec 11:34, about 52 hours 48 minutes after entry, for −1.0R. The close price, 3,766.43, fell 12 points past the stop.

**What went right**

- Break-and-retest is Andy's second entry mode, and the target was a real level (3,845.8).

**What went wrong**

- A 6.72-point stop under a 60-point target is a lottery ticket, not a trade — the same thin-stop shape as DEMO-007 the day before, and the same result. The idea was never tested; the stop was.

**One honest line:** stop placement decided this trade before the idea was ever tested.

### Breakdown — Gold DEMO-009, long rejection

**The numbers first:** risk was 7.64 (entry 3,785 to stop 3,777.365) against 106.26 to the target (3,891.26) — a planned 13.92R trade. It closed at the stop after about 5 hours 46 minutes for −1.0R.

**What went right**

- The target was a real level, 106 points away.

**What went wrong**

- A 7.64-point stop on gold, which moves that far in a breath, under a 106-point target. The trade had no room to breathe and the target was never in reach. Fourteen-to-one planned R means nothing if the stop cannot survive the first candle.

**One honest line:** the stop was noise-sized and the target was a wish.

### Breakdown — Gold DEMO-010, short rejection

**The numbers first:** risk was 12.62 (entry 3,774.89 to stop 3,787.515) against 200.59 to the target (3,574.3) — a planned 15.89R trade. It closed at the stop Wed 10 Dec 00:31, after about 26 hours 6 minutes, for −1.0R. The close price, 3,788.855, was 1.34 past the stop.

**What went right**

- The direction was arguably right in the bigger picture — gold fell hard later in the week, toward the target area.

**What went wrong**

- The target, 3,574.3, is about 200 points away — a weekly-low area, not the next level. Price stopped the trade out by 1.34 before the move came. Stopped by a hair, aiming at a target two hundred points off.

**One honest line:** stopped by a hair on the way to a target that was never the next level.

### Breakdown — Gold DEMO-011, long liquidity sweep

**The numbers first:** risk was 10.35 (entry 3,826.05 to stop 3,815.705) against 65.21 to the target (3,891.26) — a planned 6.3R trade. It closed at the stop after about 27 minutes for −1.0R. The close price, 3,814.12, was 1.6 past the stop.

**What went right**

- The setup is the right shape — a sweep long, the same shape as the Week 1 win (gold DEMO-003, +3.0R).

**What went wrong**

- Stopped in 27 minutes by 1.6 — the stop sat exactly where price probes. A sweep entry with the stop a point and a half from the sweep low has no room for the retest to breathe.

**One honest line:** the right setup, the stop on the level instead of beyond it.

### Breakdown — Gold DEMO-012, short rejection — WIN +3.63R

**The numbers first:** risk was 15.93 (entry 3,814.865 to stop 3,830.79) against 57.82 to the target (3,757.045) — a planned 3.63R trade. Target hit Fri 11 Dec 07:57, after about 21 hours 2 minutes, for +3.63R. The close price, 3,683.22, ran past the target. The week's best trade, and the only gold trade this week with a target under 6R.

**What went right**

- The rejection held, the target was the nearest realistic level rather than the furthest one, and the trade carried through CPI and still won. This is the week's proof of the target lesson: a reachable level, hit in full.

**What went wrong**

- Little on the trade itself — the stop was still only 16 points, and it survived this time rather than by design.

**One honest line:** the week's best trade, and the only gold win — because the target was the next level, not a distant one.

### Breakdown — Gold DEMO-013, short rejection (restart morning)

**The numbers first:** risk was 6.98 (entry 3,683.41 to stop 3,690.385) against 109.11 to the target (3,574.3) — a planned 15.64R trade. It closed at the stop Fri 11 Dec 17:57, after about 8 hours 30 minutes, for −1.0R. The close price, 3,695.99, ran 5.6 past the stop.

**What went right**

- The direction matched the restart trade on Nasdaq (both Asia shorts), and the entry was near the lows of the move.

**What went wrong**

- The target is 3,574.3 again — the same distant target DEMO-010 aimed at on Mon 8 Dec and missed. A target that was missed once got reused without a fresh read, and the stop was 7 points on a trade aiming 109 points away.

**One honest line:** the recycled target is the story here — 3,574.3 was missed on Monday and missed again on Friday.

### Breakdown — Gold DEMO-014, long rejection

**The numbers first:** risk was 6.26 (entry 3,718.415 to stop 3,712.15) against 77.38 to the target (3,795.79) — a planned 12.35R trade. It closed at the stop after about 3 hours 52 minutes for −1.0R. The close price, 3,711.05, was 1.1 past the stop.

**What went right**

- The target was a real level, 77 points away.

**What went wrong**

- Stopped by 1.1 on a 6.26-point stop — the fourth gold stop this week hit by a hair (DEMO-010 by 1.34, DEMO-011 by 1.6, DEMO-014 by 1.1). Stops are being placed where price probes, not beyond the level.

**One honest line:** stopped by a point — the stop was on the level, not beyond it.

### Breakdown — Gold DEMO-015, short rejection

**The numbers first:** risk was 8.86 (entry 3,711.05 to stop 3,719.91) against 69.44 to the target (3,641.615) — a planned 7.84R trade. It closed at the stop after about 23 minutes for −1.0R.

**What went right**

- Little to add beyond the plan being defined before entry.

**What went wrong**

- It opened at 23:03, three minutes after DEMO-014 stopped out, in the opposite direction — the same rapid re-entry after a loss as Week 1's gold DEMO-001/002. No pause between ideas, and the new trade died in 23 minutes.

**One honest line:** the city re-entered the same idea, flipped, three minutes after it was stopped out.

### The week's lessons

- **Rejections are now the bleed: 3 wins from 14 this week (−6.29R).** Fourteen rejection trades, eleven losses. All-time, rejections are 4 wins from 20 (−9.79R). The setup went live on 4 Dec and is now most of what the city trades — so its record is the city's record. n=20 is still small, and the question for the sit-down is which half fails: the level (DEMO-009, DEMO-017 ground against it for hours) or the stop (DEMO-013 stopped by 0.3, gold DEMO-010 by 1.34, DEMO-011 by 1.6, DEMO-014 by 1.1 — four stops hit by a hair this week).
- **Gold's targets are lottery tickets: 6 of 8 gold trades planned 6.3R–15.89R, and only one won.** The one win, DEMO-012 (+3.63R), was the only gold trade with a target under 6R. The 3,574.3 target was aimed at twice (DEMO-010 and DEMO-013) and hit neither time — a ~200-point move, not the next level.
- **Stop size is still the messiest number.** Nasdaq stops ran from 32.6 to 545.05 points this week; gold stops were all 6.26–15.93 points — every gold stop under 16 points while gold's daily range runs past $100. Two weeks in, there is still no consistent answer for how much room a trade gets.
- **Thin planned R is still leaking.** Nasdaq DEMO-010 won at 0.41R, DEMO-015 at 0.67R, and DEMO-016 was planned at 0.27R — the worst yet. At an 18% win rate, sub-1R plans cannot carry a week even when they win, and both Nasdaq wins ran far past their targets (DEMO-010's close was 384 points past its entry; DEMO-015's 168 past its target).
- **CPI: the shutdown worked as decided, with one flag.** The city stayed off for CPI, the two open trades closed out normally — gold DEMO-012 won +3.63R through it, Nasdaq DEMO-016 gapped 412 points through its stop. The demo log still records DEMO-016 as −1.0R, but the price move was about −1.76R on the stop distance — in a live account that loss would have been bigger than 1R, and the log hides it.
- **London was the worst session this week (1 win from 6, −4.33R); Asia 2 from 8 (−1.96R); New York 0 from 2 (−2R).** Small samples — stated, not celebrated. Week 1 had New York least-bad and Asia worst; this week flipped, which is what noise looks like at n=17.
- **FVG retests are now 0-for-6 all-time.** Only one this week (Nasdaq DEMO-016, −1.0R, and the 0.27R plan), so the Week 1 proposal — grade FVG retests by the full sweep → displacement → return sequence — is still parked for the sit-down, not answered by new data.
- **The learning library has not moved.** learned_patterns.json is unchanged since 3 Dec: 18 records, 1 decided trade. The demo log now holds 32 decided trades, and none of them are in the library. The city is trading and logging, but it is not yet learning from its own live record.
- **What the city missed this week:** still not knowable from the record — there is no log of setups the city passed on, so a passed setup cannot be judged. Same gap as Week 1.
- **What the city did well that should not be tweaked away:** it traded — 18 trades in a week with the city off for CPI and weekends — without a single loss bigger than −1R in the log's accounting, and the $1,000 fixed risk held on every trade. And when the level held, price kept going: both Nasdaq wins and the gold win all closed past their targets. The permissive design is working; the week's problem is selection, stops and targets, not a lack of activity.

### What the research says — one concept: target the nearest liquidity, not the furthest

The week's gap is targets — gold aiming 6–16R away at a recycled distant level, Nasdaq banking 0.41R and 0.67R wins on moves that ran far past the target. So the one concept researched is ICT draw on liquidity: price is drawn toward pools of resting orders, and the target is the place the market was already heading — the nearest opposing liquidity pool — not a multiple you choose. The working structure in the sources is: name the target before the entry; choose the obvious, untouched pool (previous day high/low, session high/low, equal highs/lows); respect the liquidity in the way — if a pool sits halfway to your far target, that halfway pool is the realistic first target, and a sensible place to take a partial; measure the target against the stop and skip the trade if the nearest realistic pool does not pay enough; and retire the target once it is hit — a fresh target needs a fresh read, not a recycled level.

Sources: ICT Kill Zone, "Where to Take Profit in ICT Trading" (https://www.ictkillzone.com/ict-take-profit); Grasp, "Liquidity Pools & Take-Profit Targets" (https://grasp.study/courses/812e8c30-92e9-46a7-a21c-078a9ba72783/modules/598a33d4-2e0e-4c97-a2e0-7750aa08a12f/lessons/193b7bb7-4fba-4093-8013-b0fe9ca97ce3); Quantum Algo, "Take Profit Strategies: Maximize Every Winner" (https://www.quantum-algo.com/academy/take-profit-strategies/); TradingView, "Draw on Liquidity: 5 Rules for Picking Targets Before You Enter" (https://www.tradingview.com/chart/EURUSD/H87GXXHA-Draw-on-Liquidity-5-Rules-for-Picking-Targets-Before-You-Enter/).

How it fits Andy's rules: it adds no new gate, no hard filter and no new indicator — targets are already key levels in Andy's system (session highs/lows, daily and weekly highs/lows, pivots, POC). It only ranks them: the nearest opposing pool is the target, the farther pool is the runner. It lines up with Andy's own call that FVGs are resistance areas only, never targets — in this model the FVG is the entry zone and the opposing liquidity is the target. The week's evidence fits it directly: the only gold win (DEMO-012) aimed at the nearest level; the two 3,574.3 trades aimed at the furthest one and missed; both Nasdaq wins ran far past targets set too close. A partial at the first pool would have banked something on DEMO-010 and DEMO-015 instead of leaving the whole win at 0.41R and 0.67R.

### Tweaks

| Tweak | Why | Status |
| --- | --- | --- |
| Target the nearest opposing key level first, with the farther level as a runner / partial — not the furthest level as the whole target | Gold aimed 6–16R away twice at 3,574.3 and missed both times; the only gold win aimed at the nearest level (3.63R). Nasdaq's two wins ran far past targets set too close | Proposed — for the Saturday sit-down; nothing changes without Andy's approval |
| Retire a missed target: once a level like 3,574.3 has been aimed at and missed, don't reuse it as the next trade's target without a fresh read of structure | DEMO-010 missed 3,574.3 on Mon 8 Dec; DEMO-013 aimed at the same level on Fri 11 Dec and missed again | Proposed — for the Saturday sit-down |
| Grade FVG retests by the full sequence (sweep → displacement → FVG return) and place stops beyond the sweep swing, not tight to the gap | FVG retests now 0-for-6 all-time; still the Week 1 proposal, parked for this sit-down | Proposed — carried from Week 1, for the Saturday sit-down |
| Decide the stop-distance question at the sit-down: Nasdaq stops ran 32.6–545 points this week, gold stops all 6–16 points — should stops be set from structure, and is a 6-point stop on gold ever wide enough to survive noise? | The week's messiest number, two weeks running; four gold stops hit by a hair this week | Proposed — carried from Week 1, for the Saturday sit-down |
| No change to entries, gates, weights or warnings this week | Suggestions only; the city keeps trading as built while the above are decided | Agreed — nothing changed |

### Andy's manual trades this week (for comparison only)

No new manual trades in the log this week. The Thu 3 Dec manual US100 long (+3.12R, sweep off the lows, target the London High) is already recorded in the Week 1 starter entry — and this week's closest city analogue, gold DEMO-012 (short rejection, +3.63R, target the nearest level), won the same way: a level-to-level move, not a scalp.

### Token check (Saturday morning)

Andy asked for token usage to be checked on Saturday morning. As of Sat 12 Dec 2026: 41% of the free weekly limit used, resetting Wed 16 Dec at 12:09pm Brisbane. The Asia/London-only watch is stretching the allowance — on track with four days left in the cycle, and no trimming needed this week.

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
