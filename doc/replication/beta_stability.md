# CB/CSC and CSC/ZO: beta / sigma / half-life stability of the V1 fits (T6)

Post-hoc and read-only. `scripts/beta_stability_diagnostic.py` rebuilds every V1 walk-forward fit
from the same input prices with the repo's own estimator (`run_johansen_test`, spread =
log A − beta·log B, `johansen_cv` 95, 200-bar window). **All 24 refits reproduce V1's
`estimation_audit.csv` beta and sigma exactly** (rtol 1e-12). Numbers are copied unrounded from
the script's CSV outputs, except trace statistics and half-lives, which the repo rounds itself
(4 and 2 decimals).

## Conclusion

- **CSC/ZO beta is unstable across windows.** Over the 12 fits it ranges from 0.737852955037686 to
  50.72227274982223, and sigma ranges from 0.05009184718135399 to 4.157205445925169. The
  in-sample half-life ranges from 9.14 to 58.4 days. CB/CSC is also unstable (beta
  0.3461127008336764 to 12.526791402290392). However, its **only traded fit** (2024-11-21, beta
  0.6468126160454744) is stable: windows that end up to 10 bars earlier or later give
  0.6294028663224719–1.0455132700770782, and Johansen passes in 20 of 21 of them.
- **The trade-2 beta 18.316808354986 is a local outlier.** Windows that end up to 10 bars
  earlier or later give 2.1505524760572317–61.7996097458074 (median 3.2783797749465196). Every
  window ending 2025-06-13..2025-06-25 gives 2.406688427967338–2.7350884383218514.
  - It is the largest of the four Johansen-passing CSC/ZO fits; the next is 5.6042038363125775.
  - Against all 12 CSC/ZO fits its robust z of log beta is only 1.4020242417465947 (rank 3 of 12),
    because the two Johansen-failing fits 50.72227274982223 and 22.76174081230532 are larger.
  - The estimate is knife-edge. The eigenvector is [0.991025, −18.152415] and OLS beta is
    0.3927615091776577. The beta·log ZO term carries 1.0405684361376488 of the spread variance,
    so the "spread" is essentially −18.3 × log ZO.
- **It is linked to a ZO roll and price jump at the very end of the training window.**
  - The ZO front rolled ZON5→ZOU5 on 2025-06-27, 1 bar before the window end (2025-06-30).
  - The adjusted roll-day log return is 0.05266128278951186. That is the expiring ZON5's own
    move (365.25→385.00 on 27 contracts). The contract rolled into, ZOU5, moved only
    0.031054012631901842. On 2025-06-30 ZO rose again (ZOU5 359.75→373.75).
  - Beta moves from 2.6725306273304317 (window ending 2025-06-25) to 3.562577369887914 (06-26),
    4.6548913036827795 (06-27), 18.316808354986 (06-30) and 61.7996097458074 (07-01).
  - If roll-day returns use the new contract's own return, beta is 6.3912038817125145 and sigma
    0.3536612800449126 (Johansen still passes, trace 23.983). Zeroing the 3 largest moves of each
    leg gives 3.3883168337818814.
  - CSC is not involved: its last roll is 23 bars before the window end, with a log return of
    0.008489342728090583 (`rolls_in_window.csv`).
- **Consequence for trade 2.** 6 CSC against 224 ZO is effectively an outright ZO short. In
  T4's same-qty ledger, the ZOZ5 leg makes 234304.0 of the trade's 237280.0. The trade's profit
  is ZO direction, not spread mean reversion.
- **Side finding (roll convention, diagnostic only).** With roll-consistent returns, the CSC/ZO
  2025-09-10 window flips from Johansen-fail (trace 14.3704) to pass (16.7387, cv_95 15.4943).
  That window holds the T5 CSC/ZO near-miss trade (2025-10-31 signal). This is a refit only:
  no backtest was run on roll-consistent prices.

## Per-window fits (V1, `windows.csv`)

beta, sigma: V1 values (= refit). IS HL: half-life of the 200-bar in-sample spread. 20d HL: the
rolling 20-day half-life used by the filter, at the fit bar. ±10 range: beta over windows that
end up to 10 bars earlier or later. Roll-consistent: refit with roll-day returns replaced by the
new contract's return.

| pair | fit | beta | sigma | IS HL | 20d HL | trace | Johansen | ±10 beta min / median / max | roll-consistent beta | V1 signal |
|---|---|---|---|---|---|---|---|---|---|---|
| CB/CSC | 2023-11-20 | 1.3020460105458576 | 0.18793962843273007 | 350.91 | 1.69 | 3.5298 | fail | 1.25244325735551 / 1.4885849529070754 / 1.7590466856504792 (11 windows) | 1.2692292060384325 | |
| CB/CSC | 2024-02-06 | 2.298208085297061 | 0.2857641440413677 | 61.54 | 2.17 | 5.3996 | fail | 1.182010193526157 / 1.912278683339608 / 2.3104528085380975 | 2.4696937026122967 | |
| CB/CSC | 2024-04-19 | 0.9897420479051724 | 0.1697319858958566 | 133.3 | 7.12 | 8.8462 | fail | 0.9362474028530429 / 1.004480121347552 / 1.129837630724418 | 1.094008107171445 | |
| CB/CSC | 2024-07-02 | 0.839758939441974 | 0.10893418952046469 | 23.17 | 6.26 | 9.3842 | fail | 0.20551909049625244 / 0.6581297664160731 / 1.2174948805655519 | 0.7531961528353989 | |
| CB/CSC | 2024-09-12 | 0.5359700602409362 | 0.05849193680259054 | 19.53 | n/a | 11.7094 | fail | 0.5359700602409362 / 0.8641862734597062 / 12.828609934186296 | 0.35930970796133777 | |
| CB/CSC | **2024-11-21** | 0.6468126160454744 | 0.049673608176315505 | 25.46 | 1.93 | 18.2845 | pass | 0.6294028663224719 / 0.7158238254741067 / 1.0455132700770782 | 0.6195196366163113 | 2024-12-18 (66/81) |
| CB/CSC | 2025-02-06 | 1.306111968071633 | 0.06438826839668554 | 12.19 | 13.85 | 13.4428 | fail | 1.1143277520706185 / 1.3112506394703172 / 1.450360584794455 | 1.3306731665838993 | |
| CB/CSC | 2025-04-23 | 1.8214003269443155 | 0.0849738419218897 | 13.51 | 11.63 | 8.5756 | fail | 1.5145408577020718 / 1.7909040707327863 / 2.1966874479211635 | 1.7878787355037296 | |
| CB/CSC | 2025-07-07 | 0.3461127008336764 | 0.07449557100132673 | 36.5 | 3.5 | 14.0514 | fail | 0.005599617620454102 / 0.3808164299958768 / 7.328518740002155 | 0.4476201702565616 | |
| CB/CSC | 2025-09-16 | 12.526791402290392 | 0.6211824627678287 | 20.37 | 11.27 | 15.0501 | fail | 3.5680719250754125 / 10.61707889079499 / 187.07818562879294 | 8.325371717605705 | |
| CB/CSC | 2025-11-25 | 5.78546589228574 | 0.2756022972554501 | 21.51 | 18.25 | 10.0325 | fail | 4.106996250443429 / 4.9810240443092635 / 6.152474158451232 | 5.689973096135176 | |
| CB/CSC | 2026-02-10 | 3.665502414710035 | 0.15080427930707155 | 13.21 | 1.93 | 6.4839 | fail | 3.3470560924139408 / 3.638765522587672 / 3.9395688364576458 | 3.3252239367745893 | |
| CSC/ZO | 2023-11-20 | 2.8497656380631833 | 0.34995230186375104 | 58.4 | 9.75 | 6.2946 | fail | 2.4183506715698804 / 4.228537207187206 / 9.663956149012712 (11 windows) | 2.107850657140841 | |
| CSC/ZO | 2024-02-05 | 0.7732541318689936 | 0.1048877750798315 | 21.15 | 1.95 | 12.039 | fail | 0.7732541318689936 / 0.8916755769685268 / 1.546447049191989 | 0.7562362285688646 | |
| CSC/ZO | **2024-04-17** | 0.737852955037686 | 0.05009184718135399 | 9.14 | 6.08 | 17.6155 | pass | 0.7166617980332389 / 0.7393347651655127 / 0.7936765555917077 | 0.7128172234086709 | 2024-05-21 (112/218) |
| CSC/ZO | 2024-06-28 | 4.61785080910872 | 0.38295673228363125 | 14.5 | 4.83 | 16.4463 | pass | 2.0645430730778362 / 4.1349451767100875 / 115.60615005922416 | 10.936518495416543 | |
| CSC/ZO | 2024-09-10 | 3.5899686072708024 | 0.2918969591720087 | 22.33 | n/a | 9.0903 | fail | 1.6303755973340408 / 3.49002913737994 / 6.367654868666953 | 4.6042541259560705 | |
| CSC/ZO | 2024-11-19 | 50.72227274982223 | 4.157205445925169 | 26.84 | 10.1 | 6.9125 | fail | 1.2178927122220822 / 15.429930284621047 / 68.0994022458714 | 14.95163249438358 | |
| CSC/ZO | 2025-02-04 | 22.76174081230532 | 1.918283545181797 | 24.68 | 3.9 | 7.9992 | fail | 0.8365311555139938 / 3.2403811477098343 / 34.44612356340085 | 233.61495524973535 | |
| CSC/ZO | 2025-04-16 | 5.6042038363125775 | 0.415215623418244 | 17.34 | 3.53 | 16.7086 | pass | 2.3350751345176417 / 5.152449414551909 / 10.718067289966076 | 5.4696509199838195 | |
| CSC/ZO | **2025-06-30** | 18.316808354986 | 1.0588055945642492 | 14.14 | 3.41 | 21.7578 | pass | 2.1505524760572317 / 3.2783797749465196 / 61.7996097458074 | 6.3912038817125145 | 2025-07-11 (6/224) |
| CSC/ZO | 2025-09-10 | 6.766287133772154 | 0.4094256089072895 | 15.57 | 2.71 | 14.3704 | fail | 1.3794694446483584 / 3.5010530906139152 / 1496.2478153898362 | 5.090605620541462 (pass) | |
| CSC/ZO | 2025-11-19 | 1.639077113661395 | 0.10696999774885135 | 18.16 | 9.89 | 9.2246 | fail | 1.1714070190980823 / 1.4613611798596255 / 1.6805197009462964 | 1.2341359419573468 | |
| CSC/ZO | 2026-02-04 | 1.5388818511850513 | 0.09210475569150714 | 14.47 | 1.41 | 12.4405 | fail | 1.2845608775345687 / 1.4955503588799477 / 1.5551561290276223 | 1.3745988175997488 | |

cv_95 is 15.4943 for every window. The first fit of each pair has only 11 shifted windows
(there is no data before the warmup). The ±10 ranges show that a shift of a few bars can move beta by an
order of magnitude in several windows: CB/CSC 2024-09-12, 2025-07-07 and 2025-09-16, and CSC/ZO
2024-06-28, 2024-11-19, 2025-02-04, 2025-06-30 and 2025-09-10.

## Caveats

- This is a diagnostic of the V1 estimates on V1 prices. It does not change signals, sizing or
  P&L, and no new backtest was run.
- The roll-consistent and jump-neutralised refits are what-ifs. They rebuild each leg's level
  path inside the window from modified daily returns, so mu shifts; beta and the Johansen
  trace test do not depend on the level offset.
- Roll dates and contracts come from `roll_schedule.csv`, and new-contract returns from the
  dated-contract bars. On every roll day in these windows, the adjusted series books the
  old contract's own close-to-close move (`old_contract_log_ret` = `adj_log_ret`).

## Reproduce

Python `C:\Users\25408\miniconda3\envs\statarb\python.exe`. Nothing under `src/**` is edited; the
src estimator is imported only.

```
python scripts/beta_stability_diagnostic.py --v1-dir "C:/Users/25408/orca/workspaces/commodities_statistical_arb/waspfish/data/future/backtest/pdf14_cb_csc_zo_20261105/V1" --prices-dir "C:/CU/IEOR 4511/pdf14_collection_work/continuous_20261105" --dated-bars "C:/CU/IEOR 4511/pdf14_collection_work/data/dated_contracts/eligible_dated_contract_bars.csv.gz" --out-dir data/future/backtest/pdf14_cb_csc_zo_20261105/beta_stability
```

Outputs (gitignored) are in `data/future/backtest/pdf14_cb_csc_zo_20261105/beta_stability/`:

- `windows.csv`: per-fit refit, audit match, trace, OLS beta and variance share;
- `window_shift.csv`: ±10-bar refits;
- `rolls_in_window.csv`: front rolls in each window, with adjusted, old- and new-contract
  returns;
- `top_jumps.csv`: the largest moves of each leg in each window;
- `jump_neutral_refit.csv`: the jump-neutralised and roll-consistent refits.
