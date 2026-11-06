"""Compare Pu Chen's Databento files (team data) with Mia's independent Databento download.

Checks every (date, contract) present in both for CL and HO, Jan 2023 - Apr 2026:
closing price and volume must be identical.   python3 -B refinements/compare_data.py
"""
import json, os
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RAW = os.path.join(ROOT, "data/future/raw/databento_pdf14")
FILES = {"CL": ("CL/definition_5b5eb7555305d81f.csv.gz", "CL/ohlcv-1d_a5504ada4a399f28.csv.gz"),
         "HO": ("HO/definition_d6b161c529bd2054.csv.gz", "HO/ohlcv-1d_17050ff459a39204.csv.gz")}
mine = pd.read_csv(os.path.join(HERE, "data/mia_databento_CL_HO_generic.csv"),
                   usecols=["date", "price", "volume", "commodity", "fut_cur_gen_ticker"])
out = {}
for root, (dfn, ofn) in FILES.items():
    d = pd.read_csv(os.path.join(RAW, dfn), usecols=["instrument_id", "raw_symbol", "instrument_class"]).drop_duplicates("instrument_id")
    o = pd.read_csv(os.path.join(RAW, ofn)).merge(d[d.instrument_class == "F"][["instrument_id", "raw_symbol"]], on="instrument_id")
    o["date"] = o.ts_event.str[:10]
    m = mine[(mine.commodity == root) & mine.price.notna() & (mine.price > 0)]
    j = m.merge(o[["date", "raw_symbol", "close", "volume"]], left_on=["date", "fut_cur_gen_ticker"],
                right_on=["date", "raw_symbol"], suffixes=("_mia", "_team"))
    j = j[(j.date >= "2023-01-01") & (j.date <= "2026-04-10")]
    out[root] = {"contract_days_compared": int(len(j)),
                 "close_identical_share": float(np.isclose(j.price, j.close, atol=1e-9).mean()),
                 "volume_identical_share": float((j.volume_mia == j.volume_team).mean()),
                 "max_abs_close_difference": float((j.price - j.close).abs().max())}
print(json.dumps(out, indent=2))
with open(os.path.join(HERE, "data_comparison.json"), "w") as f:
    json.dump(out, f, indent=2)
