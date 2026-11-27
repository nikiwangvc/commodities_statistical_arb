# D1 IBKR Paper reconciliation, November 25–27, 2026

> - CBF7 BUY 1 remained Submitted and 0/1 filled after the same-order requote from 135.000 to 135.975.
> - CSCF7 SELL 2 filled 1 @ 1.583 and 1 @ 1.582, improving on the 1.558 limit by $500 and $480.
> - The November 27 IBKR snapshot matched the expected D1 position of 0 CBF7 and −2 CSCF7.
> - CSC commissions were $2.96 per contract-side versus $2.00 modeled, a $1.92 total excess on the two fills.
> - The November 25 mobile last of 1.585 gives −$100.00 gross and −$105.92 after commissions.
> - November 27 NetLiquidation was $999,849.31, down $150.69 from an assumed $1,000,000.00 start, with $44.77 of the loss beyond the November 25 estimate unresolved.

## Ticket, order, and execution

The archived November 25 D1 run started flat and issued two GTC limit tickets to establish +1 CBF7 and −2 CSCF7. The main book issued no tickets. The shadow positions in the run summary were hypothetical. The mobile orders had no Order Ref, so the offline map joins the CB ticket by PermID and the CSC ticket by the mobile parent Order ID.

| D1 ticket | Mobile parent order and identity | Reconciled execution |
| --- | --- | --- |
| `DIAG-20261125-CBCSC-A-CBF7` | BUY 1 CBF7 LMT 135.000 GTC, PermID `697772767` | 0/1 at the November 25 close and 0/1, Submitted, in the November 27 API export |
| `DIAG-20261125-CBCSC-B-CSCF7` | SELL 2 CSCF7 LMT 1.558 GTC, mobile Order ID `02c35fbf.0002ee0b.6b06d7e0.0001` | 2/2 across the two mobile executions below, VWAP 1.5825 |

| November 25 mobile time | Fill | Commission | App net amount | Exchange execution ID | Exchange order ID |
| --- | --- | ---: | ---: | --- | --- |
| 13:38:23 | SELL 1 @ 1.583 | $2.96 | $31,660 | `151134289S` | `02c35fbf.00012a00.6f6aaf71[2]` |
| 13:40:00 | SELL 1 @ 1.582 | $2.96 | $31,640 | `151134508S` | `02c35fbf.00012a00.6f6aaf71[3]` |

The CB order was placed around 13:37 by the mobile clock and rested about 20 minutes before the close. The last pre-close quote was bid 134.750, ask 137.200, last 135.550. [Amendment 1](diagnostic_d1_preregistration.md#amendment-1-registered-2026-11-25-after-the-cme-dairy-close-before-the-next-session) records the one permitted requote after the close. The limit on the same order was modified to the midpoint, `(134.750 + 137.200) / 2 = 135.975`. The November 27 export shows the order still working with 0 filled and 1 remaining. The market was closed until Monday, November 30, per the order history supplied for this reconciliation.

## Deviations and position

| Category | Observed deviation |
| --- | --- |
| Execution | CB filled 0 of 1 and CSC filled 2 of 2. The intended spread was left as a one-leg short of 2 CSCF7. |
| Price | The CSC sell fills improved on the 1.558 limit by +0.025 and +0.024. At $20,000 per quote point, the improvements were $500 and $480, or $980 in total. |
| Fees | The two CSC fills cost $5.92 against $4.00 at the backtest assumption of $2.00 per contract-side. The excess was $0.96 per fill and $1.92 total. |
| Timing | CB rested about 20 minutes before the close and was modified after the close. Mobile placement and execution times have an unconfirmed time zone. |

The November 27 export carried −2.0 CSCF7 and no CBF7. Starting with the archived flat D1 book, `0 − 1 − 1 = −2` CSCF7 and `0 + 0 = 0` CBF7. Both broker quantity residuals were zero. IBKR reported CSC average cost of $31,647.04, which matches `($31,660 + $31,640) / 2 − $2.96` per short contract.

## NAV and attribution

The opening $1,000,000.00 is an assumption. The supplied broker NAV file contains only the November 27 NetLiquidation snapshot of $999,849.31. The change from the assumed start is `$999,849.31 − $1,000,000.00 = −$150.69`.

Databento's last supplied CSCF7 unadjusted close was 1.558 on November 24, the ticket reference. The D1 book was flat before the two November 25 fills. The November 25 mark is the IBKR mobile app last of 1.585, with bid 1.583 and ask 1.587. Marking each short from its fill price gives:

| Component | Arithmetic | USD |
| --- | --- | ---: |
| First CSC fill to November 25 mark | `(1.583 − 1.585) × 20,000` | −$40.00 |
| Second CSC fill to November 25 mark | `(1.582 − 1.585) × 20,000` | −$60.00 |
| CSC commissions | `−($2.96 + $2.96)` | −$5.92 |
| November 25 P&L at the app quote | `−$40.00 − $60.00 − $5.92` | −$105.92 |
| November 25 estimated equity | `$1,000,000.00 − $105.92` | $999,894.08 |
| November 27 reported equity less November 25 estimate | `$999,849.31 − $999,894.08` | −$44.77 |

The $105.92 is attributable to CSC mark-to-market and commissions using the November 25 app quote. If the entire November 27 change reflected the same two CSC fills and their fees, with zero external flows or other adjustments, it would imply `−$150.69 + $5.92 = −$144.77` gross mark-to-market. The corresponding implied mark is `1.5825 + 144.77 / (2 × 20,000) = 1.58611925`. That is an algebraic implication of the NAV under those assumptions. The broker valuation mark and account cash-flow history were unavailable, so the $44.77 remains unverified and the pipeline leaves the November 27 P&L residual blank.

## Evidence and offline run

- The main checkout's `data/paper/runs/2026-11-25/` contains the archived D1 tickets, signal log, and flat opening positions, alongside the main and shadow runs and `run_summary.md`.
- The November 27 local API export under `ibkr/` supplies `broker_orders_raw.csv`, `flex_positions_raw.csv`, `flex_nav_raw.csv`, `position_dates.csv`, and `contract_snapshot.csv`. The latter gives contract multipliers of 20,000 and price magnifiers of 100 for CB and 1 for CSC. The strategy point values are $200 per CB quote point and $20,000 per CSC quote point.
- The source API execution export covers a window that excludes November 25 and has zero rows. `manual_executions_from_mobile.csv` transcribes the coordinator's two Trade Details records using the API columns, records `source=mobile_trade_details`, and uses the exchange execution IDs as `ExecID`. It preserves the original display times and identifies the source zone as unconfirmed. Normalization assumes America/New_York for date assignment. Its derived UTC times are provisional. `manual_order_map.csv` records the CB PermID and CSC mobile Order ID.
- The November 24 references come from the Databento dated-contract rows in `CB_unadjusted.csv` and `CSC_unadjusted.csv` under `C:/CU/IEOR 4511/pdf14_collection_work/continuous_latest/`. The November 25 CSC last comes from the mobile close quote. CB's 135.550 pre-close last is used solely to value the hypothetical CB leg.
- The offline mapper and reconciler used staged inputs in `ibkr_inputs/diag_d1/` and wrote the reports to `diag_d1/reconciliation/`. The replay input is a ticket-limit full-fill counterfactual constructed from the archived D1 tickets and copied signal log. It supplies the price and quantity benchmark, with $2.00 per contract-side. November 27 replay valuations are blank because there is no dated market mark. November 25 broker NAV and position snapshots were also unavailable. The only broker position and NAV observations in the run are dated November 27.
