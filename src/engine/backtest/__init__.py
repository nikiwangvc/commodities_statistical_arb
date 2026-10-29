"""Backtest engine modules."""
from src.engine.backtest.trade_extractor import extract_trades
from src.engine.backtest.single_lag import run_single_lag
from src.engine.backtest.portfolio import run_portfolio_backtest
from src.engine.backtest.wfa_legacy import run_wfa_backtest

__all__ = [
    "extract_trades",
    "run_single_lag",
    "run_portfolio_backtest",
    "run_wfa_backtest",
]