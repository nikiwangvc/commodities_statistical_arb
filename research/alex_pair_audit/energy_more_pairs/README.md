# Energy pairs with an economic tie: CL/HO, CL/XB, HO/XB, CL/CO

Alexandre Amalric, IEOR 4511, project p010. Prepared in the night of 3 to 4 December 2026 for the meeting with Nour of 4 December.

Question answered: does adding pairs with an economic tie, named before running, give the strategy more trades? The universe is the energy complex available in the Bloomberg file of the repository: crude against its two products (CL/XB crude and gasoline, HO/XB heating oil and gasoline) and WTI against Brent (CL/CO, a location spread), next to CL/HO as the reference. Every pair is reported, traded or not. No pair was added or dropped after seeing a result.

Status of each statement: **measured here** (every figure in `results/`), **read in the code** (Nour's engine), **general knowledge, not verified** (contract specifications, expiry rules, the economic ties).

## The picture in five lines

1. With the cointegration gate on and orders at the next close, the four pairs together make **10 trades in 5.3 years** (October 2020 to February 2026), all of them in 2024 and 2025: 0.07 entries per 10 trading days. Gate off: 26 trades, 0.19 per 10 days. Adding pairs with a tie does not change the frequency class of the strategy.
2. **CL/XB** has the highest pass rate of the cointegration test on the report window after GC/GC2: 7 of 11 windows. Return +6.4% on 2 trades there, +0.2% on 2 trades since 2020. It is a candidate for a longer history, like CL/HO. **HO/XB** passes in 3 of 11 windows: no trade on the report window, −3.3% on 2 trades since 2020.
3. **CL/CO** has a return correlation of 0.99 and passes in 4 of 11 windows, yet loses in every configuration (−9.7% on 2 trades on the report window, −17.1% on 4 trades since 2020). Each entry comes after a supply shock (January and June 2025) and the stop is hit: the location spread widens on news and does not come back within 40 days.
4. **The timing lag manufactures profit on any highly correlated pair.** As delivered, with leg B read one day late, CL/CO makes +111% on 38 trades over 2020 to 2026 (gate off). With both legs on the same day: −18%. Same pattern as HO/HO2 and GC/GC2 on 6 November.
5. **Order sizes are small** for this account: about 110 CL and 85 XB contracts per entry against 300,000 and 65,000 traded a day. Capacity is not the issue on energy pairs.

## Data and protocol

- Prices: `doc/columbia/full_new_data.csv` (Bloomberg, in Nour's package): generics 1 to 12 for HO, XB and CO, 1 to 11 for CL, daily last prices and volumes, January 2020 to 13 February 2026. HO and XB are quoted in cents per gallon and converted to dollars.
- Contracts: `scripts/build_energy_fronts.py` rebuilds each dated contract from the generics with the exchange expiry rules (HO and XB: last business day of the month preceding delivery; CL: three business days before the 25th of the preceding month; CO: last business day of the second month preceding the contract month, the ICE rule since 2016). Check in `results/roll_checks.txt`: the rule-based roll days match the data-detected ones up to holidays, and no rebuilt contract shows a jump other than the real moves of March and April 2020.
- Continuous series: roll dates from the repository's own stitcher (volume crossover or five days before expiry), correct contract assignment, backward ratio adjustment: `fronts/<SYM>.csv`, with the contract held and its volume in `fronts/<SYM>_front_mapping.csv`.
- Engine: `src/engine/backtest/single_lag.py` unchanged, three timing modes as on 6 November (`as_delivered`; `legs_aligned`: both legs on the same day, fill at the signal close; `team_timing`: signal on a completed pair, fill at the next paired close). Gate off (configuration on `main`) and on (the report's rule). Risk 5%, $10,000,000 per pair, point values CL 1,000, HO 42,000, XB 42,000, CO 1,000. Only $2 per contract is charged: the fix branch's ticks, impact, rolls and sizing corrections are not applied here.
- Windows: 199 paired days of warm-up, then 20 November 2023 to 13 February 2026 (`report`), or 20 October 2020 to 13 February 2026 (`full`).
- Screen: `scripts/screen_energy.py`, walk-forward on the engine's schedule (200-day estimation every 50 days), `run_johansen_test` at 95%.

## Results

Total return and number of trades, gate on, orders at the next close (`team_timing`):

- CL/HO: report +8.4% (3), full +8.1% (2)
- CL/XB: report +6.4% (2), full +0.2% (2)
- HO/XB: report 0.0% (0), full −3.3% (2)
- CL/CO: report −9.7% (2), full −17.1% (4)

Gate off, same timing: CL/HO +8.8% (8) and +2.0% (8); CL/XB +12.0% (5) and +0.2% (6); HO/XB +3.8% (5) and −5.4% (4); CL/CO −16.8% (8) and −20.1% (8).

As delivered (leg B one day late), gate off, full window: CL/CO +111.2% (38 trades), CL/XB +32.5% (22), CL/HO +10.3% (24), HO/XB +0.8% (17). Legs aligned, same runs: −18.5%, +0.3%, −11.2%, −4.1%.

All 48 runs: `results/energy_summary_all.csv`; per run: `results/runs/<window>/<mode>_filter_<on|off>_<pair>/` (trades, time series, fills, metrics).

Screen (`results/screen_summary.csv`): 27 windows per pair from October 2020 to December 2025. Passes at 95%: CL/XB 11 (7 usable, hedge ratio inside [0.2, 5]), CL/CO 9, CL/HO 7, HO/XB 4 (3 usable). On the report window (11 windows): CL/XB 7, CL/CO 4, HO/XB 3, CL/HO 2. 108 tests, 31 passes, about 5 expected by chance. Median return correlation: CL/CO 0.99, CL/XB 0.88, CL/HO 0.84, HO/XB 0.83.

## Reading

- The strategy with the gate on is low frequency on every universe tried so far: 21 trades on 11 pairs in 2.4 years on 6 November and 26 November; 10 trades on 4 energy pairs in 5.3 years here. More pairs with a tie add trades in proportion, not in kind.
- A high correlation is not a tradable spread: CL/CO is the most correlated pair and the worst performer, because its gap moves on supply shocks and the rules enter on the way back and stop out on the next leg of the move. General knowledge, not tested: the WTI-Brent spread is driven by export capacity, freight and sanctions, which are regimes rather than noise.
- The lag result on CL/CO is the cleanest illustration so far of the first observation of 6 November: the more the two legs move together, the more a one-day-late leg B looks like a profitable signal.

## Limits

- Bloomberg last prices, not settlements, and no intraday check of whether the two legs' last prices are simultaneous.
- Costs: $2 per contract only. The fix branch (`research/fix_engine_audit`) charges ticks, impact and rolls and sizes on the real stop distance; it was not available in the environment where this was prepared. Expect the returns to move by a few points, mostly down.
- Two to four trades per pair with the gate on: no return here is evidence, in either direction.
- The Brent expiry rule and the ICE holiday calendar are applied as general knowledge and validated on the volume pattern only.
- Not Nour's Interactive Brokers prices.

## Rerun

From the repository root on a checkout that contains the `data` branch, with `nautilus_trader==1.231.0`:

```bash
E=research/alex_pair_audit/energy_more_pairs
python $E/scripts/build_energy_fronts.py . doc/columbia/full_new_data.csv $E/work
python $E/scripts/run_energy_pairs.py . $E/work/fronts $E/work/report report
python $E/scripts/run_energy_pairs.py . $E/work/fronts $E/work/full full
python $E/scripts/screen_energy.py . $E/work/fronts $E/work
python $E/scripts/summarize_energy.py $E/work
python $E/scripts/make_chart.py $E/work $E/work/energy_pairs_chart.png
```

The 48 runs take about an hour. `scripts/build_slide.py` builds `presentations/p010_energy_pairs_insert.pdf` (two pages) with the deck library of `../presentations/source/`.

## To verify

- The ICE Brent expiry rule and holidays against the exchange rulebook.
- The same four pairs on the fix branch (costs, impact, sizing), and on settlement prices.
- CL/XB on a longer history (FirstRate, through Prof. Robbins), next to CL/HO.
- The economic reading of CL/CO (supply shocks of January and June 2025) against the news of those dates.

## Addendum (4 December, 01:40): a Python replica of the TradingView script

`scripts/pine_replica.py` re-implements the rules of `p010_pair_replay_v8.pine` from the note of 27 November (regression hedge ratio, Engle-Granger gate with a Dickey-Fuller statistic below −3.34, half-life of at most 15 bars, entry when |z| comes back inside 2, exit 0.5, stop 4, 40-bar limit, fill at the next close, 5% at risk to the stop, gross exposure at most 4 times equity, $2 plus one tick per contract and fill). Results in `results/pine_replica_summary.txt`.

- CL/HO, Bloomberg ratio-adjusted true front, 20 November 2023 to 13 February 2026: **+6.6%, 2 trades**, both won (15 January to 6 February 2025, +$487,271; 7 March to 25 March 2025, +$169,612), gate passed in 2 of 12 windows, Sharpe ratio 1.17. TradingView on 27 November read **+7.9%, 2 trades**, both won (+$555,987 and +$234,312, early 2025), gate passed in 2 of 15 windows, Sharpe ratio 1.03. Same trades, same months, profits within 15 to 30%: the Pine logic is reproduced.
- HO/HO2 (calendar, hedge ratio 1): 0 trades, gate 0 of 12, as on TradingView.
- CT/ZO (Databento fronts): −6.7%, 1 trade stopped in February 2024, against +1.7% and 2 trades on TradingView: different data, a pair with no tie.
- On the **unadjusted** CL and HO front closes the same rules give −3.8% with two other trades: the back-adjustment of the continuous series decides the result on an inter-commodity pair, so the TradingView reading depends on its "adjust for contract changes" setting (to confirm which one was used).
- The three new pairs under the Pine rules, report window: CL/XB +1.9% (1 trade), HO/XB 0 trades, CL/CO 0 trades. Since 2020: CL/HO +6.3% (4), CL/XB +8.6% (2), HO/XB −0.3% (2), CL/CO −2.0% (4).

Use: the replica has no bar limit and takes any bar size, so an intraday test of the same rules can run on hourly bars from Databento or FirstRate when they are available, without TradingView's 5,000-bar window.
