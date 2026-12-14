# Pair audit: CL/HO, HO/HO2, CT/ZO and ZO/ZR

Alexandre Amalric, IEOR 4511, project p010. Prepared for the meeting of Friday 6 November 2026. This folder is the whole content of the branch `alex`: nothing under `src/` is changed.

## Contents

- `presentations/`: three PDF decks.
  - `p010_simple_results_for_meeting.pdf` (13 pages): the one to present. Three observations, one idea per page, a small made-up example before each real case, and two checks to run on Nour's own files. It is meant to be read after the long deck.
  - `p010_long_context_method_results.pdf` (20 pages): the context a newcomer needs (the idea, three kinds of spread, the rulebook, how the system is built), then how the runs were made and what came out.
  - `p010_detailed_findings_with_code.pdf` (8 pages): the reference behind the simple deck. Results on the four pairs, the code lines behind each observation, the smaller points (costs, position size, hedge ratio) and the data plan.
  - `source/`: the scripts that build the decks (`build_simple.py`, `build_long.py`, `build_detailed.py`, `deck_lib.py`, `make_pdf_charts.py`), the images, and an HTML copy of each deck.
- `energy_CL-HO_HO-HO2/`: crude oil against heating oil, and heating oil front month against second month. Bloomberg data from `doc/columbia/full_new_data.csv` (branch `main`). See its `README.md`.
- `agri_CT-ZO_ZO-ZR/`: cotton against oats, and oats against rough rice. The team's Databento contracts (branch `data`). See its `README.md`.
- `deck_charts/`: the four wide charts of the first version of the slides.

Both parts call the engine in `src/engine/backtest/single_lag.py` without changing it.

## The picture in five lines

1. **Energy pairs (CL/HO, HO/HO2):** in our runs the backtest profit comes from two effects. Leg B is priced one day late, and the stitched "front" and "second" series hold the same contract on about 93% of days. HO/HO2 goes from +60.9% to +2.7% once the legs are on the same day, and to -3.7% with a true roll; CL/HO from +21.4% to -16.8% and -10.7% (June 2020 to February 2026).
2. **Agricultural pairs (CT/ZO, ZO/ZR):** the same lag is present on 100% of days, but it does not create profit, because the legs are unrelated (return correlation 0.02 and 0.03). CT/ZO loses 6.6% to 9.0% in six runs. ZO/ZR runs from -3.7% to +6.2%.
3. **Points specific to the agricultural pairs:** orders of about half a day's volume in the oats contract, a hedge ratio from 0.08 to 3.9 on ZO/ZR (191 and 193 oats against 6 rice in two of the three trades of the gate-on run), and 10 of 18 trades closed by the 40-day limit.
4. **On all four pairs:** only $2 per contract is charged, stop-outs lose more than the 5% target once the timing is corrected (20 of 20), and the hedge ratio is unstable.
5. **Report against code:** the report states a Johansen gate, slippage and financing; on `main` the gate is off, slippage is not charged in futures mode, and the pair list holds only one of the report's 14 pairs.

## Is the `main` branch the ZIP that Nour sent?

Yes, as far as can be checked without the ZIP at hand. `README.md` on `main` is identical, line for line (746 lines), to the README of the package. The configuration (`lags_future.json` with 12 pairs, `backtest_params_future.json`), the documents in `doc/` and the folder `doc/columbia/` match the notes taken on the package on 26 October. Two things are not on GitHub because `.gitignore` excludes them: the `.env` file and the folder `data/`. The second matters: Nour's price files (`data/future/prices/`) and his backtest runs are therefore not in the repository, and the checks listed below need them.

## From the first read of the package (26 October) to evidence

Suspected then, measured now:

- Fills at the bar that gives the signal: confirmed, and leg B is one bar earlier still, on 100% of days.
- Whether the 0.3% slippage is applied: it is not; every fill pays $2 per contract.
- Johansen gate off in the configuration and on in the report: confirmed; it changes the trade count from 7 to 10 down to 1 to 3 on CT/ZO and ZO/ZR.
- Too few trades to estimate a Sharpe ratio: 1 to 10 trades per run; t-statistics of about 0.4 and 0.6 from the report's own Sharpe ratios on CT/ZO and ZO/ZR.

Found to be worse than suspected:

- The two legs of a calendar pair are adjusted separately. The first read expected an offset that jumps at each roll. With six months of bars per contract, the two legs are in fact the same contract on about 93% of days.
- Pairs with no economic tie, expected from screening 780 pairs: on CT/ZO and ZO/ZR the return correlation is 0.02 and 0.03, and the Johansen test passes in 2 of 12 windows.
- Risk per trade: the 5% is exceeded at every stop-out, by design of the size rule.

Still open (not covered by this work):

- Rolls triggered by a one-day volume spike, and double rolls within days.
- Roll costs: paid live, absent from the backtest.
- Pairs selected on the same years that validate them.
- Half-lives in `lags_future.json` above the 15-day filter.
- The live monitor: strategies without a bar since September, account value not explained.

## What the team's branches already show

These are the team's results, read from the repository, not mine.

- `test` branch, GC/GC2 (`data/future/backtest/gc_gc2_timing_ab_20261102/comparison.csv`): +56.7% with the original engine (19 trades, all winners), -13.8% once the timing is corrected (13 trades, 23% winners). In `native_gc_gc2_20261102/audit.json`, leg B is stale on 995 of 995 rows, and the slippage charged is zero.
- `test` branch, report protocol: GC/GC2 -3.2% on 6 trades with gross exposure up to 22.6 times the account (`gc_gc2_report_replication_20261102/`), against +18.2% in the report; ZS/ZW +2.4% on 2 trades (`zs_zw_report_replication_20261103/`), against +12.6% on 4 trades.
- `data` branch: dated contracts for ten products (`data/future/datasets/pdf14_databento_20261103/`), a first CB/ZO study on WRDS data (`research/cb_zo_wrds/`), and a warning that a multiplier of 5,000 does not match cents-quoted grains.

So the lag, the missing slippage and the leverage were found independently on GC/GC2 by the team and on CL/HO and HO/HO2 here. What this work adds: the size of the same-contract problem in the stitcher (93% of days, 27 of 28 HO/HO2 trades), the evidence that the lag only pays on near-identical legs, and the points specific to oats.

## Next week

1. **Three checks on Nour's own files** (they need `data/future/prices/` and one run folder):
   - lag: in a run, compare `price_b` in `timeseries.csv` with leg B's price file;
   - same contract: divide `HO.csv` by `HO2.csv`, or `GC.csv` by `GC2.csv`; a ratio that is flat for weeks and then steps means one contract in both files;
   - units: if `CT.csv` and `ZO.csv` are in cents, the multipliers 50,000 and 5,000 are 100 times too large.
2. **Independent data for the 15 legs of the 14 pairs** (CL, HO, GC, ZS, ZW, ZO, ZR, CT, CB, CSC, DA, RS, CC, C, TT):
   - FirstRate "Futures, most active" (through Prof. Robbins): all legs except TT, so 12 of 14 pairs; one file per contract since 2008; bars from one minute to one day. DA is listed as DC. Requested on 26 October for CSC, CT, GC, ZR, ZW, ZS, RS, CL and HO: to follow up, adding ZO, CB, DC, C and CC.
   - Bloomberg export already in the repository: CL, HO, CT, CB, CSC, CC, and DA until July 2022.
   - The team's Databento contracts (`data` branch): all legs except C and TT, from 2023.
   - Bloomberg terminal at Columbia: settlement prices and open interest as a second source, and a search for TT. WRDS (Wharton Research Data Services): settlement series, already used by the team for CB/ZO; next for rice.
3. **Corrections to test, one at a time:** act only on bars with the same date; one stitched segment per contract, from roll to roll; costs in ticks, plus roll costs; size on the real distance to the stop, with a cap on exposure; a bounded hedge ratio, without the absolute value; a cap on orders as a share of daily volume; the gate on, and co-movement required before a pair is tested.

## Source of each figure in the decks

Page numbers below are those of the detailed deck. The simple deck prints its own source line at the bottom of every page.

- Page 2, account value: `equity` in `energy_CL-HO_HO-HO2/engine_runs/as_delivered/repo_full_<pair>/timeseries.csv`, `legs_aligned/repo_full_<pair>/` and `legs_aligned/ok_full_<pair>/`. Runs by `run_engine.py` and `run_engine_fixlag.py`.
- Page 3, gap between HO and HO2: `energy_CL-HO_HO-HO2/prices/HO_repo_stitcher.csv`, `HO2_repo_stitcher.csv`, `HO_true_roll.csv`, `HO2_true_roll.csv`, built by `build_contracts.py` and `stitch_test.py`. Shares: `results/same_contract_share.csv`.
- Page 4, six runs per pair: `agri_CT-ZO_ZO-ZR/results/results_summary.csv` and `pair_correlation.csv`, from `analyze.py` on the 12 runs of `run_pairs.py`. Grey bars: `doc/Portfolio Strategy Performance Report.pdf`, section 3.
- Page 5, oats order against volume: `agri_CT-ZO_ZO-ZR/results/entries_size_vs_volume.csv` (`nt_fills.csv` of the two team-timing runs with the gate off, and `prices/ZO_front_mapping.csv`).
- Code excerpts: read from `src/` on `main` when the decks are built, with the files' own line numbers.
- Long deck, page 6: `zscore` in `energy_CL-HO_HO-HO2/engine_runs/legs_aligned/ok_full_CL_HO/timeseries.csv`.

Charts: `presentations/source/make_pdf_charts.py` and `agri_CT-ZO_ZO-ZR/scripts/make_deck_charts_oats.py`.

## How to rerun

Requirements: Python 3.12, `nautilus_trader==1.231.0`, `statsmodels`, `pandas`, `matplotlib`; for the decks, `playwright` with Chromium.

Agricultural pairs, from the repository root on a branch that contains the `data` branch:

```bash
A=research/alex_pair_audit/agri_CT-ZO_ZO-ZR/scripts
python $A/build_fronts.py . out/fronts
python $A/run_pairs.py    . out/fronts out
python $A/analyze.py      . out/fronts out
```

Energy pairs: the scripts are listed in running order in `energy_CL-HO_HO-HO2/README.md`.

Decks, from `presentations/source/`:

```bash
python make_pdf_charts.py ../.. img
python build_simple.py   <repository root> - ../p010_simple_results_for_meeting.pdf
python build_long.py     <repository root> - ../p010_long_context_method_results.pdf
python build_detailed.py <repository root> - ../p010_detailed_findings_with_code.pdf
```

The second argument is the path of a `node_modules` folder holding the `@fontsource` packages for Inter, Space Grotesk and JetBrains Mono; with `-`, system fonts are used.

## Status of each statement

- From Nour's materials: the rules, the report figures, the code behaviour read in `src/`.
- From the team's branches: the GC/GC2 and ZS/ZW results, the dataset, the roll function.
- Measured here: every run, count and percentage in the two README files of the subfolders.
- General knowledge, not verified here: the economic ties between commodities, the t-statistic approximation, the reading of the Johansen test on a single mean-reverting series, the number of false positives expected from screening 780 pairs.

## To verify

- The three checks on Nour's files, above.
- Which configuration and pair list produced the April report.
- The identity of TT (cotton on NYMEX, from `lags_future.json`) and its Bloomberg ticker.
- The quote units of cotton and oats in Nour's price files.
- The rice series against a second source, and the 22 cotton dates missing in the dataset.
