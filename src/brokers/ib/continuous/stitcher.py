"""
Panama Back-Adjustment Stitching Engine.

Builds a continuous front-month series (CL1!) and a continuous back-month
series (CL2!) from individual contract OHLCV data.

Algorithm
---------
1.  Build a roll schedule: for every sequential triple (front, back, next-back)
    in the contract chain, define a roll date N days before the front's expiry.

2.  Add the "current" segment (after the most recent roll) with zero adjustment.

3.  Walk backwards through the roll schedule:
    * Compute the price gap at the roll date for both series.
    * Accumulate the gap into a running back-adjustment.
    * Apply the cumulative adjustment to the historical segment for that period.

4.  Concatenate all segments, deduplicate by date, and sort chronologically.

The result is a mathematically smooth series with no price "cliffs" at roll
points, suitable for Z-score and cointegration analysis.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Dict, Optional

import pandas as pd

logger = logging.getLogger(__name__)

_PRICE_COLS = ["open", "high", "low", "close"]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _latest_close(df: pd.DataFrame, as_of: datetime) -> Optional[float]:
    """
    Return the most recent closing price on or before *as_of*.
    Returns None when the DataFrame is empty or has no data in range.
    """
    if df.empty:
        return None
    subset = df.loc[df["date"] <= as_of]
    if subset.empty:
        return None
    return float(subset.iloc[-1]["close"])


def _build_roll_schedule(
    chain: pd.DataFrame,
    years: int,
    roll_days: int,
) -> list[tuple]:
    """
    Return a list of (roll_date, front, back, next_back) tuples in
    chronological order, covering the past *years* years.

    Parameters
    ----------
    chain     : DataFrame with columns [expiry, contract], sorted ascending.
    years     : How far back to build roll events.
    roll_days : Calendar days before front contract expiry to trigger the roll.

    A roll is included only when its roll_date falls in:
        [now - years*365 - 10 days,  now]
    The 10-day pad prevents edge-case misses around the start boundary.
    """
    now = datetime.now()
    cutoff = now - timedelta(days=365 * years + 10)

    rolls: list[tuple] = []
    for i in range(len(chain) - 2):
        f_row = chain.iloc[i]
        b_row = chain.iloc[i + 1]
        n_row = chain.iloc[i + 2]

        roll_date = f_row["expiry"] - timedelta(days=roll_days)
        if cutoff <= roll_date <= now:
            rolls.append(
                (roll_date, f_row["contract"], b_row["contract"], n_row["contract"])
            )

    logger.info("Built %d roll events over the past %d years.", len(rolls), years)
    return rolls


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def stitch_continuous(
    vault: Dict[str, pd.DataFrame],
    chain: pd.DataFrame,
    years: int = 3,
    roll_days: int = 5,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Build Panama back-adjusted CL1! and CL2! series.

    Parameters
    ----------
    vault     : ``{lastTradeDateOrContractMonth: OHLCV_DataFrame}`` map.
    chain     : Sorted contract chain from ``get_contract_chain``.
    years     : Years of history to stitch.
    roll_days : Calendar days before front expiry to roll.

    Returns
    -------
    (front_df, back_df)
        Both DataFrames have columns [date, open, high, low, close] with
        timezone-naive dates, sorted ascending.

    Raises
    ------
    RuntimeError  when no roll events are found.
    """
    rolls = _build_roll_schedule(chain, years, roll_days)
    if not rolls:
        raise RuntimeError(
            "No roll events found.  "
            "Ensure the contract chain covers the requested history window."
        )

    def _get(contract) -> pd.DataFrame:
        key = contract.lastTradeDateOrContractMonth
        return vault.get(key, pd.DataFrame())

    front_segs: list[pd.DataFrame] = []
    back_segs: list[pd.DataFrame] = []

    # ------------------------------------------------------------------
    # Current segment: data after the most recent roll, no adjustment
    # ------------------------------------------------------------------
    last_roll_date, _, last_b, last_n = rolls[-1]

    df_lb = _get(last_b)
    df_ln = _get(last_n)

    if not df_lb.empty:
        seg = df_lb[df_lb["date"] >= last_roll_date][["date"] + _PRICE_COLS].copy()
        if not seg.empty:
            front_segs.append(seg)

    if not df_ln.empty:
        seg = df_ln[df_ln["date"] >= last_roll_date][["date"] + _PRICE_COLS].copy()
        if not seg.empty:
            back_segs.append(seg)

    # ------------------------------------------------------------------
    # Walk backwards through roll events, accumulating adjustments
    # ------------------------------------------------------------------
    adj_front: float = 0.0   # cumulative Panama back-adjustment for CL1!
    adj_back:  float = 0.0   # cumulative Panama back-adjustment for CL2!

    for roll_date, front_c, back_c, next_c in reversed(rolls):
        df_f = _get(front_c)
        df_b = _get(back_c)
        df_n = _get(next_c)

        p_front = _latest_close(df_f, roll_date)   # old-front close at roll
        p_back  = _latest_close(df_b, roll_date)   # new-front / old-back close at roll
        p_next  = _latest_close(df_n, roll_date)   # new-back close at roll

        missing = [
            name
            for name, val in [("front", p_front), ("back", p_back), ("next", p_next)]
            if val is None
        ]
        if missing:
            sym_f = getattr(front_c, "localSymbol", front_c.lastTradeDateOrContractMonth)
            sym_b = getattr(back_c,  "localSymbol", back_c.lastTradeDateOrContractMonth)
            logger.warning(
                "Skipping roll %s → %s on %s – missing prices for: %s",
                sym_f, sym_b,
                roll_date.strftime("%Y-%m-%d"),
                missing,
            )
            continue

        # Gap = new contract price – old contract price at the roll date
        gap_front = p_back - p_front   # CL1! gap: new front minus old front
        gap_back  = p_next - p_back    # CL2! gap: new back  minus old back

        # Subtract gaps so that *historical* prices are shifted DOWN to
        # align with the current (more recent) price level.
        adj_front -= gap_front
        adj_back  -= gap_back

        sym_f = getattr(front_c, "localSymbol", front_c.lastTradeDateOrContractMonth)
        sym_b = getattr(back_c,  "localSymbol", back_c.lastTradeDateOrContractMonth)
        logger.info(
            "Roll %-10s → %-10s  date=%s  gap_f=%+.4f  gap_b=%+.4f  "
            "adj_f=%+.4f  adj_b=%+.4f",
            sym_f, sym_b,
            roll_date.strftime("%Y-%m-%d"),
            gap_front, gap_back,
            adj_front, adj_back,
        )

        # Segment for this period: data strictly before the roll date
        seg_f = df_f[df_f["date"] < roll_date][["date"] + _PRICE_COLS].copy()
        seg_b = df_b[df_b["date"] < roll_date][["date"] + _PRICE_COLS].copy()

        if not seg_f.empty and adj_front != 0.0:
            seg_f[_PRICE_COLS] = seg_f[_PRICE_COLS].add(adj_front)
        if not seg_b.empty and adj_back != 0.0:
            seg_b[_PRICE_COLS] = seg_b[_PRICE_COLS].add(adj_back)

        if not seg_f.empty:
            front_segs.append(seg_f)
        if not seg_b.empty:
            back_segs.append(seg_b)

    # ------------------------------------------------------------------
    # Finalise: concat, deduplicate on date, sort
    # ------------------------------------------------------------------
    def _finalise(segments: list[pd.DataFrame], label: str) -> pd.DataFrame:
        if not segments:
            logger.warning("%s: no segments produced – returning empty DataFrame.", label)
            return pd.DataFrame(columns=["date"] + _PRICE_COLS)

        df = (
            pd.concat(segments, ignore_index=True)
            .drop_duplicates("date")
            .sort_values("date")
            .reset_index(drop=True)
        )
        df[_PRICE_COLS] = df[_PRICE_COLS].round(6)
        logger.info(
            "%s: %d bars  [%s  →  %s]",
            label,
            len(df),
            df["date"].iloc[0].strftime("%Y-%m-%d") if len(df) else "N/A",
            df["date"].iloc[-1].strftime("%Y-%m-%d") if len(df) else "N/A",
        )
        return df

    front_df = _finalise(front_segs, "CL1!")
    back_df  = _finalise(back_segs,  "CL2!")
    return front_df, back_df
