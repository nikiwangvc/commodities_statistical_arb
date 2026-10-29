"""Stop-loss mixin for WFA strategies."""
from __future__ import annotations

import logging
from src.engine.data.math_utils import log_spread, zscore_frozen

log = logging.getLogger(__name__)


class StopLossMixin:
    """Mixin handling z-score based stop-loss checks."""

    # Expected attributes (provided by other mixins)
    _tranches: list[dict]
    _is_beta: float | None
    _is_mu: float | None
    _is_sigma: float | None
    rec_dates: list
    _cooling_off: bool
    _cooldown_z_sign: int

    config: any  # WFAStrategyConfig

    # _exit_all is provided by PositionManagementMixin (concrete)
    
    def _check_stop_loss_z(
        self,
        price_a: float,
        price_b: float,
        date_val,
        z: float | None = None,
    ) -> bool:
        if not self._tranches or not self.config.stop_loss_z:
            return False
        if self._is_beta is None or self._is_mu is None or self._is_sigma is None:
            return False

        if z is None:
            spread = log_spread(price_a, price_b, self._is_beta)
            z = zscore_frozen(spread, self._is_mu, self._is_sigma)

        if abs(z) > self.config.stop_loss_z:
            actual_date = date_val or (self.rec_dates[-1] if self.rec_dates else None)
            self._exit_all(price_a, price_b, actual_date, z, "stop_loss")
            self._cooling_off = True
            self._cooldown_z_sign = 1 if z > 0.0 else -1
            return True
        return False
