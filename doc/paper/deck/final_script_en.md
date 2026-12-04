# Speaker script: final sponsor update, 2026-12-04 (8 slides, about 7 minutes)

## Slide 1: Title
Hi everyone. Today I'll cover three things: the strategy results, what happened when we ran it live on IBKR Paper, and the automated paper-trading workflow I built. Up front: all strategy performance numbers come from the model, and the live paper account was used to test execution.

## Slide 2: Main version vs D1
Both versions use the same CB/CSC cointegration mean-reversion rules: a 200-day estimation window refit every 50 days, entry when the z-score goes beyond 2 and turns back, exit inside 0.5, a stop at 4, and a 40-day time stop. The only difference is the Johansen filter. In the main version it is very strict: historically it passed on 8.4% of days and blocked all 14 entry opportunities on this pair. So the chance of a main-version signal in two weeks was about 1.6%, and indeed it had none this week. On November 30 the spread turned back, but Johansen blocked it. To have trades to work with, we ran D1: the same rules without Johansen, pre-registered before any order.

## Slide 3: Backtest
Our backtest with the full rules, Johansen on, from November 2023 to April 2026, lost money: CB/CSC −3.29% from its single trade, a 40-day time exit, and CSC/ZO −3.84% from two trades. The sponsor's report shows +2.1% and +5.6%. Turning Johansen off didn't close the gap either: none of the 16 settings we tested reproduced the report.

## Slide 4: Model result over the paper window
Because paper trading started late, I simulated D1 from its actual entry signal: entry at the October 23 close and exit at the 40-day stop on December 2. The position was long 1 CB and short 2 CSC, with both contracts rolled once. Instead of reverting, the spread kept diverging: CB fell about 7 cents and CSC rose about 2.4 cents. The trade lost $3,970 gross, or about $4,006 after commissions. The main version stayed out, so in this case the Johansen filter avoided a loss. Still, one trade is not evidence about the strategy.

## Slide 5: Live execution on IBKR Paper
In the paper account we got real fills: CSC sold on November 25 and CB bought on November 30, so one leg was unhedged for five days. My script's positions and P&L reconcile exactly with IBKR: both showed −$168.88 on December 2. The automated exit that was due on December 2 didn't go out, and each day exposed a real issue: a closable console window, a missing CSC quote, a tick-size bug and a competing login session. Every failure stopped safely, with no wrong trades, and each was fixed.

## Slide 6: The script workflow
This is the daily loop, scheduled by Windows. At 15:30 it updates the data and computes the signal. Around 16:40 it places orders, with paper-only safety checks: paper ports, a paper account, no duplicates and a kill switch. At 17:30 it exports from IBKR and reconciles positions and P&L. This morning I ran it end to end. Data, signal, the exit tickets and the preview all worked, with both legs priced and on valid ticks. But the API never received a CSC quote, even after three tries including a snapshot. So I placed the exit manually, at exactly the script's prices.

## Slide 7: What live trading revealed
Live trading showed things a backtest can't. CB is extremely illiquid: 3 to 47 contracts a day, so its closing price can be off from settlement by about $200 per contract, and the bid-ask spread is about $490 per contract versus the $2 assumed. Commissions are $2.96 a side. And to be transparent: we didn't subscribe to real-time CME data, so every quote was delayed by up to 15 minutes. That was the main cause of our order-placement problems. With a subscription, the script's first step, a live quote, should succeed, although we haven't been able to test that.

## Slide 8: Conclusions and handoff
To sum up: we could not reproduce the reported returns, and CB/CSC loses money with or without the Johansen filter. The core problem is that the spread often doesn't revert within 40 days, and trades are too rare to judge. What we're handing over is the replication and audit code plus an automated, reconciled paper-trading workflow, on GitHub under the pu/paper-trading branch. My recommended next steps: a real-time data subscription, testing on a longer history and on all pairs, and running paper trading for months rather than days. Thank you, and I'm happy to take questions.

---

## Likely questions

**Why D1, and isn't it cherry-picking?**
The main version had almost no chance to trade in two weeks, so we needed a version that could. D1 changes only one rule and was registered before any order. Its trade lost money, and we report that.

**Why simulate from October 23?**
That is when the strategy's actual entry signal fired. Paper trading started too late to catch it, so the model shows the full trade, and the paper account shows real execution.

**Is the script ready to use?**
The data, signal, reconciliation and P&L parts work and match IBKR. Automated order placement still failed for the illiquid CSC leg on delayed data. It needs a real-time subscription and a few weeks of supervised runs before anyone relies on it.

**Can you trust the model numbers given how illiquid CB is?**
Only roughly. Closing prices on such a thin contract can be off by about a cent, and real fills would pay the bid-ask spread, so actual results could differ in either direction. The direction of the conclusion doesn't change: the trade lost money because the spread kept diverging.

**What would it take to continue?**
A real-time data subscription, longer data history across all pairs, and months of paper trading.
