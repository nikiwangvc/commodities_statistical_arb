"""Signal execution mixin for WFA strategies — core entry/exit logic."""
from __future__ import annotations

import datetime as _dt
import logging
import math

from src.engine.data.math_utils import dollar_neutral_qty
from src.engine.data.halflife import calculate_rolling_halflife_with_alpha

log = logging.getLogger(__name__)


class SignalExecutionMixin:
    """Mixin handling z-score based entry signal generation.
    
    Expected methods provided elsewhere:
      - _check_stop_loss_z: StopLossMixin
      - _enter_tranche: PositionManagementMixin
      - _exit_all: PositionManagementMixin
      - _get_nav: abstract (implemented by concrete subclass)
    """
    
    # Expected attributes (provided by other mixins)
    _prices_a: list[float]
    _prices_b: list[float]
    _tranches: list[dict]
    _prev_z: float
    _open_date: any
    _is_beta: float | None
    _is_mu: float | None
    _is_sigma: float | None
    _johansen_ok: bool
    _current_halflife: float | None
    _has_sufficient_data_for_halflife: bool
    _halflife_is_mean_reverting: bool
    _halflife_alpha: float | None
    rec_dates: list
    rec_signals: list
    _cooling_off: bool
    _cooldown_z_sign: int
    _current_n: int
    _beta_stale: bool  # used when triggering re-estimate after exit
    
    config: any  # WFAStrategyConfig

    def _calculate_current_halflife(self) -> None:
        """
        Calculate rolling half-life using most recent price data.
        
        Sets self._current_halflife to:
          - float: half-life in days (when mean-reverting)
          - None: insufficient data, not mean-reverting, or calculation failed
        Also sets self._has_sufficient_data_for_halflife to track if we have
        enough data to make a meaningful calculation.
        """
        if not self.config.halflife_filter_enabled:
            self._current_halflife = None
            self._has_sufficient_data_for_halflife = False
            log.debug("Half-life filter disabled")
            return
            
        if len(self._prices_a) < self.config.rolling_window_days:
            self._current_halflife = None
            self._has_sufficient_data_for_halflife = False
            log.debug(
                "Insufficient data for half-life: %d prices < %d window",
                len(self._prices_a), self.config.rolling_window_days
            )
            return
            
        if self._is_beta is None:
            self._current_halflife = None
            self._has_sufficient_data_for_halflife = False
            log.debug("Cannot calculate half-life: beta is None")
            return

        # Convert price lists to Series for the halflife calculation
        import pandas as pd
        
        # Create index (just sequential integers for rolling calculation)
        idx = pd.RangeIndex(start=0, stop=len(self._prices_a))
        prices_a_series = pd.Series(self._prices_a, index=idx)
        prices_b_series = pd.Series(self._prices_b, index=idx)
        
        # Calculate half-life using rolling window
        from src.engine.data.halflife import calculate_rolling_halflife_with_alpha
        result = calculate_rolling_halflife_with_alpha(
            prices_a=prices_a_series,
            prices_b=prices_b_series,
            beta=self._is_beta,
            window_days=self.config.rolling_window_days,
            min_samples=10,
        )
        
        self._current_halflife = result['half_life']
        self._has_sufficient_data_for_halflife = result['has_sufficient_data']
        self._halflife_is_mean_reverting = result['is_mean_reverting']
        self._halflife_alpha = result['alpha']
        
        # Debug logging
        log.debug(
            "Half-life calculation: has_data=%s, mean_reverting=%s, alpha=%s, half_life=%s",
            self._has_sufficient_data_for_halflife,
            self._halflife_is_mean_reverting,
            self._halflife_alpha,
            self._current_halflife,
        )

    def _execute_signal(
        self,
        z: float,
        price_a: float,
        price_b: float,
        nav: float,
        date_val,
    ) -> None:
        """Generate entry/exit signals from z-score."""
        # Calculate current half-life for mean-reversion speed filter
        self._calculate_current_halflife()
        
        n_t = len(self._tranches)
        absz = abs(z)

        # 1. Hard stop-loss
        if self._check_stop_loss_z(price_a, price_b, date_val, z):
            return

        # 2. Max holding period expiry
        if (n_t > 0
                and self.config.max_holding_period_days > 0
                and self._open_date is not None
                and date_val is not None):
            od = self._open_date if isinstance(self._open_date, _dt.date) else self._open_date.date()
            cd = date_val if isinstance(date_val, _dt.date) else date_val.date()
            if (cd - od).days >= self.config.max_holding_period_days:
                self._exit_all(price_a, price_b, date_val, z, "max_holding_period")
                return

        # 3. Cooldown after stop-loss
        if self._cooling_off:
            if z * self._cooldown_z_sign <= 0.0:
                self._cooling_off = False
            else:
                return

        # 4. Exit on mean reversion
        if n_t > 0 and self._spread_dir * z >= -self.config.exit_z:
            self._exit_all(price_a, price_b, date_val, z, "exit")
            return

        # 5. Entry guards
        if not self._johansen_ok:
            return
        
        # Half-life mean-reversion speed filter
        if self.config.halflife_filter_enabled:
            # Block entry if we have sufficient data and spread is not mean-reverting
            if (self._has_sufficient_data_for_halflife and 
                not self._halflife_is_mean_reverting):
                log.debug(
                    "Entry blocked by half-life filter: spread not mean-reverting (alpha=%.6f)",
                    self._halflife_alpha if self._halflife_alpha is not None else float('nan')
                )
                return
                
            # Block entry if half-life is too slow (when we have a valid half-life value)
            if (self.config.max_halflife_days > 0 and
                self._current_halflife is not None and
                self._current_halflife >= self.config.max_halflife_days):
                log.debug(
                    "Entry blocked by half-life filter: half-life=%.2f days >= max=%.2f days",
                    self._current_halflife, self.config.max_halflife_days
                )
                return
            
        if self._tranches:
            return
        if self.config.stop_loss_z and absz > self.config.stop_loss_z:
            return

        # 6. Crossover entry detection
        if self._prev_z > self.config.entry_z and z < self.config.entry_z:
            if z <= self.config.exit_z:
                log.debug(
                    "Crossover entry skipped (short spread): z=%.4f already past exit_z=%.4f",
                    z, self.config.exit_z,
                )
                return
            direction = -1
        elif self._prev_z < -self.config.entry_z and z >= -self.config.entry_z:
            if z >= -self.config.exit_z:
                log.debug(
                    "Crossover entry skipped (long spread): z=%.4f already past -exit_z=%.4f",
                    z, -self.config.exit_z,
                )
                return
            direction = 1
        else:
            return

        # 7. Size position
        stop_distance_z = self.config.stop_loss_z - self.config.entry_z
        qty_a, qty_b = dollar_neutral_qty(
            nav=nav,
            risk_pct=self.config.risk_pct,
            stop_distance_z=stop_distance_z,
            sigma=self._is_sigma,
            price_a=price_a,
            mult_a=self.config.mult_a,
            price_b=price_b,
            mult_b=self.config.mult_b,
            beta=self._is_beta,
        )
        if qty_a < 1e-10 or qty_b < 1e-10:
            return

        if self.config.integer_qty:
            qty_a = float(round(qty_a))
            qty_b = float(round(qty_b))
            if qty_a < 1.0 or qty_b < 1.0:
                log.debug(
                    "Entry skipped — sub-1-contract size: qty_a=%.4f qty_b=%.4f",
                    qty_a, qty_b,
                )
                return

        # 7b. Optional entry caps (A11/A14); skipped entirely when disabled.
        if self.config.max_gross_leverage > 0.0 or self.config.max_volume_participation > 0.0:
            capped = self._apply_entry_caps(qty_a, qty_b, nav, price_a, price_b, date_val, z)
            if capped is None:
                return
            qty_a, qty_b = capped

        # 8. Enter
        self._enter_tranche(direction, qty_a, qty_b, date_val, z, price_a, price_b)

    def _entry_daily_volumes(self, date_val) -> tuple[float | None, float | None]:
        """Daily contract volume of (leg A, leg B) known at ``date_val``.

        Base strategy has no volume feed and returns (None, None), which leaves
        the volume cap inactive.  Subclasses override this to enable it.
        """
        return None, None

    def _apply_entry_caps(self, qty_a, qty_b, nav, price_a, price_b, date_val, z):
        """Scale an entry down to the gross-leverage / volume caps.

        Both legs are scaled by one common factor (hedge ratio kept), then
        rounded down to whole contracts when ``integer_qty``.  The excess is
        cancelled; if a leg falls below one contract the entry is cancelled
        (returns None).  Exits are never capped.
        """
        gross = abs(qty_a) * price_a * self.config.mult_a + abs(qty_b) * price_b * self.config.mult_b
        scale, binding = 1.0, []
        if self.config.max_gross_leverage > 0.0 and gross > 0.0 and nav > 0.0:
            s_lev = self.config.max_gross_leverage * nav / gross
            if s_lev < scale:
                scale, binding = s_lev, binding + ["gross_leverage"]
        vol_a = vol_b = None
        if self.config.max_volume_participation > 0.0:
            vol_a, vol_b = self._entry_daily_volumes(date_val)
            for leg, q, v in (("a", qty_a, vol_a), ("b", qty_b, vol_b)):
                if v is None or q <= 0.0:
                    continue
                s_vol = self.config.max_volume_participation * float(v) / q
                if s_vol < scale:
                    scale, binding = s_vol, binding + [f"volume_{leg}"]
        new_a, new_b = qty_a * min(scale, 1.0), qty_b * min(scale, 1.0)
        if self.config.integer_qty:
            new_a, new_b = float(math.floor(new_a + 1e-9)), float(math.floor(new_b + 1e-9))
        cancelled = (new_a < 1.0 or new_b < 1.0) if self.config.integer_qty else (new_a <= 0.0 or new_b <= 0.0)
        if not hasattr(self, "rec_entry_caps"):
            self.rec_entry_caps = []
        self.rec_entry_caps.append({
            "date": str(date_val), "z": z, "nav": nav,
            "qty_a_uncapped": qty_a, "qty_b_uncapped": qty_b,
            "gross_uncapped": gross, "lev_uncapped": gross / nav if nav else float("nan"),
            "vol_a": vol_a, "vol_b": vol_b, "scale": scale, "binding": "+".join(binding),
            "qty_a": 0.0 if cancelled else new_a, "qty_b": 0.0 if cancelled else new_b,
            "cancelled": bool(cancelled),
        })
        if cancelled:
            return None
        return new_a, new_b
