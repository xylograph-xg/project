"""Test jointly the dose-dependent total PH, mode and decay from the same reaction paths."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import hashlib
import io
import zlib
import numpy as np
from theory_lab.npb_encounters import BLOCK,DENSITY,GATES,RULE,SOURCE,check,db_open
from theory_lab.npb_walks import OUT


def calculate():
    decay=json.loads((OUT/"npb-ph-decays.json").read_bytes())
    sha=hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    results=[]
    rng=np.random.default_rng(90221)
    with db_open() as db:
        for key in db.execute("select distinct L,T,w,tau from runs order by L,T,w,tau").fetchall():
            length,t,shell,tau=key
            batches=list(db.execute("select sha,data from runs where (L,T,w,tau)=(?,?,?,?) order by b",key))
            if any(tag!=sha for tag,_ in batches):
                raise ValueError("encounter source changed")
            a=np.array([np.load(io.BytesIO(zlib.decompress(blob)),allow_pickle=False) for _,blob in batches])
            for block in a:
                check(block)
            n=len(a)
            weights=rng.multinomial(n,np.ones(n)/n,size=160)
            weights=np.vstack([np.ones(n),weights])
            # Absolute intensities pooled first, then obtain same-temperature ratios.
            n_alive=np.einsum('rb,bgdm->rgdm',weights,a[...,1],optimize=True)
            iz=np.searchsorted(GATES,[10,30,105,250])
            for d,frac in enumerate(DENSITY):
                for rule in range(3):
                    count=n_alive[:,:,d,rule]
                    if np.min(count[:,iz[0]])<=0:continue
                    ratios=count[:,iz[1:]]/count[:,iz[0],None]
                    control=n_alive[:,iz[2],d,0]
                    retained=np.divide(count[:,iz[2]],control,out=np.ones_like(control),where=control>0)
                    if d>0:
                        # Integrate piecewise-linear PH between stored 5, 10 and 20 ms gates.
                        # 6--10 ms contributes 1.6*N5+2.4*N10; 10--11 adds .95*N10+.05*N20.
                        gate_counts=1.6*n_alive[:,3]+3.35*n_alive[:,4]+.05*n_alive[:,5]
                        lo=gate_counts[:,d-1,rule]
                        sign=lo>0
                        scale=a[0,0,d,rule,0]/a[0,0,d-1,rule,0]
                        slope=np.log(gate_counts[sign,d,rule]/lo[sign])/np.log(scale)
                    else:
                        slope=None
                    results.append(dict(L=length,T=t,shell=shell,tau=tau,boxes=BLOCK*n,
                             fraction=frac,rule=RULE[rule],relative_windows_ms=[30,105,250],
                             predicted=ratios[0].tolist(),intervals=np.quantile(ratios[1:],[.025,.975],axis=0).T.tolist(),
                             observed=[decay[str(t)]["relative_to_10ms"][i] for i in (3,5,6)] if t!=12 else None,
                             retained_105=retained[0],dose_secant_6_to_11ms=slope[0] if slope is not None else None))
    (OUT/"density-decay.json").write_text(json.dumps(results,indent=2,allow_nan=False)+"\n")


if __name__=="__main__":
    calculate()
