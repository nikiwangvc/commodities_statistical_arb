# Daily Databento top-up

Run from the repository root in PowerShell. The default scope is CB and CSC in GLBX.MDP3. Add `--include-zo` to **each** command to include ZO. The overlap starts on the latest UTC bar date in the active eligible data. The default exclusive end is today at 00:00 UTC. Use `--start` and `--end` to select ISO dates explicitly. If an optional product is behind, set the start to the earliest last date among the selected products so every product has a seam.

```powershell
$py = 'C:\Users\25408\miniconda3\envs\statarb\python.exe'
$start = & $py -B scripts/paper/ingest_topup.py --last-date
$end = [DateTime]::UtcNow.ToString('yyyy-MM-dd')
$scope = @('--start', $start, '--end', $end)
& $py -B scripts/paper/databento_topup.py --quote @scope
# Review the printed quote before executing.
& $py -B scripts/paper/databento_topup.py --execute @scope
# Run ingest only after execute succeeds.
& $py -B scripts/paper/ingest_topup.py @scope
```

The quote resolves dated outright contracts and prices the definition and daily OHLCV requests. Confirm each request is `quoted_nonempty`, has a positive count, and the total is within the USD 2 cap. Use `--budget` at execution to set a lower cap. Quote and download prompt for the key with hidden input. The downloader rechecks counts and costs before requesting data. Each date range and product set has its own plan, quote, and execution JSON under `C:\CU\IEOR 4511\pdf14_collection_work\inventory`. Keep the same scope across the three commands. If a quote must be refreshed, archive the existing quote and execution JSON before creating replacements for the same scope.

Ingest runs offline. It verifies cached receipt counts and checksums, carries historical definitions into the as-of joins, and requires identical overlapping eligible bars by instrument and UTC date. It checks for eligible product bars on weekdays. Supply `--closed-date YYYY-MM-DD` for a verified product-wide weekday closure and repeat the flag for multiple dates. If an expected day is missing, check the session and the vendor's publication before proceeding.

The new dated bars and dated continuous directory are published together through `inventory/databento_topup_latest.json`. The continuous directory's `manifest.json` records input and output checksums, seam counts, and appended rows. Prior files and builds are retained. `run_daily.ps1` uses the pointer automatically. To resolve the active bars for other scripts, run `ingest_topup.py --current-bars`.

## Archive and offline verification

The November 25 bootstrap covered April 10 through November 24, 2026. Its
plan and receipts remain under their original names. The preceding archive
quote covered January 1, 2023 through April 10, 2026 inclusive.

| Root | Prior definition records | Prior OHLCV records | Prior quoted USD |
| --- | ---: | ---: | ---: |
| CB | 25,370 | 7,303 | 0.093254 |
| CSC | 25,370 | 9,520 | 0.115223 |
| ZO | 12,414 | 2,563 | 0.035618 |
| Total | 63,154 | 19,386 | 0.244095 |

Run the offline checks with `& $py -B -m pytest -q tests/paper/test_ingest_topup.py`.
They check a synthetic seam and two successive local holdout appends, with
eligible bars and all six adjusted series compared against the full archive.
