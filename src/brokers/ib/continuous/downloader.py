"""
Raw Vault: downloads and caches individual-contract OHLCV data from IB.

Each contract is saved as  data/tmp/{SYMBOL}/{SYMBOL}_{YYYYMMDD}.csv
so repeated runs skip already-fetched contracts.  Pass force=True to
re-download regardless of cache.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict

import pandas as pd
from ib_insync import IB, util

logger = logging.getLogger(__name__)

# IB pacing: ~60 historical requests per 10 minutes → 10 s gap keeps us safe
_PAUSE_SECS: float = 10.0


def _strip_tz(series: pd.Series) -> pd.Series:
    """Return a timezone-naive datetime Series (UTC-convert if tz-aware)."""
    s = pd.to_datetime(series)
    if s.dt.tz is not None:
        s = s.dt.tz_convert("UTC").dt.tz_localize(None)
    return s


def fetch_contract_bars(
    ib: IB,
    contract,
    duration_str: str = "6 M",
) -> pd.DataFrame:
    """
    Download daily TRADES bars for a single expired or active contract.

    The request window ends a few days after the contract's nominal
    expiry (or at *now* if the contract is still active), which ensures
    we capture the final settlement bar.

    Parameters
    ----------
    ib            : Connected IB instance.
    contract      : ib_insync Future contract object.
    duration_str  : IB duration string (default ``'6 M'``).

    Returns
    -------
    DataFrame with columns [date, open, high, low, close, volume] where
    *date* is a timezone-naive datetime.  Returns an empty DataFrame on
    any error or when IB returns no bars.
    """
    exp_raw = contract.lastTradeDateOrContractMonth
    if len(exp_raw) == 6:
        exp_raw = exp_raw + "15"
    try:
        exp_dt = datetime.strptime(exp_raw[:8], "%Y%m%d")
    except ValueError:
        logger.warning("Cannot parse expiry '%s' – skipping", exp_raw)
        return pd.DataFrame()

    # End a few days after expiry to capture settlement bar;
    # clamp to today for contracts still active.
    end_dt = min(exp_dt + timedelta(days=5), datetime.utcnow())
    end_str = end_dt.strftime("%Y%m%d 23:59:59 UTC")

    local_sym = getattr(contract, "localSymbol", exp_raw)
    logger.debug("Fetching %-12s  end=%-18s  dur=%s", local_sym, end_str, duration_str)

    try:
        bars = ib.reqHistoricalData(
            contract,
            endDateTime=end_str,
            durationStr=duration_str,
            barSizeSetting="1 day",
            whatToShow="TRADES",
            useRTH=True,
            formatDate=1,
            keepUpToDate=False,
        )
    except Exception as exc:
        logger.warning("Request failed for %s: %s", local_sym, exc)
        return pd.DataFrame()
    finally:
        time.sleep(_PAUSE_SECS)

    if not bars:
        logger.warning("No bars returned for %s", local_sym)
        return pd.DataFrame()

    df = util.df(bars)[["date", "open", "high", "low", "close", "volume"]].copy()
    df["date"] = _strip_tz(df["date"])
    df = df.dropna(subset=["close"]).reset_index(drop=True)
    # Drop the current (incomplete) bar — session not yet settled.
    today_utc = datetime.utcnow().date()
    df = df[df["date"].dt.date < today_utc].reset_index(drop=True)
    return df


def download_all_contracts(
    ib: IB,
    chain: pd.DataFrame,
    tmp_dir: Path,
    symbol: str,
    force: bool = False,
    duration_str: str = "6 M",
) -> Dict[str, pd.DataFrame]:
    """
    Download OHLCV bars for every contract in *chain*, caching results on disk.

    Cache files are written to::

        <tmp_dir>/{SYMBOL}_{YYYYMMDD}.csv

    A cached file is reused on subsequent runs unless *force* is True.

    Parameters
    ----------
    ib           : Connected IB instance.
    chain        : DataFrame returned by ``get_contract_chain``.
    tmp_dir      : Directory to store per-contract CSVs.
    symbol       : Root symbol string (used in cache filename).
    force        : Re-download even if cache file exists.
    duration_str : IB duration per contract (default ``'6 M'``).

    Returns
    -------
    Dict mapping ``lastTradeDateOrContractMonth`` → OHLCV DataFrame.
    """
    tmp_dir.mkdir(parents=True, exist_ok=True)
    vault: Dict[str, pd.DataFrame] = {}

    total = len(chain)
    for idx, (_, row) in enumerate(chain.iterrows(), start=1):
        contract = row["contract"]
        month_key = contract.lastTradeDateOrContractMonth
        safe_key = month_key[:8]
        cache_path = tmp_dir / f"{symbol.upper()}_{safe_key}.csv"

        if cache_path.exists() and not force:
            logger.debug("[%d/%d] Loading cache  %s", idx, total, cache_path.name)
            try:
                df = pd.read_csv(cache_path, parse_dates=["date"])
                df["date"] = _strip_tz(df["date"])
            except Exception as exc:
                logger.warning("Cache read error for %s: %s – re-downloading", cache_path.name, exc)
                cache_path.unlink(missing_ok=True)
                df = pd.DataFrame()
        else:
            local_sym = getattr(contract, "localSymbol", month_key)
            logger.info("[%d/%d] Downloading  %s", idx, total, local_sym)
            df = fetch_contract_bars(ib, contract, duration_str=duration_str)
            if not df.empty:
                df.to_csv(cache_path, index=False)
            else:
                logger.warning("Empty data for %s – not cached.", local_sym)

        if not df.empty:
            vault[month_key] = df

    logger.info("Vault ready: %d / %d contracts have data.", len(vault), total)
    return vault


# ---------------------------------------------------------------------------
# Async variants – use these from inside a running asyncio event loop
# ---------------------------------------------------------------------------

async def fetch_contract_bars_async(
    ib: IB,
    contract,
    duration_str: str = "6 M",
) -> pd.DataFrame:
    """Async version of :func:`fetch_contract_bars`.

    Uses ``ib.reqHistoricalDataAsync`` and ``asyncio.sleep`` so it can be
    awaited without blocking the running event loop.
    """
    exp_raw = contract.lastTradeDateOrContractMonth
    if len(exp_raw) == 6:
        exp_raw = exp_raw + "15"
    try:
        exp_dt = datetime.strptime(exp_raw[:8], "%Y%m%d")
    except ValueError:
        logger.warning("Cannot parse expiry '%s' – skipping", exp_raw)
        return pd.DataFrame()

    end_dt = min(exp_dt + timedelta(days=5), datetime.utcnow())
    end_str = end_dt.strftime("%Y%m%d 23:59:59 UTC")

    local_sym = getattr(contract, "localSymbol", exp_raw)
    logger.debug("Fetching %-12s  end=%-18s  dur=%s", local_sym, end_str, duration_str)

    try:
        bars = await ib.reqHistoricalDataAsync(
            contract,
            endDateTime=end_str,
            durationStr=duration_str,
            barSizeSetting="1 day",
            whatToShow="TRADES",
            useRTH=True,
            formatDate=1,
            keepUpToDate=False,
        )
    except Exception as exc:
        logger.warning("Request failed for %s: %s", local_sym, exc)
        return pd.DataFrame()
    finally:
        await asyncio.sleep(_PAUSE_SECS)

    if not bars:
        logger.warning("No bars returned for %s", local_sym)
        return pd.DataFrame()

    df = util.df(bars)[["date", "open", "high", "low", "close", "volume"]].copy()
    df["date"] = _strip_tz(df["date"])
    df = df.dropna(subset=["close"]).reset_index(drop=True)
    # Drop the current (incomplete) bar — session not yet settled.
    today_utc = datetime.utcnow().date()
    df = df[df["date"].dt.date < today_utc].reset_index(drop=True)
    return df


async def download_all_contracts_async(
    ib: IB,
    chain: pd.DataFrame,
    tmp_dir: Path,
    symbol: str,
    force: bool = False,
    duration_str: str = "6 M",
) -> Dict[str, pd.DataFrame]:
    """Async version of :func:`download_all_contracts`.

    Awaits :func:`fetch_contract_bars_async` for each contract so that IB
    requests are made through the already-running asyncio event loop.
    """
    tmp_dir.mkdir(parents=True, exist_ok=True)
    vault: Dict[str, pd.DataFrame] = {}

    total = len(chain)
    for idx, (_, row) in enumerate(chain.iterrows(), start=1):
        contract = row["contract"]
        month_key = contract.lastTradeDateOrContractMonth
        safe_key = month_key[:8]
        cache_path = tmp_dir / f"{symbol.upper()}_{safe_key}.csv"

        if cache_path.exists() and not force:
            logger.debug("[%d/%d] Loading cache  %s", idx, total, cache_path.name)
            try:
                df = pd.read_csv(cache_path, parse_dates=["date"])
                df["date"] = _strip_tz(df["date"])
            except Exception as exc:
                logger.warning(
                    "Cache read error for %s: %s – re-downloading", cache_path.name, exc
                )
                cache_path.unlink(missing_ok=True)
                df = pd.DataFrame()
        else:
            local_sym = getattr(contract, "localSymbol", month_key)
            logger.info("[%d/%d] Downloading  %s", idx, total, local_sym)
            df = await fetch_contract_bars_async(ib, contract, duration_str=duration_str)
            if not df.empty:
                df.to_csv(cache_path, index=False)
            else:
                logger.warning("Empty data for %s – not cached.", local_sym)

        if not df.empty:
            vault[month_key] = df

    logger.info("Vault ready: %d / %d contracts have data.", len(vault), total)
    return vault
