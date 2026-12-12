"""Three-point log-convexity test and pooled shape feasibility on a measured charge axis."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import itertools
import json

import numpy as np
from scipy.optimize import linprog

from . import RUN

OUT = RUN.parent / "quench-voltage"


def area(curve, first, last):
    x = np.r_[first, curve[(curve[:,0]>first)&(curve[:,0]<last),0], last]
    return np.array([np.trapezoid(np.interp(x,curve[:,0],y),x) for y in curve[:,1:].T])


def robust_triple(curve, data, baseline):
    (a,b,c) = data
    left = area(curve,a["V"],b["V"])
    right = area(curve,b["V"],c["V"])
    left -= baseline*(b["V"]-a["V"])
    right -= baseline*(c["V"]-b["V"])
    if left.min()<=0 or right.min()<=0:
        raise ValueError("nonpositive accumulated charge in a voltage window")
    t = left.mean()/(left.mean()+right.mean())
    tlo = left.min()/(left.min()+right.max())
    thi = left.max()/(left.max()+right.min())
    ys = np.log([m["pl"] for m in data])
    gap = ys[1]-((1-t)*ys[0]+t*ys[2])
    center_errors = [ys[1]-((1-x)*ys[0]+x*ys[2]) for x in (tlo,thi)]
    def ribbon_gap(maximum):
        upper_a = a["high"]
        upper_c = c["high"]
        if maximum is not None:
            upper_a = min(upper_a or np.inf,maximum)
            upper_c = min(upper_c or np.inf,maximum)
        if upper_a is None or upper_c is None:
            return None
        chord = max((1-w)*np.log(upper_a)+w*np.log(upper_c) for w in (tlo,thi))
        return np.log(b["low"])-chord
    return dict(volts=[m["V"] for m in data],t=t,t_interval=[tlo,thi],loggap=gap,
                common_error=np.tanh(min(center_errors)/2),
                ribbon_free=ribbon_gap(None),ribbon_unit=ribbon_gap(1.),ribbon_101=ribbon_gap(1.01))


def feasibility(curve, data, baseline, ceiling):
    # x includes only differences. The affine log-gain and the absolute charge offset cancel.
    x=np.r_[0,np.cumsum([area(curve,a['V'],b['V']).mean()-baseline*(b['V']-a['V'])
                          for a,b in zip(data,data[1:])])]
    x/=x[-1]
    n=len(data)
    # theta_i=log(true PL_i). Minimize a common extra log half-width e needed for all bands.
    constraints=[]
    limits=[]
    for i,r in enumerate(data):
        e_i=np.eye(n)[i]
        if r['high'] is not None:
            constraints.append(np.r_[e_i,-1])
            limits.append(np.log(r['high']))
        if ceiling is not None:
            constraints.append(np.r_[e_i,0])
            limits.append(np.log(ceiling))
        constraints.append(np.r_[-e_i,-1])
        limits.append(-np.log(r['low']))
    for i in range(n-1):
        diff=np.zeros(n+1)
        diff[i],diff[i+1]=-1,1
        constraints.append(diff)
        limits.append(0.)
    for i in range(1,n-1):
        t=(x[i]-x[i-1])/(x[i+1]-x[i-1])
        row=np.zeros(n+1)
        row[i-1:i+2]=[-(1-t),1,-t]
        constraints.append(row)
        limits.append(0.)
    res=linprog(np.r_[np.zeros(n),1.],A_ub=constraints,b_ub=limits,
                bounds=[(None,None)]*n+[(0,None)],method='highs')
    assert res.success
    return dict(extra_log_halfwidth=res.fun, fitted=np.exp(res.x[:n]).tolist())

def main():
    traces=json.loads((OUT/'voltage-traces.json').read_text())
    curr=np.array(traces["current"])
    data=traces["pl"]
    output=[]
    for base in (0,20,30):
        triples=[robust_triple(curr,rows,base) for rows in itertools.combinations(data,3)]
        res=dict(base=base,count=len(triples), positive_center=sum(bool(p['loggap']>0) for p in triples))
        for key in ('common_error','ribbon_free','ribbon_unit','ribbon_101'):
            res[key]=max((p for p in triples if p[key] is not None), key=lambda p:p[key])
        res['pooled']={str(ceil):feasibility(curr,data,base,ceil) for ceil in (None,1,1.01)}
        output.append(res)
    return output

if __name__=='__main__':
    results=main()
    (OUT/'voltage-test.json').write_text(json.dumps(results,indent=2)+'\n')
    for row in results:
        print(row['base'],[(k,row[k]['volts'],round(row[k][k],5))
                            for k in ('common_error','ribbon_free','ribbon_unit','ribbon_101')],
              [(k,round(v['extra_log_halfwidth'],5)) for k,v in row['pooled'].items()])
