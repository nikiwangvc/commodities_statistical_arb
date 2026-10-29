"""
Universal Future Maker – main orchestrator.

Chains the three layers together:
    Discovery  →  Raw Vault  →  Panama Stitching

Usage
-----
Import and call ``make_continuous`` from any script or the CLI::

    from tws.continuous import make_continuous

    front_df, back_df = make_continuous(
        ib,
        symbol="CL",
        exchange="NYMEX",
        years=3,
        roll_days=5,
        tmp_dir=Path("data/tmp/CL"),
    )
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
from ib_insync import IB, ContFuture, util

from .discovery import get_contract_chain
from .downloader import download_all_contracts, fetch_contract_bars
from .stitcher import stitch_continuous
from .stitcher_ratio import stitch_ratio

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# ContFuture front-month helper
# ---------------------------------------------------------------------------

def _fetch_contfuture_bars(
    ib: IB,
    symbol: str,
    exchange: str,
    currency: str = "USD",
    years: int = 3,
) -> pd.DataFrame:
    """
    Download IB's built-in back-adjusted front-month series via ContFuture
    using whatToShow='ADJUSTED_LAST'.

    Parameters
    ----------
    ib       : Connected IB instance.
    symbol   : Futures root symbol, e.g. ``'CL'``.
    exchange : Exchange, e.g. ``'NYMEX'``.
    currency : Currency string (default ``'USD'``).
    years    : Years of history to request (default 3).

    Returns
    -------
    DataFrame with columns [date, open, high, low, close, volume].
    Returns an empty DataFrame on error.
    """
    contract = ContFuture(symbol, exchange, currency)
    try:
        ib.qualifyContracts(contract)
    except Exception as exc:
        logger.warning("Could not qualify ContFuture %s: %s", symbol, exc)
        return pd.DataFrame()

    duration_str = f"{years} Y"
    logger.info(
        "Fetching ContFuture %s (%s) – ADJUSTED_LAST  duration=%s",
        symbol, exchange, duration_str,
    )
    try:
        bars = ib.reqHistoricalData(
            contract,
            endDateTime="",
            durationStr=duration_str,
            barSizeSetting="1 day",
            whatToShow="ADJUSTED_LAST",
            useRTH=True,
            formatDate=1,
            keepUpToDate=False,
        )
    except Exception as exc:
        logger.warning("ContFuture request failed for %s: %s", symbol, exc)
        return pd.DataFrame()

    if not bars:
        logger.warning("No ContFuture bars returned for %s", symbol)
        return pd.DataFrame()

    df = util.df(bars)[["date", "open", "high", "low", "close", "volume"]].copy()
    s = pd.to_datetime(df["date"])
    if s.dt.tz is not None:
        s = s.dt.tz_convert("UTC").dt.tz_localize(None)
    df["date"] = s
    df = df.dropna(subset=["close"]).reset_index(drop=True)
    # Drop the current (incomplete) bar — session not yet settled.
    today_utc = datetime.utcnow().date()
    df = df[df["date"].dt.date < today_utc].reset_index(drop=True)
    return df


# ---------------------------------------------------------------------------
# Main orchestrator
# ---------------------------------------------------------------------------

def make_continuous(
    ib: IB,
    symbol: str,
    exchange: str,
    years: int = 3,
    roll_days: int = 5,
    tmp_dir: Path | None = None,
    force: bool = False,
    duration_str: str = "6 M",
    currency: str = "USD",
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Build continuous price series for *symbol*.

    Parameters
    ----------
    ib           : Connected ``ib_insync.IB`` instance.
    symbol       : Futures root symbol, e.g. ``'CL'``, ``'ES'``, ``'GC'``.
    exchange     : Exchange, e.g. ``'NYMEX'``, ``'CME'``, ``'COMEX'``.
    years        : Years of history to build (default 3).
    roll_days    : Calendar days before front expiry to trigger roll (default 5).
    tmp_dir      : Directory for per-contract CSV cache.  Pass ``None`` to
                   skip caching (all data fetched fresh each run – slower).
    force        : Re-download contracts even when a cache file exists.
    duration_str : IB duration string per individual back-contract fetch (default
                   ``'6 M'``).  Increase for quarterly/semi-annual symbols.
    currency     : Currency string used for the ContFuture front request (default
                   ``'USD'``).

    Returns
    -------
    (front_df, back_df)
        ``front_df`` – CL1! equivalent, sourced from IB ContFuture ADJUSTED_LAST.
        ``back_df``  – CL2! equivalent (back-month, Panama back-adjusted).
        Both DataFrames have columns: [date, open, high, low, close].

    Raises
    ------
    RuntimeError  if discovery fails or no roll events can be built.
    """
    # 1. Discovery --------------------------------------------------------
    chain = get_contract_chain(ib, symbol, exchange, years_back=years)

    # 2. Raw Vault --------------------------------------------------------
    if tmp_dir is not None:
        vault = download_all_contracts(
            ib,
            chain,
            tmp_dir=tmp_dir,
            symbol=symbol,
            force=force,
            duration_str=duration_str,
        )
    else:
        logger.warning(
            "No tmp_dir specified – downloading all contracts in-memory (no caching)."
        )
        vault = {}
        total = len(chain)
        for idx, (_, row) in enumerate(chain.iterrows(), start=1):
            c = row["contract"]
            local_sym = getattr(c, "localSymbol", c.lastTradeDateOrContractMonth)
            logger.info("[%d/%d] Downloading %s (no cache)", idx, total, local_sym)
            df = fetch_contract_bars(ib, c, duration_str=duration_str)
            if not df.empty:
                vault[c.lastTradeDateOrContractMonth] = df

    # 3. Front series: IB ContFuture ADJUSTED_LAST -------------------------
    front_df = _fetch_contfuture_bars(
        ib, symbol, exchange, currency=currency, years=years
    )

    # 4. Back series: Panama stitching of individual contracts -------------
    _, back_df = stitch_continuous(
        vault, chain, years=years, roll_days=roll_days
    )
    return front_df, back_df


# ---------------------------------------------------------------------------
# Ratio / Price back-adjustment orchestrator  (no ContFuture dependency)
# ---------------------------------------------------------------------------

def make_continuous_ratio(
    ib: IB,
    symbol: str,
    exchange: str,
    years: int = 3,
    roll_days: int = 5,
    tmp_dir: Path | None = None,
    force: bool = False,
    duration_str: str = "6 M",
    method: str = "ratio",
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Build back-adjusted continuous series using dynamic roll triggers.

    Roll fires on the FIRST day where ANY condition is satisfied:
      - Calendar gate  : date >= expiry - roll_days
      - Volume crossover: back-contract daily volume > front-contract daily volume

    Front and back always roll on the same date (atomic roll).

    Parameters
    ----------
    ib           : Connected ``ib_insync.IB`` instance.
    symbol       : Futures root symbol, e.g. ``'CL'``, ``'ES'``, ``'GC'``.
    exchange     : Exchange, e.g. ``'NYMEX'``, ``'CME'``, ``'COMEX'``.
    years        : Years of history to build (default 3).
    roll_days    : Calendar-gate offset – roll no later than this many days
                   before expiry (default 5).
    tmp_dir      : Directory for per-contract CSV cache.  ``None`` disables
                   caching (all data fetched fresh – slower).
    force        : Re-download contracts even when a cache file exists.
    duration_str : IB duration string per individual contract fetch
                   (default ``'6 M'``).  Increase for quarterly symbols.
    method       : ``'ratio'`` (multiplicative, default) or ``'price'``
                   (additive / Panama).

    Returns
    -------
    (front_df, back_df)
        Both DataFrames have columns ``[date, open, high, low, close, volume]``,
        sorted ascending.  Volume is not adjusted.

    Raises
    ------
    RuntimeError
        If discovery fails or no roll events can be built.
    """
    # 1. Discovery --------------------------------------------------------
    chain = get_contract_chain(ib, symbol, exchange, years_back=years)

    # 2. Raw Vault --------------------------------------------------------
    if tmp_dir is not None:
        vault = download_all_contracts(
            ib,
            chain,
            tmp_dir=tmp_dir,
            symbol=symbol,
            force=force,
            duration_str=duration_str,
        )
    else:
        logger.warning(
            "No tmp_dir specified – downloading all contracts in-memory (no caching)."
        )
        vault = {}
        total = len(chain)
        for idx, (_, row) in enumerate(chain.iterrows(), start=1):
            c = row["contract"]
            local_sym = getattr(c, "localSymbol", c.lastTradeDateOrContractMonth)
            logger.info("[%d/%d] Downloading %s (no cache)", idx, total, local_sym)
            df = fetch_contract_bars(ib, c, duration_str=duration_str)
            if not df.empty:
                vault[c.lastTradeDateOrContractMonth] = df

    # 3. Stitch both series from individual contracts ---------------------
    front_df, back_df = stitch_ratio(
        vault, chain, years=years, roll_days=roll_days, method=method
    )
    return front_df, back_df


# ---------------------------------------------------------------------------
# Async variant – use from inside a running asyncio event loop
# ---------------------------------------------------------------------------

async def make_continuous_ratio_async(
    ib: IB,
    symbol: str,
    exchange: str,
    years: int = 3,
    roll_days: int = 5,
    tmp_dir: Path | None = None,
    force: bool = False,
    duration_str: str = "6 M",
    method: str = "ratio",
    _return_events: bool = False,
    forced_rolls: list[dict] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame] | tuple:
    """Async version of :func:`make_continuous_ratio`.

    Uses the ``*_async`` variants of discovery and downloader so all IB
    requests are awaited through the running event loop instead of blocking.

    When ``_return_events=True`` a third element is returned: a list of
    roll-event dicts.

    When ``forced_rolls`` is provided (list of DB roll-event dicts), the
    stitcher uses those as the authoritative roll schedule instead of
    recomputing dynamically, guaranteeing a reproducible series on restart.
    """
    from .discovery import get_contract_chain_async
    from .downloader import download_all_contracts_async, fetch_contract_bars_async

    # 1. Discovery --------------------------------------------------------
    chain = await get_contract_chain_async(ib, symbol, exchange, years_back=years)

    # 2. Raw Vault --------------------------------------------------------
    if tmp_dir is not None:
        vault = await download_all_contracts_async(
            ib,
            chain,
            tmp_dir=tmp_dir,
            symbol=symbol,
            force=force,
            duration_str=duration_str,
        )
    else:
        logger.warning(
            "No tmp_dir specified – downloading all contracts in-memory (no caching)."
        )
        vault = {}
        total = len(chain)
        for idx, (_, row) in enumerate(chain.iterrows(), start=1):
            c = row["contract"]
            local_sym = getattr(c, "localSymbol", c.lastTradeDateOrContractMonth)
            logger.info("[%d/%d] Downloading %s (no cache)", idx, total, local_sym)
            df = await fetch_contract_bars_async(ib, c, duration_str=duration_str)
            if not df.empty:
                vault[c.lastTradeDateOrContractMonth] = df

    # 3. Stitch both series from individual contracts ---------------------
    result = stitch_ratio(
        vault, chain, years=years, roll_days=roll_days, method=method,
        return_events=_return_events,
        forced_rolls=forced_rolls,
    )
    return result
