# CB/CSC and CSC/ZO: fill-timing and parameter sensitivity (T5, for the 2026-11-06 meeting)

**Bottom line: no setting matches the PDF.**

- **CB/CSC.** None of the 16 settings gives CB/CSC a profitable trade of about 2 days. The
  shortest CB/CSC trade anywhere in the grid lasts 27 calendar days (19 observations).
- **CSC/ZO.** The closest trade is profitable and lasts 9 observations, against the PDF's 8.0d.
  It appears only when the Johansen gate is **off**, and the PDF says the gate is on. Even
  then, the run has 3 closed trades, including a stop of -620k, plus one position still open.
  Under d1 its total return is negative.
- **Timing.** The optimistic `same_bar` timing changes P&L. It does not change which trades
  happen, how many there are, or how long they last.
- **So the gap is not fill timing.** The grid shows no sign of look-ahead in the original.
  What remains is a **data or rule gap**. Possible causes are the price source and roll, the
  "signs of mean reversion" entry rule, and the Johansen settings. This grid cannot vary any of
  them.

## What was run

- **Base: V1** (`src/config/replication/pdf14_cb_csc_zo_v1.json`):
  - multipliers CB 200, CSC 20000, ZO 50;
  - $10m per pair, 5% risk, 200/50 windows;
  - entry |z|>2, stop |z|>4, 40-day time exit;
  - evaluation 2023-11-20..2026-04-10.

  Each run changes only the four grid keys.
- **Grid:** 2 × 2 × 2 × 2 = 16 runs per pair:
  - `fill_timing`: `d1` or `same_bar`;
  - `exit_z`: 0.5 or 0.0;
  - `halflife_filter_enabled`: true or false;
  - `johansen_filter`: false or true.

  Each config holds both pairs, so there are 16 configs and 32 pair runs.
- **Nothing was skipped.** Three of the dimensions are existing `WFAStrategyConfig` fields
  (`exit_z`, `halflife_filter_enabled`, `johansen_filter`). `fill_timing` is new and lives only
  in the runner. No file under `src/engine/**` or `src/strategies/**` was edited.
- **The two timing options:**
  - `d1` is the V1 default. The close of source date D is published at D+1, and the orders
    fill at the next paired close.
  - `same_bar` fills at the close of the signal bar. **This is OPTIMISTIC: that close is the one
    that generated the signal, so it is a possible look-ahead.** It cannot be traded as
    stated. It is used only for this sensitivity test.
- **Checking that same_bar does what it says.** On CB/CSC, the 2024-12-18 signal fills with
  source date 2024-12-18 at CB 382.544426. That is the 2024-12-18 close in `CB.csv`. Under d1,
  the same signal fills on 2024-12-19.

Run names have the form `<timing>_exit<05|00>_hl<on|off>_jo<on|off>`. **V1 itself is
`d1_exit05_hlon_joon`.**

How to read the tables:

- Returns and drawdowns are fractions, copied unrounded from each pair's `summary.json`.
- "trades" counts completed native spread trades.
- Win rate counts a trade as a win when its native position `realized_pnl` is above 0.
- Each trade in the trades column is listed as:
  - entry fill source date;
  - hold, as calendar days / paired evaluation observations;
  - exit reason;
  - net P&L in USD (native, fill-based, after commissions).
- Dates are source (close) dates. Native fills are stamped at D+1 00:00 UTC. For example, the
  meeting note says V1 was "filled 2024-12-20"; that fill has source date 2024-12-19.
- "open at end" is the number of native leg positions still open at the end of evaluation.
  Those positions are marked to the final close. A value of 2 means one spread trade is still
  open.

## CB/CSC

| setting | total return | Sharpe | max DD | trades | win rate | open at end | trades: entry fill, hold cal/obs, exit, P&L USD | config sha256 (12) |
|---|---|---|---|---|---|---|---|---|
| d1_exit00_hloff_jooff | -0.009070306000000028 | -0.04373335664762798 | -0.08181200738987116 | 8 | 0.5 | 0 | 2023-12-05 43d/27obs max_holding_period -142194.17; 2024-02-07 41d/27obs max_holding_period -126233.74; 2024-04-17 42d/29obs max_holding_period 261527.46; 2024-12-19 40d/25obs max_holding_period -329227.02; 2025-02-10 38d/27obs max_holding_period 198240.29; 2025-04-24 40d/27obs max_holding_period -123020.88; 2025-09-24 41d/29obs max_holding_period 167819.57; 2025-11-26 41d/25obs max_holding_period 2385.43 | 0333385961cc |
| d1_exit00_hloff_joon | -0.032922701999999915 | -0.5420791210384928 | -0.040924072020265934 | 1 | 0.0 | 0 | 2024-12-19 40d/25obs max_holding_period -329227.02 | 0f69c6720ba6 |
| d1_exit00_hlon_jooff | -0.009308849000000063 | -0.055197194855818525 | -0.08181200738987116 | 7 | 0.42857142857142855 | 0 | 2023-12-05 43d/27obs max_holding_period -142194.17; 2024-02-07 41d/27obs max_holding_period -126233.74; 2024-04-17 42d/29obs max_holding_period 261527.46; 2024-12-19 40d/25obs max_holding_period -329227.02; 2025-02-10 38d/27obs max_holding_period 198240.29; 2025-04-24 40d/27obs max_holding_period -123020.88; 2025-09-24 41d/29obs max_holding_period 167819.57 | 937214dc38a4 |
| d1_exit00_hlon_joon | -0.032922701999999915 | -0.5420791210384928 | -0.040924072020265934 | 1 | 0.0 | 0 | 2024-12-19 40d/25obs max_holding_period -329227.02 | 243116b82072 |
| d1_exit05_hloff_jooff | -0.002493291000000064 | 0.007218291481612338 | -0.07599637149698912 | 8 | 0.5 | 0 | 2023-12-05 43d/27obs max_holding_period -142194.17; 2024-02-07 41d/27obs max_holding_period -126233.74; 2024-04-17 27d/19obs exit 323234.06; 2024-12-19 40d/25obs max_holding_period -331088.3; 2025-02-10 38d/27obs max_holding_period 201633.27; 2025-04-24 40d/27obs max_holding_period -121081.23; 2025-09-24 41d/29obs max_holding_period 168626.49; 2025-11-26 41d/25obs max_holding_period 2170.71 | 181388c3d411 |
| d1_exit05_hloff_joon | -0.032922701999999915 | -0.5420791210384928 | -0.040924072020265934 | 1 | 0.0 | 0 | 2024-12-19 40d/25obs max_holding_period -329227.02 | 43b5126f74b3 |
| d1_exit05_hlon_jooff | -0.002710361999999966 | 0.0008673220392778821 | -0.07599637149698912 | 7 | 0.42857142857142855 | 0 | 2023-12-05 43d/27obs max_holding_period -142194.17; 2024-02-07 41d/27obs max_holding_period -126233.74; 2024-04-17 27d/19obs exit 323234.06; 2024-12-19 40d/25obs max_holding_period -331088.3; 2025-02-10 38d/27obs max_holding_period 201633.27; 2025-04-24 40d/27obs max_holding_period -121081.23; 2025-09-24 41d/29obs max_holding_period 168626.49 | fffdfca7fa28 |
| **d1_exit05_hlon_joon (= V1)** | -0.032922701999999915 | -0.5420791210384928 | -0.040924072020265934 | 1 | 0.0 | 0 | 2024-12-19 40d/25obs max_holding_period -329227.02 | 160a9dd1b6fc |
| same_bar_exit00_hloff_jooff | -0.015779788000000128 | -0.09825506254475284 | -0.06863335265307591 | 8 | 0.5 | 0 | 2023-12-04 43d/27obs max_holding_period -111476.31; 2024-02-06 41d/27obs max_holding_period -160981.56; 2024-04-16 42d/29obs max_holding_period 223952.31; 2024-12-18 40d/25obs max_holding_period -187907.48; 2025-02-07 40d/27obs max_holding_period 141844.95; 2025-04-23 40d/27obs max_holding_period -142338.67; 2025-09-23 41d/29obs max_holding_period 51395.53; 2025-11-25 41d/25obs max_holding_period 27713.35 | 617777cf6b70 |
| same_bar_exit00_hloff_joon | -0.01892348900000007 | -0.3238003289919109 | -0.028191554647446937 | 1 | 0.0 | 0 | 2024-12-18 40d/25obs max_holding_period -189234.89 | c79ec43015c2 |
| same_bar_exit00_hlon_jooff | -0.018551123000000058 | -0.13807738725223967 | -0.06863335265307591 | 7 | 0.42857142857142855 | 0 | 2023-12-04 43d/27obs max_holding_period -111476.31; 2024-02-06 41d/27obs max_holding_period -160981.56; 2024-04-16 42d/29obs max_holding_period 223952.31; 2024-12-18 40d/25obs max_holding_period -187907.48; 2025-02-07 40d/27obs max_holding_period 141844.95; 2025-04-23 40d/27obs max_holding_period -142338.67; 2025-09-23 41d/29obs max_holding_period 51395.53 | 682d12dcfbed |
| same_bar_exit00_hlon_joon | -0.01892348900000007 | -0.3238003289919109 | -0.028191554647446937 | 1 | 0.0 | 0 | 2024-12-18 40d/25obs max_holding_period -189234.89 | f93c1231cf0b |
| same_bar_exit05_hloff_jooff | 0.0016735890000001419 | 0.03990011174562867 | -0.06117931423375056 | 8 | 0.5 | 0 | 2023-12-04 43d/27obs max_holding_period -111476.31; 2024-02-06 41d/27obs max_holding_period -160981.56; 2024-04-16 27d/19obs exit 399093.68; 2024-12-18 40d/25obs max_holding_period -191816.94; 2025-02-07 40d/27obs max_holding_period 143935.28; 2025-04-23 40d/27obs max_holding_period -147774.43; 2025-09-23 41d/29obs max_holding_period 58201.22; 2025-11-25 41d/25obs max_holding_period 27554.95 | 505125046768 |
| same_bar_exit05_hloff_joon | -0.01892348900000007 | -0.3238003289919109 | -0.028191554647446937 | 1 | 0.0 | 0 | 2024-12-18 40d/25obs max_holding_period -189234.89 | 9c88763ca91a |
| same_bar_exit05_hlon_jooff | -0.0010819060000000214 | 0.014264315259685212 | -0.06117931423375056 | 7 | 0.42857142857142855 | 0 | 2023-12-04 43d/27obs max_holding_period -111476.31; 2024-02-06 41d/27obs max_holding_period -160981.56; 2024-04-16 27d/19obs exit 399093.68; 2024-12-18 40d/25obs max_holding_period -191816.94; 2025-02-07 40d/27obs max_holding_period 143935.28; 2025-04-23 40d/27obs max_holding_period -147774.43; 2025-09-23 41d/29obs max_holding_period 58201.22 | fdb160938d6f |
| same_bar_exit05_hlon_joon | -0.01892348900000007 | -0.3238003289919109 | -0.028191554647446937 | 1 | 0.0 | 0 | 2024-12-18 40d/25obs max_holding_period -189234.89 | 16f7b674f8d9 |

## CSC/ZO

| setting | total return | Sharpe | max DD | trades | win rate | open at end | trades: entry fill, hold cal/obs, exit, P&L USD | config sha256 (12) |
|---|---|---|---|---|---|---|---|---|
| d1_exit00_hloff_jooff | -0.040019656000000015 | -0.3855426168105869 | -0.08387092494046633 | 3 | 0.3333333333333333 | 2 | 2024-05-22 21d/14obs stop_loss -620389.66; 2025-07-14 38d/28obs max_holding_period 344418.2; 2025-11-03 38d/26obs max_holding_period -33050.61 | 0333385961cc |
| d1_exit00_hloff_joon | -0.027597146000000072 | -0.3386369057419481 | -0.08387092494046633 | 2 | 0.5 | 0 | 2024-05-22 21d/14obs stop_loss -620389.66; 2025-07-14 38d/28obs max_holding_period 344418.2 | 0f69c6720ba6 |
| d1_exit00_hlon_jooff | -0.040019656000000015 | -0.3855426168105869 | -0.08387092494046633 | 3 | 0.3333333333333333 | 2 | 2024-05-22 21d/14obs stop_loss -620389.66; 2025-07-14 38d/28obs max_holding_period 344418.2; 2025-11-03 38d/26obs max_holding_period -33050.61 | 937214dc38a4 |
| d1_exit00_hlon_joon | -0.027597146000000072 | -0.3386369057419481 | -0.08387092494046633 | 2 | 0.5 | 0 | 2024-05-22 21d/14obs stop_loss -620389.66; 2025-07-14 38d/28obs max_holding_period 344418.2 | 243116b82072 |
| d1_exit05_hloff_jooff | -0.03511604899999998 | -0.3733405787227821 | -0.08387092494046633 | 3 | 0.6666666666666666 | 2 | 2024-05-22 21d/14obs stop_loss -620389.66; 2025-07-14 23d/17obs exit 235936.92; **2025-11-03 11d/9obs exit 125705.5** | 181388c3d411 |
| d1_exit05_hloff_joon | -0.038445273999999974 | -0.5055681515405854 | -0.08387092494046633 | 2 | 0.5 | 0 | 2024-05-22 21d/14obs stop_loss -620389.66; 2025-07-14 23d/17obs exit 235936.92 | 43b5126f74b3 |
| d1_exit05_hlon_jooff | -0.03511604899999998 | -0.3733405787227821 | -0.08387092494046633 | 3 | 0.6666666666666666 | 2 | 2024-05-22 21d/14obs stop_loss -620389.66; 2025-07-14 23d/17obs exit 235936.92; **2025-11-03 11d/9obs exit 125705.5** | fffdfca7fa28 |
| **d1_exit05_hlon_joon (= V1)** | -0.038445273999999974 | -0.5055681515405854 | -0.08387092494046633 | 2 | 0.5 | 0 | 2024-05-22 21d/14obs stop_loss -620389.66; 2025-07-14 23d/17obs exit 235936.92 | 160a9dd1b6fc |
| same_bar_exit00_hloff_jooff | -0.011409690000000028 | -0.09168234787924628 | -0.07660402045402637 | 3 | 0.6666666666666666 | 2 | 2024-05-21 21d/14obs stop_loss -547177.51; 2025-07-11 40d/28obs max_holding_period 387729.78; 2025-10-31 40d/26obs max_holding_period 74172.48 | 617777cf6b70 |
| same_bar_exit00_hloff_joon | -0.01594477300000008 | -0.18887981252014152 | -0.07660402045402637 | 2 | 0.5 | 0 | 2024-05-21 21d/14obs stop_loss -547177.51; 2025-07-11 40d/28obs max_holding_period 387729.78 | c79ec43015c2 |
| same_bar_exit00_hlon_jooff | -0.011409690000000028 | -0.09168234787924628 | -0.07660402045402637 | 3 | 0.6666666666666666 | 2 | 2024-05-21 21d/14obs stop_loss -547177.51; 2025-07-11 40d/28obs max_holding_period 387729.78; 2025-10-31 40d/26obs max_holding_period 74172.48 | 682d12dcfbed |
| same_bar_exit00_hlon_joon | -0.01594477300000008 | -0.18887981252014152 | -0.07660402045402637 | 2 | 0.5 | 0 | 2024-05-21 21d/14obs stop_loss -547177.51; 2025-07-11 40d/28obs max_holding_period 387729.78 | f93c1231cf0b |
| same_bar_exit05_hloff_jooff | 0.008258957000000011 | 0.11021517566953444 | -0.07660402045402637 | 3 | 0.6666666666666666 | 2 | 2024-05-21 21d/14obs stop_loss -547177.51; 2025-07-11 25d/17obs exit 329629.04; **2025-10-31 13d/9obs exit 328951.27** | 505125046768 |
| same_bar_exit05_hloff_joon | -0.021754847000000077 | -0.28225318474751465 | -0.07660402045402637 | 2 | 0.5 | 0 | 2024-05-21 21d/14obs stop_loss -547177.51; 2025-07-11 25d/17obs exit 329629.04 | 9c88763ca91a |
| same_bar_exit05_hlon_jooff | 0.008258957000000011 | 0.11021517566953444 | -0.07660402045402637 | 3 | 0.6666666666666666 | 2 | 2024-05-21 21d/14obs stop_loss -547177.51; 2025-07-11 25d/17obs exit 329629.04; **2025-10-31 13d/9obs exit 328951.27** | fdb160938d6f |
| same_bar_exit05_hlon_joon | -0.021754847000000077 | -0.28225318474751465 | -0.07660402045402637 | 2 | 0.5 | 0 | 2024-05-21 21d/14obs stop_loss -547177.51; 2025-07-11 25d/17obs exit 329629.04 | 16f7b674f8d9 |

**The open position in the `jo off` rows.** The CSC/ZO runs with `jo off` (open at end = 2)
also hold a long-spread position entered on signal 2026-03-23. It is still open when evaluation
ends, and total return includes it. Its final unrealized P&L is:

| run | final unrealized P&L (USD) |
|---|---|
| d1_exit05_hlon_jooff | -91779.25 |
| same_bar_exit05_hlon_jooff | -28157.230000000003 |

## Does any setting produce a PDF-like trade?

The PDF targets (p.2) are:

| pair | total return | max DD | trades | win rate | hold |
|---|---|---|---|---|---|
| CB/CSC | +2.1% | n/a | 1 | 100% | 2.0d |
| CSC/ZO | +5.6% | -2.6% | 1 | 100% | 8.0d |

**CB/CSC: no setting matches.**

- **Holds.** In all 16 settings, every CB/CSC trade lasts between 27 and 43 calendar days (19–29
  observations). All of them but one exit on the 40-day time stop.
- **The one exception.** The 2024-04-16/17 entry exits on `exit` after 27 days / 19 obs, when
  exit_z = 0.5 and the Johansen gate is off.
- **With the Johansen gate on (the PDF's stated rule).** Only 1 of the 12 fit windows passes:
  the window refit on 2024-11-21 (`estimation_audit.csv`).
  - The only trade that window can generate comes from the 2024-12-18 signal.
  - That trade runs to the 40-day time exit and loses money in all 8 Johansen-on settings:
    -329227.02 under d1 and -189234.89 under same_bar.
- **So, under the PDF's own Johansen rule, the PDF's single 2-day profitable trade cannot come
  from our data.**

**CSC/ZO: no full match. There is one near-miss on the trade itself, and only with the Johansen
gate off.**

- **The trade.** It comes from the 2025-10-31 signal. That signal falls in the window refit on
  2025-09-10, which **fails** the Johansen test. With exit_z = 0.5 the trade exits on `exit`
  after **9 observations**:

  | timing | entry fill | exit fill | calendar days | P&L (USD) |
  |---|---|---|---|---|
  | d1 | 2025-11-03 | 2025-11-14 | 11 | +125705.5 |
  | same_bar | 2025-10-31 | 2025-11-12 | 13 | +328951.27 |

- **How close it is.** The trade is profitable, and 9 obs is close to the PDF's 8.0d. The PDF
  does not say whether its "d" means calendar days or trading days.
- **Why the run as a whole is not PDF-like.** These are the four settings `*_exit05_hl*_jooff`.
  Each has 3 completed trades plus 1 still open. One of the completed trades is the 2024-05-21
  stop: -620389.66 under d1, -547177.51 under same_bar. Total return is -0.03511604899999998
  under d1 and +0.008258957000000011 under same_bar. The PDF shows +0.056 from 1 trade.
- **With the Johansen gate on, the only CSC/ZO trades are:**
  - the 21-day stop;
  - the 2025-07-11 long-spread trade. It lasts 17 obs with exit_z = 0.5, or 28 obs (time exit)
    with exit_z = 0.0.
- **So the hold can only be matched by switching off a gate the PDF says is on.** This is a
  near-miss, not a reproduction.

## What each dimension does

- **fill_timing.**
  - It never changes the trade count or the entry signals. Hold length changes only by the
    one-day fill shift.
  - It does change P&L: entering one close earlier helps most trades here. The CB/CSC V1 trade
    goes from -329227.02 under d1 to -189234.89 under same_bar. The CSC/ZO stop goes from
    -620389.66 to -547177.51.
  - Even the best same_bar cell is below the PDF on both pairs. If the PDF had used same-bar
    (look-ahead) fills, switching to same_bar should move us toward its trades. It does not.
- **johansen_filter.** This is the switch that matters most. Turning it off raises CB/CSC from 1
  trade to 7–8, and CSC/ZO from 2 trades to 3 (plus 1 open).
- **exit_z.** With exit_z = 0.0, the few trades that exited on `exit` at 0.5 run on to the time
  exit instead. No trade gets shorter.
- **halflife_filter_enabled.** It changes only one trade: the CB/CSC 2025-11-25 entry, which
  appears only with the filter off. CSC/ZO is identical with the filter on or off.
- **A caveat on `johansen_passing_fits`.** With `johansen_filter: false`, the summary reports
  12/12 passing fits. That only means the gate was not applied; it does not mean the test
  passed.

## Conclusion

**No setting matches.** None of these produces the PDF's short, profitable single trades:

- same-bar fills (the look-ahead hypothesis);
- the take-profit level (exit_z);
- either of the two filters.

Under the PDF's own Johansen rule, our CB/CSC data has exactly one tradable window, and the
trade in it is a 40-day loser. The PDF's trades must therefore come from different signals.
There are three candidate sources:

- **Prices.** Different source, roll rule or calendar. Note the mismatch between our 592/596
  evaluation observations and the PDF's "612 Days".
- **Entry rule.** A different reading of "signs of mean reversion".
- **Johansen settings.** A different confidence level, deterministic term or lag order.

Each PDF row is a single trade. A match or a miss here therefore says nothing about whether the
strategy has an edge (audit A13).

## Proof that the default is unchanged (fill_timing absent = old behaviour)

1. **Baseline before the change.** At commit `e66550f`, with the runner from before the switch
   (sha256 `a0d5dca863c5…`, the same runner as T3's V1), I ran:
   `python scripts/replicate_pairs.py --prices-dir "C:/CU/IEOR 4511/pdf14_collection_work/continuous_20261105" --config src/config/replication/pdf14_cb_csc_zo_v1.json --out-dir data/future/backtest/pdf14_cb_csc_zo_20261105/sensitivity/V1_pre_change`
2. **Same run after the change.** At commit `f18fbdf` (switch added, `git_dirty: false`, runner
   sha256 `ac37b34d2cdf…`), I ran the same command with out-dir
   `…/sensitivity/V1_default_post_change`.
3. **Comparison.** `python scripts/compare_replication_outputs.py <pre> <post>` reports
   **27 files: ALL_EQUIVALENT**. Comparing against T3's original V1 output
   (`waspfish/data/future/backtest/pdf14_cb_csc_zo_20261105/V1`) also reports **27 files:
   ALL_EQUIVALENT**. The only differences are random Nautilus UUIDs.
4. **The explicit d1 grid cell.** `d1_exit05_hlon_joon` sets `fill_timing: "d1"` explicitly.
   It differs from V1 only in `summary.json`:
   - per pair, it adds `fill_timing` and `fill_timing_note`;
   - at the top level, it carries a different config filename.

   The other 24 files are identical.

## Commands and config hashes

- **Python:** `C:\Users\25408\miniconda3\envs\statarb\python.exe`.
- **Grid code:** commit `eec358c` on `CPuwell/t5-fill-timing-parameter`.
- **Manifests:** every grid `manifest.json` shows `git_dirty: false` and runner sha256
  `ac37b34d2cdfaa6a4c1bc16180df7e0faa1810b91d689be52f6f74eb92289703`.
- **Prices:** the same read-only directory as T3.
- **Outputs:** gitignored, under
  `data/future/backtest/pdf14_cb_csc_zo_20261105/sensitivity/<run>/`.
- **Aggregates:** `grid_runs.csv` and `grid_trades.csv`, unrounded, in the same directory.

```
python scripts/replicate_pairs.py --prices-dir "C:/CU/IEOR 4511/pdf14_collection_work/continuous_20261105" --config src/config/replication/pdf14_cb_csc_zo_sens_<run>.json --out-dir data/future/backtest/pdf14_cb_csc_zo_20261105/sensitivity/<run>
python doc/replication/timing_sensitivity_aggregate.py data/future/backtest/pdf14_cb_csc_zo_20261105/sensitivity
```

The grid sets `fill_timing` inside each config. On the command line,
`--fill-timing {d1,same_bar}` overrides the config value.

| run (`pdf14_cb_csc_zo_sens_<run>.json`) | config sha256 |
|---|---|
| `d1_exit00_hloff_jooff` | `0333385961cc262e3eedea7b6f718304102f0a546c6d35fa72b1d1d587e454b5` |
| `d1_exit00_hloff_joon` | `0f69c6720ba65d5b2b1c275b8b475f1027d465bc6c8607821ec5d99507f23338` |
| `d1_exit00_hlon_jooff` | `937214dc38a47773e03dde79fdd51c9ad9749ba3c94fb0cbef176ee10cc99dc1` |
| `d1_exit00_hlon_joon` | `243116b82072ed10cea86807d6557e0f72eafc9c45ebbd182b9d9c38c3a48b74` |
| `d1_exit05_hloff_jooff` | `181388c3d41104958a71fd8eb4e69285a545124ac91149f0cb71b2980a59b37b` |
| `d1_exit05_hloff_joon` | `43b5126f74b366866d619e5963a4ec293875f11586d4aa8b64441791160e6a84` |
| `d1_exit05_hlon_jooff` | `fffdfca7fa2835fad9fbdf289697b1cee5966a6a2e386f37cd82568b39dc832f` |
| `d1_exit05_hlon_joon` | `160a9dd1b6fc8d0a1e22f867435173abee7a043bc1dde754b908a056cb179d68` |
| `same_bar_exit00_hloff_jooff` | `617777cf6b70f92c1ab4a23a327e80b7e980662d202231b27b83552418c1b2bf` |
| `same_bar_exit00_hloff_joon` | `c79ec43015c2c68b6a69f3b68d71752b54d2b042d67345a1b6ede9606fc00664` |
| `same_bar_exit00_hlon_jooff` | `682d12dcfbed4691b65c998eecb7aa9a6dbb8b8e7128d97ede4ca664157b8662` |
| `same_bar_exit00_hlon_joon` | `f93c1231cf0bba65a2039ecf1f443249d64c114d5b15b7b1d2a17d4f06a83b8e` |
| `same_bar_exit05_hloff_jooff` | `50512504676864b311e214f9895f6ab683c402450a103b7855c76a75f588a3c1` |
| `same_bar_exit05_hloff_joon` | `9c88763ca91a6a6e721e6cd0907eff99d9ec5a6aa6af5474812af7cd84a29a1b` |
| `same_bar_exit05_hlon_jooff` | `fdb160938d6f10998268163098e93f2dba7ae472683ecdeae8be0bcf6b6b6062` |
| `same_bar_exit05_hlon_joon` | `16f7b674f8d90dbcdecaf1c4897b742046860eb6a28b7d296165f69ddbedb613` |
