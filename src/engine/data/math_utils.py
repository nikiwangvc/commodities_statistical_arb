"""Shared mathematical utilities for the NautilusTrader WFA backtester.

All functions are pure (no side-effects) so they can be reused by the
strategy, engine, and any future modules.
"""
from __future__ import annotations

import numpy as np
from typing import Tuple


def log_spread(price_a: float, price_b: float, beta: float) -> float:
    """Log-price spread: ln(P_A) - beta * ln(P_B).

    Parameters
    ----------
    price_a, price_b : float  Positive asset prices.
    beta             : float  Positive hedge ratio from Johansen.

    Returns
    -------
    float  The log-spread value.
    """
    return float(np.log(max(price_a, 1e-12)) - beta * np.log(max(price_b, 1e-12)))


def zscore_frozen(spread: float, mu: float, sigma: float) -> float:
    """Z-score using IS-frozen parameters.

    Z_t = (ε_t - μ_IS) / σ_IS

    Returns 0.0 when sigma is near-zero to avoid division by zero.
    """
    if sigma < 1e-10:
        return 0.0
    return (spread - mu) / sigma


def dollar_neutral_qty(
    nav: float,
    risk_pct: float,
    stop_distance_z: float,
    sigma: float,
    price_a: float,
    mult_a: float,
    price_b: float,
    mult_b: float,
    beta: float,
    max_gross_leverage: float = 0.0,
) -> Tuple[float, float]:
    """Compute dollar-neutral contract quantities for one spread tranche.

    The position is sized so that a move from the tranche entry z-score to
    the stop-loss z-score causes exactly ``risk_pct`` loss of NAV.

    Formula
    -------
    stop_distance_price = stop_distance_z * sigma          # fractional loss at stop
    notional_a          = (NAV * risk_pct) / stop_distance_price
    qty_a               = notional_a / (P_A * Mult_A)
    qty_b               = notional_a * |β| / (P_B * Mult_B)

    Parameters
    ----------
    nav              : float  Current account NAV (equity).
    risk_pct         : float  Fraction of NAV to risk per tranche (e.g. 0.03).
    stop_distance_z  : float  Z-score distance from this tranche's entry to stop-loss.
    sigma            : float  IS-frozen spread standard deviation (log-price units).
    price_a          : float  Current price of asset A.
    mult_a           : float  Point value / contract multiplier for A.
    price_b          : float  Current price of asset B.
    mult_b           : float  Point value / contract multiplier for B.
    beta             : float  Positive hedge ratio from Johansen.

    Returns
    -------
    (qty_a, qty_b) : both positive floats; direction is set by the caller.
    """
    # Safety checks
    if sigma is None or sigma <= 1e-10:
        return 0.0, 0.0
    
    if price_a <= 1e-10 or price_b <= 1e-10:
        return 0.0, 0.0
        
    if mult_a <= 1e-10 or mult_b <= 1e-10:
        return 0.0, 0.0
        
    stop_distance_price = stop_distance_z * sigma
    if stop_distance_price < 1e-10:
        return 0.0, 0.0
        
    notional_a = nav * risk_pct / stop_distance_price
    
    # Cap notional to prevent overflow
    max_notional = 100_000_000  # 100 million USD
    if notional_a > max_notional:
        notional_a = max_notional

    # Audit fix 6: cap gross exposure (notional A + |beta| * notional A) at a multiple of NAV.
    if max_gross_leverage and max_gross_leverage > 0.0:
        gross_cap = max_gross_leverage * nav / (1.0 + abs(beta))
        if notional_a > gross_cap:
            notional_a = gross_cap
    
    denom_a = price_a * mult_a
    denom_b = price_b * mult_b
    
    if denom_a < 1e-10 or denom_b < 1e-10:
        return 0.0, 0.0
        
    qty_a = notional_a / denom_a
    qty_b = notional_a * abs(beta) / denom_b
    
    return qty_a, qty_b


def extract_beta(coint_vector: list[float]) -> float:
    """Derive the positive hedge ratio from a raw Johansen eigenvector [β₀, β₁].

    The cointegrating relation is β₀·ln(P_A) + β₁·ln(P_B) = 0, so the hedge
    ratio for the log-spread ln(P_A) - β·ln(P_B) is β = -β₁/β₀.

    Returns the absolute value to keep β positive.
    """
    if len(coint_vector) < 2 or abs(coint_vector[0]) < 1e-12:
        return 1.0
    return abs(coint_vector[1] / coint_vector[0])
