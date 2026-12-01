"""Download CT/ZO futures research data. No trading orders."""

from pathlib import Path
from datetime import datetime, timezone

import pandas as pd
import yfinance as yf

BASE = Path(__file__).resolve().parent
OUT = BASE / "market_data"
OUT.mkdir(parents=True, exist_ok=True)

SYMBOLS = {
    "CT": "CT=F",
    "ZO": "ZO=F",
}

def download_one(name, ticker):
    print(f"\nDownloading {name}: {ticker}")

    df = yf.download(
        ticker,
        start="2025-01-01",
        interval="1d",
        auto_adjust=False,
        progress=False,
        threads=False,
    )

    if df.empty:
        print(f"WARNING: No data returned for {name}")
        return None

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    df = df.reset_index()

    df.columns = [
        str(col).strip().lower().replace(" ", "_")
        for col in df.columns
    ]

    if "date" not in df.columns or "close" not in df.columns:
        raise ValueError(f"Unexpected columns: {df.columns.tolist()}")

    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    df = df.dropna(subset=["close"])
    df = df.sort_values("date").drop_duplicates("date")

    df["symbol"] = name
    df["source_ticker"] = ticker
    df["downloaded_at_utc"] = datetime.now(timezone.utc).isoformat()

    path = OUT / f"{name}_yahoo_daily.csv"
    df.to_csv(path, index=False)

    print(f"Rows: {len(df)}")
    print(f"First date: {df['date'].iloc[0]}")
    print(f"Last date:  {df['date'].iloc[-1]}")
    print(f"Saved: {path}")

    return df

def main():
    results = {}

    for name, ticker in SYMBOLS.items():
        try:
            results[name] = download_one(name, ticker)
        except Exception as e:
            print(f"ERROR downloading {name}: {e}")
            results[name] = None

    if all(df is not None for df in results.values()):
        ct = results["CT"][["date", "close"]].rename(
            columns={"close": "ct_close"}
        )
        zo = results["ZO"][["date", "close"]].rename(
            columns={"close": "zo_close"}
        )

        aligned = pd.merge(ct, zo, on="date", how="inner")
        aligned = aligned.sort_values("date")

        output = OUT / "CT_ZO_aligned.csv"
        aligned.to_csv(output, index=False)

        print("\n=== CT/ZO DATA SUMMARY ===")
        print("Aligned days:", len(aligned))
        if not aligned.empty:
            print("First aligned date:", aligned["date"].iloc[0])
            print("Last aligned date:", aligned["date"].iloc[-1])
        print("Saved:", output)

        print("\nRESEARCH DATA ONLY")
        print("Continuous futures may contain roll distortions.")
        print("No signals or IBKR orders were submitted.")

if __name__ == "__main__":
    main()
