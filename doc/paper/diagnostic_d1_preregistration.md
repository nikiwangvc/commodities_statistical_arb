# Diagnostic paper version D1: pre-registration (CB/CSC)

Registered 2026-11-25 (US Eastern evening), before any D1 order was submitted. Commit time is the evidence of pre-registration.

## Purpose
Exercise the full IBKR Paper path (strategy signal -> ticket -> IBKR order -> IBKR fill -> reconciliation) while the main version has no signal. D1 is a DIAGNOSTIC version. It is NOT the main strategy, and its P&L is not evidence of strategy edge.

## Rules (frozen)
- Signal rules: identical to src/config/paper/shadow.json (V1 parameters with only the Johansen gate relaxed). Data, warm-up, sizing (1 CB lot; CSC = round(n_CB*h), refused outside 1..8) and contract selection are those of scripts/paper/daily_signal.py.
- Start: run date 2026-11-25. The starting position is the shadow target on that run date: +1 CBF7 / -2 CSCF7, decided from source close 2026-11-24 (z = -2.541648, beta = 2.227659). D1 therefore enters an existing shadow position late, at the current market. This is disclosed and is a known deviation from a natural entry.
- Orders: LMT, GTC, one order per leg, at the last Databento close used for the decision (CBF7 135.0 cents/lb; CSCF7 1.558 USD/lb). If not filled by the close of the first session on which both legs trade, they are cancelled and re-quoted once, at the then-current mid. Order Ref = ticket_id (prefix DIAG-).
- Afterwards: follow the shadow rules daily (exit / stop / time exit / roll / new entries) and trade them in Paper.
- Precedence: main has priority. If main ever needs CB or CSC, D1 is flattened first and its tickets are suspended, so that the two books never net in one account.
- Evaluation: descriptive only (fills, slippage vs reference close, fees, daily P&L, reconciliation deviations). No performance claim. The pre-registered shadow window (2026-11-30..2027-02-26, untraded) is unchanged; D1's late entry is excluded from that shadow evaluation.
