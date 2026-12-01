# Blackbird commodity pairs | Final research and November trading report

**Decision for the next pilot.** Keep the 200-observation, 95% Johansen rule as the primary signal and record the 400-observation, 90% rule beside it. Use identical dated contracts and timestamps. November provided evidence about eligibility and minimum trade size, but no filled trade on which to estimate profitability. The headline statistic for the $10,000 virtual portfolio is **$0 simulated net profit across 20 observed portfolio dates**. No broker orders were sent. Available evidence ends November 30, 2026.

## 1. Investment hypothesis

When two futures prices share a sufficiently stable relationship, a temporary relative-price deviation may partly reverse. The strategy observes this deviation, waits for it to begin closing, and attempts a two-leg hedge. There are three separate questions: can the spread be forecast, does it trigger a trading rule, and can the two contracts be held in whole numbers within liquidity and risk limits? Every result below identifies which question it answers.

## 2. Universe, provenance and timing

The initial WRDS study investigated butter/oats (CB/ZO) and Class III milk/oats (DA/ZO). Datastream codes were 1194, 25310 and 20783 respectively for butter, milk and oats. Oats 20783 matched the previous identified oats series across 833 overlapping settlements, although its vendor lookup name remained unconfirmed. Usable aligned data ended April 2. The raw upload is in reference/research/cb_zo_wrds/raw/wrds_continuous.csv. Field repetitions, quotation assumptions and the 473 warm-up observations are documented in the archived research README.

November added the team's previously researched crude oil/heating oil, adjacent heating oil maturities, butter/cheese and soybeans/wheat. These choices broaden product coverage and were made retrospectively. They do not establish a historical selection process for the universe.

| Pair | Dated contracts for the November test | Dollars per quoted point, A / B |
|---|---|---:|
| CB/ZO | Dec 2026 butter / Mar 2027 oats | 200 / 50 |
| DA/ZO | Dec 2026 milk (DC) / Mar 2027 oats | 2,000 / 50 |
| CL/HO | Jan 2027 crude / Jan 2027 heating oil | 1,000 / 42,000 |
| HO/HO2 | Jan / Feb 2027 heating oil | 42,000 / 42,000 |
| CB/CSC | Jan 2027 butter / Jan 2027 cheese | 200 / 20,000 |
| ZS/ZW | Mar 2027 soybeans / Mar 2027 wheat | 50 / 50 |

Yahoo daily OHLCV for these delivery months supplies both training prices and November marks. The maturity stays fixed throughout each study leg, including warm-up. This avoids a mid-sample roll, but changes maturity exposure compared with a rolling nearby series. Raw Yahoo JSON is in november/inputs. Parsed pre-November and November records are in november/market_history.csv. Thirteen overlapping dairy and oats date/contract prices matched CME final settlements within quoted precision; volumes differed on some dates. The raw CME responses are in reference/inputs. Full exchange session coverage, historical quote publication times, spreads, margin and actual fillability remain unverified. Later retrieval can include vendor revisions.

## 3. Rules and capital assumptions

1. Align positive daily closes by observation date without filling missing prices. For November, fit the primary model on 200 paired dates ending October 30 (first observation January 15). Start flat November 2. The window refreshes every 50 observations; the November run ended before the next refresh. The longer shadow fit uses 400 prior paired observations.
2. Fit Johansen to log prices, constant specification and one lagged difference. Normalize the first eigenvector to obtain beta. For opposite-direction trades require beta > 0. Require rank one: trace statistic for rank zero above 15.4943 and statistic for rank at most one at or below 3.8415 (95%). Shadow thresholds are 13.4294 and 2.7055 (90%). Both statistics change, so passing the primary test does not mathematically imply passing the shadow test.
3. Compute spread = log(A) − beta × log(B). Standardize with the training spread mean and sample standard deviation. Compute yesterday's and today's Z with the same model. A return from above +2 into (+0.5,+2) signals short A/long B. A return from below −2 into [−2,−0.5) signals long A/short B. On the most recent 20 observations estimate change in spread against its lag with an intercept. Require negative slope alpha and approximate half-life −ln(2)/alpha <15.
4. For the forecast experiment, separately fit an AR(1) with intercept to the training spread and iterate five observations ahead. Score the forecast change, in training-standard-deviation units, against zero change. Forecast skill is one minus model squared error divided by benchmark squared error. Forecast skill describes prediction accuracy and has no direct dollar interpretation.
5. For a trading candidate, allocate leg A nominal exposure using 5% of current NAV divided by the signal-to-adverse-stop Z distance times spread standard deviation (historical research assumption, $100m ceiling). Target beta times this notional for leg B. Scale both legs using 2% of trailing 20-observation mean contract volume and remaining portfolio gross capacity (2× NAV). Round quantities down to whole contracts and reject any empty leg or >10% relative hedge error. The 5% research sizing input is separate from the user's **portfolio daily loss threshold of 5%** ($500 initially at $10,000).
6. Signal at the paired close and simulate entry no earlier than the next paired close. Both legs need positive volume, adequate execution-day capacity and sufficient gross capacity. Same-day final volume is an ex-post fill assumption. Both-or-neither fills are assumed. Net returns charge $2 per contract per side plus 30 bp of notional per leg per side. Exit toward the central ±0.5 region, at absolute Z >4, after 40 calendar days or on a portfolio stop; exit waits for a positive-volume paired observation. After a Z stop, wait for the spread to cross zero before re-entry. An unexecuted exit or gap can overshoot a risk threshold.
7. Mark positions using signed contracts, point values and price changes. Shared legs contribute to portfolio exposure. Cash earns zero in this experiment. Fees, leverage drift, open marks and failed tickets must remain visible. The November code is an offline paired-fill proxy. The November result does not validate margin handling, intraday stops, partial fills or an IBKR connection.

## 4. Historical results and the choice of benchmark

The initial WRDS test (November 20, 2023–April 2, 2026, 594 evaluation observations, $10m historical account) produced zero CB/ZO trades and one DA/ZO trade under the primary 2% participation rule. On May 1–2, 2025, the DA/ZO proxy held +3 milk and −14 oats contracts, earning $1,005.51 net after $2,159.50 assumed costs, about +0.0101%. This was a historical proxy trade. In a separate forecast audit, 118 nonoverlapping five-observation forecasts per pair had 9.56% lower pooled mean squared error than an unchanged spread for CB/ZO and 35.89% higher error for DA/ZO. Rebuilding all 238 forecast origins with later rows removed reproduced their values.

For the longer Yahoo study, eight root-symbol series span 2012. Roots follow the vendor's representative maturity. HO/HO2 needs two separate maturities and was excluded from this five-pair comparison. Every fit uses historical information only. The following table reports **forecast skill (%) followed by the count of eligible forecasts**. Scores use nonoverlapping five-observation targets wholly within each period and include only windows passing the specified gate and positive beta. Dash means no eligible scored forecasts.

| Pair | Primary 2012–21 | Primary 2022–Oct 2026 | Shadow 2012–21 | Shadow 2022–Oct 2026 |
|---|---:|---:|---:|---:|
| CB/CSC | +1.3% (10) | — (0) | -24.0% (30) | +6.3% (50) |
| CB/ZO | -14.4% (10) | -12.8% (40) | +3.9% (70) | -26.2% (40) |
| CL/HO | -35.4% (70) | -90.4% (20) | -31.4% (62) | -0.4% (37) |
| DA/ZO | -82.1% (10) | -52.1% (30) | -16.4% (30) | -1.3% (20) |
| ZS/ZW | -35.3% (20) | -248.6% (30) | +13.4% (20) | -4.4% (45) |

Butter/oats had worse primary forecast error than the benchmark in both long-history periods. The WRDS result measures a different price construction, evaluation period and scoring subset. The short WRDS sample supports further testing, but the better forecast did not generalize uniformly. Eligible observations cluster within model regimes. No confidence interval or prospective significance claim is justified here. history/past_scores.csv includes all four gate/window combinations. The since-2012 one-fit log experiment for CL/HO was unavailable because its oil series contains a nonpositive price.

## 5. November trading scorecard

This is a retrospective, close-by-close November replay. The 200 pre-November observations for each primary fit are estimation inputs. The earlier forecast scores are historical walk-forward evaluations. Live broker returns have not been observed.

| Primary portfolio | End NAV | Net P&L / return | Max drawdown | Peak gross exposure | Fills / closed trades | Fees | Sharpe / win rate / mean hold |
|---|---:|---:|---:|---:|---:|---:|---|
| $10,000 | $10,000 | $0 / 0% | 0% | $0 | 0 / 0 | $0 | N/A |
| $50,000 | $50,000 | $0 / 0% | 0% | $0 | 0 / 0 | $0 | N/A |
| $100,000 | $100,000 | $0 / 0% | 0% | $0 | 0 / 0 | $0 | N/A |

All six pre-November dated-contract fits failed rank one. CB/ZO and DA/ZO also had negative hedge coefficients. The ledger covers 117 pair-days (19 per dairy pair, 20 per other pair). Zero trades explains both zero drawdown and undefined performance ratios. Suppressing the rank test alone gave two potential trades, both rejected before execution:

| Decision | Proposed spread | Signal closes | Z | Minimum gross, one each |
|---|---|---|---:|---:|
| Nov 2 | Sell Jan crude, buy Jan heating oil | 94.80 / 4.3340 | +1.948 | $276,828 |
| Nov 25 | Buy Jan heating oil, sell Feb heating oil | 3.6531 / 3.6065 | −1.846 | about $304,903 |

Each minimum exceeded $200,000, the largest account's opening gross capacity. On the same dated contracts neither 90%/200 nor 90%/400 yielded a qualifying November candidate. In the separate rolling-root 90%/400 analysis, soybeans/wheat crossed on Nov 17. Z fell from 2.279 to 1.892. At 1,225.50 and 595.25 cents per bushel the smallest acceptable integer hedge was short two soybeans and long three wheat, approximately $211,838 gross. It was a root-series diagnostic and no transaction was booked. Mixing its hypothetical prices with a dated-contract ledger would create a misleading return.

## 6. Forward comparison protocol

From the first newly observed session, use the same dated pair, completed data and capture time for both rules. Primary = 95%/200; shadow = 90%/400. Keep 95%/400 and 90%/200 as offline controls for attributing a difference to the window or the gate. Freeze the six-pair list, record exact replacement contracts and a roll decision before switching any maturity. Stop recording that pair if a safe contract transition or adequate warm-up is unavailable. No synthetic carry-forward for missing settlements. Require matching exchange session dates and verify the closing prices are final before running.

Store each dated forecast and gate decision at observation time. Inspect every disagreement: Which trace statistic changed eligibility? Was there a same-model Z crossing? Did speed, integer size, liquidity or shared gross exposure block the trade? Score five-session targets once they mature, on a fixed nonoverlapping schedule anchored to the first forecast; include the unchanged-spread benchmark on identical dates. Report the number of signals and executable candidates for both versions, forecast error and implementation costs. Review monthly without changing thresholds mid-month. A signal-only recorder logs model outputs; the daily decision is still subject to portfolio sizing, existing positions and risk controls.

## 7. Run locally

Use Python 3.12, in a terminal opened in the extracted Blackbird_Final folder. Cached data are included. The main workflow needs no credentials or network.

```bash
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell instead: .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python reproduce.py
```

This rebuilds the WRDS forecast audit, dated-contract November replay and verification, and historical gate/window study. It compares nine result tables to the supplied outputs. The original WRDS trading programs, prior validation and their separate environment specifications are included under reference/research for historical provenance; the main workflow uses their saved backtest evidence. The numbers in the November scorecard are reproducible from november/equity.csv, fills.csv and summary.csv. november/decisions.csv explains each block. history/november.csv contains the sensitivity fits.

**Daily recorder.** Input a CSV with date, symbol, close for each historical bar (extra columns allowed). Supply at least 400 paired prior closes at the start of the fit schedule and both latest completed closes. The example is a historical smoke test. Use the prospective start date, actual new data and exact maturities for forward observations.

```bash
python protocol/record.py --bars november/market_history.csv --leg-a CLF27.NYM --leg-b HOF27.NYM --start 2026-11-02 --date 2026-11-30 --out demo_log
```

The recorder writes one timestamped JSON per pair/date, refuses an overwrite and logs both candidates and disagreement. It does not submit orders, validate feed freshness by itself, or infer actual contract rolls. A retrospective invocation retains its real recording timestamp.

**Optional data access.** november/fetch.py retrieves Yahoo dated contract JSON. history/get_history.py retrieves Yahoo root daily series for the archived period. reference/check_cme.py requests public CME settlement reports for the archived November dates. These public web endpoints have no guaranteed coverage or stability. Use a separate copy of the bundle before refreshing. Review dates, units and finality and extend the explicit date parameters and contract list for a new period. There is no IBKR account requirement for offline reproduction.

**Source trail.** Repository commits f902183 (WRDS), 795d8df (forecast audit), 0516691 (Mia's energy research) and 5b33996 (Pu's dairy paper workflow). Yahoo dated source URLs and date ranges are in november/download_audit.csv; root URLs in history/sources.csv. Only the named study contracts enter the replay. CME responses supply overlap checks. Institutional WRDS/LSEG raw data are included for the user's local research; verify redistribution rights before sharing the raw-data bundle externally.
