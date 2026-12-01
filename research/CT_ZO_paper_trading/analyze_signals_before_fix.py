"""CT/ZO rolling signal diagnostic. No trading orders."""

from pathlib import Path
import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent
DATA = BASE / "market_data" / "CT_ZO_aligned.csv"
OUTPUT = BASE / "signal_diagnostics.csv"

WINDOW = 200
ENTRY_Z = 2.0
EXIT_Z = 0.5
JUMP_THRESHOLD = 0.10
FILTER_DAYS = 5

df = pd.read_csv(DATA, parse_dates=["date"])
df = df.sort_values("date").reset_index(drop=True)

a = df["ct_close"].astype(float).to_numpy()
b = df["zo_close"].astype(float).to_numpy()

# Mark large daily moves as potential data/roll events.
df["ct_return"] = df["ct_close"].pct_change()
df["zo_return"] = df["zo_close"].pct_change()

jump = (
    (df["ct_return"].abs() > JUMP_THRESHOLD) |
    (df["zo_return"].abs() > JUMP_THRESHOLD)
).fillna(False)

df["large_jump"] = jump

blocked = np.zeros(len(df), dtype=bool)

for i in np.flatnonzero(jump.to_numpy()):
    blocked[i:min(i + FILTER_DAYS + 1, len(df))] = True

df["jump_filter"] = blocked

betas = np.full(len(df), np.nan)
zscores = np.full(len(df), np.nan)

for i in range(WINDOW, len(df)):
    # Fit using only observations before day i.
    x_train = b[i-WINDOW:i]
    y_train = a[i-WINDOW:i]

    if not (
        np.isfinite(x_train).all()
        and np.isfinite(y_train).all()
        and np.isfinite(a[i])
        and np.isfinite(b[i])
    ):
        continue

    x = np.column_stack([np.ones(WINDOW), x_train])
    intercept, beta = np.linalg.lstsq(
        x, y_train, rcond=None
    )[0]

    residuals = y_train - (intercept + beta * x_train)
    sigma = np.std(residuals, ddof=1)

    if sigma <= 0:
        continue

    current_spread = a[i] - (intercept + beta * b[i])
    z = (current_spread - residuals.mean()) / sigma

    betas[i] = beta
    zscores[i] = z

df["hedge_ratio"] = betas
df["zscore"] = zscores

signals = ["NO_ENTRY"] * len(df)

for i in range(WINDOW + 1, len(df)):
    prev_z = zscores[i-1]
    z = zscores[i]

    if not (np.isfinite(prev_z) and np.isfinite(z)):
        continue

    if prev_z > ENTRY_Z and EXIT_Z < z < ENTRY_Z:
        signals[i] = "SHORT_CANDIDATE"
    elif prev_z < -ENTRY_Z and -ENTRY_Z > z >= -ENTRY_Z:
        signals[i] = "LONG_CANDIDATE"

df["candidate_signal"] = signals
df["filtered_signal"] = [
    "BLOCKED_JUMP" if blocked[i] and s != "NO_ENTRY" else s
    for i, s in enumerate(signals)
]

df.to_csv(OUTPUT, index=False)

candidates = df[df["candidate_signal"] != "NO_ENTRY"]
blocked_candidates = candidates[candidates["jump_filter"]]

print("\n=== CT/ZO SIGNAL DIAGNOSTICS ===")
print("Total observations:", len(df))
print("Signal observations:", int(df["zscore"].notna().sum()))
print("Large-jump days:", int(jump.sum()))
print("Entry candidates:", len(candidates))
print("Candidates blocked by jump filter:", len(blocked_candidates))

print("\n=== LARGE-JUMP DATES ===")
print(df.loc[jump, ["date", "ct_return", "zo_return"]].to_string(index=False))

print("\n=== LAST 10 SIGNALS ===")
print(df[[
    "date", "hedge_ratio", "zscore",
    "candidate_signal", "jump_filter"
]].tail(10).round(4).to_string(index=False))

print("\nSaved:", OUTPUT)
print("DIAGNOSTIC ONLY: Not the original WFA engine.")
print("No actual or simulated orders were submitted.")
