"""Per-date market facts for the two legs of a pair (audit fixes 3, 4 and 5).

The engine trades a ratio-adjusted continuous series, which preserves returns but not price
levels. Costs and volume limits must be computed on the contract actually held, so each leg
carries, for every date: the adjusted close, the actual close of the dated contract, its
volume, its tick size and its symbol.

File format (one per symbol, ``<SYMBOL>_market.csv``):
    date, close, raw_close, volume, tick_size, raw_symbol
where ``close`` is the adjusted price given to the engine and ``raw_close`` the price of the
dated contract. ``close / raw_close`` converts engine quantities into actual contracts.
"""
from __future__ import annotations

import math
import os
from typing import Optional

import numpy as np
import pandas as pd


class LegMarket:
    def __init__(self, csv_path: str, point_value: float) -> None:
        df = pd.read_csv(csv_path)
        df["date"] = pd.to_datetime(df["date"]).dt.date
        df = df.drop_duplicates("date").set_index("date").sort_index()
        for col in ("close", "raw_close", "volume", "tick_size"):
            if col not in df.columns:
                raise ValueError(f"{csv_path}: column '{col}' is required")
        if "raw_symbol" not in df.columns:
            df["raw_symbol"] = ""
        # A missing symbol means "contract unknown": never a roll.
        df["raw_symbol"] = df["raw_symbol"].fillna("").astype(str)
        self.df = df
        self.point_value = float(point_value)   # dollars for one unit of the quoted price
        self._pos = {d: i for i, d in enumerate(df.index)}
        self._log_ret = np.log(df["close"].astype(float)).diff().to_numpy()
        self._volume = df["volume"].astype(float).to_numpy()

    def has(self, d) -> bool:
        return d in self._pos

    def factor(self, d) -> float:
        """Adjusted price / actual price on date d (1.0 when unknown)."""
        if d not in self._pos:
            return 1.0
        row = self.df.iloc[self._pos[d]]
        raw = float(row["raw_close"])
        return float(row["close"]) / raw if raw > 0.0 else 1.0

    def actual_contracts(self, engine_qty: float, d) -> float:
        """Contracts of the dated contract that carry the same notional as engine_qty."""
        return float(engine_qty) * self.factor(d)

    def raw_close(self, d) -> Optional[float]:
        return float(self.df.iloc[self._pos[d]]["raw_close"]) if d in self._pos else None

    def tick(self, d) -> float:
        return float(self.df.iloc[self._pos[d]]["tick_size"]) if d in self._pos else 0.0

    def adv(self, d, window: int = 20, min_obs: int = 5) -> Optional[float]:
        """Average daily volume of the contract series over the window ending on d (inclusive)."""
        if d not in self._pos:
            return None
        i = self._pos[d]
        v = self._volume[max(0, i - window + 1): i + 1]
        v = v[np.isfinite(v)]
        return float(v.mean()) if len(v) >= min_obs else None

    def sigma(self, d, window: int = 20, min_obs: int = 10) -> Optional[float]:
        """Daily volatility (standard deviation of log returns) over the window ending on d."""
        if d not in self._pos:
            return None
        i = self._pos[d]
        r = self._log_ret[max(1, i - window + 1): i + 1]
        r = r[np.isfinite(r)]
        return float(r.std(ddof=1)) if len(r) >= min_obs else None

    def rolled(self, d) -> bool:
        """True when the contract held on d differs from the one held on the previous date."""
        if d not in self._pos or self._pos[d] == 0:
            return False
        i = self._pos[d]
        now, before = self.df.iloc[i]["raw_symbol"], self.df.iloc[i - 1]["raw_symbol"]
        return bool(now) and bool(before) and now != before


class PairMarket:
    """Market facts for both legs, keyed by NautilusTrader instrument id (for example 'ZO.SIM')."""

    def __init__(self, legs: dict[str, LegMarket]) -> None:
        self.legs = legs
        self.current_date = None      # set by the strategy on every processed date

    def spread_sigma(self, d, window: int = 20, min_obs: int = 10) -> Optional[float]:
        """Daily volatility of (return of leg A - return of leg B) over the window ending on d.

        For a calendar spread the two legs are executed as one spread order, so the price risk
        that drives market impact is the volatility of the spread, not of each outright leg.
        """
        a, b = list(self.legs.values())[:2]
        ra = pd.Series(a._log_ret, index=a.df.index)
        rb = pd.Series(b._log_ret, index=b.df.index)
        diff = (ra - rb).dropna()
        diff = diff[diff.index <= d].tail(window)
        return float(diff.std(ddof=1)) if len(diff) >= min_obs else None

    @classmethod
    def from_dir(cls, market_dir: str, symbols: list[str], point_values: list[float], venue: str) -> Optional["PairMarket"]:
        legs = {}
        for sym, pv in zip(symbols, point_values):
            path = os.path.join(market_dir, f"{sym}_market.csv")
            if not os.path.isfile(path):
                return None
            legs[f"{sym}.{venue}"] = LegMarket(path, pv)
        return cls(legs)
