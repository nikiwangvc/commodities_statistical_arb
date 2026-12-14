import sys, pickle, pandas as pd, numpy as np
d = pickle.load(open(sys.argv[1], 'rb'))
hol = d['holidays']
for nm in ['HO', 'CL']:
    P, V, c = d[nm + '_P'], d[nm + '_V'], d[nm + 'c']
    P = P[~P.index.isin(hol)]; V = V[~V.index.isin(hol)]
    idx = P.index; bad = []; n = 0; ratios = []
    for e in c.expiry:
        if e < idx[1] or e >= idx[-1] or e not in idx: 
            if idx[1] <= e < idx[-1]: bad.append(('expiry not a trading day', e.date()))
            continue
        i = idx.get_loc(e); n += 1
        v_last, v_next, v_prev = V[1].iloc[i], V[1].iloc[i + 1], V[1].iloc[i - 1]
        # continuity: G1(next) should continue G2(expiry day), not G1(expiry day)
        g1e, g2e, g1n = P[1].iloc[i], P[2].iloc[i], P[1].iloc[i + 1]
        ratios.append(v_last / v_next)
        # alternative hypotheses: roll happened one day earlier/later -> then G1 volume dip would sit elsewhere
        vmin_pos = int(np.argmin(V[1].iloc[i - 3:i + 4].values)) - 3
        if vmin_pos != 0: bad.append((e.date().isoformat(), 'vol-min offset', vmin_pos, int(v_prev), int(v_last), int(v_next)))
    r = np.array(ratios)
    print(f'{nm}: expiries checked={n}  G1 volume on expiry day / next day: median={np.median(r):.3f}  max={r.max():.3f}  share<0.5={np.mean(r<0.5):.2%}')
    print('   exceptions:', bad[:12], '... total', len(bad))
