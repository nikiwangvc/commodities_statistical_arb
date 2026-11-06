# T7: does unsynchronized leg timing create the PDF's short, profitable trades?

**Verdict: NOT SUPPORTED, on either the same-exchange pairs or the cross-exchange case.**

- **Unsync is everywhere.** Under the native, unsynchronized timing, *every* decision uses a
  stale leg B (100% of decisions on all three pairs).
- **But it gives no short winners.** Unsync gives 4 trades in total: 42d (loss), 22d (loss),
  30d (win) and 16d (loss). None is close to the PDF's 2.0d / 8.0d 100%-win trades.
- **The trades are near-duplicates.** The CB/CSC and CSC/ZO unsync trades overlap the
  synchronized V1 trades, shifted by a few days. Only CT/ZO has an unsync-only trade, and it is a
  16-day stop-loss loser.
- **Unsync does flatter P&L, without creating new trades.** Two things shift P&L: different
  entry and exit dates and same-bar leg-A fills, and non-executable stale fills on leg B
  (below).

## Mechanism found (A04)

- **Leg A arrives first.** At equal timestamps NautilusTrader delivers leg A's bar before leg
  B's (A is added first). Native `LifecycleMixin.on_bar` fires on leg A and reads
  `cache.bar(B)`, which is still B's *previous* bar.
- **B is one bar behind on every decision.** It is 1 bar behind on 1767/1773 evaluation
  decisions. The other 6 (CSC/ZO) are pure calendar gaps.
- **Estimation is lagged too.** The rolling buffer pairs A(t) with B(t−1) throughout, so the
  lag also enters the Johansen/OLS fits, not only the signals.
- **The orders fill at mixed prices.** They are submitted in the same callback. A fills at the
  close that generated the signal (same-bar). B fills at its stale prior close, which is
  non-executable. Example: on 2024-12-16, CSC filled at 2.01706, its 2024-12-13 close; its own
  close that day was 2.036987.
- **The synchronized V1 runner has 0 mismatched decisions by construction.** It calls
  `_on_pair` only when both legs carry the same timestamp, on common dates.

## Results (sync = V1 default runner; unsync = `--runner-mode native_unsync`)

| pair | run | total return | Sharpe | max DD | trades | win rate | eval obs | Johansen pass/fits |
|---|---|---|---|---|---|---|---|---|
| CB/CSC | PDF | +2.1% | 0.89 | 0.0% | 1 | 100% (2.0d) | | |
| CB/CSC | sync | -0.032922701999999915 | -0.5420791210384928 | -0.040924072020265934 | 1 | 0.0 | 592 | 1/12 |
| CB/CSC | unsync | -0.00367189999999995 | -0.057893655949390596 | -0.026711386382285984 | 1 | 0.0 | 592 | 1/12 |
| CSC/ZO | PDF | +5.6% | 0.76 | -2.6% | 1 | 100% (8.0d) | | |
| CSC/ZO | sync | -0.038445273999999974 | -0.5055681515405854 | -0.08387092494046633 | 2 | 0.5 | 596 | 4/12 |
| CSC/ZO | unsync | -0.022650355000000122 | -0.2667635814499277 | -0.08077397797947106 | 2 | 0.5 | 602 | 3/13 |
| CT/ZO | sync | 0.0 | 0.0 | 0.0 | 0 | — | 579 | 0/12 |
| CT/ZO | unsync | -0.05791123499999995 | -1.129004456843284 | -0.06609738174785462 | 1 | 0.0 | 579 | 2/12 |

How to read the mismatch columns below:

- "Mismatched" means the cached B timestamp ≠ the A timestamp.
- "B pending" means B has a bar at A's timestamp that has not been delivered yet.
- "No B bar" means B has no bar at that timestamp (calendar gap).
- Ages are counts of decisions by stale-B age in calendar days. The 3-day bucket is
  Monday-on-Friday.

| pair | unsync eval decisions | mismatched | B pending (1 bar behind) | no B bar | stale-B age, days: count | dates only in A / only in B (eval) |
|---|---|---|---|---|---|---|
| CB/CSC | 592 | 592 | 592 | 0 | 1:468, 2:5, 3:104, 4:12, 5:3 | 0 / 10 |
| CSC/ZO | 602 | 602 | 596 | 6 | 1:466, 2:7, 3:113, 4:16 | 6 / 3 |
| CT/ZO | 579 | 579 | 579 | 0 | 1:450, 2:10, 3:104, 4:15 | 0 / 20 |

Each trade below is shown with:

- its entry and exit fill source dates;
- its hold, as calendar days / observations;
- its exit reason and net P&L in USD (native, after commissions).

For unsync trades there are two more columns. "Stale-fill gain" is the P&L from filling at the
fill price rather than at each leg's own close for that date; it is non-zero only on stale leg-B
fills. "At own closes" is net P&L minus that gain.

| pair | run | entry signal → fill | exit fill | hold | exit | P&L | entry on mismatched bar? (B age) | stale-fill gain | at own closes | overlaps a sync trade? |
|---|---|---|---|---|---|---|---|---|---|---|
| CB/CSC | sync | 2024-12-18 → 12-19 | 2025-01-28 | 40d/25 | max_holding | -329227.02 | no | | | |
| CB/CSC | unsync | 2024-12-16 → 12-16 | 2025-01-27 | 42d/27 | max_holding | -36719.0 | yes (3d) | +57081.65 | -93800.65 | yes |
| CSC/ZO | sync | 2024-05-21 → 05-22 | 2024-06-12 | 21d/14 | stop_loss | -620389.66 | no | | | |
| CSC/ZO | sync | 2025-07-11 → 07-14 | 2025-08-06 | 23d/17 | exit | 235936.92 | no | | | |
| CSC/ZO | unsync | 2024-05-21 → 05-21 | 2024-06-12 | 22d/15 | stop_loss | -589967.22 | yes (1d) | +17869.63 | -607836.85 | yes |
| CSC/ZO | unsync | 2025-07-21 → 07-21 | 2025-08-20 | 30d/22 | exit | 363463.67 | yes (3d) | +74232.77 | 289230.9 | yes |
| CT/ZO | unsync | 2024-01-29 → 01-29 | 2024-02-14 | 16d/12 | stop_loss | -579112.35 | yes (3d) | +29933.5 | -609045.85 | **no (unsync-only)** |

**Trades that appear only under unsync.**

- CT/ZO 2024-01-29 (a 16-day stop-loss loser). Johansen passes 2/12 fits under unsync and 0/12
  under sync, so the lagged B changes the cointegration gate.
- On CB/CSC and CSC/ZO, every unsync trade overlaps a sync trade. They are the same episodes,
  entered 1–3 days earlier (CB/CSC, CSC/ZO trade 1) or 7 days later (CSC/ZO trade 2).

**Stale fills always gain.** The stale-fill gain is positive on all 4 unsync trades. On CB/CSC
it explains 57081.65 of the 292508.02 improvement (-329227.02 → -36719.0). The rest comes from
the different entry and exit dates and fill prices. But the gain is a non-executable fill
artefact, and 4 trades is not evidence of a systematic edge.

**Cross-exchange.** CT (ICE US) / ZO (CBOT) has the largest calendar difference: 20 ZO-only
evaluation dates. Even so, the stale age profile matches the same-exchange pairs, because the
one-bar delivery-order lag dominates, and the result is still a long, losing trade.

## Not tested / caveats

- **A08 (IB `stitcher_ratio.py`, read only).** The contract-level "today's price vs
  yesterday's contract at a roll" path was not exercised. All inputs are the T1 offline
  Databento builds.
- **Reversed leg order not run.** Delivering B before A would leave only the calendar
  mismatches: 10 / 9 / 20 dates.
- **End of sample.** Unsync keeps the synchronized end-of-sample protocol: no forced
  `end_of_backtest` exit, open positions marked. None were open at the end.
- **Equity marking.** Unsync equity is marked on leg A's dates at each leg's latest close.
- **Not a PDF row.** CT/ZO is not one of the PDF's rows. It uses the V1 rules only.

## Commands and configs

Python `C:\Users\25408\miniconda3\envs\statarb\python.exe`. Outputs (gitignored) are in
`data/future/backtest/time_sync_20261105/`.

- **Runs.** All runs are at commit 62b9aef with `git_dirty: false`, except `v1_before`, which
  ran at 3a4d9da, before the change.
- **Configs.**
  - `pdf14_cb_csc_zo_v1.json`: sha256 335bc44d5c9a…, CB 200 / CSC 20000 / ZO 50.
  - `time_sync_ct_zo_v1.json`: sha256 e174750ecbc3…, the same V1 params; CT 500 / ZO 50.
- **CT point value.** From `definition_cb718ba9226ebd4d.csv.gz`: exchange IFUS, currency USX,
  50000 lb × 0.01 USD/cent = 500. That matches `multipliers.csv`; `universe_future.json` says
  50000 (100× too high), and was not edited.

```
# default equivalence: runner before (3a4d9da) vs after (62b9aef)
python scripts/replicate_pairs.py --prices-dir "C:/CU/IEOR 4511/pdf14_collection_work/continuous_20261105" --config src/config/replication/pdf14_cb_csc_zo_v1.json --out-dir <out>/v1_before   # at 3a4d9da
python scripts/replicate_pairs.py ... same ... --out-dir <out>/v1_after
python scripts/compare_replication_outputs.py <out>/v1_before <out>/v1_after          # 27 files: ALL_EQUIVALENT
python scripts/replicate_pairs.py ... same ... --runner-mode native_unsync --out-dir <out>/v1_native_unsync
# CT build (T1 builder unchanged; SYMS widened at call time; CB/CSC/ZO outputs byte-identical to continuous_20261105)
python -c "import src.data_prep.build_continuous_databento as b; from pathlib import Path; b.SYMS=['CB','CSC','ZO','CT']; b.build(Path(r'C:\CU\IEOR 4511\pdf14_collection_work'), Path(r'C:\CU\IEOR 4511\pdf14_collection_work\continuous_20261105_ct'))"
python scripts/replicate_pairs.py --prices-dir "C:/CU/IEOR 4511/pdf14_collection_work/continuous_20261105_ct" --config src/config/replication/time_sync_ct_zo_v1.json --out-dir <out>/ctzo_sync
python scripts/replicate_pairs.py ... same ... --runner-mode native_unsync --out-dir <out>/ctzo_native_unsync
python doc/replication/time_sync_aggregate.py <out>
```
