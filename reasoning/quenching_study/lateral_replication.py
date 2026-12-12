"""Apply the same two-angle test to independent point sheets and to pooled light."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np

from .continuum_bounds import evaluate
from .lateral_moments import pulse_data
from .lateral_probes import optics
from .lateral_sheet import OUT


def two_angle_ratios(data):
    n=len(data["hbar"])
    g,c,profiles=optics(n,0.)
    p=np.array([profiles[tag] for tag in ("405/45","405/0")])
    b=p@(g@c)
    t=p@(g@g@c)
    return np.r_[(p@data["hbar"])/b,(p@data["wbar"])/t]


def evaluate_group(holes,nx):
    records=[]
    shifts=[]
    raw_T=[]
    ratios=[]
    for seed in range(301,317):
        data=pulse_data(nx,24,holes,seed,20.,0.)
        r=two_angle_ratios(data)
        bound=evaluate(24,4,r[:2],r[2:],.0002)
        records.append(dict(seed=seed,ratios=r.tolist(),raw_fraction=bound["raw_fraction"],
                            true_fraction=data["true_V"]/data["T"]))
        ratios.append(r)
        shifts.append(data["hbar"])
        raw_T.append(data["T"])
    ratios=np.array(ratios)
    def pooled(values):
        center=values.mean(axis=0)
        return evaluate(24,4,center[:2],center[2:],.0002)["raw_fraction"]
    mat=np.array(shifts)
    total_v=np.mean(raw_T)-np.mean(mat.mean(axis=0)**2)
    within=np.mean(raw_T)-np.mean(mat**2)
    between=np.mean(np.var(mat,axis=0))
    np.testing.assert_allclose(total_v,within+between)
    # Paired resampling of whole simulated fields retains dependence of all four observables.
    rng=np.random.default_rng(4395)
    boot=[pooled(ratios[rng.integers(0,len(ratios),len(ratios))]) for _ in range(200)]
    return dict(holes=holes,nx=nx,records=records,positive=sum(bool(r["raw_fraction"]>0) for r in records),
                macro_ratios=ratios.mean(axis=0).tolist(),macro_raw_lower_fraction=pooled(ratios),
                bootstrap_2p5_97p5=np.quantile(boot,[.025,.975]).tolist(),
                macro_true_fraction=total_v/np.mean(raw_T),between_profile_fraction=between/np.mean(raw_T))

if __name__=="__main__":
    result=[evaluate_group(64,49),evaluate_group(256,97)]
    (OUT/"replication.json").write_text(json.dumps(result,indent=2)+"\n")
    for group in result:
        print({k:v for k,v in group.items() if k!="records"})
