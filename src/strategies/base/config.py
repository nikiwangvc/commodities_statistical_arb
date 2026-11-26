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
    # ── Audit fixes (branch fix/engine-audit). Every switch is OFF by default, so the
    #    behaviour as delivered is unchanged until a configuration turns a fix on.
    #    See research/fix_engine_audit/README.md for the evidence behind each one.
    # Fix 1, timing: act only when both legs' bars carry the same date.
    sync_legs: bool = False
    fill_lag_bars: int = 0             # with sync_legs: 0 = fill at the signal close, 1 = next paired close
    # Fix 5, liquidity: cap each order at a share of average daily volume (0 = off).
    max_participation: float = 0.0
    adv_window: int = 20
    charge_rolls: bool = False         # pay a round trip when the held contract changes
    # Fix 6, sizing: size on the real distance between the entry z and the stop.
    size_on_entry_z: bool = False
    max_gross_leverage: float = 0.0    # cap on (notional A + notional B) / NAV (0 = off)
    # Fix 7, hedge ratio: "abs" (as delivered) or "strict" (window rejected when the
    # estimate is not positive or lies outside [beta_min, beta_max]).
    beta_policy: str = "abs"
    beta_min: float = 0.2
    beta_max: float = 5.0
    fixed_beta: float = 0.0            # > 0 forces the hedge ratio (1.0 for a calendar spread)
