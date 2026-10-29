"""Performance metrics for an equity curve."""
from __future__ import annotations

import numpy as np
import pandas as pd


def compute_metrics(
    equity: pd.Series,
    risk_free: float = 0.0,
    trading_days: int = 252,
) -> dict:
    """Return a flat dict of performance statistics.

    Parameters
    ----------
    equity:
        Daily portfolio values indexed by date.
    risk_free:
        Annual risk-free rate used for Sharpe (default 0).
    trading_days:
        Number of trading days per year (252 for futures).

    Returns
    -------
    dict with keys:
        start, end, n_days, total_return, cagr, ann_vol,
        sharpe, sortino, max_drawdown, calmar
    """
    equity = equity.dropna()
    if len(equity) < 2:
        return {}

    rets = equity.pct_change().dropna()

    total_return = float(equity.iloc[-1] / equity.iloc[0] - 1)
    n_years = len(rets) / trading_days
    # Clamp base to 0 when total_return < -1 (equity wiped out) to avoid
    # raising a negative number to a fractional exponent, which produces complex.
    _cagr_base = max(0.0, 1 + total_return)
    cagr = float(_cagr_base ** (1 / n_years) - 1) if n_years > 0 else 0.0

    ann_vol = float(rets.std(ddof=1) * np.sqrt(trading_days))

    rf_daily = (1 + risk_free) ** (1 / trading_days) - 1
    excess = rets - rf_daily
    sharpe = float(excess.mean() / excess.std(ddof=1) * np.sqrt(trading_days)) if excess.std() > 0 else 0.0

    downside = rets[rets < rf_daily]
    sortino_denom = float(downside.std(ddof=1) * np.sqrt(trading_days))
    sortino = float((cagr - risk_free) / sortino_denom) if sortino_denom > 0 else 0.0

    roll_max = equity.expanding().max()
    dd = (equity - roll_max) / roll_max
    max_dd = float(dd.min())

    calmar = float(cagr / abs(max_dd)) if max_dd != 0 else 0.0

    return {
        "start":        str(equity.index[0].date() if hasattr(equity.index[0], "date") else equity.index[0]),
        "end":          str(equity.index[-1].date() if hasattr(equity.index[-1], "date") else equity.index[-1]),
        "n_days":       len(equity),
        "total_return": round(total_return, 6),
        "cagr":         round(cagr, 6),
        "ann_vol":      round(ann_vol, 6),
        "sharpe":       round(sharpe, 4),
        "sortino":      round(sortino, 4),
        "max_drawdown": round(max_dd, 6),
        "calmar":       round(calmar, 4),
    }


def trade_stats(trades: pd.DataFrame) -> dict:
    """Summary stats from a trade-log DataFrame.

    Parameters
    ----------
    trades:
        Must contain columns: ``pnl``, ``holding_days``.

    Returns
    -------
    dict with keys: n_trades, n_win, n_loss, win_rate, avg_win, avg_loss,
        profit_factor, avg_holding_days
    """
    if trades.empty:
        return {
            "n_trades": 0, "n_win": 0, "n_loss": 0, "win_rate": 0.0,
            "avg_win": 0.0, "avg_loss": 0.0, "profit_factor": 0.0,
            "avg_holding_days": 0.0,
        }

    pnl = trades["pnl"].dropna()
    wins = pnl[pnl > 0]
    losses = pnl[pnl <= 0]

    n = len(pnl)
    win_rate = float(len(wins) / n) if n > 0 else 0.0
    avg_win = float(wins.mean()) if len(wins) > 0 else 0.0
    avg_loss = float(losses.mean()) if len(losses) > 0 else 0.0
    gross_win = float(wins.sum()) if len(wins) > 0 else 0.0
    gross_loss = abs(float(losses.sum())) if len(losses) > 0 else 0.0
    profit_factor = float(gross_win / gross_loss) if gross_loss > 0 else 0.0

    avg_hold = float(trades["holding_days"].mean()) if "holding_days" in trades.columns else 0.0

    return {
        "n_trades":         n,
        "n_win":            int(len(wins)),
        "n_loss":           int(len(losses)),
        "win_rate":         round(win_rate, 4),
        "avg_win":          round(avg_win, 4),
        "avg_loss":         round(avg_loss, 4),
        "profit_factor":    round(profit_factor, 4),
        "avg_holding_days": round(avg_hold, 2),
    }


def monthly_returns(equity: pd.Series) -> pd.Series:
    """Resample daily equity to a monthly return series (percent).

    Returns a pd.Series with a DatetimeIndex (month-end dates) and values
    expressed as percentage returns (e.g. 2.5 means +2.5 %).
    """
    eq = equity.dropna()
    if len(eq) < 2:
        return pd.Series(dtype=float, name="monthly_return_pct")
    try:
        monthly = eq.resample("ME").last()   # pandas ≥ 2.2 month-end alias
    except ValueError:
        monthly = eq.resample("M").last()    # older pandas
    rets = monthly.pct_change().dropna() * 100.0
    rets.name = "monthly_return_pct"
    return rets


def lag_attribution(
    fills_df:  "pd.DataFrame | None",
    tag_to_lag: dict,
    mult_map:   "dict | None" = None,
) -> pd.DataFrame:
    """Estimate realized P&L per lag from the NautilusTrader fills report.

    Method
    ------
    For each strategy (identified by *tag_to_lag*) and each instrument, the
    realized P&L is approximated as::

        pnl_instrument = (Σ SELL notional − Σ BUY notional) × multiplier

    This formula is exact for strategies that are fully flat at the end of the
    backtest (as guaranteed by ``WFABacktestStrategy.on_stop``).

    Parameters
    ----------
    fills_df   : DataFrame returned by
                 ``engine.trader.generate_order_fills_report()``.
                 Expected columns: ``strategy_id``, ``instrument_id``,
                 ``order_side``, ``last_qty``, ``last_px``, ``commission``.
    tag_to_lag : ``{"001": "Lag1", "002": "Lag2", ...}`` — Strategy
                 ``order_id_tag`` → human-readable lag name.
    mult_map   : ``{"ES": 50.0, "BZ": 1000.0}`` — symbol → contract point
                 value.  Defaults to 1.0 for any symbol not in the dict.

    Returns
    -------
    pd.DataFrame with columns ``lag_name``, ``gross_pnl``, ``commission``,
    ``net_pnl``, sorted descending by ``net_pnl``.  Returns an empty
    DataFrame if the fills report is empty or the columns are missing.
    """
    if fills_df is None or fills_df.empty or not tag_to_lag:
        return pd.DataFrame(
            columns=["lag_name", "gross_pnl", "commission", "net_pnl"]
        )

    mult_map = mult_map or {}

    # Ensure required columns are present.
    required = {"strategy_id", "instrument_id", "order_side", "last_qty", "last_px"}
    if not required.issubset(fills_df.columns):
        return pd.DataFrame(
            columns=["lag_name", "gross_pnl", "commission", "net_pnl"]
        )

    str_sid = fills_df["strategy_id"].astype(str)

    records: list[dict] = []
    for tag, lag_name in tag_to_lag.items():
        # NautilusTrader strategy_id format: "WFABacktestStrategy-001"
        mask      = str_sid.str.endswith(f"-{tag}")
        lag_fills = fills_df[mask]
        if lag_fills.empty:
            continue

        gross_pnl = 0.0

        for instr_id, grp in lag_fills.groupby("instrument_id"):
            # Extract root symbol: "ES.SIM" → "ES",  "BTC/USD.SIM" → "BTC"
            root = str(instr_id).split(".")[0].split("/")[0]
            mult = float(mult_map.get(root, 1.0))

            sides = grp["order_side"].astype(str).str.upper()
            qtys  = grp["last_qty"].astype(float)
            pxs   = grp["last_px"].astype(float)

            buy_not  = float((qtys[sides == "BUY"]  * pxs[sides == "BUY"]).sum())
            sell_not = float((qtys[sides == "SELL"] * pxs[sides == "SELL"]).sum())
            gross_pnl += (sell_not - buy_not) * mult

        # Commission: column may contain Money objects (NautilusTrader) or floats.
        commission = 0.0
        if "commission" in lag_fills.columns:
            try:
                commission = float(
                    lag_fills["commission"].apply(
                        lambda x: (
                            float(x.as_decimal())
                            if hasattr(x, "as_decimal")
                            else float(x)
                        )
                    ).sum()
                )
            except Exception:
                commission = 0.0

        records.append({
            "lag_name":   lag_name,
            "gross_pnl":  round(gross_pnl, 2),
            "commission": round(abs(commission), 4),
            "net_pnl":    round(gross_pnl - abs(commission), 2),
        })

    if not records:
        return pd.DataFrame(
            columns=["lag_name", "gross_pnl", "commission", "net_pnl"]
        )

    return (
        pd.DataFrame(records)
        .sort_values("net_pnl", ascending=False)
        .reset_index(drop=True)
    )
