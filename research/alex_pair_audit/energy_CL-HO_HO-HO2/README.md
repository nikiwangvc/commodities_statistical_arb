# Energy pairs: CL/HO and HO/HO2

Working notes for the Friday 6 November 2026 meeting. Pairs: crude oil against heating oil (CL/HO) and the heating oil calendar spread (HO/HO2). The agricultural pairs (CT/ZO and ZO/ZR) are in the folder `agri_CT-ZO_ZO-ZR/`; the overview is in `../README.md`.

## What was run

- Code: the `main` branch of `nikiwangvc/commodities_statistical_arb`, unchanged. The stitcher (`src/brokers/ib/continuous/stitcher_ratio.py`) and the backtest engine (`src/engine/backtest/single_lag.py`) were called as they are, with NautilusTrader 1.231.0.
- Data: `doc/columbia/full_new_data.csv` from the same repository (Bloomberg generic contracts 1 to 12, daily, 1 January 2020 to 13 February 2026). Individual contracts were rebuilt from the generics with the exchange expiry rules.
- Rules: entry when |z| comes back inside 2, exit at 0.5, stop at 4, 200-day estimation, 50-day trading window, 40-day maximum hold, $2 per contract, 5% risk per trade, $10,000,000.
- Two windows: "nour" starts 20 November 2023 (as in the Portfolio Strategy Performance Report), "full" starts 1 June 2020.

## Limits

- This is not Nour's Interactive Brokers data, and it stops on 13 February 2026 (his report runs to 10 April 2026). His figures cannot be matched trade by trade.
- His two CL/HO trades (one day each, +15.6% in total) were not reproduced.
- The stitching results use six months of bars per contract, as the downloader requests by default. They should be confirmed on Nour's own price files.
- In the data file, crude oil series 1 to 11 have no dates and series 12 is out of order. Dates were restored by row position and checked on known prices (-37.63 on 20 April 2020, 123.70 on 8 March 2022) and on 58 exchange holidays.
- Nour's window gives 4 to 10 trades per run, too few to conclude anything from that window alone.

## Findings

1. **Leg B is priced one day late.** In every run as delivered, the engine's `price_b` equals the previous day's close of leg B on 100% of days, and leg B is filled at the previous day's close on 100% of fills. Leg A uses the same day. Cause: `on_bar` in `src/strategies/base/lifecycle.py` fires on leg A's bar and reads leg B from the cache before leg B's bar of that date has arrived.
2. **In the stitched data, "front" and "second" are the same contract on about 93% of days** (heating oil 92.7%, crude oil 92.2%). `stitch_ratio` keeps every bar of a contract before its roll date, then `drop_duplicates("date")` keeps the later contract, so both series end up holding the furthest contract that has data on a given date. Consequences:
   - A calendar pair is a contract traded against itself. As delivered, 27 of 28 HO/HO2 trades in the full window and 8 of 10 in Nour's window were one contract on both legs from entry to exit.
   - Example: from 4 to 8 October 2024, "HO" and "HO2" held the same contract, with a constant price ratio. The run still booked +8.45%, because it sold 205 HO2 at 2.1389 (the close of 7 October) when that contract closed at 2.0577, worth about $699,000 or 7% of the account.
   - The series is not the front month either: it is the 6th contract out on 83% of days for heating oil and 80% for crude oil.
3. **The 0.3% slippage is never charged.** In futures mode the fee model is `PerContractFeeModel`, which ignores the instrument's taker fee where the slippage is stored. Fills show exactly $2 per contract and zero slippage. One tick per leg would cost 0.1% to 0.9% of the account over the period.
4. **Losses at the stop exceed the 5% target.** Position size assumes entry at z = 2, but entry happens between 0.5 and 2, so the loss at the stop is 5% x (4 - z at entry) / 2. In the aligned runs, 12 of 12 stop-outs lost more than 5% (average 6.6%, worst 10.6%).
5. **Leverage is uncapped below $100,000,000 per leg.** Once the legs are aligned, the HO/HO2 spread is so quiet that the size rule reaches 20 to 22 times the account in gross notional.
6. **The hedge ratio is unstable.** Over 25 re-estimations, beta for CL/HO runs from 0.008 to 20.8 and for HO/HO2 from 0.09 to 15.5. The Johansen test passes at 95% in only 7 and 6 windows of 25, but `johansen_filter` is false, so the strategy trades anyway. A negative beta is turned positive with `abs()` (6 and 3 windows).
7. **No monthly drawdown limit exists in the code on `main`**, although the report states a 6% limit.
8. **Every contract is booked in US dollars.** `create_futures_instrument` in `src/engine/data/loader.py` sets `currency = USD`. Contracts quoted in another currency, such as London cocoa (pounds) and canola (Canadian dollars), are therefore valued as if they were dollar contracts, and their log spreads carry the exchange rate. This concerns C/CC and RS/ZW, not the two pairs run here.

## Results (total return, repository engine)

Full window, 1 June 2020 to 13 February 2026:

- HO/HO2, engine as delivered: +60.9% (28 trades). Both legs on the same day: +2.7% (12 trades). Same day and true front/second roll: -3.7% (13 trades).
- CL/HO, engine as delivered: +21.4% (27 trades). Both legs on the same day: -16.8% (14 trades). Same day and true roll: -10.7% (14 trades).

Nour's window, 20 November 2023 to 13 February 2026:

- HO/HO2, engine as delivered: +42.6% (10 trades, 90% winners). Same day: +6.7% (6 trades). Same day and true roll: +3.3% (6 trades). Nour's report: +28.8% (6 trades, 100% winners).
- CL/HO, engine as delivered: -4.7% (7 trades). Same day: +3.1% (5 trades). Same day and true roll: +7.4% (4 trades). Nour's report: +15.6% (2 trades).

## Two checks a teammate can run in two minutes

- **Finding 1:** in any run folder, compare `price_b` in `timeseries.csv` with the leg B price file. If `price_b` on a date equals leg B's close of the previous trading day, the lag is there.
- **Finding 2:** in Nour's price files, divide `HO.csv` by `HO2.csv` (or `GC.csv` by `GC2.csv`) day by day. If the ratio is constant for weeks and then steps, both files hold the same contract.

## Files

- `charts/chart2_equity_as_delivered_vs_aligned.png`: account value, as delivered against aligned legs, full window (finding 1).
- `charts/chart3_spread_same_contract_HO.png`: the HO/HO2 gap in the stitched data against the gap with a true roll (finding 2).
- `charts/chart1_front_series_contract.png`: which contract the "front-month" series holds.
- `results/final_summary.csv`: all 16 runs (return, Sharpe ratio, drawdown, trades, leverage, fees, cost of the documented slippage). `mode` is `as_is` or `legs_aligned`, `stitch` is `repo` (repository stitcher) or `ok` (true roll), `window` is `nour` or `full`.
- `results/same_contract_share.csv`: share of days on which both legs hold one contract, and the number of HO/HO2 trades concerned.
- `results/stop_loss_trades.csv`: every stop-out and its loss.
- `results/beta_by_window.csv`: hedge ratio and Johansen test at each re-estimation.
- `results/trades_all_runs.csv`, `results/attribution_summary.csv`: trade list and supporting detail for the runs as delivered.
- `engine_runs/as_delivered/` and `engine_runs/legs_aligned/`: engine output per run (`timeseries.csv`, `trades.csv`, `nt_fills.csv`, `metrics.csv`, chart). Folder names read `<stitch>_<window>_<pair>`.
- `prices/`: the continuous series, with the source contract and its position on the curve for each date.
- `scripts/`: everything needed to rerun, in order: `build_contracts.py`, `validate_rolls.py`, `stitch_test.py`, `splice_jumps.py`, `run_engine.py`, `run_engine_fixlag.py`, `attribution.py`, `summary_tables.py`, `beta_stability.py`, `same_contract_check.py`, `make_charts.py`, `make_deck_charts.py`.

## Corrections to propose

- Act on a date only when both legs' bars carry that date.
- In the stitcher, start each segment at the previous roll date.
- Charge a cost per contract in ticks, or apply the documented slippage.
- Size on the real distance to the stop, and cap gross leverage.
- Set beta to 1 for calendar spreads and one contract against one for CL/HO.
- Enforce the Johansen filter, or drop the claim.
- Book each contract in its own currency and convert before forming the spread.
