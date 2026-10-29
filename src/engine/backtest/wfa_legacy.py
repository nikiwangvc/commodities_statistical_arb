"""Legacy WFA backtest runner (parallel mode)."""
from __future__ import annotations

import logging
import os
from typing import Any

import pandas as pd

from src.engine.backtest.single_lag import run_single_lag

log = logging.getLogger(__name__)


def run_wfa_backtest(
    lags_cfg:     dict,
    params:       dict,
    prices_dir:   str,
    output_dir:   str,
    initial_cash: float = 100_000.0,
    integer_qty:  bool = False,
    log_price:    bool = True,
) -> dict[str, Any]:
    """Run WFA backtest for every lag in *lags_cfg*.

    Parameters
    ----------
    lags_cfg    : parsed lags_<type>.json — keys are lag names.
    params      : parsed backtest_params.json.
    prices_dir  : directory containing price CSVs.
    output_dir  : root output directory; per-lag sub-dirs are created inside.

    Returns
    -------
    dict with keys: run_dir, all_metrics.
    """
    os.makedirs(output_dir, exist_ok=True)

    lag_equity_map: dict[str, pd.Series] = {}
    all_metrics:    list[dict]           = []

    for lag_name, lag_data in lags_cfg.items():
        assets      = lag_data.get("Assets", [])
        coint_vec   = lag_data.get("Coint_Vector", [1.0, -1.0])
        multipliers = lag_data.get("multiple", [1.0, 1.0])

        while len(multipliers) < 2:
            multipliers.append(1.0)

        lag_out_dir = os.path.join(output_dir, lag_name)

        result = run_single_lag(
            lag_name     = lag_name,
            assets       = assets,
            coint_vec    = coint_vec,
            multipliers  = multipliers,
            params       = params,
            prices_dir   = prices_dir,
            output_dir   = lag_out_dir,
            initial_cash = initial_cash,
            integer_qty  = integer_qty,
            log_price    = log_price,
        )

        if result:
            lag_equity_map[lag_name] = result["equity"]
            all_metrics.append(result["metrics"])
        else:
            log.warning("No result for %s — skipped.", lag_name)

    # ── summary metrics CSV ───────────────────────────────────────────────
    if all_metrics:
        summary_df = pd.DataFrame(all_metrics)
        # Sort by Sharpe (descending) for easier inspection
        if "sharpe" in summary_df.columns:
            summary_df = summary_df.sort_values(
                by="sharpe", ascending=False, na_position="last"
            )
        summary_df.to_csv(
            os.path.join(output_dir, "summary_metrics.csv"), index=False
        )

    log.info(
        "WFA backtest complete: %d / %d lags.",
        len(lag_equity_map), len(lags_cfg),
    )

    return {
        "run_dir":     output_dir,
        "all_metrics": all_metrics,
    }