"""
Rolling half-life calculation for mean-reversion speed detection.
"""

import numpy as np
import pandas as pd
from typing import Optional, Tuple, Dict, Any
from src.stats.johansen_calc import _compute_alpha_and_half_life


def calculate_rolling_halflife(
    prices_a: pd.Series,
    prices_b: pd.Series,
    beta: float,
    window_days: int,
    min_samples: int = 10,
) -> Optional[float]:
    """
    Calculate half-life of spread using rolling window of recent data.

    Parameters
    ----------
    prices_a : pd.Series
        Price series for asset A (aligned index with prices_b).
    prices_b : pd.Series
        Price series for asset B (aligned index with prices_b).
    beta : float
        Cointegration vector β (from in-sample estimation).
    window_days : int
        Number of most recent days to use for half-life calculation.
    min_samples : int, default=10
        Minimum number of samples required for calculation.

    Returns
    -------
    half_life : float or None
        Half-life in days, or None if:
          - insufficient data (len(prices) < window_days)
          - alpha ≥ 0 (not mean-reverting)
          - calculation fails

    Notes
    -----
    Uses the existing `_compute_alpha_and_half_life()` from johansen_calc.py
    which fits: Δspread_t = α * spread_{t-1} + ε_t
    Half-life = -ln(2) / α (only when α < 0).

    The spread is computed as: spread = log(prices_a) - beta * log(prices_b)
    using the IS-frozen β from the in-sample window.
    """
    if len(prices_a) < window_days or len(prices_b) < window_days:
        return None

    # Take most recent window_days observations
    recent_a = prices_a.iloc[-window_days:]
    recent_b = prices_b.iloc[-window_days:]

    # Ensure indices match
    common_idx = recent_a.index.intersection(recent_b.index)
    if len(common_idx) < min_samples:
        return None

    recent_a = recent_a.loc[common_idx]
    recent_b = recent_b.loc[common_idx]

    # Create log price DataFrame in format expected by _compute_alpha_and_half_life
    log_df = pd.DataFrame({
        'asset_a': np.log(recent_a),
        'asset_b': np.log(recent_b),
    })

    # Cointegration vector: [1, -beta] for spread = log(A) - beta * log(B)
    coint_vector = [1.0, -beta]

    try:
        result = _compute_alpha_and_half_life(log_df, coint_vector)
        return result.get('half_life')
    except Exception:
        return None


def estimate_halflife_from_prices(
    prices_a: pd.Series,
    prices_b: pd.Series,
    beta: float,
    window_days: int = 20,
) -> Tuple[Optional[float], Optional[float]]:
    """
    Wrapper that returns both alpha and half-life.

    Parameters
    ----------
    prices_a, prices_b : pd.Series
        Price series (aligned indices).
    beta : float
        Cointegration β.
    window_days : int, default=20
        Rolling window length.

    Returns
    -------
    (alpha, half_life) : tuple
        α (mean-reversion speed) and half-life in days.
        Returns (None, None) on failure/insufficient data.
    """
    if len(prices_a) < window_days or len(prices_b) < window_days:
        return None, None

    recent_a = prices_a.iloc[-window_days:]
    recent_b = prices_b.iloc[-window_days:]

    common_idx = recent_a.index.intersection(recent_b.index)
    if len(common_idx) < 10:
        return None, None

    recent_a = recent_a.loc[common_idx]
    recent_b = recent_b.loc[common_idx]

    log_df = pd.DataFrame({
        'asset_a': np.log(recent_a),
        'asset_b': np.log(recent_b),
    })

    coint_vector = [1.0, -beta]

    try:
        result = _compute_alpha_and_half_life(log_df, coint_vector)
        return result.get('alpha'), result.get('half_life')
    except Exception:
        return None, None


def calculate_rolling_halflife_with_alpha(
    prices_a: pd.Series,
    prices_b: pd.Series,
    beta: float,
    window_days: int,
    min_samples: int = 10,
) -> Dict[str, Any]:
    """
    Extended version that returns alpha along with half-life.
    
    Returns
    -------
    dict with keys:
        half_life : float or None
        alpha : float or None
        has_sufficient_data : bool
        is_mean_reverting : bool (alpha < 0)
    """
    if len(prices_a) < window_days or len(prices_b) < window_days:
        return {
            'half_life': None,
            'alpha': None,
            'has_sufficient_data': False,
            'is_mean_reverting': False,
        }

    recent_a = prices_a.iloc[-window_days:]
    recent_b = prices_b.iloc[-window_days:]

    common_idx = recent_a.index.intersection(recent_b.index)
    if len(common_idx) < min_samples:
        return {
            'half_life': None,
            'alpha': None,
            'has_sufficient_data': False,
            'is_mean_reverting': False,
        }

    recent_a = recent_a.loc[common_idx]
    recent_b = recent_b.loc[common_idx]

    log_df = pd.DataFrame({
        'asset_a': np.log(recent_a),
        'asset_b': np.log(recent_b),
    })

    coint_vector = [1.0, -beta]

    try:
        result = _compute_alpha_and_half_life(log_df, coint_vector)
        alpha = result.get('alpha')
        half_life = result.get('half_life')
        is_mean_reverting = alpha is not None and alpha < 0
        
        return {
            'half_life': half_life,
            'alpha': alpha,
            'has_sufficient_data': True,
            'is_mean_reverting': is_mean_reverting,
        }
    except Exception:
        return {
            'half_life': None,
            'alpha': None,
            'has_sufficient_data': True,  # Had data but calculation failed
            'is_mean_reverting': False,
        }