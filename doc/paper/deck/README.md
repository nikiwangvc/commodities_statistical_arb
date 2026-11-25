# 2026-11-27 status deck: CB/CSC forward test on IBKR Paper

Audience: course instructor and sponsor. Message: the paper-trading pipeline runs end to end. D1 is
labelled as a diagnostic version everywhere. No slide claims strategy edge.

Build (Windows PowerShell 5.1 with Microsoft PowerPoint installed; no Python packages needed; no
broker connection):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File doc/paper/deck/build_deck.ps1
```

Outputs: `C:\Users\25408\Downloads\paper_trading_update_20261127\paper_trading_update_20261127.pptx`
and `.pdf`. PNG previews and `text_bounds.json` go to `-PreviewDir` (default
`%TEMP%\paper_trading_update_20261127_preview`). The script exits 1 if any text box or table cell
overflows, a table runs into the footer, or a slide has speaker notes. It prints every shape that
still contains `[TBD]` (shown bold red in the deck).

## Content sources

| Slide | Source |
| --- | --- |
| 1 Title | coordinator brief; `diagnostic_d1_preregistration.md` (D1 label, commit e067adb 2026-11-25 15:40:18 -0500) |
| 2 Why CB/CSC | `audit_and_candidate.md` §1, §5; `doc/replication/roll_v2_results.md` raw comparison table |
| 3 Pipeline | `ibkr_runbook.md`, `daily_signal_validation.md`, `reconciliation_validation.md`, `databento_topup.md` |
| 4 Fixes vs pending | `audit_and_candidate.md` §2 check matrix and §3 change list (8 items, awaiting Pu's approval) |
| 5 Validation | `daily_signal_validation.md`, `reconciliation_validation.md`, `databento_topup.md`, `deliverables_20261125.md` §2 |
| 6 Live status | `diagnostic_d1_preregistration.md`; run 2026-11-25 values from the coordinator brief |
| 7 IBKR evidence | `ibkr_runbook.md` §1-§3, §6 (all observations [TBD]) |
| 8 Execution reality | coordinator brief (CB quote, 2026-11-24 volume); `audit_and_candidate.md` §1-§2 |
| 9 Next two weeks | `audit_and_candidate.md` §4; `diagnostic_d1_preregistration.md` |

## Placeholders to fill

- Slide 1: first IBKR Paper orders, fills and reconciliation date.
- Slide 5: live top-up overlap check (manifest April 10 overlap rows; archive expects CB 13, CSC 12, ZO 3).
- Slide 6: D1 orders and fills for run 2026-11-25; three further run-date rows (run date, z, main action, shadow state, D1 tickets/orders/fills).
- Slide 7: observed paper mode, CB spec (multiplier 20000, cents display, price magnifier), CSC spec, TEST round trip, first reconciliation result.
- Slide 8: time and source of the CB 134.75/137.20 quote.
- Slide 9: PDF report date.
