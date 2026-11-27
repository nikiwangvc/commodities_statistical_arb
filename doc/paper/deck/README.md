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

## Content sources (4 slides, 2026-11-27 version)

| Slide | Source |
| --- | --- |
| 1 What I built | `doc/paper/ib_paper_trader.md`, `daily_signal_validation.md`; `pytest -q tests/paper` = 40 passed on 2026-11-27 |
| 2 The scripts | commands from `doc/paper/ib_paper_trader.md`; trimmed `data/paper/runs/2026-11-25/run_summary.md` (main checkout) |
| 3 IBKR Paper is running | screenshots in `img/` (see below); `doc/paper/d1_reconciliation_20261125.md` |
| 4 Strategy | `audit_and_candidate.md`, `diagnostic_d1_preregistration.md` |

## Screenshots (untracked)

`img/` is git-ignored because the screenshots come from the personal paper account. The build needs
`img/10_crop.jpg`, `img/14_crop.jpg` and `img/8_crop.png`. They were made with PIL from the
coordinator's screenshots 10.jpg (mobile Orders), 14.jpg (mobile Trades) and 8.png (desktop TWS).
In 8.png the paper account ID at the top right was covered with an opaque box (x 2150-2500,
y 0-30), and the slide uses only the crop (0, 0, 940, 365), which excludes that corner. The mobile
crops are 10.jpg (0, 560, 921, 1130) and 14.jpg (0, 240, 921, 910). None shows an account ID.
