"""CT/ZO historical signal replay — no orders are submitted."""

import csv
from pathlib import Path

BASE = Path(__file__).resolve().parent
SOURCE = BASE.parent / "blackbird_pairs_engine" / "CT_ZO" / "native_outputs" / "timeseries.csv"
OUTPUT = BASE / "signal_replay.csv"

ENTRY_Z = 2.0
EXIT_Z = 0.5


def main():
    if not SOURCE.exists():
        raise FileNotFoundError(f"Missing backtest timeseries: {SOURCE}")

    with SOURCE.open(newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        columns = reader.fieldnames or []

    print("Available columns:", columns)

    def find_column(candidates):
        for col in columns:
            if col.lower().strip() in candidates:
                return col
        return None

    date_col = find_column({"date", "datetime", "timestamp"})
    z_col = find_column({"zscore", "z_score", "z-score", "z"})

    if date_col is None or z_col is None:
        print("Could not identify date/Z-score columns.")
        print("Please share the column names shown above.")
        return

    records = []
    previous_z = None

    for row in rows:
        try:
            z = float(row[z_col])
        except (ValueError, TypeError):
            continue

        signal = "NO_ENTRY"

        if previous_z is not None:
            if previous_z > ENTRY_Z and EXIT_Z < z < ENTRY_Z:
                signal = "SHORT_SPREAD_ENTRY"
            elif previous_z < -ENTRY_Z and -ENTRY_Z > z >= -ENTRY_Z:
                signal = "LONG_SPREAD_ENTRY"

        records.append({
            "date": row[date_col],
            "zscore": z,
            "entry_signal_candidate": signal
        })

        previous_z = z

    with OUTPUT.open("w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["date", "zscore", "entry_signal_candidate"]
        )
        writer.writeheader()
        writer.writerows(records)

    print(f"Processed observations: {len(records)}")
    print(f"Saved: {OUTPUT}")
    print("\nLast 5 records:")
    for record in records[-5:]:
        print(record)

    print("\nHISTORICAL REPLAY ONLY")
    print("These are candidate signals, not confirmed strategy trades.")
    print("No live market data or IBKR orders were used.")


if __name__ == "__main__":
    main()
