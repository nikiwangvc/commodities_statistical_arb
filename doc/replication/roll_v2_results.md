# Roll-convention sensitivity: executed R3 results

All three accepted R2 variants were run afresh through the unchanged native synchronized next-close pipeline for CB/CSC and CSC/ZO. Gates, beta, z-scores, signals, sizes and NEW trades were regenerated; none of these ledgers reuses old V1 trades. All six runs lose money on both accounting bases. Few trades (one CB/CSC and two CSC/ZO episodes per variant) do not establish edge, exact PDF replication, or a preferred roll convention.

**Material interpretation caveat (R4 I1): native quantities are sized on synthetic-index levels, and neither index equals the traded raw-contract price. Control-versus-variant-1 actual-return differences measure exposure and hedge-ratio sizing artifacts; they do not rank roll-convention merits or compare identical raw-contract risk.** For example, both variants fill CSCG5 at the same raw close of 1.82 on 2024-12-19, but control sells 81 contracts and variant 1 sells 120. Even with the same configured risk percentage, these are different raw exposures. Raw-contract-price sizing was **not tested**; a pre-specified experiment using it is an optional next step, not a result of this study.

The predecessor's preliminary actual-contract ledger is rejected: it double-delayed variant 2, booked differences between different contracts, and omitted costs from net PnL. Those claims are withdrawn. The failed corrected export in comparison_v2 is also superseded by this completed fresh run; final evidence is at C:\Users\25408\orca\workspaces\commodities_statistical_arb\roll-v2-backtest\data\future\backtest\roll_v2_20261112\comparison\corrected_v3.

## Frozen protocol and conventions

Config `src/config/replication/pdf14_cb_csc_zo_v1.json` is unchanged: 200/50 WFA, entry 2, exit 0.5, stop 4, risk 0.05, 40 calendar-day time stop, half-life filter enabled (20 observations, maximum 15), Johansen 95, $10m per separate pair account, 199 warmup observations, evaluation 2023-11-20 through 2026-04-10, CB/CSC/ZO multipliers 200/20000/50, next paired close execution. No tuning to the PDF or variant outcomes.

`v1_control` is the bytecopy backward-ratio baseline. Variant 1 is a **forward index on the same inherited schedule as the control**; its artifact identifier remains `variant_1_causal_forward_index`, and it compounds held-contract returns from the raw initial anchor. The identifier does not imply a causal executable roll rule. `variant_2_delayed_volume_roll` uses that anchor and the supplied schedule delayed one observed product date. These are fixed-schedule OFFLINE diagnostics; they do not demonstrate live causal contract selection, liquidity or executable size. The inherited schedule is not fully described by a first-crossing rule: R4 found six CB and three ZO switches later than the first volume crossing.

Real ledgers consume R2 `pre_close_contract`, `return_contract`, `after_close_contract`, and `switch_executed` directly. Control derives identical semantics from its actual roll schedule on observed product dates and verifies after-close contracts against its raw-symbol metadata. No extra lag or calendar-day approximation is applied. On every product date: mark existing positions in the OLD contract, exit existing trades in OLD, roll survivors OLD close/NEW open, then open new entries in NEW. Overnight PnL is always a same-contract price change. Product dates between paired dates are processed; daily performance uses the same paired evaluation calendar as native results (592 and 596 dates). Union-date equity is also exported.

**Source-calendar gaps (R4 I5):** the source `continuous_20261105/build_report.json` reports 14 CB, 5 CSC and 0 ZO front `missing_held_contract_dates`. Those dates were dropped from the product calendars, with no forward fill; all variants retain the same observed product calendars. These source omissions are distinct from R4's **zero missing requested pre-close/after-close marks on retained map dates**. PnL spans the retained observations, but dropped dates change signal-bar spacing and the calendar time covered by observation-count windows; zero missing retained marks does not mean a complete source calendar.

Source signal date, signal native timestamp, fill native timestamp and actual fill source date are distinct in `submissions.csv` and `actual_transactions.csv`. For example CBCSC control signals on 2024-12-18 (published/native timestamp 2024-12-19 UTC), fills at the next paired close with actual source date 2024-12-19 and native timestamp 2024-12-20 UTC. Native partial fills are aggregated per leg event; they are never counted as separate spread trades.

## Raw comparison (fractions, USD; no presentation rounding)

Synthetic index returns use adjusted-index fills and native fees. Actual-contract returns use each variant's new native quantities held in raw dated contracts and include explicit roll fees. These are distinct PnL and cost bases: synthetic runs do not pay dated-contract roll transactions. Compare variants within a labeled basis.

| pair | variant | basis | total_return | max_drawdown | sharpe | completed_spread_trades | commissions_usd | net_pnl |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CBCSC | v1_control | native_synthetic_index | -0.032922701999999915 | -0.040924072020265934 | -0.5420791210384928 | 1 | 588.0 | -329227.01999999955 |
| CBCSC | v1_control | actual_dated_contract_including_roll_fees | -0.026004600000000044 | -0.031594815766506246 | -0.5135815574746501 | 1 | 1176.0 | -260045.99999999936 |
| CBCSC | variant_1_causal_forward_index | native_synthetic_index | -0.032994609999999924 | -0.04099120795259925 | -0.5422509694455064 | 1 | 824.0 | -329946.0999999996 |
| CBCSC | variant_1_causal_forward_index | actual_dated_contract_including_roll_fees | -0.03629579999999999 | -0.04354268577839426 | -0.4939472886331966 | 1 | 1648.0 | -362957.99999999907 |
| CBCSC | variant_2_delayed_volume_roll | native_synthetic_index | -0.037546766000000065 | -0.042922884457430754 | -0.7871684018541648 | 1 | 664.0 | -375467.66000000015 |
| CBCSC | variant_2_delayed_volume_roll | actual_dated_contract_including_roll_fees | -0.038663800000000026 | -0.04419295260775469 | -0.7078193261412572 | 1 | 1328.0 | -386637.9999999997 |
| CSCZO | v1_control | native_synthetic_index | -0.038445273999999974 | -0.08387092494046633 | -0.5055681515405854 | 2 | 2240.0 | -384452.7400000002 |
| CSCZO | v1_control | actual_dated_contract_including_roll_fees | -0.03840980000000005 | -0.0852055192048643 | -0.5216637356253596 | 2 | 2688.0 | -384098.00000000047 |
| CSCZO | variant_1_causal_forward_index | native_synthetic_index | -0.038549292999999984 | -0.08390428052742938 | -0.5064674576322712 | 2 | 2456.0 | -385492.9299999997 |
| CSCZO | variant_1_causal_forward_index | actual_dated_contract_including_roll_fees | -0.048967500000000164 | -0.095620807957986 | -0.5366510437407366 | 2 | 3120.0 | -489675.0000000007 |
| CSCZO | variant_2_delayed_volume_roll | native_synthetic_index | -0.040060191999999994 | -0.08483529530468625 | -0.5486428349720307 | 2 | 2464.0 | -400601.9199999999 |
| CSCZO | variant_2_delayed_volume_roll | actual_dated_contract_including_roll_fees | -0.048314599999999985 | -0.09405987080615497 | -0.5579500479548078 | 2 | 4056.0 | -483146.00000000064 |

Real-contract decomposition (entry/exit and both roll sides all charged):

| pair | variant | gross_pnl | trade_fees_usd | roll_fees_usd | commissions_usd | net_pnl | roll_count | max_abs_reconciliation |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CBCSC | v1_control | -258869.99999999936 | 588.0 | 588.0 | 1176.0 | -260045.99999999936 | 2 | 6.402842700481415e-10 |
| CSCZO | v1_control | -381410.00000000047 | 2240.0 | 448.0 | 2688.0 | -384098.00000000047 | 1 | 4.656612873077393e-10 |
| CBCSC | variant_1_causal_forward_index | -361309.99999999907 | 824.0 | 824.0 | 1648.0 | -362957.99999999907 | 2 | 9.313225746154785e-10 |
| CSCZO | variant_1_causal_forward_index | -486555.0000000007 | 2456.0 | 664.0 | 3120.0 | -489675.0000000007 | 1 | 1.1641532182693481e-09 |
| CBCSC | variant_2_delayed_volume_roll | -385309.9999999997 | 664.0 | 664.0 | 1328.0 | -386637.9999999997 | 2 | 2.9103830456733704e-10 |
| CSCZO | variant_2_delayed_volume_roll | -479090.00000000064 | 2464.0 | 1592.0 | 4056.0 | -483146.00000000064 | 3 | 6.402842700481415e-10 |

All variants charge $2 per contract per side. Actual ledgers charge another $2 per side on OLD close and NEW open for surviving rolls. Configured slippage 0.003 is not charged in the frozen native model; the real ledger likewise applies zero slippage. Financing is zero/omitted in both. No realistic cost/executability claim is made. Native price precision/fill deviations and account cent rounding remain native; actual marks are raw dated closes without index-fill precision noise.

## Whole-run gate, beta and candidate decisions

| pair | variant | fits | gate_changes | max_abs_beta_diff | decision_rows | max_abs_z_diff | candidate_changes | outcome_changes | z2_side_changes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CBCSC | variant_1_causal_forward_index | 12 | 0 | 5.6412623337109835e-05 | 791 | 1.8799725171714243e-05 | 0 | 0 | 0 |
| CBCSC | variant_2_delayed_volume_roll | 12 | 0 | 6.1181704057758175 | 791 | 1.3613763025160956 | 24 | 7 | 42 |
| CSCZO | variant_1_causal_forward_index | 12 | 0 | 0.005674658856165138 | 795 | 1.1921942772774585e-05 | 0 | 0 | 0 |
| CSCZO | variant_2_delayed_volume_roll | 12 | 0 | 40.022542807260294 | 795 | 2.043961496427202 | 9 | 18 | 19 |

`full_window_comparison.csv` contains every actual refit with control/variant dates, bar numbers, beta, mu, sigma and gates, including any deferred updates. Every pair/variant has 12 fits and no Johansen gate flips. This is measured across all windows, not inferred from first-window rescaling. `full_decision_comparison.csv` and each pair's `decision_audit.csv` record all paired bars, candidate crossovers, previous/current z, first applicable guard/outcome, half-life state and native signed quantities. Candidate is a threshold crossover diagnostic before guards; an outcome difference can be a changed rejection reason without a trade. Warmup rows have no z or candidate. Native decision methods execute once unchanged; observer hooks read state only, and all six resulting summary metrics and economic fill columns are checked exactly against the predecessor's native standard runs (and control daily equity exactly against R1).

Native statsmodels emitted ComplexWarning (complex-to-real casts) during Johansen estimation; no warnings were suppressed and no estimator was changed. The large delayed-variant beta changes in some nontraded windows should not be interpreted as stable hedge estimates.

## Changed-volume tracing

| variant | product | changed_volume_dates | paired_decision_rows | crossover_rows | action_rows | caps_called |
| --- | --- | --- | --- | --- | --- | --- |
| variant_1_causal_forward_index | CB | 41 | 39 | 1 | 0 | 0 |
| variant_1_causal_forward_index | CSC | 41 | 76 | 4 | 1 | 0 |
| variant_1_causal_forward_index | ZO | 16 | 16 | 0 | 0 | 0 |
| variant_2_delayed_volume_roll | CB | 81 | 77 | 1 | 0 | 0 |
| variant_2_delayed_volume_roll | CSC | 82 | 154 | 6 | 1 | 0 |
| variant_2_delayed_volume_roll | ZO | 32 | 32 | 0 | 0 | 0 |

The changed-date counts include warmup and full input history; paired decision rows include only dates actually processed for that pair. `changed_volume_decisions.json` traces each changed-volume source date to the actual candidate, z, guards, actions and sizes (an empty decision list identifies dates outside the paired processed calendar). Variant 1 has CB 41 / CSC 41 / ZO 16 changed-volume dates: interval-old volume versus control after-close-new volume. Frozen config has no volume cap flag; observed max_volume_participation is zero and no entry-cap call occurs. The native default path does not load these volumes for sizing; therefore these volume differences have no direct decision/quantity effect in this run. Attribution is bounded: no cap-enabled counterfactual was run, input precision also differs, and this does not prove universal level or volume invariance. No volume metadata was swapped or frozen to a different basis.

## Spread episodes and changed trades

| pair | variant | status | control_entry | control_exit | variant_entry | variant_exit | entry_changed | exit_changed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CBCSC | variant_1_causal_forward_index | overlapping_episode | 2024-12-19 | 2025-01-28 | 2024-12-19 | 2025-01-28 | False | False |
| CBCSC | variant_2_delayed_volume_roll | overlapping_episode | 2024-12-19 | 2025-01-28 | 2024-12-20 | 2025-01-29 | True | True |
| CSCZO | variant_1_causal_forward_index | overlapping_episode | 2024-05-22 | 2024-06-12 | 2024-05-22 | 2024-06-12 | False | False |
| CSCZO | variant_1_causal_forward_index | overlapping_episode | 2025-07-14 | 2025-08-06 | 2025-07-14 | 2025-08-06 | False | False |
| CSCZO | variant_2_delayed_volume_roll | overlapping_episode | 2024-05-22 | 2024-06-12 | 2024-05-22 | 2024-06-12 | False | False |
| CSCZO | variant_2_delayed_volume_roll | overlapping_episode | 2025-07-14 | 2025-08-06 | 2025-07-09 | 2025-07-23 | True | True |

Episodes are matched by overlapping entry-to-exit intervals; no episodes are added or removed under this explicitly stated rule. Entry/exit changes above concern spread episodes, whereas `aggregated_leg_event_comparison.csv` separately records matching/left-only/right-only leg events and quantities by named variant. Partial fills and the two variants are not pooled into a fictitious trade count. Variant 1 preserves entry/exit dates and directions but changes sizes; variant 2 shifts dates while preserving the number of episodes. Full native signals, submissions, fills and sizing audits are retained per pair.

Concrete changed trade: CBCSC CSC leg, control SELL 81 versus variant 1 SELL 120 on source date 2024-12-19, both opening CSCG5 at 1.82. Signal is 2024-12-18 in both; lower forward-index prices change integer contract sizing under the same frozen risk formula. Its actual held segments are:

| variant | contract | qty | entry_date | exit_date | entry_price | exit_price | gross_pnl | fees | net_pnl |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| v1_control | CSCG5 | -81.0 | 2024-12-19 | 2025-01-24 | 1.82 | 1.81 | 16200.000000000015 | 324.0 | 15876.000000000015 |
| v1_control | CSCH5 | -81.0 | 2025-01-24 | 2025-01-28 | 1.793 | 1.886 | -150659.99999999994 | 324.0 | -150983.99999999994 |
| variant_1_causal_forward_index | CSCG5 | -120.0 | 2024-12-19 | 2025-01-24 | 1.82 | 1.81 | 24000.000000000022 | 480.0 | 23520.000000000022 |
| variant_1_causal_forward_index | CSCH5 | -120.0 | 2025-01-24 | 2025-01-28 | 1.793 | 1.886 | -223199.99999999994 | 480.0 | -223679.99999999994 |

On 2025-01-24 CSCG5 closes at 1.81 and CSCH5 opens at 1.793: the 0.017 contract price gap is NOT PnL. The CSCH5 exit is 2025-01-28 at 1.886. Native sizing/z detail is in each `sizing_audit.csv`; these segment rows show why subtracting the final CSCH5 exit from the initial CSCG5 entry was wrong. Quantity changes amplify raw exposure even though the synthetic account curves for variant 1 are close to control; neither index PnL nor its fees alone describe that exposure.

## Reconciliation and checks

`control_verification.json` asserts zero differences versus R1 total return, DD, Sharpe, trade count, commissions and final equity; full control daily equity matches exactly. Native observer-equivalence checks compare six regenerated native summaries and economic fills to the inherited standard native runs. All input files are rehashed at the end and must match start-of-run hashes.

`actual_daily_marks.csv`, `actual_transactions.csv`, `actual_segments.csv`, `actual_leg_reconciliation.csv`, `actual_daily_union.csv` and `actual_daily_paired.csv` provide daily, leg, segment, cashflow and equity reconciliation. Gross less ALL trade and roll fees equals net; segment gross equals daily variation margin; segment fees equal transaction fees; ending equity minus initial cash equals net, within asserted 1e-7 USD floating-point tolerance. Actual slippage and financing columns explicitly equal zero. No terminal positions remain.

`ledger_regression_checks.json` executes the production ledger for a held-through Friday roll followed by Tuesday after a holiday, exit-on-roll and entry-on-roll. The old/new closes deliberately differ by 99, so a mistaken price-gap booking fails: expected gross PnL is respectively 8, 2 and 6, with fees 8, 4 and 4. Each variant's `roll_calendar_checks.csv` and execution maps additionally verify all supplied roll days, OLD exits, NEW entries and the next observed product contract across weekend/holiday gaps; actual survivors and their fees are present in transaction/segment files.

## Reproduction and provenance

Base: `5ec476798d4f9bc482eaca2e94a5a51ea444bc37`; R1 accepted doc: `4807b8462511bd706f36bbb80412f16cf78e378b`; R2 accepted lineage: `16542f8bb80b494fa7b079f9b2c84c66d86c9889`; R2b acceptance amendment: `252f0affe09db2ff77af35cf0cc05eeea3046e1a`. No upstream feature code incorporation was needed. Native runner, shared modules and baseline config stay at base unchanged. Code was committed before this final run; only the results documentation is updated after execution.

[R4 independent review](C:/Users/25408/orca/workspaces/commodities_statistical_arb/roll-v2-final-review/doc/replication/roll_v2_review.md), `doc/replication/roll_v2_review.md` at commit `e826b7f589f1fa60a25419ae3604a8dae2961377`, gave a bounded PASS on the R3 results at `41e1a4f3b69204f9b5f5a7e43c5633f5eacb8435`. This is a documentation-only amendment after that reviewed commit, making I1 and I5 explicit and clarifying the inherited-schedule label. Execution remains `0de6791ddc99780fed083025c7ddcd362d10a049` and R2 data lineage remains `16542f8bb80b494fa7b079f9b2c84c66d86c9889`; verified numbers, code, configurations and generated artifacts are unchanged, and no backtest was rerun for this amendment.

```json
{
  "execution_commit": "0de6791ddc99780fed083025c7ddcd362d10a049",
  "script_sha256": "8478e2d85f02000851348d504240ac2bcb98d8a35fb066ebecee923aa7b2fe04",
  "git_dirty": false,
  "dependencies": {
    "numpy": "2.5.4",
    "pandas": "3.1.1",
    "scipy": "1.18.1",
    "statsmodels": "0.15.0",
    "nautilus_trader": "1.231.0"
  }
}
```

Exact command:

```powershell
conda run -n statarb python scripts/run_roll_v2.py --config src/config/replication/pdf14_cb_csc_zo_v1.json --variants-root C:/Users/25408/orca/workspaces/commodities_statistical_arb/roll-v2-data/data/future/backtest/roll_v2_20261112/data_variants_v2 --dated-bars "C:/CU/IEOR 4511/pdf14_collection_work/data/dated_contracts/eligible_dated_contract_bars.csv.gz" --out-dir data/future/backtest/roll_v2_20261112/comparison/corrected_v3 --baseline-dir C:/Users/25408/orca/workspaces/commodities_statistical_arb/roll-v2-baseline/data/future/backtest/roll_v2_20261112/baseline
```

`manifest.json` contains exact full config, input paths/SHA256 (all R2 files, schedules, mapping sources, registry/lineage, dated bars, R1 summary and native verification files), all engine/strategy Python source hashes, code commit, script SHA256, dirty flag, dependency versions and command. `output_hashes.json` hashes all completed output artifacts. R2 derived inputs remain read-only, as do original source prices/dated bars. The predecessor `comparison` outputs and failed `comparison_v2` are preserved separately; do not use their actual PnL or draft claims.

## Unexplained PDF gap and limitations

PDF targets remain unexplained: CB/CSC +2.1%, Sharpe 0.89, DD 0.0%, one 2-day winner; CSC/ZO +5.6%, Sharpe 0.76, DD -2.6%, one 8-day winner. These fixed protocols instead yield losing CB/CSC episodes of roughly 40 days and two CSC/ZO episodes. Nour supplied no original trade dates or additional settings. Calendar/source history (592/596 versus claimed 612), price vendor/roll selection, entry/exit interpretation, Johansen/half-life defaults, return denominator, portfolio interaction and missing financing/monthly 6% DD rule are still unresolved. These runs test only two of fourteen pairs and do not identify the PDF's trades or establish profitability.

Look-ahead bounds: backward adjustment uses future roll factors in historical price levels; that alone is not proof of signal look-ahead, but level-dependent sizing/accounting differs. Fixed schedules are inherited with offline knowledge; live causal selection is unproven. Actual roll/entry close availability and fills at closes are an offline accounting convention, not an executable intraday model. Forward input CSV rounding causes small exported return/fit differences (R2 reported maximum CSC daily-return difference 1.053311e-6); measured z crossings above bound this run only. Universe/eligible-contract selection is fixed with possible survivorship/selection bias, not an independently rebuilt historical universe. Evaluation includes repeated same-sample sensitivity diagnostics: WFA uses trailing IS fits, but no untouched holdout validates this protocol and no IS/OOS-generalization claim is made. Cost omissions, capacity and unstable betas remain material. Few trades do not establish edge.

To repeat the validation, choose a fresh `--out-dir`; completed output directories are intentionally protected against overwrite. The script also requires the preserved predecessor native `summary.json` and `fills.csv` files under `comparison/<variant>/<pair>` for observer-neutrality verification (their exact hashes are in the manifest); their rejected actual-contract files are not consumed. Final execution diagnostics, including the unchanged native estimation warnings, are retained at `data/future/backtest/roll_v2_20261112/corrected_v3_execution.log`.
