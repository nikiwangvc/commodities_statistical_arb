# RSZW Report Replication

RS/ZW (ICE canola / CBOT wheat) research using the repository's synchronized gold-method NautilusTrader engine and native CAD/USD accounting.

**Latest version:** enter while current absolute z remains above 2 and moves toward zero. The original absolute spread-level z > 4 stop is unchanged. All other effective settings and inputs remain the same as the preserved gold-method baseline.

| Latest entry-only result | Commission only | Additional 30bp cost |
|---|---:|---:|
| Total return | +9.12% | +7.11% |
| Maximum drawdown | -3.74% | -3.75% |
| Completed / winning trades | 3 / 2 | 3 / 2 |

Evaluation: 2023-11-20 to 2026-04-10, 585 paired evaluation observations, 199 warm-up observations, USD 10m reference capital. These are synthetic continuous-price research results, not live trading performance. Three trades do not establish an edge.

## Read first

- [Latest entry-only report](ENTRY_REVISION_REPORT.md): definition, new/old comparison, actual trades and validation.
- [Preserved baseline and original PDF comparison](REPORT.md).
- [Entry-only protocol](report_rules_protocol.md).
- [Latest scenario comparison](results_entry_only/comparison.csv).
- [Latest validation](results_entry_only/entry_only_verification.json).

## Reproduce from the repository root

The folder name deliberately contains spaces. Use the quoted launcher path below; there is no need to rename the folder or import it as a Python identifier.

```sh
python3.12 -m venv .venv-rszw
.venv-rszw/bin/pip install -r "research/RSZW Report Replication/requirements.txt"

# Behavioral entry tests.
.venv-rszw/bin/python "research/RSZW Report Replication/run.py" test

# Validate the already saved outputs without rerunning the backtest.
.venv-rszw/bin/python "research/RSZW Report Replication/run.py" validate-entry "research/RSZW Report Replication/results_entry_only"

# New entry-only experiment; an existing output directory is never overwritten.
.venv-rszw/bin/python "research/RSZW Report Replication/run.py" backtest --output data/future/backtest/rszw_entry_new_run
.venv-rszw/bin/python "research/RSZW Report Replication/run.py" validate-entry data/future/backtest/rszw_entry_new_run

# Optional: reproduce the preserved, older crossover-entry baseline.
.venv-rszw/bin/python "research/RSZW Report Replication/run.py" backtest --config "research/RSZW Report Replication/config.json" --output data/future/backtest/rszw_gold_new_run
```

Inputs are the existing source files on the `data` branch: RS dated-contract bars and FRED FX from `data/future/datasets/pdf14_databento_20261103/`, and `data/future/new_logic_prices/ZW_corrected.csv`. The scripts do not download market data, purchase data or connect to a broker. Pinned dependencies are in `requirements.txt`; exact execution environments are saved in each output set.

## Files

- `prepare.py`: gold-family causal continuous construction and common-date/lagged-FX input preparation.
- `strategy.py`: inherited gold strategy with native CAD/USD NAV, sizing and audit exports.
- `entry_strategy.py`, `report_rules.py`: entry-only revision, preserving the original stop and all other gates.
- `__main__.py`: native matching, two fixed cost scenarios, independent ledger and charts.
- `validate.py`, `validate_entry_only.py`, `test_report_rules.py`: numerical, accounting, chronology and entry-only checks.
- `config.json`: preserved gold-method protocol; `entry_config.json`: latest entry-only protocol.
- `results/`: preserved baseline, +5.10% commission only / +2.28% additional-cost scenario.
- `results_entry_only/`: latest +9.12% / +7.11% results.

Each output set includes input snapshots, contract mapping/roll audits, official fills/positions/accounts, model windows, risk sizing, trade ledger, equity, plots and verification. In the latest set, `gold_cost_baseline/` means commission-only cost treatment; the saved configuration identifies the revised entry rule.

## Interpretation and provenance

The original report's exact entry/stop equations, source archive, roll table and pair-return denominator are incomplete. This package does not claim exact replication. The latest entry rule interprets “signs of mean reversion” as a one-observation same-side reduction in absolute z. The stop remains the original code's spread-level z stop, not a spread-return-sigma stop.

USD NAV translates native CAD equity using the reciprocal of FRED DEXCAUS, assumed available two calendar days after observation. Static FX history is not a vintage availability guarantee. The additional 30bp scenario is an explicit cash-cost assumption, not measured impact. Real dated-contract roll execution, financing, FX spreads, daily settlement transfers, exchange margin calls, liquidity caps and the shared portfolio's monthly gate are not modeled.

Execution manifests and their source hashes are retained as historical run records from before publication packaging. The launcher, folder name, README and publication wording were added/updated afterwards; input prices, saved results and trading formulas were not changed by packaging. No raw PDF, virtual environment, cache or failed development output is included. See `packaging_manifest.json` for the published file checksums.
