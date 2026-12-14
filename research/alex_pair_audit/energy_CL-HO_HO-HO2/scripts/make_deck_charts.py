"""Slide-sized charts (no titles: the slide carries the headline). Usage: make_deck_charts.py <out_two_pairs> <dest>"""
import sys, pickle, pandas as pd, numpy as np
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt, matplotlib.dates as mdates
o, dest = sys.argv[1], sys.argv[2]
SURF, INK, INK2, GRID, C1, C2, C3 = '#fbfbf8', '#14213d', '#4a5568', '#dfe1dc', '#2a78d6', '#eb6834', '#1baf7a'
plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 18, 'axes.edgecolor': GRID, 'axes.labelcolor': INK2, 'xtick.color': INK2, 'ytick.color': INK2, 'text.color': INK,
                     'figure.facecolor': SURF, 'axes.facecolor': SURF, 'savefig.facecolor': SURF})
def style(ax):
    for s in ['top', 'right', 'left']: ax.spines[s].set_visible(False)
    ax.spines['bottom'].set_color(GRID); ax.grid(axis='y', color=GRID, lw=1.2); ax.set_axisbelow(True); ax.tick_params(length=0, pad=8)
    ax.xaxis.set_major_locator(mdates.YearLocator()); ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y'))
def eq(p):
    s = pd.read_csv(p + '/timeseries.csv', parse_dates=['date']).set_index('date').equity; return 100 * s / s.iloc[0]
# ---- chart A: account value, as delivered vs aligned
fig, axes = plt.subplots(1, 2, figsize=(16.64, 5.4), sharey=True)
labels = ['As delivered: leg B one day late', 'Both legs on the same day', 'Same day, true front / second roll']
for ax, pair, name in zip(axes, ['HO_HO2', 'CL_HO'], ['HO / HO2', 'CL / HO']):
    series = [eq(f'{o}/engine/repo_full_{pair}'), eq(f'{o}/engine_fixlag/repo_full_{pair}'), eq(f'{o}/engine_fixlag/ok_full_{pair}')]
    ends = []
    for s, c, l in zip(series, [C1, C2, C3], labels):
        ax.plot(s.index, s.values, color=c, lw=3.2, label=l, zorder=3); ends.append((float(s.iloc[-1]), c))
    pos = []
    for v, c in sorted(ends, key=lambda t: t[0]):
        y = v if not pos else max(v, pos[-1] + 11.0); pos.append(y)
        ax.annotate(f'{v - 100:+.0f}%', xy=(series[0].index[-1], v), xytext=(14, (y - v) * 2.6), textcoords='offset points', va='center', ha='left', fontsize=21, fontweight='bold', color=INK)
        ax.plot([series[0].index[-1]], [v], marker='o', ms=9, color=c, zorder=4, mec=SURF, mew=2)
    ax.axhline(100, color=INK2, lw=1.2, zorder=2); ax.set_title(name, loc='left', fontsize=21, color=INK, pad=12, fontweight='bold'); style(ax)
    ax.set_xlim(series[0].index[0], series[0].index[-1] + pd.Timedelta(days=260))
axes[0].set_ylabel('Account value (start = 100)')
h, l = axes[0].get_legend_handles_labels(); fig.legend(h, l, frameon=False, loc='upper left', bbox_to_anchor=(0.0, 1.0), ncol=3, fontsize=18, handlelength=1.6, columnspacing=2.2)
fig.tight_layout(rect=(0, 0, 1, 0.9)); fig.savefig(dest + '/deck_chart_lag.png', dpi=200); plt.close(fig)
# ---- chart B: the HO/HO2 spread the backtest sees vs a true roll
R = pickle.load(open(o + '/stitched.pkl', 'rb'))['HO']
rep = 100 * (np.log(R['repo_front'].close) - np.log(R['repo_back'].close)).dropna(); tru = 100 * (np.log(R['ok_front'].close) - np.log(R['ok_back'].close)).dropna()
rep = rep - rep.iloc[-1] + tru.reindex(rep.index).iloc[-1]
fig, ax = plt.subplots(figsize=(16.64, 5.4))
ax.plot(tru.index, tru.values, color=C2, lw=2.4, label='True front / second-month roll', zorder=3)
ax.plot(rep.index, rep.values, color=C1, lw=3.4, drawstyle='steps-post', label='Stitched data the backtest uses: flat, then a step at each contract switch', zorder=4)
ax.axhline(0, color=INK2, lw=1.2, zorder=2); style(ax); ax.set_ylabel('Gap between the two legs (%)')
ax.legend(frameon=False, loc='upper left', bbox_to_anchor=(0.0, 1.16), ncol=2, fontsize=18, handlelength=1.6, columnspacing=2.2)
fig.tight_layout(rect=(0, 0, 1, 0.98)); fig.savefig(dest + '/deck_chart_same_contract.png', dpi=200); plt.close(fig); print('ok')
