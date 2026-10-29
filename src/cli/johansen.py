"""
CLI: Run Johansen cointegration tests across the master universe.

Reads master_universe.json, loads adjusted price CSVs from data/prices/,
runs ADF (I(1) screening) and Johansen trace tests, then writes a timestamped
results CSV to data/johansen/.

Three sets of tests are executed:
  1. Intra-symbol  – Front (1) vs Back (2) for every symbol
  2. Inter-symbol  – All pairwise front-month combinations within each category
  3. Baskets       – Pre-defined multi-asset baskets (Soy Crush, Energy Crack)

Usage
-----
    python src/cli/johansen.py
    python src/cli/johansen.py --min-obs 150
"""

import argparse
import ast
import datetime
import itertools
import json
import sys
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Workspace path bootstrap
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from stats.johansen_calc import is_i1, run_johansen_test  # noqa: E402

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
CONFIG_DIR = ROOT / "src" / "config"

# ---------------------------------------------------------------------------
# Known multi-asset baskets
# (Phase-1 guide examples: Soy Crush = ZS/ZM/ZL, Energy Crack = CL/RB/HO)
# ---------------------------------------------------------------------------
BASKETS: dict = {
    "Soy_Crush": ["ZS", "ZM", "ZL"],
    "Energy_Crack": ["CL", "RB", "HO"],
}

# CSV column order for the output file
_OUTPUT_COLS = [
    "Category",
    "Pair_Basket",
    "Assets",
    "N_Obs",
    "Trace_Stat",
    "CV_99",
    "P_Value",
    "Cointegrated_99pct",
    "Max_Eigen_Stat",
    "Max_Eigen_CV_99",
    "Max_Eigen_Cointegrated",
    "Coint_Vector",
    "Alpha",
    "Half_Life_Days",
]


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run Johansen cointegration tests and write results to "
            "data/johansen/<timestamp>.csv."
        )
    )
    parser.add_argument(
        "--min-obs",
        type=int,
        default=100,
        metavar="N",
        help="Minimum overlapping observations required to run a test (default: 100)",
    )
    parser.add_argument(
        "--type",
        type=str,
        default="future",
        choices=["future", "crypto"],
        metavar="TYPE",
        help="Universe type: 'future' or 'crypto' (default: future). "
             "Reads src/config/universe_<type>.json.",
    )
    parser.add_argument(
        "--min-hl",
        type=float,
        default=0,
        metavar="DAYS",
        help="Minimum half-life in days for cointegrated pairs (default: 0). Only used when --filter-hl is set.",
    )
    parser.add_argument(
        "--max-hl",
        type=float,
        default=500.0,
        metavar="DAYS",
        help="Maximum half-life in days for cointegrated pairs (default: 500.0). Only used when --filter-hl is set.",
    )
    parser.add_argument(
        "--filter-hl",
        action="store_true",
        default=True,
        help="Apply half-life filter [--min-hl, --max-hl] to cointegrated pairs (default: on).",
    )
    parser.add_argument(
        "--cv-level",
        type=int,
        default=95,
        choices=[90, 95, 99],
        dest="cv_level",
        metavar="LEVEL",
        help="Significance level for Johansen is_cointegrated flag: 90, 95, or 99 (default: 95).",
    )
    return parser.parse_args()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_price(symbol: str, price_dir: Path) -> pd.Series:
    """Load adjusted close prices for *symbol*.

    Handles two on-disk formats:
      - Old (download_ib.py)   : Date as row index, 'Close' column (uppercase)
      - New (download_futures_continuous.py) : 'date' column, 'close' column (lowercase)
    """
    root = symbol.replace("=F", "")
    path = price_dir / f"{root}.csv"
    if not path.exists():
        return pd.Series(dtype=float, name=root)
    df = pd.read_csv(path)
    # Normalise column names to lowercase for uniform handling
    df.columns = [c.lower() for c in df.columns]
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"])
        df = df.set_index("date")
    else:
        df.index = pd.to_datetime(df.index)
    col = "close" if "close" in df.columns else df.columns[0]
    return df[col].rename(root)


def _build_row(
    category: str, label: str, assets: str, df: pd.DataFrame, result: dict
) -> dict:
    flag = "[COINT]" if result["is_cointegrated"] else "      "
    hl = result.get("half_life")
    hl_str = f"{hl:.1f}d" if hl is not None else "N/A"
    n_obs = len(df)
    print(
        f"  {flag} {label:<30s}  "
        f"n={n_obs:4d}  "
        f"trace={result['trace_stat']:7.2f}  cv99={result['cv_99']:6.2f}  "
        f"hl={hl_str}"
    )
    return {
        "Category": category,
        "Pair_Basket": label,
        "Assets": assets,
        "N_Obs": len(df),
        "Trace_Stat": result["trace_stat"],
        "CV_99": result["cv_99"],
        "P_Value": result["p_value"],
        "Cointegrated_99pct": result["is_cointegrated"],
        "Max_Eigen_Stat": result.get("max_eigen_stat"),
        "Max_Eigen_CV_99": result.get("max_eigen_cv_99"),
        "Max_Eigen_Cointegrated": result.get("max_eigen_cointegrated"),
        "Coint_Vector": str(result["coint_vector"]),
        "Alpha": result.get("alpha"),
        "Half_Life_Days": result.get("half_life"),
    }


def _run_pair(
    category: str, label: str, assets: str, df: pd.DataFrame, min_obs: int,
    cv_level: int = 99,
) -> Optional[dict]:
    """I(1) screening and Johansen test for a pre-aligned DataFrame.

    Raw prices are expected; np.log() is applied internally.
    """
    if len(df) < min_obs:
        print(f"  [SKIP] {label}: only {len(df)} overlapping obs (need {min_obs})")
        return None

    if (df <= 0).any().any():
        print(f"  [SKIP] {label}: non-positive prices (cannot log-transform)")
        return None
    log_df = np.log(df)

    for col in log_df.columns:
        if not is_i1(log_df[col]):
            print(f"  [SKIP] {label}: log({col}) is not I(1)")
            return None

    result = run_johansen_test(log_df, log_prices=False, cv_level=cv_level)
    if not result or "error" in result:
        print(f"  [FAIL] {label}: {result.get('error', 'unknown error') if result else 'no result'}")
        return None

    return _build_row(category, label, assets, df, result)


# ---------------------------------------------------------------------------
# Test suites
# ---------------------------------------------------------------------------

def run_intra_symbol_tests(
    universe: dict, min_obs: int, price_dir: Path, is_future: bool = False,
    cv_level: int = 99,
) -> list:
    """
    Intra-symbol front-vs-back tests.

    When *is_future* is True, each symbol has a front-month file ({SYM}.csv)
    and an optional back-month file ({SYM}2.csv).  Runs a Johansen test on
    the front/back pair for every symbol where both files exist.
    Symbols with no back-month file are silently skipped.

    When *is_future* is False this is a no-op (crypto has only one series).
    """
    if not is_future:
        print("\n[Intra-symbol: skipped – single continuous series per asset]")
        return []

    rows = []
    print("\n[Intra-symbol: front vs back month]")

    for category, symbols in universe.items():
        for sym in symbols:
            back_sym = f"{sym}2"
            front = _load_price(sym,      price_dir)
            back  = _load_price(back_sym, price_dir)

            if back.empty:
                print(f"  [SKIP] {sym}: no back-month file ({back_sym}.csv)")
                continue

            df = pd.concat([front, back], axis=1, sort=False).dropna()
            label  = f"{sym} vs {back_sym}"
            assets = f"{sym},{back_sym}"
            row = _run_pair(category, label, assets, df, min_obs, cv_level)
            if row:
                rows.append(row)

    return rows


def run_inter_symbol_tests(
    universe: dict, min_obs: int, price_dir: Path, cv_level: int = 99,
) -> list:
    """
    Test all pairwise front-month combinations within each category.
    """
    rows = []

    for category, symbols in universe.items():
        if len(symbols) < 2:
            continue
        print(f"\n[Inter-symbol: {category}]")

        price_cache = {s: _load_price(s, price_dir) for s in symbols}

        for s1, s2 in itertools.combinations(symbols, 2):
            df = pd.concat([price_cache[s1], price_cache[s2]], axis=1, sort=False).dropna()
            r1 = s1.replace("=F", "")
            r2 = s2.replace("=F", "")
            label = f"{r1} vs {r2}"
            assets = f"{r1},{r2}"
            row = _run_pair(category, label, assets, df, min_obs, cv_level)
            if row:
                rows.append(row)

    return rows


def run_basket_tests(min_obs: int, price_dir: Path, cv_level: int = 99) -> list:
    """
    Test pre-defined multi-asset baskets (e.g. Soy Crush, Energy Crack).
    """
    rows = []
    print("\n[Baskets]")

    for basket_name, symbols in BASKETS.items():
        series = [_load_price(s, price_dir) for s in symbols]
        df = pd.concat(series, axis=1, sort=False).dropna()
        label = basket_name
        assets = ",".join(symbols)
        row = _run_pair("Basket", label, assets, df, min_obs, cv_level)
        if row:
            rows.append(row)

    return rows


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    args = _parse_args()

    johansen_dir = ROOT / "data" / args.type / "johansen"
    price_dir = ROOT / "data" / args.type / "prices"

    config_path = CONFIG_DIR / f"universe_{args.type}.json"
    if not config_path.exists():
        print(f"[ERROR] Universe file not found: {config_path}")
        sys.exit(1)

    with open(config_path, "r") as fh:
        raw_universe = json.load(fh)

    # Build lookups of symbol -> multiplier and symbol -> exchange
    uni_map: dict = {}
    uni_exchange: dict = {}
    if isinstance(raw_universe, list):
        for entry in raw_universe:
            if isinstance(entry, dict) and "symbol" in entry:
                uni_map[entry["symbol"]] = float(entry.get("multiplier", 1.0))
                if "exchange" in entry:
                    uni_exchange[entry["symbol"]] = entry["exchange"]
            elif isinstance(entry, str):
                uni_map[entry] = 1.0
    elif isinstance(raw_universe, dict):
        for cat, entries in raw_universe.items():
            for e in entries:
                if isinstance(e, dict) and "symbol" in e:
                    uni_map[e["symbol"]] = float(e.get("multiplier", 1.0))
                    if "exchange" in e:
                        uni_exchange[e["symbol"]] = e["exchange"]
                elif isinstance(e, str):
                    uni_map[e] = 1.0

    # Normalise universe to {category: [symbol, ...]} regardless of whether
    # the JSON is a flat list (new format) or a dict mapping categories (old formats).
    if isinstance(raw_universe, list):
        normalised: dict = {}
        for entry in raw_universe:
            cat = entry.get("category", "Unknown") if isinstance(entry, dict) else "Unknown"
            sym = entry["symbol"] if isinstance(entry, dict) else entry
            normalised.setdefault(cat, []).append(sym)
        universe = normalised
    else:
        universe = {
            cat: [e["symbol"] if isinstance(e, dict) else e for e in entries]
            for cat, entries in raw_universe.items()
        }

    johansen_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("Phase-1 Johansen cointegration test")
    print(f"Minimum observations per test : {args.min_obs}")
    print(f"Significance level            : {args.cv_level}%")
    print("Price mode                    : raw (np.log applied internally)")
    if args.filter_hl:
        print(f"Half-life filter              : [{args.min_hl:.1f}, {args.max_hl:.1f}] days")
    else:
        print("Half-life filter              : off")
    print("=" * 60)

    all_rows: list = []
    all_rows.extend(run_intra_symbol_tests(
        universe, args.min_obs, price_dir, is_future=(args.type == "future"),
        cv_level=args.cv_level,
    ))
    all_rows.extend(run_inter_symbol_tests(
        universe, args.min_obs, price_dir, cv_level=args.cv_level,
    ))

    if not all_rows:
        print("\nNo results to write – run download.py first.")
        return

    # ------------------------------------------------------------------
    # Write results
    # ------------------------------------------------------------------
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = johansen_dir / f"johansen_{timestamp}.csv"

    results_df = pd.DataFrame(all_rows, columns=_OUTPUT_COLS)
    results_df.to_csv(out_path, index=False)

    n_total = len(results_df)
    n_coint = int(results_df["Cointegrated_99pct"].sum())

    print(f"\n{'='*60}")
    print(f"Results written to : {out_path}")
    print(f"Tests run          : {n_total}")
    print(f"Cointegrated ({args.cv_level}%) : {n_coint}")
    print(f"{'='*60}")

    coint_df = results_df[results_df["Cointegrated_99pct"]]
    if not coint_df.empty:
        # Filter 1: cointegrating vector must have mixed-sign elements
        def _has_mixed_sign(vec_repr) -> bool:
            try:
                vec = ast.literal_eval(vec_repr) if isinstance(vec_repr, str) else vec_repr
            except (ValueError, SyntaxError):
                return False
            try:
                vals = [float(x) for x in vec]
            except Exception:
                return False
            return any(x > 0 for x in vals) and any(x < 0 for x in vals)

        mixed_rows = [row for _, row in coint_df.iterrows() if _has_mixed_sign(row["Coint_Vector"])]

        if not mixed_rows:
            print("\nNo cointegrations with mixed-sign Coint_Vector found.")
        else:
            mixed_df = pd.DataFrame(mixed_rows)

            # Filter 2 (optional): half-life within [min_hl, max_hl] days
            if args.filter_hl:
                hl_mask = (
                    mixed_df["Half_Life_Days"].notna()
                    & (mixed_df["Half_Life_Days"] >= args.min_hl)
                    & (mixed_df["Half_Life_Days"] <= args.max_hl)
                )
                filtered_df = mixed_df[hl_mask]
                n_hl_skip = len(mixed_df) - len(filtered_df)
                if n_hl_skip:
                    print(f"\n  [{n_hl_skip} pair(s) removed by half-life filter "
                          f"{args.min_hl:.1f}\u2013{args.max_hl:.1f} days]")
                if filtered_df.empty:
                    print("\nNo pairs survived the half-life filter.")
                    return
            else:
                filtered_df = mixed_df

            # Filter 3: minimum overlapping bars (reuses --min-obs)
            n_obs_mask = filtered_df["N_Obs"] >= args.min_obs
            n_obs_skip = len(filtered_df) - int(n_obs_mask.sum())
            filtered_df = filtered_df[n_obs_mask]
            if n_obs_skip:
                print(f"\n  [{n_obs_skip} pair(s) removed by N_Obs filter (>={args.min_obs})]")
            if filtered_df.empty:
                print("\nNo pairs survived the N_Obs filter.")
                return


            hl_label = (
                f"HL [{args.min_hl:.1f}–{args.max_hl:.1f} days]"
                if args.filter_hl else "no HL filter"
            )
            print(f"\n=== Cointegrated Pairs / Baskets (mixed-sign vector, {hl_label}) ===")
            print(
                filtered_df[[
                    "Pair_Basket", "N_Obs", "Trace_Stat", "CV_99", "P_Value",
                    "Alpha", "Half_Life_Days", "Coint_Vector",
                ]].to_string(index=False)
            )

            # ------------------------------------------------------------------
            # Write filtered cointegrated pairs to lags JSON
            # ------------------------------------------------------------------
            lags: dict = {}
            for i, (_, row) in enumerate(filtered_df.iterrows(), start=1):
                assets = [a.strip() for a in row["Assets"].split(",")]
                try:
                    vector = ast.literal_eval(row["Coint_Vector"])
                except (ValueError, SyntaxError):
                    vector = row["Coint_Vector"]
                beta = abs(vector[1] / vector[0]) if len(vector) >= 2 and vector[0] != 0 else None
                lags[f"Lag{i}"] = {
                    "Assets": assets,
                    "Coint_Vector": vector,
                    "Beta": beta,
                    "Alpha": row["Alpha"],
                    "Half_Life_Days": row["Half_Life_Days"],
                }
                # Add multiplier(s) for futures (look up from universe), default 1.0
                def _lookup_multiplier(asset: str) -> float:
                    if args.type != "future":
                        return 1.0
                    if asset in uni_map:
                        return float(uni_map[asset])
                    base = asset.rstrip("0123456789")
                    if base and base in uni_map:
                        return float(uni_map[base])
                    return 1.0

                def _lookup_exchange(asset: str) -> Optional[str]:
                    if asset in uni_exchange:
                        return uni_exchange[asset]
                    base = asset.rstrip("0123456789")
                    if base and base in uni_exchange:
                        return uni_exchange[base]
                    return None

                multiples = [_lookup_multiplier(a) for a in assets]
                lags[f"Lag{i}"]["multiple"] = multiples
                if args.type == "future" and len(assets) >= 2:
                    ex_a = _lookup_exchange(assets[0])
                    ex_b = _lookup_exchange(assets[1])
                    if ex_a:
                        lags[f"Lag{i}"]["exchange_a"] = ex_a
                    if ex_b:
                        lags[f"Lag{i}"]["exchange_b"] = ex_b
            lags_path = CONFIG_DIR / f"lags_{args.type}.json"
            with open(lags_path, "w") as fh:
                json.dump(lags, fh, indent=4)
            print(f"Lags written to    : {lags_path}")


if __name__ == "__main__":
    main()
