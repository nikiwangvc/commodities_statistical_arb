"""Share of days on which the stitched "front" and "second" series hold the same contract, and how many
trades of the as-delivered runs were one contract on both legs from entry to exit.
Usage: same_contract_check.py <outdir with stitched.pkl and engine/> <dest csv>"""
import sys, pickle, pandas as pd
out, dest = sys.argv[1], sys.argv[2]
R = pickle.load(open(out + '/stitched.pkl', 'rb')); rows = []
for name, root in [('HO/HO2', 'HO'), ('CL/CL2', 'CL')]:
    j = R[root]['repo_front'].join(R[root]['repo_back'], lsuffix='_f', rsuffix='_b', how='inner'); same = j.contract_f == j.contract_b
    row = dict(series=name, days=len(j), same_contract_days=int(same.sum()), same_contract_pct=round(100 * same.mean(), 1), since_2023_11_20_pct=round(100 * same['2023-11-20':].mean(), 1))
    if root == 'HO':
        for win in ['full', 'nour']:
            t = pd.read_csv(f'{out}/engine/repo_{win}_HO_HO2/trades.csv'); s = [bool(same.loc[a:b].all()) for a, b in zip(t.entry_date, t.exit_date)]
            row[f'trades_{win}'] = len(t); row[f'trades_{win}_same_contract'] = int(sum(s))
    rows.append(row)
pd.DataFrame(rows).to_csv(dest, index=False); print(pd.DataFrame(rows).to_string(index=False))
