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

## Content sources (8 slides, 2026-11-27 storyline)

| Slide | Source |
| --- | --- |
| 1 Title, status live | coordinator brief; `diagnostic_d1_preregistration.md` |
| 2 Data and replication | `doc/replication/meeting_20261106_cb_csc_zo.md`, `v1_audit_runs.md`, `real_contract_pnl.md`, `timing_sensitivity.md`, `time_sync_test.md`, `beta_stability.md` |
| 3 Code issues, roll experiment | `meeting_20261106_cb_csc_zo.md`, `roll_v2_results.md`, `roll_v2_review.md`, `audit_and_candidate.md` |
| 4 Paper pipeline | `daily_signal_validation.md`, `reconciliation_validation.md`, `ib_paper_trader.md`; `pytest -q tests/paper` = 38 passed on 2026-11-27 |
| 5 Paper trading is live | `diagnostic_d1_preregistration.md` Amendment 1 (f51eea7); coordinator brief (2026-11-27 API export) |
| 6 First reconciliation | placeholder for the reconcile_ibkr.py table |
| 7 What paper trading revealed | Amendment 1 observations; `roll_v2_results.md` ($2/contract/side) |
| 8 Next steps | Amendment 1; `audit_and_candidate.md` section 4 |

## Placeholders to fill

- Slide 6: `[TBD-reconciliation]` box (shape `ReconciliationPlaceholder`) to be replaced by the reconciliation table.
- Slide 8: PDF report date `[TBD-Pu]`.
