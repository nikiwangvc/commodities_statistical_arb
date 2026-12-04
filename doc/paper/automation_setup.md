# CB/CSC paper automation setup

The November 30 Amendment 1 requote filled, establishing D1 at long 1 CBF7
and short 2 CSCF7. Seed those positions into the execution ledger before the
first premarket run. The seed reads the archived fills, manual map and
closing positions from disk. Enable the TWS API
with order permission, local access and paper port 7497, following the
[paper order guide](ib_paper_trader.md). Keep TWS logged in, set its daily
auto-restart to nighttime, and set Windows to Eastern Time. Keep the signed-in
computer awake by disabling sleep in Windows power settings.

Run these once in Windows PowerShell under the Windows account that runs TWS.

```powershell
Set-Location 'C:\Users\25408\orca\commodities_statistical_arb'
& 'C:\Users\25408\miniconda3\envs\statarb\python.exe' -B scripts/paper/paper_auto_report.py seed-ledger
.\scripts\paper\store_databento_key.ps1
.\scripts\paper\install_schedule.ps1
```

Verify the times in `src/config/paper/automation.json` against the TWS CME
dairy trading hours. The Monday–Friday tasks start at 15:30 (data and signal), 15:55 (pre-close, with premarket recovery before the 16:20 placement window) and 17:30 ET (post-close).
The earliest automated run is December 1, 2026.
The tasks use a hidden launcher under the signed-in Windows user. To update
existing tasks, rerun `.\scripts\paper\install_schedule.ps1` from the repository
root. The pre-close task starts early enough to recover an incomplete
premarket before the broker's placement window opens. It logs any recovery
in `preclose.log` and still targets order placement 20 minutes before close.

Phase logs record each step and its exit code, followed by the phase exit
code. A start without a matching exit line indicates the process stopped
before it could log completion. Compare it with Task Scheduler's Last Run Result.

After a missed premarket day, the next completed signal run resumes from the
last completed run's paired-bar cursor. Review the catch-up signal log.
Missed entries are recorded without creating stale orders. D1 exits and time
exits that remain valid for the held contracts can still produce tickets.

The paper account has no real-time CME dairy subscription. The trader tries
live data first and falls back to delayed bid and ask, which can be up to
15 minutes stale. If the delayed stream times out, the trader requests a
delayed snapshot and can use its bid and ask without waiting for another
market update. The midpoint uses the received bid and ask. The audit
and daily summary record “delayed quote used”, the IBKR data type and
the receipt timestamp. After subscribing, verify live quotes in TWS and set
`allow_delayed_quotes` to `false` in `src/config/paper/automation.json` to
require live data for automated placement, manual requotes and midpoint flattening.

From December 3, the automated trader retries two-sided quotes every
60 seconds until 10 minutes before close. It then uses the same-day delayed
last trade or the ticket reference close for any leg without a usable quote.
The trader checks prices for the whole spread before submitting and records
each fallback in the audit and daily summary. An unplaced exit can carry
forward while its original position is still held.
Limit prices use the displayed tick, 0.025 cents for CB and 0.001 USD for
CSC. Midpoints and fallbacks round toward the passive side. Exit crossing
rounds toward execution. An immediate error 110 rejection with zero fills
is recorded in the ledger and excluded from the placement count.

If IBKR returns error 10197, another IBKR session is using market data.
Log out of mobile and web IBKR sessions during 15:55–17:00 ET. The trader
refuses placement in that run and reports the cause in the Windows
notification and daily summary.

Supervise the first day. Verify the premarket signal logs, the quote type and
DAY limits in the pre-close audit, and the closing export and residuals in
`data/paper/runs/<date>/daily_summary.md`. Each run also has phase logs and
`ibkr_paper.jsonl`. Task outcomes append to `data/paper/automation_log.csv`.
Retain `data/paper/execution_ledger.json` with the daily run directories.
After-close decisions can submit their follow-up in the next eligible window.
Review any unfilled follow-up in TWS and reconcile the ledger before resuming
automation. The closing report reconciles IBKR fills, order quantities and
positions to the execution ledger. It shows IBKR daily, realized and unrealized
P&L separately from timestamped NAV snapshots. The ledger view uses archived
fills and commissions, with marks implied by IBKR position values. Treat the
opening NAV of 1,000,000 as assumed until verified.

To stop the automation, create `data/paper/STOP` or run the uninstaller from
the repository root. Review working orders and positions directly in TWS
after stopping.

```powershell
New-Item -ItemType File -Path .\data\paper\STOP -Force
.\scripts\paper\uninstall_schedule.ps1
```
