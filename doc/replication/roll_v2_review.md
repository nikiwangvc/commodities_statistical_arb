# R4 independent review: roll-convention sensitivity (R2 data, R3 backtests)

Reviewer: R4 (Claude, dispatched worker; did not author R2 or R3). Review date 2026-11-13.
Scope: CB/CSC and CSC/ZO only. This is an offline roll-sensitivity diagnostic. It is not an
exact replication of the PDF and makes no profitability claim. Nour has supplied no original
trade dates or additional settings.

## Verdict

**PASS, bounded.** The R3 numbers are fit to present as an offline fixed-schedule
roll-sensitivity diagnostic.

- I found no computational defect, no use of future roll information or prices in the
  ledgers, no old-signal ledger with fixed quantities presented as a refit, and no change
  to main.
- Every headline actual-contract number in `doc/replication/roll_v2_results.md` @41e1a4f
  matches my independent recomputation to within 2.3e-10 USD. The synthetic numbers match
  the raw `summary.json` files exactly.
- One **material interpretation caveat** (I1 below) must go with any comparison of
  actual-contract returns across variants. A few minor documentation and wording issues
  (I2–I5) do not change any number.
- The experiment is **not** validated as replication, as edge or as an executable return.

## Reviewed objects

| item | value |
| --- | --- |
| base | `5ec476798d4f9bc482eaca2e94a5a51ea444bc37` |
| R1 baseline doc | `4807b8462511bd706f36bbb80412f16cf78e378b` (artifacts `roll-v2-baseline/data/future/backtest/roll_v2_20261112/baseline`) |
| R2 data commit | `16542f8bb80b494fa7b079f9b2c84c66d86c9889` (builder `d08b187…`), artifacts `C:/Users/25408/orca/workspaces/commodities_statistical_arb/roll-v2-data/data/future/backtest/roll_v2_20261112/data_variants_v2` |
| R3 doc commit | `41e1a4f3b69204f9b5f5a7e43c5633f5eacb8435`; execution commit `0de6791ddc99780fed083025c7ddcd362d10a049` (`git diff 0de6791 41e1a4f -- scripts/` is empty) |
| R3 artifacts | `C:/Users/25408/orca/workspaces/commodities_statistical_arb/roll-v2-backtest/data/future/backtest/roll_v2_20261112/comparison/corrected_v3` |
| not audited | stale `comparison/` actual PnL and `comparison_v2`, which were withdrawn |
| environment | `conda run -n statarb python`; numpy 2.5.4, pandas 3.1.1, scipy 1.18.1, statsmodels 0.15.0, nautilus_trader 1.231.0 (from the R3 manifest, same env) |
| dated bars sha256 | `5841d7778e4d07105eebb14d1ba02876c41187ffe2d05bfe52285c7383bf7c3e` |

## Checks performed and evidence

### 1. Main and scope are untouched — PASS
- The main checkout `C:/Users/25408/orca/commodities_statistical_arb` is at `ccdbea1` and
  `git status --porcelain` is empty. Its last commit is dated 2026-11-05, before R1–R3.
- `git diff --stat 5ec4767 16542f8` touches only `doc/replication/roll_v2_protocol.md` and
  `scripts/build_roll_variants.py`.
- `git diff --stat 5ec4767 41e1a4f` touches only `doc/replication/roll_v2_results.md` and
  `scripts/run_roll_v2.py`.
- `run_roll_v2.py:564-565` asserts empty `ab_flags`, `fill_timing=d1`, and no diff against
  the base in `scripts/replicate_pairs.py`, `src/engine`, `src/strategies` or the config.

### 2. Provenance hashes — PASS (independently rehashed)
- All **64/64** manifest input hashes match.
- All **43/43** engine/strategy source hashes match.
- All **179/179** `output_hashes.json` entries match.
- The manifest has `git_dirty=false` and commit `0de6791`.
- The script sha256 `8478e2d8…` matches `roll-v2-backtest/scripts/run_roll_v2.py` on disk.
  `git show` gives a different hash only because of the LF/CRLF checkout (`core.autocrlf=true`).
- The command recorded in the manifest is the same as the one in the results doc.

### 3. R2 information timeline — PASS, with wording caveats I2–I4
- **Variant 1 index recursion.** For every date, I rebuilt
  P_fwd(t)/P_fwd(t-1) from raw dated closes of `pre_close_contract`. The maximum absolute
  return difference is CB 6.8e-9, CSC 7.5e-7 and ZO 3.6e-9; the CSC figure is 6-decimal
  serialization noise.
- **Variant 2 index recursion.** Same check: CB 7.1e-9, CSC 7.3e-7, ZO 3.5e-9.
- **Anchor.** Both variants are anchored to a raw close on the first date, so the levels
  carry no future roll ratio.
- **Variant 1 switch dates** equal the control switch dates for all products: CB 41,
  CSC 41 and ZO 16. My diff detects CSC as 40 only because the first CSC roll falls on
  2023-01-03, the first sample date and inside warmup.
- **Variant 2 switch dates.** Every variant 2 switch date equals the **next observed product
  date** after the control roll. This holds for all CB and ZO rolls, and for CSC apart from
  that first-date roll. There is no extra lag and no calendar-day approximation. For example,
  CSC rolls 2025-01-24 (Fri) in the control and 2025-01-27 (Mon) in variant 2. CB rolls
  2025-01-06 in the control and 2025-01-07 in variant 2. Both are visible in the CBCSC
  `actual_transactions.csv` of each variant.
- **Roll trigger causality.** On every one of the 98 front rolls, the volume crossover
  V_new(T) > V_old(T) > 0 holds on bar T itself, using dated-bar volume.
  - So no roll is triggered by information from after T.
  - For 6 CB rolls (2023-02-03, 2023-06-30, 2023-12-29, 2025-02-28, 2025-04-04, 2025-09-05)
    and 3 ZO rolls (2023-07-17, 2024-07-15, 2025-07-14), the crossover was already true on
    the previous product date. The inherited schedule therefore rolls *later* than a pure
    first-crossing rule, which is not look-ahead but means the stated rule is not the
    complete builder logic (I4).
- **Missing prices.** I looked up raw prices for the pre-close and after-close contracts on
  every map date of every variant: **0 missing lookups** for all products. The product
  calendars of the variants are identical to the control.

### 4. R3 ledger mechanics — PASS (code read, then recomputed independently)
Code, citing `run_roll_v2.py` @41e1a4f:
- Each day, the open position is marked in its own contract and asserted equal to
  `pre_close_contract` (line 203).
- Existing trades exit in OLD before any roll (line 212 onward).
- Survivors roll at the execution close, booking OLD close and NEW open, with the mark reset
  to NEW (lines 222-227).
- New entries are opened in `after_close_contract` (line 234).
- All fees go into daily equity (line 238).
- Partial native fills are aggregated by source date, instrument and side, with quantities
  and fees asserted against `submissions.csv` (lines 156-167).

Independent recomputation (my script `r4_recompute.py`, appendix A) deliberately uses a
different method:
- Position = cumulative native fills after the close of the fill source date.
- Contract = R2 `after_close_contract`, or `raw_symbol` for the control.
- Variation margin = q_prev·mult·(P[c_prev,d] − P[c_prev,prev]).
- Fees = $2 on every native fill, plus 2·$2·|q| whenever a carried position changes contract.
- Metrics are computed on the native paired calendar.

| run | my net_pnl | R3 net_pnl | diff | my TR | my MDD | my Sharpe − R3 | rolls (my / R3 roll fees) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CBCSC control | -260045.99999999936 | -260045.99999999936 | 0 | -0.026004600000000044 | -0.031594815766506246 | 1.3e-15 | 2 / 588 |
| CBCSC variant1 | -362957.9999999993 | -362957.99999999907 | -2.3e-10 | -0.03629579999999999 | -0.04354268577839426 | -7.1e-15 | 2 / 824 |
| CBCSC variant2 | -386637.9999999997 | -386637.9999999997 | 0 | -0.038663800000000026 | -0.04419295260775469 | 0 | 2 / 664 |
| CSCZO control | -384098.00000000047 | -384098.00000000047 | 0 | -0.03840980000000005 | -0.0852055192048643 | 0 | 1 / 448 |
| CSCZO variant1 | -489675.0000000006 | -489675.0000000007 | 1.2e-10 | -0.04896750000000005 | -0.095620807957986 | 1.8e-15 | 1 / 664 |
| CSCZO variant2 | -483146.0000000006 | -483146.00000000064 | 5.8e-11 | -0.048314599999999985 | -0.09405987080615497 | 3.3e-16 | 3 / 1592 |

Calendars have 592 (CB/CSC) and 596 (CSC/ZO) paired dates in every variant.

Spot checks:
- **CBCSC CSC leg, control.** SELL 81 CSCG5 at 1.82 (2024-12-19). The roll on 2025-01-24
  books CSCG5 1.81 and CSCH5 1.793. The exit is at 1.886 (2025-01-28).
- **CBCSC CSC leg, variant 1.** The same dates and prices with qty 120.
- **Price gap.** The 0.017 G5/H5 gap is not booked: it would show up as a net mismatch in
  the table above, and there is none.
- **Variant 2.** Signal 2024-12-19 versus the control's 2024-12-18; entry 2024-12-20;
  exit 2025-01-29; CB 78 / CSC 88.
- **Fill prices.** Every native fill price equals the variant's synthetic close on the fill
  source date to within 1.0e-6 (precision noise). Fills therefore sit at the next paired
  close after the signal, on the variant's own data.

### 5. Fresh native refits and observer neutrality — PASS (independent pure-native rerun)
- I ran unmodified `scripts.replicate_pairs.run_pair` from my base worktree, without the
  R3 observer, on variant 1 CBCSC and variant 2 CSCZO. The output went to the scratchpad
  folder `native_rerun/`.
- Both runs gave identical `summary.json` dicts (zero differing keys) and equal economic
  fill columns and `daily_equity.csv`. Total returns were -0.032994609999999924 and
  -0.040060191999999994.
- Quantities differ by variant (control CB 66 / CSC 81; variant 1 86 / 120; variant 2
  78 / 88; from `sizing_audit.csv`), so these are refits, not the old signals carried over
  at fixed size.
- The synthetic rows of the results table equal each run's raw `summary.json`, and the
  control equals R1 exactly: -0.032922701999999915 and -0.038445273999999974.

### 6. Gates, candidates and volume claims — PASS
- From `full_window_comparison.csv`: 12 fits per pair/variant, 0 `gate_changed`, 0
  window-date mismatches.
- Johansen passing fits are CBCSC 1/1 and CSCZO 4/4 (control/variant).
- The maximum |beta diff| is 5.6e-5 / 6.118 (CBCSC variant 1 / variant 2) and
  0.0057 / 40.02 (CSCZO variant 1 / variant 2).
- The outcome counts in `decision_audit.csv` are identical between control and variant 1
  for both pairs, and differ for variant 2.
- **Volume.** `loader.py:251` builds native bars with zero volume. Volumes are read only
  when `max_volume_participation > 0` (`replicate_pairs.py:824`), and the config has no
  `ab_flags`. 0 cap calls were observed in all 6 decision audits. So the 41/41/16
  changed-volume dates in R2 have **no direct effect** in this config; this does not
  establish invariance once caps are enabled.

### 7. Comparability and disclosures — PASS, except I1
These are the same across all variants:
- Strategy settings, the config, and the $10m per pair account.
- The 2023-11-20 to 2026-04-10 evaluation window.
- $2 per contract per side.
- Zero slippage, which is configured at 0.003 but not applied; R1 `summary.json` records
  this as `configured_slippage_applied=false`.
- Zero financing.

Other points:
- The actual basis also charges roll fees, and the synthetic basis does not. R3 labels the
  two bases separately.
- Source signal date, native signal timestamp, fill timestamp and actual fill source date
  are distinct columns in `submissions.csv` and `actual_transactions.csv`.
- The sample-size limits (1 and 2 episodes) and the unresolved PDF gap are stated in
  `roll_v2_results.md` lines 3 and 134-140.

## Issues

**I1 (material interpretation caveat, not a computational defect).** Comparisons of
actual-contract returns between control and variant 1 measure an artifact of how positions
are sized, not the quality of a roll convention.
- Native sizing uses the *synthetic index* price, and neither index equals the traded raw
  contract.
- On the 2024-12-18 signal, CSC raw was ≈1.82. The control index was 1.99824 and the
  variant 1 index 1.351813. CB index levels were 382.54 and 293.82 respectively, against a
  raw price of 263.5 on fill.
- The intended notionals (≈$5.05m / $3.24m) are identical across the two variants. Held in
  raw contracts, however:
  - The control holds CB $3.48m / CSC $2.95m.
  - Variant 1 holds CB $4.53m / CSC $4.37m.
  - The CSC leg is therefore 35% over-sized in variant 1 and 9% under-sized in the control,
    and the hedge ratio is distorted in both.
- The forward index's gap from the raw price grows with accumulated roll yield since its
  arbitrary 2023-01-03 anchor.
- Consequences:
  - The worse actual-basis variant 1 results (CBCSC -3.63% vs -2.60%; CSCZO -4.90% vs
    -3.84%) must **not** be read as evidence that one convention is better.
  - Within one variant, the actual and synthetic bases also differ because of this
    mismatch.
  - A sizing rule based on raw front-contract prices would be the executable reference; it
    was not run, and I did not run it (that would be new work, not review).
- R3 discloses the changes in quantity (results doc lines 88 and 98) but does not state this
  conclusion; it must be included in the meeting conclusion.

**I2 (minor R2 documentation error).**
- `roll_v2_protocol.md` @16542f8 line 79 states the CSC anchor is 1.883 (CSCG3). The data
  file `variant_1_causal_forward_index/CSC.csv` (and variant 2) actually starts at
  **1.943**, the CSCF3 close.
- The cause is that the 2023-01-03 row is a switch date with pre-close contract CSCF3.
- Returns are unaffected. The CSC level, and so CSC sizing in variants 1 and 2, is about
  3.2% higher than the doc implies. This is not tuned and falls before evaluation, but the
  doc should be corrected.

**I3 (naming).** Variant 1 is called "causal", but only its *level anchor* is causal.
- Its roll executes at the close of the same bar T whose full-day volume triggers it.
- The R2 timeline table (lines 124-126) shows the same instant for "known at" and
  "executed at".
- Variant 2 is the version that actually lags the decision. Slides should describe variant 1
  as "a forward index on the same schedule as the control", not as more causal.

**I4 (minor).** The inherited schedule is not fully described by a first-crossing rule
(9 rolls lag the first crossing; see §3). The direction is conservative and the schedule is
inherited offline knowledge, which R2 and R3 already disclose.

**I5 (minor disclosure gap).**
- The source `continuous_20261105/build_report.json` reports 14 CB and 5 CSC front
  `missing_held_contract_dates` (0 for ZO). These dates are dropped from the product
  calendar rather than filled.
- R2 keeps `missing_dates_audit.csv`, but R3 mentions only the 592/596-versus-612 calendar
  gap.
- PnL telescopes across the gaps, so ledgers are unaffected, but signal-bar spacing is.

Already-accepted bounds, which still apply:
- The roll schedule and eligible universe are fixed offline, with possible survivorship or
  selection bias. Live causal selection is unproven.
- Fills at UTC daily-bar closes are an accounting convention, not an executable model.
- This is a repeated same-sample sensitivity study with no untouched holdout, so no IS/OOS
  generalization claim can be made.
- Betas are unstable (up to 40 in variant 2 CSC/ZO, in windows without trades).
- Slippage, financing, capacity and the monthly 6% drawdown rule are omitted.
- There are only 1–2 episodes per pair, and the PDF gap remains unexplained.

## Meeting conclusion (defensible wording)

> We tested whether the roll convention explains our gap to the PDF on CB/CSC and CSC/ZO.
>
> Changing only the price level (backward-adjusted versus a forward index, on the same roll
> dates) leaves every gate, z-crossing and trade date unchanged, though it does change
> contract sizes. Delaying each roll by one observed trading day moves trade dates by 1–5
> days and shifts the z-scores. The Johansen gates do not change, and there are still 1 and
> 2 trades.
>
> All six fresh walk-forward runs lose money on both the synthetic-index and the
> real-dated-contract basis (roll fees included; slippage and financing excluded):
> - CB/CSC: −2.6% to −3.9%.
> - CSC/ZO: −3.8% to −4.9%.
>
> Differences in the real-contract results between variants largely reflect sizing on
> synthetic index prices rather than a better roll method. With 1–2 trades per pair, the
> roll convention does not explain the PDF's profitable trades, and these results neither
> show edge nor single out a preferred convention.

## Remaining work (not done by R4)
- Optional: a variant that sizes on raw front-contract prices, to remove I1. Pre-register it;
  do not tune it to the PDF.
- Correct the CSC anchor value in the R2 protocol doc (I2), and use the I3 naming in slides.
- The PDF gap is still unresolved: trade dates, data vendor/calendar, entry/exit and
  Johansen/half-life interpretation, the return denominator, and the other 12 pairs.

## Appendix A: reproduction of R4 checks
All scripts are in the R4 session scratchpad and are not tracked:
`C:/Users/25408/AppData/Local/Temp/claude/147cd791f51d77ae/8c6b2250-836d-4525-88a7-57c6e506486c/scratchpad/`.
All inputs were read-only, and all were run as
`conda run -n statarb python -I <script>`.

| script | sha256 | purpose |
| --- | --- | --- |
| `r4_recompute.py <out.json>` | `810ba2830a63912ea2dfd8fdf421acf3dc5ad50e5c4094d67491c289a5885225` | independent ledger, timing, crossover and missing-price checks |
| `r4_checks.py` | `a8ffd4acc11be268405e5168cd09f3e44b46a1f88142512addc971c010918839` | manifest, code and output rehash; summaries; index levels |
| `r4_native.py <dir>` | `b3a0dc5b8874f196e2147752e9ef9394f143ad4d95bad2c5ed878a8b3caa758e` | pure-native rerun of variant 1 CBCSC and variant 2 CSCZO |
| `r4_index.py` | `65828fbd26ebb1a3a3707c6d88365fb7822a075def70d6c8ebfdca109be4f919` | forward-index recursion against raw closes; episodes |
| `r4_dec.py` | `5bcd4eb5c38c1cd6efc4170497fc3da03d80ece7a74581d0df262cc3b9a0ad52` | gate, decision, sizing and transaction aggregation |

`r4_recompute_out.json` sha256 is
`7097e109c1ffa2a035443dd62156211a24a8a07f55bb1250da79f1b53b5c10d0`. It also records the
sha256 of every map and fill file used.
