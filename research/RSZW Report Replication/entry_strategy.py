"""Entry-only revision; original spread-level stop and all other gates retained.

The execution method below is copied from src/strategies/base/signals.py with
only block 6 replaced. Currency sizing follows the preserved RSZW adapter.
"""
import datetime as _dt
import logging
from pathlib import Path
from unittest.mock import patch
import pandas as pd
from src.engine.data.math_utils import dollar_neutral_qty, log_spread, zscore_frozen
from .strategy import RSZWStrategy
from .report_rules import reverting_entry_direction

log = logging.getLogger(__name__)


class EntryOnlyStrategy(RSZWStrategy):
    def __init__(self, config, fx):
        super().__init__(config, fx)
        self.entry_rule_audit = []

    def _execute_signal(self, z, price_a, price_b, nav, date_val):
        rate = self.rate()
        original_sizer = dollar_neutral_qty
        def converted(**kwargs):
            kwargs['mult_a'] *= rate
            result = original_sizer(**kwargs)
            self.risk_audit.append(dict(date=str(date_val), nav_usd=nav, cadusd=rate,
                beta=self._is_beta, sigma=self._is_sigma, price_rs_cad=price_a,
                price_zw_cents=price_b, qty_rs_unrounded=result[0], qty_zw_unrounded=result[1],
                qty_rs=round(result[0]), qty_zw=round(result[1])))
            return result
        with patch(__name__ + '.dollar_neutral_qty', converted):
            return self._execute_entry_revision(z, price_a, price_b, nav, date_val)

    def export_timing_audit(self, output_dir):
        super().export_timing_audit(output_dir)
        pd.DataFrame(self.entry_rule_audit, columns=['date','previous_z_same_fit','current_z',
            'direction','entry_z']).to_csv(Path(output_dir)/'entry_rule_audit.csv',index=False)

    def _execute_entry_revision(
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

        # 6. Entry-only revision: still outside 2 and moving toward zero.
        # Recompute the preceding z under the current fit to avoid interpreting
        # a model update as a price reversal. No other gate is changed.
        if len(self._prices_a) < 2:
            return
        prior_spread = log_spread(self._prices_a[-2], self._prices_b[-2], self._is_beta)
        previous_z = zscore_frozen(prior_spread, self._is_mu, self._is_sigma)
        direction = reverting_entry_direction(previous_z, z, self.config.entry_z)
        if direction == 0:
            return
        self.entry_rule_audit.append(dict(date=str(date_val), previous_z_same_fit=previous_z,
            current_z=z, direction=direction, entry_z=self.config.entry_z))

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

        # 8. Enter
        self._enter_tranche(direction, qty_a, qty_b, date_val, z, price_a, price_b)
