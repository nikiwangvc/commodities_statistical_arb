"""BacktestEngine orchestration for the WFA walk-forward backtester.

Refactored version keeping original API while delegating to modular components.
"""
from __future__ import annotations

# ── public API ────────────────────────────────────────────────────────────
from src.engine.backtest.single_lag import run_single_lag
from src.engine.backtest.portfolio import run_portfolio_backtest
from src.engine.backtest.wfa_legacy import run_wfa_backtest

__all__ = [
    "run_single_lag",
    "run_portfolio_backtest", 
    "run_wfa_backtest",
]