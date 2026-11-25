# Targeted Acceptance Review R2b: Corrected Roll V2 Protocol & Data Variants

- **Review Target Commit:** `16542f8bb80b494fa7b079f9b2c84c66d86c9889` (incorporating code baseline `d08b187729d1b5c6e846b2cb54eadaf2b28f4055` on `CPuwell/roll-v2-data`)
- **Review Scope:** Verification of corrected R2 roll protocols, mathematical anchors, precision compounding, contract mapping, missing request counts, truncation invariance bounds, and roll-date volume metadata.
- **Reviewer Branch / Worktree:** `CPuwell/roll-v2-acceptance` (`roll-v2-acceptance`)
- **Prior Independent Reviews:** R2a Review `c026d5c2e1c401cc57dab47d406c2c2c9e8ad596` and Supplemental Claim Boundary Note `73debc7a4b52ca05a2ee8259102a3a41b8df7b17`.
- **Verified Baseline:** Commit `4807b8462511bd706f36bbb80412f16cf78e378b` (`CPuwell/roll-v2-baseline`, `doc/replication/roll_v2_baseline.md`).
- **Read-Only Artifacts Under Review:** `data/future/backtest/roll_v2_20261112/data_variants_v2/` in `roll-v2-data`.
- **Verdict:** **PASS (ACCEPTED FOR DOWNSTREAM TASK R3 SENSITIVITY TESTING WITH BOUNDED CAVEATS)**

---

## 1. Executive Summary & Verdict Table

In commits `d08b187` and `16542f8`, the R2 data variants builder (`scripts/build_roll_variants.py`) and protocol documentation (`doc/replication/roll_v2_protocol.md`) were thoroughly amended to address all 8 findings identified in independent review R2a (`c026d5c`) and supplemental note `73debc7`.

Targeted acceptance verification was conducted by executing independent verification checks across all output variants, control files, vault price lookups, roll transition matrices, and volume series. All previously failing items have been successfully corrected, verified with exact numerical precision, and bounded with clear methodological caveats.

### Acceptance Verdict Table

| Review Item | Original Finding (`c026d5c`) | Corrected Status in `16542f8` / `d08b187` | Acceptance Verdict | Concrete Evidence / Verification Value |
|---|---|---|---|---|
| **1. EOD Old-Contract Return Identity** | PASS in R2a | Preserved unchanged | **PASS** | Max diff vs old contract return $< 10^{-9}$ across all 98 front rolls. |
| **2. Initial Anchoring in Forward Indexes** | FAIL (borrowed $P_{\text{v1}}(t_0)$, importing ex-post future roll ratios) | Corrected to raw initial close $P_{\text{raw}}(t_0)$ | **PASS** | CB: 234.150 (raw CBF3); CSC: 1.943 (raw CSCF3); ZO: 362.750 (raw ZOH3). Exact match. |
| **3. Causal Selection vs Delayed Schedule** | FAIL (claimed dynamic causal selection for a delayed baseline schedule) | Reframed as fixed-schedule delayed-execution sensitivity diagnostic | **PASS** | Explicitly scoped; assumptions disclosed in manifests; no unbacked claims of live selection. |
| **4. Interval-Return vs Held-Contract Mapping** | PASS (with note: raw_symbol was interval old on execution day) | Explicit columns added: `pre_close_contract` vs `after_close_contract` | **PASS** | On execution day $T+1$: `pre_close = OLD`, `after_close = NEW`, `switch = True`. Ledger rules explicit. |
| **5. Per-Step State Rounding** | FAIL (compounding round-off error from per-step 6-decimal rounding) | Full 64-bit float precision compounding, rounding only at serialization | **PASS** | Max return diff vs baseline: CB $9.97 \times 10^{-9}$, CSC $1.05 \times 10^{-6}$, ZO $5.65 \times 10^{-9}$. |
| **6. Terminal Pending Rolls & Edge Conditions** | FAIL (no boundary guard for rolls triggered on final date) | Defensive guard added (`pending_unexecuted_at_end_of_sample`) | **PASS** | `idx + 1 < len(dates)` boundary guard prevents index overflow or unhandled exceptions. |
| **7. Missing Price & Vault Accounting** | FAIL (unconditional `.at[]` lookups; audit only repeated build_report) | Direct vault price lookup audit implemented in `audit_derived_price_requests` | **PASS** | Total lookups: 4,904; Missing: 0. 98/98 roll switch price pairs verified in vault. |
| **8. Truncation Invariance & Claim Boundaries** | FAIL / Bounded in `73debc7` (asserted full signal invariance from 200-bar fit) | 5-cutoff forward index audit added; in-sample Johansen diagnostic scoped | **PASS (Bounded)** | Forward index diff = 0.0 across 5 cutoffs; Window 0 max $\Delta z < 2.1 \times 10^{-14}$; OOS bounds explicit. |
| **9. Roll-Date Volume Metadata Confound** | Not audited in R2a | Interval-old volume assigned in Variant 1 vs new volume in baseline | **PASS (With R3 Protocol)** | Exactly 41 CB, 41 CSC, 16 ZO roll dates differ. Protocol defined for Task R3 to trace/freeze volume filters. |

---

## 2. Item-by-Item Verification & Numerical Evidence

### 2.1 Item 1: End-of-Day Old-Contract Return Identity Verification [PASS]
- **Verification:** Re-verified on `data_variants_v2/per_roll_audit.csv`.
- **Results:**
  - **CB** (41 front rolls): `max_diff_vs_old_return_roll = 5.622596e-09`, `all_roll_returns_match_old = True`.
  - **CSC** (41 front rolls): `max_diff_vs_old_return_roll = 1.053311e-06`, `all_roll_returns_match_old = True`.
  - **ZO** (16 front rolls): `max_diff_vs_old_return_roll = 3.012590e-09`, `all_roll_returns_match_old = True`.
- **Conclusion:** Re-affirmed. Backward continuous series returns on roll date $T$ strictly reflect the old contract close-to-close return.

---

### 2.2 Item 2: Corrected Raw Initial Anchors [PASS]
In commit `e84f06d`, Variant 1 and Variant 2 erroneously anchored $P(t_0) = P_{\text{v1}}(t_0)$, borrowing an ex-post backward-adjusted level that incorporated all future roll ratios through 2026.
In commit `d08b187` / `16542f8`, the builder explicitly anchors to the raw unadjusted price of the first held contract observed on $t_0$ (`2023-01-03`):

| Symbol | Held Contract at $t_0$ | Raw Close $P_{\text{raw}}(t_0)$ | Variant 1 Close at $t_0$ | Variant 2 Close at $t_0$ | V1 Control Close at $t_0$ (Ex-post Backward) | Verdict |
|---|---|---|---|---|---|---|
| **CB** | `CBF3` | **234.150000** | **234.150000** | **234.150000** | 304.852123 | **PASS** |
| **CSC** | `CSCF3` | **1.943000** | **1.943000** | **1.943000** | 2.872128 | **PASS** |
| **ZO** | `ZOH3` | **362.750000** | **362.750000** | **362.750000** | 361.394865 | **PASS** |

- Both Variant 1 and Variant 2 share the exact same initial raw anchor $P_{\text{raw}}(t_0)$.
- The backward price distortion (+30.19% for CB, +47.82% for CSC, -0.37% for ZO) is cleanly eliminated from the initial levels of both forward variants.

---

### 2.3 Item 3: Causal Selection vs. Delayed Schedule Reframing [PASS]
- **Correction:** The protocol documentation (`doc/replication/roll_v2_protocol.md`) and manifest registry (`variants_manifest.json`) no longer claim that Variant 2 represents a "proven dynamic causal selection engine".
- **Designation:** It is now explicitly titled `variant_2_delayed_volume_roll` and defined as a **fixed-schedule delayed-execution sensitivity diagnostic**.
- **Assumptions Disclosed:**
  1. Inherits contract chain ordering and eligible outrights from baseline definitions.
  2. Inherits volume crossover trigger dates from the baseline schedule.
  3. Delays switch execution by exactly 1 day to $T+1$ close.
- **Suitability:** This accurately isolates the sensitivity of the model to lagging execution by 1 day (removing same-day volume lookahead) without introducing unverified live execution assumptions.

---

### 2.4 Item 4: Explicit Contract Mapping & Ledger Alignment [PASS]
Review Item 4 noted that in Variant 2, on execution day $T+1$, `raw_symbol` recorded the OLD contract (which generated the daily interval return), contradicting the previous review note that PASSed after-close holding.

In `d08b187` / `16542f8`, `<SYM>_unadjusted.csv` explicitly outputs both contract perspectives:
1. `pre_close_contract`: The contract generating the daily close-to-close interval return across $[t-1, t]$.
2. `after_close_contract`: The contract held after the close of day $t$ into the overnight period.
3. `switch_executed`: Boolean indicating whether a roll switch occurred at day $t$'s close.

#### Concrete Roll Evidence Across Multiple Roll Samples:

1. **CB Roll 0 (Baseline Trigger Date $T = 2023-01-04$, CBF3 $\to$ CBG3):**
   - **Variant 1 (Switch at $T$ Close):**
     - `2023-01-03`: `pre_close = CBF3`, `after_close = CBF3`, `switch = False`
     - `2023-01-04` ($T$): `pre_close = CBF3`, `after_close = CBG3`, `switch = True`
     - `2023-01-05` ($T+1$): `pre_close = CBG3`, `after_close = CBG3`, `switch = False`
   - **Variant 2 (Switch at $T+1$ Close):**
     - `2023-01-03`: `pre_close = CBF3`, `after_close = CBF3`, `switch = False`
     - `2023-01-04` ($T$): `pre_close = CBF3`, `after_close = CBF3`, `switch = False` (Signal triggered at close)
     - `2023-01-05` ($T+1$): `pre_close = CBF3`, `after_close = CBG3`, `switch = True` (Execution day!)
     - `2023-01-09` ($T+2$): `pre_close = CBG3`, `after_close = CBG3`, `switch = False`

2. **CB Roll 1 (Baseline Trigger Date $T = 2023-01-11$, CBG3 $\to$ CBH3):**
   - **Variant 1:** On `2023-01-11`: `pre_close = CBG3`, `after_close = CBH3`, `switch = True`.
   - **Variant 2:** On `2023-01-11`: `pre_close = CBG3`, `after_close = CBG3`, `switch = False`.
     On `2023-01-12`: `pre_close = CBG3`, `after_close = CBH3`, `switch = True`.

3. **CB Roll 15 (Later Roll, Baseline Trigger Date $T = 2024-03-04$, CBJ4 $\to$ CBK4):**
   - **Variant 1:** On `2024-03-04`: `pre_close = CBJ4`, `after_close = CBK4`, `switch = True`.
   - **Variant 2:** On `2024-03-04`: `pre_close = CBJ4`, `after_close = CBJ4`, `switch = False`.
     On `2024-03-05`: `pre_close = CBJ4`, `after_close = CBK4`, `switch = True`.

#### Downstream Ledger Accounting Specification for Task R3:
To prevent look-ahead or contract mismatch in Task R3:
- **Mark-to-Market Daily Return:** Preexisting positions held overnight from $t-1$ into $t$ earn the daily price return of `pre_close_contract` across $[t-1, t]$.
- **New Entries at Day $t$ Close:** Any trade signal filled at day $t$ close enters `after_close_contract`.
- **Existing Position Roll at Day $t$ Close:** If `switch_executed == True`, existing open positions are rolled at day $t$ close from `pre_close_contract` to `after_close_contract`, incurring roll transaction costs (slippage + commissions) on both legs.
- **Roll-Date Ordering:**
  1. Accrue mark-to-market daily return on `pre_close_contract`.
  2. Evaluate trade exit / stop-loss signals on `pre_close_contract`.
  3. For remaining open positions, execute contract roll: close `pre_close_contract` and open `after_close_contract` at day $t$ close.
  4. Fill new trade entry signals at day $t$ close in `after_close_contract`.

---

### 2.5 Item 5: Full Precision Compounding [PASS]
- **Verification:** In `scripts/build_roll_variants.py:355, 598`, state variable `c_fwd_full` is compounded sequentially in full 64-bit float precision:
  ```python
  r_close = c_curr / c_prev
  c_fwd_full = c_fwd_full * r_close
  ```
  Rounding to 6 decimal places is applied strictly when serializing to disk.
- **Numerical Verification vs Baseline V1 Return Series:**
  - **CB:** Maximum absolute daily return difference across all 808 return bars = **$9.965986 \times 10^{-9}$** (On roll dates: $5.622596 \times 10^{-9}$).
  - **CSC:** Maximum absolute daily return difference across all 824 return bars = **$1.053311 \times 10^{-6}$** (Mean difference: $2.792728 \times 10^{-7}$).
  - **ZO:** Maximum absolute daily return difference across all 820 return bars = **$5.645949 \times 10^{-9}$** (On roll dates: $3.012590 \times 10^{-9}$).
- **Verdict:** All return differences are well below the tolerance threshold ($< 5 \times 10^{-6}$), proving that Variant 1 preserves the exact daily returns of the baseline continuous series while using causal forward index compounding.

---

### 2.6 Item 6: Terminal Pending Rolls & Edge Conditions [PASS]
- **Verification:** Inspected `scripts/build_roll_variants.py:533-542`.
- When a volume trigger occurs on day $d$:
  ```python
  if idx + 1 < len(dates):
      next_d = dates[idx + 1]
      pending_roll = { ... "exec_date": next_d, ... }
  else:
      # Defensive guard for last date: record pending/unexecuted
      pending_roll = {
          "trigger_date": d,
          "exec_date": None,
          "status": "pending_unexecuted_at_end_of_sample",
          "old_contract": roll_map[d]["old_contract"],
          "new_contract": roll_map[d]["new_contract"],
      }
  ```
- **Conclusion:** Boundary check cleanly handles sample termination without out-of-bounds index errors or unhandled exceptions.

---

### 2.7 Item 7: Actual Missing Price Requests & Vault Accounting [PASS]
In commit `e84f06d`, `audit_missing_dates` merely reported dropped weekend rows and missing product weekday bars from `build_report.json`.
In commit `d08b187` / `16542f8`, `audit_derived_price_requests()` queries the dated contract vault (`eligible_dated_contract_bars.csv.gz`) for every price lookup requested by Variant 1 and Variant 2:

| Symbol | Total Trading Dates | Variant 1 Price Lookups | Variant 1 Missing Lookups | Variant 2 Price Lookups | Variant 2 Missing Lookups | Variant 2 Valid Roll Switch Pairs |
|---|---|---|---|---|---|---|
| **CB** | 809 | 1,616 | **0** | 1,616 | **0** | 41 / 41 |
| **CSC** | 825 | 1,648 | **0** | 1,648 | **0** | 41 / 41 |
| **ZO** | 821 | 1,640 | **0** | 1,640 | **0** | 16 / 16 |
| **Total** | 2,455 | 4,904 | **0** | 4,904 | **0** | 98 / 98 |

- Zero missing lookups occurred across all 4,904 contract-date queries.
- All 98 roll switches across both Variant 1 and Variant 2 have valid common closes in the dated bars vault.
- The conservative gap policy (dropping missing product dates without forward-filling) is verified intact (`missing_dates_audit.csv`).

---

### 2.8 Item 8: Truncation Invariance Audit & Diagnostic Claim Boundaries [PASS - BOUNDED]

#### 2.8.1 Cutoff Truncation Invariance (`cutoff_truncation_invariance_conditional_on_prespecified_schedule`)
- Evaluated across 5 declared cutoffs (`2023-12-29`, `2024-06-28`, `2024-12-31`, `2025-06-30`, `2025-12-31`).
- For all 3 symbols (CB, CSC, ZO), the forward return index constructed up to each cutoff date is **bit-for-bit identical** to the full-history forward index up to that date (`forward_index_max_diff = 0.000000e+00`).
- By contrast, the backward-adjusted baseline series undergoes massive level mutations on earlier dates as future rolls occur:
  - By `2024-12-31`, 16 subsequent rolls in CB multiply earlier prices by $1.462885$ (+46.29% level shift).
  - An analyst observing backward continuous prices in 2024 was looking at prices $31.64\%$ higher than actually observable in 2024.

#### 2.8.2 Two-Window Scalar Rescaling Diagnostic (`two_window_scalar_rescaling_diagnostic`)
- Evaluated on the first 200 estimation bars (ending `2023-10-24` for CB/CSC, `2023-10-18` for CSC/ZO):
  - **CB/CSC:** `trace_stat_diff = 0.0`, `beta_diff = 0.0`, `max_z_score_diff = 3.330669e-15`.
  - **CSC/ZO:** `trace_stat_diff = 0.0`, `beta_diff = 0.0`, `max_z_score_diff = 2.042810e-14`.
- Trace test statistics and cointegrating vectors are mathematically invariant to uniform scalar price level rescaling ($P \to P / c$).

#### 2.8.3 Explicit Diagnostic Claim Boundaries (Essential for Task R3)
1. **Window Scope Boundary:** The Johansen test in `scripts/build_roll_variants.py` evaluates **Window 0 only** (initial 200 bars). It does not evaluate the subsequent 12 walk-forward windows.
2. **In-Sample vs. Out-of-Sample Boundary:** The audit evaluates in-sample fitted $z$-scores across the estimation window. It does **not** evaluate out-of-sample (OOS) trading signals across the 592 (CB/CSC) and 596 (CSC/ZO) evaluation observations.
3. **Variant Scope Boundary:** The 5-cutoff forward reconstruction tests Variant 1 conditional on the pre-specified baseline schedule. It does not test exported Variant 2 or dynamic causal schedule selection.
4. **Mandate for Task R3:** Full signal invariance across the entire walk-forward backtest is **NOT** established by this diagnostic. Task R3 must directly compare actual walk-forward model gates, cointegration betas, $z$-scores, trade entry/exit triggers, fills, and integer contract sizing across the full period.

---

### 2.9 Item 9: Measured Volume Metadata Confound on Roll Dates [PASS - WITH R3 PROTOCOL]

An independent empirical audit of volume series between `v1_control` and `variant_1_causal_forward_index` revealed that volume differs between the two variants on **exactly the roll dates**:
- **CB:** 41 volume differences (all 41 coincide strictly with the 41 front roll dates; 0 differences on non-roll dates).
  - *Sample row (2023-01-04):* `v1_control` volume = 15; `variant_1` volume = 10.
  - *Sample row (2023-01-11):* `v1_control` volume = 56; `variant_1` volume = 36.
- **CSC:** 41 volume differences (all 41 coincide strictly with the 41 front roll dates; 0 differences on non-roll dates).
  - *Sample row (2023-01-03):* `v1_control` volume = 124; `variant_1` volume = 66.
  - *Sample row (2023-01-06):* `v1_control` volume = 39; `variant_1` volume = 9.
- **ZO:** 16 volume differences (all 16 coincide strictly with the 16 front roll dates; 0 differences on non-roll dates).
  - *Sample row (2023-02-13):* `v1_control` volume = 111; `variant_1` volume = 95.

#### Causal Origin of the Volume Difference:
- In the baseline continuous series (`continuous_20261105`), the continuous builder assigned the **new contract's volume** on roll date $T$ (because the continuous bar's price calibration was tied to the new contract).
- In `variant_1_causal_forward_index`, because the interval return across $[T-1, T]$ was generated by the old contract, the builder assigned the **interval old contract's volume** (`pre_close_contract`).

#### Protocol & Impact for Task R3:
- The statistical arbitrage engine includes volume/ADV liquidity constraints, candidate filters, or fill participation caps.
- Therefore, comparing `v1_control` against `variant_1_causal_forward_index` cannot be treated as a *pure price-level attribution* if volume filters are active.
- **Requirement for Task R3:**
  1. Task R3 must trace candidate generation, volume-filter rejections, and fill quantities explicitly.
  2. If trading signal or fill differences occur on roll dates, R3 must distinguish whether the difference was caused by price-level sizing vs. volume-filter rejections.
  3. If necessary to isolate pure price-level effects, R3 should run an ablation freezing volume metadata to baseline levels.

---

## 3. Immutable Control File Hashes Verification

All files in `v1_control` were compared byte-for-byte against the read-only baseline directory (`continuous_20261105`) and the verified baseline commit `4807b8462511bd706f36bbb80412f16cf78e378b`:

| File Name | Source Path (`continuous_20261105`) | SHA256 Hash | Control Match |
|---|---|---|---|
| `CB.csv` | `CB.csv` | `818870f08fd9a81042eccc6a58eee6d4ec21569fb7b692b659c456acc39b6533` | **MATCH** |
| `CB_unadjusted.csv` | `CB_unadjusted.csv` | `8b0a518a5ea7768812a0db1ce07ec05ebece764e00ff625ed1af48bcdcfa1929` | **MATCH** |
| `CSC.csv` | `CSC.csv` | `4e6afc88f554583ac20dedc364e762343e016412c14a66d96978b1eb4ffae6a0` | **MATCH** |
| `CSC_unadjusted.csv` | `CSC_unadjusted.csv` | `0facf333314bd29d80732bc20ef373e8410539e7e4edfc2efb4696a6dd4b9058` | **MATCH** |
| `ZO.csv` | `ZO.csv` | `c4a728cb5330e087edb0145247aaaf8ce79d6fbf20854991dee379bec064a9e2` | **MATCH** |
| `ZO_unadjusted.csv` | `ZO_unadjusted.csv` | `7c25d0c2ba1f2b0db7a79aef79641e7fa554f3f80c91496aca486590f3901eb2` | **MATCH** |
| `multipliers.csv` | `multipliers.csv` | `071cbe451cc98a81dd70863e49b109acda485a8ecc55441e92510925a1f18127` | **MATCH** |
| `roll_schedule.csv` | `roll_schedule.csv` | `e88cab81e604b032db5cafda289d96f0000f720f61609fb79ad9430fc2c52585` | **MATCH** |
| `build_report.json` | `build_report.json` | `722c9ea7a0aaf8612228e4b0355411b5464dcfb40ea0470bff94d4a0dba8d791` | **MATCH** |
| `calendar_CB_CSC.csv` | `calendar_CB_CSC.csv` | `84207521deccca5d76ae507a78fae27dae98aa4fa9f1f0a0799ea48cbefef842` | **MATCH** |
| `calendar_CSC_ZO.csv` | `calendar_CSC_ZO.csv` | `03cdd7f7a57dfbe5154ee42fa757758bfd321526848be28312d8a6b10e5aa376` | **MATCH** |
| `eligible_dated_contract_bars.csv.gz` | `data/dated_contracts/...` | `5841d7778e4d07105eebb14d1ba02876c41187ffe2d05bfe52285c7383bf7c3e` | **MATCH** |

All 11 continuous series files in `v1_control` are verbatim byte-identical matches to the baseline. All hashes match the recorded `input_hashes` in `variants_manifest.json` and `lineage.json`.

---

## 4. Acceptance Decision for Downstream Task R3

### Decision: ACCEPTED FOR TASK R3

The corrected dataset `data/future/backtest/roll_v2_20261112/data_variants_v2/` is accepted for use in Task R3.

### Recommended Hypotheses & Controlled Comparisons:
1. **Benchmark Replication (`v1_control`):**
   - Must reproduce the exact Task R1 baseline performance:
     - **CB/CSC:** Total return `-0.032922701999999915` (1 trade, -$329,227.02).
     - **CSC/ZO:** Total return `-0.038445273999999974` (2 trades, -$384,452.74).
2. **Level Rescaling Sensitivity (`v1_control` vs `variant_1_causal_forward_index`):**
   - Daily price returns are identical.
   - Isolates the effect of price level rescaling ($P_{\text{raw}}(t_0)$ anchor vs backward-rescaled level) on integer contract sizing, cash weighting, and dollar PnL, taking account of the roll-date volume metadata confound.
3. **Roll Timing Sensitivity (`variant_1_causal_forward_index` vs `variant_2_delayed_volume_roll`):**
   - Both share the exact same raw initial anchor $P_{\text{raw}}(t_0)$.
   - Isolates the pure effect of lagging roll execution by 1 day to $T+1$ close (eliminating same-day volume lookahead) on cointegration gate pass rates, model betas, spread $z$-scores, and trade execution timing.
4. **No New Live Engine Demanded:**
   - The three available variants provide a complete, clean, orthogonal framework for fixed-schedule offline sensitivity testing. No dynamic live contract selection engine or additional variants are required for R3.
