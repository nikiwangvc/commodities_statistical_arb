# Does mean reversion improve a five-session forecast?

**Decision for the paper pilot.** Keep the current rules frozen and log both pairs in shadow mode. Butter/oats has the stronger five-observation forecasting result. Its historical position-sizing constraints still prevented trades. The one profitable milk/oats trade offers little support for promoting that pair when its broader forecast performed worse than assuming an unchanged spread.

## Experiment

The previous backtest asked whether an entry could earn money after simulated costs. This test isolates an earlier question. Given information through today's settlement, does the historical tendency of a spread to revert improve the forecast of its change over the next five aligned observations?

We used the identical WRDS raw export committed in f902183, with series 1194 (butter), 25310 (Class III milk) and 20783 (provisional oats). Repeated settlements agree within series/date, and only common positive settlements enter the analysis. The evaluation period runs from November 20, 2023 through April 2, 2026. Five observations is an illustrative trading-week horizon chosen for this experiment. There was no search over horizons, pairs, lookbacks or score cutoffs during the run.

At the start of evaluation and every 50 paired observations thereafter, we use the preceding 200 observations to fit a two-variable Johansen model on log prices with a constant and one lag of differences. Its signed hedge ratio defines the spread. On that same training window we regress tomorrow's spread on today's with an intercept, then iterate this AR(1) equation five steps from the current spread. The forecast and realized change are both divided by the training spread's standard deviation, with the hedge ratio held fixed through scoring. This prevents a refit during the target period from changing the definition of the outcome. The benchmark predicts zero change. The primary score is 1 minus model mean squared error divided by benchmark mean squared error. Positive skill means smaller forecast error. It does not measure portfolio return.

We issue a forecast every five observations so consecutive measured changes do not overlap. All-window scores assess the general model. The eligible subset applies the existing positive-beta, rank-one 95% gate. This subset imposes neither the entry crossover nor the half-life or sizing filters. Forecast-model refreshes follow a fixed clock independently of positions. Thus eligible forecasts and historical trades measure different events.

## Results

| Pair | All 118 scored forecasts | Eligible subset | 2023–24 skill | 2025 skill | 2026 through Apr 2 skill |
|---|---:|---:|---:|---:|---:|
| CB/ZO | +9.56% skill | +14.46% (28 forecasts) | +7.35% | +10.08% | +20.01% |
| DA/ZO | −35.89% skill | −8.41% (20 forecasts) | −27.29% | −35.26% | −59.99% |

Period columns include all complete intervals wholly within each period (55, 50 and 11 forecasts per pair). Two year-crossing intervals contribute only to pooled scores. All 20 eligible milk forecasts fell in 2025. The eligible subsets cluster in a small number of fitted regimes, so the number of independent market regimes is smaller than the number of forecasts. No statistical significance or live edge is claimed.

## Bias controls and residual risks

- Training ends before each model-refresh observation. Parameters, spread normalization and benchmark are determined without future outcomes. Scoring starts only after five later observations are available.
- For every one of 119 forecast origins per pair, we deleted all subsequent rows and rebuilt the forecast. All 238 prefix checks reproduced the forecast, hedge ratio, training endpoint and eligibility. The last origin per pair had insufficient subsequent history for scoring.
- The independent symmetric-eigenvalue implementation matched the signed beta and both Johansen trace statistics of all 25 saved primary backtest model windows when evaluated on their respective training dates.
- This is retrospective walk-forward evaluation using previously inspected data. It limits parameter selection and implementation leakage, but cannot remove selection bias inherited from choosing the pairs or hindsight in the vendor's continuous-series construction. Daily dates do not establish actual settlement release times or recover point-in-time revisions.
- The archived main trading simulation had zero butter/oats trades and one milk/oats trade earning about $1,006 on $10 million. This forecasting test does not simulate orders or apply the proposed $10,000 balance or $500 initial daily loss threshold. Neither forecast skill nor the prior trade establishes feasibility at that balance.

## Next prospective test

Register this forecast, its five-observation horizon, both pairs and the unchanged-spread benchmark before collecting new data. Timestamp the actual arrival of both legs and save each forecast before its outcome exists. Keep the original trading signals, integer sizing and rejected orders alongside the forecast ledger. Score each completed target once. Record data gaps and contract rolls, and review errors by regime before considering any parameter change. Dated-contract prices and execution quotes remain necessary for a paper P&L comparison.

## Reproduction

Run `python audit.py /path/to/commodities_statistical_arb` with Git, Python, NumPy, pandas and SciPy. The clone must contain commit f902183. The script reads the raw export and saved numerical references directly from that commit. Outputs are forecasts.csv (every scored prediction and outcome) and scores.csv (pooled and period errors for both subsets).

Related research: [Butter/oats backtest](../cb_zo_wrds/README.md) and [milk/oats backtest](../da_zo_wrds/README.md).
