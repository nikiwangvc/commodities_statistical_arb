"""Charts for the two PDF presentations, drawn from the files committed in this folder.
Usage: make_pdf_charts.py <alex_pair_audit_root> <dest_img_dir>
Images are displayed at 100 pixels per inch on a 1920 x 1080 slide."""
import sys, pandas as pd, numpy as np
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt, matplotlib.dates as mdates, matplotlib.patheffects as pe
root, dest = sys.argv[1], sys.argv[2]
EN, AG = root + '/energy_CL-HO_HO-HO2', root + '/agri_CT-ZO_ZO-ZR'
SURF, INK, INK2, GRID, C1, C2, C3, GREY = '#fbfbf8', '#14213d', '#4a5568', '#dfe1dc', '#2a78d6', '#eb6834', '#1baf7a', '#9aa0a8'
plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 15, 'axes.edgecolor': GRID, 'axes.labelcolor': INK2, 'xtick.color': INK2, 'ytick.color': INK2, 'text.color': INK,
                     'figure.facecolor': SURF, 'axes.facecolor': SURF, 'savefig.facecolor': SURF})
def base(ax, grid='y'):
    for s in ['top', 'right', 'left']: ax.spines[s].set_visible(False)
    ax.spines['bottom'].set_color(GRID); ax.grid(axis=grid, color=GRID, lw=1.1); ax.set_axisbelow(True); ax.tick_params(length=0, pad=7)
def eq(p):
    s = pd.read_csv(p + '/timeseries.csv', parse_dates=['date']).set_index('date').equity; return 100 * s / s.iloc[0]

# ---- 1. account value: as delivered / same day / same day and true roll (half-width slide chart)
fig, axes = plt.subplots(1, 2, figsize=(10.52, 6.0), sharey=True)
labels = ['As delivered', 'Both legs same day', 'Same day, true roll']
for ax, pair, name in zip(axes, ['HO_HO2', 'CL_HO'], ['HO / HO2', 'CL / HO']):
    series = [eq(f'{EN}/engine_runs/as_delivered/repo_full_{pair}'), eq(f'{EN}/engine_runs/legs_aligned/repo_full_{pair}'), eq(f'{EN}/engine_runs/legs_aligned/ok_full_{pair}')]
    ends = []
    for s, c, l in zip(series, [C1, C2, C3], labels):
        ax.plot(s.index, s.values, color=c, lw=2.6, label=l, zorder=3); ends.append((float(s.iloc[-1]), c))
    pos = []
    for v, c in sorted(ends, key=lambda t: t[0]):
        y = v if not pos else max(v, pos[-1] + 8.0); pos.append(y)
        ax.annotate(f'{v - 100:+.0f}%'.replace('-', '−'), xy=(series[0].index[-1], v), xytext=(10, (y - v) * 2.3), textcoords='offset points', va='center', ha='left', fontsize=17, fontweight='bold', color=INK)
        ax.plot([series[0].index[-1]], [v], marker='o', ms=8, color=c, zorder=4, mec=SURF, mew=2)
    ax.axhline(100, color=INK2, lw=1.1, zorder=2); ax.set_title(name, loc='left', fontsize=17, color=INK, pad=10, fontweight='bold'); base(ax)
    ax.xaxis.set_major_locator(mdates.YearLocator(2)); ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y'))
    ax.set_xlim(series[0].index[0], series[0].index[-1] + pd.Timedelta(days=560))
axes[0].set_ylabel('Account value (start = 100)')
h, l = axes[0].get_legend_handles_labels(); fig.legend(h, l, frameon=False, loc='upper left', bbox_to_anchor=(0.0, 1.0), ncol=3, fontsize=15, handlelength=1.4, columnspacing=1.6)
fig.subplots_adjust(left=0.085, right=0.995, top=0.84, bottom=0.08, wspace=0.06); fig.savefig(dest + '/pdf_lag_half.png', dpi=200); plt.close(fig)

# ---- 2. the HO/HO2 gap: repository stitcher against a true front / second month roll
def close(name): return pd.read_csv(f'{EN}/prices/{name}.csv', parse_dates=['date']).set_index('date').close
rep = 100 * (np.log(close('HO_repo_stitcher')) - np.log(close('HO2_repo_stitcher'))).dropna()
tru = 100 * (np.log(close('HO_true_roll')) - np.log(close('HO2_true_roll'))).dropna()
rep = rep - rep.iloc[-1] + tru.reindex(rep.index).ffill().iloc[-1]
fig, ax = plt.subplots(figsize=(10.52, 6.0))
ax.plot(tru.index, tru.values, color=C2, lw=1.8, label='True front and second month', zorder=3)
ax.plot(rep.index, rep.values, color=C1, lw=2.8, drawstyle='steps-post', label='Stitched data the backtest uses', zorder=4)
ax.axhline(0, color=INK2, lw=1.1, zorder=2); base(ax); ax.set_ylabel('Gap between the two legs (%)')
ax.xaxis.set_major_locator(mdates.YearLocator()); ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y'))
ax.legend(frameon=False, loc='upper left', bbox_to_anchor=(0.0, 1.13), ncol=2, fontsize=15, handlelength=1.4, columnspacing=1.6)
fig.subplots_adjust(left=0.09, right=0.99, top=0.88, bottom=0.08); fig.savefig(dest + '/pdf_same_contract_half.png', dpi=200); plt.close(fig)

# ---- 3. oats order against the day's volume (two next-close runs, gate off)
E = pd.read_csv(AG + '/results/entries_size_vs_volume.csv'); E = E[(E['mode'] == 'team_timing') & (E['filter'] == 'off')].copy()
E['oats_qty'] = np.where(E.pair == 'CT_ZO', E.qty_b, E.qty_a); E['vol'] = np.where(E.pair == 'CT_ZO', E.front_vol_b, E.front_vol_a); E['share'] = 100 * E.oats_qty / E.vol
E['d'] = pd.to_datetime(E.px_date)
fig, axes = plt.subplots(1, 2, figsize=(10.52, 6.0), sharey=True, gridspec_kw={'width_ratios': [8, 10], 'wspace': 0.05})
for ax, pair, name in zip(axes, ['CT_ZO', 'ZO_ZR'], ['Entries of CT / ZO', 'Entries of ZO / ZR']):
    x = E[E.pair == pair].sort_values('d').reset_index(drop=True)
    ax.bar(x.index, x.share, width=0.42, color=C3, zorder=3, lw=0)
    for i, r in x.iterrows():
        if r.share > 100:
            ax.annotate(f'{int(r.oats_qty)} / {int(r.vol)}', xy=(i, r.share), xytext=(0, 6), textcoords='offset points', ha='center', va='bottom', fontsize=14, color=INK)
    ax.axhline(100, color=INK, lw=1.4, ls=(0, (6, 4)), zorder=4)
    ax.set_xticks(x.index); ax.set_xticklabels([d.strftime('%b\n%y') for d in x.d], fontsize=13, linespacing=1.05)
    for s in ['top', 'right', 'left']: ax.spines[s].set_visible(False)
    ax.spines['bottom'].set_color(INK2); ax.grid(axis='y', color=GRID, lw=1.1); ax.set_axisbelow(True); ax.tick_params(length=0, pad=6)
    ax.set_xlim(-0.6, len(x) - 0.4); ax.set_ylim(0, 200); ax.set_yticks([0, 50, 100, 150, 200]); ax.set_yticklabels(['0', '50%', '100%', '150%', '200%'])
    ax.set_title(name, loc='left', fontsize=17, color=INK, pad=10, fontweight='bold')
axes[0].set_ylabel('Oats order, % of the day’s volume')
axes[0].annotate('100% = whole day’s volume', xy=(-0.5, 100), xytext=(0, 6), textcoords='offset points', ha='left', va='bottom', fontsize=14, color=INK)
axes[1].annotate('labels: contracts ordered / traded', xy=(9.4, 190), ha='right', va='top', fontsize=13, color=INK2)
fig.subplots_adjust(left=0.1, right=0.995, top=0.9, bottom=0.13); fig.savefig(dest + '/pdf_oats_volume_half.png', dpi=200); plt.close(fig)

# ---- 4. a trade that works and a trade that fails (CL/HO, legs on the same day, true roll)
ts = pd.read_csv(f'{EN}/engine_runs/legs_aligned/ok_full_CL_HO/timeseries.csv', parse_dates=['date']).set_index('date')
fig, axes = plt.subplots(1, 2, figsize=(17.44, 5.5))
cases = [('2025-01-24', '2025-02-05', 'A trade that works: 24 January to 5 February 2025', 'exit  +4.2%', (-1.2, 4.8)),
         ('2022-03-10', '2022-03-17', 'A trade that fails: 10 to 17 March 2022', 'stop  −10.6%', (-9.6, 4.8))]
for ax, (a, b, title, lab, yl) in zip(axes, cases):
    a, b = pd.Timestamp(a), pd.Timestamp(b)
    i0 = max(ts.index.get_loc(a) - 22, 0); i1 = min(ts.index.get_loc(b) + 9, len(ts) - 1); w = ts.zscore.iloc[i0:i1 + 1]
    x = np.arange(len(w)); xa, xb = w.index.get_loc(a), w.index.get_loc(b)
    ax.axvspan(xa, xb, color='#e9edf5', zorder=1, lw=0)
    for lvl, ls, lw_ in [(2, (0, (6, 4)), 1.3), (-2, (0, (6, 4)), 1.3), (0.5, (0, (2, 3)), 1.2), (-0.5, (0, (2, 3)), 1.2), (4, '-', 1.3), (-4, '-', 1.3)]:
        if yl[0] < lvl < yl[1]: ax.plot([-0.5, len(w) - 0.5], [lvl, lvl], color=INK2, lw=lw_, ls=ls, zorder=2)
    for lvl, txt in [(4, 'stop  4'), (2, 'entry  2'), (0.5, 'exit  0.5'), (-0.5, 'exit  −0.5'), (-2, 'entry  −2'), (-4, 'stop  −4')]:
        if yl[0] < lvl < yl[1]: ax.annotate(txt, xy=(len(w) - 0.5, lvl), xytext=(8, 0), textcoords='offset points', va='center', ha='left', fontsize=14, color=INK2)
    ax.plot(x, w.values, color=C1, lw=2.8, zorder=3)
    for xi, txt, dx, dy in [(xa, 'enter', 10, 18), (xb, lab, 12, -22)]:
        ax.plot([xi], [w.iloc[xi]], marker='o', ms=10, color=INK, zorder=5, mec=SURF, mew=2)
        ax.annotate(txt, xy=(xi, w.iloc[xi]), xytext=(dx, dy), textcoords='offset points', ha='left', va='center', fontsize=15, fontweight='bold', color=INK,
                    path_effects=[pe.withStroke(linewidth=5, foreground=SURF)], zorder=6)
    ax.set_ylim(*yl); ax.set_xlim(-0.5, len(w) + 6.5)
    tk = list(range(0, len(w), 6)); ax.set_xticks(tk); ax.set_xticklabels([w.index[t].strftime('%d %b') for t in tk])
    base(ax); ax.grid(False); ax.set_title(title, loc='left', fontsize=17, color=INK, pad=10, fontweight='bold')
axes[0].set_ylabel('z-score of the CL / HO spread')
fig.subplots_adjust(left=0.05, right=0.995, top=0.9, bottom=0.09, wspace=0.12); fig.savefig(dest + '/pdf_signal_works_fails.png', dpi=200); plt.close(fig)
print('charts written to', dest)

# ======================= charts for the simple deck =======================
plt.rcParams.update({'font.size': 17})
# ---- 5. HO/HO2 account in dollars: as delivered against both legs on the same day
def eqd(p):
    s = pd.read_csv(p + '/timeseries.csv', parse_dates=['date']).set_index('date').equity; return s / 1e6
a = eqd(f'{EN}/engine_runs/as_delivered/repo_full_HO_HO2'); b = eqd(f'{EN}/engine_runs/legs_aligned/repo_full_HO_HO2')
fig, ax = plt.subplots(figsize=(11.2, 5.7))
for s, c, l in [(a, C1, 'Nour’s engine as delivered'), (b, C2, 'Same engine, both legs read on the same day')]:
    ax.plot(s.index, s.values, color=c, lw=3.0, label=l, zorder=3)
    ax.plot([s.index[-1]], [s.iloc[-1]], marker='o', ms=10, color=c, zorder=4, mec=SURF, mew=2)
    ax.annotate(f'${s.iloc[-1]:.1f} million', xy=(s.index[-1], s.iloc[-1]), xytext=(14, 0), textcoords='offset points', va='center', ha='left', fontsize=19, fontweight='bold', color=INK)
ax.axhline(10, color=INK2, lw=1.1, zorder=2); base(ax)
ax.xaxis.set_major_locator(mdates.YearLocator()); ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y'))
ax.set_xlim(a.index[0], a.index[-1] + pd.Timedelta(days=640)); ax.set_ylabel('Account value, $ million')
ax.xaxis.set_major_locator(mdates.YearLocator()); ax.set_xticks([pd.Timestamp(f'{y}-01-01') for y in range(2021, 2027)])
ax.legend(frameon=False, loc='upper left', bbox_to_anchor=(0.0, 1.0), ncol=1, fontsize=17, handlelength=1.4, labelspacing=0.5)
fig.subplots_adjust(left=0.085, right=0.995, top=0.97, bottom=0.09); fig.savefig(dest + '/simple_ho_account.png', dpi=200); plt.close(fig)

# ---- 6. the gap between the two heating oil series during 2024
rep = 100 * (np.log(close('HO_repo_stitcher')) - np.log(close('HO2_repo_stitcher'))).dropna().loc['2024']
tru = 100 * (np.log(close('HO_true_roll')) - np.log(close('HO2_true_roll'))).dropna().loc['2024']
rep = rep - rep.mean() + tru.mean()          # the level of the stitched gap is arbitrary: only its shape matters
fig, ax = plt.subplots(figsize=(11.2, 5.7))
ax.plot(tru.index, tru.values, color=C2, lw=2.4, label='True front month against true second month', zorder=3)
ax.plot(rep.index, rep.values, color=C1, lw=3.2, drawstyle='steps-post', label='The two stitched series', zorder=4)
base(ax); ax.set_ylabel('Gap between the two series (%)')
ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 3, 5, 7, 9, 11])); ax.xaxis.set_major_formatter(mdates.DateFormatter('%b %Y'))
ax.legend(frameon=False, loc='upper left', bbox_to_anchor=(0.0, 1.14), ncol=2, fontsize=17, handlelength=1.4, columnspacing=1.8)
fig.subplots_adjust(left=0.085, right=0.99, top=0.88, bottom=0.09); fig.savefig(dest + '/simple_gap_2024.png', dpi=200); plt.close(fig)

# ---- 7. how often the two legs of a pair move in the same direction
def samedir(x, y):
    rx, ry = np.log(x).diff().dropna(), np.log(y).diff().dropna(); i = rx.index.intersection(ry.index); rx, ry = rx[i], ry[i]; k = (rx != 0) & (ry != 0)
    return 100 * float((np.sign(rx[k]) == np.sign(ry[k])).mean())
fr = lambda s: pd.read_csv(f'{AG}/prices/{s}.csv', parse_dates=['date']).set_index('date').close
w = lambda s: s[s.index >= '2023-11-20']
vals = [('HO / HO2   heating oil, two months', samedir(close('HO_true_roll'), close('HO2_true_roll'))),
        ('CL / HO   crude oil, heating oil', samedir(close('CL_true_roll'), close('HO_true_roll'))),
        ('CT / ZO   cotton, oats', samedir(w(fr('CT')), w(fr('ZO')))),
        ('ZO / ZR   oats, rough rice', samedir(w(fr('ZO')), w(fr('ZR'))))]
fig, ax = plt.subplots(figsize=(11.2, 4.6))
for i, (lab, v) in enumerate(vals):
    ax.barh(i, v, height=0.46, color=C1, zorder=3, lw=0)
    ax.annotate(f'{v:.0f}%', xy=(v, i), xytext=(10, 0), textcoords='offset points', va='center', ha='left', fontsize=20, fontweight='bold', color=INK)
ax.axvline(50, color=INK, lw=1.5, ls=(0, (6, 4)), zorder=4)
ax.annotate('50%: a coin flip', xy=(50, -0.62), xytext=(8, 0), textcoords='offset points', va='center', ha='left', fontsize=16, color=INK)
ax.set_yticks(range(len(vals))); ax.set_yticklabels([l for l, _ in vals], fontsize=18, color=INK); ax.set_ylim(len(vals) - 0.45, -0.95)
ax.set_xlim(0, 112); ax.set_xticks([0, 25, 50, 75, 100]); ax.set_xticklabels(['0', '25%', '50%', '75%', '100%'])
for s in ['top', 'right', 'left']: ax.spines[s].set_visible(False)
ax.spines['bottom'].set_color(GRID); ax.grid(axis='x', color=GRID, lw=1.1); ax.set_axisbelow(True); ax.tick_params(length=0, pad=7)
fig.subplots_adjust(left=0.42, right=0.99, top=0.97, bottom=0.11); fig.savefig(dest + '/simple_same_direction.png', dpi=200); plt.close(fig)
print('simple-deck charts written:', [round(v, 1) for _, v in vals], round(float(a.iloc[-1]), 2), round(float(b.iloc[-1]), 2))
