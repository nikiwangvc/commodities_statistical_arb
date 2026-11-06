# Runner smoke test: ZS/ZW vs prior native replication

- Command: `C:\Users\25408\miniconda3\envs\statarb\python.exe scripts/replicate_pairs.py --prices-dir data/tmp/zs_zw_inputs --config src/config/replication/zs_zw_smoke_20261103.json --out-dir data/tmp/zs_zw_smoke_out`
- Inputs: `git show origin/test:data/future/backtest/zs_zw_report_replication_20261103/inputs/{ZS,ZW}.csv`.
  Their sha256 values match the prior run's `staged_sha256`
  (`d9df370b…2c82`, `01d7b39e…f77d`).
- Engine: this run used nautilus_trader 1.231.0; the prior run used 1.225.

| metric | prior (origin/test summary.json) | this runner |
|---|---|---|
| total_return | 0.02358495000000005 | 0.02358495000000005 |
| sharpe | 0.25948084090967705 | 0.25969740325574475 |
| max_drawdown | -0.06614266081339593 | -0.06614266034817184 |
| completed / winning trades | 2 / 2 | 2 / 2 |
| win_rate | 1.0 | 1.0 |
| commissions_usd | 1840.0 | 1840.0 |
| max_daily_gross_leverage | 1.0738500202693542 (2025-07-31) | 1.0738500201522299 (2025-07-31) |
| final_equity | 10235849.5 | 10235849.5 |
| evaluation / warm-up observations | 599 / 199 | 599 / 199 |
| CAGR (repo definition) | not reported | 0.009872 |

The other checks agree with the prior run:

- **Fills.** The 16 native fill events match: same timestamps, quantities,
  prices, and 1 + rest lot split.
- **Model fits.** The 12 fits match on date, `johansen_ok` and beta
  (difference 0.0).
- **Daily equity.** All 599 daily equities agree to within $0.009.

The prior Sharpe is lower because it included a leading zero return
(599 returns, from `pct_change().fillna(0)`). Recomputing on the prior's own
equity curve with the repo definition gives 0.259697. That definition is
`src.analysis.metrics.compute_metrics`: drop the first NaN, std ddof=1,
sqrt(252). The remaining differences are below 1e-9, consistent with
float/precision changes between nautilus versions.
