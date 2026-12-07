"""Read the values-only Bloomberg workbook into the dated-contract bar format.

Each generic ticker block carries FUT_CUR_GEN_TICKER, so every row maps to
a specific contract. Rows become one bar per (date, contract) with
close = PX_SETTLE. Expiration is proxied by the last date the contract is
seen as tenor 1 (the generic roll). That proxy is conservative for
calendar spreads because the roll filter already exits 20 days earlier.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

MONTHS = "FGHJKMNQUVXZ"
TICKS = {"CB": 0.025, "CSC": 0.001, "DC": 0.01, "ZO": 0.25, "CL": 0.01, "HO": 0.0001,
         "ZC": 0.25, "CT": 0.01, "CC": 1.0, "ZR": 0.005, "RS": 0.1}
# Bloomberg quotes HO in cents/gal; this project (Databento, POINT_VALUE) uses $/gal.
PRICE_SCALE = {"HO": 0.01}
CONTRACT = re.compile(r"^(?P<prefix>[A-Z ]+?)(?P<month>[FGHJKMNQUVXZ])(?P<year>\d{1,2})(?:\s+(?:Comdty))?$")


def contract_delivery(code, seen):
    """Delivery month of e.g. 'CLF6' or 'UDAZ21', picking the decade nearest the bar date."""
    match = CONTRACT.match(str(code).strip())
    if not match:
        return None
    month = MONTHS.index(match["month"]) + 1
    digits = match["year"]
    if len(digits) == 2:
        year = 2000 + int(digits)
    else:
        decade = seen.year - seen.year % 10
        year = min((decade - 10 + int(digits), decade + int(digits), decade + 10 + int(digits)),
                   key=lambda y: abs(y - seen.year - 0.5))
    return pd.Timestamp(year=year, month=month, day=1)


def excel_date(value):
    """Accept datetimes, ISO strings or Excel serial numbers (values-only pastes)."""
    if isinstance(value, (int, float)):
        return pd.Timestamp("1899-12-30") + pd.Timedelta(days=float(value))
    return pd.Timestamp(value).normalize()


def read_blocks(path):
    book = load_workbook(path, data_only=True, read_only=True)
    rows = []
    for sheet in book.worksheets:
        if sheet.title == "README":
            continue
        grid = list(sheet.iter_rows(values_only=True))
        if len(grid) < 5:
            continue
        roots, tickers, headers = grid[1], grid[2], grid[3]
        for col, label in enumerate(roots):
            if not (isinstance(label, str) and label.startswith("root=")):
                continue
            root = label.split("=", 1)[1]
            tenor = int(re.search(r"(\d+) Comdty", tickers[col])[1])
            names = [str(h) for h in headers[col:col + 5]]
            for values in grid[4:]:
                block = dict(zip(names, values[col:col + 5]))
                if block.get("date") is None or block.get("PX_SETTLE") in (None, "", "#N/A N/A"):
                    continue
                rows.append(dict(root=root, tenor=tenor, date=excel_date(block["date"]),
                                 close=float(block["PX_SETTLE"]),
                                 volume=float(block.get("PX_VOLUME") or 0),
                                 open_interest=block.get("OPEN_INT"),
                                 symbol=str(block.get("FUT_CUR_GEN_TICKER") or "").strip()))
    return pd.DataFrame(rows)


def load_bloomberg(path):
    raw = read_blocks(Path(path))
    raw = raw[raw.symbol != ""].sort_values(["root", "date", "tenor"])
    raw["delivery"] = [contract_delivery(s, d) for s, d in zip(raw.symbol, raw.date)]
    raw = raw.dropna(subset=["delivery"]).drop_duplicates(["date", "symbol"])
    front_last = raw[raw.tenor == 1].groupby("symbol").date.max()
    # A contract still front-month on the last date has not expired yet.
    front_last = front_last[front_last < raw.date.max()]
    raw["expiration"] = raw.symbol.map(front_last).fillna(raw.delivery + pd.offsets.MonthEnd(1))
    raw["close"] = raw.close * raw.root.map(PRICE_SCALE).fillna(1.0)
    raw["tick"] = raw.root.map(TICKS)
    return raw[["date", "symbol", "close", "volume", "root", "tick", "expiration", "delivery", "tenor"]]
