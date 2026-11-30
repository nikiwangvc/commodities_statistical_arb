# p010 Final Presentation Planning Worksheet (draft)

> Draft by Pu Chen. **Teammates: please review and edit.** Items in `[ ]` need confirmation or your input, especially your own pair results, improvements and repositories.

---

## A. Project Context and Objectives

### 1. Project title, sponsor, and team members

**Project title:** p010: Analysis and Improvement of Live Systematic Trading Strategies

**Sponsoring organization:** Group NDV (sponsor contact: Nour de Vos) [confirm the official organization name]

**Team members:** Alexandre Amalric (ana2181), Honghui Zhou (hz3145), Jiayu Zhang (jz4236), Junhao Xu (jx2716), Niki Wang (zw3290), Pu Chen (pc3260), Yintong Su (ys4099)

### 2. What is the sponsor's underlying business or investment objective?

The sponsor wants to run systematic commodity relative-value strategies: spreads between related futures, including niche commodities. The firm Blackbird is the reference model. The sponsor gave us a proxy statistical-arbitrage strategy (cointegration and mean reversion on 14 futures pairs) and a backtest report claiming 37.05% CAGR with an 11.02% maximum drawdown. Before putting capital behind it, the sponsor needs to know three things: whether those results are real and reproducible, whether the code implements the strategy correctly, and whether it can be executed at realistic cost. A successful outcome lets the sponsor decide, on evidence, whether to deploy, fix or abandon the strategy, and gives them tools to test future ideas the same way.

### 3. Where did the project stand when your team began?

We inherited the sponsor's codebase: a NautilusTrader walk-forward backtester with Johansen and half-life filters, plus an Interactive Brokers live-trading module. We also received a 3-page backtest report (14 pairs, 37.05% CAGR) and a Bloomberg CSV panel. The README and an earlier stage report claimed different results: 65.51% and 15% CAGR.

The backtester ran, but none of the following came with the materials:
- the exact price data;
- the roll tables;
- the configuration;
- the trade list behind the report.

The code's pair list (12 pairs) also differed from the report's 14 pairs. Several questions were open: which result is the reference, which data and roll rules were used, and whether the live module was safe to run. [If a previous cohort worked on p010, add what they left.]

### 4. What were your team's objectives for this semester?

We started with a literature review of high-return commodity strategies. After sponsor feedback, our focus moved to the sponsor's own strategy:
1. replicate the report on independently sourced data;
2. audit the code and its assumptions;
3. test improvements to win rate and drawdown;
4. forward-test on IBKR Paper.

The objectives evolved as evidence came in. Once replication showed that the strategy trades only 1–2 times per pair and loses money after costs, we shifted from "improve returns" to "explain why it fails, fix the execution, and build infrastructure that can test changes properly". Each member covered about 2 of the 14 pairs.

---

## B. Accomplishments and Research Findings

### 5.1 Accomplishment: an independent replication showed that the reported results cannot be reproduced; under realistic assumptions the strategy loses money

**Supporting evidence**
- **Data:** we bought dated futures contracts from Databento (10 commodities, 11 of the 14 pairs, about $8) and rebuilt continuous series with the sponsor's own roll rule.
- **CB/CSC:** −3.29% total return vs +2.1% reported.
- **CSC/ZO:** −3.84% vs +5.6% reported.
- **Trades differ too:** e.g. a 40-day losing trade vs a 2-day winner in the report.
- **Ruled out as causes:** unit errors, adjusted vs actual-contract P&L, fill timing (a 16-setting grid per pair), and leg time synchronization.
- **Roll experiment:** three roll conventions, an independent review, daily ledgers reconciled to under 1e-9 USD; every variant lost money.
- **Pipeline check:** our runner reproduced a prior native-engine run on ZS/ZW exactly.
- **Teammates:** reached the same conclusion on their pairs (e.g. CL/HO: 2 trades in 3 years). [Teammates: add your pair results.]

**Value to sponsor:** it stops the sponsor from allocating capital on numbers that cannot be reproduced. It also shows exactly which information (data source, roll table, entry rule, trade dates) would close the gap.

### 5.2 Accomplishment: a code audit found concrete defects that can inflate backtest results or break live trading

**Supporting evidence**
- **Stale second leg:** the native engine combines the current price of one leg with the previous day's price of the other in 100% of decisions (592/592 and 602/602).
- **Slippage never charged:** the configured slippage is not applied.
- **Per-trade P&L from account equity:** in one example, −$200,658 by equity change vs −$329,227 from the actual fills.
- **Units:** CB/ZO quote units are mis-handled when the data source changes (100x sizing).
- **Rolls distort the hedge ratio:** 18.3 vs 6.4 when refitted consistently across the roll.
- **Orders:** positions are updated on order submission rather than on fill.
- **Capacity:** at the reported size, CB needs 66 contracts on days with about 42 traded; a 1%-of-volume cap cancels every entry.

**Value to sponsor:** a prioritized fix list for the sponsor's live system, with a test for each item. These defects would cause real losses or misleading reports if the system went live.

### 5.3 Accomplishment: an end-to-end, automated IBKR Paper trading pipeline, with the first real fills and measured execution costs

**Supporting evidence**
- **Signal program:** a daily program whose historical replay matches 1,188/1,188 decisions of the reviewed backtest.
- **Order script:** paper-only (port and DU-account checks, no duplicate orders, kill switch).
- **Reconciliation:** daily against IBKR.
- **Automation:** Windows scheduling; 97 automated tests.
- **Live trades:** CSC sold 2 at 1.583/1.582 (Nov 25); CB bought 1 at 135.975 (Nov 30). IBKR positions match our records.
- **Measured costs:** the CB bid-ask spread is about $490 per contract vs the $2 assumed; commissions are $2.96 per contract; one leg stayed unhedged for 5 days because CB is illiquid.

**Value to sponsor:** a reusable, tested way to take any strategy from signal to broker fill, with full audit trails. Real cost data shows that the backtest's cost assumptions are off by orders of magnitude for illiquid contracts.

[Teammates: if your work (e.g. Mia/Niki's improved strategy) is a top-3 result, propose it here.]

### 6. What methods, data, and models produced these results?

- **Model:** the sponsor's own. Cointegration between two futures (Johansen test at 95%), a hedge ratio and spread estimated on a 200-day window refit every 50 days, z-score entry at |z| > 2 when turning back, exit at |z| < 0.5, a stop at |z| > 4, a 40-day time stop and a half-life filter (≤15 days). We kept the rules unchanged so that results are comparable.
- **Engine:** the original NautilusTrader backtester, with flag-gated fixes. Turning the flags off reproduces the original behaviour exactly.
- **Data:** Databento dated contracts (daily bars and contract definitions). We chose Databento because Bloomberg is only available on campus, and IBKR's history for expired contracts is limited. Its daily bars use UTC dates, not exchange settlements.
- **Accounting:** P&L re-marked on the actual contracts held, with explicit roll costs.
- **Paper trading:** signals on day D's close, orders the next day near the close, limit orders at the mid, reconciliation against IBKR exports.
- **Pre-registration:** execution rules and diagnostic versions were committed before any orders were placed.
- **Alternatives considered:** TradingView (used by one teammate), IB historical data, and an HMM regime model from the crude-oil literature (not implemented).

### 7. How reliable are your results?

**Strong:**
- the pipeline reproduces prior runs exactly;
- turning the fixes off reproduces the original code;
- the roll ledgers reconcile to under 1e-9 USD;
- independent reviewers re-checked the key runs;
- live IBKR positions match our records.

**Weak:**
- only 1–2 trades per pair, so returns and win rates have essentially no statistical power;
- the backtests are in-sample, and the pairs were selected by the sponsor on full history, so there is selection bias;
- daily UTC bars are not settlements, and our quotes are delayed by up to 15 minutes;
- paper fills are simulated by IBKR;
- 3 pairs (TT/ZS, TT/TT2, C/CC) lack data.

**Untested so far:** 7.5 months of fresh data (Apr–Nov 2026) has not been used in any test and is available as a true out-of-sample period.

### 8. What can the sponsor actually use today?

- **Validated:**
  - the Databento dataset and build scripts;
  - the replication runner;
  - the audit findings with tests;
  - the daily signal, order and reconciliation scripts (paper only).
- **Prototype:** the unattended daily automation (first supervised run Dec 1); the D1 diagnostic book (relaxed filter, not evidence of edge).
- **Preliminary:** the shadow test of relaxing the Johansen filter (pre-registered window Nov 30 – Feb 26); teammates' improved-strategy backtests [Mia/Niki to summarize].
- **Not ready:** the sponsor's original live-trading module, which needs the audited fixes and sponsor approval.

---

## C. Failures, Blockers, and Lessons Learned

### 9. What approaches failed or produced disappointing results?

- **Exact replication:**
  - *Hypothesis:* the sponsor's 14-pair results can be reproduced from public data.
  - *What we tried:* matching units, P&L basis, fill timing, 16 parameter settings and leg synchronization.
  - *Result:* no setting reproduced the reported trades.
  - *Lesson:* the gap comes from data and rule details we don't have.
- **Time-synchronization explanation:**
  - *Hypothesis:* stale-leg prices create false short-term winners.
  - *What we tried:* re-running in the engine's native unsynchronized mode on three pairs.
  - *Result:* stale prices occurred in every decision but produced no report-like trades.
  - *Lesson:* it is a real bug, but not the explanation for the gap.
- **Earlier signal refinements:**
  - a stricter Johansen rank filter removed almost all trades;
  - beta-stability filters gave no improvement;
  - a cost filter improved CAGR to +0.33% but had too few out-of-sample trades to confirm;
  - risk budgets cut maximum drawdown from 14.9% to 2.3%, but by reducing exposure, not by adding return.
- **Execution:**
  - a first-session requote rule proved too hasty (amended before the next session);
  - mobile orders lacked an order reference, which complicated reconciliation.

[Teammates: add your failed approaches.]

### 10. What were your most important blockers?

**Blocker 1: missing details of the sponsor's original run.** We don't have the price source, roll table, exact entry rule, Johansen settings, configuration or trade dates. We rebuilt everything ourselves and documented every assumption. Status: unresolved. Resolution: the sponsor shares one original run folder or the trade list.

**Blocker 2: the strategy trades too rarely to evaluate.** About 0.4 entries per year per pair, so two weeks of paper trading cannot judge it. Attempted: a pre-registered shadow version (relaxed filter), and a diagnostic paper book to exercise execution. Resolution: longer history, all pairs as a portfolio, and out-of-sample testing on the fresh 2026 data.

**Blocker 3: data and market access.**
- Bloomberg requires on-campus use.
- TT and C data are missing (3 pairs).
- There is no real-time CME dairy subscription, so we trade on delayed quotes.
- The IBKR API only returns recent executions, so exports must be daily.

Status: we work around them (Databento, delayed quotes, daily automated exports). Resolution: a small data budget and a CME subscription.

### 11. Which negative findings should future cohorts treat as established, and which deserve another investigation?

**Treat as established** (credible evidence):
- the defects in the original code (stale leg, uncharged slippage, equity-based trade P&L, unit handling, position-on-submit);
- CB/CSC and CSC/ZO lose after costs under every roll convention we tested;
- the reported size is infeasible given contract volumes;
- stale-leg timing does not explain the reported returns.

**Revisit** (failed for lack of data, time or testing):
- whether the report is reproducible with the sponsor's exact data;
- whether relaxing filters, or a longer history, finds a real edge;
- portfolio-level results across all 14 pairs;
- intraday entries and fundamental signals (COT, USDA, weather), which were never tested.

### 12. What would you do differently if you were starting the semester again?

1. Get the sponsor's exact data, configuration and trade list in week 1, before replicating anything.
2. Agree on one common pipeline and results template for all members from the start; we lost time reconciling different tools.
3. Check units, multipliers and contract specs first.
4. Build the paper-trading and reconciliation infrastructure early, so live evidence accumulates for weeks rather than days.
5. Pre-register every experiment, to avoid tuning toward the report's numbers.

---

## D. Opportunities for Next Semester

### 13.1 A portfolio-level, out-of-sample evaluation of all 14 pairs on one common pipeline, with realistic costs and a longer history

- **Why it matters:** single pairs trade too rarely to judge. The sponsor's report is a portfolio claim, so only a portfolio-level test can confirm or refute it.
- **Expected deliverable:** a 14-pair dataset (longer history plus the untouched Apr–Nov 2026 data), a portfolio backtest with realistic costs and capacity limits, and a decision memo: deploy, fix or drop.

### 13.2 Fix the sponsor's live execution path, and run multi-pair automated paper trading with spread/combo orders

- **Why it matters:** the audit found defects that would cause losses live. Separate leg orders already left us with a 5-day unhedged position.
- **Expected deliverable:** a patched and tested live module (dated contracts, combo orders, raw-price sizing, fill-based positions); at least 8 weeks of automated paper trading with daily reconciliation; measured slippage per contract.

### 13.3 Pre-registered signal research to fix trade scarcity

Relaxed filters (shadow results), regime filters (e.g. an HMM), fundamental signals (COT, USDA, weather), and intraday entries.

- **Why it matters:** the strategy's core weakness is that it rarely trades. More good signals are needed before returns can even be measured.
- **Expected deliverable:** a ranked list of tested signal changes with out-of-sample results, costs included, and the best candidate running in paper trading.

### 14. What evidence suggests these opportunities are worth pursuing?

**Evidence-supported:**
- the Johansen filter blocked 14 of 14 CB/CSC entry crossings, so relaxing it raises expected signals from about 1.6% to about 21% over two weeks;
- 7.5 months of untouched data enables a genuine out-of-sample test;
- the audited defects are concrete and testable;
- measured costs (a $490 spread vs $2 assumed) show that execution modelling changes conclusions;
- risk budgets already cut drawdown sharply.

**Speculative:** whether any signal change produces positive returns after costs; the value of fundamental and intraday data.

### 15. What would a successful next semester look like?

- **Priority 1:** a 14-pair portfolio verdict on common data, with an out-of-sample result and realistic costs.
- **Priority 2:** a fixed live module plus at least 8 weeks of automated paper trading, with daily reconciliation residuals under $1 and a slippage report.
- **Priority 3:** at least 3 pre-registered signal tests, with at least 30 portfolio trades in the evaluation.

Success means: the sponsor gets a clear, evidence-based go/no-go decision and a validated platform for testing new ideas.

### 16. What would the next cohort need to succeed?

- **From the sponsor:** the original run artifacts (data, configuration, trade list); agreement on evaluation priorities and metrics; approval to modify the live module.
- **Data:** a Databento budget (roughly tens of dollars for longer history across 14 pairs), data for TT and C, and optionally a CME real-time subscription.
- **Systems:** an IBKR Paper account, the shared Python environment (statarb), and on-campus Bloomberg for cross-checks.
- **Must be resolved first:** the sponsor's original run artifacts, and the evaluation priorities.

---

## E. Continuity and Handoff

### 17. What exactly will you leave for the next cohort?

GitHub: https://github.com/nikiwangvc/commodities_statistical_arb
- **`pu/paper-trading`:** the paper-trading pipeline: daily signal, order script, reconciliation, automation, 97 tests. Docs are in `doc/paper/` (runbook, automation setup, field mapping, pre-registrations, audit).
- **`pu/cb-csc-zo-replication`:** the replication runner, real-contract ledger, sensitivity grid and time-sync test. Docs are in `doc/replication/`.
- **`data`:** the Databento dataset (raw files, research view, data dictionary, hashes).
- **`test`:** the original audit report and earlier GC/GC2 and ZS/ZW runs.
- **Data acquisition scripts and inventory:** kept locally [move to a shared location before handoff]. A Databento account is needed to extend the data.
- **Known issues:**
  - a $44.77 unexplained NAV residual;
  - quotes are delayed;
  - 3 pairs lack data;
  - the sponsor's live module is unfixed.

[Teammates: add your repositories, branches and results.]

### 18. How can the next cohort become productive quickly?

1. Set up the environment, run the test suite, and reproduce the ZS/ZW and CB/CSC baseline backtests from the docs (1–2 days).
2. Extend the Databento dataset to all 14 pairs with a longer history, using the existing top-up and build scripts.
3. Run the portfolio backtest on the common pipeline, with the agreed results template and the Apr–Nov 2026 out-of-sample period.

---

## F. Sponsor Continuation Proposal

### 19. Why should the sponsoring organization continue this project next semester?

This semester turned an unverifiable backtest claim into a tested research platform. The sponsor now has:
- independent data;
- a replication pipeline that reproduces prior runs exactly;
- a documented list of code defects;
- an automated IBKR Paper system with real fills and daily reconciliation.

What remains is the question the sponsor actually cares about: does this strategy family make money at portfolio level, after real costs? The infrastructure to answer it now exists. Another semester is a low-cost way to get the answer, because students can run the portfolio test, fix the live module, and test signal improvements in parallel. Expected outcomes: a portfolio-level go/no-go verdict, a fixed live module, and a ranked set of tested signal improvements.

### 20. What decisions or commitments do you need from the sponsor?

- Share the original run artifacts (data source, roll table, configuration, trade list) behind the report.
- Choose the priority: a portfolio verdict first, or signal research.
- Approve changes to the live-trading module.
- Approve a small data budget, and optionally a CME real-time data subscription.
- Give regular technical feedback (monthly check-ins).

### 21. What is the single most compelling reason to continue the project?

"We've built the tools to test this strategy honestly, with independent data, audited code and real broker fills. One more semester can turn that into a clear portfolio-level answer on whether the strategy deserves real capital."

---

## G. Presentation Planning

### 22. Time allocation (17 minutes)

| Section | Target time |
|---|---|
| Executive summary and sponsor objectives | 2 min |
| Inherited work and this semester's approach | 2 min |
| Accomplishments, findings, and validation | 5 min |
| Failures, blockers, and lessons learned | 2 min |
| Next-semester opportunities and research plan | 4 min |
| Sponsor continuation proposal and closing | 2 min |

### 23. Five most important visuals

1. **A table of the reported vs replicated results per pair.** Message: "The reported returns can't be reproduced; under realistic assumptions the strategy loses money."
2. **An audit defect table with impact.** Message: "The original code has specific bugs that inflate results or would break live trading."
3. **The pipeline diagram plus IBKR screenshots.** Message: "We built an automated, reconciled paper-trading system, and it is running with real fills."
4. **Assumed vs measured execution costs** (a $2 vs $490 spread; a one-leg exposure timeline). Message: "Real execution costs are far higher than the backtest assumes."
5. **The next-semester roadmap.** Message: "The next semester can deliver a portfolio-level go/no-go decision."

### 24. Challenging questions the sponsor might ask

- *Why can't you reproduce our results; isn't it your data?* We ruled out units, P&L basis, timing, parameters and synchronization; the remaining gap needs your exact data and roll table.
- *Why only a few pairs?* Time and data: 3 pairs lack data, and single pairs trade too rarely. Hence the portfolio proposal.
- *Did you improve anything?* The execution fixes are verified. Risk limits cut drawdown sharply. Signal changes have not yet shown robust out-of-sample gains, and we say so.
- *Is paper trading meaningful with so few trades?* It validates execution and measures real costs, not returns.
- *Why trust your code over ours?* Every fix sits behind a flag; turning it off reproduces your original results exactly.
- *What would continuing cost us?* A small data budget, the original run artifacts, and monthly feedback.

---

## H. Final Readiness Checklist

- [x] We clearly distinguish inherited work from this semester's contributions.
- [x] We demonstrate measurable progress toward the sponsor's objectives.
- [x] We support major findings with credible quantitative evidence.
- [x] We discuss unsuccessful experiments and what they taught us.
- [x] We identify unresolved blockers and potential solutions.
- [x] We clearly distinguish validated results from preliminary research.
- [x] We propose substantive, feasible research for the next cohort.
- [x] We explain why the proposed next-semester work creates value for the sponsor.
- [ ] We have prepared reproducible research materials for the incoming team. (Data scripts are still local; teammates' materials not yet collected.)
- [x] We finish with a compelling argument for project continuation.
- [ ] We can complete our presentation within 20 minutes. (Not yet rehearsed.)
