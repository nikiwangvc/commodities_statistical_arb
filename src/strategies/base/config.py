"""WFAStrategyConfig — immutable configuration shared by backtest and live strategies."""
from __future__ import annotations

from nautilus_trader.config import StrategyConfig


class WFAStrategyConfig(StrategyConfig, frozen=True):
    """Immutable config shared by backtest and live strategies.

    Callers must supply instrument_id_a and instrument_id_b at minimum.
    """
    instrument_id_a: str = ""      # e.g. "AAVE.SIM" or "BTC-USD.HYPERLIQUID"
    instrument_id_b: str = ""
    mult_a: float = 1.0            # contract multiplier for asset A
    mult_b: float = 1.0            # contract multiplier for asset B
    in_sample: int = 500           # IS window length (bars)
    out_of_sample: int = 50        # OOS window length (bars)
    entry_z: float = 2.0           # z-score entry threshold
    exit_z: float = 0.0            # z-score exit threshold (0 = exit at zero-crossing)
    stop_loss_z: float = 6.0       # survival-stop threshold
    risk_pct: float = 0.03         # fraction of NAV to risk per tranche
    initial_cash: float = 100_000.0
    johansen_filter: bool = True   # skip windows where Johansen test fails
    johansen_cv: int = 95          # significance level: 90, 95, or 99
    integer_qty: bool = False      # True for futures: round to whole contracts
    max_holding_period_days: int = 0  # force-exit after N calendar days (0 = disabled)
    # TWAP / notional sizing (used by live strategies only; ignored for backtest)
    twap_notional_per_slice: float = 10_000.0  # USD notional per TWAP slice
    twap_n_slices: int = 3
    twap_interval_sec: int = 30
    # Half-life filtering
    halflife_filter_enabled: bool = True        # enable/disable half-life filtering
    rolling_window_days: int = 20               # window for half-life calculation
    max_halflife_days: int = 15                 # maximum allowed half-life for entry
    # Entry caps (audits A11/A14). 0 = disabled = original behaviour.
    max_gross_leverage: float = 0.0             # cap post-entry gross notional / NAV
    max_volume_participation: float = 0.0       # cap each leg at this fraction of daily volume
