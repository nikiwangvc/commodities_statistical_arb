"""Numpy port of statsmodels.tsa.vector_ar.vecm.coint_johansen (statsmodels is not installable here)."""
import numpy as np

# Osterwald-Lenum trace critical values (90/95/99), det_order=0, as used by statsmodels
_CVT_DET0 = {2: [13.4294, 15.4943, 19.9349], 1: [2.7055, 3.8415, 6.6349]}


class _Res:
    pass


def _detrend(y, order):
    if order == -1:
        return y
    X = np.vander(np.linspace(-1, 1, len(y)), order + 1)
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    return y - X @ beta


def _resid(y, x):
    if x.size == 0:
        return y
    return y - x @ (np.linalg.pinv(x) @ y)


def coint_johansen(endog, det_order, k_ar_diff):
    endog = np.asarray(endog, float)
    neqs = endog.shape[1]
    f = 0 if det_order > -1 else det_order
    endog = _detrend(endog, det_order)
    dx = np.diff(endog, 1, axis=0)
    # lagmat(dx, k, trim='forward') then drop first k rows
    n = dx.shape[0]
    z = np.zeros((n, neqs * k_ar_diff))
    for lag in range(1, k_ar_diff + 1):
        z[lag:, (lag - 1) * neqs:lag * neqs] = dx[:-lag]
    z = z[k_ar_diff:]
    z = _detrend(z, f)
    dx = dx[k_ar_diff:]
    dx = _detrend(dx, f)
    r0t = _resid(dx, z)
    lx = endog[: endog.shape[0] - k_ar_diff][1:]
    lx = _detrend(lx, f)
    rkt = _resid(lx, z)
    T = rkt.shape[0]
    skk = rkt.T @ rkt / T
    sk0 = rkt.T @ r0t / T
    s00 = r0t.T @ r0t / T
    sig = sk0 @ np.linalg.inv(s00) @ sk0.T
    au, du = np.linalg.eig(np.linalg.inv(skk) @ sig)
    au, du = np.real(au), np.real(du)
    temp = np.linalg.inv(np.linalg.cholesky(du.T @ skk @ du))
    dt = du @ temp
    order = np.argsort(au)[::-1]
    a, d = au[order], dt[:, order]
    lr1 = np.array([-T * np.sum(np.log(1 - a[i:])) for i in range(neqs)])
    r = _Res()
    r.eig, r.evec, r.lr1 = a, d, lr1
    if det_order == 0 and neqs == 2:
        r.cvt = np.array([_CVT_DET0[2], _CVT_DET0[1]])
    else:
        r.cvt = None
    return r
