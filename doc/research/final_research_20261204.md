# p010 final research: term structure, volatility shocks, beta spreads

Follow-up to Nour's guidance on 2026-12-04. Scripts are in `scripts/research/`. Outputs go to `data/research/`, which is git-ignored; rerun the scripts to regenerate them.

## Data
- Databento CME/ICE dated-contract daily bars for CB, CSC, ZO, CL, HO, CT, CC, DC, ZR and RS.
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
| CB | 36 | +569 | 0.19 | 7 | −923 |
| CSC | 28 | +2,288 | 0.81 | 5 | +21 |
| ZO | 7 | +42 | 0.06 | 4 | +128 |
| CL | 37 | −12,628 | −1.42 | – | – |
| HO | 45 | −1,352 | −0.10 | – | – |
| CC | 38 | −7,160 | −1.43 | – | – |
| CT | 33 | −61 | −0.03 | – | – |
| DC | 29 | −3,263 | −1.10 | – | – |
| ZR | 8 | +245 | 0.41 | – | – |
| RS (CAD) | 24 | −348 | −0.99 | – | – |

- **Frequency is solved.** Most roots have 30–45 trades over about three years, against 1–2 for the original pairs strategy.
- **No edge after costs.** No root is significant, and at 3-tick costs every root is negative. Sensitivity runs (next+1 contract, entry 1.5, 5- or 20-day hold) move individual roots around but do not change this conclusion. Full output is in `data/research/calendar/summary.csv`.
- **The biggest losses were volatility-shock days.** Examples are CL K6/M6 in March–April 2026 (−8,552; CL above $100 and the front spread widening from 6 to 14) and HO J6/K6 (−7,899). Fading a term-structure dislocation while it is still widening loses money. This motivates part B.

## B. Volatility-shock event study (`vol_shock.py`)
- A shock is a day when the near contract's return is at least 3σ of its trailing 60-day volatility.
- **The term structure does dislocate.** On shock days the median near-minus-next spread move is 1–4 daily standard deviations: HO 3.9, CL 2.3, CT 2.0, CC 1.5.
- **What happens next depends on the root.** Within 3 days the spread reverted in 76–79% of shocks for CL, CT and CB, and in 67% for DC. HO and CSC reverted about 45% of the time.
- **Neither rule is robust.** Following or fading the shock for 3–5 days (net of costs) has mixed signs across roots. The largest results were HO follow-3d at +9,758 (18 events) and CL fade-3d at +4,961 (21 events). There are only 3–33 events per root, so neither result is significant.
- **Takeaway for the deck.** Shocks create the time-structure mismatches Nour described. Which way they resolve is root-specific: energy tends to continue, while dairy and cotton tend to revert at short horizons. A tradable rule needs per-root calibration and more events than three years provide. The Bloomberg pull should extend the history.

## C. Cross-underlying beta spreads (`beta_spreads.py`)
The rule was fixed before any results:
- rolling OLS beta on log price indexes;
- 60-day residual z-score; enter at |z| ≥ 2, exit at ≤ 0.5, stop at ≥ 4;
- time stop at 3× the residual half-life, between 3 and 20 days;
- no Johansen gate;
- P&L is per $100k of leg A notional.

| Pair | Window | Trades | Win rate | Net | t-stat | Holdout trades / net |
|---|---|---|---|---|---|---|
| CB/CSC | 1y | 15 | 0.53 | +29,983 | 0.71 | 4 / +12,089 |
| CB/CSC | 2y | 12 | 0.67 | +19,947 | 0.46 | 3 / +20,561 |
| CSC/ZO | 1y | 13 | 0.62 | +18,203 | 0.76 | 3 / +4,540 |
| CSC/ZO | 2y | 9 | 0.89 | +29,067 | 1.37 | 2 / −6,915 |
| CSC/DC | 1y | 17 | 0.53 | −11,561 | −1.40 | – |
| CB/DC | 1y | 9 | 0.44 | −26,484 | −0.85 | – |
| CL/HO | 1y | 21 | 0.48 | −7,363 | −0.28 | – |

- **Shorter windows without the Johansen gate raise CB/CSC from 1 trade to 12–15.** The P&L is positive in-sample and in the holdout, but the t-stat is below 1, so this is not evidence of edge.
- **A 3-year window is not testable yet.** The data starts in 2023, so a 3y window leaves no trading period. It needs the Bloomberg history.

## Caveats
- **Multiple testing.** Many roots, pairs and variants were examined. Every result is reported, and none is significant.
- **Closes are not settlements.** Thin back months, such as CB2 and ZO2, can carry stale prints. Realistic CB costs are about $490 per lot round trip (paper-trading observation), far above the 1-tick assumption.
