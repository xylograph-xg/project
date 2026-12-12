"""Test single-interface fits to all three thicknesses and both steady excitations."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import minimize

from .pulse_ratio import PAIR
from .same_film import Film,RUN,direct
from .sheet_thickness import BOX


def observations(path,key):
    rows=json.loads(path.read_bytes())['rows']
    return np.array([np.mean([r[key] for r in rows[str(L)]],axis=0) for L in (5,10,15)])


def model(x):
    D=np.exp(x[0])
    return np.array([Film(L+dl,PAIR,128).loss(D,np.exp(logS)) for L,dl,logS in zip((5,10,15),x[4:7],x[1:4])])


def optimize(y,R=None,epsilon=None,locked_D=None):
    if (R is None)==(epsilon is None):raise ValueError("Specify R or epsilon")
    variable_error=epsilon is None
    def gaps(x):
        err=x[-1] if variable_error else epsilon
        width=np.log(R) if variable_error else x[-1]
        residual=(model(x)-y).ravel()
        return np.r_[err+residual,err-residual,width-(x[1:4,None]-x[None,1:4]).ravel()]
    bounds=[(np.log(.3),np.log(1e4)) if locked_D is None else (np.log(locked_D),np.log(locked_D))]
    bounds+=[(np.log(.05),np.log(1000))]*3+[(-.1,.1)]*3+[(0.,.3 if variable_error else np.log(100.))]
    fits=[]
    for D in ((20.,55.,100.) if locked_D is None else (locked_D,)):
        start=np.r_[np.log(D),np.log([4.,4.,4.]),0.,0.,0.,.02 if variable_error else .3]
        opt=minimize(lambda x:x[-1],start,method='SLSQP',bounds=bounds,constraints=[dict(type='ineq',fun=gaps)],
                     options={'maxiter':100,'ftol':5e-13})
        if min(gaps(opt.x))>=-1e-8:
            fits.append(opt.x)
    if not fits:return None
    v=min(fits,key=lambda x:x[-1]);D=np.exp(v[0])
    check=np.array([[direct(L+d,ch,D,np.exp(s))[2] for ch in PAIR] for L,d,s in zip((5,10,15),v[4:7],v[1:4])])
    return dict(D=D,S=np.exp(v[1:4]).tolist(),delta_L=v[4:7].tolist(),actual_error=np.max(abs(y-check)),
          actual_R=np.exp(np.ptp(v[1:4])),direct_losses=check.tolist())


def main():
    rows=[]
    for path in sorted(BOX.glob('color-evidence-*.json')):
        tag=path.stem.removeprefix('color-evidence-')
        f=json.loads(path.read_bytes())['rows']
        if '15' not in f or len(f['15'])!=len(f['5']):continue
        pred=json.loads((BOX/f'color-prediction-{tag}.json').read_bytes())['predictions']
        for kind,key in [('mean','loss'),('mean_potential','mean_potential')]:
            y=observations(path,key)
            forecasts=[dict(R=r['R'],pass_secondary=[bool(b[0]<=obs<=b[1]) if b else None for obs,b in
                      zip(y[:,1],r['conservative_secondary'])]) for r in pred if r['kind']==kind]
            row=dict(tag=tag,kind=kind,observed=y.tolist(),tests=forecasts)
            if tag=='1024-193-48' or (kind=='mean' and tag=='256-97-48'):
                row['error_witnesses']=[dict(R=R,fit=optimize(y,R=R)) for R in (1.,1.033,1.10)]
                row['scatter_witness_at_e_001']=optimize(y,epsilon=.001)
                row['fixed_D']=[dict(D=D,fit=optimize(y,epsilon=.001,locked_D=D)) for D in (20.,40.)]
            rows.append(row)
    (RUN/'sheet-color-scores.json').write_text(json.dumps(dict(rows=rows,
        caveat="Prediction outer bands ideal optical model. Local optimization gives numerical upper witnesses for required errors or scatter and no global optimality guarantee."),indent=2,allow_nan=False)+'\n')
    print([(r['tag'],r['kind'],r['tests']) for r in rows])

if __name__=='__main__':
    main()
