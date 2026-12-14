"""Chart for the energy-pairs slide. Usage: make_chart.py <outdir> <png>"""
import sys, pandas as pd, numpy as np
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
out, png = sys.argv[1], sys.argv[2]
R = pd.read_csv(f'{out}/energy_summary_all.csv')
BLUE, ORANGE, AQUA, GREY, DARK, SOFT = '#2a78d6', '#eb6834', '#1baf7a', '#9aa0a8', '#14213D', '#4A5568'
plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 15, 'axes.edgecolor': SOFT, 'axes.labelcolor': DARK, 'xtick.color': DARK, 'ytick.color': DARK})
fig, (ax, bx) = plt.subplots(1, 2, figsize=(16, 6.2), gridspec_kw={'width_ratios': [1.55, 1]})
fig.subplots_adjust(left=0.13, right=0.985, top=0.86, bottom=0.14, wspace=0.42)
pairs = ['CL_HO', 'CL_XB', 'HO_XB', 'CL_CO']
labels = {'CL_HO': 'CL / HO\ncrude, heating oil', 'CL_XB': 'CL / XB\ncrude, gasoline', 'HO_XB': 'HO / XB\nheating oil, gasoline', 'CL_CO': 'CL / CO\nWTI, Brent'}
tt = R[(R['mode'] == 'team_timing') & (R.johansen_filter == True)].set_index(['window', 'pair'])
y = np.arange(len(pairs)); h = 0.36
for k, (win, col, name) in enumerate([('report', BLUE, 'Nov 2023 to Feb 2026'), ('full', ORANGE, 'Oct 2020 to Feb 2026')]):
    vals = [tt.loc[(win, p), 'total_ret_pct'] for p in pairs]; n = [int(tt.loc[(win, p), 'n_trades']) for p in pairs]
    pos = y + (h / 2 if k == 0 else -h / 2)
    ax.barh(pos, vals, height=h, color=col, label=name)
    for yy, v, nn in zip(pos, vals, n):
        txt = f'{v:+.1f}%  ({nn} trade{"s" if nn != 1 else ""})'
        ax.text(v + (0.6 if v >= 0 else -0.6), yy, txt, va='center', ha='left' if v >= 0 else 'right', fontsize=12.5, color=DARK)
ax.plot([0, 0], [-0.6, len(pairs) - 0.4], color=SOFT, lw=1)
ax.set_yticks(y); ax.set_yticklabels([labels[p] for p in pairs], fontsize=13); ax.invert_yaxis()
ax.set_xlim(-34, 24); ax.set_xlabel('Total return, cointegration gate on, orders at the next close (%)')
ax.set_title('Four energy pairs on Nour\'s engine, legs on the same day', loc='left', fontsize=16, color=DARK, pad=14)
ax.legend(frameon=False, loc='lower right', fontsize=12, bbox_to_anchor=(1.0, 0.0))
for s in ['top', 'right']: ax.spines[s].set_visible(False)
# right panel: the lag artefact on CL/CO, full window, gate off
full = R[(R.window == 'full') & (R.johansen_filter == False) & (R.pair == 'CL_CO')].set_index('mode')
modes = [('as_delivered', 'As delivered\n(leg B one day late)', GREY), ('legs_aligned', 'Both legs\nsame day', BLUE), ('team_timing', 'Same day,\nfill next close', AQUA)]
vals = [full.loc[m, 'total_ret_pct'] for m, _, _ in modes]; n = [int(full.loc[m, 'n_trades']) for m, _, _ in modes]
bx.bar(range(3), vals, color=[c for _, _, c in modes], width=0.6)
for i, (v, nn) in enumerate(zip(vals, n)):
    bx.text(i, v + (3 if v >= 0 else -3), f'{v:+.0f}%\n{nn} trades', ha='center', va='bottom' if v >= 0 else 'top', fontsize=13, color=DARK)
bx.plot([-0.5, 2.5], [0, 0], color=SOFT, lw=1)
bx.set_xticks(range(3)); bx.set_xticklabels([l for _, l, _ in modes], fontsize=12); bx.set_ylim(-45, 135)
bx.set_ylabel('Total return (%)'); bx.set_title('WTI / Brent, gate off, Oct 2020 to Feb 2026', loc='left', fontsize=14.5, color=DARK, pad=14)
for s in ['top', 'right']: bx.spines[s].set_visible(False)
fig.savefig(png, dpi=150); print('saved', png)
