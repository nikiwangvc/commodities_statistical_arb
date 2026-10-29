"""CSV price loader → NautilusTrader Bar / CurrencyPair / FuturesContract objects.

Reuses the same CSV-reading logic as src/backtest/data_feed.py so both
back-testers share a consistent data pipeline.

Instrument types
----------------
* ``CurrencyPair``    — used for crypto and any asset with fractional sizing.
                        PnL = qty × price_change  (no multiplier).
* ``FuturesContract`` — used when a contract multiplier > 1 is present.
                        PnL = qty × price_change × multiplier, so the engine
                        correctly accounts for point value in USD.
"""
from __future__ import annotations

import os
from decimal import Decimal

import pandas as pd

from nautilus_trader.model.currencies import USD, Currency
from nautilus_trader.model.data import Bar, BarSpecification, BarType
from nautilus_trader.model.enums import AggregationSource, AssetClass, BarAggregation, CurrencyType, PriceType
from nautilus_trader.model.identifiers import InstrumentId, Symbol, Venue
from nautilus_trader.model.instruments import CurrencyPair, FuturesContract
from nautilus_trader.model.objects import Price, Quantity

VENUE_NAME: str = "SIM"
PRICE_PRECISION: int = 6   # decimal places for prices
SIZE_PREC: int = 8         # decimal places for quantities (must match bar volume precision)

# Pre-built zero-volume string matching SIZE_PREC (e.g. "0.00000000" for SIZE_PREC=8)
_VOL_ZERO: str = "0." + "0" * SIZE_PREC


# ────────────────────────────────────────────────────────────────── CSV read ──

def read_price_df(prices_dir: str, symbol: str) -> pd.DataFrame:
    """Read a price CSV into a normalised DataFrame with DatetimeIndex.

    Handles the two on-disk formats used in this project:
      - ``Date,Open,Close``  (uppercase, Date as index)
      - ``date,open,high,low,close`` (lowercase, date as column)

    Returns a DataFrame with columns: Open, High, Low, Close, Volume.
    """
    csv_path = os.path.join(prices_dir, f"{symbol}.csv")
    if not os.path.isfile(csv_path):
        raise FileNotFoundError(f"Price file not found: {csv_path}")

    raw = pd.read_csv(csv_path, nrows=0)

    if "Date" in raw.columns:
        df = pd.read_csv(csv_path, index_col="Date", parse_dates=True)
    elif "date" in raw.columns:
        df = pd.read_csv(csv_path, index_col="date", parse_dates=True)
        df.columns = [c.capitalize() for c in df.columns]
        df.index.name = "Date"
    else:
        df = pd.read_csv(csv_path, index_col=0, parse_dates=True)
        df.index.name = "Date"

    if hasattr(df.index, "tz") and df.index.tz is not None:
        df.index = df.index.tz_localize(None)

    df.index = pd.to_datetime(df.index).normalize()
    df = df.sort_index()
    df = df[~df.index.duplicated(keep="last")]

    if "Open" not in df.columns:
        df["Open"] = df["Close"]
    if "High" not in df.columns:
        df["High"] = df[["Open", "Close"]].max(axis=1)
    if "Low" not in df.columns:
        df["Low"] = df[["Open", "Close"]].min(axis=1)
    if "Volume" not in df.columns:
        df["Volume"] = 0.0

    return df[["Open", "High", "Low", "Close"]].dropna(subset=["Close"])


def align_pair(
    df_a: pd.DataFrame,
    df_b: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return both DataFrames restricted to their common date intersection."""
    common = df_a.index.intersection(df_b.index)
    return df_a.loc[common], df_b.loc[common]


def clamp_ohlc(df: pd.DataFrame) -> pd.DataFrame:
    """Enforce Low ≤ min(O,C) and High ≥ max(O,C) to satisfy NautilusTrader Bar validation.

    Should be called after any transform (e.g. np.exp on log prices) that may
    introduce floating-point rounding errors in the OHLC ordering.
    """
    df = df.copy()
    df["Low"]  = df[["Open", "High", "Low",  "Close"]].min(axis=1)
    df["High"] = df[["Open", "High", "Low",  "Close"]].max(axis=1)
    return df


# ────────────────────────────────────────────────────────── NautilusTrader ──

def make_bar_type(symbol: str, size_prec: int = SIZE_PREC, futures: bool = False) -> BarType:
    """Build a daily LAST BarType for *symbol* on the SIM venue.

    ``futures=True`` uses plain ``{symbol}.SIM`` instrument ID (FuturesContract);
    otherwise uses ``{symbol}/USD.SIM`` (CurrencyPair).
    """
    sym_id = Symbol(symbol) if futures else Symbol(f"{symbol}/USD")
    return BarType(
        instrument_id=InstrumentId(sym_id, Venue(VENUE_NAME)),
        bar_spec=BarSpecification(1, BarAggregation.DAY, PriceType.LAST),
        aggregation_source=AggregationSource.EXTERNAL,
    )


def create_futures_instrument(
    sym: str,
    multiplier: float,
    size_prec: int = 0,
    taker_fee: "Decimal | None" = None,
    maker_fee: "Decimal | None" = None,
) -> FuturesContract:
    """Create a FuturesContract instrument for *sym* on the SIM venue.

    NautilusTrader uses the ``multiplier`` field when computing PnL:
        PnL = qty_contracts × price_change × multiplier
    This is the correct formula for commodity/financial futures.

    Parameters
    ----------
    sym        : base symbol string, e.g. ``"CSC"``.
    multiplier : contract point value in USD, e.g. ``20000``.
    size_prec  : quantity decimal places (0 = whole contracts).
    taker_fee  : fee rate as fraction of notional (used by MakerTakerFeeModel).
    maker_fee  : fee rate as fraction of notional (used by MakerTakerFeeModel).
    """
    mult_int = int(multiplier)
    mult_str = str(mult_int) if float(mult_int) == multiplier else str(multiplier)
    tick_str = "0." + "0" * (PRICE_PRECISION - 1) + "1"
    # Set expiration far in the future so the contract is never treated as expired
    # by NautilusTrader's OrderMatchingEngine during backtesting.
    _EXPIRY_NS = int(pd.Timestamp("2099-12-31", tz="UTC").value)
    return FuturesContract(
        instrument_id  = InstrumentId(Symbol(sym), Venue(VENUE_NAME)),
        raw_symbol     = Symbol(sym),
        asset_class    = AssetClass.COMMODITY,
        currency       = USD,
        price_precision= PRICE_PRECISION,
        price_increment= Price.from_str(tick_str),
        multiplier     = Quantity.from_str(mult_str),
        lot_size       = Quantity.from_str("1"),
        underlying     = sym,
        activation_ns  = 0,
        expiration_ns  = _EXPIRY_NS,
        ts_event       = 0,
        ts_init        = 0,
        maker_fee      = maker_fee,
        taker_fee      = taker_fee,
    )


def create_instrument(
    sym: str,
    size_prec: int = SIZE_PREC,
    taker_fee: "Decimal | None" = None,
    maker_fee: "Decimal | None" = None,
) -> CurrencyPair:
    """Create a CurrencyPair instrument for *sym* on the SIM venue.

    Uses SIZE_PREC decimal places for quantities so fractional orders
    (crypto coins, mini-lot futures) are accepted by the matching engine.
    The base currency is a synthetic currency named after the symbol;
    the quote currency is always USD.

    Parameters
    ----------
    taker_fee : fee rate as fraction of notional (used by MakerTakerFeeModel).
    maker_fee : fee rate as fraction of notional (used by MakerTakerFeeModel).
    """
    base_ccy = Currency(
        sym,
        precision=size_prec,
        iso4217=0,
        name=sym,
        currency_type=CurrencyType.CRYPTO,
    )
    tick_str = "0." + "0" * (PRICE_PRECISION - 1) + "1"
    if size_prec <= 0:
        size_incr = "1"
    else:
        size_incr = "0." + "0" * (size_prec - 1) + "1"
    return CurrencyPair(
        instrument_id=InstrumentId(Symbol(f"{sym}/USD"), Venue(VENUE_NAME)),
        raw_symbol=Symbol(f"{sym}/USD"),
        base_currency=base_ccy,
        quote_currency=USD,
        price_precision=PRICE_PRECISION,
        size_precision=size_prec,
        price_increment=Price.from_str(tick_str),
        size_increment=Quantity.from_str(size_incr),
        lot_size=None,
        max_quantity=None,
        min_quantity=None,
        max_notional=None,
        min_notional=None,
        max_price=None,
        min_price=None,
        margin_init=None,
        margin_maint=None,
        maker_fee=maker_fee,
        taker_fee=taker_fee,
        ts_event=0,
        ts_init=0,
    )


def df_to_bars(df: pd.DataFrame, sym: str, size_prec: int = SIZE_PREC, futures: bool = False) -> list[Bar]:
    """Convert a price DataFrame to a chronologically sorted list of Bars.

    *sym* is the base symbol name (e.g. 'AAVE' or 'CSC').
    ``futures=True`` builds the bar type for a FuturesContract instrument
    (plain ``{sym}.SIM`` ID); otherwise uses the CurrencyPair ID ``{sym}/USD.SIM``.
    Timestamps are set to UTC midnight of each date (nanoseconds).
    Volume is set to zero (not used by the strategy).
    """
    bar_type = make_bar_type(sym, size_prec=size_prec, futures=futures)
    bars: list[Bar] = []

    if size_prec <= 0:
        vol_zero = "0"
    else:
        vol_zero = "0." + "0" * (size_prec)

    for date, row in df.iterrows():
        ts = int(pd.Timestamp(date, tz="UTC").value)

        o  = max(float(row["Open"]),  1e-10)
        h  = max(float(row["High"]),  1e-10)
        lo = max(float(row["Low"]),   1e-10)
        c  = max(float(row["Close"]), 1e-10)

        bar = Bar(
            bar_type=bar_type,
            open=Price.from_str(f"{o:.{PRICE_PRECISION}f}"),
            high=Price.from_str(f"{h:.{PRICE_PRECISION}f}"),
            low=Price.from_str(f"{lo:.{PRICE_PRECISION}f}"),
            close=Price.from_str(f"{c:.{PRICE_PRECISION}f}"),
            volume=Quantity.from_str(vol_zero),   # precision must match size_prec
            ts_event=ts,
            ts_init=ts,
        )
        bars.append(bar)

    return bars
