# Roll V2 Protocol: Causal Roll Conventions & Reproducible Data Variants (CB/CSC, CSC/ZO)

## 1. Executive Summary & Verification Context

- **Task**: Task R2 — Audit causal roll conventions, investigate roll mechanics, and build reproducible data variants.
- **Base Commit**: `5ec476798d4f9bc482eaca2e94a5a51ea444bc37` (`CPuwell/merge-t7-time-sync`).
- **Baseline Record**: Verified baseline amendment is commit `4807b8462511bd706f36bbb80412f16cf78e378b` (`CPuwell/roll-v2-baseline`, `doc/replication/roll_v2_baseline.md`), matching historical V1 across all 27 files (24 identical, 3 UUID-only).
- **Pairs**: CB/CSC and CSC/ZO only.
- **Input Sources (Read-Only)**:
  - Continuous prices: `C:/CU/IEOR 4511/pdf14_collection_work/continuous_20261105`
  - Raw dated bars: `C:/CU/IEOR 4511/pdf14_collection_work/data/dated_contracts/eligible_dated_contract_bars.csv.gz`
  - Baseline V1 artifacts: `C:/Users/25408/orca/workspaces/commodities_statistical_arb/waspfish/data/future/backtest/pdf14_cb_csc_zo_20261105/V1`
  - Baseline config: `src/config/replication/pdf14_cb_csc_zo_v1.json`
- **Tracked Code & Documentation**: `scripts/build_roll_variants.py` and `doc/replication/roll_v2_protocol.md` only.
- **Generated Outputs**:
  - Historical R2 artifacts (e84f): `data/future/backtest/roll_v2_20261112/data_variants/` (preserved as historical).
  - Corrected R2 artifacts (v2): `data/future/backtest/roll_v2_20261112/data_variants_v2/` (new versioned output directory).
- **Scope Note**: Nour has supplied no original trade dates or additional settings. The target in R2 is auditing roll conventions, separating level rescaling effects from roll timing effects, and building reproducible data variants for downstream sensitivity testing. No parameter tuning or new strategy backtests are run in R2.

---

## 2. Audit of Baseline Front Roll Table & Return Mechanics

### 2.1 Front Roll Schedule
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

## 3. Disentangling Level Rescaling Effects vs. Roll Timing Effects

To avoid conflating price level rescaling with roll execution timing, R2 explicitly defines three variants that separate these two phenomena cleanly:

```
[ v1_control ]  <-- Full-history backward ratio; pinned to P_raw(T_end)
       |
       |  (Comparison 1: Level Rescaling Effect — same schedule, but anchored to P_raw(t0))
       v
[ variant_1_causal_forward_index ]  <-- Forward index; anchored to P_raw(t0); switch at T close
       |
       |  (Comparison 2: Roll Timing Effect — identical P_raw(t0) anchor; switch delayed to T+1 close)
       v
[ variant_2_delayed_volume_roll ]  <-- Forward index; anchored to P_raw(t0); switch at T+1 close
```

### 3.1 Initial Raw Anchor
Both alternate builders (`variant_1_causal_forward_index` and `variant_2_delayed_volume_roll`) are anchored to the **explicit initial raw contract close** $P_{raw}(t_0)$ observed on the first trading date (`2023-01-03`):
- **CB**: $P_{raw}(t_0) = 234.150$ (raw close of CBF3 on 2023-01-03; unrescaled).
- **CSC**: $P_{raw}(t_0) = 1.883$ (raw close of CSCG3 on 2023-01-03; unrescaled).
- **ZO**: $P_{raw}(t_0) = 362.750$ (raw close of ZOH3 on 2023-01-03; unrescaled).

Because $P_{raw}(t_0)$ is strictly known on day $t_0$, the forward series does not inherit any future roll ratio scaling.

### 3.2 Comparison 1: Level Rescaling Effect (`v1_control` vs. `variant_1_causal_forward_index`)
- Both variants use the **exact same baseline roll schedule** (switch occurs at roll date $T$ close).
- Daily close-to-close returns on every interval are mathematically equivalent (within float rounding $< 1.06 \times 10^{-6}$).
- The price levels differ by the cumulative backward rescaling factor $C_{total} = \prod_{k=1}^K \text{ratio}_k$:
  - CB: $P_{v1}(t) / P_{fwd}(t) \equiv 1.301952$ ($\sigma = 1.28 \times 10^{-9}$).
  - CSC: $P_{v1}(t) / P_{fwd}(t) \equiv 1.478192$ ($\sigma = 2.07 \times 10^{-7}$).
  - ZO: $P_{v1}(t) / P_{fwd}(t) \equiv 0.996264$ ($\sigma = 8.54 \times 10^{-10}$).
- This comparison isolates the pure impact of price level rescaling on sizing and notional accounting, with zero confounding roll timing changes.

### 3.3 Comparison 2: Roll Timing Effect (`variant_1_causal_forward_index` vs. `variant_2_delayed_volume_roll`)
- Both variants are forward return indices anchored to the **exact same raw initial close** $P_{raw}(t_0)$.
- Both start at identical price levels at $t_0$.
- Variant 1 executes the roll switch at day $T$ close; Variant 2 executes the switch at day $T+1$ close.
- This comparison isolates the pure impact of roll execution timing without any confounding level rescaling.

---

## 4. Contract Mapping Definition: Interval Return vs. After-Close Holding

To eliminate ambiguity for downstream execution, sizing, daily marks, and roll accounting, every date $t$ defines three explicit contract fields in `<SYM>_unadjusted.csv`:

1. `pre_close_contract` (or `return_contract`):
   - The contract held during the trading session from the close of $t-1$ through the close of $t$.
   - Its price move generates the close-to-close return across $[t-1, t]$: $\frac{P(t)}{P(t-1)} - 1$.
   - **Downstream use**: Use `pre_close_contract` for daily mark-to-market and interval return calculations.
2. `after_close_contract`:
   - The contract held immediately after the close of $t$ (overnight into $t+1$).
   - On non-switch days: `after_close_contract == pre_close_contract`.
   - On switch days: `after_close_contract` is the newly opened incoming contract.
   - **Downstream use**: Use `after_close_contract` for overnight holding, roll ledger tracking, and new orders submitted after the close.
3. `switch_executed`:
   - Boolean flag indicating whether an atomic roll switch was executed at the close of $t$.
4. `raw_symbol`:
   - Set equal to `pre_close_contract` for backward compatibility with existing loaders.

### Causal Information Timeline

| Interval / Event | Variant 1 (`variant_1_causal_forward_index`) | Variant 2 (`variant_2_delayed_volume_roll`) |
|---|---|---|
| **Volume Crossover Condition** | $V_{new}(T) > V_{old}(T) > 0$ on day $T$ | $V_{new}(T) > V_{old}(T) > 0$ on day $T$ |
| **Selection Known At** | End-of-bar $T$ (UTC boundary $T+1$ 00:00 UTC) | End-of-bar $T$ (UTC boundary $T+1$ 00:00 UTC) |
| **Holding Across $[T-1, T]$** | `pre_close`: Old contract | `pre_close`: Old contract |
| **Switch Executed At** | **Day $T$ close** | Pending (order placed for $T+1$ close) |
| **Position After Day $T$ Close** | `after_close`: **New contract** | `after_close`: **Old contract** |
| **Holding Across $[T, T+1]$** | `pre_close`: **New contract** | `pre_close`: **Old contract** |
| **Switch Executed At** | None | **Day $T+1$ close** |
| **Position After Day $T+1$ Close** | `after_close`: New contract | `after_close`: **New contract** |
| **Holding Across $[T+1, T+2]$** | `pre_close`: New contract | `pre_close`: New contract |

---

## 5. Specification of Data Variants

All variants are generated under `data/future/backtest/roll_v2_20261112/data_variants_v2/`:

### 5.1 Variant 0: `v1_control`
- **Path**: `data/future/backtest/roll_v2_20261112/data_variants_v2/v1_control/`
- **Method**: Verbatim reproduction of `continuous_20261105` baseline.
- **Convention**: Backward ratio-adjusted, switch at roll date $T$ close.
- **Level Normalization**: Pinned to the last contract's price level ($P(T_{end}) = P_{raw}(T_{end})$).
- **Validation**: 100% byte-for-byte SHA256 match to baseline input files.

### 5.2 Variant 1: `variant_1_causal_forward_index`
- **Path**: `data/future/backtest/roll_v2_20261112/data_variants_v2/variant_1_causal_forward_index/`
- **Method**: Forward-built return index compounding own-contract daily returns:
  $$P_{fwd}(t) = P_{fwd}(t-1) \cdot \left(\frac{P_{held}(t)}{P_{held}(t-1)}\right)$$
- **Holding Schedule**: Baseline schedule (switch at $T$ close).
- **Level Normalization**: Anchored to raw initial price $P_{fwd}(t_0) = P_{raw}(t_0)$.
- **Internal Precision**: Compounded using full 64-bit float precision; rounded to 6 decimal places only at serialization.
- **Equivalence Result**: Daily close-to-close returns match baseline V1 to within float rounding ($< 1.06 \times 10^{-6}$).

### 5.3 Variant 2: `variant_2_delayed_volume_roll`
- **Path**: `data/future/backtest/roll_v2_20261112/data_variants_v2/variant_2_delayed_volume_roll/`
- **Method**: Forward-built return index evaluating a fixed-schedule delayed-execution diagnostic.
- **Holding Schedule**: Volume crossover schedule retained from baseline; switch delayed by 1 day to $T+1$ close.
- **Level Normalization**: Anchored to raw initial price $P_{fwd}(t_0) = P_{raw}(t_0)$ (exact same anchor as Variant 1).
- **Internal Precision**: Full 64-bit float precision internally.
- **End-of-Sample Guard**: If a trigger date occurs on the final sample date, it is recorded as pending/unexecuted.
- **Disclosed Diagnostic Nature**:
  1. The volume crossover schedule and eligible contract chain are inherited from the baseline full-history definitions.
  2. This variant is a fixed-schedule delayed-execution sensitivity diagnostic; causal timing alone does not establish live liquidity, capacity, or fill executability.

---

## 6. Quantitative Audits & Empirical Verification

### 6.1 Truncation Invariance Audit at Declared Cutoffs
To verify whether forward return index construction cures backward mutation, truncation was audited at 5 declared calendar cutoffs:
`2023-12-29`, `2024-06-28`, `2024-12-31`, `2025-06-30`, `2025-12-31`.

At each cutoff $T_{cut}$, a truncated series was constructed using ONLY input bars and schedule rows available up to $T_{cut}$, anchored to $P_{raw}(t_0)$.

| Symbol | Cutoff Date | Bars in Window | Future Rolls After Cutoff | Forward Index Max Abs Diff vs. Full History | Backward Rescaling Factor $C_{later}$ | Unscaled Earlier Price Ratio ($1/C_{later}$) |
|---|---|---|---|---|---|---|
| **CB** | 2023-12-29 | 243 | 27 | **0.000000e+00** | 1.484191 | 0.673768 (-32.62%) |
| **CB** | 2024-06-28 | 366 | 22 | **0.000000e+00** | 1.469118 | 0.680680 (-31.93%) |
| **CB** | 2024-12-31 | 493 | 16 | **0.000000e+00** | 1.462885 | 0.683581 (-31.64%) |
| **CB** | 2025-06-30 | 614 | 10 | **0.000000e+00** | 1.336674 | 0.748126 (-25.19%) |
| **CB** | 2025-12-31 | 741 | 4 | **0.000000e+00** | 1.167197 | 0.856754 (-14.32%) |
| **CSC** | 2023-12-29 | 250 | 28 | **0.000000e+00** | 1.236438 | 0.808775 (-19.12%) |
| **CSC** | 2024-06-28 | 375 | 22 | **0.000000e+00** | 1.121039 | 0.892030 (-10.80%) |
| **CSC** | 2024-12-31 | 503 | 16 | **0.000000e+00** | 1.107058 | 0.903295 (-9.67%) |
| **CSC** | 2025-06-30 | 627 | 10 | **0.000000e+00** | 1.057848 | 0.945316 (-5.47%) |
| **CSC** | 2025-12-31 | 755 | 4 | **0.000000e+00** | 1.116953 | 0.895293 (-10.47%) |
| **ZO** | 2023-12-29 | 250 | 11 | **0.000000e+00** | 0.886923 | 1.127494 (+12.75%) |
| **ZO** | 2024-06-28 | 374 | 8 | **0.000000e+00** | 0.917466 | 1.089959 (+9.00%) |
| **ZO** | 2024-12-31 | 502 | 6 | **0.000000e+00** | 0.898757 | 1.112648 (+11.26%) |
| **ZO** | 2025-06-30 | 625 | 3 | **0.000000e+00** | 0.980405 | 1.019987 (+2.00%) |
| **ZO** | 2025-12-31 | 753 | 1 | **0.000000e+00** | 0.989071 | 1.011050 (+1.10%) |

**Key Findings**:
1. When anchored to $P_{raw}(t_0)$, the forward return index is **100% bitwise invariant to cutoff truncation** ($\max |\Delta P| = 0.000000$ across all cutoffs).
2. For baseline backward ratio, subsequent rolls rescale historical price levels. At `2024-12-31`, subsequent rolls introduce a $+46.29\%$ multiplier on CB ($C_{later} = 1.462885$), meaning the unrescaled price was $31.64\%$ lower than the backward-rescaled level.

### 6.2 Window Johansen Refit Truncation Invariance
In the strategy's 200-bar estimation window (using log prices and `det_order=0`):
- Because $\log(P / C_{later}) = \log P - \log C_{later}$, the scalar constant is completely absorbed by the VECM constant term.
- Trace statistics diff: **0.000000**.
- Cointegrating vector $\beta$ diff: **0.000000**.
- Spread standard deviation $\sigma_S$ diff: **0.000000**.
- Max Z-score difference across 200 bars:
  - **CB/CSC**: $3.33 \times 10^{-15}$.
  - **CSC/ZO**: $2.04 \times 10^{-14}$.
- **Conclusion**: Johansen estimation and spread z-scores are strictly truncation invariant. Backward-adjusted prices do not create signal lookahead; price levels matter specifically for discrete contract sizing and cash weighting.

### 6.3 Derived Price Requests & Price Availability Audit
Directly querying every requested date and contract across each variant:

| Symbol | Total Trading Dates | Variant 1 Lookups | Variant 1 Missing | Variant 2 Lookups | Variant 2 Missing | Valid Switch Pairs |
|---|---|---|---|---|---|---|
| **CB** | 809 | 1616 | **0** | 1616 | **0** | 41 / 41 (100%) |
| **CSC** | 825 | 1648 | **0** | 1648 | **0** | 41 / 41 (100%) |
| **ZO** | 821 | 1640 | **0** | 1640 | **0** | 16 / 16 (100%) |

Across all three variants, **100% of price lookups succeed with valid, non-null, finite closes**. There are zero missing prices and zero forward fills.

### 6.4 Hand-Calculated Cases

#### Case 1: CB Roll 1 (CBF3 -> CBG3 on 2023-01-04)
- **Roll Trigger Date**: `2023-01-04` ($T$)
- **Prior Date**: `2023-01-03` ($T-1$)
- **Next Date**: `2023-01-05` ($T+1$)

| Date | CBF3 Close | CBG3 Close | Variant 1 `pre_close` | Variant 1 `after_close` | Variant 1 Return | Variant 2 `pre_close` | Variant 2 `after_close` | Variant 2 Return |
|---|---|---|---|---|---|---|---|---|
| **2023-01-03** | 234.150 | 232.525 | CBF3 | CBF3 | — | CBF3 | CBF3 | — |
| **2023-01-04** | 233.000 | 231.775 | CBF3 | **CBG3** (switch) | **-0.004911** | CBF3 | CBF3 (pending) | **-0.004911** |
| **2023-01-05** | 233.750 | 230.025 | CBG3 | CBG3 | **-0.007550** | CBF3 | **CBG3** (switch) | **+0.003219** |
| **2023-01-09** | — | 235.100 | CBG3 | CBG3 | **+0.022063** | CBG3 | CBG3 | **+0.022063** |

- On `2023-01-04`, both variants earn $-0.004911$ (CBF3 return).
- In Variant 1, switch occurs at `2023-01-04` close; on `2023-01-05`, it earns $-0.007550$ (CBG3 return).
- In Variant 2, position stays in CBF3 on `2023-01-05`, earning $+0.003219$ (CBF3 return); switch executes at `2023-01-05` close.
- From `2023-01-09` onwards, both variants earn $+0.022063$ (CBG3 return).

#### Case 2: Declared Cutoff 2024-12-31
- **Cutoff Date**: `2024-12-31`
- **Active Contract on 2024-12-31**: CBG5 (close = 266.000).
- Forward index close on 2024-12-31:
  - Truncated build (bars $\le$ 2024-12-31): **276.496522**.
  - Full-history build (all bars to 2026-04-10): **276.496522**.
  - Difference: **0.000000e+00**.
- Baseline V1 backward-adjusted close on 2024-12-31:
  - Truncated baseline (pinned to 2024-12-31): **266.000000**.
  - Full-history baseline: **389.127393**.
  - Rescaling ratio: $389.127393 / 266.000000 = 1.462885$ (product of 16 post-2024 rolls).
  - Unscaled price was $266.000000 / 389.127393 = 0.683581$ ($31.64\%$ lower than backward-rescaled level).

---

## 7. CLI Reproduction

To reproduce all variants, manifests, and audits, run:

```bash
conda run -n statarb python scripts/build_roll_variants.py \
    --prices-dir "C:/CU/IEOR 4511/pdf14_collection_work/continuous_20261105" \
    --dated-bars "C:/CU/IEOR 4511/pdf14_collection_work/data/dated_contracts/eligible_dated_contract_bars.csv.gz" \
    --out-dir "data/future/backtest/roll_v2_20261112/data_variants_v2"
```

### Generated Artifacts Summary
All files are located in `data/future/backtest/roll_v2_20261112/data_variants_v2/`:
1. `variants_manifest.json`: Complete machine-readable registry of variant metadata, causal conventions, parameters, and input hashes.
2. `lineage.json`: Command line, python version, git commit, input file hashes, and output manifest hash.
3. `per_roll_audit.csv`: Detailed audit of all 98 front rolls with pre/after-close contracts, old/new closes, returns, diffs, and $T+1$ availability.
4. `missing_dates_audit.csv`: Historical missing product weekday log and conservative gap handling.
5. `derived_price_requests_audit.json`: Price lookup audit from actual selected contracts/dates (0 missing lookups across all variants).
6. `level_rescaling_audit.json`: Quantitative audit of backward price level rescaling factors across cutoffs.
7. `control_equivalence_audit.json`: Verification of control byte-hashes and Variant 1 daily return equivalence.
8. `truncation_invariance_audit.json`: Quantitative measurement confirming truncation invariance across 5 cutoffs and in Johansen refits.

---

## 8. Recommended Valid Comparison for Coordinator

When evaluating roll sensitivity in Task R3:
1. **Primary Baseline Control**: Use `v1_control` as the exact historical benchmark.
2. **Level Rescaling Effect**: Compare `v1_control` against `variant_1_causal_forward_index`. Because both share the exact baseline roll schedule, daily percentage returns are identical, isolating the pure effect of price level rescaling on integer contract sizing and cash weighting.
3. **Roll Timing Effect**: Compare `variant_1_causal_forward_index` against `variant_2_delayed_volume_roll`. Because both share the exact same initial raw anchor $P_{raw}(t_0)$, this isolates the pure effect of delaying roll switch execution by 1 day to $T+1$ close.
4. **Methodological Objectivity**: Variants must be evaluated on methodological validity and executability, not tuned to match PDF profitability.
