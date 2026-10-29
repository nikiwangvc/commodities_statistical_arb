"""Backward-compatible re-export shim for WFAStrategy.

The strategy has been refactored into a class hierarchy:
  strategy_base.py        -> WFAStrategyBase, WFAStrategyConfig
  strategy_backtest.py    -> WFABacktestStrategy
  strategy_live_base.py   -> WFALiveStrategyBase
  strategy_live_crypto.py -> WFALiveCryptoStrategy
  strategy_live_future.py -> WFALiveFutureStrategy

Importing WFAStrategy or WFAStrategyConfig from this module continues to work
unchanged for backtest code (engine.py, backtest.py).
"""
from src.strategies.base.strategy import WFAStrategyConfig, WFAStrategyBase
from src.strategies.backtest.strategy import WFABacktestStrategy

# Legacy alias — existing code using WFAStrategy continues to work.
WFAStrategy = WFABacktestStrategy

__all__ = ["WFAStrategyConfig", "WFAStrategyBase", "WFABacktestStrategy", "WFAStrategy"]
