# CB/CSC and CSC/ZO: V0/V1/A07/A03/A11/A14 run details (T1-T3)

Moved verbatim from `meeting_20261106_cb_csc_zo.md` (T3 version) so the meeting note stays 1-2 pages. Nothing below was changed.


**Bottom line.** We did not reproduce the PDF rows. Correcting the units (V1) leaves both pairs
negative. The trades we get are different from the PDF's trades: different count, holding
period and outcome. So the gap starts at the signal and data stage, not at costs or units. With
a 1%-of-volume cap (A14), every entry is cancelled, so V1 is not executable at its size.

All numbers below are copied unrounded from each run's `summary.json`. Returns are fractions
(`-0.0329...` means -3.29...%). Settings: $10m per pair, each pair alone in its own account,
5% risk, 200/50 windows, entry |z|>2, evaluation 2023-11-20..2026-04-10.

## CB/CSC (PDF: +0.9% APY, +2.1% total, Sharpe 0.89, max DD 0.0%, 1 trade, 100% win, 2.0d hold)

| run | APY (repo CAGR) | total return | Sharpe | max DD | trades | win rate: native/fill-based ; equity-based | costs USD | max gross lev |
|---|---|---|---|---|---|---|---|---|
| PDF | +0.9% | +2.1% | 0.89 | 0.0% | 1 | 100% | n/a | n/a |
| V0 as-configured (CB×20000) | -0.018162741399089244 | -0.04207666600000004 | -0.5773695694813833 | -0.057494044582867776 | 1 | 0.0 ; 0.0 | 328.0 | 1.150209426757092 |
| **V1 baseline (CB×200)** | -0.014172997129347498 | -0.032922701999999915 | -0.5420791210384928 | -0.040924072020265934 | 1 | 0.0 ; 0.0 | 588.0 | 0.8831201117965306 |
| A07 slippage 0.003 | -0.016350861863929755 | -0.037925726999999965 | -0.6103348250837011 | -0.0435088747381418 | 1 | 0.0 ; 0.0 | 50618.25 (588.0 fees + 50030.25 slippage) | 0.8853841440093078 |
| A03 fill-based P&L | -0.014172997129347498 | -0.032922701999999915 | -0.5420791210384928 | -0.040924072020265934 | 1 | 0.0 ; 0.0 | 588.0 | 0.8831201117965306 |
| A11 gross lev ≤ 2x | -0.014172997129347498 | -0.032922701999999915 | -0.5420791210384928 | -0.040924072020265934 | 1 | 0.0 ; 0.0 | 588.0 | 0.8831201117965306 |
| A14 ≤ 1% daily volume | 0.0 | 0.0 | 0.0 | 0.0 | 0 (4 entries cancelled) | none ; none | 0.0 | 0.0 |

V1 trade: signal 2024-12-18, filled 2024-12-20, long 66 CB / short 81 CSC. It exited on
`max_holding_period` (40 days) and was filled 2025-01-29. Under A03 the trade P&L from fills is
-329227.0191999995 (gross -328639.0191999995, commissions 588.0). From the equity change it is
-200657.72 (`extract_trades`). The final cash change is -329227.01999999955.

## CSC/ZO (PDF: +2.3% APY, +5.6% total, Sharpe 0.76, max DD -2.6%, 1 trade, 100% win, 8.0d hold)

| run | APY (repo CAGR) | total return | Sharpe | max DD | trades | win rate: native/fill-based ; equity-based | costs USD | max gross lev |
|---|---|---|---|---|---|---|---|---|
| PDF | +2.3% | +5.6% | 0.76 | -2.6% | 1 | 100% | n/a | n/a |
| V0 as-configured (ZO×5000) | -0.016154719436747955 | -0.03772455299999988 | -0.5197620926995468 | -0.07892949655440173 | 2 | 0.5 ; 0.5 | 488.0 | 0.8832297425280657 |
| **V1 baseline (ZO×50)** | -0.01646687561600879 | -0.038445273999999974 | -0.5055681515405854 | -0.08387092494046633 | 2 | 0.5 ; 0.5 | 2240.0 | 0.9146806099095521 |
| A07 slippage 0.003 | -0.019837812624760698 | -0.04620843000000008 | -0.6029633341402724 | -0.0878505402036539 | 2 | 0.5 ; 0.5 | 78827.94 (2236.0 fees + 76591.94 slippage) | 0.9171325253455037 |
| A03 fill-based P&L | -0.01646687561600879 | -0.038445273999999974 | -0.5055681515405854 | -0.08387092494046633 | 2 | 0.5 ; 0.5 | 2240.0 | 0.9146806099095521 |
| A11 gross lev ≤ 2x | -0.01646687561600879 | -0.038445273999999974 | -0.5055681515405854 | -0.08387092494046633 | 2 | 0.5 ; 0.5 | 2240.0 | 0.9146806099095521 |
| A14 ≤ 1% daily volume | 0.0 | 0.0 | 0.0 | 0.0 | 0 (8 entries cancelled) | none ; none | 0.0 | 0.0 |

V1 trades:
- Trade 1 was short-spread, filled 2024-05-23 and exited on `stop_loss` 2024-06-13. Its P&L from
  fills is -620389.6645999998; from the equity change it is -566762.96.
- Trade 2 was long-spread, filled 2025-07-15 and exited on `exit` 2025-08-07. Its P&L from fills
  is 235936.92650000053; from the equity change it is 307452.99. Its fit has beta
  18.316808354986 and sigma 1.0588055945642492 (only 6 CSC contracts against 224 ZO), which
  looks like an unstable estimate worth checking.
- Fill-based sum: -384452.73809999926. Final cash change: -384452.7400000002.

## Why the numbers differ

1. **Signals and data (the main gap).** The PDF's trades are different from ours:
   - CB/CSC: the PDF has 1 trade held 2.0 days. We have 1 trade held 40 days, closed by the time
     stop.
   - CSC/ZO: the PDF has 1 trade held 8.0 days. We have 2 trades (21-day stop-loss, 25-day exit).

   Possible causes:
   - Our prices are T1's Databento ratio-adjusted front-month series. The PDF's price source, roll
     rule and calendar are unknown.
   - We have 592 (CB/CSC) and 596 (CSC/ZO) evaluation observations. The PDF says "612 Days".
   - The PDF does not state the Johansen settings, half-life filter, exit_z (0.5 assumed) or the
     "signs of mean reversion" entry rule (native crossover assumed).

   See `pdf14_targets_cb_csc_zo.md` section 2.
2. **Units (A10, V0 vs V1).** Databento quotes CB and ZO in US cents, so their USD point values
   are 200 and 50. `universe_future.json` has 20000 and 5000.
   - The signals are identical in V0 and V1, because multipliers do not enter the z-score. Only the
     sizing changes: in V0 the order is 1 CB contract instead of 66, and 2 ZO instead of 218.
   - V0 states CB notional 100x too high per contract. Its max gross leverage of
     1.150209426757092 is driven by a single CB contract booked at 7650888.52 USD of notional
     (V1: 66 contracts, 5049586.4232 USD).
   - V1 passes the correct multipliers through `pdf14_cb_csc_zo_v1.json`. `universe_future.json`
     is not edited.
3. **Price level (not fixed).** The engine fills on ratio-adjusted prices, so USD notional and
   P&L are scaled by the cumulative adjustment ratio. For example, on 2024-12-19 adjusted CB was
   385.470196 while the contract actually held (CBG5) closed at 263.5. P&L is not measured on the
   contracts actually owned.
4. **Timing.** A close on source date D is published at D+1. Orders are frozen at the signal and
   fill at the next paired close: signal 2024-12-18 → fill 2024-12-20. The PDF's fill convention
   is unknown. Same-bar fills were **not run**, because the T2 runner does not expose that switch.
5. **Not implemented.** The 6% monthly drawdown limit and overnight financing (`financing_usd`
   = 0.0) are not implemented: neither exists in the repo. Slippage is not charged in V0/V1. A07
   shows what charging it costs: 50030.25 and 76591.94 USD of slippage (see the A07 rows for the
   resulting returns).
6. **A11 does not bind at 2x.** V1 peak gross leverage is 0.8831201117965306 and
   0.9146806099095521.
7. **A14 capacity.** Volume is the signal-date volume of the held contract, from
   `<SYM>_unadjusted.csv`.
   - CB volume on the CB/CSC signal dates was 16–67 contracts, while the orders needed 63–66. The
     V1 entry alone needed 66 CB contracts on a day with volume of 42.
   - On the second CSC/ZO signal, 239 ZO contracts were needed on a day with volume of 20.
   - When a capped entry is cancelled, the strategy stays flat and can try again later, which is
     why there are 4 and 8 attempts. All were cancelled.

**Caveat.** Each PDF row is one trade, and V1 has 1 and 2 trades. A "100% win rate" or a Sharpe
from a single trade is not statistical evidence of an edge in either direction (audit A13). These
rows test whether the pipeline reproduces the PDF; they do not show whether the strategy works.

## Exact commands and configs

Python: `C:\Users\25408\miniconda3\envs\statarb\python.exe`. Code: commit `2f75c1f` on
`CPuwell/cb-csc-zo-native`; every run's `manifest.json` shows `git_dirty: false`. Prices:
`C:\CU\IEOR 4511\pdf14_collection_work\continuous_20261105` (read only). Outputs are gitignored,
under `data/future/backtest/pdf14_cb_csc_zo_20261105/<run>/`.

```
python scripts/replicate_pairs.py --prices-dir "C:/CU/IEOR 4511/pdf14_collection_work/continuous_20261105" --config src/config/replication/<config>.json --out-dir data/future/backtest/pdf14_cb_csc_zo_20261105/<run>
```

| run | config | flag(s) (`ab_flags`) | config sha256 (prefix) |
|---|---|---|---|
| V0 | `pdf14_cb_csc_zo.json` (T2, unchanged) | none | 04950803e300 |
| V1 | `pdf14_cb_csc_zo_v1.json` | none; multipliers CB 200, CSC 20000, ZO 50 | 335bc44d5c9a |
| a07_slippage | `pdf14_cb_csc_zo_a07_slippage.json` | `apply_slippage_fee: true` | 59a0b0a73f53 |
| a03_fill_pnl | `pdf14_cb_csc_zo_a03_fill_pnl.json` | `trade_pnl_from_fills: true` | c8a99a62c7d9 |
| a11_lev2x | `pdf14_cb_csc_zo_a11_lev2x.json` | `max_gross_leverage: 2.0` | fa492841bddb |
| a14_vol1pct | `pdf14_cb_csc_zo_a14_vol1pct.json` | `max_volume_participation: 0.01` | d0e51c8050e8 |

What each column means:
- APY = `cagr` = (1+TR)^(252/n daily returns) − 1.
- Sharpe = mean/std(ddof=1) of daily equity returns × √252, with rf = 0.
- Max DD is measured on the pair's own $10m account equity.
- Costs = `commissions_usd`, which includes slippage under A07.
- Native/fill-based win rate counts trades by native position `realized_pnl`; under A03 it is
  recomputed from fills and gives the same result. Equity-based win rate = `extract_trades`.

**Flag-off equivalence.** I reran the ZS/ZW smoke config with all flags off:
`--prices-dir data/tmp/zs_zw_inputs --config src/config/replication/zs_zw_smoke_20261103.json
--out-dir data/future/backtest/pdf14_cb_csc_zo_20261105/zs_zw_flagoff_check`. I compared it with
the pre-change T2 runner (`git archive f5612fd`) using
`python scripts/compare_replication_outputs.py <T2 out> <new out>`: 14 files, ALL_EQUIVALENT.
- The only differences are random UUIDs in Nautilus event and position ids.
- The result is still TR 0.02358495000000005, Sharpe 0.25969740325574475, 2 trades out of 2,
  and commissions 1840.0.
- V0 and V1 were also rerun from 2f75c1f and match their pre-change T2 outputs (27 files each,
  ALL_EQUIVALENT).
