"""
Continuous Futures Stitching Engine – Ratio-Adjusted or Panama-Additive.

Roll trigger (ANY ONE condition fires the roll – whichever comes first):
  1. Calendar gate  : date >= contract_expiry - roll_days
  2. Volume crossover: back-contract daily volume > front-contract daily volume

Front and back always roll on the same computed date (atomic roll).

Adjustment methods
------------------
  ratio (default)
      Multiplicative BACKWARD back-adjustment.  Historical OHLC prices are
      scaled so the series anchors to the CURRENT contract's price level.
        adj_factor *= (new_close / old_close)   [walking backwards]
        historical_prices  *= adj_factor

  price
      Additive (Panama) BACKWARD back-adjustment.  The price gap at each roll
      is added cumulatively so historical prices rise to meet the current level.
        adj_offset += (new_close - old_close)   [walking backwards]
        historical_prices  += adj_offset

Volume is preserved in the output but is never adjusted.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Dict, Literal, Optional, Tuple

import pandas as pd

logger = logging.getLogger(__name__)

_PRICE_COLS: list[str] = ["open", "high", "low", "close"]
_ALL_COLS:   list[str] = ["date", "open", "high", "low", "close", "volume"]

AdjustMethod = Literal["ratio", "price"]

# Empty sentinel returned when a contract has no vault entry
_EMPTY_DF = pd.DataFrame(columns=_ALL_COLS)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _latest_close(df: pd.DataFrame, as_of: datetime) -> Optional[float]:
    """Most recent closing price on or before *as_of*; None if unavailable."""
    if df.empty:
        return None
    subset = df.loc[df["date"] <= as_of]
    if subset.empty:
        return None
    return float(subset.iloc[-1]["close"])


def _find_overlap_close(
    df_old: pd.DataFrame,
    df_new: pd.DataFrame,
    as_of: datetime,
) -> tuple[Optional[float], Optional[float]]:
    """
    Find the first calendar date on or after *as_of* where both DataFrames
    have a trading bar, and return ``(old_close, new_close)`` at that date.

    This is used when the incoming contract (next_c) has not yet started
    trading at the roll_date so ``_latest_close`` returns None.

    Returns
    -------
    (old_close, new_close) – both floats when a common date is found,
    (None, None) otherwise.
    """
    if df_old.empty or df_new.empty:
        return None, None

    old_fwd = df_old.loc[df_old["date"] >= as_of].sort_values("date")
    new_fwd = df_new.loc[df_new["date"] >= as_of].sort_values("date")

    if old_fwd.empty or new_fwd.empty:
        return None, None

    old_dates = set(old_fwd["date"])
    new_dates = set(new_fwd["date"])
    common = sorted(old_dates & new_dates)

    if not common:
        return None, None

    first = common[0]
    old_close = float(old_fwd.loc[old_fwd["date"] == first, "close"].iloc[0])
    new_close = float(new_fwd.loc[new_fwd["date"] == first, "close"].iloc[0])
    return old_close, new_close


def _safe_cols(df: pd.DataFrame) -> list[str]:
    """Return _ALL_COLS filtered to columns actually present in *df*."""
    return [c for c in _ALL_COLS if c in df.columns]


def _find_roll_date(
    df_front: pd.DataFrame,
    df_back: pd.DataFrame,
    expiry: datetime,
    roll_days: int,
) -> tuple[datetime, str]:
    """
    Return ``(roll_date, reason)`` where reason is one of
    ``'time'``, ``'volume'``, ``'time+volume'``, or ``'calendar_fallback'``.

    The roll_date is the first trading day on which ANY condition fires:
      1. Calendar gate  : date >= expiry - roll_days
      2. Volume crossover: back volume > front volume (both must be > 0)

    Scans the 60 calendar days preceding *expiry*.
    Falls back to the calendar-gate date when no trigger is found or when
    no overlapping bars are available.
    """
    time_gate  = expiry - timedelta(days=roll_days)
    scan_start = expiry - timedelta(days=60)

    if df_front.empty or df_back.empty:
        logger.warning(
            "Missing front or back data near expiry %s – calendar fallback %s",
            expiry.date(), time_gate.date(),
        )
        return time_gate, "calendar_fallback"

    has_vol = "volume" in df_front.columns and "volume" in df_back.columns

    # Build windowed views
    front_cols = ["date", "volume"] if has_vol else ["date"]
    back_cols  = ["date", "volume"] if has_vol else ["date"]

    front_w = df_front[
        (df_front["date"] >= scan_start) & (df_front["date"] <= expiry)
    ][front_cols].copy()

    back_w = df_back[
        (df_back["date"] >= scan_start) & (df_back["date"] <= expiry)
    ][back_cols].copy()

    merged = (
        pd.merge(front_w, back_w, on="date", suffixes=("_front", "_back"))
        .sort_values("date")
        .reset_index(drop=True)
    )

    if merged.empty:
        logger.warning(
            "No overlapping bars near expiry %s – calendar fallback %s",
            expiry.date(), time_gate.date(),
        )
        return time_gate, "calendar_fallback"

    for _, row in merged.iterrows():
        day: datetime = row["date"]

        cond_time = day >= time_gate

        cond_volume = (
            has_vol
            and pd.notna(row.get("volume_front"))
            and pd.notna(row.get("volume_back"))
            and row.get("volume_front", 0) > 0
            and row.get("volume_back", 0) > row.get("volume_front", 0)
        )

        if cond_time or cond_volume:
            if cond_time and cond_volume:
                reason = "time+volume"
            elif cond_time:
                reason = "time"
            else:
                reason = "volume"
            logger.debug(
                "Roll trigger [%-12s]  roll_date=%s  expiry=%s",
                reason, day.strftime("%Y-%m-%d"), expiry.date(),
            )
            return day, reason

    logger.warning(
        "No trigger found before expiry %s – calendar fallback %s",
        expiry.date(), time_gate.date(),
    )
    return time_gate, "calendar_fallback"


def _build_roll_schedule(
    vault: Dict[str, pd.DataFrame],
    chain: pd.DataFrame,
    years: int,
    roll_days: int,
) -> list[tuple]:
    """
    Build a list of (roll_date, reason, front_contract, back_contract, next_contract)
    tuples in chronological order for the past *years* years.

    The roll_date for each event is determined dynamically via
    ``_find_roll_date`` (ANY trigger fires it), so roll dates can be
    earlier than the fixed calendar gate.

    Parameters
    ----------
    vault     : Vault mapping ``lastTradeDateOrContractMonth`` → OHLCV DataFrame.
    chain     : Sorted contract chain from ``get_contract_chain``.
    years     : Number of years of history to cover.
    roll_days : Calendar-gate offset passed to ``_find_roll_date``.

    Returns
    -------
    list of (roll_date, reason, front_c, back_c, next_c) tuples sorted ascending.
    """
    now    = datetime.utcnow()
    cutoff = now - timedelta(days=365 * years + 10)

    rolls: list[tuple] = []

    for i in range(len(chain) - 2):
        f_row = chain.iloc[i]
        b_row = chain.iloc[i + 1]
        n_row = chain.iloc[i + 2]

        # Quick pre-check with calendar gate to skip clearly out-of-window contracts
        calendar_gate = f_row["expiry"] - timedelta(days=roll_days)
        if calendar_gate > now or f_row["expiry"] < cutoff:
            continue

        f_key = f_row["contract"].lastTradeDateOrContractMonth
        b_key = b_row["contract"].lastTradeDateOrContractMonth
        df_f  = vault.get(f_key, _EMPTY_DF)
        df_b  = vault.get(b_key, _EMPTY_DF)

        roll_date, reason = _find_roll_date(df_f, df_b, f_row["expiry"], roll_days)

        if roll_date < cutoff or roll_date > now:
            continue

        rolls.append(
            (roll_date, reason, f_row["contract"], b_row["contract"], n_row["contract"])
        )

    logger.info(
        "Built %d dynamic roll events over the past %d years.", len(rolls), years
    )
    return rolls


def _build_roll_schedule_from_db(
    db_events: list[dict],
    chain: pd.DataFrame,
) -> list[tuple]:
    """
    Reconstruct the internal ``(roll_date, reason, front_c, back_c, next_c)``
    roll-schedule from previously persisted DB events.

    Contracts are resolved by matching ``lastTradeDateOrContractMonth`` strings
    (e.g. ``"20260527"``) against the live contract chain.  Events whose
    contracts are no longer in the chain window are silently skipped.
    """
    # Build a fast lookup: expiry_str → contract
    chain_lookup: dict[str, object] = {
        row["contract"].lastTradeDateOrContractMonth: row["contract"]
        for _, row in chain.iterrows()
    }
    # Also build an ordered list of expiry datetimes for next-contract lookup
    chain_sorted = chain.sort_values("expiry").reset_index(drop=True)

    rolls: list[tuple] = []
    n = len(db_events)
    for i, ev in enumerate(db_events):
        front_c = chain_lookup.get(ev["front_expiry"])
        back_c  = chain_lookup.get(ev["back_expiry"])

        if front_c is None or back_c is None:
            logger.debug(
                "DB roll %s→%s: contract(s) not in chain window — skipped.",
                ev["front_expiry"], ev["back_expiry"],
            )
            continue

        # next_c: back_expiry of the following event, or the next contract in chain
        if i + 1 < n:
            next_c = chain_lookup.get(db_events[i + 1]["back_expiry"])
        else:
            # Last DB event — find the contract immediately after back_c
            back_rows = chain_sorted[
                chain_sorted["contract"].apply(
                    lambda c: c.lastTradeDateOrContractMonth
                ) == ev["back_expiry"]
            ]
            if not back_rows.empty:
                back_expiry_dt = back_rows.iloc[0]["expiry"]
                after = chain_sorted[chain_sorted["expiry"] > back_expiry_dt]
                next_c = after.iloc[0]["contract"] if not after.empty else None
            else:
                next_c = None

        try:
            roll_date_dt = datetime.strptime(ev["roll_date"], "%Y-%m-%d")
        except (ValueError, KeyError):
            logger.warning("DB roll: bad roll_date %r — skipped.", ev.get("roll_date"))
            continue

        rolls.append(
            (roll_date_dt, ev.get("reason", "db"), front_c, back_c, next_c)
        )

    logger.info(
        "Built %d roll events from DB (skipped %d out-of-window).",
        len(rolls), n - len(rolls),
    )
    return rolls


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def stitch_ratio(
    vault: Dict[str, pd.DataFrame],
    chain: pd.DataFrame,
    years: int = 3,
    roll_days: int = 5,
    method: AdjustMethod = "ratio",
    return_events: bool = False,
    forced_rolls: list[dict] | None = None,
    bound_segments: bool = True,
) -> Tuple[pd.DataFrame, pd.DataFrame] | tuple:
    """
    Build continuous front-month (CL1!) and back-month (CL2!) price series.

    Roll fires on the FIRST day where ANY condition is satisfied:
      - Calendar gate  : date >= expiry - roll_days
      - Volume crossover: back volume > front volume

    Front and back always roll on the same computed date.

    Parameters
    ----------
    vault         : ``{lastTradeDateOrContractMonth: OHLCV_DataFrame}`` map.
    chain         : Sorted contract chain from ``get_contract_chain``.
    years         : Years of history to stitch.
    roll_days     : Calendar-gate offset in days (default 5).
    method        : ``'ratio'`` (multiplicative, default) or ``'price'`` (additive/Panama).
    return_events : When True, also return a list of roll-event dicts as the
                    third element of the returned tuple.
    forced_rolls  : When provided (list of DB roll-event dicts), use these as
                    the authoritative roll schedule instead of recomputing
                    dynamically.  Guarantees series reproducibility across
                    restarts.  Dict keys: ``roll_date``, ``reason``,
                    ``front_expiry``, ``back_expiry``.

    Returns
    -------
    (front_df, back_df)
        Both DataFrames have columns ``[date, open, high, low, close, volume]``,
        sorted ascending by date.
        Volume is copied as-is from the source contract (not ratio-adjusted).

    Raises
    ------
    RuntimeError
        When no roll events can be built for the requested window.
    """
    if forced_rolls is not None:
        rolls = _build_roll_schedule_from_db(forced_rolls, chain)
        if not rolls:
            logger.warning(
                "forced_rolls provided but no events matched the chain window — "
                "falling back to dynamic roll schedule."
            )
            rolls = _build_roll_schedule(vault, chain, years, roll_days)
    else:
        rolls = _build_roll_schedule(vault, chain, years, roll_days)

    if not rolls:
        raise RuntimeError(
            "No roll events found. "
            "Ensure the contract chain covers the requested history window."
        )

    def _get(contract) -> pd.DataFrame:
        if contract is None:
            return _EMPTY_DF
        key = contract.lastTradeDateOrContractMonth
        df  = vault.get(key, _EMPTY_DF)
        # Guard: add missing volume column with zeros
        if not df.empty and "volume" not in df.columns:
            df = df.copy()
            df["volume"] = 0
        return df

    front_segs: list[pd.DataFrame] = []
    back_segs:  list[pd.DataFrame] = []
    # roll_event dicts collected in reverse order then reversed at the end.
    _roll_events_rev: list[dict] = []

    # ------------------------------------------------------------------
    # Current segment: data on or after the most recent roll, no adjustment
    # ------------------------------------------------------------------
    last_roll_date, _, _, last_b, last_n = rolls[-1]

    df_lb = _get(last_b)
    df_ln = _get(last_n)

    if not df_lb.empty:
        seg = df_lb[df_lb["date"] >= last_roll_date][_safe_cols(df_lb)].copy()
        if not seg.empty:
            front_segs.append(seg)

    if not df_ln.empty:
        seg = df_ln[df_ln["date"] >= last_roll_date][_safe_cols(df_ln)].copy()
        if not seg.empty:
            back_segs.append(seg)

    # ------------------------------------------------------------------
    # Cumulative adjustments
    #   ratio method : multiplier, starts at 1.0
    #   price method : offset,     starts at 0.0
    # ------------------------------------------------------------------
    adj_front: float = 1.0 if method == "ratio" else 0.0
    adj_back:  float = 1.0 if method == "ratio" else 0.0

    # ------------------------------------------------------------------
    # Walk backwards through roll events accumulating adjustments
    # ------------------------------------------------------------------
    # Audit fix 2: each historical segment starts at the previous roll date. Without this lower
    # bound a contract contributes every bar it has before its roll date, and the final
    # drop_duplicates keeps, for each date, the furthest contract that has data: with several
    # months of bars per contract the "front" and "second" series then hold the same contract.
    _roll_dates = [r[0] for r in rolls]
    for _idx in range(len(rolls) - 1, -1, -1):
        roll_date, reason, front_c, back_c, next_c = rolls[_idx]
        prev_roll_date = _roll_dates[_idx - 1] if (_idx > 0 and bound_segments) else None
        df_f = _get(front_c)
        df_b = _get(back_c)
        df_n = _get(next_c)

        p_front = _latest_close(df_f, roll_date)   # old-front close at roll
        p_back  = _latest_close(df_b, roll_date)   # new-front / old-back close
        p_next  = _latest_close(df_n, roll_date)   # new-back close

        # p_next can be None when next_c has not yet started trading at
        # roll_date (e.g. a deferred quarterly contract).  Fall back to the
        # first date on or after roll_date where back_c and next_c overlap.
        p_back_for_back = p_back   # price of back_c used for back-series ratio
        if p_next is None and not df_n.empty:
            p_back_for_back, p_next = _find_overlap_close(df_b, df_n, roll_date)
            if p_next is not None:
                logger.debug(
                    "Back ratio via forward overlap for %s – next_c not yet trading at %s",
                    getattr(next_c, "localSymbol", next_c.lastTradeDateOrContractMonth),
                    roll_date.strftime("%Y-%m-%d"),
                )

        sym_f = getattr(front_c, "localSymbol", front_c.lastTradeDateOrContractMonth)
        sym_b = getattr(back_c,  "localSymbol", back_c.lastTradeDateOrContractMonth)

        # Front series needs p_front + p_back; back series needs p_back_for_back + p_next.
        # Process each independently so one missing value doesn't kill the other.
        can_front = p_front is not None and p_back is not None
        can_back  = p_back_for_back is not None and p_next is not None

        if not can_front and not can_back:
            logger.warning(
                "Skipping roll %s → %s on %s – missing prices for both series",
                sym_f, sym_b, roll_date.strftime("%Y-%m-%d"),
            )
            continue

        if not can_front:
            logger.warning(
                "Roll %s → %s on %s – missing front/back price; front series skipped",
                sym_f, sym_b, roll_date.strftime("%Y-%m-%d"),
            )
        if not can_back:
            logger.warning(
                "Roll %s → %s on %s – missing next price even after lookahead; "
                "back series skipped",
                sym_f, sym_b, roll_date.strftime("%Y-%m-%d"),
            )

        if method == "ratio":
            if can_front:
                r_f = p_back / p_front          # backward: new/old anchors history to current level
                adj_front *= r_f
            if can_back:
                r_b = p_next / p_back_for_back  # backward: new/old
                adj_back *= r_b
            logger.info(
                "Roll %-10s → %-10s  date=%s  "
                "%s  %s",
                sym_f, sym_b, roll_date.strftime("%Y-%m-%d"),
                f"r_f={p_back/p_front:.6f}  cum_adj_f={adj_front:.6f}" if can_front else "front=SKIP",
                f"r_b={p_next/p_back_for_back:.6f}  cum_adj_b={adj_back:.6f}" if can_back else "back=SKIP",
            )
            # Record event using front adj_ratio (the canonical roll ratio).
            _roll_events_rev.append({
                "roll_date":      roll_date.strftime("%Y-%m-%d"),
                "reason":         reason,
                "front_expiry":   front_c.lastTradeDateOrContractMonth,
                "front_local":    getattr(front_c, "localSymbol", ""),
                "back_expiry":    back_c.lastTradeDateOrContractMonth,
                "back_local":     getattr(back_c,  "localSymbol", ""),
                "adj_ratio":      p_back / p_front if can_front else 1.0,
                "cum_adj_factor": adj_front,
            })
        else:  # price / Panama additive
            if can_front:
                gap_f = p_back - p_front
                adj_front += gap_f              # backward: add gap so history rises to current level
            if can_back:
                gap_b = p_next - p_back_for_back
                adj_back += gap_b              # backward: add gap
            logger.info(
                "Roll %-10s → %-10s  date=%s  "
                "%s  %s",
                sym_f, sym_b, roll_date.strftime("%Y-%m-%d"),
                f"gap_f={p_back-p_front:+.4f}  adj_f={adj_front:+.4f}" if can_front else "front=SKIP",
                f"gap_b={p_next-p_back_for_back:+.4f}  adj_b={adj_back:+.4f}" if can_back else "back=SKIP",
            )

        # Historical segment: bars strictly BEFORE the roll date
        seg_f = df_f[df_f["date"] < roll_date][_safe_cols(df_f)].copy()
        seg_b = df_b[df_b["date"] < roll_date][_safe_cols(df_b)].copy()
        if prev_roll_date is not None:
            seg_f = seg_f[seg_f["date"] >= prev_roll_date]
            seg_b = seg_b[seg_b["date"] >= prev_roll_date]

        if not seg_f.empty and can_front:
            if method == "ratio":
                seg_f[_PRICE_COLS] = seg_f[_PRICE_COLS].multiply(adj_front)
            else:
                seg_f[_PRICE_COLS] = seg_f[_PRICE_COLS].add(adj_front)
            front_segs.append(seg_f)

        if not seg_b.empty and can_back:
            if method == "ratio":
                seg_b[_PRICE_COLS] = seg_b[_PRICE_COLS].multiply(adj_back)
            else:
                seg_b[_PRICE_COLS] = seg_b[_PRICE_COLS].add(adj_back)
            back_segs.append(seg_b)

    # ------------------------------------------------------------------
    # Finalise: concat, deduplicate on date, sort ascending
    # ------------------------------------------------------------------
    def _finalise(segments: list[pd.DataFrame], label: str) -> pd.DataFrame:
        if not segments:
            logger.warning("%s: no segments produced – returning empty DataFrame.", label)
            return pd.DataFrame(columns=_ALL_COLS)

        df = (
            pd.concat(segments, ignore_index=True)
            .drop_duplicates("date")
            .sort_values("date")
            .reset_index(drop=True)
        )
        df[_PRICE_COLS] = df[_PRICE_COLS].round(6)
        logger.info(
            "%s [method=%s]: %d bars  [%s  →  %s]",
            label, method, len(df),
            df["date"].iloc[0].strftime("%Y-%m-%d"),
            df["date"].iloc[-1].strftime("%Y-%m-%d"),
        )
        return df

    front_df = _finalise(front_segs, "CL1! (front)")
    back_df  = _finalise(back_segs,  "CL2! (back)")
    if return_events:
        # Reverse from walk-backwards order to chronological order.
        roll_events = list(reversed(_roll_events_rev))
        return front_df, back_df, roll_events
    return front_df, back_df
