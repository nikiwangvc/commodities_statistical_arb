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


def extract_trades_from_fills(fills: pd.DataFrame, multipliers: dict[str, float]) -> pd.DataFrame:
    """Per-trade P&L from fills (audit A03), independent of account equity.

    Opt-in alternative to :func:`extract_trades`, which measures a trade as the
    change in *whole-account* equity between its entry and exit signals.

    ``fills`` needs columns ``ts_event, instrument_id, side (BUY/SELL),
    last_qty, last_px, commission`` (one row per fill, any order).
    A trade starts at the first fill taken while all instruments are flat and
    ends at the fill after which every instrument is flat again.
    ``gross_pnl = sum(-signed_qty * px * multiplier)``; ``net_pnl = gross_pnl -
    commissions`` (commissions include any fee-model slippage).
    Trades still open at the end are not returned.
    """
    cols = ["entry_ts", "exit_ts", "gross_pnl", "commissions", "net_pnl", "fills", "instruments"]
    if fills is None or len(fills) == 0:
        return pd.DataFrame(columns=cols)
    df = fills.sort_values("ts_event", kind="stable")
    net: dict[str, float] = {}
    trades: list[dict] = []
    cur: dict[str, Any] | None = None
    for r in df.itertuples(index=False):
        iid = str(r.instrument_id)
        sq = float(r.last_qty) if r.side == "BUY" else -float(r.last_qty)
        if cur is None:
            cur = {"entry_ts": r.ts_event, "gross": 0.0, "comm": 0.0, "n": 0, "iids": []}
        cur["gross"] += -sq * float(r.last_px) * float(multipliers[iid])
        cur["comm"] += float(r.commission)
        cur["n"] += 1
        if iid not in cur["iids"]:
            cur["iids"].append(iid)
        net[iid] = net.get(iid, 0.0) + sq
        if all(abs(v) < 1e-9 for v in net.values()):
            trades.append({
                "entry_ts": cur["entry_ts"], "exit_ts": r.ts_event,
                "gross_pnl": cur["gross"], "commissions": cur["comm"],
                "net_pnl": cur["gross"] - cur["comm"],
                "fills": cur["n"], "instruments": "/".join(cur["iids"]),
            })
            cur = None
    return pd.DataFrame(trades, columns=cols)
