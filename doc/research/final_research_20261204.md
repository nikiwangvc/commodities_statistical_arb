# p010 final research: term structure, volatility shocks, beta spreads

Follow-up to Nour's guidance on 2026-12-04. Scripts are in `scripts/research/`. Outputs go to `data/research/`, which is git-ignored; rerun the scripts to regenerate them. Each script takes `--bloomberg <values-only workbook>` to run on the Bloomberg pull instead of Databento.

**Revision (2026-12-04 evening).** The first run kept 3,703 Sunday-dated bars. These are partial Globex evening sessions, concentrated in CL, HO and DC. They are now dropped, as the paper engine already does (`drop_weekend_rows`). Every number below is from the corrected run. The overall conclusion did not change, but some pair-level results did. For example, CB/CSC with a 2-year window went from +19,947 to −9,830, which itself shows how fragile these results are.

## Data
- Databento CME/ICE dated-contract daily bars for CB, CSC, ZO, CL, HO, CT, CC, DC, ZR and RS, weekdays only.
- CB, CSC and ZO run 2023-01 to 2026-11-24; the other seven end on 2026-04-10.
- The bars carry last-trade closes, not settlements. Thin back months, such as CB with a median of 14 lots a day, can have stale closes. Every spread therefore requires both legs to print on the same day.
- Holdout: entries from 2026-05-01. Only CB, CSC and ZO have data in it.
- Costs: 1 tick per leg per side plus $2.96 per contract per side. A 3-tick stress case is also run.

## A. Calendar spreads (`calendar_spreads.py`)
The rule was fixed before any results:
- the spread is near minus next contract, 1:1, with a 60-day z-score;
- enter at |z| ≥ 2, exit at ≤ 0.5, stop at ≥ 4, or exit after 10 days;
- roll 20 days before expiry or the delivery month.

| Root | Trades 2023-01 → 2026-04 | Net (USD) | t-stat | Holdout trades | Holdout net |
|---|---|---|---|---|---|
| CB | 36 | +794 | 0.26 | 7 | −763 |
| CSC | 27 | +2,380 | 0.83 | 5 | +21 |
| ZO | 7 | +42 | 0.06 | 4 | +128 |
| CL | 34 | −6,973 | −0.94 | – | – |
| HO | 41 | −4,790 | −0.35 | – | – |
| CC | 38 | −7,160 | −1.43 | – | – |
| CT | 33 | −61 | −0.03 | – | – |
| DC | 25 | −3,016 | −1.32 | – | – |
| ZR | 8 | +245 | 0.41 | – | – |
| RS (CAD) | 24 | −348 | −1.00 | – | – |

- **Frequency is solved.** Most roots have 25–41 trades over about three years, against 1–2 for the original pairs strategy.
- **No edge after costs.** No root is significant, and at 3-tick costs every root is negative.
- **The three largest losses all came during the early-2026 energy volatility shock:**
  - HO J6/K6 short, Feb 20 → Mar 3: −8,408 (stopped out);
  - CL K6/M6 short, Mar 30 → Apr 2: −7,132;
  - HO K6/M6 short: −4,712.

  Over that period the CL K6–M6 spread went from 0.20 (Feb 24) to 5.29 (Mar 6) and 14.88 (Apr 6), then back to 6.52 (Apr 10). Fading a term-structure dislocation while it is still widening loses money. This motivates part B.

## B. Volatility-shock event study (`vol_shock.py`)
- A shock is a day when the near contract's return is at least 3σ of its trailing 60-day volatility.
- **The term structure does dislocate.** On shock days the median near-minus-next spread move is 1–4 daily standard deviations: HO 4.2, CT 2.0, CL 1.6, CC 1.5.
- **What happens next depends on the root.** Within 3 days the spread reverted in 79% of shocks for CB and CT and in 60–65% for CL and DC. CSC and HO reverted only 43–47% of the time.
- **Neither rule is robust.** Following or fading the shock for 3–5 days (net of costs) has mixed signs across roots. The largest result was CL fade-5d at +6,722 (16 events, 53% wins). There are only 3–34 events per root, so nothing is significant.
- **Takeaway for the deck.** Shocks create the time-structure mismatches Nour described, and the CL K6–M6 path is the clearest example. Which way they resolve, and how fast, is root-specific. A tradable rule needs per-root calibration and more events than three years provide. The Bloomberg pull extends the history to 2019.

## C. Cross-underlying beta spreads (`beta_spreads.py`)
The rule was fixed before any results:
- rolling OLS beta on log price indexes;
- 60-day residual z-score; enter at |z| ≥ 2, exit at ≤ 0.5, stop at ≥ 4;
- time stop at 3× the residual half-life, between 3 and 20 days;
- no Johansen gate;
- P&L is per $100k of leg A notional.

| Pair | Window | Trades | Win rate | Net | t-stat | Holdout trades / net |
|---|---|---|---|---|---|---|
| CB/CSC | 1y | 16 | 0.62 | +29,895 | 0.74 | 4 / +11,713 |
| CB/CSC | 2y | 11 | 0.55 | −9,830 | −0.26 | 2 / +4,589 |
| CSC/ZO | 1y | 13 | 0.77 | +25,339 | 1.12 | 3 / +4,874 |
| CSC/ZO | 2y | 8 | 0.88 | +24,747 | 1.08 | 2 / −5,917 |
| CSC/DC | 1y | 16 | 0.50 | −7,844 | −1.12 | – |
| CB/DC | 1y | 11 | 0.64 | −1,477 | −0.05 | – |
| CL/HO | 1y | 13 | 0.46 | −20,942 | −1.19 | – |

- **Shorter windows without the Johansen gate raise CB/CSC from 1 trade to 11–16.** The sign flips between the 1-year and 2-year windows, so this is not evidence of edge.
- **CSC/ZO is the most stable of the five pairs.** It is positive in both windows with t ≈ 1.1, but that is still not significant.
- **A 3-year window is not testable yet.** The data starts in 2023, so a 3y window leaves no trading period. It needs the Bloomberg history.

## Caveats
- **Multiple testing.** Many roots, pairs and variants were examined. Every result is reported, and none is significant.
- **Closes are not settlements.** Thin back months, such as CB2 and ZO2, can carry stale prints. The Bloomberg pull uses PX_SETTLE. Realistic CB costs are about $490 per lot round trip (paper-trading observation), far above the 1-tick assumption.
- **Paper trading is not strategy evidence.** Automated execution never completed: the API returned no CSC quote, and D1 was closed by hand for −82.76 (`doc/paper/d1_closeout_20261204.md`). The paper account only illustrates execution costs and frictions.
