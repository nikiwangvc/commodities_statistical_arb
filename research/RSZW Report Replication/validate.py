"""Independent saved-output validation; never rerun or optimize a strategy."""
import argparse
import json
from pathlib import Path
import warnings
import numpy as np
import pandas as pd
from statsmodels.tsa.vector_ar.vecm import coint_johansen
from scipy.linalg import eigh
from .prepare import sha
from src.stats.johansen_calc import run_johansen_test


def validate(root):
    source=json.loads((root/'data_audit/validation.json').read_text())
    for name,digest in source['input_hashes'].items():
        assert sha(root/'inputs'/name)==digest
    prices=pd.concat({s:pd.read_csv(root/'inputs'/f'{s}.csv').set_index('date').close for s in ('RS','ZW')},axis=1)
    fx=pd.read_csv(root/'inputs/fx_asof.csv')
    assert ((pd.to_datetime(fx.observation_date)+pd.Timedelta(days=2))<=pd.to_datetime(fx.date)).all()
    results={}
    for scenario in ('gold_cost_baseline','explicit_30bp_cost'):
        out=root/scenario;fit=pd.read_csv(out/'native/estimation_audit.csv')
        diagnostics=[]
        for row in fit.itertuples():
            x=prices.loc[row.training_start:row.training_end]
            assert len(x)==200
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always')
                r=coint_johansen(np.log(x),0,1)
                original=run_johansen_test(x,cv_level=95)
            assert np.max(abs(np.imag(r.eig)))<1e-10
            assert np.max(abs(np.imag(r.evec)))<1e-10
            assert bool(row.johansen_ok)==original['is_cointegrated']
            cv=original['coint_vector'];beta=abs(-cv[1]/cv[0])
            assert abs(beta-row.beta)<1e-10
            spread=np.log(x.RS)-beta*np.log(x.ZW)
            assert np.isclose(spread.mean(),row.mu,atol=1e-12)
            assert np.isclose(spread.std(ddof=1),row.sigma,atol=1e-12)
            r0,rk=r.r0t,r.rkt;n=len(r0)
            s00=r0.T@r0/n;skk=rk.T@rk/n;sk0=rk.T@r0/n
            eig=eigh(sk0@np.linalg.solve(s00,sk0.T),skk,eigvals_only=True)[::-1]
            assert np.allclose(eig,np.real(r.eig),atol=1e-10)
            trace=-n*np.log1p(-eig).sum()
            assert abs(trace-r.lr1[0])<1e-8
            diagnostics.append({'date':row.date,'beta':beta,'trace_stat':float(trace),
                'johansen_pass':bool(row.johansen_ok),'max_eigenvalue_imaginary':float(np.max(abs(np.imag(r.eig)))),
                'warning_count':len(caught),'symmetric_eigensolver_agrees':True})
        pd.DataFrame(diagnostics).to_csv(out/'model_validation.csv',index=False)
        fills=pd.read_csv(out/'native/fill_events.csv')
        summary=json.loads((out/'summary.json').read_text())
        positions=pd.read_csv(out/'native/nt_positions.csv')
        for symbol,currency,key,initial in [('RS','CAD','final_native_cad_equity',0),('ZW','USD','final_native_usd_equity',10000000)]:
            leg=positions[positions.instrument_id.eq(symbol+'.SIM')]
            assert leg.side.eq('FLAT').all()
            pnl=sum(float(s.removesuffix(' '+currency).replace('_','')) for s in leg.realized_pnl)
            assert abs(pnl+initial-summary[key])<0.05
        inputs={s:pd.read_csv(root/'inputs'/f'{s}.csv').set_index('date') for s in ('RS','ZW')}
        participation=[]
        for (date,symbol,order),g in fills.groupby(['source_date','symbol','order_id']):
            volume=float(inputs[symbol].loc[date,'volume']);size=float(g.signed_qty.abs().sum())
            participation.append({'date':date,'symbol':symbol,'contracts':size,'volume':volume,
                'fraction_of_recorded_daily_volume':size/volume if volume>0 else None,
                'zero_recorded_volume':volume<=0})
        pd.DataFrame(participation).to_csv(out/'volume_participation.csv',index=False)
        max_part=max((r['fraction_of_recorded_daily_volume'] for r in participation if r['fraction_of_recorded_daily_volume'] is not None),default=0)
        results[scenario]={'model_windows':len(fit),'johansen_passing_fits':int(fit.johansen_ok.sum()),
            'eigenvalues_real_and_independent_trace_verified':True,'native_position_pnl_reconciled_by_currency':True,
            'input_hashes_match':True,'fx_observations_lagged':True,
            'max_order_fraction_of_recorded_daily_volume':max_part,
            'orders_on_zero_volume_dates':sum(r['zero_recorded_volume'] for r in participation)}
    (root/'independent_validation.json').write_text(json.dumps(results,indent=2)+'\n')
    return results


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('output',type=Path)
    print(json.dumps(validate(p.parse_args().output),indent=2))
