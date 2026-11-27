# Speaking Script: CB/CSC Pair Trading on IBKR Paper (6 Slides)

> **Delivery notes**: Short, plain sentences written in first person so I can speak naturally. Each slide script takes **30–60 seconds** (about 75–135 words).  
> **Three core reminders to keep clear throughout**:
> 1. **This tests our engineering plumbing, not profitability** — all audited backtests lost money across variants.
> 2. **`main` has not traded yet** — it is flat with zero signals so far.
> 3. **`D1` is only a diagnostic book** — it relaxes the Johansen filter and entered late; its P&L is not evidence of strategy edge.

---

## Slide 1 — Title (`CB/CSC pair trading on IBKR Paper: scripts and next week`)

**Target time**: ~30 seconds (~65 words)

> Hi everyone. Today I want to cover two things: first, how our IBKR Paper trading scripts actually work, and second, our plan for next week.  
> You can sum up the whole setup in one line: the program computes the signal, IBKR fills the orders, and reconciliation checks that both agree.  
> I will walk through our daily loop, the four scripts, a real run from November 25, and next week's schedule.

---

## Slide 2 — The daily loop

**Target time**: ~45 seconds (~115 words)

> This is our five-step daily loop. It runs once per trading day, using the previous day's close.  
> Step 1 is data: we pull a Databento top-up of yesterday's dated futures closes.  
> Step 2 is the signal: `run_daily.ps1` calls `daily_signal.py`, computes the z-score, decides whether to trade, and logs the exact reason whenever it skips.  
> Step 3 is the ticket: if there is a trade, it writes a clean `order_ticket.csv` with the contract, side, quantity, and limit price.  
> Step 4 is the order: I run `ib_paper_trader.py preview`, review the details, and run `place`, where I confirm by typing `yes` before it goes to IBKR Paper.  
> Step 5 is the check: after the close, we export IBKR's fills, positions, and NAV, and `reconcile_ibkr.py` compares them against our own book.

---

## Slide 3 — Script by script

**Target time**: ~55 seconds (~135 words)

> Here is what each script reads, writes, and checks before letting anything move forward.  
> First, `databento_topup.py` and `ingest_topup.py`. I enter my API key at a hidden prompt, run a free quote capped at two dollars, verify SHA256 hashes and overlap rows, check for missing weekday bars, and refuse to overwrite existing files.  
> Second, `run_daily.ps1` and `daily_signal.py` read our dated bars and each book's confirmed position snapshot. If positions mismatch, they block tickets; they cap cheese at one to eight lots, and give `main` priority over `D1`.  
> Third, `ib_paper_trader.py` handles `preview`, `place`, `requote`, `cancel`, and `export`. It checks contract specs, multipliers, quote units, tick sizes, and broker positions, and allows only one `-R1` requote.  
> Fourth, `reconcile_ibkr.py` matches fills, positions, and NAV within one cent, flags partial or one-leg fills and fee gaps, and isolates `TEST-` trades.  
> At the bottom are five hard safety locks: paper ports only, a single `DU` paper account, typing `yes`, no duplicate orders, and refusing `shadow` and `TEST-` tickets.

---

## Slide 4 — Real example: 2026-11-25

**Target time**: ~50 seconds (~125 words)

> Here is a real example from November 25.  
> On the left is the trimmed `run_summary.md`. `main` saw z at minus 2.54 from the November 24 close, but z had not turned back yet, so it logged `no_crossover` and issued zero tickets. `shadow` was already holding long one `CBF7` and short two `CSCF7` on paper only, not traded. `diag_d1`—our pre-registered diagnostic book—issued two `initial_sync` limit tickets to test the live paper path.  
> On the right are the masked IBKR mobile screenshots with all account IDs removed.  
> Both `CSC` sell lots filled at 1.583 and 1.582, better than our 1.558 limit. The `CB` buy rested near the close and did not fill, so after the close we requoted it once at the 135.975 midpoint under Amendment 1. The November 27 API export confirmed minus two `CSCF7`—matching our book with zero position gap.

---

## Slide 5 — The strategy in one slide

**Target time**: ~45 seconds (~115 words)

> Here is the strategy in one slide. We trade `CB` butter against `CSC` cheese on CME because they share one session, have a real economic link, and showed a stable hedge ratio in the traded fit.  
> We use raw dated contract prices for sizing—one or two `CB` lots and one to eight `CSC` lots.  
> The rules use a 200-day fit refitted every 50 days: enter when absolute z exceeds two and turns back, exit inside 0.5, stop at four, or exit after 40 calendar days, subject to a 95% Johansen test and a half-life under 15 days.  
> Because `main` rarely triggers, we track three separate versions: `main` trades on signal and has priority; `shadow` turns Johansen off but is never traded; and `D1` runs shadow rules in Paper purely to test our plumbing—not as proof of edge.

---

## Slide 6 — Next week: Mon 2026-11-30 to Fri 2026-12-04

**Target time**: ~45 seconds (~110 words)

> Looking ahead to next week, from Monday November 30 through Friday December 4:  
> On Monday, either our requoted `CB` order fills, or we cancel it and flatten `D1` under Amendment 1. That same day starts `shadow`'s 13-week pre-registered window, and marks our first fully scripted daily run.  
> Every trading day, we will run the full loop through `ib_paper_trader.py`—no more mobile orders—then export, reconcile, and archive.  
> Around Wednesday December 2, `D1`'s 40-day time exit should give us our first complete entry, exit, and reconciliation cycle.  
> On Friday, I will put together a weekly summary of signals, block reasons, fill slippage versus reference prices, fees, and any reconciliation residuals. Optionally, we will cross-check IBKR daily closes against Databento. Thank you—happy to take questions.

---

## Likely Questions & Short Answers

1. **Q1: Why hasn't `main` traded yet, even when z reached `-2.54` on November 25?**  
   **A**: Two reasons. First, `main` historically triggers only about 0.42 times per year—around a 1.6% chance in two weeks—because the 95% Johansen gate passes on only 8.4% of evaluation days. Second, on November 25 (using the November 24 close), z had not turned back inside 2 yet, so the rule blocked entry first with `no_crossover` (and Johansen also failed that day).

2. **Q2: Why did `CSC` fill 2/2 on November 25 while `CB` did not fill, and what happens if `CB` still does not fill on Monday?**  
   **A**: `CB` is thinly traded—a median of 38.5 contracts per day—and the order rested only about 20 minutes before the close with a wide 134.750 / 137.200 quote, so a 135.000 bid did not fill. After the close we moved it once to the 135.975 midpoint under Amendment 1. If it is still unfilled at Monday November 30's close, we cancel `CB`, buy back 2 `CSCF7` at the mid to flatten `D1`, and log it as not established due to `CB` liquidity.

3. **Q3: Are you cherry-picking `D1` just to force trades, and how is it different from `shadow`?**  
   **A**: No. All audited backtests lost money, so nothing here claims edge. `D1` was pre-registered on November 25 solely to test live paper execution and reconciliation while `main` is quiet, and `main` always overrides and flattens `D1` if needed. `shadow` also relaxes Johansen, but it never sends orders to IBKR; it tracks hypothetical trades offline over a fixed 13-week window (November 30 to February 26) after $2/side fees and 1 tick/side slippage.

4. **Q4: Why build `ib_paper_trader.py` instead of using the existing automated live code, and why were November 25 orders placed on mobile?**  
   **A**: Our code audit found serious bugs in the protected live path—such as contracts without expiry dates, distorted sizing using adjusted index prices, and recording positions on submission rather than fills—so we do not run it. On Day 1, I placed the initial `D1` orders on IBKR mobile before the close while finalizing the script, then linked them via `manual_order_map.csv`. Starting Monday, all orders go through `ib_paper_trader.py`, which writes `Order Ref` automatically and enforces paper-only safety checks.

5. **Q5: Why is `D1`'s 40-day time exit around Wednesday December 2 if `D1` started on November 25?**  
   **A**: `D1` synced late into `shadow`'s active spread position, whose modeled fill date was October 23 (from the October 22 signal). Counting 40 calendar days from October 23 puts the time exit around Wednesday December 2—assuming the requoted `CB` leg fills on Monday. Even if `CB` misses on Monday and we flatten `D1` under Amendment 1, Monday itself will already exercise a complete entry-to-exit reconciliation.
