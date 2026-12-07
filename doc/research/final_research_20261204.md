# p010 final research: term structure, volatility shocks, beta spreads

Follow-up to Nour's guidance on 2026-12-04. Scripts are in `scripts/research/`. Outputs go to `data/research/` (Databento) and `data/research/bbg/` (Bloomberg); both are git-ignored, so rerun the scripts to regenerate them. Figures are in `doc/research/figures/bloomberg/` (primary) and `doc/research/figures/` (Databento cross-check).

**Primary data (updated 2026-12-07): Bloomberg settlements.**
- 64 generic tickers, pulled on campus on 12/07:
  - P1: UDA, CHE and DA tenors 1–8, O 1–4, CL and HO 1–8;
  - P2: C, CT, CC, RR and RS tenors 1–4.
- Daily from 2019-01-02 to 2026-12-07, with PX_SETTLE, PX_VOLUME, OPEN_INT and FUT_CUR_GEN_TICKER. The last field maps each row to a specific contract, so rolls are handled exactly as with dated contracts.
- Loader: `bloomberg_loader.py`. Every script takes `--bloomberg <values-only workbook>`.

**Cross-check against Databento.**
- Prices match on the same contract and date. The median gap is 1–16 ticks: 1 for CSC, 2 for DC, 6 for CB, 15 for CL.
- Daily changes correlate 0.83–0.97. The gap comes from settlement versus last-trade timing, so settlements are the cleaner input.
- Bloomberg quotes HO in cents/gal; the loader rescales it to $/gal.
- An earlier Databento run kept 3,703 Sunday partial-session bars, which are now dropped.

**Rules.** All rules were fixed before seeing results and were not tuned afterwards.
- Holdout: entries from 2026-05-01.
- Costs: 1 tick per leg per side plus $2.96 per contract per side. A 3-tick stress case is also run.

## A. Calendar spreads (`calendar_spreads.py`)
Rule:
- spread is near minus next contract, 1:1, with a 60-day z-score;
- enter at |z| ≥ 2, exit at ≤ 0.5, stop at ≥ 4, or exit after 10 days;
- roll 20 days before expiry or the delivery month.

Bloomberg, 2019-01 → 2026-04 in-sample, plus the 2026-05 → 2026-12 holdout:

| Root | Trades | Net (USD) | t-stat | Holdout trades | Holdout net |
|---|---|---|---|---|---|
| CB | 74 | −1,991 | −0.45 | 6 | +374 |
| CSC | 87 | −7,790 | −1.01 | 6 | +849 |
| DC | 92 | −3,549 | −0.47 | 5 | −219 |
| ZO | 83 | +1,667 | 0.50 | 5 | +453 |
| ZC (corn) | 67 | −5,118 | −2.32 | 8 | −245 |
| CL | 70 | −4,749 | −0.48 | 3 | +314 |
| HO | 90 | −6,748 | −0.51 | 5 | +6,329 |
| CC | 84 | −14,065 | −2.06 | 5 | −509 |
| CT | 72 | +1,043 | 0.26 | 6 | −791 |
| ZR | 59 | −829 | −0.07 | 7 | −373 |
| RS (CAD) | 65 | +368 | 0.16 | 6 | −129 |

- **Frequency is solved.** There are 59–92 trades per root over 7.3 years (8–12 a year), against 1–2 in total for the original pairs rule.
- **There is no edge.** No root is significantly positive. Corn and cocoa are significantly negative: a z-score fade loses on trending term structures. At 3-tick costs every root is negative in-sample.
- **Case study (Fig. 1): the CL K6/M6 spread in early 2026.**
  - The spread went from about 0.2 in February to 5.3 on March 6 and 13.9 in early April, then fell to about 7 by April 8.
  - The fade rule's first short (Mar 11–25) broke even at −2. The second (Mar 30 → Apr 2, a forced exit at the roll) lost −6,692.
  - Databento shows the same path.

## B. Volatility-shock event study (`vol_shock.py`)
- A shock is a near-contract daily move of at least 3σ of trailing 60-day volatility. There are 21–88 shocks per root in 2019–2026.
- **Term structures do dislocate.** The median same-day move in the near-minus-next spread is 1–3 daily standard deviations: HO 3.2, CL 2.1, CC 2.0, CSC and DC 1.8.
- **Recovery depends on the root (Fig. 3).** Within 3 days the spread reverted in:
  - 74% of shocks for CC, 65% for CT, 64% for RS and 59% for CB;
  - about 50% for CL and DC;
  - 38–43% for HO, ZO, ZR and CSC, which tend to keep moving in the shock direction.
- **Trading the shock (net of costs, 3–5-day holds).**
  - The one consistent pattern is HO continuation: following the shock for 3 days made +15,375 over 37 events with 62% winners, and fading it lost −17,494.
  - Elsewhere the signs are mixed and none is significant.
- **Takeaway.** Shocks do create the time-structure mismatches Nour described, but whether to fade or follow is root-specific. Energy (HO) continues; softs and cotton revert. A rule would have to be calibrated per root and validated out of sample.

## C. Cross-underlying beta spreads (`beta_spreads.py`)
Rule:
- rolling OLS beta on log price indexes;
- 60-day residual z-score; enter at |z| ≥ 2, exit at ≤ 0.5, stop at ≥ 4;
- time stop at 3× the residual half-life, between 3 and 20 days;
- no Johansen gate;
- P&L is per $100k of leg A notional.

Bloomberg 2019–2026 (trades / net / t-stat):

| Pair | 1-year window | 2-year window | 3-year window |
|---|---|---|---|
| CB/CSC | 31 / −59,413 / −1.00 | 14 / −14,728 / −0.40 | 7 / +5,026 / 0.26 |
| CSC/DC | 41 / −31,708 / −3.11 | 31 / −18,159 / −1.70 | 22 / −13,200 / −1.69 |
| CB/DC | 28 / −58,771 / −1.05 | 18 / −11,033 / −0.26 | 9 / +22,967 / 0.77 |
| CSC/ZO | 30 / −70,294 / −1.41 | 30 / −4,799 / −0.10 | 22 / +4,930 / 0.12 |
| ZC/ZO | 30 / −24,747 / −0.72 | 34 / −5,008 / −0.13 | 26 / +16,186 / 0.51 |
| CL/HO | 46 / +1,440 / 0.03 | 34 / +15,306 / 0.43 | 30 / +34,433 / 1.61 |

- **Longer windows are better for every pair.** The 1-year window is the worst in all six. This supports Nour's "2–3 years, not shorter": 1-year betas are too noisy (Fig. 4). The CB/CSC 1-year beta swings between −1 and +3.3.
- **Even so, nothing is significant.** The best case is CL/HO with a 3-year window (t = 1.61). CSC/DC is significantly negative at 1 year.
- **The earlier positive results did not hold up.** On the short Databento sample (2023–2026), CB/CSC and CSC/ZO at 1 year looked positive (+29,895 and +25,339). Over 2019–2026 both are clearly negative, so those results were specific to that sample.

## Conclusions for the deck
1. Nour's two spread families fix trade frequency: from 1–2 trades to 8–12 a year per root.
2. Frequency is not edge. After realistic costs, no calendar or beta rule is significant over 2019–2026, and short-sample positives disappear with longer history.
3. Volatility shocks do dislocate term structures. The direction of the resolution is root-specific, and HO continuation is the only consistent pattern.
4. Window length matters: 2–3-year betas beat 1-year betas for every pair.

## Caveats
- **Multiple testing.** 11 roots, 6 pairs and several variants were examined. Every result is reported.
- **The holdout is short.** 2026-05 → 2026-12 has only 3–8 trades per root.
- **Costs are conservative only for liquid contracts.** The 1-tick cost understates thin back months. Realistic CB costs are about $490 per lot round trip (paper-trading observation).
- **Paper trading is not strategy evidence.** Automated IBKR execution never completed because there was no real-time CSC quote. D1 was closed by hand for −82.76 (`doc/paper/d1_closeout_20261204.md`).
