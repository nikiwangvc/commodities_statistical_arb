"""Trade extraction from WFA strategy signals."""
from __future__ import annotations

import pandas as pd
from typing import Any


def extract_trades(signals: list[dict], equity_s: pd.Series) -> pd.DataFrame:
    """Pair entry / exit signals into trade records with PnL and holding days."""
    trades: list[dict] = []
    open_date    = None
    open_equity  = None

    for s in signals:
        action = s["action"]
        date   = pd.Timestamp(s["date"])

        if action in ("long_spread", "short_spread") and s.get("tranche", 1) == 1:
            # First tranche = start of a new trade
            open_date   = date
            open_equity = float(equity_s.asof(date)) if not equity_s.empty else None

        elif action in ("exit", "stop_loss", "max_holding_period", "end_of_backtest") and open_date is not None:
            close_eq = float(equity_s.asof(date)) if not equity_s.empty else None
            if open_equity and close_eq and open_equity > 0:
                pnl      = close_eq - open_equity
                holding  = max(1, (date - open_date).days)
                trades.append({
                    "entry_date":   str(open_date.date()),
                    "exit_date":    str(date.date()),
                    "action":       action,
                    "pnl":          round(pnl, 4),
                    "pnl_pct":      round(pnl / open_equity, 6),
                    "holding_days": holding,
                })
            open_date   = None
            open_equity = None

    if trades:
        return pd.DataFrame(trades)
    return pd.DataFrame(columns=["pnl", "holding_days"])