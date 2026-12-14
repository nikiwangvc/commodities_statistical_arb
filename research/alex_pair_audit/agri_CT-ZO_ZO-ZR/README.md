# Agricultural pairs: CT/ZO and ZO/ZR

Working notes for the Friday 6 November 2026 meeting. Pairs: cotton against oats (CT/ZO) and oats against rough rice (ZO/ZR). The energy pairs (CL/HO and HO/HO2) are in the folder `energy_CL-HO_HO-HO2/`; the overview is in `../README.md`.

## What was run

- Data: the team's dated-contract dataset on the `data` branch, `data/future/datasets/pdf14_databento_20261103/` (Databento, one daily bar per contract month, 3 January 2023 to 10 April 2026). These are electronic bars for each UTC day, not official settlements. Quote units: cotton in US cents per pound, oats in US cents per bushel, rough rice in US dollars per hundredweight.
- Continuous series: built by `scripts/build_fronts.py` with the team's own roll function `construct_front` (`scripts/build_databento_commodity_csv.py` on the `data` branch): roll when the next contract traded more than the front on the previous day, within 60 days of expiry, or 5 days before expiry at the latest; forward ratio adjustment; only information available before each date. Two choices are mine: the October cotton contract is left out (0.1% of volume), and cotton contracts become eligible at their first observed definition, as the team's script does for ICE sugar.
- Engine: Nour's `run_single_lag` (`src/engine/backtest/single_lag.py`), unchanged, with NautilusTrader 1.231.0. Entry when |z| comes back inside 2, exit at 0.5, stop at 4, 200-day estimation, 50-day trading window, 40-day maximum hold, $2 per contract, 5% risk per trade, $10,000,000.
- Window: the team protocol. 199 paired observations of warm-up, then 20 November 2023 to 10 April 2026 (579 paired days for CT/ZO, 599 for ZO/ZR).
- Point values: the true US dollar value of one unit of the quoted price, that is 500 for cotton, 50 for oats and 2,000 for rice.
- Twelve runs: for each pair, three timing conventions, each with the Johansen gate off (configuration on `main`) and on (as the report states).
  - `as_delivered`: the engine as it is. Leg B is read and filled one bar late.
  - `legs_aligned`: the same engine, with leg B stamped one trading day earlier, so that both legs are read and filled at the same close.
  - `team_timing`: the team's entry point `research/gc_gc2_report_replication/single_lag.py`: signal on a completed pair of bars, orders filled at the next paired close.

## Limits

- This is not Nour's Interactive Brokers data. His figures cannot be matched trade by trade, and the pair settings he used are not in the repository: `src/config/lags_future.json` on `main` lists 12 pairs, of which only GC/GC2 is among the 14 pairs of the report.
- One to ten trades per run. No run can establish that a pair works or fails; the conclusions below rest on the structure of the pairs and of the code, not on the returns.
- Forward-ratio-adjusted prices are synthetic. Contract counts are computed on adjusted prices, and the profit and loss is not the exact profit and loss of the dated contracts.
- The oats series was checked against WRDS settlement prices for the same contract month (419 days, daily return correlation 0.959, median gap 0.21%, largest 2.6%) and the cotton series against Bloomberg settlements for the same contract (765 days, correlation 0.994). Rice has no independent check yet.
- 22 cotton dates are dropped because the selected contract has no on-exchange bar in the dataset on those dates.

## Results (total return, 20 November 2023 to 10 April 2026)

CT/ZO. Nour's report: +3.2%, 4 trades, 75% winners.

- Gate on: as delivered -6.6% (1 trade), legs aligned -6.6% (1), team timing -7.5% (1).
- Gate off: as delivered -7.5% (7 trades), legs aligned -8.5% (9), team timing -9.0% (8).

ZO/ZR. Nour's report: +4.6%, 3 trades, 67% winners.

- Gate on: as delivered +1.9% (2 trades), legs aligned +1.0% (2), team timing +6.2% (3).
- Gate off: as delivered -3.7% (10 trades), legs aligned -0.9% (7), team timing +1.0% (10).

Under the rules the report states (gate on, fill at the next close), ZO/ZR gives +6.2% on 3 trades, close to the report. CT/ZO does not reproduce: its single trade is a stop-out in February 2024.

## Findings

1. **The two legs are unrelated.** Over the window, daily log returns have a correlation of 0.02 for CT/ZO and 0.03 for ZO/ZR (`results/pair_correlation.csv`). The Johansen test passes at 95% in 2 of 12 estimation windows for each pair (`results/beta_by_window.csv`).
2. **The one-day lag on leg B is present, but it does not create profit here.** As delivered, `price_b` equals the previous close of leg B on 100% of days (766 and 787 days) and all 40 leg B fills are at the previous close (`results/lag_check.csv`). The returns hardly move when the timing is corrected. With unrelated legs a stale price is noise. On HO/HO2 and GC/GC2 the legs are nearly the same asset, so the stale price was a gain.
3. **The oats leg is too thin.** Over the window the front oats contract traded a median of 357 contracts a day, about $6 million. In the two team-timing runs with the gate off, the 18 oats orders run from 82 to 359 contracts (median 196). The median order is 50% of that day's volume in the contract; 9 of 18 are above 50% and 4 are above 100% (`results/entries_size_vs_volume.csv`). The engine fills them at the close with no slippage. This is at $10,000,000.
4. **The hedge ratio is not a hedge.** It runs from 0.37 to 7.3 on CT/ZO and from 0.08 to 3.9 on ZO/ZR, and it is negative in 1 and 4 of 12 windows; `estimation.py` then takes the absolute value. In the window ending 27 June 2024 the test passes for ZO/ZR with a ratio of 0.08. With the gate on, the engine then bought 191 and 193 oats against 6 rice: a hedge worth 8% of the oats position. Those two trades made 3.6 of the 6.2 points of that run, as oats rose 13% in about two weeks. A likely reading: the test passed because oats alone looked mean-reverting in that window (general knowledge on the Johansen test, not checked further here).
5. **Most trades do not end because the spread came back.** In the two team-timing runs with the gate off, 5 of 18 trades exit on the signal, 10 at the 40-day limit and 3 at the stop (`results/results_summary.csv`).
6. **Stop-outs exceed the 5% target.** All 12 stop-out records lose between 5.9% and 7.4% (`results/stop_loss_trades.csv`). Nour's own table shows a 9.2% drawdown on CT/ZO with a single losing trade.
7. **Only $2 per contract is charged.** No slippage appears in any fill. One minimum price move per contract would cost 0.06% to 0.67% of the account per run, and the documented 0.3% would cost 0.6% to 3.9% (`results/results_summary.csv`). In oats, an order of half a day's volume would cost far more than one price move.
8. **Report against code.** Section 4 of the report states that no trade is opened when the Johansen test fails, and that slippage and financing are included. On `main`, `johansen_filter` is false, the slippage is not charged in futures mode, and no financing code was found in `src/` by keyword search.
9. **By the report's own figures the two pairs are not distinguishable from zero.** Sharpe ratios of 0.24 and 0.39 over 2.43 years give t-statistics of about 0.37 and 0.61 (t = Sharpe ratio x square root of years, a general approximation).

## A question on units, to check on Nour's files

`src/config/universe_future.json` gives multipliers of 50,000 for cotton and 5,000 for oats. These are right for prices in dollars. In the team's data both are quoted in cents, where the right values are 500 and 50. If Nour's price files are in cents too, each contract is valued 100 times too high: rerun with his multipliers, the engine trades 2 cotton against 2 oats and books a loss of 8.4% of a $10,000,000 account on them, and fees fall from $1,404 to $16 (`engine_runs_nour_multipliers/`, `results/engine_summary_nour_multipliers.csv`). Check: open `CT.csv` and `ZO.csv`; if prices look like 85 and 325, the multipliers are 100 times too large. For ZO/ZR only the oats leg is concerned, since rice is quoted in dollars.

## Two checks a teammate can run in two minutes

- **Lag:** in `engine_runs/as_delivered_filter_off_ZO_ZR/timeseries.csv`, `price_b` on a date equals the close of the previous date in `engine_inputs/as_delivered_ZO_ZR/ZR.csv`.
- **Outright oats:** in `engine_runs/team_timing_filter_on_ZO_ZR/nt_fills.csv`, the first two entries are 191 and 193 oats against 6 rice.

## Files

- `results/results_summary.csv`: the 12 runs (return, Sharpe ratio, drawdown, trades, winners, exits by type, fees, cost of one price move, cost of the documented slippage).
- `results/lag_check.csv`: share of days and fills on which leg B is the previous close.
- `results/entries_size_vs_volume.csv`: every entry, with contracts per leg, notional, gross exposure, and the volume of the front contract and of all contracts on the fill date.
- `results/beta_by_window.csv`: hedge ratio, Johansen test and return correlation at each re-estimation.
- `results/pair_correlation.csv`, `results/stop_loss_trades.csv`, `results/price_crosscheck.csv`, `results/engine_summary.csv`.
- `prices/`: `CT.csv`, `ZO.csv`, `ZR.csv` (continuous series), `*_front_mapping.csv` (contract, raw and adjusted price, volume for each date), `*_roll_events.csv`, `*_excluded_dates.csv`, `*_total_volume.csv`, `front_summary.json`.
- `engine_inputs/`: the staged price files each run read.
- `engine_runs/`: engine output per run (`timeseries.csv`, `trades.csv`, `nt_fills.csv`, `metrics.csv`, `signals.json`, chart; the team-timing runs also hold `estimation_audit.csv` and the timing files). Folder names read `<timing>_filter_<on|off>_<pair>`.
- `scripts/`, in order: `build_fronts.py`, `run_pairs.py`, `analyze.py`, `crosscheck_prices.py`, `make_deck_charts_oats.py`. The first two take the root of the `data` branch as their first argument.

## Corrections to propose

- Require co-movement before a pair is tested for cointegration, and account for the number of pairs screened: with 40 symbols in `universe_future.json` there are 780 possible pairs, and a 5% test passes about 39 of them by chance (inference, the screen itself was not rerun).
- Cap every order at a share of the day's volume in the contract traded.
- Bound the hedge ratio, and do not take the absolute value of a negative estimate.
- Store the dollar value of one price unit per contract, and test it on one known trade.

## To verify

- Quote units of cotton and oats in Nour's price files.
- Whether Nour's 3 ZO/ZR trades fall in July to November 2024, as the 3 trades of the gate-on run do.
- The 22 missing cotton dates in the dataset.
- The rice series against an independent settlement source.
- Whether the report was produced with the Johansen gate on.
