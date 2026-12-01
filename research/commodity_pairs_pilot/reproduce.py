"""Rebuild the reported analyses offline and compare numeric results to shipped snapshots."""
from pathlib import Path
import os, subprocess, sys, shutil
import pandas as pd
R=Path(__file__).resolve().parent
env=dict(os.environ, OPENBLAS_NUM_THREADS="1")
tables=['reference/scores.csv','reference/forecasts.csv','november/summary.csv','november/fills.csv','november/equity.csv','november/signal_details.csv','november/decisions.csv','history/november.csv','history/past_scores.csv']
reference={p:pd.read_csv(R/p) for p in tables}
def run(path):
    subprocess.run([sys.executable,str(R/path)],cwd=R,check=True,env=env)
run('reference/audit.py')
run('november/replay.py')
run('november/verify.py')
shutil.copyfile(R/'november/market_history.csv',R/'history/fixed_history.csv')
run('history/test_windows.py')
for p,expected in reference.items():
    pd.testing.assert_frame_equal(pd.read_csv(R/p),expected,rtol=1e-7,atol=1e-9)
print('PASS: reproduced nine archived result tables, including November positions, fills, decisions and long-history scores.')
