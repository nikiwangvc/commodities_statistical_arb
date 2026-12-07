"""Build the Bloomberg BDH workbook for the Monday terminal session.

One sheet per priority, so the core roots load first if a data limit is hit.
Each block holds one generic ticker: date, PX_SETTLE, PX_VOLUME, OPEN_INT,
FUT_CUR_GEN_TICKER. The loader (`bloomberg_loader.py`) reads the values
back by the ticker in each block header.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

START = "2019-01-01"
FIELDS = ["PX_SETTLE", "PX_VOLUME", "OPEN_INT", "FUT_CUR_GEN_TICKER"]
# root used in this project -> (Bloomberg generic prefix, tenors, note)
# Monthly-listed roots need about 8 tenors so near and next share 60+ days of history.
PRIORITY_1 = {
    "CB": ("UDA", 8, "CME cash-settled butter; prefix used in the team's earlier pull"),
    "CSC": ("CHE", 8, "CME cash-settled cheese; prefix used in the team's earlier pull"),
    "DC": ("DA", 8, "CME Class III milk; prefix used in the team's earlier pull"),
    "ZO": ("O ", 4, "CBOT oats; check with SECF if 'O 1 Comdty' fails"),
    "CL": ("CL", 8, "NYMEX WTI crude"),
    "HO": ("HO", 8, "NYMEX heating oil; prefix used in the team's earlier pull"),
}
PRIORITY_2 = {
    "ZC": ("C ", 4, "CBOT corn (Nour's example); not in the Databento set"),
    "CT": ("CT", 4, "ICE cotton; prefix used in the team's earlier pull"),
    "CC": ("CC", 4, "ICE cocoa; prefix used in the team's earlier pull"),
    "ZR": ("RR", 4, "CBOT rough rice; check with SECF"),
    "RS": ("RS", 4, "ICE canola (CAD); check with SECF"),
}
HEADER = Font(bold=True)
NOTE = PatternFill("solid", fgColor="FFF2CC")


def ticker(prefix, tenor):
    return f"{prefix}{tenor} Comdty"


def write_sheet(book, title, roots):
    sheet = book.create_sheet(title)
    sheet["A1"] = (f"{title}: BDH from {START} to today. Wait until no cell shows "
                   "'#N/A Requesting Data', then save a values-only copy (see README sheet).")
    sheet["A1"].font = HEADER
    column = 1
    for root, (prefix, tenors, _) in roots.items():
        for tenor in range(1, tenors + 1):
            name = ticker(prefix, tenor)
            sheet.cell(row=2, column=column, value=f"root={root}").font = HEADER
            sheet.cell(row=3, column=column, value=name).font = HEADER
            for offset, label in enumerate(["date", *FIELDS]):
                sheet.cell(row=4, column=column + offset, value=label).font = HEADER
            fields = ",".join(FIELDS)
            sheet.cell(row=5, column=column, value=(
                f'=BDH("{name}","{fields}","{START}","","Dir=V","Days=T","Fill=B","Dates=S")'))
            column += len(FIELDS) + 2  # data columns plus one blank separator


def readme(book):
    sheet = book.active
    sheet.title = "README"
    lines = [
        "p010 Bloomberg pull (Monday 2026-12-07)",
        "",
        "Steps at the terminal",
        "1. Open this workbook in Excel on the Bloomberg terminal and make sure the Bloomberg add-in is active.",
        "2. Check each ticker in the list below with SECF or by typing it (e.g. 'O 1 Comdty <GO>'). Fix any prefix in sheet row 3 AND in the formula in row 5.",
        "3. Bloomberg tab > Refresh Workbook (or Ctrl+Alt+R inside the sheet). P1_core first; P2_extra only if P1 loads fine.",
        "4. Wait until no cell shows '#N/A Requesting Data'. Spot-check: CL1 PX_SETTLE in early 2026 should be near the Databento close.",
        "5. Save a values-only copy: select all > Copy > Paste Special > Values, then Save As 'p010_bloomberg_values_20261207.xlsx'.",
        "6. Take the values-only file home (email it to yourself, OneDrive or USB). The formula file is useless off the terminal.",
        "",
        "If a data limit message appears: keep what loaded, save values, and skip P2_extra.",
        "Optional, if time allows: add field 'FUT_NOTICE_FIRST' and 'LAST_TRADEABLE_DT' via BDP for each FUT_CUR_GEN_TICKER contract.",
        "",
        "Tickers",
    ]
    for row, text in enumerate(lines, 1):
        sheet.cell(row=row, column=1, value=text)
    sheet["A1"].font = Font(bold=True, size=14)
    row = len(lines) + 1
    for label, group in (("P1_core", PRIORITY_1), ("P2_extra", PRIORITY_2)):
        for root, (prefix, tenors, note) in group.items():
            sheet.cell(row=row, column=1, value=label)
            sheet.cell(row=row, column=2, value=root)
            sheet.cell(row=row, column=3, value=f"{ticker(prefix, 1)} ... {ticker(prefix, tenors)}")
            sheet.cell(row=row, column=4, value=note).fill = NOTE if "SECF" in note else PatternFill()
            row += 1
    sheet.column_dimensions["A"].width = 14
    sheet.column_dimensions["C"].width = 32
    sheet.column_dimensions["D"].width = 70


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path,
                        default=Path(r"C:/CU/IEOR 4511/bloomberg_pull_20261207/p010_bloomberg_pull.xlsx"))
    parser.add_argument("--start", default=START, help="BDH start date, e.g. 2021-01-01 for a lighter pull")
    args = parser.parse_args(argv)
    globals()["START"] = args.start
    args.out.parent.mkdir(parents=True, exist_ok=True)
    book = Workbook()
    readme(book)
    write_sheet(book, "P1_core", PRIORITY_1)
    write_sheet(book, "P2_extra", PRIORITY_2)
    book.save(args.out)
    print(args.out)


if __name__ == "__main__":
    main()
