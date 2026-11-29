# Weekly SCRUM Form Answers — Week Ending 2026-11-28

- **Course / Project:** IEOR 4511 — Project p010 (Blackbird proxy commodity pair-trading strategy)
- **Prepared by:** Pu Chen (Pair: `CB/CSC`)
- **Team:** Alexandre Amalric, Honghui Zhou, Jiayu Zhang, Junhao Xu, Niki Wang, Pu Chen, Yintong Su
- **Status:** Draft — replace all `[...]` placeholders before submitting (form limit: < 2,000 characters per answer; target: 300–900 characters).

---

## 1. GOALS: what were your goals for the past week?

For project p010, we are working to replicate, audit, and improve Nour's Blackbird proxy commodity pair-trading strategy (cointegration mean reversion) and forward-test it on IBKR Paper across 14 pairs (~2 per member). [Confirm teammates' specific past-week goals across their assigned pairs.] For my pair (CB/CSC), my goals for the past week were to set up IBKR Paper trading, connect it to the strategy, and start forward testing.

## 2. EFFICACY: how well did you do this week on each task (on-track / off-track)?

For CB/CSC, offline work was on-track: I chose CB/CSC over CSC/ZO after auditing, matched 1,188/1,188 replay decisions with my daily signal, topped up Databento to 2026-11-24 (~$0.05), built the reconciliation pipeline and guarded paper-only order/export script (40 tests passing), set up IBKR Paper (TWS) + API export, reconciled -2 CSC on 2026-11-27, and prepared Nour's update deck/email. Live was off-track/partial: paper trading started late (Nov 25) due to replication/code fixes; the main version has no signal yet (z -2.54, not turning back; Johansen fails); diagnostic D1 (relaxed Johansen) filled CSC sell 2 (1.583/1.582; $2.96 commission each) while CB did not fill (requoted at 135.975), leaving one leg; and $44.77 NAV change is unexplained. For our team, Alexandre sent Nour his results (CL/HO flat since spring 2025); [confirm on-track/off-track status for Alexandre and teammates].

## 3. EFFORT: how many hours did each team member contribute?

We have not yet collected individual hour logs for the past week. Below are placeholders for each team member:
- Alexandre Amalric: [Alexandre Amalric: X h]
- Honghui Zhou: [Honghui Zhou: X h]
- Jiayu Zhang: [Jiayu Zhang: X h]
- Junhao Xu: [Junhao Xu: X h]
- Niki Wang: [Niki Wang: X h]
- Pu Chen: [Pu Chen: X h]
- Yintong Su: [Yintong Su: X h]
Team total: [Team total: X h]. [Confirm hours before submitting.]

## 4. PROGRESS: did you accomplish them?

We made partial progress overall. On CB/CSC, I met my setup and audit goals: chose CB/CSC, matched 1,188/1,188 backtest replay decisions, updated Databento to 2026-11-24, built the paper-only order/export and reconciliation scripts (40 tests passing), configured IBKR Paper (TWS), placed D1's first orders on Nov 25, completed the Nov 27 reconciliation (-2 CSC), and prepared Nour's update deck and email. However, paper trading started late (Nov 25), I have no main-strategy fill yet (~0.4 trades/year historically), D1 remains single-legged with CB unfilled, and $44.77 of NAV change is unexplained. For our team, Friday's call with Nour moved to next Friday, Alexandre sent Nour his results on methodology and trade frequency, and [confirm completion status for Honghui, Jiayu, Junhao, Niki, Yintong, and the 3 data-missing pairs].

## 5. TASKS: what are the new tasks for this week (assignments for each team member)?

As a team, we need to agree on one results template before next Friday's call with Nour, discuss longer history/intraday data, adopt a shared pipeline, and address missing data for TT/ZS, TT/TT2, and C/CC [assign owner]. Member tasks:
- Pu Chen (I): On Mon 11-30, I will fill CB or flatten D1 per the pre-registered amendment and start the shadow window; run daily top-up -> signal -> scripted orders (no mobile orders) -> export -> reconcile -> archive; ~12-02 execute D1's 40-day time exit for a full cycle; optionally check IBKR vs Databento closes; prepare results for Nour's call.
- Alexandre Amalric: [confirm pair tasks and longer-history/intraday follow-up]
- Honghui Zhou: [confirm pair & weekly tasks]
- Jiayu Zhang: [confirm pair & weekly tasks]
- Junhao Xu: [confirm pair & weekly tasks]
- Niki Wang: [confirm pair & weekly tasks]
- Yintong Su: [confirm pair & weekly tasks]

## 6. OBSTACLES: what problems need to be solved this week?

We face six obstacles this week:
1. Trade scarcity: the strategy trades too rarely to evaluate (CB/CSC ~0.4 trades/year; Alexandre's CL/HO had 2 trades in 3 years on TradingView and is flat since spring 2025).
2. CB illiquidity: CB's bid-ask spread is ~$490/contract vs $2 assumed, creating one-leg fill risk (seen in D1's unfilled CB leg).
3. API execution limit: IBKR API only returns recent executions, requiring daily exports.
4. NAV discrepancy: $44.77 of my NAV change is unexplained and needs settlement prices.
5. Data gaps: 3 pairs (TT/ZS, TT/TT2, C/CC) lack data.
6. Team alignment: we need one common results format for Nour. [Confirm any additional teammate obstacles.]

## 7. PRIORITIES: what are their priorities?

Because we have not finalized priority rankings as a team, I propose this order [confirm priority ranking with team]:
1. [P1 - confirm]: Daily scripted runs/exports (so IBKR API executions are not lost) and Mon 11-30 CB fill/flatten (to clear one-leg risk).
2. [P2 - confirm]: Agree on a shared results template for Nour before next Friday and start the shadow window to study the blocking entry filter.
3. [P3 - confirm]: Explain the $44.77 NAV residual via settlement prices and discuss Alexandre's longer-history/intraday proposal.
4. [P4 - confirm]: Source missing data for TT/ZS, TT/TT2, and C/CC [confirm urgency with pair owners].

## 8. SOLUTIONS: what are the solutions (assignments for each team member)?

Our planned solutions: (1) daily scripted runs and exports; (2) pre-registered fill/flatten rules; (3) a shadow version to study the blocking filter; (4) team discussion on longer history/intraday data (Alexandre's suggestion); (5) sharing my signal/order/reconciliation scripts across pairs; (6) agreeing on one results template before Friday. Assignments:
- Pu Chen (I): I will share my scripts, run daily pipeline/exports, apply Mon 11-30 CB fill/flatten, start the shadow window, and check settlement prices.
- Alexandre Amalric: lead longer-history/intraday discussion [confirm].
- Honghui Zhou: [confirm script/template/missing-data task]
- Jiayu Zhang: [confirm script/template/missing-data task]
- Junhao Xu: [confirm script/template/missing-data task]
- Niki Wang: [confirm script/template/missing-data task]
- Yintong Su: [confirm script/template/missing-data task]

---

## Placeholders Pu Must Fill

Before pasting into the IEOR 4511 SCRUM form, replace or confirm every placeholder below (note from earlier pair claims: `CB/ZO`, `RS/ZW`, `ZO/ZR`, `DA/ZO`, `CL/HO`, `HO/HO2`, `GC/GC2`, `ZS/ZW` have unconfirmed/partial owners, and `TT/ZS`, `TT/TT2`, `C/CC` lack data):

1. **Q1 (GOALS):**
   - `[Confirm teammates' specific past-week goals across their assigned pairs.]` — add teammates' past-week goals if shared before submission, or leave brief confirmation.
2. **Q2 (EFFICACY):**
   - `[confirm on-track/off-track status for Alexandre and teammates]` — confirm whether Alexandre Amalric, Honghui Zhou, Jiayu Zhang, Junhao Xu, Niki Wang, and Yintong Su were on-track or off-track on their pair tasks.
3. **Q3 (EFFORT):**
   - `[Alexandre Amalric: X h]`, `[Honghui Zhou: X h]`, `[Jiayu Zhang: X h]`, `[Junhao Xu: X h]`, `[Niki Wang: X h]`, `[Pu Chen: X h]`, `[Yintong Su: X h]` — enter actual weekly hours for every member.
   - `[Team total: X h]` — sum of all 7 members' hours.
   - `[Confirm hours before submitting.]` — remove after filling hours (or replace with a brief breakdown if needed).
4. **Q4 (PROGRESS):**
   - `[confirm completion status for Honghui, Jiayu, Junhao, Niki, Yintong, and the 3 data-missing pairs]` — confirm each teammate's completion status and any progress on `TT/ZS`, `TT/TT2`, `C/CC`.
5. **Q5 (TASKS):**
   - `[assign owner]` — name who owns resolving missing data for `TT/ZS`, `TT/TT2`, and `C/CC`.
   - `[confirm pair tasks and longer-history/intraday follow-up]` (Alexandre Amalric) — confirm Alexandre's assigned pairs (`CL/HO` and second pair) and follow-up work.
   - `[confirm pair & weekly tasks]` (Honghui Zhou, Jiayu Zhang, Junhao Xu, Niki Wang, Yintong Su) — fill each member's specific pair(s) and weekly tasks.
6. **Q6 (OBSTACLES):**
   - `[Confirm any additional teammate obstacles.]` — add any blockers reported by teammates or delete if none.
7. **Q7 (PRIORITIES):**
   - `[confirm priority ranking with team]`, `[P1 - confirm]`, `[P2 - confirm]`, `[P3 - confirm]`, `[P4 - confirm]`, `[confirm urgency with pair owners]` — confirm the proposed priority order with teammates and remove `- confirm` tags once agreed.
8. **Q8 (SOLUTIONS):**
   - `[confirm]` (Alexandre Amalric) — confirm whether Alexandre is leading the longer-history/intraday discussion.
   - `[confirm script/template/missing-data task]` (Honghui Zhou, Jiayu Zhang, Junhao Xu, Niki Wang, Yintong Su) — assign each teammate's specific solution tasks (adopting Pu's scripts, filling the Nour results template, or sourcing missing data for `TT/ZS`, `TT/TT2`, `C/CC`).
