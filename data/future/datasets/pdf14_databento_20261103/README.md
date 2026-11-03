# PDF14 dated-contract dataset

Databento data for ten commodity futures products, requested from 2023-01-01
through 2026-04-10. There are **325,127 definition records** and **100,589 daily
OHLCV records** in 20 raw source files. Each product reaches 2026-04-10; observed
starting dates and calendars differ.

| Root | Product | Strategy symbol |
| --- | --- | --- |
| CB | Cash-settled butter | CB |
| CSC | Cash-settled cheese | CSC |
| DC | Class III milk | DA |
| ZO | Oats | ZO |
| ZR | Rough rice | ZR |
| CL | WTI crude oil | CL |
| HO | ULSD / heating oil | HO; HO2 needs contract selection |
| RS | Canola | RS |
| CC | New York cocoa | CC |
| CT | ICE Cotton No. 2 | CT |

## Files

- [Dataset index](dataset_index.csv): product dates, row counts and file paths.
- [Fields, quote units and limitations](dataset_description.json).
- [File hashes](UPLOAD_MANIFEST.json): Git blob SHA and SHA256 checksums.
- [Raw contract definitions and daily bars](data/future/raw/databento_pdf14/).
- [All dated bars with metadata and quality flags](data/dated_contracts/all_dated_contract_bars.csv.gz).
- [Basic-filtered research view](data/dated_contracts/eligible_dated_contract_bars.csv.gz): 86,060 rows.
- [Existing GC, GC2, ZS and ZW corrected series](data/future/new_logic_prices/).
- [Auxiliary daily FX](data/fx/fred_fx_2022_to_20260410.csv): FRED DEXCAUS (CAD/USD) and DEXUSUK (USD/GBP).

## Interpretation

This is a dated-contract research dataset. Continuous-contract rolling,
joint-session alignment, monetary point values and execution assumptions still
need validation before using it as an original-engine backtest input.

Daily bars represent electronic UTC intervals, not official settlements.
Definitions are joined backward as-of the UTC interval end. Native prices are
unchanged, without forward filling or ratio adjustment. Original rows remain
available; quality flags distinguish off-market publishers and invalid prices.
The filtered view has no duplicate product/instrument/day keys.

Quote scales differ: butter is cents/lb, cheese dollars/lb, milk dollars/cwt,
and canola CAD/t. See the data dictionary before calculating positions or PnL.
Parse timestamp columns with ISO8601/mixed-format support.

TT/TT2 still lack priced trade bars in the requested period. C remains outside
this dataset because its identity in the PDF is unresolved. Existing inputs plus
these products provide underlying source families for 15/18 target series and
both sides of 11/14 pairs; that is not exact-replication readiness. No new
strategy backtest results are claimed.

Provider references: [OHLCV](https://databento.com/docs/schemas/ohlcv),
[definitions](https://databento.com/docs/schemas/definition),
[ICE conventions](https://databento.com/docs/datasets/ifus-impact).
