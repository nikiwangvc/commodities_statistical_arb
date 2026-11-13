# Roll V2 Protocol: Causal Roll Conventions & Reproducible Data Variants (CB/CSC, CSC/ZO)

## 1. Executive Summary & Task Scope

- **Task**: Task R2 — Audit causal roll conventions and build reproducible data variants.
- **Base Commit**: `5ec476798d4f9bc482eaca2e94a5a51ea444bc37` (`CPuwell/merge-t7-time-sync`).
- **Pairs**: CB/CSC and CSC/ZO only.
- **Input Sources (Read-Only)**:
  - Continuous prices: `C:/CU/IEOR 4511/pdf14_collection_work/continuous_20261105`
  - Raw dated bars: `C:/CU/IEOR 4511/pdf14_collection_work/data/dated_contracts/eligible_dated_contract_bars.csv.gz`
  - V1 baseline artifacts: `C:/Users/25408/orca/workspaces/commodities_statistical_arb/waspfish/data/future/backtest/pdf14_cb_csc_zo_20261105/V1`
  - Baseline config: `src/config/replication/pdf14_cb_csc_zo_v1.json`
- **Tracked Code & Documentation**: `scripts/build_roll_variants.py` and `doc/replication/roll_v2_protocol.md` only.
- **Generated Outputs**: `data/future/backtest/roll_v2_20261112/data_variants/` (gitignored).
- **Baseline Verification & Record**: R1 baseline verification is accepted under commit `4807b8462511bd706f36bbb80412f16cf78e378b` (`CPuwell/roll-v2-baseline`, `doc/replication/roll_v2_baseline.md`), matching historical V1 across all 27 files (24 identical, 3 UUID-only).
- **Scope Note**: Nour has supplied no original trade dates or additional settings. The target in R2 is auditing roll causality, quantifying ex-post price distortion, measuring truncation invariance, and providing reproducible, standardized data variants for downstream testing. No new strategy backtests are run in R2.

---

## 2. Audit of Baseline Front Roll Table & Return Mechanics

### 2.1 Front Roll Schedule & Trigger Mechanism
In the baseline continuous series (`continuous_20261105`), front contracts are rolled according to `roll_schedule.csv`. Across the evaluation history (2023-01-03 to 2026-04-10):
- **CB**: 41 front rolls (all triggered by `volume`).
- **CSC**: 41 front rolls (all triggered by `volume`).
- **ZO**: 16 front rolls (all triggered by `volume`).
- **Calendar fallback rolls in front series**: 0 (all 98 front rolls triggered by volume crossover within the 60-day window; fallback common closes were 0 for all front rolls).

### 2.2 Mathematical Mechanics of Backward Ratio Adjustment
Let $T$ denote the roll date. In `build_continuous_databento.py`:
- Calibration ratio: $\text{ratio} = \frac{P_{new}(T)}{P_{old}(T)}$.
- Backward adjustment factor: For all dates $t < T$, historical prices are multiplied by $\text{ratio}$.
- For date $T$, the factor does not include $\text{ratio}$.
- Consequently:
  $$P_{adj}(T) = P_{new}(T)$$
  $$P_{adj}(T-1) = P_{old}(T-1) \cdot \frac{P_{new}(T)}{P_{old}(T)}$$
- The close-to-close return of the continuous series on roll date $T$ is:
  $$\frac{P_{adj}(T)}{P_{adj}(T-1)} = \frac{P_{new}(T)}{P_{old}(T-1) \cdot \frac{P_{new}(T)}{P_{old}(T)}} = \frac{P_{old}(T)}{P_{old}(T-1)}$$
- On the following day $T+1$:
  $$\frac{P_{adj}(T+1)}{P_{adj}(T)} = \frac{P_{new}(T+1)}{P_{new}(T)}$$

### 2.3 Key Audit Determination: End-of-Day Switch Consistency
The audit definitively establishes that:
1. **The original continuous series returns on roll day $T$ already represent an end-of-day switch.** Across the interval $[T-1, T]$, the continuous return is identically equal to the old contract's close-to-close return.
2. Across all 98 front rolls in CB, CSC, and ZO:
   - Max absolute difference between $r_{adj}(T)$ and $r_{old}(T)$:
     - **CB**: $3.95 \times 10^{-9}$ (mean $1.18 \times 10^{-9}$)
     - **CSC**: $3.58 \times 10^{-7}$ (mean $1.54 \times 10^{-7}$)
     - **ZO**: $2.93 \times 10^{-9}$ (mean $1.10 \times 10^{-9}$)
     These microscopic differences are purely the result of 6-decimal CSV float formatting.
3. **DO NOT replace old-contract roll-day returns with new-contract returns**:
   In `<SYM>_unadjusted.csv`, the metadata column `raw_symbol` labeled row $T$ as `new_contract` because raw contract segments were sliced as `date >= roll_date`. Naively observing `new_contract` on row $T$ might tempt an analyst to replace $r_{adj}(T)$ with the new contract's return $\frac{P_{new}(T)}{P_{new}(T-1)} - 1$.
   Doing so would be a **severe error**: it would imply that the portfolio switched to the new contract at the close of $T-1$, *before* the volume crossover even occurred on day $T$.

---

## 3. Causal Information Timeline: Attribution vs. Executable Selection

| Phase / Interval | Baseline / Fixed-Schedule Attribution What-If | Executable Selection Rule (Lagged Roll) |
|---|---|---|
| **Crossover Condition** | $V_{new}(T) > V_{old}(T) > 0$ on day $T$ | $V_{new}(T) > V_{old}(T) > 0$ on day $T$ |
| **Selection Known At** | End-of-bar $T$ (UTC boundary $T+1$ 00:00 UTC) | End-of-bar $T$ (UTC boundary $T+1$ 00:00 UTC) |
| **Roll Order Submission** | Retroactively attributed to $T$ close | Submitted at $T+1$ 00:00 UTC for $T+1$ close |
| **Holding Across $[T-1, T]$** | Old contract ($r = P_{old}(T)/P_{old}(T-1) - 1$) | Old contract ($r = P_{old}(T)/P_{old}(T-1) - 1$) |
| **Holding Across $[T, T+1]$** | New contract ($r = P_{new}(T+1)/P_{new}(T) - 1$) | **Old contract** ($r = P_{old}(T+1)/P_{old}(T) - 1$) |
| **Contract Switch Occurs** | At $T$ close | **At $T+1$ close** |
| **Holding Across $[T+1, T+2]$** | New contract ($r = P_{new}(T+2)/P_{new}(T+1) - 1$) | **New contract** ($r = P_{new}(T+2)/P_{new}(T+1) - 1$) |
| **Causal Status** | Ex-post attribution (requires knowing day $T$ volume at $T$ close) | **Strictly executable live** (zero same-day volume lookahead) |

---

## 4. Specification of Data Variants

Three reproducible data variants were constructed and saved under `data/future/backtest/roll_v2_20261112/data_variants/`:

### 4.1 Variant 0: `v1_control`
- **Path**: `data/future/backtest/roll_v2_20261112/data_variants/v1_control/`
- **Method**: Verbatim reproduction of `continuous_20261105` baseline.
- **Convention**: Backward ratio-adjusted, switch at roll date $T$ close.
- **Level Normalization**: Pinned to the last contract's price level ($P(T_{end}) = P_{raw}(T_{end})$).
- **Validation**: 100% byte/value equivalence to baseline files.

### 4.2 Variant 1: `variant_1_causal_forward_index`
- **Path**: `data/future/backtest/roll_v2_20261112/data_variants/variant_1_causal_forward_index/`
- **Method**: Forward-built continuous return index compounding own-contract daily returns:
  $$P_{fwd}(t) = P_{fwd}(t-1) \cdot \left(1 + r_{held}(t)\right)$$
- **Holding Schedule**: Identical to baseline (old contract held through $T$ close, new contract from $T$ close).
- **Level Normalization**: $P_{fwd}(t_0) = P_{v1}(t_0)$.
  *(Note on raw normalization: if normalized to $P_{raw}(t_0)$, the series is scaled by $1 / C$, where $C = \prod_{k=1}^K \text{ratio}_k$. In log-price Johansen with constant deterministic term `det_order=0`, scalar scaling is absorbed into the constant and has zero effect on test statistics or cointegrating vectors).*
- **Equivalence Result**: Daily close-to-close returns are **mathematically identical** to baseline V1:
  - CB max return diff: $5.97 \times 10^{-9}$
  - CSC max return diff: $6.83 \times 10^{-7}$
  - ZO max return diff: $3.93 \times 10^{-9}$
- **Causal Improvement**: Eliminates backward mutation. Series values at date $t$ never change when new future rolls or data arrive. Roll-price gaps ($P_{new}(T) - P_{old}(T)$) are cleanly separated and excluded from price moves.

### 4.3 Variant 2: `variant_2_executable_lagged_roll`
- **Path**: `data/future/backtest/roll_v2_20261112/data_variants/variant_2_executable_lagged_roll/`
- **Method**: Forward-built return index implementing an executable volume-roll rule.
- **Holding Schedule**:
  - Signal observed after day $T$ close.
  - Position remains in old contract through day $T+1$ close.
  - Switch occurs at day $T+1$ close.
  - Position in new contract from day $T+1$ close onwards.
- **Data Completeness**: In 100% of the 98 front rolls, valid observed closes exist for both old and new contracts on day $T+1$. There are 0 missing common closes and 0 missing returns.
- **Sensitivity vs. Baseline**:
  - CB differs on exactly 41 days (out of 809); max single-day return difference is $0.013104$.
  - CSC differs on 43 days (out of 825); max single-day return difference is $0.015892$.
  - ZO differs on exactly 16 days (out of 821); max single-day return difference is $0.037617$.
  - On over 95% of trading days, returns are identical to baseline.

---

## 5. Quantitative Audits

### 5.1 Ex-Post Backward Leakage (Impact of Later Rolls on Earlier Prices)
Under backward ratio adjustment, every subsequent roll multiplies all historical prices backward by that roll's ratio. This introduces substantial ex-post level distortion:

| Asset | Total Front Rolls | Total Cumulative Ratio | Rolls After 2024-12-31 | Cumulative Ratio of 2025-2026 Rolls | 2023–2024 Price Level Distortion |
|---|---|---|---|---|---|
| **CB** | 41 | 1.301952 | 16 | 1.462885 | **+46.29%** |
| **CSC** | 41 | 1.478192 | 16 | 1.107058 | **+10.71%** |
| **ZO** | 16 | 0.996264 | 6 | 0.898757 | **-10.12%** |

**Systemic Distortion**:
- A trader live in 2024 would have observed CB price levels ~46% lower than the backward-adjusted research series.
- Because discrete sizing formula divides dollar risk by $(P \cdot \text{Multiplier})$, an inflated price level artificially depresses contract quantities in backtests (e.g. 66 contracts in V1 vs. 96 contracts on raw price levels).
- The relative price level between CB and CSC was distorted by $+32.14\%$ solely by post-2024 rolls.
- The forward return index (`variant_1_causal_forward_index`) completely remedies this defect while maintaining identical daily return dynamics.

### 5.2 Control Equivalence Audit
From `control_equivalence_audit.json`:

| Comparison | Max Abs Price Diff | Max Abs Return Diff | Mean Abs Return Diff | Status |
|---|---|---|---|---|
| `v1_control` vs. `continuous_20261105` | 0.000000 | 0.000000 | 0.000000 | **Identical** |
| `variant_1` vs. `continuous_20261105` (CB) | 0.000001 | $5.97 \times 10^{-9}$ | $8.70 \times 10^{-10}$ | **Equivalent** |
| `variant_1` vs. `continuous_20261105` (CSC) | 0.000001 | $6.83 \times 10^{-7}$ | $1.45 \times 10^{-7}$ | **Equivalent** |
| `variant_1` vs. `continuous_20261105` (ZO) | 0.000001 | $3.93 \times 10^{-9}$ | $9.74 \times 10^{-10}$ | **Equivalent** |

### 5.3 Missing Dates & Conservative Gap Handling
From `missing_dates_audit.csv`:

| Symbol | Observed Trading Days | Date Range | Missing Product Weekdays | Weekend Rows Dropped | Handling Protocol |
|---|---|---|---|---|---|
| **CB** | 809 | 2023-01-03 to 2026-04-10 | 14 | 16 rows (8 dates) | Conservative gaps; no ffill; no future interpolation |
| **CSC** | 825 | 2023-01-03 to 2026-04-10 | 5 | 97 rows (54 dates) | Conservative gaps; no ffill; no future interpolation |
| **ZO** | 821 | 2023-01-03 to 2026-04-10 | 0 | 0 rows (0 dates) | Conservative gaps; no ffill; no future interpolation |

- **Calendar Intersections**:
  - `calendar_CB_CSC.csv`: 809 common dates (CB is a strict subset of CSC dates).
  - `calendar_CSC_ZO.csv`: 818 common dates (intersection of 825 CSC and 821 ZO dates).
- Baseline calendar intersections are 100% preserved in all three variants.

### 5.4 Hand-Calculated Roll-Day Case: CB Roll 1 (CBF3 -> CBG3)
- **Roll Date**: `2023-01-04` ($T$)
- **Prior Day**: `2023-01-03` ($T-1$)
- **Subsequent Day**: `2023-01-05` ($T+1$)

| Date | CBF3 Close (Old) | CBG3 Close (New) | Baseline Adjusted Close | Baseline Return | CBF3 Return (Old) | CBG3 Return (New) |
|---|---|---|---|---|---|---|
| **2023-01-03** | 234.150 | 232.525 | 304.852123 | — | — | — |
| **2023-01-04** | 233.000 | 231.775 | 303.354878 | **-0.004911** | **-0.004911** | -0.003225 |
| **2023-01-05** | 233.750 | 230.025 | 301.064419 | **-0.007550** | +0.003219 | **-0.007550** |

**Hand Tracing**:
- On `2023-01-04`, baseline return is $\frac{303.354878}{304.852123} - 1 = -0.004911$, exactly matching $\frac{233.0}{234.15} - 1$ (the old contract CBF3 return).
- On `2023-01-05`, baseline return is $\frac{301.064419}{303.354878} - 1 = -0.007550$, exactly matching $\frac{230.025}{231.775} - 1$ (the new contract CBG3 return).
- Under `variant_2_executable_lagged_roll`:
  - `2023-01-04` return: $-0.004911$ (CBF3 held).
  - `2023-01-05` return: $+0.003219$ (CBF3 held across $[T, T+1]$).
  - Roll executed at `2023-01-05` close.
  - `2023-01-09` return: $+0.022063$ (CBG3 held).

### 5.5 Truncation Invariance & Separation of Sizing/Accounting Effects

A critical methodological boundary must be distinguished between **signal look-ahead** and **contract sizing/accounting distortion**:

1. **Signal Estimation Truncation Invariance**:
   In the WFA estimation engine (`WFABacktestStrategy`), Johansen cointegration is fit on log prices with a deterministic constant in the cointegrating relation (`det_order=0`).
   Suppose a 200-bar estimation window is evaluated. In backward ratio adjustment, historical prices in that window are scaled by $C_{later} = \prod_{k > T_{window}} \text{ratio}_k$. In log space, this is an additive shift:
   $$\log P_{trunc}(t) = \log P_{full}(t) - \log C_{later}$$
   Because $\log C_{later}$ is a constant scalar across the entire 200-bar window, the deterministic constant in the VECM absorbs it completely:
   - Cointegrating vector $\beta$: **100% identical** ($\Delta \beta = 0.000000$).
   - Trace and max-eigenvalue statistics: **100% identical** ($\Delta \text{trace} = 0.000000$).
   - Spread standard deviation $\sigma_S$: **100% identical** ($\Delta \sigma = 0.000000$).
   - Spread mean $\mu_S$: shifts by exactly $\Delta \mu = -\log C_A + \beta \log C_B$, matching the spread level shift $\Delta S$.
   - Z-score $Z_t = \frac{S_t - \mu_S}{\sigma_S}$: **100% identical** ($\max |\Delta Z| \le 3.33 \times 10^{-15}$ for CB/CSC, $2.04 \times 10^{-14}$ for CSC/ZO).
   
   **Conclusion**: Backward-adjusted price levels do **NOT** leak future roll information into signal generation. Strategy signals (entry, exit, stop-loss) are **strictly truncation invariant**.

2. **Separation of Sizing & Accounting Distortions**:
   While signals are truncation invariant, price levels directly enter:
   - **Contract sizing**: In `dollar_neutral_qty`, notional is divided by $P_A \cdot \text{Multiplier}_A$. The inflated price level of CB (+46.29%) artificially depresses the integer contract size (e.g. 66 contracts in V1 vs 96 raw contracts).
   - **Accounting**: Discrete contract quantities and differential inflation factors between leg A and leg B ($C_A \ne C_B$) slightly alter the physical contract hedge ratio compared to real trading.

---

## 6. CLI Reproduction & Verification

To reproduce all variants, manifests, and audits, run:

```bash
conda run -n statarb python scripts/build_roll_variants.py \
    --prices-dir "C:/CU/IEOR 4511/pdf14_collection_work/continuous_20261105" \
    --dated-bars "C:/CU/IEOR 4511/pdf14_collection_work/data/dated_contracts/eligible_dated_contract_bars.csv.gz" \
    --out-dir "data/future/backtest/roll_v2_20261112/data_variants"
```

### Machine-Readable Outputs Generated
All files are located in `data/future/backtest/roll_v2_20261112/data_variants/`:
1. `variants_manifest.json`: Machine-readable registry of variant metadata, causal conventions, parameters, and input hashes.
2. `lineage.json`: Command line, environment, git commit, and execution provenance.
3. `per_roll_audit.csv`: Row-by-row audit of all 98 front rolls with old/new closes, returns, diffs, and $T+1$ availability.
4. `missing_dates_audit.csv`: Conservative gap handling and weekend exclusion audit.
5. `ex_post_leakage_audit.json`: Quantitative audit of subsequent roll price distortions.
6. `control_equivalence_audit.json`: Proof of mathematical return equivalence between baseline and Variant 1.
7. `truncation_invariance_audit.json`: Quantitative measurement confirming truncation invariance of Johansen estimation and z-scores.

---

## 7. Recommended Valid Comparison for Coordinator

When evaluating roll sensitivity in downstream tasks (e.g., Task R3):
1. **Primary Control**: Use `v1_control` as the exact benchmark.
2. **Attribution Equivalence**: Use `variant_1_causal_forward_index` to demonstrate that forward index construction preserves identical daily strategy signals while curing backward price level mutation.
3. **Executable Roll Sensitivity**: Compare `v1_control` against `variant_2_executable_lagged_roll`. This isolates the exact effect of causal execution (lagging roll execution by 1 day to eliminate same-day volume lookahead) on cointegration stability, z-scores, and trade triggers.
4. **Do NOT treat higher return as "more correct"**: As emphasized in AGENTS.md, variants must be evaluated on methodological validity and executability, not tuned to match PDF profitability.
