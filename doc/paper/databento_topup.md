# Databento top-up for CB, CSC and ZO

Run from the repository root in PowerShell. The request plan is in
`C:\CU\IEOR 4511\pdf14_collection_work\inventory\databento_topup_20261125_plan.json`.
It covers GLBX.MDP3 electronic UTC-day OHLCV and definitions from April 10
through November 24, 2026. November 25 at 00:00 UTC is the exclusive end.
The quote resolves each product's FUT parent over the new window and
keeps dated outright raw symbols.

## Quote and review

```powershell
$py = 'C:\Users\25408\miniconda3\envs\statarb\python.exe'
& $py -B scripts/paper/databento_topup.py --quote
```

Pu enters the key at the hidden prompt. This step calls free metadata and
symbology endpoints. It prints the count, status and quoted USD cost of each
request and writes `inventory/databento_topup_20261125_quote.json` under the
collection directory. Check that each root has one `definition` and one
`ohlcv-1d` request marked `quoted_nonempty`, each count is positive, and the
total is at most $2.00. Review the exact symbols and UTC bounds in the quote.

The prior quote covered January 1, 2023 through April 10, 2026 inclusive.

| Root | Prior definition records | Prior OHLCV records | Prior quoted USD |
| --- | ---: | ---: | ---: |
| CB | 25,370 | 7,303 | 0.093254 |
| CSC | 25,370 | 9,520 | 0.115223 |
| ZO | 12,414 | 2,563 | 0.035618 |
| Total | 63,154 | 19,386 | 0.244095 |

Prior displayed costs work out to about $0.0000008233 per definition record
and $0.0000099093 per OHLCV record. The new record counts and charges depend on
the resolved contracts and vendor preflight. Treat the fresh quote as the
cost basis and check actual charges in the Databento account after execution.

## Execute and ingest

```powershell
& $py -B scripts/paper/databento_topup.py --execute --budget 2
# Run only after download exits successfully.
& $py -B scripts/paper/ingest_topup.py
```

Pu enters the key again for download. The legacy downloader rechecks outstanding
counts and the total budget before requesting market data, and writes receipts
with row counts and compressed-file SHA256 values. Investigate any partial or
unvalidated attempt before trying again. A validated cached receipt can be reused.

Ingest checks the receipt counts and hashes, keeps GLBX publisher 1, joins the
latest definitions known by each UTC bar's end using both archived and new
definition history, and filters for eligible dated outrights. It checks complete
overlap by instrument and UTC date, with exact native OHLCV, publisher and
contract specification values. The gap check requires each product to have an
eligible bar on each weekday in the top-up window except the applicable
[CME Globex holiday dates](https://www.cmegroup.com/trading-hours.html).
Individual contracts can have gaps and published bars are never filled.

Check `continuous_latest/manifest.json` under the collection directory for
April 10 overlap rows (archive expects CB 13, CSC 12 and ZO 3), appended
rows, rejection counts, the final eligible UTC
date for each product and input/output hashes. The combined dataset is
`data/dated_contracts/eligible_dated_contract_bars_through_latest.csv.gz`.
Review `continuous_latest/build_report.json` for series end dates, held-contract
gaps, multiplier warnings and roll checks. A late missing eligible product
weekday causes ingest to fail before publication. Investigate coverage before
retrying. If the latest output already exists, archive it before rebuilding.

## Offline verification

```powershell
& $py -B tests/paper/test_ingest_topup.py
```

The holdout uses the last 20 UTC calendar days of archived raw bars, includes a
shared trading day to verify the seam, and checks the restored eligible rows
and all six adjusted series against the full archive. The quote test uses
mocked symbology and cost responses.

The holdout restored 359 rows (CB 133, CSC 173 and ZO 53) to the full
86,060-row archive.
