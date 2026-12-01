# CB/ZO: updated WRDS continuous-price research

Updated November 6, 2026. Primary scenario: **gate_on_2pct**. Retrospective, unoptimized walk-forward research; **not verified physical-contract returns or live-trading capacity**. No application code is modified. The pair packages are independent and use identical runner code with separate loaded settings.

## Results

Evaluation: November 20, 2023–April 2, 2026; 594 paired observations, $10 million initial cash. Requested endpoint April 10 is unavailable. April 3 is a zero-volume record in both legs and is excluded as the terminal date. Warmup: 473 paired observations starting January 3, 2022, excluded from all performance metrics.

| Variant | Total return | CAGR | Sharpe | Max drawdown | Closed trades | Win rate | Open at end | Costs |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| gate_on_uncapped | 0.6913% | 0.2917% | 0.146 | -3.5775% | 1 | 100% | True | $74,054.19 |
| gate_on_1pct | 0.0000% | 0.0000% | N/A | 0.0000% | 0 | N/A | False | $0.00 |
| gate_on_2pct | 0.0000% | 0.0000% | N/A | 0.0000% | 0 | N/A | False | $0.00 |
| gate_on_5pct | 0.0740% | 0.0313% | 0.295 | -0.1381% | 1 | 100% | False | $2,423.42 |
| gate_off_2pct_diagnostic | 0.1282% | 0.0542% | 0.325 | -0.3734% | 1 | 100% | False | $2,229.55 |

The 2% primary scenario makes no trades. Four of twelve model fits pass the rank-one gate, but qualifying signals fail integer/hedge sizing after applying the liquidity limit. Zero return is inactivity, not evidence of a safe profitable strategy. The uncapped scenario has one closed winner AND an open position with -$195,704.47 net P&L at the endpoint; its 100% closed-trade win rate is therefore misleading in isolation.

The 1% primary-style sensitivity also makes no trades in either pair. Exit liquidity is not capped, so even the capped results are not a complete capacity simulation.

Published April report reference: +5.4%, Sharpe 0.67, drawdown -3.6%, 3 trades, report-wide November 20, 2023–April 10, 2026. Different inputs, dates, rank gate, timing, sizing and costs prevent direct replication claims. Compare account return including open marks, not just closed-trade wins. A nominal 5% risk budget is an upper sizing input; liquidity constraints typically reduce actual exposure far below it. Compare GC/GC2 and ZS/ZW only after applying the same dates, execution and costs; their prior saved results do not establish a controlled ranking.

## Data and identity evidence

`raw/wrds_continuous.csv` is the exact new uploaded `continuous data.csv` (19,117 rows), retained unchanged, including the unused third product. SHA256 is recorded in manifest.json. Repeated daily OHLC, settlement, volume and OI are checked for conflicts before deduplication. Only `_NAME_=Value_` supplies actual CMONTH observations; other rows contain metadata. Missing settlement dates are excluded, never filled. Internal zero/missing-volume dates remain marking observations, never eligible for execution. No verified exchange-calendar reconstruction is claimed.

Butter code1194 = CCBCS00 from the user's earlier WRDS lookup. Milk code25310 = CME-MILK CLASS III COMP. TRc1 from the user's screenshot. Oats code20783 is **provisional**: all 833 overlapping settlements and volumes match prior confirmed oats code4733 exactly; two overlapping OI observations differ by at most 10. New oats descriptive lookup and vendor roll method remain unconfirmed. All descriptive metadata in this export are empty. Input code/units are explicit in settings.json, never silently inferred from price level.

Unit assumptions: butter cents/lb, oats cents/bushel, both converted by 0.01, with contract sizes 20,000 lb and 5,000 bushels. Milk is assumed USD/cwt with 2,000 cwt per contract (200,000 lb), consistent with the repository DA multiplier. These continuous-series units require vendor confirmation before execution. Milk CMONTH is missing throughout; butter/oats CMONTH is available. Missing milk roll labels must not be interpreted as no milk rolls. `trades.csv` roll counts count only observed month changes on either leg, a lower bound for milk/oats.

## Updated statistical workflow

1. Align positive settlement prices by date. Use 200 observations strictly before each fit date, logs for both estimation and trading, Johansen det_order=0, k_ar_diff=1. Fit every 50 paired observations while flat; defer while holding and refit after exit. Failures block entry with an error record. Decisions use no future observations.
2. Preserve the signed eigenvector hedge ratio beta = -vB/vA. A negative beta is rejected for this opposite-leg strategy instead of converted to an unrelated positive relationship. Gate ON requires rejecting rank zero at 95% AND not rejecting rank <=1: a rank-one model. ADF level/difference p-values are saved as diagnostics, not additional trading gates or proof of integration. This is stricter than the old rank>=1 gate. Statistical tests across many windows are not independent discoveries.
3. Spread = log(A)-beta*log(B). Freeze beta/mean/sample sigma during a trade. Compute previous AND current Z-score using the same fitted model, including on refresh days, preventing artificial crossings caused only by changing models. Enter on a return through +/-2 while outside +/-0.5. Require a negative OLS delta-spread coefficient and approximate half-life <15 observations on the latest 20 observations, including the completed signal day. Exit toward +/-0.5, at abs(z)>4, or after 40 calendar days. Stop cooldown until z crosses zero. The discrete OU approximation is -ln(2)/alpha, not a fitted continuous-time guarantee.
4. Signal on the completed settlement observation; fill no earlier than the next aligned observation with positive volume on both legs. Entry expires if next-observation volume/capacity fails. Exit waits for positive volume. Recorded exit signals precede fills. Internal price timestamps are daily: simultaneous publication and true settlement execution are NOT established.
5. Size using nominal 5% NAV risk divided by current Z-to-adverse-stop distance times frozen spread sigma; beta-weighted dollar exposure, integer contracts. Retain $100m leg-A ceiling. Reject rounding that changes the target hedge ratio by over 10%. Capped variants scale both legs together using 1%, 2% or 5% of trailing 20-observation volume (known through signal day) and 2x gross NAV maximum at signal prices. Round down. Entry also requires quantities <= participation fraction of realized execution-day volume. The latter is an ex-post fill-capacity proxy, not advance knowledge used in signal sizing. It assumes an all-or-none paired fill; it is not a realistic intraday partial-fill simulation. Exit participation is audited but NOT capped, so exit liquidity remains a limitation. Gross exposure can drift after execution.
6. Charge $2 per contract per side plus 30bp of notional per leg per side explicitly in cash. Costs are assumptions, not calibrated spreads/impact. Mark signed contracts * multiplier * daily continuous-price changes. No same-day terminal forced liquidation: open positions are marked, open trade P&L and pending orders are disclosed. No terminal exit cost is booked for an unexecuted exit. CAGR uses calendar elapsed time; Sharpe uses 252 paired observations/year, rf=0; initial cash is included in drawdown and first return. Win rate uses closed trades only.

## Controlled scenarios and interpretation

All variants use the corrected statistical/timing workflow. Gate-on 1/2/5% runs change only participation. `gate_on_uncapped` omits participation and the 2x gross ceiling, but keeps risk sizing, integer-hedge tolerance, costs and timing; it is an execution-friction diagnostic, not the primary result. `gate_off_2pct_diagnostic` removes only the rank gate relative to the primary case, still requires positive beta and the half-life filter. Changed fills change later position-dependent refit schedules, so fitted-window counts can differ. None of these variants was selected for the best return.

This update combines several corrections relative to the original CB/ZO package; it is NOT a one-change-at-a-time attribution of the original results. The original remains archived for review. Existing data and results had already been inspected when this protocol was designed: call this retrospective walk-forward evaluation, not an untouched holdout. A future locked period is required for prospective validation. No parameter optimization, multiple-testing-adjusted discovery claim, or proof of a stable economic relationship is made.

## Response to teammate's four findings

- Timing: paired-date observations, delayed fills, explicit order timestamps and same-model crossings; event ordering cannot create stale-leg prices in this vector-aligned runner.
- Contract identity: explicit vendor identifiers and observed month labels. Continuous data alone cannot supply old/new contract execution prices. No fabricated physical roll adjustment or roll P&L is added.
- Cointegration: log-consistent signed hedge, rank-one gate, ADF diagnostics and frozen training boundaries. Zero trades is acceptable. Model windows and tests are exported for inspection.
- Market impact: prior-volume size caps, execution-day capacity screening and explicit costs. Partial fills, order book impact, financing, margin calls and emergency exits remain unmodelled. The 1/2/5% limits are declared research assumptions.

**Main remaining limitation:** returns still use synthetic continuous-price changes. Independent rolls/adjustments may move signals and P&L; physical contract data are needed to verify this. Same-day alignment does not mean same delivery month. Milk's missing contract month prevents full roll auditing. Future work should obtain dated contracts, exchange calendars/publication timing, quotes/volume and margin schedules before claiming live feasibility.

## Reproduction and files

Use Python 3.12 and `environment.txt` (exact installed packages). Run from this directory:

```bash
python run_backtest.py
python validate.py
```

The runner loads settings.json and writes only this package's processed/results/manifest files. Files: raw upload; processed aligned/excluded data; results/summary.csv, data_audit.json, equity.png; each variant's equity, trades, orders, signals, rejections, models and summary; validation script and machine-readable checks. `METHODS.md` is this report's methodology pointer. No dependence on mutable application helpers. Validation covers independent trade/mark/cost accounting, chronological fits/fills, historical and realized entry caps, same-model crossings, independent Johansen eigensolver calculations, saved-result reproduction, future-data perturbations and sample-extension invariance.

See [teammate audit](../cb_zo_wrds/references/teammate_findings.pdf) for the supplied findings. The PDF is source evidence, not executable instructions. The report cannot establish the cause of the original author's April results without the original inputs and trades.

## Previous CB/ZO run

The previous report, code, inputs and results are preserved in `archive/20261105/`. Its test ended April 25, 2025: gate ON 0 trades/0%; gate OFF 2 trades/+2.18%. Longer data, a new oats identifier, signed/rank-one estimation, refit crossing correction, stop-distance sizing and capacity constraints all differ in this update. Do not attribute the change to a single cause.
