# CB/CSC and CSC/ZO: native-engine replication vs PDF (group meeting 2026-11-06)

## Executive summary

1. **What we reproduced.** We ran the PDF's rules on the native walk-forward engine on
   Databento ratio-adjusted front-month data: 200/50 windows, Johansen gate, entry |z|>2, 4σ stop,
   40-day time exit, 5% risk and $10m per pair, over 2023-11-20..2026-04-10. With units corrected
   (V1), both pairs lose money. CB/CSC: total return -0.032922701999999915 from 1 trade (PDF
   +2.1%). CSC/ZO: -0.038445273999999974 from 2 trades (PDF +5.6%). Our trades are not the PDF's
   trades: they differ in count, holding period and outcome.
2. **Why it differs: a data or rule gap.**
   - **Not units.** V0 and V1 give identical signals.
   - **Not ratio-adjustment (T4).** Re-marking V1's trades on the real dated contracts leaves both
     pairs negative: -0.026004600000000044 and -0.03840980000000005 with the same quantities.
   - **Not look-ahead timing (T5).** None of the 16 fill-timing/parameter settings reproduces the
     PDF's short, profitable single trades, including optimistic same-bar fills.
   - **Not time synchronization (T7).** NOT SUPPORTED as the PDF-gap explanation, including
     cross-exchange CT/ZO; stale leg-B decisions and non-executable fill gains are real.
   - **What remains.** Price source/roll, the entry rule and the Johansen settings.
3. **Capacity failure (A14).** With orders capped at 1% of daily volume, every entry is cancelled:
   4 on CB/CSC and 8 on CSC/ZO. The V1 CB/CSC entry needed 66 CB contracts on a day with volume
   42. V1 is not executable at $10m.
4. **One-trade statistical caveat.** Each PDF row is 1 trade, and V1 has 1 and 2 trades. A "100%
   win rate" or a Sharpe from one trade is not evidence of an edge in either direction (audit
   A13). These rows test the pipeline, not the strategy. CSC/ZO trade 2 also rests on an unstable
   beta (18.316808354986, see below).
5. **What we need from Nour:**
   - the price source and continuous-series construction;
   - the roll table (dates and contracts);
   - the exact entry rule for "signs of mean reversion";
   - the Johansen settings: confidence level, deterministic term, lag order;
   - the entry and exit dates of the PDF's single CB/CSC and CSC/ZO trades.

   With the trade dates alone we can check directly whether the trades fall in one of our
   windows.

## Headline runs (T3; full table, trade details and commands in [v1_audit_runs.md](v1_audit_runs.md))

Total return and max DD are fractions from each run's `summary.json`. The PDF row shows the
PDF's own figures.

| pair | run | total return | Sharpe | max DD | trades |
|---|---|---|---|---|---|
| CB/CSC | PDF | +2.1% | 0.89 | 0.0% | 1 (100% win, 2.0d) |
| CB/CSC | V0 (CB×20000) | -0.04207666600000004 | -0.5773695694813833 | -0.057494044582867776 | 1 |
| CB/CSC | **V1 (CB×200)** | -0.032922701999999915 | -0.5420791210384928 | -0.040924072020265934 | 1 (40-day time exit) |
| CB/CSC | A07 slippage 0.003 | -0.037925726999999965 | -0.6103348250837011 | -0.0435088747381418 | 1 |
| CB/CSC | A14 ≤ 1% volume | 0.0 | 0.0 | 0.0 | 0 (4 entries cancelled) |
| CSC/ZO | PDF | +5.6% | 0.76 | -2.6% | 1 (100% win, 8.0d) |
| CSC/ZO | V0 (ZO×5000) | -0.03772455299999988 | -0.5197620926995468 | -0.07892949655440173 | 2 |
| CSC/ZO | **V1 (ZO×50)** | -0.038445273999999974 | -0.5055681515405854 | -0.08387092494046633 | 2 (21-day stop, 25-day exit) |
| CSC/ZO | A07 slippage 0.003 | -0.04620843000000008 | -0.6029633341402724 | -0.0878505402036539 | 2 |
| CSC/ZO | A14 ≤ 1% volume | 0.0 | 0.0 | 0.0 | 0 (8 entries cancelled) |

A03 (fill-based P&L) and A11 (gross leverage ≤ 2x) are identical to V1. V1's peak gross leverage
is 0.8831201117965306 and 0.9146806099095521. Not implemented: the 6% monthly drawdown limit and
financing.

## T4: real-contract ledger ([real_contract_pnl.md](real_contract_pnl.md))

The V1 signals, betas and directions are re-marked on the dated contracts actually held, with
explicit roll closes and opens at $2 per contract per side.

| pair | ledger | total return | Sharpe | max DD | trades | fees USD |
|---|---|---|---|---|---|---|
| CB/CSC | V1 (adjusted) | -0.032922701999999915 | -0.5420791210384928 | -0.040924072020265934 | 1 | 588.0 |
| CB/CSC | same_qty | -0.026004600000000044 | -0.5135815574746501 | -0.031594815766506246 | 1 | 1176.0 |
| CB/CSC | resized | -0.033184800000000014 | -0.5440962070950152 | -0.04113456157687845 | 1 | 1488.0 |
| CSC/ZO | V1 (adjusted) | -0.038445273999999974 | -0.5055681515405854 | -0.08387092494046633 | 2 | 2240.0 |
| CSC/ZO | same_qty | -0.03840980000000005 | -0.5216637356253596 | -0.0852055192048643 | 2 | 2688.0 |
| CSC/ZO | resized | -0.038883800000000135 | -0.5103408638702427 | -0.08393671372958511 | 2 | 2728.0 |

Re-marking moves P&L but not the sign or the trade count. Ratio adjustment is not why we miss
the PDF.

## T5: fill timing × exit_z × half-life × Johansen, 16 settings ([timing_sensitivity.md](timing_sensitivity.md))

**No setting matches.**

- **CB/CSC.** Every trade lasts 27–43 calendar days (19–29 observations). With the Johansen gate
  on, only the 2024-11-21 window passes. Its trade is a 40-day loser in all 8 Johansen-on
  settings: -329227.02 under d1 and -189234.89 under same_bar.
- **same_bar fills.** They change P&L but not which trades happen, and the best same_bar cell is
  still below the PDF on both pairs. This gives no sign of look-ahead.
- **CSC/ZO near-miss, Johansen gate off only.** The PDF says the gate is on. The trade comes from
  the 2025-10-31 signal, in the 2025-09-10 window, which fails Johansen. With exit_z 0.5 it
  exits on `exit` after 9 observations (PDF 8.0d):

| timing | entry fill | exit fill | calendar days | P&L (USD) | run total return (3 trades + 1 open) |
|---|---|---|---|---|---|
| d1 | 2025-11-03 | 2025-11-14 | 11 | +125705.5 | -0.03511604899999998 |
| same_bar | 2025-10-31 | 2025-11-12 | 13 | +328951.27 | +0.008258957000000011 |

Those runs also contain the 2024-05-21 stop: -620389.66 under d1 and -547177.51 under same_bar.
The PDF shows +0.056 from 1 trade. This is a near-miss, not a reproduction.

## Time-synchronization test (T7)

[Full test, runs and caveats](time_sync_test.md). **NOT SUPPORTED** as the PDF-gap explanation,
including cross-exchange CT/ZO; the A04 mechanism is confirmed in the native engine.
Under native timing, 100% of evaluation decisions use stale leg B: CB/CSC 592/592,
CSC/ZO 602/602, CT/ZO 579/579. Stale leg-B fills give non-executable gains on all 4 unsync
trades: +57081.65, +17869.63, +74232.77, +29933.5 USD, respectively.
Unsync produces no PDF-like short winners: CB/CSC 1 trade, 42d; CSC/ZO 22d and 30d;
CT/ZO one 16d stop-loss. Not tested: the A08 roll-stitcher path (comparing today's price
with yesterday's contract at a roll) and the reversed leg order.

## T6: beta stability ([beta_stability.md](beta_stability.md), `scripts/beta_stability_diagnostic.py`)

All 24 V1 fits are reproduced exactly from the input prices.

- **CSC/ZO beta is unstable across windows.** It ranges from 0.737852955037686 to
  50.72227274982223, and sigma from 0.05009184718135399 to 4.157205445925169. The only traded
  CB/CSC fit (beta 0.6468126160454744) is stable: 0.6294028663224719–1.0455132700770782 for
  windows that end up to 10 bars earlier or later.
- **The trade-2 beta 18.316808354986 is a local outlier.** Windows that end up to 10 bars
  earlier or later give 2.1505524760572317–61.7996097458074 (median 3.2783797749465196). It is
  the largest of the 4 Johansen-passing CSC/ZO fits (next: 5.6042038363125775). It is not
  extreme against all 12 fits (robust z 1.4020242417465947), because two failing fits are even
  larger.
- **Linked to a roll and a jump.** The ZO front rolled ZON5→ZOU5 on 2025-06-27, 1 bar before
  the window end. On that day the adjusted series books the expiring ZON5's +0.05266128278951186
  log move (27 contracts); ZOU5 itself moved 0.031054012631901842. ZO then rose again on
  2025-06-30.
  - Beta goes 2.6725306273304317 (window ending 06-25) → 4.6548913036827795 (06-27) →
    18.316808354986 (06-30).
  - With roll-consistent returns it is 6.3912038817125145.
- **Effect on the trade.** 6 CSC against 224 ZO is effectively an outright ZO short. In T4
  same_qty, the ZOZ5 leg makes 234304.0 of the trade's 237280.0. The trade's profit is not spread
  mean reversion.
- **Side finding.** With roll-consistent returns, the 2025-09-10 CSC/ZO window, which holds the
  T5 near-miss, passes Johansen (trace 16.7387 vs cv_95 15.4943; V1 14.3704). This is a refit
  only, but it is one more reason we need the PDF's roll table.
