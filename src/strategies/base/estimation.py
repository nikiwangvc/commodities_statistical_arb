"""Estimation mixin for WFA strategies — Johansen test with OLS fallback."""
from __future__ import annotations

import logging
from typing import Optional

import numpy as np
import pandas as pd

from src.stats.johansen_calc import run_johansen_test
from src.engine.data.math_utils import log_spread, zscore_frozen

log = logging.getLogger(__name__)


class EstimationMixin:
    """Mixin providing cointegration estimation (Johansen + OLS fallback)."""
    
    # set by concrete subclass
    _prices_a: list[float]
    _prices_b: list[float]
    _is_beta: Optional[float] = None
    _is_mu: Optional[float] = None
    _is_sigma: Optional[float] = None
    _johansen_ok: bool = True
    _current_n: int = 0
    _beta_stale: bool = False
    rec_windows: list
    
    config: any  # WFAStrategyConfig
    
    def _estimate(self, n: int) -> None:
        """Run Johansen on IS window; fallback to OLS if needed."""
        pa = self._prices_a[n - self.config.in_sample: n]
        pb = self._prices_b[n - self.config.in_sample: n]

        price_df = pd.DataFrame({"A": pa, "B": pb})
        result = run_johansen_test(price_df, log_prices=True, cv_level=self.config.johansen_cv)

        _johansen_hard_fail = False
        cv = None
        if not result or "coint_vector" not in result:
            log.warning(
                "WFA estimation: Johansen failed at bar %d (%s) — falling back to OLS.",
                n, result.get("error", "no result") if result else "empty",
            )
            _johansen_hard_fail = True
        else:
            cv = result["coint_vector"]
            if len(cv) < 2 or abs(cv[0]) < 1e-12:
                log.warning(
                    "WFA estimation: degenerate coint_vector %s at bar %d — falling back to OLS.",
                    cv, n,
                )
                _johansen_hard_fail = True

        # ── OLS fallback ──────────────────────────────────────────────────
        if _johansen_hard_fail:
            log_a = np.array([np.log(a) for a in pa if a > 0.0])
            log_b = np.array([np.log(b) for b in pb if b > 0.0])
            if len(log_a) < 10 or len(log_a) != len(log_b):
                log.warning("WFA estimation: OLS fallback skipped — insufficient data at bar %d.", n)
                return
            cov_matrix = np.cov(log_a, log_b)
            beta = float(cov_matrix[0, 1] / cov_matrix[1, 1])
            if beta <= 0.0:
                beta = abs(beta)
            spreads = [
                log_spread(a, b, beta)
                for a, b in zip(pa, pb)
                if a > 0.0 and b > 0.0
            ]
            if len(spreads) < 10:
                return
            self._johansen_ok = False
            self._is_beta = beta
            self._is_mu = float(np.mean(spreads))
            self._is_sigma = float(np.std(spreads, ddof=1))
            log.info(
                "WFA OLS fallback at bar %d: β=%.4f  μ=%.4f  σ=%.6f  (johansen_ok=False)",
                n, self._is_beta, self._is_mu, self._is_sigma,
            )
            self._on_estimate_updated()
            return

        # ── Johansen succeeded ────────────────────────────────────────────
        self._johansen_ok = True
        beta = -cv[1] / cv[0]
        beta_rejected = False
        fixed_beta = float(getattr(self.config, "fixed_beta", 0.0) or 0.0)
        if fixed_beta > 0.0:
            # Calendar spread: one contract against one (audit fix 7).
            beta = fixed_beta
        elif getattr(self.config, "beta_policy", "abs") == "strict":
            # Audit fix 7: a negative estimate is not a hedge; do not flip its sign.
            lo = float(getattr(self.config, "beta_min", 0.0))
            hi = float(getattr(self.config, "beta_max", float("inf")))
            if beta <= 0.0 or beta < lo or beta > hi:
                beta_rejected = True
                log.info("Hedge ratio rejected at bar %d: beta=%.4f outside (0, [%.2f, %.2f]]", n, beta, lo, hi)
            beta = abs(beta)
        elif beta <= 0.0:
            beta = abs(beta)

        spreads = [
            log_spread(a, b, beta)
            for a, b in zip(pa, pb)
            if a > 0.0 and b > 0.0
        ]
        if len(spreads) < 10:
            return

        self._is_beta = beta
        self._is_mu = float(np.mean(spreads))
        self._is_sigma = float(np.std(spreads, ddof=1))

        log.info(
            "WFA re-estimate at bar %d: β=%.4f  μ=%.4f  σ=%.6f",
            n, beta, self._is_mu, self._is_sigma,
        )
        if beta_rejected:
            # Parameters stay available for the record, but no entry is allowed in this window.
            self._johansen_ok = False
            self._on_estimate_updated()
            return

        if self.config.johansen_filter and not result.get("is_cointegrated", False):
            self._johansen_ok = False
            log.info(
                "Johansen filter: window SKIPPED at bar %d — trace=%.4f  cv_%d=%.4f",
                n,
                result.get("trace_stat", float("nan")),
                self.config.johansen_cv,
                result.get(f"cv_{self.config.johansen_cv}", float("nan")),
            )
            self._on_estimate_updated()
            return

        self._on_estimate_updated()

    def _on_estimate_updated(self) -> None:
        """Hook called after estimation updates. Override in subclass to persist."""
        pass

    @property
    def beta(self) -> Optional[float]:
        return self._is_beta
    
    @property
    def mu(self) -> Optional[float]:
        return self._is_mu
    
    @property
    def sigma(self) -> Optional[float]:
        return self._is_sigma
    
    @property
    def johansen_ok(self) -> bool:
        return self._johansen_ok
