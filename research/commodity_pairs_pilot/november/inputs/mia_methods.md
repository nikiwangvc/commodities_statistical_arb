# Refinement tests and data check for CL/HO and HO/HO2 (Mia)

This folder backs sections 1.1 and 3 of `doc/CL_HO_HO2_Mia.docx`.

| File | Purpose |
|---|---|
| `compare_data.py` | Compares the team's Databento files (sourced by Pu Chen) with Mia's independent Databento download. Output: `data_comparison.json`, report Table 2 |
| `data/mia_databento_CL_HO_generic.csv` | Mia's independent Databento download for CL and HO, 2019 to Oct 2026, with the front, second and third contract each day |
| `build_long_history.py` | Builds the 2019–2026 CL, HO and HO2 series into `data/future/prices_cl_ho_long/` |
| `engine.py` | Independent re-implementation of the repository strategy in pandas (details below) |
| `cl_ho_refinements.py` | Runs the five pre-specified refinements on both samples. Output: `refinement_results.csv`, report Table 6 |
| `universe_cl_ho.json` | Contract multipliers: CL 1,000 and HO 42,000 |

## About `engine.py`

The refinements change the sizing and hedge rules, so they are run in `engine.py` rather than NautilusTrader. `engine.py` uses the same estimation, z-score signal, stop, holding-period and sizing rules as the repository strategy. It replaces NautilusTrader with a simple daily mark-to-market ledger.

It is validated against the native NautilusTrader run in `research/cl_ho_ho2_replication/`, with the report settings:

| Pair | `engine.py` | NautilusTrader |
|---|---|---|
| CL/HO | +9.5% | +9.3% |
| HO/HO2 | −0.8% | −1.0% |

Trade counts, winners and holding periods are identical.

## Run (from the repository root; needs pandas and statsmodels, not NautilusTrader)

```
python3 -B refinements/compare_data.py
python3 -B refinements/build_long_history.py refinements/data/mia_databento_CL_HO_generic.csv data/future/prices_cl_ho_long refinements/universe_cl_ho.json
python3 -B refinements/cl_ho_refinements.py
```

The third command also needs `data/future/prices_cl_ho_ho2/`, which `scripts/build_cl_ho_ho2_prices.py` creates.

## Configurations (fixed before running; no parameter search)

| Code | Configuration |
|---|---|
| R0 | Report settings with timing correction (signal at close D, fill at the next paired close) |
| R1 | Fixed hedge β = 1, without the Johansen gate |
| R1b | Fixed hedge β = 1, with the Johansen gate kept |
| R2 | Volatility-target sizing (7.5% annual) plus a 3× gross leverage cap |
| R3 | R1 + R2 |
| R4 | R3 + 5 bp slippage and roll costs |

Each configuration is tested on two samples:

- **A.** 2023-11-20 to 2026-04-10, using the team data.
- **B.** 2019-10 to 2026-10, using Mia's own download.
