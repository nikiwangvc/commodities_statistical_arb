# Amendment 3 · quote availability fallback (CB/CSC paper)

Registered 2026-12-02 evening ET, after the 2026-12-02 placement failure and before the 2026-12-03 session.

Observed 2026-12-02: D1 time-exit tickets (SELL 1 CBF7, BUY 2 CSCF7) were generated, but placement stopped because CSCF7 returned no two-sided delayed quote within the 6-second timeout. No order was sent. The account has no real-time CME dairy subscription.

Rule, applied to main and diag_d1 from 2026-12-03:
- Inside the placement window, request a two-sided quote (live, then delayed) and retry every 60 seconds until close minus 10 minutes.
- If a two-sided quote arrives, Amendment 2 applies unchanged (limit at the tick-rounded mid).
- If none arrives by close minus 10 minutes, place the limit at the most recent delayed last-trade price of that day. If there is no trade price either, use the ticket reference close. Log the order as 'quote fallback'.
- Legs of one spread ticket are placed together: if one leg cannot be priced by any of these rules, neither leg is sent and the run is logged as a refusal.
- The 2026-12-02 D1 time exit is treated as the first placement on 2026-12-03, and the Amendment 2 requote and exit-crossing steps count from that date.

## Clarification (registered 2026-12-03 evening ET, before the 2026-12-04 session)
On 2026-12-03 the D1 exit leg DIAG-20261203-CBCSC-A-CBF7 was rejected by IBKR (error 110, price not on the 0.025 tick: 134.4875) because of a tick-rounding defect in our code, and CSCF7 received no data ("No market data during competing live session", error 10197). No order rested and nothing filled. An order rejected by the broker for our own pricing defect does not count as a placement: 2026-12-04 is treated as the first placement of the D1 time exit. The rules are otherwise unchanged.
