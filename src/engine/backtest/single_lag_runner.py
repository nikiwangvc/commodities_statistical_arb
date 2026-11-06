"""Single lag backtest runner."""
from __future__ import annotations

import logging
import os
from decimal import Decimal
from typing import Any

import numpy as np
import pandas as pd

try:
    from nautilus_trader.config import BacktestEngineConfig, LoggingConfig
except ImportError:                        # older layout
    from nautilus_trader.backtest.engine import BacktestEngineConfig  # type: ignore
    LoggingConfig = None                   # type: ignore

from nautilus_trader.backtest.engine import BacktestEngine
from nautilus_trader.backtest.models import MakerTakerFeeModel, PerContractFeeModel
from nautilus_trader.model.currencies import USD
from nautilus_trader.model.enums import AccountType, OmsType
from nautilus_trader.model.identifiers import Venue
from nautilus_trader.model.objects import Money

from src.engine.data.loader import (
    read_price_df,
    align_pair,
    clamp_ohlc,
    create_instrument,
    create_futures_instrument,
    df_to_bars,
    VENUE_NAME,
    SIZE_PREC,
)
from src.strategies import WFAStrategy, WFAStrategyConfig
from src.analysis.charts import plot_wfa_lag
from src.analysis.metrics import compute_metrics, trade_stats


log = logging.getLogger(__name__)


def create_backtest_engine(lag_name: str) -> BacktestEngine:
    """Create and configure a NautilusTrader backtest engine."""
    engine_cfg_kwargs: dict = {"trader_id": f"WFABT-{lag_name}"}
    if LoggingConfig is not None:
        engine_cfg_kwargs["logging"] = LoggingConfig(log_level="WARNING", bypass_logging=True)
    engine = BacktestEngine(config=BacktestEngineConfig(**engine_cfg_kwargs))
    
    return engine


def configure_venue_fee_model(
    lag_name: str,
    use_futures: bool,
    raw_fee: float,
    raw_slippage: float,
    initial_cash: float,
    apply_futures_slippage: bool = False,
) -> tuple[Any, Decimal | None]:
    """Configure fee model and calculate instrument fee.

    ``apply_futures_slippage`` (audit A07, default False = original behaviour):
    when True on the futures path, the venue fee model also charges
    ``raw_slippage`` x fill notional on every fill.  When False the original
    ``PerContractFeeModel`` is used and the slippage is not charged.
    """
    if use_futures and apply_futures_slippage:
        from src.engine.backtest.fee_models import PerContractPlusNotionalSlippageFeeModel
        venue_fee_model = PerContractPlusNotionalSlippageFeeModel(Money(raw_fee, USD), raw_slippage)
        # instrument fee kept as on the original path (unused by this fee model)
        instr_fee = Decimal(str(raw_slippage)) if raw_slippage > 0.0 else None
        log.info(
            "%s: fee_model=PerContractPlusNotionalSlippageFeeModel(%.2f USD/contract + %.4f%% of notional)",
            lag_name, raw_fee, raw_slippage * 100,
        )
    elif use_futures:
        venue_fee_model = PerContractFeeModel(Money(raw_fee, USD))
        instr_fee = Decimal(str(raw_slippage)) if raw_slippage > 0.0 else None
        log.info(
            "%s: fee_model=PerContractFeeModel(%.2f USD/contract), slippage=%.4f%%",
            lag_name, raw_fee, raw_slippage * 100,
        )
    else:
        combined_fee = raw_fee + raw_slippage
        venue_fee_model = MakerTakerFeeModel()
        instr_fee = Decimal(str(combined_fee)) if combined_fee > 0.0 else None
        log.info(
            "%s: fee_model=MakerTakerFeeModel, taker_fee=%.4f%% (fee=%.4f + slippage=%.4f)",
            lag_name, combined_fee * 100, raw_fee * 100, raw_slippage * 100,
        )
    
    return venue_fee_model, instr_fee


def create_instruments_and_bars(
    sym_a: str,
    sym_b: str,
    mult_a: float,
    mult_b: float,
    df_a: pd.DataFrame,
    df_b: pd.DataFrame,
    use_futures: bool,
    size_prec: int,
    instr_fee: Decimal | None,
) -> tuple[Any, Any, list[Any], list[Any], str, str]:
    """Create trading instruments and bar data."""
    if use_futures:
        instr_a = create_futures_instrument(sym_a, mult_a, size_prec=size_prec,
                                            taker_fee=instr_fee, maker_fee=instr_fee)
        instr_b = create_futures_instrument(sym_b, mult_b, size_prec=size_prec,
                                            taker_fee=instr_fee, maker_fee=instr_fee)
        bars_a  = df_to_bars(df_a, sym_a, size_prec=size_prec, futures=True)
        bars_b  = df_to_bars(df_b, sym_b, size_prec=size_prec, futures=True)
        iid_a   = f"{sym_a}.{VENUE_NAME}"
        iid_b   = f"{sym_b}.{VENUE_NAME}"
    else:
        instr_a = create_instrument(sym_a, size_prec=size_prec,
                                    taker_fee=instr_fee, maker_fee=instr_fee)
        instr_b = create_instrument(sym_b, size_prec=size_prec,
                                    taker_fee=instr_fee, maker_fee=instr_fee)
        bars_a  = df_to_bars(df_a, sym_a, size_prec=size_prec)
        bars_b  = df_to_bars(df_b, sym_b, size_prec=size_prec)
        iid_a   = f"{sym_a}/USD.{VENUE_NAME}"
        iid_b   = f"{sym_b}/USD.{VENUE_NAME}"
    
    return instr_a, instr_b, bars_a, bars_b, iid_a, iid_b


def save_timeseries(output_dir: str, dates_idx: pd.Index, pricea_s: pd.Series,
                   priceb_s: pd.Series, spread_s: pd.Series, 
                   zscore_s: pd.Series, equity_s: pd.Series) -> None:
    """Save timeseries data to CSV."""
    os.makedirs(output_dir, exist_ok=True)
    ts_df = pd.DataFrame({
        "price_a": pricea_s.values,
        "price_b": priceb_s.values,
        "spread":  spread_s.values,
        "zscore":  zscore_s.values,
        "equity":  equity_s.values,
    }, index=dates_idx)
    ts_df.index.name = "date"
    ts_df.to_csv(os.path.join(output_dir, "timeseries.csv"))


def generate_chart(
    lag_name: str,
    sym_a: str,
    sym_b: str,
    strategy: WFAStrategy,
    output_dir: str,
    initial_cash: float,
    in_sample: int,
    out_of_sample: int,
    params: dict
) -> None:
    """Generate chart for the lag."""
    try:
        chart_path = plot_wfa_lag(
            lag_name     = lag_name,
            asset_a      = sym_a,
            asset_b      = sym_b,
            dates        = strategy.rec_dates,
            prices_a     = strategy.rec_prices_a,
            prices_b     = strategy.rec_prices_b,
            zscores      = strategy.rec_zscores,
            equity       = strategy.rec_equity,
            signals      = strategy.rec_signals,
            output_dir   = output_dir,
            initial_cash = initial_cash,
            in_sample    = in_sample,
            out_of_sample = out_of_sample,
            entry_z      = float(params.get("entry_z", 2.5)),
            exit_z       = float(params.get("exit_z",  0.5)),
        )
        log.info("Chart saved → %s", chart_path)
    except Exception as exc:
        log.warning("Chart generation failed for %s: %s", lag_name, exc)


def save_engine_reports(engine: BacktestEngine, output_dir: str) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Save NautilusTrader engine reports."""
    off_positions_df = engine.trader.generate_positions_report()
    off_fills_df     = engine.trader.generate_order_fills_report()
    off_account_df   = engine.trader.generate_account_report(Venue(VENUE_NAME))

    if not off_positions_df.empty:
        off_positions_df.to_csv(os.path.join(output_dir, "nt_positions.csv"))
    if not off_fills_df.empty:
        off_fills_df.to_csv(os.path.join(output_dir, "nt_fills.csv"))
    if not off_account_df.empty:
        off_account_df.to_csv(os.path.join(output_dir, "nt_account.csv"))
    
    return off_positions_df, off_fills_df, off_account_df


def save_performance_metrics(
    analyzer: Any,
    lag_name: str,
    equity_s: pd.Series,
    trades_df: pd.DataFrame,
    off_stats_ret: Any,
    off_stats_gen: Any,
    output_dir: str,
    lag_name_field: str,
    assets: list[str]
) -> dict[str, Any]:
    """Calculate and save performance metrics."""
    perf = compute_metrics(equity_s)
    if not trades_df.empty:
        perf.update(trade_stats(trades_df))

    perf["nt_stats_returns"] = off_stats_ret
    perf["nt_stats_general"] = off_stats_gen
    perf["lag_name"] = lag_name_field
    perf["assets"]   = "/".join(assets)

    if not trades_df.empty:
        trades_df.to_csv(os.path.join(output_dir, "trades.csv"), index=False)
    pd.DataFrame([perf]).to_csv(os.path.join(output_dir, "metrics.csv"), index=False)
    
    return perf