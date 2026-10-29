"""
Statistical tests used in Phase-1 universe selection.

  run_adf()          – Augmented Dickey–Fuller stationarity test
  is_i1()            – Check that a series is I(1)
  run_johansen_test() – Johansen trace cointegration test
"""

import numpy as np
import pandas as pd
from statsmodels.tsa.stattools import adfuller
from statsmodels.tsa.vector_ar.vecm import coint_johansen


# ---------------------------------------------------------------------------
# ADF stationarity test
# ---------------------------------------------------------------------------

def run_adf(series: pd.Series) -> dict:
    """
    Augmented Dickey–Fuller test for a unit root.

    Returns
    -------
    dict with keys:
        adf_stat      : float  – test statistic (more negative → more stationary)
        p_value       : float  – MacKinnon approximate p-value
        is_stationary : bool   – True when p_value < 0.05
    """
    arr = np.asarray(series, dtype=float).ravel()
    clean = arr[np.isfinite(arr)]
    if len(clean) < 20 or np.std(clean) == 0.0:
        return {"adf_stat": float("nan"), "p_value": float("nan"), "is_stationary": False}

    try:
        stat, pval, *_ = adfuller(clean, autolag="AIC")
    except ValueError:
        return {"adf_stat": float("nan"), "p_value": float("nan"), "is_stationary": False}
    return {
        "adf_stat": round(float(stat), 4),
        "p_value": round(float(pval), 4),
        "is_stationary": pval < 0.05,
    }


def is_i1(series: pd.Series) -> bool:
    """
    Return True if *series* is integrated of order 1 [I(1)]:
      • price levels are NOT stationary   (ADF p ≥ 0.05)
      • first differences ARE stationary  (ADF p < 0.05)
    """
    level_result = run_adf(series)
    diff_result = run_adf(series.diff().dropna())
    return (not level_result["is_stationary"]) and diff_result["is_stationary"]


# ---------------------------------------------------------------------------
# Johansen cointegration trace test
# ---------------------------------------------------------------------------

def _approx_pvalue(trace_stat: float, cv_90: float, cv_95: float, cv_99: float) -> float:
    """
    Approximate p-value for the Johansen trace statistic by linearly
    interpolating (and extrapolating) between the 90/95/99 % critical values.

    This is a rough approximation since the exact distribution is non-standard;
    values are reliable only for ordering / comparison purposes.
    """
    if trace_stat >= cv_99:
        if cv_99 > cv_95:
            slope = (0.05 - 0.01) / (cv_99 - cv_95)
            p = 0.01 - slope * (trace_stat - cv_99)
        else:
            p = 0.005
        return round(max(p, 0.0001), 4)
    if trace_stat >= cv_95:
        p = 0.05 - (trace_stat - cv_95) / (cv_99 - cv_95) * 0.04
        return round(p, 4)
    if trace_stat >= cv_90:
        p = 0.10 - (trace_stat - cv_90) / (cv_95 - cv_90) * 0.05
        return round(p, 4)
    # Below 90 % CV – extrapolate upward, cap at 0.99
    gap = cv_90 - cv_95   # negative when cv_90 < cv_95, but cv_90 < cv_95 always
    if gap != 0:
        p = 0.10 + (cv_90 - trace_stat) / abs(cv_95 - cv_90) * 0.05
    else:
        p = 0.50
    return round(min(p, 0.99), 4)


def _compute_alpha_and_half_life(log_df: pd.DataFrame, coint_vector: list) -> dict:
    """
    Estimate the mean-reversion coefficient (alpha) and half-life of the spread.

    Fits the OLS regression:
        Δspread_t = alpha * spread_{t-1} + intercept + ε_t
    where spread_t = log_df @ coint_vector.

    Half-life = -ln(2) / alpha  (defined only when alpha < 0).

    Returns
    -------
    dict with keys:
        alpha      : float  – mean-reversion speed (< 0 implies mean-reverting)
        half_life  : float | None  – days to half-reversion; None when alpha ≥ 0
    """
    vec = np.array([v.real for v in coint_vector], dtype=float)
    spread = pd.Series(log_df.values @ vec, index=log_df.index)
    delta = spread.diff().dropna()
    lag = spread.shift(1).dropna()
    common = delta.index.intersection(lag.index)
    y = delta.loc[common].values
    X = np.column_stack([lag.loc[common].values, np.ones(len(common))])
    try:
        coeffs, *_ = np.linalg.lstsq(X, y, rcond=None)
        alpha = float(coeffs[0])
    except Exception:
        return {"alpha": float("nan"), "half_life": None}
    hl = round(-np.log(2) / alpha, 2) if alpha < 0 else None
    return {"alpha": round(alpha, 6), "half_life": hl}


def run_johansen_test(
    price_df: pd.DataFrame,
    det_order: int = 0,
    k_ar_diff: int = 1,
    log_prices: bool = True,
    cv_level: int = 99,
) -> dict:
    """
    Johansen trace + maximum-eigenvalue cointegration test.

    Tests the null hypothesis H0: rank = 0 (no cointegrating relationship)
    against H1: rank ≥ 1.

    Parameters
    ----------
    price_df   : pd.DataFrame
        Each column is a price series aligned on the same date index.
        Must have ≥ 50 non-NaN rows after dropping NaNs.
    det_order  : int
        Deterministic term for the VECM:
          -1 = no deterministic terms
           0 = constant in the cointegrating equation (default)
           1 = linear trend in the cointegrating equation
    k_ar_diff  : int
        Number of lagged difference terms in the VAR (default 1).
    log_prices : bool
        When True (default), apply log transformation before testing.
        Set to False when the caller has already log-transformed the data.

    cv_level   : int
        Significance level for ``is_cointegrated``: 90, 95, or 99 (default 99).

    Returns
    -------
    dict with keys:
        trace_stat              : float  – Johansen trace statistic for H0: r = 0
        cv_90 / cv_95 / cv_99   : float  – trace critical values
        p_value                 : float  – approximate p-value
        is_cointegrated         : bool   – trace_stat > cv at the chosen cv_level
        max_eigen_stat          : float  – maximum eigenvalue statistic
        max_eigen_cv_99         : float  – max-eigenvalue 99 % critical value
        max_eigen_cointegrated  : bool   – max_eigen_stat > max_eigen_cv_99
        coint_vector            : list   – first cointegrating eigenvector (β)
        alpha                   : float | None  – mean-reversion speed of spread
        half_life               : float | None  – half-life in days
    Returns an empty dict on failure or insufficient data.
    """
    df = price_df.dropna()
    if len(df) < 50:
        return {}

    if log_prices:
        if (df <= 0).any().any():
            return {"error": "Non-positive prices encountered; cannot apply log transformation"}
        df = np.log(df)

    try:
        res = coint_johansen(df, det_order=det_order, k_ar_diff=k_ar_diff)
    except Exception as exc:
        return {"error": str(exc)}

    # Trace statistic for H0: r = 0  (row 0)
    trace_stat = float(res.lr1[0])
    cv_90 = float(res.cvt[0, 0])
    cv_95 = float(res.cvt[0, 1])
    cv_99 = float(res.cvt[0, 2])
    _cv_map = {90: cv_90, 95: cv_95, 99: cv_99}
    _cv_threshold = _cv_map.get(cv_level, cv_99)
    is_cointegrated = trace_stat > _cv_threshold

    # Maximum eigenvalue statistic for H0: r = 0  (row 0)
    max_eigen_stat = float(res.lr2[0])
    max_eigen_cv_99 = float(res.cvm[0, 2])

    # First cointegrating eigenvector (β)
    evec = res.evec[:, 0].tolist()

    result = {
        "trace_stat": round(trace_stat, 4),
        "cv_90": round(cv_90, 4),
        "cv_95": round(cv_95, 4),
        "cv_99": round(cv_99, 4),
        "p_value": _approx_pvalue(trace_stat, cv_90, cv_95, cv_99),
        "is_cointegrated": is_cointegrated,
        "max_eigen_stat": round(max_eigen_stat, 4),
        "max_eigen_cv_99": round(max_eigen_cv_99, 4),
        "max_eigen_cointegrated": max_eigen_stat > max_eigen_cv_99,
        "coint_vector": [round(v.real, 6) for v in evec],
        "alpha": None,
        "half_life": None,
    }

    if is_cointegrated:
        ahl = _compute_alpha_and_half_life(df, evec)
        result["alpha"] = ahl["alpha"]
        result["half_life"] = ahl["half_life"]

    return result
