# CB/ZO — WRDS continuous-price exploratory backtest

Status: research package approved for addition to the data branch. CB/ZD in the request is interpreted as CB/ZO (butter/oats). Milk is excluded from calculations; the earlier combined export is retained only as source evidence for quotation units.

## Result table

These are continuous-price proxy results, not verified physical-contract returns or a reproduction of the published report. No parameters were optimized against these results.

| Scenario | Dates | Nominal risk | Total return | Calendar CAGR | Sharpe (252 observations/year) | Max drawdown | Closed trades | Win rate | Average hold |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Report-style Johansen gate ON | 2023-11-20–2025-04-25 | 5% | 0.00% | 0.00% | N/A (no trades) | 0.00% | 0 | N/A | N/A |
| Johansen gate OFF sensitivity | 2023-11-20–2025-04-25 | 5% | +2.18% | +1.52% | 0.44 | -4.83% | 2 | 100% | 42 calendar days |
| Published CB/ZO table (unverified reference) | Report span: 2023-11-20–2026-04-10 | 5% | +5.4% | +2.2% APY as labelled | 0.67 | -3.6% | 3 | 100% | 4.3 days |

The machine-readable summary uses zero for Sharpe on a flat curve; economically it is undefined. The gate-OFF variant retains 5% risk so the filter effect is isolated; it is NOT the current repository's exact default, which uses 3%. Published dates are the report-wide span, not independently verified pair-level dates. Different data, dates, rules and execution prevent direct attribution of differences to strategy quality. A two-trade 100% win rate is not evidence of reliable profitability.

## 1. Inputs and cleaning

`raw/wrds_continuous.csv` is the exact uploaded 11,699-row CSV. Code 1194 maps to CCBCS00 butter and 4733 to CZOCS00 oats from the user's WRDS lookup screenshots; the file's descriptive metadata fields are empty. Requested milk code 26645 is absent.

Repeated observations are checked for equality in OHLC, settlement, volume and open interest before deduplication. Contract month is taken ONLY from `_NAME_=Value_`; the other `_NAME_` rows describe field metadata, not contract months. Align on dates with positive, nonmissing settlement for both legs. Never fill missing prices. There are 832 common observations (2022-01-03–2025-04-25), 473 before the test and 359 during it. Oats has later dated rows but no later settlement prices. No exchange-calendar completeness claim: vendor holiday/stale-price records may remain; execution requires positive recorded volume in both legs. There are four nonpositive-volume dates in the aligned sample.

Observed underlying-month changes: 39 butter, 16 oats across the full aligned sample. These labels expose rolls but do not supply old/new contract prices at the same date or prove the series adjustment method.

Assume continuous butter is cents/lb and oats cents/bushel, consistent with prices and `E-02` in the earlier individual-contract export. Divide by 100 to obtain dollars/lb and dollars/bushel. Contract sizes are 20,000 lb and 5,000 bushels, matching the repository universe. Thus one raw quoted cent implies $200/butter contract or $50/oats contract. These continuous-series units remain an assumption pending vendor confirmation; do not use unit conversion twice.

## 2. Methodology, specified before execution

- Initial cash $10 million; start flat on 2023-11-20. Prior observations are training only and excluded from performance.
- Estimate Johansen on 200 aligned observations strictly BEFORE the signal day; det_order=0, k_ar_diff=1, 95% trace threshold. Re-estimate every 50 observations when flat, defer while holding, refresh after exit. Numerical failure blocks trading; no OLS fallback in this runner.
- Reuse repository `run_johansen_test`, `calculate_rolling_halflife_with_alpha`, and `dollar_neutral_qty`. Preserve the repository's absolute-beta convention. Log spread = ln(CB)-beta*ln(ZO); freeze beta, mean and sample standard deviation while in position.
- Enter after a return crossing through +2 or -2 toward the mean, while still beyond +0.5/-0.5. Require negative OU alpha and rolling 20-observation half-life <15. One spread position at a time.
- Exit toward 0.5, at abs(z)>4, or after 40 calendar days; stop cooldown until z crosses zero. Decisions at settlement execute no earlier than NEXT aligned observation's settlement. Failed zero-volume entries expire; exits wait for positive volume. Therefore actual holding can exceed 40 days (43 and 41 in this run).
- Integer beta-weighted quantities use nominal 5% stop-risk and the repository's $100 million leg-A notional ceiling. Nominal stop-risk is not a guaranteed loss cap. Quantities fixed at signal time; no slippage-driven re-sizing.
- Explicit costs per entry/exit leg: $2/contract plus 30 basis points of notional, charged in cash. The 30bp is a declared research assumption from the repository setting, not a measured spread. No financing, margin calls, market impact or participation cap.
- Daily proxy P&L = signed contracts * contract size * change in continuous dollar settlement. End-of-sample positions, if any, are liquidated at terminal mark with costs; none remained open at the endpoint in these runs.
- CAGR uses actual calendar elapsed time; Sharpe uses 252 observations/year and zero risk-free rate. Drawdown includes initial cash. Warm-up is excluded. Costs enter both account and trade-level P&L.

## 3. Why this is not an execution-ready backtest

BOTH sensitivity trades cross a month change. Continuous-price changes across rolls are NOT verified held-contract returns; unknown roll gaps/adjustments can distort P&L and signals. No extra roll spread/commission is charged. Correct physical P&L requires individual-contract data around rolls. Metadata definitions supplied by the user identify fields but do not fill the empty RollMethod/PositionFwd values. CalcMthCode describes traded calculation months, NOT price back-adjustment.

The first entry uses 18.34% of reported butter volume; the second uses 43.63% of reported oats volume. Filling these quantities at settlement is not established. The 30bp assumption does not solve capacity. Settlement is a valuation proxy, not a guaranteed execution price; per the supplied dictionary, it can be last-trade fallback and OHLC can equal settlement when no trading occurs.

The gate-ON run passes cointegration only in its final scheduled estimation window but finds no qualifying entry. This is inactivity, not a profitable or validated strategy. The gate-OFF run produces two net gains totalling $218,443.6875 after $53,343.8125 assumed costs; both are continuous-price proxy trades.

## 4. Repository relationship

Reference commit: f2ad8151c48e6dbc095f354be7b0ef8289401042.

Read `src/config/backtest_params_future.json`, `src/config/universe_future.json`, `src/stats/johansen_calc.py`, `src/engine/data/{math_utils,halflife}.py`, and `src/strategies/base/{lifecycle,estimation,signals,position,stop_loss}.py`.

This is a separate runner, not an unmodified Nautilus run. The existing lifecycle processes leg A using cached leg B without verifying matching dates, and the fee wiring attaches slippage as an instrument rate under a per-contract fee model. For this exploratory run, explicitly aligned daily prices, strictly prior training, delayed settlement execution and a reconciled cost ledger avoid depending on those behaviors. No repository source was changed. The published monthly drawdown control and financing are not implemented here.

## 5. Reproduction and files

From this directory, with the reference repository available:

```bash
python run_backtest.py --repo /path/to/commodities_statistical_arb
python validate.py --repo /path/to/commodities_statistical_arb
```

Use Python 3.12 and the versions recorded in `environment.txt`. Results overwrite only this research folder's generated outputs. `run_backtest.py` recreates processed inputs, summary, per-variant equity/trades/orders/model windows/signals and charts. `settings.json` records constants for review; it is not loaded as configuration by the runner.

`validate.py` independently checks all 16 fitted windows against SciPy's symmetric generalized eigensolver. Tiny complex casting warnings from statsmodels were investigated: eigenvalue imaginary parts <1e-10 and trace/eigenvalue checks pass. Other checks: no conflicting repeated prices, positive inputs, sufficient warm-up, account/trade accounting reconciliation, finite equity, flat terminal account, training and execution chronology, and future-price perturbations leaving earlier equity/positions unchanged. Tests validate calculations, not data provenance or achievable fills.

## 6. Repository location and sharing

Folder: `research/cb_zo_wrds/` on the `data` branch. It contains raw uploads, source manifest, aligned inputs, runner, validation script, settings, environment record, this result table and all generated results. This addition leaves main, application code and existing datasets unchanged. The user approved adding and pushing this package. WRDS/LSEG access does not itself establish redistribution rights: raw files should only be shared with appropriately authorized teammates under the institution's license, not assumed freely redistributable.
