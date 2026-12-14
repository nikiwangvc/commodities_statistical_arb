"""Slide-sized charts for CT/ZO and ZO/ZR (no titles: the slide carries the headline).
Inputs: results_summary.csv and entries_size_vs_volume.csv written by analyze.py.
Usage: make_deck_charts_oats.py <work2_out> <dest>"""
import sys, pandas as pd, numpy as np
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
o, dest = sys.argv[1], sys.argv[2]
SURF, INK, INK2, GRID, C1, C2, C3, GREY = '#fbfbf8', '#14213d', '#4a5568', '#dfe1dc', '#2a78d6', '#eb6834', '#1baf7a', '#9aa0a8'
plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 18, 'axes.edgecolor': GRID, 'axes.labelcolor': INK2, 'xtick.color': INK2, 'ytick.color': INK2, 'text.color': INK,
                     'figure.facecolor': SURF, 'axes.facecolor': SURF, 'savefig.facecolor': SURF})
R = pd.read_csv(o + '/results_summary.csv').set_index('run')
NOUR = {'CT_ZO': (3.2, 4), 'ZO_ZR': (4.6, 3)}   # doc/Portfolio Strategy Performance Report.pdf, section 3
MODES = [('as_delivered', 'as delivered', C1), ('legs_aligned', 'same day', C2), ('team_timing', 'next close', C3)]
# ---- chart C: total return of the six runs per pair against the report
fig, axes = plt.subplots(1, 2, figsize=(16.64, 5.4), sharey=True, gridspec_kw={'wspace': 0.06})
rows = [("Nour’s report", None, None, GREY)] + [(f'Gate {g} · {lab}', m, g, c) for g in ['on', 'off'] for m, lab, c in MODES]
ypos = [0, 1.25, 2.25, 3.25, 4.5, 5.5, 6.5]
for ax, pair, name in zip(axes, ['CT_ZO', 'ZO_ZR'], ['CT / ZO   cotton against oats', 'ZO / ZR   oats against rough rice']):
    for (label, m, g, c), y in zip(rows, ypos):
        if m is None: v, n = NOUR[pair]
        else: r = R.loc[f'{m}_filter_{g}_{pair}']; v, n = r.total_ret_pct, int(r.trades)
        ax.barh(y, v, height=0.5, color=c, zorder=3, lw=0)
        txt = (f'{v:+.1f}%'.replace('-', '−')) + f'  ·  {n} trade' + ('' if n == 1 else 's')
        # value at the tip for gains; for losses, on the empty side of the zero line
        ax.annotate(txt, xy=(max(v, 0), y), xytext=(10, 0), textcoords='offset points', va='center', ha='left', fontsize=18, color=INK, fontweight='bold' if m is None else 'normal')
    ax.axvline(0, color=INK2, lw=1.4, zorder=4); ax.set_xlim(-11, 18.5); ax.set_ylim(7.15, -0.6)
    for s in ['top', 'right', 'left']: ax.spines[s].set_visible(False)
    ax.spines['bottom'].set_color(GRID); ax.grid(axis='x', color=GRID, lw=1.2); ax.set_axisbelow(True); ax.tick_params(length=0, pad=8)
    ax.set_xticks([-10, -5, 0, 5, 10]); ax.set_xticklabels(['−10%', '−5%', '0', '+5%', '+10%'])
    ax.set_title(name, loc='left', fontsize=21, color=INK, pad=12, fontweight='bold'); ax.set_xlabel('Total return, 20 Nov 2023 to 10 Apr 2026')
axes[0].set_yticks(ypos); axes[0].set_yticklabels([r[0] for r in rows], fontsize=18, color=INK)
fig.subplots_adjust(left=0.185, right=0.995, top=0.9, bottom=0.2); fig.savefig(dest + '/deck_chart_oats_results.png', dpi=200); plt.close(fig)
# ---- chart D: oats order against the day's volume in the front oats contract (runs filled at the next close, gate off)
E = pd.read_csv(o + '/entries_size_vs_volume.csv'); E = E[(E['mode'] == 'team_timing') & (E['filter'] == 'off')].copy()
E['oats_qty'] = np.where(E.pair == 'CT_ZO', E.qty_b, E.qty_a); E['vol'] = np.where(E.pair == 'CT_ZO', E.front_vol_b, E.front_vol_a); E['share'] = 100 * E.oats_qty / E.vol
E['d'] = pd.to_datetime(E.px_date)
fig, axes = plt.subplots(1, 2, figsize=(16.64, 5.4), sharey=True, gridspec_kw={'width_ratios': [8, 10], 'wspace': 0.05})
for ax, pair, name in zip(axes, ['CT_ZO', 'ZO_ZR'], ['Entries of CT / ZO', 'Entries of ZO / ZR']):
    x = E[E.pair == pair].sort_values('d').reset_index(drop=True)
    ax.bar(x.index, x.share, width=0.32, color=C3, zorder=3, lw=0)
    for i, r in x.iterrows():
        if r.share > 100:
            ax.annotate(f'{int(r.oats_qty)} ordered\n{int(r.vol)} traded', xy=(i, r.share), xytext=(0, 8), textcoords='offset points', ha='center', va='bottom', fontsize=16, color=INK, linespacing=1.15)
    ax.axhline(100, color=INK, lw=1.6, ls=(0, (6, 4)), zorder=4)
    ax.set_xticks(x.index); ax.set_xticklabels([d.strftime('%b\n%Y') for d in x.d], fontsize=16, linespacing=1.1)
    for s in ['top', 'right', 'left']: ax.spines[s].set_visible(False)
    ax.spines['bottom'].set_color(INK2); ax.grid(axis='y', color=GRID, lw=1.2); ax.set_axisbelow(True); ax.tick_params(length=0, pad=8)
    ax.set_xlim(-0.6, len(x) - 0.4); ax.set_ylim(0, 215); ax.set_yticks([0, 50, 100, 150, 200]); ax.set_yticklabels(['0', '50%', '100%', '150%', '200%'])
    ax.set_title(name, loc='left', fontsize=21, color=INK, pad=12, fontweight='bold')
axes[0].set_ylabel('Oats order, % of day’s volume')
axes[0].annotate('100% = the whole day’s volume', xy=(-0.5, 100), xytext=(0, 8), textcoords='offset points', ha='left', va='bottom', fontsize=17, color=INK)
fig.subplots_adjust(left=0.075, right=0.995, top=0.9, bottom=0.2); fig.savefig(dest + '/deck_chart_oats_volume.png', dpi=200); plt.close(fig)
print(E[['pair', 'px_date', 'oats_qty', 'vol', 'share']].round(1).to_string(index=False)); print('median share %.1f' % E.share.median(), 'n', len(E), '>50:', int((E.share > 50).sum()), '>100:', int((E.share > 100).sum()))
