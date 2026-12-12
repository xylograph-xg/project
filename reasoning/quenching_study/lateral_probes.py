"""Bound the matched time moment for any one-dimensional local quenching field."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

from itertools import combinations, product
import json

import numpy as np
from scipy.optimize import brentq, linprog

from quenching_bounds import ETL, optical_constants, pump
from .lateral_sheet import OUT, depth_inputs, solve_1d


def optics(nz,s):
    z,k0,c,_=depth_inputs(nz)
    green=solve_1d(k0,np.eye(nz),10/nz,s)
    nk=optical_constants()
    probes={"matched":c, "405/45":pump(nk[405],405,45,ETL[0],z),
            "405/0":pump(nk[405],405,0,ETL[0],z),
            "365/0":pump(nk[365],365,0,ETL[0],z)}
    return green,c,probes


def moment_bound(measured, probe_names, error, moment_error=0.):
    # Error is an absolute error in steady PL divided by its zero-quenching baseline.
    # Error in the normalized time moment is relative to the simulated T.
    hbar=np.array(measured["hbar"])
    nz=len(hbar)
    green,c,pumps=optics(nz,measured["s"])
    h0=green@c
    probes=np.array([pumps[name] for name in probe_names])
    rows=probes/(probes@h0)[:,None]
    d=1-rows@hbar
    f=rows@green
    g=green/f[0]
    a=f/f[0]
    lower,upper=d-error,d+error
    # Each w_j=f_0j z_j is nonnegative and sum w <= upper[0]. Jensen at the
    # simplex sites and the origin majorizes ||h||² by an affine function.
    ref=upper[0]
    h_sites=h0[:,None]-ref*g
    base_norm=np.mean(h0**2)
    slopes=(np.mean(h_sites**2,axis=0)-base_norm)/ref
    # For a physical maximizing vertex, checking h>0 below makes ignoring this constraint exact.
    # The dual multipliers yield an independent conservative upper bound, including roundoff.
    cons=np.r_[a,-a]
    rhs=np.r_[upper,-lower]
    lp=linprog(-slopes,A_ub=cons,b_ub=rhs,bounds=(0,None),method="highs")
    if not lp.success:
        raise ValueError(lp.message)
    dual=np.maximum(0,-lp.ineqlin.marginals)
    violation=max(0,float(np.max(slopes-cons.T@dual)))
    jensen=base_norm+rhs@dual+ref*violation
    # A vertex of the relaxed moment polytope with k positive w's has k independent
    # active observable constraints. Test both endpoints for each active observable.
    best=-np.inf
    witness=None
    count=0
    cond_max=0.
    for k in range(1,len(probes)+1):
        supp=np.array(list(combinations(range(nz),k)))
        for active in combinations(range(len(probes)),k):
            active=np.array(active)
            mat=a[active][:,supp].transpose(1,0,2)
            sign,det=np.linalg.slogdet(mat)
            nonsing=sign!=0
            # Every invertible submatrix is solved. The final result is also bounded by the LP.
            idx=supp[nonsing]
            mat=mat[nonsing]
            if not len(idx):
                continue
            for bits in product((0,1) if error else (0,),repeat=k):
                side=np.where(bits,upper[active],lower[active])
                weights=np.linalg.solve(mat,np.broadcast_to(side[None,:,None],(len(mat),k,1)))[:,:,0]
                values=np.einsum('msk,sk->sm',a[:,idx],weights)
                valid=(np.all(weights>=-2e-10,axis=1) & np.all(values>=lower-2e-10,axis=1)
                       & np.all(values<=upper+2e-10,axis=1))
                if not valid.any():
                    continue
                count+=int(valid.sum())
                hs=h0[:,None]-np.einsum('msk,sk->ms',g[:,idx[valid]],weights[valid])
                norms=np.mean(hs**2,axis=0)
                j=np.argmax(norms)
                if norms[j]>best:
                    best=norms[j]
                    support=idx[valid][j]
                    w=weights[valid][j]
                    witness=(support,w,hs[:,j])
                    cond_max=float(np.linalg.cond(mat[valid][j]))
    if lower.max()<=0 and base_norm>best:
        best=base_norm
        witness=(np.array([],dtype=int),np.array([]),h0)
    if witness is None or best>jensen+5e-9:
        raise ValueError("Inconsistent independent bounds.")
    support,w,h=witness
    target=measured["T"]
    physical=h.min()>0
    out=dict(names=probe_names,steady_error=error,time_relative_error=moment_error,
             loss=d.tolist(),T=target,max_relaxed=best,jensen_upper=jensen,
             surplus_fraction=(target-best)/target,lp_surplus_fraction=(target-jensen)/target,
             vertex_count=count,support=support.tolist(),weight=w.tolist(),
             physical=bool(physical),active_condition=cond_max,forward_error=None)
    if not physical:
        return out
    def check_field(hx):
        source=c-np.linalg.solve(green,hx)
        q=source/hx
        # Clipping here only removes roundoff in sites with exactly zero effective source.
        if np.min(q)<-2e-7:
            raise ValueError("Negative local rate in a physical witness.")
        z,k0,_,_=depth_inputs(nz)
        tested=solve_1d(k0+np.maximum(q,0),c,10/nz,measured["s"])
        return float(np.max(abs(tested-hx))), (1-rows@tested).tolist()
    out["forward_error"],out["extreme_losses"]=check_field(h)
    # hbar is feasible via the exact averaged positive potential. Convex interpolation
    # between hbar and the extremizer remains feasible in source variables.
    if best>=target and np.mean(hbar**2)<=target:
        t=brentq(lambda t:np.mean(((1-t)*hbar+t*h)**2)-target,0,1)
        mix=(1-t)*hbar+t*h
        fe,loss=check_field(mix)
        out["equivalent_1d"]=dict(fraction=t,loss=loss,T=np.mean(mix**2),forward_error=fe)
    return out


def main():
    path = OUT/"sheet-64-49-24-20261201-D0_20_100-s0_1_5.json"
    study=json.loads(path.read_bytes())
    row=next(r for r in study["rows"] if r["D_parallel"]==20 and r["s"]==0)
    result=[]
    for names in (["matched"],["405/45"],["matched","405/45"],
                  ["matched","405/45","405/0"],["matched","405/45","365/0"]):
        for err in (0.,0.0002,.001,.003,.01):
            result.append(moment_bound(row,names,err))
    return result

if __name__=="__main__":
    out=main()
    (OUT/"probe-bounds.json").write_text(json.dumps(out,indent=2,allow_nan=False)+"\n")
    for r in out:
        print(r["names"],r["steady_error"],round(r["surplus_fraction"],6),
              round(r["lp_surplus_fraction"],6),bool(r.get("equivalent_1d")))
