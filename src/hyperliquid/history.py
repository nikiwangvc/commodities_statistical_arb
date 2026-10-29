"""Hyperliquid REST history fetcher.

Fetches daily OHLCV candles via the public ``/info`` endpoint (no auth required).
Used at startup to warm up price buffers so beta can be estimated before the
first live bar arrives.

API reference
-------------
  POST https://api.hyperliquid.xyz/info
  Body: {"type": "candleSnapshot",
         "req": {"coin": "<SYMBOL>", "interval": "1d",
                 "startTime": <epoch_ms>, "endTime": <epoch_ms>}}

Response: list of candle dicts with keys t (open ms), T (close ms), o, h, l, c, v, s, n.
Only the most recent 5 000 candles are available; max 500 per request (paginated).
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Optional

import pandas as pd
import requests

log = logging.getLogger(__name__)

_INFO_URL    = "https://api.hyperliquid.xyz/info"
_TESTNET_URL = "https://api.hyperliquid-testnet.xyz/info"
_TIMEOUT_S   = 15
_MAX_BARS    = 5_000   # Hyperliquid hard limit for candle history


def fetch_daily_closes(
    symbol:    str,
    n_bars:    int,
    testnet:   bool = False,
    base_url:  Optional[str] = None,
) -> pd.DataFrame:
    """Return a DataFrame of daily close prices for *symbol*.

    Fetches up to ``n_bars`` daily candles going back from now, paginating
    automatically if the API caps a single response at 500 rows.

    Parameters
    ----------
    symbol:
        Hyperliquid perpetual coin name, e.g. ``"BTC"``, ``"ETH"``.
    n_bars:
        Number of daily bars to fetch.  Capped at 5 000 (API limit).
    testnet:
        Use the testnet endpoint when True.
    base_url:
        Override the base URL (useful for mocking in tests).

    Returns
    -------
    DataFrame with DatetimeIndex (UTC, date-only) and a single ``Close`` column,
    sorted ascending, duplicates removed, NaNs dropped.  Empty DataFrame on
    failure.
    """
    n_bars  = min(n_bars, _MAX_BARS)
    url     = base_url or (_TESTNET_URL if testnet else _INFO_URL)
    ms_per_day = 86_400_000

    # Request from (now - n_bars days) to now, adding one extra day as buffer.
    now_ms   = int(time.time() * 1000)
    start_ms = now_ms - (n_bars + 1) * ms_per_day

    rows: list[dict] = []
    page_start = start_ms

    while True:
        payload = {
            "type": "candleSnapshot",
            "req": {
                "coin":      symbol,
                "interval":  "1d",
                "startTime": page_start,
                "endTime":   now_ms,
            },
        }
        try:
            resp = requests.post(url, json=payload, timeout=_TIMEOUT_S)
            resp.raise_for_status()
            candles: list[dict] = resp.json()
        except requests.RequestException as exc:
            log.error("fetch_daily_closes(%s): HTTP error — %s", symbol, exc)
            break
        except ValueError as exc:
            log.error("fetch_daily_closes(%s): JSON parse error — %s", symbol, exc)
            break

        if not candles:
            break

        rows.extend(candles)

        # Paginate: if exactly 500 rows returned there may be more.
        if len(candles) < 500:
            break

        # Advance start to the last returned candle's open time + 1 ms.
        page_start = candles[-1]["t"] + 1
        if page_start >= now_ms:
            break

    if not rows:
        log.warning("fetch_daily_closes(%s): no candles returned.", symbol)
        return pd.DataFrame(columns=["Close"])

    df = pd.DataFrame(rows)
    # "t" is the bar open timestamp in ms; use it as the date index.
    df["date"] = pd.to_datetime(df["t"], unit="ms", utc=True).dt.normalize()
    df = df.set_index("date")
    df["Close"] = df["c"].astype(float)
    df = df[["Close"]].sort_index()
    df = df[~df.index.duplicated(keep="last")]
    df = df.dropna()

    # Drop the current (incomplete) bar — its "close" is the live intraday
    # price, not the final settled EOD close.
    today_utc = pd.Timestamp.utcnow().normalize()
    df = df[df.index < today_utc]

    # Trim to requested length.
    if len(df) > n_bars:
        df = df.iloc[-n_bars:]

    log.info(
        "fetch_daily_closes(%s): fetched %d bars  [%s → %s]",
        symbol, len(df),
        df.index[0].date() if len(df) else "—",
        df.index[-1].date() if len(df) else "—",
    )
    return df
