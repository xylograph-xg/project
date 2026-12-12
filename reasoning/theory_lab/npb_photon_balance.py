"""Interval test of the finite-gate PH/DF particle balance; rates in inverse milliseconds."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from scipy.optimize import linprog
from theory_lab.npb_walks import OUT


def power_interp(x, series):
    t,value=series.T
    if np.min(x)<t[0] or np.max(x)>t[-1]:
        raise ValueError("extrapolation outside measured time range")
    return np.exp(np.interp(np.log(x),np.log(t),np.log(value)))


def integral(series,a,b):
    # Exact integral of the log-linear interpolation through every measured marker.
    t=np.r_[a,series[(series[:,0]>a)&(series[:,0]<b),0],b]
    v=power_interp(t,series)
    h=np.diff(np.log(t))
    z=h+np.diff(np.log(v))
    out=np.ones_like(z)
    np.divide(np.expm1(z),z,out=out,where=np.abs(z)>1e-14)
    return np.sum(v[:-1]*t[:-1]*h*out)


def constraints(P,A,D,relative_gate,tol):
    n=len(A); bounds=[(0,None),(0,None),*zip((1-tol)*P,(1+tol)*P)]
    # Shared endpoint intensities link adjacent windows. Integral error intervals
    # are a relaxation of a single perturbed continuous interpolation.
    diff=np.eye(n+1)[:-1]-np.eye(n+1)[1:]
    integrals=np.column_stack([A,D])
    mat=np.vstack([np.column_stack([(1-tol)*integrals,-diff]),
                   np.column_stack([-(1+relative_gate)*(1+tol)*integrals,diff])])
    return dict(A_ub=mat,b_ub=np.zeros(2*n),bounds=bounds,method="highs")


def analysis(ph,df,gates,relative_gate=.10):
    p=power_interp(gates,ph)
    a=np.array([integral(ph,l,r) for l,r in zip(gates,gates[1:])])
    d=np.array([integral(df,l,r) for l,r in zip(gates,gates[1:])])
    zero=np.zeros(len(gates)+2)
    def solve(tol,obj=zero,pure=False):
        args=constraints(p,a,d,relative_gate,tol)
        if pure:args["bounds"][1]=(0,0)
        return linprog(obj,**args)
    def threshold(pure):
        lo,hi=0.,.999
        for _ in range(30):
            mid=(lo+hi)/2
            if solve(mid,pure=pure).success:hi=mid
            else:lo=mid
        return hi
    best=threshold(False); mono=threshold(True)
    boxes={}
    for tol in (.02,.05,.10,.20):
        if not solve(tol).success:
            boxes[str(tol)]=None;continue
        intervals=[]
        for i in range(2):
            obj=zero.copy();obj[i]=1
            intervals.append([solve(tol,obj).fun,-solve(tol,-obj).fun])
        boxes[str(tol)]=intervals
    return dict(gates_ms=gates.tolist(),gate_fraction=relative_gate,required_tolerance=best,
                mono_only_tolerance=mono,kappa_c_ranges=boxes,
                observed_drop=(p[:-1]-p[1:]).tolist(),integral_p=a.tolist(),integral_f=d.tolist())


def load_series(t):
    def arr(path,temp=None):
        v=json.loads((OUT/(path+".json")).read_bytes())
        return np.array((v if temp is None else v[str(temp)])["time_ms_intensity"])
    ph=arr("npb-cold-ph") if t==12 else arr("npb-ph-decays",t)
    return ph,arr("npb-df-decays",t)


def control():
    # Exact rectangular gates for exponential fluorescence; FR is independent of the solver.
    # N'=-k*N-c*F, F=exp(-b*t). Particular solution is c/(b-k)*exp(-b*t).
    k,c,b=.004,.011,.033
    t=np.geomspace(.6,405,6001)
    def exp_gate(a):
        return np.exp(-a*t)*(-np.expm1(-.1*a*t))/(.1*a*t)
    n=.6*exp_gate(k)+c/(b-k)*exp_gate(b)
    f=exp_gate(b)
    times=np.geomspace(1,340,14)
    ph=np.column_stack([t,n]);df=np.column_stack([t,f])
    check=analysis(ph,df,times)
    p=power_interp(times,ph);a=np.array(check['integral_p']);d=np.array(check['integral_f'])
    ratio=(p[:-1]-p[1:])/(k*a+c*d)
    assert min(ratio)>1 and max(ratio)<1.1 and check['required_tolerance']<1e-6
    return dict(true_kappa=k,true_c=c,ratio_range=[min(ratio),max(ratio)],result=check)


def alternative_readouts():
    ph,raw=load_series(12)
    t=raw[:,0]
    j=np.argmin(abs(t-92.425))
    bridge=np.delete(raw,j,axis=0)
    models={"6.6":raw,"6.6-with-knot-bridged":bridge}
    extra=json.loads((OUT/'npb-repeat-cold.json').read_bytes())
    models.update({k:np.array(v) for k,v in extra.items() if k in ("6.5","6.8")})
    rows={}
    gates=np.geomspace(1.,300.,10)
    for name,spec in models.items():
        ratio=power_interp(np.geomspace(2.,50.,40),spec)/power_interp(np.geomspace(2.,50.,40),raw)
        norm=np.median(ratio)
        fixed=spec.copy();fixed[:,1]/=norm
        res=analysis(ph,fixed,gates)
        rows[name]=dict(scale=norm,required_tolerance=res['required_tolerance'],
                        kappa_c_at_10percent=res['kappa_c_ranges']['0.1'],
                        area=np.array(res['integral_f']).sum(),
                        intervals=res['integral_f'])
    old=np.array(rows['6.6']['intervals']);new=np.array(rows['6.6-with-knot-bridged']['intervals'])
    return dict(series=rows,knot_time_ms=t[j],local_time_range_ms=t[[j-1,j+1]].tolist(),
                actual_to_bridge_at_knot=raw[j,1]/power_interp(t[j],bridge),
                fractional_change_in_each_integral=(new/old-1).tolist(),
                fractional_change_in_total=new.sum()/old.sum()-1)


if __name__=="__main__":
    result={"synthetic":control(),"measured":{},"alternative_cold_df":alternative_readouts()}
    for temp in (12,85):
        ph,df=load_series(temp)
        rows={}
        for bins in (6,9,13):
            for start in (1.,2.):
                gates=np.geomspace(start,300.,bins+1)
                name=f"{bins} intervals from {start}ms"
                rows[name]=analysis(ph,df,gates)
        result["measured"][temp]=rows
    (OUT/"photon-balance.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
