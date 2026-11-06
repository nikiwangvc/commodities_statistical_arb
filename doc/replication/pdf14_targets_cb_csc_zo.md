# PDF targets: CB/CSC and CSC/ZO (Blackbird proxy replication)

Source: `C:\CU\IEOR 4511\statsArb-main\doc\Portfolio Strategy Performance Report.pdf`
(3 pages, dated "April 23, 2026"). It is not part of this repo.

## How the PDF was read

- The statarb env has no PDF library. The coordinator approved two readers that
  were already on the machine, so nothing was installed.
- Text came from Git-for-Windows `/mingw64/bin/pdftotext` (xpdf 4.06), run in
  three modes: `-layout`, `-raw` and `-table`, each per page (`-f N -l N`).
- **Visual verification was not possible.** The coordinator asked me to check
  every table number against the rendered page with the Read tool. That tool
  needs `pdftoppm` (poppler) to render pages, and `pdftoppm` is not installed.
  The xpdf build has no bbox output either. Instead, every number below was
  checked across all three text modes, and they agree.
- One mode had trouble. In `-layout` mode, the CT/ZO row on page 3 came out
  split across two lines with its numbers out of order. The `-raw` and `-table`
  modes print it as one clean row: `CT/ZO +1.4% +3.2% 0.24 -9.2% 4 75% 21.2d`.
  This does not affect the CB/CSC or CSC/ZO rows.

## 1. Target rows, exactly as printed (page 2, Section 3)

Section heading (p.2): "3. Individual Asset Performance (Standardized 5% Risk)"
— "The following table shows the entire-leg trading performance for the full legs."

The column headers wrap in the PDF ("Shar / pe", "Total / Ret.", "Win / Rate").
They are joined here:

| Pair   | APY   | Total Ret. | Sharpe | Max DD | Trades | Win Rate | Avg Hold |
|--------|-------|------------|--------|--------|--------|----------|----------|
| CB/CSC | +0.9% | +2.1%      | 0.89   | 0.0%   | 1      | 100%     | 2.0d     |
| CSC/ZO | +2.3% | +5.6%      | 0.76   | -2.6%  | 1      | 100%     | 8.0d     |

The printed text lines (`-raw`, p.2) are:

```
CB/CSC +0.9% +2.1% 0.89 0.0% 1 100% 2.0d
CSC/ZO +2.3% +5.6% 0.76 -2.6% 1 100% 8.0d
```

Notes on these rows:
- The CB/CSC Max DD is printed as `0.0%`, with no minus sign. Other rows print
  `-0.0%` (TT/ZS, GC/GC2, CL/HO, TT/TT2).
- Each pair has exactly one trade, so its Sharpe comes from one trade's
  equity path. A 100% win rate here means 1 win out of 1 trade.
- The PDF does not define APY, Sharpe (annualisation, rf), the Max DD basis
  (pair equity or pair P&L over portfolio NAV), or the pair-return denominator.
- Related rows that share legs (p.2, for reference only):
  `CB/ZO +2.2% +5.4% 0.67 -3.6% 3 100% 4.3d` and
  `DA/ZO +1.5% +3.5% 0.67 -1.5% 1 100% 7.0d`.

## 2. Portfolio and strategy settings, quoted verbatim

| Setting | Verbatim text | Page |
|---|---|---|
| Date | "Date: April 23, 2026" | 1 |
| Risk per trade / DD limit | "Risk Parameters: 5% Fixed Risk Per Trade \| Monthly Drawdown Limit: 6%" | 1 |
| Capital | "Initial Capital: $10,000,000" | 1 |
| Lag count | "finalized performance metrics for the 15-lag multi-asset futures spread portfolio" | 1 |
| Risk + DD | "combines a 5% risk-per-trade allocation with a strict 6% Monthly Drawdown (Max DD per Month) threshold" | 1 |
| Dates | "Data spans November 20, 2023, to April 10, 2026 (612 Days)." | 2 |
| Initial cash (table) | "Initial Cash $10,000,000" | 2 |
| Monthly DD (table) | "Monthly Drawdown Limit -6.00%" | 2 |
| Table basis | "Individual Asset Performance (Standardized 5% Risk)" | 2 |
| Pair count | "Candidate set: Trading opportunities are drawn from a fixed set of 14 asset pairs identified by the Johansen selection step." | 3 |
| Selection | "Universe selection: Use the Johansen cointegration test to identify cointegrated asset pairs across calendar-based spreads and inter-commodity pairs." | 3 |
| Windows | "Walk-forward testing: Apply a walk-forward protocol with a 200-day estimation window followed by a 50-day trading (out-of-sample) window." | 3 |
| Johansen gate | "Re-estimation rule: If the Johansen test fails during an estimation window, no trades are opened during the subsequent 50-day trading window; the next estimation window is used to re-evaluate cointegration." | 3 |
| Entry z | "Entry signal: Enter when the absolute value of the z-score exceeds 2 (\|z\| > 2) and the spread shows signs of mean reversion toward the mean." | 3 |
| Stop | "Stop loss: Set stop-loss at 4-sigma of the spread return distribution estimated during the in-sample period." | 3 |
| Time exit | "Time-based exit: Close any position after 40 days if neither take-profit nor stop-loss has been hit." | 3 |
| Sizing | "Position sizing: Calculate position size so that the maximum loss per trade (at stop-loss) is limited to 5% of portfolio capital." | 3 |
| Spread | "Spread definition: Use the log-price spread for all pair calculations." | 3 |
| Thresholds | "All statistical thresholds (z-score, sigma multipliers) are computed from the estimation window data." | 3 |
| Costs | "Transaction costs, slippage, and overnight financing are included in the backtest as per the configuration in the config folder." | 3 |

Portfolio-level metrics (p.2), for context. They are not targets for T2:
Total Return +114.71%, CAGR 37.05%, Sharpe 2.07, Sortino 2.53,
Max Portfolio Drawdown -11.02%, Monthly Drawdown Limit -6.00%, Calmar 3.36.

### What the PDF does not state
- An exit / take-profit z threshold. Page 3 mentions "take-profit" but gives no
  level.
- The Johansen confidence level, deterministic term or lag order.
- The half-life filter. "signs of mean reversion" is not defined.
- Whether "40 days" means calendar days or trading observations.
- Fee per contract and slippage. The text only says "as per the configuration
  in the config folder"; it gives no numbers.
- Whether the 6% monthly DD is a hard gate, and how it is implemented.
- How the $10M is allocated to pairs, and the contract multipliers.
- Which leg is A and which is B. The printed order is used.
- Financing terms.
- The price data source, roll method and calendar.

## 3. Inconsistencies to record

1. **14 pairs vs 15 lags.** Page 1 describes a "15-lag ... portfolio". Page 3
   says "a fixed set of 14 asset pairs". The Section 3 table on pp.2–3 has
   **14** rows: ZS/ZW, TT/ZS, GC/GC2, HO/HO2, CB/CSC, CSC/ZO, CL/HO, CB/ZO,
   DA/ZO, TT/TT2, RS/ZW, C/CC, ZO/ZR, CT/ZO. The 15th lag is never identified.
2. **The PDF portfolio is not in the repo.** `src/config/lags_future.json`
   has 12 lags and contains neither CB/CSC nor CSC/ZO. The only nearby entry is
   Lag17 CSC/W. Those 12 lags therefore cannot be the PDF's 14/15-lag portfolio.
3. **612 days vs observed dates.** The PDF says "612 Days" for
   2023-11-20..2026-04-10. That window has 872 calendar days and about 610–620
   weekdays. The prior ZS/ZW replication found 599 paired observations, and
   GC/GC2 found 620 weekdays. "612" matches neither.
4. **Stop definition.** The PDF puts the stop at "4-sigma of the spread
   **return** distribution". The native code stops at |z| > 4 on the
   spread-**level** z-score, using the estimation-window mean and sd.
5. **Financing.** The PDF says overnight financing is included. The native
   engine has no financing model, and the repo config folder has no financing
   parameter.
6. **Slippage.** The PDF says slippage is included. The repo's
   `backtest_params_future.json` sets `"slippage": 0.003`. On the native
   futures path, that value is only attached as an instrument taker/maker fee,
   and the `PerContractFeeModel` ignores it. In practice, no slippage is
   charged. The ZS/ZW smoke test confirmed this: `configured_slippage_applied:
   false`.
7. **Monthly DD limit.** The PDF prints "6%" (p.1) and "-6.00%" (p.2). No
   monthly-drawdown gate exists in the repo's backtest code.

## 4. Known unit issue (recorded, not fixed here)

Coordinator note, from T1: Databento CB and ZO prices are quoted in US cents.
That gives USD point values of **200** (CB) and **50** (ZO).
`src/config/universe_future.json` instead has CB = 20000 and ZO = 5000, which
assume USD-quoted prices. CSC = 20000 is correct.
`src/config/replication/pdf14_cb_csc_zo.json` carries the universe values
unchanged and flags them. T3 will fix this. Until then, any run with cents
prices will size CB and ZO legs 100x too small in contracts and their P&L
100x too large per contract.

## 5. Mapping into the replication config

See `src/config/replication/pdf14_cb_csc_zo.json`. Each value is tagged
`pdf` (stated in the PDF) or `assumption` (repo default or prior-replication
protocol).
