"""Portfolio backtest runner."""
from __future__ import annotations

import logging
import os
from typing import Any

import pandas as pd

from src.engine.backtest.portfolio_utils import (
    create_portfolio_engine,
    configure_portfolio_fee_model,
    validate_lags,
    create_strategy_for_lag,
)
from src.engine.backtest.trade_extractor import extract_trades
from src.analysis.charts import plot_wfa_lag, plot_portfolio
from src.analysis.metrics import (
    compute_metrics,
    trade_stats,
    monthly_returns,
    lag_attribution,
)

log = logging.getLogger(__name__)


def run_portfolio_engine(
    engine: Any,
    strategies: dict[str, Any],
    valid_lags: list[tuple[str, dict]],
    lags_cfg: dict,
    output_dir: str,
    params: dict,
    initial_cash: float,
    in_sample: int,
    out_of_sample: int,
    use_futures: bool,
    integer_qty: bool
) -> tuple[pd.Series, dict[str, dict], pd.DataFrame]:
    """Run portfolio engine and collect results."""
    log.info("Running portfolio engine with %d strategies…", len(strategies))
    engine.run()

    # Build portfolio equity series
    date_equity: dict[pd.Timestamp, float] = {}
    for strategy in strategies.values():
        for d, eq in zip(strategy.rec_dates, strategy.rec_equity):
            date_equity[pd.Timestamp(d)] = float(eq)

    if not date_equity:
        log.error("No equity data recorded — check that bar data is present.")
        engine.dispose()
        return pd.Series(), {}, pd.DataFrame()

    portfolio_equity = (
        pd.Series(date_equity, name="equity")
        .sort_index()
    )
    portfolio_equity.index.name = "date"

    # Per-lag timeseries + trade records
    per_lag = _process_per_lag_results(
        strategies, lags_cfg, output_dir, params,
        initial_cash, in_sample, out_of_sample
    )

    # Attribution data
    attribution_df = _compute_attribution(
        engine, valid_lags, strategies
    )

    return portfolio_equity, per_lag, attribution_df


def _process_per_lag_results(
    strategies: dict[str, Any],
    lags_cfg: dict,
    output_dir: str,
    params: dict,
    initial_cash: float,
    in_sample: int,
    out_of_sample: int
) -> dict[str, dict]:
    """Process results for each individual lag."""
    per_lag: dict[str, dict] = {}

    for lag_name, strategy in strategies.items():
        lag_data    = lags_cfg.get(lag_name, {})
        assets      = lag_data.get("Assets", ["?", "?"])
        sym_a, sym_b = assets[0], assets[1]
        lag_out_dir = os.path.join(output_dir, lag_name)
        os.makedirs(lag_out_dir, exist_ok=True)

        if not strategy.rec_dates:
            per_lag[lag_name] = {}
            continue

        dates_idx = pd.to_datetime(strategy.rec_dates)

        # Save lag timeseries
        ts_df = pd.DataFrame({
            "price_a": strategy.rec_prices_a,
            "price_b": strategy.rec_prices_b,
            "spread":  strategy.rec_spreads,
            "zscore":  strategy.rec_zscores,
        }, index=dates_idx)
        ts_df.index.name = "date"
        ts_df.to_csv(os.path.join(lag_out_dir, "timeseries.csv"))

        # Per-lag signal chart
        _generate_lag_chart(
            lag_name, sym_a, sym_b, strategy, lag_out_dir,
            initial_cash, in_sample, out_of_sample, params
        )

        # Trade-level stats
        lag_metrics = _process_lag_trades(strategy, lag_name, sym_a, sym_b, lag_out_dir)
        
        per_lag[lag_name] = {
            "signals":   strategy.rec_signals,
            "trades_df": lag_metrics.get("trades_df", pd.DataFrame()),
            "metrics":   lag_metrics,
        }

    return per_lag


def _generate_lag_chart(
    lag_name: str,
    sym_a: str,
    sym_b: str,
    strategy: Any,
    output_dir: str,
    initial_cash: float,
    in_sample: int,
    out_of_sample: int,
    params: dict
) -> None:
    """Generate chart for a single lag."""
    try:
        plot_wfa_lag(
            lag_name      = lag_name,
            asset_a       = sym_a,
            asset_b       = sym_b,
            dates         = strategy.rec_dates,
            prices_a      = strategy.rec_prices_a,
            prices_b      = strategy.rec_prices_b,
            zscores       = strategy.rec_zscores,
            equity        = strategy.rec_equity,
            signals       = strategy.rec_signals,
            output_dir    = output_dir,
            initial_cash  = initial_cash,
            in_sample     = in_sample,
            out_of_sample = out_of_sample,
            entry_z       = float(params.get("entry_z", 2.5)),
            exit_z        = float(params.get("exit_z",  0.5)),
        )
    except Exception as exc:
        log.warning("Chart generation failed for %s: %s", lag_name, exc)


def _process_lag_trades(
    strategy: Any,
    lag_name: str,
    sym_a: str,
    sym_b: str,
    output_dir: str
) -> dict[str, Any]:
    """Process trade statistics for a single lag."""
    dates_idx = pd.to_datetime(strategy.rec_dates)
    equity_placeholder = pd.Series(
        strategy.rec_equity, index=dates_idx, name="equity"
    )
    trades_df = extract_trades(strategy.rec_signals, equity_placeholder)
    
    lag_metrics: dict = {}
    if not trades_df.empty:
        lag_metrics = trade_stats(trades_df)
        trades_df.to_csv(os.path.join(output_dir, "trades.csv"), index=False)
    
    lag_metrics["lag_name"] = lag_name
    lag_metrics["assets"]   = f"{sym_a}/{sym_b}"
    
    pd.DataFrame([lag_metrics]).to_csv(
        os.path.join(output_dir, "metrics.csv"), index=False
    )
    
    return {"trades_df": trades_df, **lag_metrics}


def _compute_attribution(
    engine: Any,
    valid_lags: list[tuple[str, dict]],
    strategies: dict[str, Any]
) -> pd.DataFrame:
    """Compute P&L attribution across lags."""
    from nautilus_trader.model.identifiers import Venue
    from src.engine.data.loader import VENUE_NAME
    
    off_fills_df = engine.trader.generate_order_fills_report()
    
    # Symbol → point-value map for correct futures P&L scaling
    _mult_map: dict[str, float] = {}
    for _lag_name, _lag_data in valid_lags:
        _assets = _lag_data.get("Assets", [])
        _mults  = _lag_data.get("multiple", [1.0, 1.0])
        while len(_mults) < 2:
            _mults.append(1.0)
        for _sym, _mult in zip(_assets, _mults):
            _mult_map.setdefault(_sym, float(_mult))

    tag_to_lag: dict[str, str] = {}
    for idx, (lag_name, _) in enumerate(valid_lags):
        if lag_name in strategies:
            tag_to_lag[f"{idx:03d}"] = lag_name

    attribution_df = lag_attribution(off_fills_df, tag_to_lag, _mult_map)
    if not attribution_df.empty:
        log.info("P&L attribution computed for %d lags.", len(attribution_df))
    else:
        log.warning("P&L attribution unavailable (fills report empty or missing columns).")
    
    return attribution_df


def save_portfolio_outputs(
    output_dir: str,
    portfolio_equity: pd.Series,
    portfolio_metrics: dict[str, Any],
    attribution_df: pd.DataFrame,
    per_lag: dict[str, dict],
    strategies: dict[str, Any]
) -> None:
    """Save portfolio outputs to files."""
    portfolio_dir = os.path.join(output_dir, "portfolio")
    os.makedirs(portfolio_dir, exist_ok=True)

    portfolio_equity.to_csv(
        os.path.join(portfolio_dir, "equity.csv"), header=True
    )
    pd.DataFrame([portfolio_metrics]).to_csv(
        os.path.join(portfolio_dir, "metrics.csv"), index=False
    )

    # Attribution CSV
    if not attribution_df.empty:
        attribution_df.to_csv(
            os.path.join(portfolio_dir, "attribution.csv"), index=False
        )

    # Per-lag trade-stats summary
    all_lag_metrics = [v["metrics"] for v in per_lag.values() if v.get("metrics")]
    if all_lag_metrics:
        pd.DataFrame(all_lag_metrics).to_csv(
            os.path.join(output_dir, "summary_metrics.csv"), index=False
        )

    # Monthly returns
    monthly_rets = monthly_returns(portfolio_equity)
    monthly_rets.to_csv(os.path.join(portfolio_dir, "monthly_returns.csv"), header=True)

    # Portfolio chart
    try:
        chart_path = plot_portfolio(
            equity       = portfolio_equity,
            output_dir   = portfolio_dir,
            lag_names    = list(strategies.keys()),
            metrics      = portfolio_metrics,
            attribution  = attribution_df if not attribution_df.empty else None,
            monthly_rets = monthly_rets,
            initial_cash = portfolio_metrics.get("initial_cash", 0),
        )
        log.info("Portfolio chart saved → %s", chart_path)
    except Exception as exc:
        log.warning("Portfolio chart generation failed: %s", exc)