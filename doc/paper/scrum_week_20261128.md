# Weekly SCRUM Form Answers — Week Ending 2026-11-28

- **Course / Project:** IEOR 4511 — Project p010 (Blackbird proxy commodity pair-trading strategy)
- **Prepared by:** Pu Chen (Pair: `CB/CSC`)
- **Team:** Alexandre Amalric, Honghui Zhou, Jiayu Zhang, Junhao Xu, Niki Wang, Pu Chen, Yintong Su
- **Status:** Short draft — replace `[...]` placeholders before submitting (2–4 short lines, ~40–80 words per answer).

---

## 1. GOALS: what were your goals for the past week?

We are replicating, auditing, and improving Nour's Blackbird proxy pair-trading strategy across 14 pairs (~2 per member) before forward-testing on IBKR Paper.
[Confirm teammates' specific past-week goals across their pairs.]
For my pair (CB/CSC), my goals were to set up IBKR Paper trading, connect it to the strategy, and start forward testing.

## 2. EFFICACY: how well did you do this week on each task (on-track / off-track)?

- **CB/CSC offline (on-track):** I chose CB/CSC, verified signal/reconciliation, built a paper-only order script, set up IBKR Paper, and prepped Nour's update.
- **CB/CSC live (off-track/partial):** started late (Nov 25); no main signal yet; diagnostic D1 filled CSC while CB stayed unfilled (one-leg risk) and left an unexplained NAV gap.
- **Team:** Alexandre sent Nour his findings (trades too rarely); [confirm teammates' on-track/off-track status].

## 3. EFFORT: how many hours did each team member contribute?

We have not collected weekly hour logs yet; placeholders for all seven members:
- Alexandre Amalric: [Alexandre Amalric: X h]; Honghui Zhou: [Honghui Zhou: X h]; Jiayu Zhang: [Jiayu Zhang: X h]
- Junhao Xu: [Junhao Xu: X h]; Niki Wang: [Niki Wang: X h]; Pu Chen: [Pu Chen: X h]; Yintong Su: [Yintong Su: X h]
- Team total: [Team total: X h] [confirm hours before submitting].

## 4. PROGRESS: did you accomplish them?

We made partial progress. On CB/CSC, I completed IBKR Paper setup, the audited signal/order/reconciliation pipeline, my first D1 trade and Nov 27 reconciliation, plus Nour's update (Friday call moved to next Friday).
However, live testing started late (Nov 25), the main strategy has no fill yet, D1 remains single-legged (CB unfilled), and an unexplained NAV residual remains.
Alexandre shared his results with Nour; [confirm completion status for Honghui, Jiayu, Junhao, Niki, Yintong, and the 3 data-missing pairs].

## 5. TASKS: what are the new tasks for this week (assignments for each team member)?

- **Team:** We will align on Nour's template by Friday, discuss longer history/intraday data, unify scripts, and resolve missing data (TT/ZS, TT/TT2, C/CC) [assign owner].
- **Pu Chen (I):** I will fill CB or flatten D1 Mon 11-30, start shadow window, run daily scripted exports (no mobile orders), run ~12-02 exit, and prep Nour results.
- **Teammates:** Alexandre Amalric [confirm pair/data tasks]; Honghui Zhou, Jiayu Zhang, Junhao Xu, Niki Wang, Yintong Su [confirm pair/weekly tasks].

## 6. OBSTACLES: what problems need to be solved this week?

- **Strategy & liquidity:** The strategy trades too rarely to evaluate (shared with Alexandre), and CB's thin liquidity creates one-leg fill risk.
- **Broker & data:** IBKR API only returns recent executions (requiring daily exports), my NAV residual needs settlement prices, and 3 pairs (TT/ZS, TT/TT2, C/CC) lack data.
- **Coordination:** We need one common results format for Nour [confirm any teammate obstacles].

## 7. PRIORITIES: what are their priorities?

We have not finalized priority rankings as a team, so I propose [confirm ranking with team]:
- [P1 - confirm]: Daily scripted exports (avoid API execution loss) and Mon 11-30 CB fill/flatten (clear one-leg risk).
- [P2 - confirm]: Shared Nour results template before Friday and start shadow window to study the entry filter.
- [P3 - confirm]: Settlement-price NAV check, longer-history/intraday discussion, and missing data for TT/ZS, TT/TT2, C/CC [confirm urgency].

## 8. SOLUTIONS: what are the solutions (assignments for each team member)?

- **Team:** We will use daily scripted exports, pre-registered fill/flatten rules, a shadow filter test, longer-history/intraday discussion, shared pipeline scripts, and one Nour template by Friday.
- **Pu Chen (I):** I will share my scripts, run daily exports, apply Mon 11-30 rules, start the shadow window, and check settlement prices.
- **Teammates:** Alexandre Amalric [confirm longer-history/intraday lead]; Honghui Zhou, Jiayu Zhang, Junhao Xu, Niki Wang, Yintong Su [confirm script, template, or missing-data task for each].

---

## Placeholders Pu Must Fill

Before pasting into the IEOR 4511 SCRUM form, replace or confirm every placeholder below (context from earlier pair claims: `CB/ZO`, `RS/ZW`, `ZO/ZR`, `DA/ZO`, `CL/HO`, `HO/HO2`, `GC/GC2`, `ZS/ZW` have unconfirmed/partial owners; `TT/ZS`, `TT/TT2`, `C/CC` lack data):

1. **Q1 (GOALS):**
   - `[Confirm teammates' specific past-week goals across their pairs.]` — add teammates' past-week goals if shared before submission.
2. **Q2 (EFFICACY):**
   - `[confirm teammates' on-track/off-track status]` — confirm on-track/off-track status for Alexandre Amalric, Honghui Zhou, Jiayu Zhang, Junhao Xu, Niki Wang, and Yintong Su.
3. **Q3 (EFFORT):**
   - `[Alexandre Amalric: X h]`, `[Honghui Zhou: X h]`, `[Jiayu Zhang: X h]`, `[Junhao Xu: X h]`, `[Niki Wang: X h]`, `[Pu Chen: X h]`, `[Yintong Su: X h]` — fill weekly hours for each member.
   - `[Team total: X h]` and `[confirm hours before submitting]` — enter the total and remove the note.
4. **Q4 (PROGRESS):**
   - `[confirm completion status for Honghui, Jiayu, Junhao, Niki, Yintong, and the 3 data-missing pairs]` — confirm each teammate's completion status and any progress on `TT/ZS`, `TT/TT2`, `C/CC`.
5. **Q5 (TASKS):**
   - `[assign owner]` — name who owns resolving missing data for `TT/ZS`, `TT/TT2`, and `C/CC`.
   - `[confirm pair/data tasks]` (Alexandre Amalric) — confirm Alexandre's assigned pairs (`CL/HO` and second pair) and follow-up work.
   - `[confirm pair/weekly tasks]` (Honghui Zhou, Jiayu Zhang, Junhao Xu, Niki Wang, Yintong Su) — fill each member's assigned pairs and weekly tasks.
6. **Q6 (OBSTACLES):**
   - `[confirm any teammate obstacles]` — add any teammate-specific blockers or remove if none.
7. **Q7 (PRIORITIES):**
   - `[confirm ranking with team]`, `[P1 - confirm]`, `[P2 - confirm]`, `[P3 - confirm]`, `[confirm urgency]` — confirm the proposed priority order and missing-data urgency with the team.
8. **Q8 (SOLUTIONS):**
   - `[confirm longer-history/intraday lead]` (Alexandre Amalric) — confirm whether Alexandre is leading the longer-history/intraday discussion.
   - `[confirm script, template, or missing-data task for each]` (Honghui Zhou, Jiayu Zhang, Junhao Xu, Niki Wang, Yintong Su) — assign script adoption, Nour template entries, and missing data (`TT/ZS`, `TT/TT2`, `C/CC`) per member.
