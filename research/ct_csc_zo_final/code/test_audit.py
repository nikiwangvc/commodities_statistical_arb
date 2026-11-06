"""Run: python -m pytest research/ct_csc_zo_final/code/test_audit.py"""
import json
from pathlib import Path
import numpy as np
import pandas as pd
import pair_bt as P

BASE=Path(__file__).resolve().parents[1]

def test_data_loaded_and_aligned():
    raw={s:P.load_raw(BASE/'inputs',s) for s in ('CSC','ZO','CT')}
    for s in raw:assert raw[s].ok.any()
    a=P.select_repo(raw['CSC'],'CSC');b=P.select_repo(raw['ZO'],'ZO')
    assert len(P.align(a,b,'CSC','ZO'))>500

def test_signed_hedge_is_not_abs():
    rng=np.random.default_rng(2026)
    x=np.cumsum(rng.normal(size=300))+50
    y=-x+100+rng.normal(scale=.01,size=300)
    beta,*_=P.estimate(x,y,signed_hedge=True)
    assert beta<0, f'signed beta got {beta}'

def test_baseline_proxy_reproduced():
    r=json.loads((BASE/'results/summary.json').read_text())
    c=next(x for x in r if x['pair']=='CSC/ZO' and x['run']=='baseline_proxy')
    t=next(x for x in r if x['pair']=='CT/ZO' and x['run']=='baseline_proxy')
    assert abs(c['total_return']-.038284)<.00001 and c['trades']==5
    assert abs(t['total_return']+.014202)<.00001 and t['trades']==3

def test_audit_rejects_fabricated_rolls():
    r=json.loads((BASE/'results/summary.json').read_text())
    for x in r:
        if x['run'].startswith('fixed_tenor') and x['status']=='completed':
            assert x['rolls_at_stale_close']==0
