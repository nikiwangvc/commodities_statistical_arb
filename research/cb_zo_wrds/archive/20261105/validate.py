"""Independent numerical and chronological checks for the research run."""
import sys, warnings
from run_backtest import *
from statsmodels.tsa.vector_ar.vecm import coint_johansen
from scipy.linalg import eigh
x=prepare(); checks=0
for variant in ['report_gate_on','gate_off_sensitivity']:
 out=ROOT/'results'/variant
 models=pd.read_csv(out/'models.csv')
 for row in models.itertuples():
  date=pd.Timestamp(row.date);i=x.index.get_loc(date)
  with warnings.catch_warnings():
   warnings.simplefilter('ignore',np.exceptions.ComplexWarning)
   r=coint_johansen(np.log(x[['CB','ZO']].iloc[i-200:i].values),0,1)
  a=r.rkt;b=r.r0t;n=len(a);skk=a.T@a/n;s00=b.T@b/n;sk0=a.T@b/n
  vals=eigh(sk0@np.linalg.solve(s00,sk0.T),skk,eigvals_only=True)
  assert np.max(np.abs(np.imag(r.eig)))<1e-10
  assert np.allclose(sorted(np.real(r.eig)),vals,atol=1e-8)
  assert np.isclose(r.lr1[0],-n*np.log1p(-vals).sum(),atol=1e-7)
  assert pd.Timestamp(row.training_last)<date
  checks+=1
 orders=pd.read_csv(out/'orders.csv') if (out/'orders.csv').stat().st_size>2 else pd.DataFrame()
 if len(orders):
  e=orders[orders.action.eq('entry')]
  assert (pd.to_datetime(e.signal_date)<pd.to_datetime(e.date)).all()
print(f'PASS: {checks} model windows match independent SciPy generalized eigenvalues and Johansen trace statistics; all estimation windows precede signal date; all entries execute after signal date.')
