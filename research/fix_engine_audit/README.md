# Fix branch: engine audit, rerun and paper run

Alexandre Amalric, IEOR 4511, project p010. Branch `fix/engine-audit`, prepared on 26 November 2026 for the meeting of 27 November. Base: the `data` branch as downloaded on 26 November.

This file replaces sections 1 and 2 of the roadmap note (`p010-roadmap-fix-branch-new-data-paper-trading.md`), which was written before the code was available.

Status of each statement in this file:

- **Measured here**: every figure in the tables, produced by the scripts of this folder on the team's Databento data.
- **Read in the code**: behaviour of Nour's engine, with file and function.
- **General knowledge, not verified**: contract sizes, the square-root impact rule, the reading of statistical tests.

## 1. The picture in six lines

1. **The one-day lag is in the backtest only.** The live strategy already waits for both legs' bars of the same date (`src/strategies/live/future/bars.py`, `on_external_bar`). The fix makes the backtest behave like the live code.
2. **With the lag removed, the two calendar pairs turn negative**: GC/GC2 from +150.5% (20 trades, all winners) to -14.0%, HO/HO2 from +29.4% to -11.0%. On the nine other pairs the lag moves the result by -5.7 to +7.0 points, in both directions.
3. **Only GC/GC2 is cointegrated most of the time**: 8 of 13 walk-forward windows pass the Johansen test at 95%. HO/HO2 passes 4, CL/HO 3, RS/ZW 4 (3 with a usable hedge ratio). The other seven pairs have 0 to 2 tradable windows.
4. **With every fix on, the eleven pairs make 21 trades in 2.4 years.** No return on this sample is evidence, in either direction.
5. **The dairy and oats pairs do not fit a $10,000,000 account.** The cap at 10% of daily volume binds on every entry; butter trades a median of 33 contracts a day, cheese 140, oats 345.
6. **CL/HO is the only pair still clearly positive (+8.0%, 3 trades), and it is half a crude oil position**: the estimated hedge ratio holds about $0.51 of heating oil per $1 of crude. It is the candidate for a longer history, not a result.

## 2. What changed in `src/`

Every fix is a switch that is **off by default**, so nothing changes for the existing configuration and the live setup until a parameter file turns it on. The stitcher is the exception: the corrected behaviour is the default.

| Fix | Switch (parameter file) | Files |
|---|---|---|
| 1. Timing: act once per date when both legs carry that date; fill at the next paired close | `sync_legs`, `fill_lag_bars` | `src/strategies/backtest/strategy.py` |
| 2. Stitcher: each contract segment starts at the previous roll date | `bound_segments` (default true) | `src/brokers/ib/continuous/stitcher_ratio.py` |
| 3 and 4. Costs on actual contracts: commission, ticks, a round trip when a held contract rolls | `market_dir`, `cost_ticks`, `charge_rolls` | `src/engine/backtest/market.py`, `costs.py`, `single_lag.py` |
| 5. Volume cap and market impact | `max_participation`, `adv_window`, `impact_y` | same, and `src/strategies/base/signals.py` |
| 6. Size on the real distance to the stop; cap on gross exposure | `size_on_entry_z`, `max_gross_leverage` | `src/strategies/base/signals.py`, `src/engine/data/math_utils.py` |
| 7. Hedge ratio: no absolute value; bounds; one for one on calendar spreads | `beta_policy`, `beta_min`, `beta_max`, `fixed_beta` | `src/strategies/base/estimation.py` |
| 8. Johansen gate | `johansen_filter` (already in the code) | parameter file only |

`src/config/backtest_params_future_fixed.json` has all of them on. Fixes 6 and 7 are in the mixins shared with the live strategy and are passed through by `src/runners/common/base.py`. Fixes 3 to 5 exist in the backtest only.

Not done in this branch: the contract multipliers of `universe_future.json` (fix 9: the reruns use the point values of `pairs.py`), the 6% monthly drawdown limit (fix 10), financing.

### How the actual contract enters the backtest

The engine still trades a ratio-adjusted series, which keeps returns exact. `<SYM>_market.csv` gives, for each date, the actual price, volume, tick and symbol of the contract held. Engine quantity times adjusted price over actual price is the number of actual contracts: commissions, ticks, impact and the volume cap use that number. When the held contract changes while a position is open, the strategy sells and buys back at the same close, so that the roll pays costs twice.

Position size (fix 6), with risk budget $r$, equity $E$, spread volatility $\sigma$, stop at $z_s$ and entry at $z_e$:

$$
N = \frac{rE}{\sigma\,(z_s - z_e)} \qquad \text{instead of} \qquad N = \frac{rE}{\sigma\,(z_s - 2)}
$$

Cost of one fill of $q$ actual contracts at price $P$, point value $m$, tick $\tau$, daily volatility $\sigma_d$, average daily volume $V$:

$$
C = \underbrace{2\,q}_{\text{commission}} + \underbrace{k\,\tau\,m\,q}_{\text{ticks}} + \underbrace{Y\,\sigma_d\,\sqrt{\frac{q}{V}}\;q\,P\,m}_{\text{impact}}
$$

For a calendar spread, $\sigma_d$ is the volatility of the spread between the two legs, because both legs trade as one spread order. Starting values, to agree with the team and not calibrated: $k = 1$ tick, $Y = 1$, cap at 10% of 20-day volume, gross exposure at most 4 times the account.

## 3. Data and protocol

- Data: the team's Databento dated contracts (`data/future/datasets/pdf14_databento_20261103`), and the team's ZS, ZW, GC and GC2 series. 11 of the 14 pairs of the April report are covered: TT/ZS, TT/TT2 and C/CC have no data.
- Continuous series: the team's roll function `construct_front`; second month for HO2 built here; canola converted to US dollars at the daily rate (`build_series.py`).
- Rules: 200-day estimation, 50-day trading window, entry 2, exit 0.5, stop 4, 40-day limit, 5% at risk, $10,000,000.
- Window: team protocol. 199 paired observations of warm-up, then 20 November 2023 to 10 April 2026.

## 4. Results, one fix at a time

Total return and number of trades in brackets. "Report" is the April report. Each column adds one fix to the previous one. Column 6b is a sensitivity, not a fix: column 6 with orders filled at the signal close.

| Pair | Report | 0 as delivered | 1 timing | 2 costs | 3 volume, impact | 4 sizing | 5 hedge ratio | 6 gate | 6b same close |
|---|---|---|---|---|---|---|---|---|---|
| GC/GC2 | +18.2% (3) | +150.5% (20) | -14.0% (14) | -16.4% (14) | -31.1% (14) | -5.4% (14) | -4.9% (7) | -4.8% (6) | +2.6% (6) |
| HO/HO2 | +28.8% (6) | +29.4% (16) | -11.0% (9) | -11.9% (9) | -19.4% (9) | -12.6% (9) | -22.8% (4) | -19.8% (2) | -12.0% (2) |
| CL/HO | +15.6% (2) | +3.7% (9) | +10.7% (7) | +10.3% (7) | +8.8% (7) | +8.4% (7) | +13.2% (6) | +8.0% (3) | +10.7% (3) |
| RS/ZW | +2.6% (1) | +2.2% (7) | +5.5% (8) | +5.0% (8) | +2.3% (8) | +2.2% (8) | +6.0% (5) | +4.0% (4) | +6.6% (4) |
| CT/ZO | +3.2% (4) | -7.5% (7) | -9.0% (8) | -9.6% (8) | -2.9% (8) | -2.9% (8) | -2.9% (8) | -1.9% (1) | -1.7% (1) |
| CSC/ZO | +5.6% (1) | -0.9% (4) | -3.5% (4) | -3.9% (4) | -1.4% (4) | -1.4% (4) | -1.6% (2) | -1.2% (1) | -1.2% (1) |
| DA/ZO | +3.5% (1) | +10.4% (7) | +7.4% (7) | +6.5% (7) | -1.5% (7) | -1.5% (7) | -1.8% (5) | +0.3% (2) | +0.4% (2) |
| ZO/ZR | +4.6% (3) | -3.7% (10) | +1.0% (10) | +0.1% (10) | -0.8% (10) | -0.8% (10) | -1.8% (6) | +0.4% (1) | -0.1% (1) |
| CB/CSC | +2.1% (1) | +6.9% (7) | +1.2% (8) | +0.3% (8) | -0.2% (8) | -0.2% (8) | -0.2% (3) | -0.2% (1) | -0.1% (1) |
| CB/ZO | +5.4% (3) | +3.2% (5) | +0.2% (5) | -0.1% (5) | +0.1% (5) | +0.1% (5) | -0.4% (1) | 0.0% (0) | 0.0% (0) |
| ZS/ZW | +12.6% (4) | +14.9% (6) | +12.6% (6) | +12.1% (6) | +10.8% (6) | +9.8% (6) | +8.1% (3) | 0.0% (0) | 0.0% (0) |

Reading notes:

- Column 0 is not the report: gate off, our data. It still lands close to the report on HO/HO2 (+29.4% against +28.8%).
- ZS/ZW keeps +8.1% until the gate, then makes no trade: none of its windows is tradable. Its profit comes from windows where the test fails.
- Column 4 changes little where the volume cap already binds. On GC/GC2 it is the cap on gross exposure that acts: each leg falls from about $100 million (10 times the account per leg) to about $20 million.

Costs in the final configuration (column 6):

- GC/GC2: 6 trades, -4.8%; costs $115,447 (commission $3,132, ticks $15,660, impact $96,655); largest share of daily volume 19%.
- HO/HO2: 2 trades, -19.8%; costs $161,635 (impact $146,382); largest share of daily volume 2%.
- CL/HO: 3 trades, +8.0%; costs $103,513 (impact $83,219); share of daily volume below 1%.
- RS/ZW: 4 trades, +4.0%; costs $192,167 (impact $151,404); largest share of daily volume 2%.
- CT/ZO, CSC/ZO, DA/ZO, ZO/ZR, CB/CSC: 1 or 2 trades each, between -1.9% and +0.4%; shares of daily volume from 7% to 18% even after the cap: the cap is applied when the entry is sized, and the fill, the exit and the rolls trade against the volume of their own day.
- CB/ZO, ZS/ZW: no trade.

## 5. The cointegration screen

Walk-forward, on the engine's own schedule: each 200-day estimation window is tested with the repository's `run_johansen_test` (constant in the relation, one lagged difference, trace statistic against the 95% value of 15.49). Nothing after a window is used. "Tradable" means the test passes and the hedge ratio is positive and inside [0.2, 5] (calendar spreads are traded one for one).

| Pair | Windows | Test passes | Tradable windows | Median trace | Median return correlation | Median half-life when passing |
|---|---|---|---|---|---|---|
| GC/GC2 | 13 | 8 | 8 | 19.5 | 0.99 | 1.4 days |
| HO/HO2 | 13 | 4 | 4 | 12.3 | 0.99 | 5.8 days |
| CL/HO | 13 | 3 | 3 | 12.3 | 0.84 | 5.9 days |
| RS/ZW | 12 | 4 | 3 | 11.6 | 0.26 | 6.1 days |
| CT/ZO | 12 | 2 | 2 | 12.0 | 0.04 | 5.7 days |
| CSC/ZO | 12 | 4 | 1 | 12.2 | 0.13 | 14.6 days |
| DA/ZO | 12 | 2 | 1 | 12.1 | 0.08 | 13.6 days |
| ZO/ZR | 12 | 2 | 1 | 10.5 | 0.03 | 11.1 days |
| CB/CSC | 12 | 1 | 1 | 9.7 | 0.17 | 25.5 days |
| CB/ZO | 12 | 0 | 0 | 11.5 | 0.01 | |
| ZS/ZW | 12 | 2 | 0 | 9.1 | 0.38 | 9.7 days |

Over the 135 tests, 32 pass. Chance alone at 5% would pass about 7 ($135 \times 5\% = 6.75$), so the passes of the pairs at the bottom of the table are what chance produces.

## 6. Checks

Done by `verify.py` and the tests, without the strategy code:

- **Environment**: the unchanged engine reproduces the 6 November figure for ZO/ZR (-3.6682%, 10 trades).
- **Timing**: as delivered, `price_b` equals leg B's close of the previous date on 100% of days, for all 11 pairs. With fix 1, it equals the close of the same date on 100% of days.
- **Fills**: with fix 1, 344 of 344 fills are at the close of their own leg on the fill date; 338 are one paired date after the signal, and the other 6 are the liquidations at the end of the sample.
- **Actual contracts**: for the 14 leg trades of CL/HO in the run of column 1, the profit recomputed from the dated contract bars is $1,072,765 against $1,073,519 in the engine (0.07% apart; largest gap on one trade $1,705).
- **Tests**: 7 pass (`python -m pytest research/fix_engine_audit/tests -q`). The stitcher test rebuilds the fault without the bound (front and second month hold one contract on most dates) and shows it gone with the bound.

## 7. Limits

- 2.4 years and 21 trades: the returns are not statistically meaningful. The fixes and the checks are the result; the returns are an illustration.
- Databento daily bars are electronic bars per UTC day, not settlements. For a calendar spread the last trades of the two months are not simultaneous, which adds noise to a very quiet spread: HO/HO2 and GC/GC2 should be rerun on settlement prices.
- GC and GC2 come without a contract mapping: no roll is charged and the actual price is taken equal to the adjusted price.
- The values of the ticks, the impact constant, the volume cap and the exposure cap are starting values.
- Canola is converted to US dollars day by day, which puts the exchange rate on the whole notional: an approximation.
- The stitcher fix is tested on synthetic contracts, not on an Interactive Brokers download.
- This is not Nour's Interactive Brokers data, and his April settings are not in the repository.

## 8. Paper run

The repository already ships what is needed to paper trade on Interactive Brokers: an IB Gateway container in paper mode, the live futures service and a Streamlit dashboard (`docker-compose.yml`). This branch adds a second service that runs the fixed rules next to the existing one.

```bash
cp .env.example .env        # TWS_USERID, TWS_PASSWORD of the paper user, TRADING_MODE=paper
docker compose -f docker-compose.yml -f docker-compose.paper-fix.yml up -d ib-gateway live-future-fix
docker logs -f statsarb-live-future-fix
```

- Pairs: `src/config/lags_future_paper_fix.json` (GC/GC2, HO/HO2, CL/HO: the three pairs with the most tradable windows). Calendar spreads are one for one (`fixed_beta`).
- Rules: `src/config/backtest_params_future_fixed.json`, through the new option `--params-file` of `src/cli/live_multi.py`.
- State and monitor files: `data/future/paper_fix/`, client id 3, so that it does not disturb the existing run.
- **Not tested**: no Interactive Brokers session was available where this was prepared. The first start is the test.
- The dashboard reads a fixed folder per universe (`src/monitor/config.py`): it will not show this second run without a small change.
- Interactive Brokers gives market data to a paper user only when a funded live user shares its subscriptions. The simplest path is therefore Nour's existing paper account and server.

The repository also contains a Hyperliquid service (`live-crypto`, `src/hyperliquid/live_node.py`) with a `testnet` setting. It trades the crypto pairs of `lags_crypto.json`, needs a wallet key, and Hyperliquid's terms exclude United States residents: not used here.

## 9. Rerun

Requirements: Python 3.12 or later, `nautilus_trader==1.231.0`, `statsmodels`, `pandas`, `numpy`, `pytest`. From the repository root, on a checkout that contains the `data` branch:

```bash
F=research/fix_engine_audit
python $F/build_series.py     . $F/series
python $F/run_ladder.py       . $F/series out            # 88 runs, about 90 seconds
python $F/johansen_screen.py  . $F/series out
python $F/verify.py           . out $F/series CL_HO
python -m pytest $F/tests -q
```

Files: `results/ladder_summary.csv` (every run), `results/screen_windows.csv` and `screen_summary.csv`, `results/verify_*.csv`, `results/runs/<pair>/<step>/` (time series, trades, fills, cost breakdown, volume caps, rolls, signals), `series/` (engine inputs and actual-contract files).

## 10. To verify

- The timing and same-contract observations on Nour's own price files and one of his run folders.
- Point values and tick sizes against the exchange rulebooks; the quote units of Nour's files.
- The cost model against the transaction cost chapter of the course book.
- Calendar pairs on settlement prices.
- CL/HO, RS/ZW and GC/GC2 on a longer history (FirstRate, through Prof. Robbins).
- The first start of the paper service against Interactive Brokers.
- Whether `data` still equals the ZIP of 26 November when the patches are applied.
