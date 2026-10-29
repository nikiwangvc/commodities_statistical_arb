"""Main portfolio backtest execution."""
from __future__ import annotations

import logging
import os
from typing import Any

import pandas as pd

from nautilus_trader.model.currencies import USD
from nautilus_trader.model.enums import AccountType, OmsType
from nautilus_trader.model.identifiers import Venue
from nautilus_trader.model.objects import Money

from src.engine.data.loader import (
    create_instrument,
    create_futures_instrument,
    df_to_bars,
    VENUE_NAME,
    SIZE_PREC,
)
from src.strategies import WFAStrategy
from src.engine.backtest.portfolio_utils import (
    create_portfolio_engine,
    configure_portfolio_fee_model,
    validate_lags,
    create_strategy_for_lag,
)
from src.engine.backtest.portfolio_runner import (
    run_portfolio_engine,
    save_portfolio_outputs,
)
from src.analysis.metrics import compute_metrics

log = logging.getLogger(__name__)


def run_portfolio_backtest(
    lags_cfg:     dict,
    params:       dict,
    prices_dir:   str,
    output_dir:   str,
    initial_cash: float = 1_000_000.0,
    integer_qty:  bool = False,
    log_price:    bool = True,
) -> dict[str, Any]:
    """Run **all** lags simultaneously in a single BacktestEngine.

    All N strategies share one account.  ``_get_nav()`` on every strategy
    returns the same total account value, giving the true portfolio equity
    including diversification / concentration / drawdown effects.

    ``initial_cash`` is the **total portfolio** budget (not per-lag).
    Adjust ``risk_pct`` in params so that N * max_orders * risk_pct ≤ 1.

    Parameters
    ----------
    lags_cfg     : parsed lags_<type>.json — keys are lag names.
    params       : parsed backtest_params_<type>.json.
    prices_dir   : directory with per-symbol CSV files.
    output_dir   : root output dir; sub-dirs are created automatically.
    initial_cash : total portfolio capital in USD.
    integer_qty  : True for futures (round to whole contracts).

    Returns
    -------
    dict with keys:
        ``equity``   — pd.Series  portfolio equity (daily, DatetimeIndex)
        ``metrics``  — dict       portfolio Sharpe / MDD / CAGR etc.
        ``per_lag``  — dict[str, dict]  per-lag: signals, timeseries, metrics
        ``run_dir``  — str        absolute path to *output_dir*
    """
    os.makedirs(output_dir, exist_ok=True)

    in_sample     = int(params.get("in_sample",     500))
    out_of_sample = int(params.get("out_of_sample",  50))
    min_bars      = in_sample + out_of_sample

    size_prec   = 0 if integer_qty else SIZE_PREC
    use_futures = integer_qty
    raw_fee      = float(params.get("fee",      0.0))
    raw_slippage = float(params.get("slippage", 0.0))

    # ── 1. Pre-load all unique symbol price data ──────────────────────────
    sym_frame: dict[str, pd.DataFrame] = {}
    sym_mult:  dict[str, float]        = {}

    valid_lags = validate_lags(
        lags_cfg, prices_dir, min_bars, log_price, 
        sym_frame, sym_mult
    )

    if not valid_lags:
        log.error("No valid lags found — aborting portfolio backtest.")
        return {}

    log.info(
        "Portfolio backtest: %d lags  initial_cash=%.0f  "
        "in_sample=%d  out_of_sample=%d",
        len(valid_lags), initial_cash, in_sample, out_of_sample,
    )

    # ── 2. Build one engine with one shared account ───────────────────────
    engine = create_portfolio_engine()
    venue_fee_model, instr_fee = configure_portfolio_fee_model(
        use_futures, raw_fee, raw_slippage
    )

    engine.add_venue(
        venue             = Venue(VENUE_NAME),
        oms_type          = OmsType.NETTING,
        account_type      = AccountType.MARGIN,
        base_currency     = USD,
        starting_balances = [Money(initial_cash, USD)],
        fee_model         = venue_fee_model,
    )

    # ── 3. Add unique instruments + bar data (deduplicated) ───────────────
    for sym, df in sym_frame.items():
        mult = sym_mult[sym]
        if use_futures:
            instr = create_futures_instrument(
                sym, mult, size_prec=size_prec,
                taker_fee=instr_fee, maker_fee=instr_fee,
            )
        else:
            instr = create_instrument(
                sym, size_prec=size_prec,
                taker_fee=instr_fee, maker_fee=instr_fee,
            )
        engine.add_instrument(instr)
        bars = df_to_bars(df, sym, size_prec=size_prec, futures=use_futures)
        engine.add_data(bars)

    log.info("Added %d unique instruments to engine.", len(sym_frame))

    # ── 4. Build and add one strategy per lag ─────────────────────────────
    strategies: dict[str, WFAStrategy] = {}
    tag_to_lag: dict[str, str] = {}

    for idx, (lag_name, lag_data) in enumerate(valid_lags):
        result = create_strategy_for_lag(
            idx, lag_name, lag_data, sym_frame, min_bars,
            use_futures, params, initial_cash, integer_qty
        )
        
        if result is None:
            continue
            
        strategy, actual_lag_name = result
        engine.add_strategy(strategy)
        strategies[actual_lag_name] = strategy
        tag_to_lag[f"{idx:03d}"] = actual_lag_name
        log.info("  + strategy [%03d] %s  (%s / %s)", idx, actual_lag_name, 
                lag_data.get("Assets", ["?", "?"])[0],
                lag_data.get("Assets", ["?", "?"])[1])

    if not strategies:
        log.error("No strategies added — aborting.")
        engine.dispose()
        return {}

    # ── 5. Run all strategies together and collect results ────────────────
    portfolio_equity, per_lag, attribution_df = run_portfolio_engine(
        engine, strategies, valid_lags, lags_cfg, output_dir,
        params, initial_cash, in_sample, out_of_sample,
        use_futures, integer_qty
    )

    if portfolio_equity.empty:
        return {}

    # ── 6. Portfolio metrics ───────────────────────────────────────────────
    portfolio_metrics = compute_metrics(portfolio_equity)
    portfolio_metrics["n_lags"]       = len(strategies)
    portfolio_metrics["initial_cash"] = initial_cash

    # Official NautilusTrader portfolio analyzer stats
    analyzer = engine.portfolio.analyzer
    for line in analyzer.get_stats_returns_formatted():
        log.info("[PORTFOLIO]  %s", line)

    engine.dispose()

    # ── 7. Save portfolio outputs ─────────────────────────────────────────
    save_portfolio_outputs(
        output_dir, portfolio_equity, portfolio_metrics,
        attribution_df, per_lag, strategies
    )

    log.info(
        "Portfolio backtest done: %d strategies  "
        "final_equity=%.2f  sharpe=%.3f  max_dd=%.2f%%",
        len(strategies),
        float(portfolio_equity.iloc[-1]),
        portfolio_metrics.get("sharpe", float("nan")),
        portfolio_metrics.get("max_drawdown", float("nan")) * 100,
    )

    return {
        "equity":      portfolio_equity,
        "metrics":     portfolio_metrics,
        "per_lag":     per_lag,
        "attribution": attribution_df,
        "run_dir":     output_dir,
    }