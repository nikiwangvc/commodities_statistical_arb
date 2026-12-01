# Paper-trading readiness audit and candidate pair (T-A, 2026-11-25)

Scope: read-only audit for a manual IBKR Paper forward test (offline signal → Pu places orders →
offline reconciliation). No broker connection, no backtest rerun, nothing under `src/**` edited.
New counts come from `scripts/paper/audit_counts.py` (read-only), run on the reviewed roll-v2
evidence (`…/roll-v2-backtest/data/future/backtest/roll_v2_20261112/comparison/corrected_v3`,
`v1_control/<pair>/decision_audit.csv`) and the price build
`C:\CU\IEOR 4511\pdf14_collection_work\continuous_20261105` (`*_unadjusted.csv`,
`roll_schedule.csv`). Those count results are cited as **[AC]** below. The evaluation window is
2023-11-20..2026-04-10 (`roll_v2_results.md:11`).

**Headline caveats.** (1) The reviewed backtests lose money on both pairs, both accounting bases
and all roll variants (`roll_v2_results.md:3`, `:25-38`). The paper trial tests the *plumbing*
(signals, tickets, fills, reconciliation), not edge. (2) The latest available data ends
**2026-04-10**, seven months before today. Every "current" number in §5 is stale. The T-B signal
program must get data through the run date before any ticket is valid.

## 1. Candidate: **CB/CSC** (butter / cash-settled cheese)

| criterion | CB/CSC | CSC/ZO | favours |
|---|---|---|---|
| Liquidity: front-contract daily volume, eval window [AC] | CB median 38.5, p10 11, 21.8% of days < 20 lots; CSC median 166.5, p10 72.1 | CSC as left; ZO median 358, p10 176.8, min 20 | CSC/ZO |
| 1–2 lot order vs volume [AC] | 2 CB lots = 5.2% of median and 18% of p10 days; last 60 bars median 55.5 | a 3–6 ZO hedge (h≈3.1 [AC]) is 0.8–1.7% of ZO median | CSC/ZO (but CB is fine at 1–2 lots) |
| Hedge-ratio stability | The only traded fit (β 0.6468) is stable: ±10-bar windows give 0.629–1.046, and Johansen passes 20 of 21 (`beta_stability.md:14-17`, `:61`). Across all fits it is unstable (0.346–12.53) | β ranges 0.738–50.7. The trade-2 β 18.32 is a knife-edge outlier, which made the trade effectively an outright ZO short (`beta_stability.md:12-14`, `:18-41`) | **CB/CSC** |
| Exchange / session | Both CME dairy (`src/config/universe_future.json`). Calendar: 0 dates only in CB, 10 only in CSC [AC]. A BAG combo stays on one exchange (`adapter.py:373`) | CME vs CBOT: 6 only-CSC and 3 only-ZO dates [AC]. The live BAG falls back to SMART cross-exchange routing (`adapter.py:372-373`) | **CB/CSC** |
| Roll frequency | Both monthly: 29 front rolls each, about 12.1 per year, median 30/27 days apart [AC]. The 40-day V1 trade rolled both legs (`real_contract_pnl.md:27-30`) | ZO: 11 rolls, 4.6 per year, median 74 days [AC] | CSC/ZO |
| Roll-induced distortion | Delayed-roll variant: 24 candidate changes, max \|Δβ\| 6.12 (`roll_v2_results.md:58`). Source drops 14 CB-held dates (`:17`) | 9 candidate changes, max \|Δβ\| 40.0 (`:60`). A ZO roll jump created the β 18.3 outlier (`beta_stability.md:27-36`) | tie (both material) |
| Economic linkage | Both are milk-component products priced off the same dairy complex | Cheese vs oats: weak, at most through feed cost | **CB/CSC** |
| Signal frequency, main rules [AC] | 18 crossings, 1 entry (0.42 entries/yr). Johansen passes on 8.4% of eval rows | 12 crossings, 2 entries (0.84/yr). Johansen passes on 33.6% | CSC/ZO |

**Decision: CB/CSC.** It wins on the criteria that decide whether a paper fill means anything:
hedge-ratio integrity, a shared exchange and session (single-exchange combo, no calendar
mismatch on CB), and a real economic link. CSC/ZO's extra frequency comes from fits with
unstable β, and its one winner was an outright ZO bet (`beta_stability.md:39-41`). Costs of this
choice: thin CB volume (paper fills will be optimistic), monthly rolls on both legs (expect about
2 rolls per 40-day hold), and rare Johansen passes, so the main version will usually be silent
(§5). The shadow version (§4) is the mitigation.

### Pre-registered paper sizing rule (replaces the backtest's 5%-of-NAV risk sizing)

Basis: raw closes of the **dated contracts being traded** × point value (CB 200, CSC 20000, ZO 50
USD per quoted unit; `v1_audit_runs.md:68-76`, `pdf14_cb_csc_zo_v1.json` `pairs.multipliers`).
Never use ratio-adjusted levels for sizing: native sizing on index levels distorts raw exposure
(`roll_v2_results.md:5`, e.g. 81 vs 120 CSC on the same raw fill).

1. Contract ratio: h = |β| · (P_CB·200) / (P_CSC·20000). This is the ratio inside
   `dollar_neutral_qty` (`src/engine/data/math_utils.py:55-60`), evaluated on raw prices.
2. n_CB = 1. Use n_CB = 2 only if |round(h) − h| / h > 0.25 at n_CB = 1. **n_CB is never more
   than 2.**
3. n_CSC = round(n_CB · h). Trade only if 1 ≤ n_CSC ≤ 8. Otherwise write no ticket and set
   `block_reason=size_out_of_range` (this guards against knife-edge β such as 18.3).
4. Exits, stops, time exits and rolls close or roll the **actual** quantities from
   `positions_input.csv`, not recomputed targets.

Example at the last available bar (2026-04-10, β 3.6655, CBM6 183.75 → $36,750 per contract,
CSCM6 1.697 → $33,940): h = 3.97, so the rule gives 1 CB / 4 CSC [AC]. CSC is 2.4% of its
median volume. With the traded 2024 fit (β 0.6468; CBG5 263.5, CSCG5 1.82;
`real_contract_pnl.md:27-28`) the rule gives h = 0.94, so 1 CB / 1 CSC.

## 2. Check matrix (reviewed backtest vs protected live path)

"Verified" means checked by a reviewed run. Live path is `src/runners/future/**`,
`src/strategies/live/future/**`, `src/brokers/ib/**` and the shared modules they call
(`src/engine/execution/*`, `src/strategies/live/base/strategy.py`). Live references are at the
current commit.

| item | reviewed backtest | verified? | protected live path today | gap |
|---|---|---|---|---|
| **A04 two-leg alignment** | The synchronized runner calls the pair only when both legs share a timestamp | **YES**: 0 mismatched decisions; native unsync has 100% stale leg B (`time_sync_test.md:16-30`) | Buffers both legs and processes only when the dates are equal (`bars.py:50-54`). Each symbol's close is detected independently (`daily_handler.py:29-31`). Closes are IB `TRADES`/RTH (`adapter.py:486-487`) | Small. The close definition (IB last trade vs Databento close) is unverified, so T-B/T-C must log `bar_date` per leg |
| **Signal → order timing** | Signal on close D, published D+1, fill at the next paired close (`roll_v2_results.md:19`, `v1_audit_runs.md:81-84`) | **YES** (`roll_v2_results.md:19`, review PASS) | The close of D is detected on the first poll of D+1 (`daily_handler.py:26-31`). TWAP MKT slices start immediately (`entry_execution.py:23-93`, `bars.py:91`) and fire one per 5-min poll (`daily_handler.py:94-96`, `twap.py:201-273`). **The fill is intraday D+1, not the D+1 close** | Timing differs from the backtest. Manual path: Pu places MOC/MKT near the D+1 close and records `signal_bar_date` |
| **Dated contract and raw price** | Real ledger trades raw dated contracts and reconciles to 1e-7 (`roll_v2_results.md:15`, `:107`; `real_contract_pnl.md:5-7`). Native sizing uses index levels (`roll_v2_results.md:5`) | **Accounting YES / raw sizing NOT TESTED** (`roll_v2_results.md:5`) | Orders use `ibi.Future(symbol, exchange)` with **no expiry** (`adapter.py:158`). That is ambiguous and not tied to the `LiveContractManager` front. Strategy prices are ratio-adjusted (`roll.py:301`, `manager.py:370-372`). Entry notional = qty × **adjusted** price (`entry_execution.py:73`), then ÷ **live raw** price (`order.py:91-93`) → contracts scale by adj_factor (CB adj 385.47 vs raw 263.5 → ×1.46, `v1_audit_runs.md:77-80`) | **Critical.** Contract identity and size are both wrong after the first roll |
| **A10 multipliers** | V1 200 / 20000 / 50 (`v1_audit_runs.md:68-76`) | **YES** (V0 vs V1 signals identical, sizing fixed) | `mult` comes from `lags_future.json` `multiple` (`runners/common/base.py:126`, `:148`). There is no CB/CSC entry. `universe_future.json` has CB 20000 and ZO 5000 (100× too high) | Config needs a CB/CSC entry with 200/20000. `src/config/lags_future.json` is not in the protected list, but it is read by the live path |
| **A07 commission / slippage** | $2/contract/side. Slippage 0.003 configured but **not charged** (`roll_v2_results.md:51`). The A07 run costs $50,030.25 on the one CB/CSC trade (`v1_audit_runs.md:22`) | **Fees YES / slippage NO** | No commission or fill accounting: no `execDetails` or `commissionReport` anywhere in the live path (grep, this commit) | Use IBKR Flex commissions (T-C). Pre-register slippage as 1 tick per side: CB 0.025 = $5, CSC 0.001 = $20 [AC] |
| **A08 roll handling** | Fixed inherited volume schedule (29/29/11 volume rolls [AC]). OLD close / NEW open at raw closes, roll fees charged, regression checks (`roll_v2_results.md:13`, `:15`, `:109`). The IB stitcher was never exercised (`time_sync_test.md:97-99`) | **Offline YES; live causal selection NO** (`roll_v2_results.md:13`, `:144`) | Rolls on calendar (expiry − 5 d) **or** back volume > front (`manager.py:313-326`); this rule differs from the backtest schedule. `adj_factor *= back/front` (`manager.py:339-340`). BAG MKT roll (`roll.py:228-247`, `adapter.py:237-312`). A pending roll is marked failed on restart, not resumed (`live/base/strategy.py:161-183`). Intraday stop uses **raw** closes (`daily_handler.py:24`, `:85-88`) against β/μ/σ fitted on **adjusted** prices (`bars.py:117-122`) | **Critical.** After the first live roll the intraday z is biased by (ln f_A − β ln f_B)/σ, which can be several σ and can trigger spurious stops |
| **A06 position on submit vs fill** | Positions from native fills; the ledger reconciles daily, leg and segment (`roll_v2_results.md:107`) | **YES** | DB position written at signal time with model qty and adjusted price (`live/base/strategy.py:290-311`). TWAP `executed_qty` is incremented **before** the order is placed (`twap.py:232-244`), so it counts submissions, not fills | **Critical.** Position = intent |
| **Partial / reject / one-leg fills** | Native partial fills aggregated per leg event (`roll_v2_results.md:19`). Rejects not modelled. A14 cancels whole entries (`v1_audit_runs.md:90-96`) | Partial: YES. Reject / one-leg: **NOT TESTED** | Only an exception from `placeOrder` rolls a slice back (`twap.py:255-269`). There is no `orderStatus` handling. Exit closes model `_net_qty` (`exit_execution.py:80-81`), not broker positions. The one-leg path exists (`exit_execution.py:113-142`) | **High.** A rejected or one-leg BAG leaves a naked leg undetected. Manual path: T-C flags any ticket whose two legs differ in filled qty |
| **A03 per-trade PnL from fills** | A03 fill-based PnL = native (`v1_audit_runs.md:23`, `:29-30`). Raw-contract segments (`real_contract_pnl.md:25-30`) | **YES** | No per-trade PnL. NAV = account `NetLiquidation` (`core.py:98-103`, `adapter.py:166-175`), and that NAV also sizes trades (`signals.py:204-214`) | Per-trade PnL only from T-C fills × multiplier − commission |
| **A14 capacity** | At $10m all entries are cancelled under the 1% volume cap: 4 CB/CSC, 8 CSC/ZO (`v1_audit_runs.md:25`, `:42`). A 66-lot CB order on a 42-lot day (`:93-94`) | **YES: not executable at $10m** | The cap code exists, but the base `_entry_daily_volumes` returns None (`signals.py:238-244`) and the live config builder sets no cap (`runners/common/base.py:145-168`). Size = 5% of the whole paper account's NAV | **High.** No hard lot cap. Manual path: the §1 rule caps CB at 2 |

## 3. Protected-path change list (optional automated path, ≤ 2 weeks). Needs Pu's approval; not implemented

In priority order. Verify every item offline with a fake `IBAdapter` (records `placeOrder` calls,
scripted `orderStatus` / `execDetails`) and a replay of `continuous_20261105` bars through
`_check_roll_and_dispatch`. Pass when tickets and positions match the T-B / T-C files.

| # | file : function | change | risk | offline verification |
|---|---|---|---|---|
| 1 | `brokers/ib/adapter.py: _get_qualified_contract`, `place_spread_combo_order`, `place_market_order` | Take an explicit qualified dated contract (`localSymbol` / `conId`) from `LiveContractManager.current_front`. Fail if qualification is ambiguous | Wrong contract traded or orders failing | Fake IB asserts the conId equals the manager front on every call, across a replayed roll |
| 2 | `strategies/live/future/entry_execution.py: _execute_twap_entry`; `engine/execution/order.py: build_entry_place_fn` | Size in contracts from **raw** dated prices × multiplier (the §1 rule). Remove the notional ÷ live-price conversion. Add a hard `max_contracts_a/b` | Over- or under-sizing (×adj_factor today) | Replay: qty is identical to the T-B `order_ticket.csv` for the same bar |
| 3 | `engine/execution/twap.py: tick_one`; `adapter.py` (new fill / `orderStatus` / `commissionReport` handlers); `live/base/strategy.py: _enter_tranche` | Update `executed_qty` and DB positions **on fill**, not on submit. Store fills with `orderRef` = ticket_id | State drift, double orders on restart | Scripted partial / reject / one-leg sequences. Positions equal the sum of fills |
| 4 | `strategies/live/future/bars.py: on_5min_bar`; `runners/future/daily_handler.py: _run_intraday_tick` | Adjust intraday prices with the same `mgr.adjust_price` before the stop z (or disable the intraday stop; the backtest stop is EOD only) | Spurious stops after each roll | Replay across a CB roll: intraday z equals EOD z at the same price |
| 5 | `exit_execution.py: _execute_twap_exit`; `live/base/strategy.py: _reconcile` | Close and roll **broker** positions (`get_open_positions`), and alert on any mismatch with the DB | Naked legs after a one-leg fill | Fake broker positions ≠ DB → alert, no blind exit |
| 6 | `runners/future/roll.py: _schedule_roll_twap`; `contracts/manager.py: on_new_bar` | Use the backtest roll rule (pre-registered volume rule, raw OLD close / NEW open). Make roll orders resumable after a restart | Roll timing differs from the evidence; stuck rolls | Replay 2023–2026: live roll dates vs `roll_schedule.csv` (the 6 CB late switches are known, `roll_v2_results.md:13`) |
| 7 | `runners/common/base.py: _build_strategy_config` (shared) + new config entry | Pass multipliers 200/20000, `max_volume_participation`, and a per-pair NAV instead of the account NetLiquidation | Over-sizing | Unit test the config build |
| 8 | `strategies/live/future/entry_execution.py` / scheduling | Execute at the next paired close (MOC) instead of immediate intraday TWAP, to match the evidence | Timing mismatch with the backtest | Replay: fill date = D+1 close |

## 4. Shadow version: blocked-crossing counts and the pre-registered relaxation

Counts are flat-position threshold crossings (prev |z| > 2, back inside; `signals.py:183-198`),
blocked by the **first** guard in native order: stop → time exit → cooldown → exit → Johansen →
half-life → crossover (`signals.py:125-200`, audit labels `run_roll_v2.py:80-104`) [AC]:

| pair / variant | crossings | while holding | flat | entries | Johansen | half-life | cooldown (post-stop) | exits: exit / stop / time |
|---|---|---|---|---|---|---|---|---|
| CB/CSC control (= variant 1) | 18 | 3 | 15 | 1 | **14** | 0 | 0 | 0 / 0 / 1 |
| CB/CSC variant 2 | 22 | 2 | 20 | 1 | **19** | 0 | 0 | 0 / 0 / 1 |
| CSC/ZO control (= variant 1) | 12 | 0 | 12 | 2 | 4 | 0 | **6** | 1 / 1 / 0 |

Stop and time exit never block an entry crossing; they only end trades. For the 14 CB/CSC
Johansen-blocked crossings, the next guard would be: half-life too slow 1 (2025-11-25, HL 18.25),
crossover past the exit band 1 (2025-09-16), and 12 pass [AC].

**Relax exactly one filter: the Johansen gate (`johansen_filter=false`), everything else frozen.**
It is the only material blocker on CB/CSC (14 of 14). Its counterfactual already exists in the
reviewed T5 grid. `d1_exit05_hlon_jooff` adds 6 trades to V1's one: −142,194.17, −126,233.74,
+323,234.06, +201,633.27, −121,081.23, +168,626.49, **net +303,984.68 USD after $2/side fees**
on $10m index sizing. The run's total return is −0.0027 vs V1 −0.0329
(`timing_sensitivity.md:76-77`). This is in-sample, has no slippage, and covers 6 trades. The
A07 slippage on one trade was $50,030.25 (`v1_audit_runs.md:22`), so 6 × that would roughly
erase the gain. This is a hypothesis, not evidence.

**Pre-registration (fixed before any forward data is seen):**
- Shadow = main config with `johansen_filter=false`. The same §1 sizing rule. Logged with
  `version=shadow` in `signal_log.csv`.
- **Shadow is not traded in the same IBKR paper account as main.** The two would net on the same
  local symbols and `positions_input.csv` could not separate them. Shadow fills are hypothetical:
  the raw dated-contract close of the next paired bar, plus 1 tick of slippage per side and
  $2/contract/side.
- Window: run dates **2026-11-30 → 2027-02-26** (13 weeks). Interim count-only read at
  2026-12-11; no decision then.
- Primary metric: summed after-fee, after-slippage PnL (USD, raw contracts) of the shadow trades
  whose entry main blocked with `block_reason=johansen_reject`, each marked to its exit or to the
  window end. Secondary: count, per-trade PnL, max adverse excursion, exit reasons.
- Decision rule: the relaxation is worth a protocol-level backtest only if n ≥ 3 such trades
  **and** the primary metric > 0. Otherwise "inconclusive" (n < 3) or "rejected".

## 5. Low-signal expectation

From the history [AC]:
- **CB/CSC main** has 0.42 entries per year. The chance of at least one entry in a 2-week
  (14-day) window is 1 − e^(−0.42·14/365) ≈ **1.6%**.
- **CB/CSC shadow** has 6.3 flat crossings per year, so ≈ **21%**.
- CSC/ZO main: ≈ 3.2%.

At the last available bar (**2026-04-10**, stale by seven months):

| pair | z | \|z\| distance to entry | Johansen | 20-day HL |
|---|---|---|---|---|
| CB/CSC | −0.119 | **1.88σ** | fail (fit 2026-02-10, trace 6.4839, `beta_stability.md:67`) | 2.1 |
| CSC/ZO | −1.798 | 0.20σ | fail | 1.8 |

Entry needs |z| > 2 on one bar and then a cross back inside, so CB/CSC was not even armed (max
|z| over the last 20 bars was 1.24). **State plainly: in a two-week paper window there will very
likely be no natural main-version signal.** For the plumbing test to happen at all, Pu needs
`TEST-` tickets (`is_manual_test`) or the shadow log.

## Reproduce

```
C:\Users\25408\miniconda3\envs\statarb\python.exe scripts/paper/audit_counts.py --audit-dir C:/Users/25408/orca/workspaces/commodities_statistical_arb/roll-v2-backtest/data/future/backtest/roll_v2_20261112/comparison/corrected_v3 --prices-dir "C:/CU/IEOR 4511/pdf14_collection_work/continuous_20261105"
```
