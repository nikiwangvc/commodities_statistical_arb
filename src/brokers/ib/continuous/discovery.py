"""
Contract Discovery Layer.

Queries IB for all available futures contracts (expired + active) for a given
symbol/exchange and returns a sorted chain DataFrame suitable for roll-event
construction and stitching.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

import pandas as pd
from ib_insync import Future, IB

logger = logging.getLogger(__name__)


def get_contract_chain(
    ib: IB,
    symbol: str,
    exchange: str,
    years_back: int = 3,
) -> pd.DataFrame:
    """
    Query IB for all futures contracts for *symbol* on *exchange*.

    Returns a DataFrame sorted by expiry with columns:
        expiry   – timezone-naive datetime (last trade date)
        contract – ib_insync Future object (includeExpired already set)

    The window kept is:
        [now - years_back*365 - 90 days,  now + 180 days]

    The 90-day pad on the start ensures we have the contract that was the
    back-month at the beginning of the requested history window.  The 180-day
    pad on the end gives us the current front *and* back month.

    Raises RuntimeError if no matching contracts are found.
    """
    logger.info("Discovering contract chain for %s on %s ...", symbol, exchange)

    base = Future(symbol, exchange=exchange)
    base.includeExpired = True

    try:
        details = ib.reqContractDetails(base)
    except Exception as exc:
        raise RuntimeError(
            f"Failed to request contract details for {symbol} on {exchange}: {exc}"
        ) from exc

    if not details:
        raise RuntimeError(
            f"No contracts returned for {symbol} on {exchange}.  "
            "Verify symbol/exchange and that TWS is configured to show "
            "expired contracts (Account → Settings → Market Data → include expired)."
        )

    now = datetime.now()
    cutoff_start = now - timedelta(days=365 * years_back + 90)
    cutoff_end = now + timedelta(days=180)

    rows: list[dict] = []
    for d in details:
        c = d.contract
        exp_raw = c.lastTradeDateOrContractMonth

        # Normalise: YYYYMM → YYYYMM15 so strptime always has a day component
        if len(exp_raw) == 6:
            exp_raw = exp_raw + "15"
        try:
            expiry = datetime.strptime(exp_raw[:8], "%Y%m%d")
        except ValueError:
            logger.warning(
                "Skipping contract with unparseable expiry '%s'", exp_raw
            )
            continue

        if cutoff_start <= expiry <= cutoff_end:
            c.includeExpired = True
            rows.append({"expiry": expiry, "contract": c})

    if not rows:
        raise RuntimeError(
            f"After date filtering no contracts found for {symbol} "
            f"in window [{cutoff_start.date()} – {cutoff_end.date()}].  "
            "Try increasing --years or check symbol/exchange."
        )

    chain = (
        pd.DataFrame(rows)
        .sort_values("expiry")
        .reset_index(drop=True)
    )
    logger.info("Found %d contracts in discovery window.", len(chain))
    return chain


async def get_contract_chain_async(
    ib: IB,
    symbol: str,
    exchange: str,
    years_back: int = 3,
) -> pd.DataFrame:
    """Async version of :func:`get_contract_chain` for use inside a running event loop.

    Uses ``ib.reqContractDetailsAsync`` so it can be awaited without blocking
    the asyncio event loop that ``ib_insync`` is already running on.
    """
    logger.info("Discovering contract chain for %s on %s ...", symbol, exchange)

    base = Future(symbol, exchange=exchange)
    base.includeExpired = True

    try:
        details = await ib.reqContractDetailsAsync(base)
    except Exception as exc:
        raise RuntimeError(
            f"Failed to request contract details for {symbol} on {exchange}: {exc}"
        ) from exc

    if not details:
        raise RuntimeError(
            f"No contracts returned for {symbol} on {exchange}.  "
            "Verify symbol/exchange and that TWS is configured to show "
            "expired contracts (Account → Settings → Market Data → include expired)."
        )

    now = datetime.now()
    cutoff_start = now - timedelta(days=365 * years_back + 90)
    cutoff_end = now + timedelta(days=180)

    rows: list[dict] = []
    for d in details:
        c = d.contract
        exp_raw = c.lastTradeDateOrContractMonth

        if len(exp_raw) == 6:
            exp_raw = exp_raw + "15"
        try:
            expiry = datetime.strptime(exp_raw[:8], "%Y%m%d")
        except ValueError:
            logger.warning(
                "Skipping contract with unparseable expiry '%s'", exp_raw
            )
            continue

        if cutoff_start <= expiry <= cutoff_end:
            c.includeExpired = True
            rows.append({"expiry": expiry, "contract": c})

    if not rows:
        raise RuntimeError(
            f"After date filtering no contracts found for {symbol} "
            f"in window [{cutoff_start.date()} – {cutoff_end.date()}].  "
            "Try increasing --years or check symbol/exchange."
        )

    chain = (
        pd.DataFrame(rows)
        .sort_values("expiry")
        .reset_index(drop=True)
    )
    logger.info("Found %d contracts in discovery window.", len(chain))
    return chain
