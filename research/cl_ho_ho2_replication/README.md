# CL/HO and HO/HO2 report replication (Mia)

This folder replicates two pairs from `doc/Portfolio Strategy Performance Report.pdf`, section 3, using independent Databento contract data:

- **CL/HO**: WTI crude vs heating oil.
- **HO/HO2**: heating oil front vs second month.

It runs the repo's own strategy code, unchanged, on NautilusTrader. One run per pair, no parameter search.

## Results (evaluation 2023-11-20 → 2026-04-10, 622 days, $10m account)

| Pair | Total return | Annual return | Sharpe | Max DD | Trades / winners | Avg hold | Peak gross leverage |
|---|---|---|---|---|---|---|---|
| CL/HO, ours | +9.3% | +3.7% | 0.77 | −3.2% | 3 / 2 | 25.7 days | 1.9× |
| CL/HO, report | +15.6% | +6.3% | 0.75 | −0.0% | 2 / 2 | 1.0 days | n/a |
| HO/HO2, ours | −1.0% | −0.4% | −0.03 | −8.5% | 4 / 2 | 3.8 days | 21.0× |
| HO/HO2, report | +28.8% | +11.5% | 1.07 | −5.0% | 6 / 6 | 9.5 days | n/a |

Full outputs are in `data/future/backtest/{cl_ho,ho_ho2}_replication/`: `summary.json`, `verification.json`, `completed_spread_trades.csv`, `evaluation_equity.csv`, and the `native/` folder with fills, positions, account and audits.

## Related

- Full write-up: `doc/CL_HO_HO2_Mia.docx`
- Data check (team data vs Mia's own download) and refinement tests: `refinements/` (see its README)

## Files

| Path | What it is |
|---|---|
| `data/future/raw/databento_pdf14/{CL,HO}/` | Raw Databento GLBX.MDP3 definitions and daily bars, pinned by SHA-256 |
| `scripts/build_cl_ho_ho2_prices.py` | Builds causal continuous series `data/future/prices_cl_ho_ho2/{CL,HO,HO2}.csv` plus an audit trail |
| `research/cl_ho_ho2_replication/strategy.py` | Timing-corrected subclass of the repo strategy, plus audits |
| `research/cl_ho_ho2_replication/single_lag.py` | The repo's single-pair runner, using that strategy |
| `research/cl_ho_ho2_replication/__main__.py` | Stages inputs and runs once; checks no other file changed |
| `research/cl_ho_ho2_replication/summarize.py` | Reconciles fills, positions and cash; writes the summary |
| `research/cl_ho_ho2_replication/configs/` | One fixed configuration per pair |

## Method

### Continuous series

The series are built without using any information that was not available at the time:

- A bar for UTC day D is usable from D+1.
- A contract is eligible only if its definition is known, it is activated, it has at least one earlier completed bar, and its expiry is more than 5 days away.
- The front contract rolls on a previous-day volume crossover (within 60 days of expiry), or when it leaves the eligible set.
- HO2 is always the next eligible expiry after HO, so it is never the same contract.
- Prices are forward ratio-adjusted from the latest common completed close, at most 7 days old.

The build re-checks every row against the raw bars. It also passes prefix-invariance tests: rebuilding with data cut off at a date leaves all earlier rows unchanged.

### Engine

The engine is NautilusTrader running the repo strategy with two timing fixes:

- it acts only when both legs show the same completed day;
- orders decided on day D fill at the next paired close.

### Settings

The repo parameters are kept, except that the Johansen filter is turned on and `risk_pct` is set to 0.05, to match the report.

| Setting | Value |
|---|---|
| Entry / exit / stop (\|z\|) | 2 / 0.5 / 4 |
| Maximum hold | 40 calendar days |
| Estimation window | 200 days, refit every 50 days |
| Commission | $2 per contract side |
| Calendar | Weekday UTC observations only |

### Limitations

- Prices are synthetic adjusted prices, so roll transactions are not costed.
- Prices are last trades, not official settlement prices.
- The configured 0.003 slippage is not applied by the repo's fee model.

## Reproduce (repo root, NautilusTrader environment)

```
python3 -B scripts/build_cl_ho_ho2_prices.py
python3 -B -m research.cl_ho_ho2_replication cl_ho
python3 -B -m research.cl_ho_ho2_replication.summarize cl_ho
python3 -B -m research.cl_ho_ho2_replication ho_ho2
python3 -B -m research.cl_ho_ho2_replication.summarize ho_ho2
```
