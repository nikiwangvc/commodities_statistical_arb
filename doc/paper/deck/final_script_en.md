# Spoken Script: CB/CSC Pair Trading & IBKR Paper Update (8 Slides)

> **Presenter notes**: First-person English script (`I` / `we`), ~40–65 seconds per slide (~105–155 words each). Strategy results come from the model; live paper execution was tested for workflow plumbing and reconciliation.

---

## Slide 1 — Title (`CB/CSC pair trading: results and an automated IBKR paper-trading workflow`)

**Target time**: ~45 seconds (~104 words)

> Hello everyone. Today I want to walk through our final update on the CB/CSC pair-trading project—covering our strategy replication, the model result over the paper-trading window, live execution via our automated IBKR Paper script, and our conclusions.
> Let me state the core distinction up front: all strategy performance numbers come from the model, whereas execution plumbing and broker reconciliation were tested live on IBKR Paper.
> I will start by comparing the main strategy and our diagnostic version D1, then show the multi-year backtest, the simulated paper-window trade, what actually happened in IBKR Paper, and what we are handing off.

---

## Slide 2 — Main version vs D1

**Target time**: ~60 seconds (~149 words)

> Here is how our two strategy versions compare. Both use the exact same core cointegration mean-reversion rules on CB butter versus CSC cheese on CME: a 200-day estimation window refitted every 50 days, entering when absolute z exceeds two and turns back, exiting inside 0.5, stopping at four, a 40-day time stop, and a half-life filter.
> The only difference is that the main version adds the Johansen 95% cointegration filter. Historically, that filter is very strict: it passed on just 8.4% of days and blocked all 14 of 14 CB/CSC entry crossings, giving roughly a 1.6% signal chance in two weeks versus about 21% without it.
> This week, main had no signal: on November 30 the spread turned back inside the threshold, but Johansen failed and blocked entry. D1 removes only Johansen and was pre-registered on November 25 before any order.

---

## Slide 3 — Backtest results vs sponsor report

**Target time**: ~48 seconds (~113 words)

> Next is our independent backtest under the full rules with Johansen turned on, from November 20, 2023 to April 10, 2026, using a separate 10-million-dollar account per pair, 5% risk, and the 200-by-50 windows.
> On CB/CSC, we got minus 3.29% from one trade—a 40-day time exit at a loss. On CSC/ZO, we got minus 3.84% across two trades.
> Turning the Johansen filter off did not reproduce the sponsor's report either: none of the 16 parameter settings we tested matched. By comparison, the sponsor report claimed plus 2.1% on CB/CSC and plus 5.6% on CSC/ZO, so that gap remains unexplained by our replication.

---

## Slide 4 — Model result over the paper window

**Target time**: ~63 seconds (~153 words)

> Because paper trading started late, I simulated D1 from its actual entry signal: triggered October 22, entered at the October 23 close, and exited at the 40-day stop on December 2.
> Using Databento closes, we held long one CB and short two CSC—hedge ratio about 2.02, rounded to two—rolling CBZ6 to CBF7 on October 30 and CSCZ6 to CSCF7 on November 20.
> Across those four contract legs, CB lost 170 and 1,840, and CSC lost 360 and 1,600. Cumulative gross fell from minus 410 on October 30 to minus 2,170, minus 3,660, and minus 3,970 at exit. After 35.52 in commissions for 12 contract-sides at 2.96, net P&L was minus 4,005.52—about minus 0.4% of one million dollars.
> The spread kept diverging—CB fell about seven cents and CSC rose about 2.4 cents. Main stayed out at zero P&L, avoiding a loss here, though one trade is not evidence about the strategy.

---

## Slide 5 — Live execution via my script on IBKR Paper

**Target time**: ~60 seconds (~147 words)

> Turning to live execution on IBKR Paper, we got real fills: selling two CSC at 1.583 and 1.582 on November 25, and buying one CB five days later at 135.975 on November 30, leaving one leg unhedged for five days at 2.96 commission per contract-side.
> Our script's positions and P&L reconcile exactly with IBKR—on December 2, both show minus 168.88 unrealized including commissions.
> The automated exit due December 2 did not fill on December 2 or 3, which surfaced real bugs we have now fixed: on December 1, a closed task console window, now hidden with recovery; on December 2, delayed data lacking a two-sided CSC quote, now handled with retries and a pre-registered fallback; and on December 3, 0.025 tick rounding, competing login detection, and export handling after rejected orders. Every failure stopped safely, with zero wrong trades.

---

## Slide 6 — The script workflow: daily paper-trading loop

**Target time**: ~48 seconds (~113 words)

> This diagram shows the automated daily loop running hidden under Windows Task Scheduler, backed by about 120 automated tests.
> At 15:30, the script pulls the latest data and computes the daily signal. Around 16:40, it runs order placement with strict paper-only safeguards: only paper ports 7497 or 4002, a DU paper account check, duplicate-order protection, and a kill switch. At 17:30, it exports IBKR activity, reconciles positions and P&L against our ledger, and writes the daily summary with IBKR P&L.
> Notice the placeholder box at the bottom for the December 4 end-to-end test, which we will update right after this morning's verification run.

---

## Slide 7 — What live trading revealed that backtests cannot

**Target time**: ~51 seconds (~122 words)

> Live paper trading revealed execution realities that historical backtests miss completely.
> First, CB butter is extremely illiquid—only three to 47 contracts trade per day, and its daily close can differ from settlement by about one cent, or 200 dollars per contract.
> Second, as you can see in the live TWS quote on the slide, the CB bid-ask spread is around 490 dollars per contract, compared with only two dollars assumed in backtests.
> Third, commissions add 2.96 per contract-side. Fourth, thin liquidity creates real one-leg fill risk when one side fills days before the other.
> Because these execution delays and fills materially change outcomes, model P&L and actual execution P&L must always be reported separately.

---

## Slide 8 — Conclusions and handoff

**Target time**: ~49 seconds (~117 words)

> To conclude: the sponsor's reported returns could not be reproduced, and with or without the Johansen filter, CB/CSC loses money. The underlying issue is clear—the spread often fails to revert within the 40-day stop, and trades occur too rarely to judge statistically.
> On the engineering side, we delivered a tested, automated, and reconciled IBKR paper-trading workflow alongside our replication and audit codebase on GitHub at `nikiwangvc/commodities_statistical_arb`, branch `pu/paper-trading`.
> For next steps, we recommend evaluating the strategy over a longer history and across all pairs, securing real-time market data rather than delayed feeds, and running paper trading for months rather than days. Thank you—I am happy to take questions.

---

## 5 Likely Questions & Short Answers

1. **Why D1?**  
   **A**: The main version's Johansen 95% filter is so strict—passing on only 8.4% of historical days and blocking 14 of 14 CB/CSC entry crossings—that the two-week signal chance is about 1.6%, and it stayed flat all week (blocking a crossing again on November 30). Without relaxing Johansen, we would have had zero live orders to exercise our paper-trading and reconciliation workflow, so we defined D1 strictly to test execution plumbing.

2. **Is D1 cherry-picking?**  
   **A**: No. D1 was pre-registered on November 25 before any order was placed, specifically to avoid post-hoc rule selection, and we report it transparently alongside main. In fact, D1 lost money in the simulated paper window (minus 4,005.52 net), while main stayed out at zero, and neither version claims positive strategy edge—one trade is not evidence about the strategy.

3. **Why simulate from Oct 23?**  
   **A**: Paper trading started late on November 25, well after D1's actual entry signal fired on October 22 for entry at the October 23 close, with its 40-day time stop falling on December 2. Simulating from October 23 through December 2 lets us evaluate the full model trade over the paper window cleanly, while keeping actual live IBKR Paper execution results and delays reported separately.

4. **Is the script usable?**  
   **A**: Yes, for automated IBKR Paper testing and as an audited foundation. We found and fixed the December 1–3 operational bugs—hidden scheduled-task recovery, quote retries and fallback, 0.025 tick rounding, competing login alerts, and rejected-order export handling—every failure stopped safely without wrong trades, positions and P&L reconcile exactly with IBKR (minus 168.88 on December 2), paper-only safety locks are enforced, and about 120 automated tests cover the pipeline. Before live capital, it still needs real-time data and multi-month paper runs.

5. **Why trust the model numbers given illiquid closes?**  
   **A**: That is a great point: CB trades only 3 to 47 contracts a day and its close can differ from settlement by about one cent ($200 per contract), while live bid-ask spreads run around $490 per contract versus the $2 assumed in backtests. Because Databento close simulations ignore that $490 spread and multi-day one-leg fill delays, the simulated minus 4,005.52 loss is actually an idealized floor—real liquidity friction reinforces our negative finding rather than overturning it.
