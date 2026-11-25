"""Read-only counts for doc/paper/audit_and_candidate.md (T-A paper-trading audit).

Reads the reviewed roll-v2 corrected_v3 decision audits and the continuous_20261105
price build. Writes nothing except to stdout (JSON). No src/** code is imported or edited.

Usage:
  python scripts/paper/audit_counts.py \
    --audit-dir C:/Users/25408/orca/workspaces/commodities_statistical_arb/roll-v2-backtest/data/future/backtest/roll_v2_20261112/comparison/corrected_v3 \
    --prices-dir "C:/CU/IEOR 4511/pdf14_collection_work/continuous_20261105"
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

EVAL_START, EVAL_END = "2023-11-20", "2026-04-10"
PAIRS = {"CBCSC": ("CB", "CSC"), "CSCZO": ("CSC", "ZO")}
MULT = {"CB": 200.0, "CSC": 20000.0, "ZO": 50.0}
VARIANTS = ["v1_control", "variant_1_causal_forward_index", "variant_2_delayed_volume_roll"]
ENTRY_Z, EXIT_Z, MAX_HL = 2.0, 0.5, 15.0


def raw(prices: Path, sym: str) -> pd.DataFrame:
    d = pd.read_csv(prices / f"{sym}_unadjusted.csv", parse_dates=["date"])
    d = d[d.date.dt.day_of_week < 5]
    return d.set_index("date")


def volume_stats(d: pd.DataFrame) -> dict:
    ev = d.loc[EVAL_START:EVAL_END]
    last = d.tail(60)
    out = {}
    for name, x in (("eval", ev), ("last60", last)):
        v = x.volume
        out[name] = dict(n=int(len(v)), median=float(v.median()), p10=float(v.quantile(0.1)),
                         min=float(v.min()), share_lt_10=float((v < 10).mean()),
                         share_lt_20=float((v < 20).mean()))
    out["last_bar"] = dict(date=str(d.index[-1].date()), symbol=str(d.raw_symbol.iloc[-1]),
                           close=float(d.close.iloc[-1]), volume=float(d.volume.iloc[-1]))
    return out


def roll_stats(prices: Path) -> dict:
    rs = pd.read_csv(prices / "roll_schedule.csv", parse_dates=["roll_date"])
    rs = rs[(rs.series == "front") & (rs.roll_date >= EVAL_START) & (rs.roll_date <= EVAL_END)]
    years = (pd.Timestamp(EVAL_END) - pd.Timestamp(EVAL_START)).days / 365.25
    out = {}
    for sym, g in rs.groupby("symbol"):
        gaps = g.roll_date.sort_values().diff().dt.days.dropna()
        out[sym] = dict(front_rolls=int(len(g)), per_year=len(g) / years,
                        median_days_between=float(gaps.median()) if len(gaps) else None,
                        reasons=g.reason.value_counts().to_dict())
    return out


def calendar_mismatch(prices: Path, a: str, b: str) -> dict:
    da = set(raw(prices, a).loc[EVAL_START:EVAL_END].index)
    db = set(raw(prices, b).loc[EVAL_START:EVAL_END].index)
    return dict(only_a=len(da - db), only_b=len(db - da), common=len(da & db))


def guard_counts(audit: pd.DataFrame) -> dict:
    a = audit.copy()
    years = (pd.Timestamp(EVAL_END) - pd.Timestamp(EVAL_START)).days / 365.25
    ev = a[(a.date >= EVAL_START) & a.z.notna()]
    cand = a[a.candidate.notna() & (a.candidate != "")]
    flat = cand[cand.in_position_before.astype(str) != "True"]
    blocked = flat[~flat.outcome.isin(["long_spread", "short_spread"])]
    jo = blocked[blocked.outcome == "johansen_reject"]
    # what the next guard would have been had Johansen been relaxed (only HL-too-slow is
    # observable from the audit; halflife NaN = not reverting or insufficient data)
    jo_next = dict(
        hl_too_slow=int((jo.halflife >= MAX_HL).sum()),
        hl_nan=int(jo.halflife.isna().sum()),
        hl_ok=int((jo.halflife < MAX_HL).sum()),
        # signals.py:183-198 skips a crossover whose z is already past the exit band
        crossover_past_exit=int((((jo.candidate == "short") & (jo.z <= EXIT_Z))
                                 | ((jo.candidate == "long") & (jo.z >= -EXIT_Z))).sum()),
    )
    return dict(
        decision_rows=int(len(a)),
        eval_rows_with_z=int(len(ev)),
        outcome_counts_all_rows=a.outcome.value_counts().to_dict(),
        candidate_crossings=int(len(cand)),
        candidate_crossings_while_holding=int(len(cand) - len(flat)),
        candidate_crossings_flat=int(len(flat)),
        entries=int(flat.outcome.isin(["long_spread", "short_spread"]).sum()),
        blocked_flat_by_first_guard=blocked.outcome.value_counts().to_dict(),
        johansen_blocked_next_guard=jo_next,
        exits_by_reason={k: int((a.outcome == k).sum()) for k in ("exit", "stop_loss", "max_holding_period")},
        crossings_per_year=len(cand) / years,
        flat_crossings_per_year=len(flat) / years,
        entries_per_year=float(flat.outcome.isin(["long_spread", "short_spread"]).sum()) / years,
        johansen_pass_share_eval_rows=float(ev.johansen_ok.astype(str).eq("True").mean()),
        share_eval_rows_abs_z_gt_entry=float((ev.z.abs() > ENTRY_Z).mean()),
        blocked_dates=blocked[["date", "outcome", "z", "prev_z", "halflife"]].to_dict("records"),
    )


def latest(audit: pd.DataFrame, prices: Path, a: str, b: str) -> dict:
    last = audit[audit.z.notna()].iloc[-1]
    pa, pb = raw(prices, a), raw(prices, b)
    ra, rb = pa.close.iloc[-1], pb.close.iloc[-1]
    beta = float(last.beta)
    # dollar_neutral_qty ratio qty_b/qty_a = |beta| * (P_a*M_a)/(P_b*M_b), on RAW prices
    h = abs(beta) * ra * MULT[a] / (rb * MULT[b])
    tail = audit[audit.z.notna()].tail(20)[["date", "z", "johansen_ok", "halflife"]]
    return dict(date=str(last.date), z=float(last.z), prev_z=float(last.prev_z),
                abs_z_distance_to_entry=float(ENTRY_Z - abs(last.z)),
                johansen_ok=str(last.johansen_ok), halflife=None if pd.isna(last.halflife) else float(last.halflife),
                beta=beta, sigma=float(last.sigma), mu=float(last.mu),
                raw_close=dict(a=float(ra), b=float(rb), a_sym=str(pa.raw_symbol.iloc[-1]), b_sym=str(pb.raw_symbol.iloc[-1])),
                notional_per_contract=dict(a=float(ra * MULT[a]), b=float(rb * MULT[b])),
                hedge_contract_ratio_b_per_a=h,
                max_abs_z_last20=float(tail.z.abs().max()),
                last20=tail.to_dict("records"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audit-dir", required=True, type=Path)
    ap.add_argument("--prices-dir", required=True, type=Path)
    args = ap.parse_args()
    out: dict = {"volume": {s: volume_stats(raw(args.prices_dir, s)) for s in MULT},
                 "rolls": roll_stats(args.prices_dir),
                 "calendar": {p: calendar_mismatch(args.prices_dir, *legs) for p, legs in PAIRS.items()},
                 "guards": {}, "latest": {}}
    for v in VARIANTS:
        for p, legs in PAIRS.items():
            audit = pd.read_csv(args.audit_dir / v / p / "decision_audit.csv")
            out["guards"][f"{v}/{p}"] = guard_counts(audit)
            if v == "v1_control":
                out["latest"][p] = latest(audit, args.prices_dir, *legs)
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
