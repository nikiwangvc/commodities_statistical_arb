"""Portfolio backtest utilities."""
from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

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
    create_instrument,
    create_futures_instrument,
    df_to_bars,
    VENUE_NAME,
    SIZE_PREC,
)

log = logging.getLogger(__name__)


def create_portfolio_engine() -> BacktestEngine:
    """Create and configure a portfolio backtest engine."""
    engine_cfg_kwargs: dict = {"trader_id": "WFABT-PORTFOLIO"}
    if LoggingConfig is not None:
        engine_cfg_kwargs["logging"] = LoggingConfig(
            log_level="WARNING", bypass_logging=True
        )
    engine = BacktestEngine(config=BacktestEngineConfig(**engine_cfg_kwargs))
    return engine


def configure_portfolio_fee_model(
    use_futures: bool,
    raw_fee: float,
    raw_slippage: float
) -> tuple[Any, Decimal | None]:
    """Configure fee model for portfolio backtest."""
    if use_futures:
        venue_fee_model = PerContractFeeModel(Money(raw_fee, USD))
        instr_fee = Decimal(str(raw_slippage)) if raw_slippage > 0.0 else None
    else:
        combined_fee    = raw_fee + raw_slippage
        venue_fee_model = MakerTakerFeeModel()
        instr_fee = Decimal(str(combined_fee)) if combined_fee > 0.0 else None
    
    return venue_fee_model, instr_fee


def validate_lags(
    lags_cfg: dict,
    prices_dir: str,
    min_bars: int,
    log_price: bool,
    sym_frame: dict[str, pd.DataFrame],
    sym_mult: dict[str, float]
) -> list[tuple[str, dict]]:
    """Validate lags and pre-load symbol data."""
    import numpy as np
    from src.engine.data.loader import read_price_df, clamp_ohlc
    
    valid_lags: list[tuple[str, dict]] = []
    
    for lag_name, lag_data in lags_cfg.items():
        assets = lag_data.get("Assets", [])
        if len(assets) < 2:
            log.warning("Skipping %s — fewer than 2 assets.", lag_name)
            continue
        sym_a, sym_b    = assets[0], assets[1]
        multipliers     = lag_data.get("multiple", [1.0, 1.0])
        while len(multipliers) < 2:
            multipliers.append(1.0)

        ok = True
        for sym, mult in zip([sym_a, sym_b], multipliers):
            if sym not in sym_frame:
                try:
                    df_sym = read_price_df(prices_dir, sym)
                    if log_price:
                        df_sym = clamp_ohlc(np.exp(df_sym))
                    sym_frame[sym] = df_sym
                    sym_mult[sym]  = float(mult)
                except FileNotFoundError as exc:
                    log.error("Skipping %s — %s", lag_name, exc)
                    ok = False
                    break
        if ok:
            valid_lags.append((lag_name, lag_data))
    
    return valid_lags


def create_strategy_for_lag(
    idx: int,
    lag_name: str,
    lag_data: dict,
    sym_frame: dict[str, pd.DataFrame],
    min_bars: int,
    use_futures: bool,
    params: dict,
    initial_cash: float,
    integer_qty: bool
) -> tuple[Any, str] | None:
    """Create a WFA strategy for a single lag in portfolio."""
    from src.strategies import WFAStrategy, WFAStrategyConfig
    
    assets      = lag_data.get("Assets", [])
    sym_a, sym_b = assets[0], assets[1]
    multipliers  = lag_data.get("multiple", [1.0, 1.0])
    while len(multipliers) < 2:
        multipliers.append(1.0)
    mult_a, mult_b = float(multipliers[0]), float(multipliers[1])

    # Check enough common bars exist for this pair.
    common_len = len(
        sym_frame[sym_a].index.intersection(sym_frame[sym_b].index)
    )
    if common_len < min_bars:
        log.warning(
            "Skipping %s — only %d common bars (need %d).",
            lag_name, common_len, min_bars,
        )
        return None

    if use_futures:
        iid_a = f"{sym_a}.{VENUE_NAME}"
        iid_b = f"{sym_b}.{VENUE_NAME}"
    else:
        iid_a = f"{sym_a}/USD.{VENUE_NAME}"
        iid_b = f"{sym_b}/USD.{VENUE_NAME}"

    cfg = WFAStrategyConfig(
        order_id_tag            = f"{idx:03d}",
        instrument_id_a         = iid_a,
        instrument_id_b         = iid_b,
        mult_a                  = mult_a,
        mult_b                  = mult_b,
        in_sample               = int(params.get("in_sample", 500)),
        out_of_sample           = int(params.get("out_of_sample", 50)),
        entry_z                 = float(params.get("entry_z",       2.0)),
        exit_z                  = float(params.get("exit_z",        0.0)),
        stop_loss_z             = float(params.get("stop_loss_z",   6.0)),
        risk_pct                = float(params.get("risk_pct",      0.03)),
        initial_cash            = initial_cash,
        johansen_filter         = bool(params.get("johansen_filter", True)),
        johansen_cv             = int(params.get("johansen_cv",     95)),
        integer_qty             = integer_qty,
        max_holding_period_days = int(params.get("max_holding_period_days", 0)),
        # Half-life filtering parameters
        halflife_filter_enabled = bool(params.get("halflife_filter_enabled", True)),
        rolling_window_days = int(params.get("rolling_window_days", 20)),
        max_halflife_days = int(params.get("max_halflife_days", 15)),
    )
    strategy = WFAStrategy(config=cfg)
    
    return strategy, lag_name