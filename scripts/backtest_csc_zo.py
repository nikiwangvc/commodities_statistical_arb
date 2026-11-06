from __future__ import annotations

from pathlib import Path
import json
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "future" / "my_pairs"
OUT = SOURCE / "csc_zo_prepared"
SYMBOLS = ("CSC", "ZO")
ROLL_BUFFER_DAYS = 7
MAX_MONTHS_AHEAD = 6

def prepare(symbol: str) -> tuple[pd.DataFrame, dict]:
    path = SOURCE / f"{symbol}_dated.csv.gz"
    if not path.exists():
        raise FileNotFoundError(f"Missing {path}")
    df = pd.read_csv(path)
    df["date"] = pd.to_datetime(df["ts_event"], utc=True).dt.normalize()
    df["expiry"] = pd.to_datetime(df["expiration"], utc=True)
    df["activation_dt"] = pd.to_datetime(df["activation"], utc=True)
    delivery = pd.to_datetime(df["delivery_month"])
    df["months_ahead"] = ((delivery.dt.year - df["date"].dt.year) * 12
                          + delivery.dt.month - df["date"].dt.month)
    df["valid"] = (
        df["basic_research_eligible"].eq(True)
        & df[["open", "high", "low", "close"]].notna().all(axis=1)
        & (df["volume"] > 0)
        & (df["activation_dt"] <= df["date"])
        & (df["expiry"] > df["date"] + pd.Timedelta(days=ROLL_BUFFER_DAYS))
        & df["months_ahead"].between(0, MAX_MONTHS_AHEAD)
    )
    eligible = df.loc[df.valid].sort_values(["date", "expiry", "raw_symbol"]).copy()
    if eligible.empty:
        raise ValueError(f"No eligible rows for {symbol}")


    chosen = []
    previous_symbol = None
    previous_expiry = None
    for date, day in eligible.groupby("date", sort=True):
        held = day.loc[day.raw_symbol.eq(previous_symbol)] if previous_symbol else day.iloc[0:0]
        if len(held):
            selected = held.iloc[0]
        else:
            available = day if previous_expiry is None else day.loc[day.expiry > previous_expiry]
            if available.empty:
                # Deliberately leave an unfilled day rather than silently roll backward.
                continue
            selected = available.iloc[0]
        previous_symbol, previous_expiry = selected.raw_symbol, selected.expiry
        chosen.append(selected)

    if not chosen:
        raise ValueError(f"No selected dates for {symbol}")
    result = pd.DataFrame(chosen).sort_values("date").reset_index(drop=True)
    result["roll"] = result.raw_symbol.ne(result.raw_symbol.shift())
    result.loc[0, "roll"] = False
    result["gap_calendar_days"] = result.date.diff().dt.days
    # Raw Databento prices are already scaled as observed; convert quotes to USD/unit.
    # CSC: USD/lb; ZO: US cents/bushel -> USD/bushel.
    scale = 1.0 if symbol == "CSC" else 0.01
    for col in ("open", "high", "low", "close"):
        result[f"{col}_usd_unit"] = result[col] * scale
    result["multiplier_usd_per_price_unit"] = result.unit_of_measure_qty.astype(float)
    result["contract_notional_usd"] = (result.close_usd_unit
                                       * result.multiplier_usd_per_price_unit)

# On a roll day find both old and new contract quotes ON THE SAME DATE.
    # If old quote not present, do not manufacture a roll adjustment.
    rows = []
    for i in result.index[result.roll]:
        cur = result.loc[i]
        old = result.loc[i - 1]
        old_today = df.loc[df.date.eq(cur.date) & df.raw_symbol.eq(old.raw_symbol)]
        new_today = df.loc[df.date.eq(cur.date) & df.raw_symbol.eq(cur.raw_symbol)]
        available = (len(old_today) == 1 and len(new_today) == 1
                     and pd.notna(old_today.iloc[0].close)
                     and pd.notna(new_today.iloc[0].close))
        gap = ((float(new_today.iloc[0].close) - float(old_today.iloc[0].close)) * scale
               if available else None)
        rows.append({"symbol": symbol, "date": cur.date.date().isoformat(),
                     "old_contract": old.raw_symbol, "new_contract": cur.raw_symbol,
                     "old_expiry": str(old.expiry), "new_expiry": str(cur.expiry),
                     "old_close_available_on_roll_date": bool(available),
                     "same_day_price_gap_usd_unit": gap})
    rolls = pd.DataFrame(rows, columns=["symbol", "date", "old_contract", "new_contract",
                                       "old_expiry", "new_expiry",
                                       "old_close_available_on_roll_date",
                                       "same_day_price_gap_usd_unit"])
    rolls.to_csv(OUT / f"{symbol}_rolls.csv", index=False)

    cols = ["date", "raw_symbol", "delivery_month", "expiration", "volume", "roll",
            "gap_calendar_days", "open_usd_unit", "high_usd_unit", "low_usd_unit",
            "close_usd_unit", "multiplier_usd_per_price_unit", "contract_notional_usd"]
    result[cols].to_csv(OUT / f"{symbol}_selected.csv", index=False)
    stats = {"original_days": int(df.date.nunique()),
             "eligible_days": int(eligible.date.nunique()),
             "selected_days": int(result.date.nunique()),
             "roll_count": int(result.roll.sum()),
             "backward_expiry_switches": int((result.expiry.diff().dt.days < 0).sum()),
             "rolls_without_same_day_old_quote": int((~rolls.old_close_available_on_roll_date).sum())}
    return result, stats

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    selected = {}
    statistics = {}
    for sym in SYMBOLS:
        selected[sym], statistics[sym] = prepare(sym)
    a = selected["CSC"]
    b = selected["ZO"]
    joined = a.merge(b, on="date", suffixes=("_CSC", "_ZO"))
    joined[["date", "raw_symbol_CSC", "raw_symbol_ZO",
            "close_usd_unit_CSC", "close_usd_unit_ZO",
            "contract_notional_usd_CSC", "contract_notional_usd_ZO",
            "roll_CSC", "roll_ZO"]].to_csv(OUT / "CSC_ZO_aligned.csv", index=False)
    statistics["aligned_days"] = len(joined)
    statistics["aligned_date_range"] = ([str(joined.date.min()), str(joined.date.max())]
                                        if not joined.empty else [])
    (OUT / "audit_summary.json").write_text(json.dumps(statistics, indent=2), encoding="utf-8")
    print(json.dumps(statistics, indent=2))
    print(f"\nSaved audits to {OUT}")
    print("NOTE: This is NOT a PnL backtest. The original engine treats a symbol")
    print("as a single synthetic contract; actual roll trades/fees must be modeled")
    print("before reporting Sharpe, return, drawdown or win rate.")


if __name__ == "__main__":
    main()
