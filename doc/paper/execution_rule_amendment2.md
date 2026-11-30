# Amendment 2 · CB/CSC paper execution

Effective December 1, 2026, after the November 30 Amendment 1 resolution of CB
PermID 697772767 and the short two CSCF7. Record that episode under Amendment 1.

- For a new entry or exit, place a DAY limit at the tick-rounded bid/ask midpoint
  about 20 minutes before the regular CME dairy close.
- After the first close, carry the unfilled quantity to the next trading day.
  Requote it once at that day's midpoint at the same pre-close time.
- After the second close, cancel any remaining entry orders. If the spread
  filled only in part, flatten the filled quantity at the midpoint and record
  “position not established”. A completely unfilled entry is abandoned.
- Exits and rolls use the same placement and requote rule. Cross the spread
  with a marketable limit at the ask for a buy or the bid for a sell when an
  exit quantity remains after the requote. Verify fills and flag any residual
  exposure. A limit order can remain unfilled.
- After-close decisions use the next eligible regular-session placement window
  for follow-up orders. Apply the rule to main and diag_d1. Shadow stays untraded.

