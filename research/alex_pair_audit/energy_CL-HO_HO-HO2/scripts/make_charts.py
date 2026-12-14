"""Two charts for the p010 homework.  Usage: make_charts.py <outdir>"""
import sys, pickle, pandas as pd, numpy as np
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
out = sys.argv[1]
SURF, INK, INK2, GRID = '#fcfcfb', '#0b0b0b', '#52514e', '#e4e3df'
C1, C2, C3 = '#2a78d6', '#eb6834', '#1baf7a'
plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 10, 'axes.edgecolor': GRID, 'axes.labelcolor': INK2, 'xtick.color': INK2, 'ytick.color': INK2,
                     'text.color': INK, 'figure.facecolor': SURF, 'axes.facecolor': SURF, 'savefig.facecolor': SURF})
def style(ax):
    for s in ['top', 'right', 'left']: ax.spines[s].set_visible(False)
    ax.spines['bottom'].set_color(GRID); ax.grid(axis='y', color=GRID, lw=0.8); ax.set_axisbelow(True); ax.tick_params(length=0)

# ---------- chart 1: which contract sits in the "front-month" series
R = pickle.load(open(out + '/stitched.pkl', 'rb'))
fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.0), sharey=True)
for ax, root, name in zip(axes, ['HO', 'CL'], ['Heating oil (HO)', 'Crude oil (CL)']):
    a = R[root]['repo_front']['rank'].value_counts(normalize=True).reindex(range(1, 7), fill_value=0) * 100
    b = R[root]['ok_front']['rank'].value_counts(normalize=True).reindex(range(1, 7), fill_value=0) * 100
    x = np.arange(1, 7); w = 0.36
    ax.bar(x - w / 2 - 0.02, a.values, w, color=C1, label="Repository stitcher", zorder=3)
    ax.bar(x + w / 2 + 0.02, b.values, w, color=C2, label='Correct roll, same roll dates', zorder=3)
    ia = int(a.idxmax()); ib = int(b.idxmax())
    ax.text(ia - w / 2 - 0.02, a[ia] + 1.5, f'{a[ia]:.0f}%', ha='center', va='bottom', color=INK, fontsize=10, fontweight='bold')
    ax.text(ib + w / 2 + 0.02, b[ib] + 1.5, f'{b[ib]:.0f}%', ha='center', va='bottom', color=INK, fontsize=10, fontweight='bold')
    ax.set_title(name, loc='left', fontsize=11, color=INK, pad=8); ax.set_xticks(x); ax.set_xticklabels(['1st\n(front)', '2nd', '3rd', '4th', '5th', '6th'])
    ax.set_xlabel('Which nearby contract supplies the price'); style(ax); ax.set_ylim(0, 100)
axes[0].set_ylabel('Share of trading days (%)')
axes[0].legend(frameon=False, loc='upper left', bbox_to_anchor=(0.0, 0.98), fontsize=9.5)
fig.suptitle('The "front-month" series is built from the 6th contract out on about 80% of days', x=0.012, ha='left', fontsize=13, fontweight='bold', y=0.995)
fig.text(0.012, 0.905, "Repository stitch_ratio() run on real HO and CL contracts, Jan 2020 to Feb 2026, six months of bars per contract as the downloader requests.", fontsize=9, color=INK2, ha='left')
fig.tight_layout(rect=(0, 0, 1, 0.93)); fig.savefig(out + "/chart1_front_series_contract.png", dpi=200); plt.close(fig)

# ---------- chart 2: equity curves, engine as delivered vs legs aligned vs aligned + true roll
def eq(d0, run):
    s = pd.read_csv(f'{out}/{d0}/{run}/timeseries.csv', parse_dates=['date']).set_index('date').equity
    return 100 * s / s.iloc[0]
fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.9), sharey=True)
labels = ['Engine as delivered (leg B priced one day late)', 'Same data, both legs priced on the same day', 'Same day, and a true front / second-month roll']
for ax, pair, name in zip(axes, ['HO_HO2', 'CL_HO'], ['HO / HO2  (heating oil calendar spread)', 'CL / HO  (crude oil against heating oil)']):
    series = [eq('engine', f'repo_full_{pair}'), eq('engine_fixlag', f'repo_full_{pair}'), eq('engine_fixlag', f'ok_full_{pair}')]
    ends = []
    for s, c, l in zip(series, [C1, C2, C3], labels):
        ax.plot(s.index, s.values, color=c, lw=2, label=l, zorder=3); ends.append((float(s.iloc[-1]), c))
    # direct end labels, nudged apart so they never collide
    ys = sorted(ends, key=lambda t: t[0]); pos = []
    for v, c in ys:
        y = v if not pos else max(v, pos[-1] + 7.5); pos.append(y)
        ax.annotate(f'{v - 100:+.0f}%', xy=(series[0].index[-1], v), xytext=(8, (y - v) * 1.55), textcoords='offset points', va='center', ha='left', fontsize=10, fontweight='bold', color=INK)
        ax.plot([series[0].index[-1]], [v], marker='o', ms=5, color=c, zorder=4, mec=SURF, mew=1.5)
    ax.axhline(100, color=INK2, lw=0.8, zorder=2); ax.set_title(name, loc='left', fontsize=11, color=INK, pad=8); style(ax)
    ax.set_xlim(series[0].index[0], series[0].index[-1] + pd.Timedelta(days=150))
axes[0].set_ylabel('Account value (start = 100)')
h, l = axes[0].get_legend_handles_labels()
fig.legend(h, l, frameon=False, loc='upper left', bbox_to_anchor=(0.008, 0.9), ncol=1, fontsize=9.5)
fig.suptitle('Most of the backtest profit disappears once both legs are priced on the same day', x=0.012, ha='left', fontsize=13, fontweight='bold', y=0.995)
fig.text(0.012, 0.925, "Repository engine, unchanged rules (entry |z| 2, exit 0.5, stop 4, 5% risk per trade, $2 per contract), Jun 2020 to Feb 2026, trading starts after 200 days.", fontsize=9, color=INK2, ha='left')
fig.tight_layout(rect=(0, 0, 1, 0.76)); fig.savefig(out + '/chart2_equity_as_delivered_vs_aligned.png', dpi=200); plt.close(fig)
print('charts written')
