"""Integrated-yield readout of the single-state occupation distribution."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from theory_lab.window_deletion.channel_audit import RUN, generator, read_model
from theory_lab.window_deletion.holdout_predictions import calculate, table
from theory_lab.window_deletion.rate_intervals import network, names, rows


def infer(gamma,r1,r2,z1):
    ratio=r2/r1
    if not 1<ratio<gamma: return None
    x=(gamma-ratio)/(gamma*(ratio-1))
    return x/z1, r1*(1+x)/x


def analyze(K,c,h):
    n=len(K);p=np.eye(n)[0];v=np.linalg.solve(K,p);col=np.linalg.solve(K,np.eye(n)[h])
    m=col[h];q=v[h]/m*(c@col);eta=c@v;f=q/eta
    z1,z2=.5/m,2/m
    measured=[]
    for z in [z1,z2]:
        altered=K.copy()
        altered[h,h]+=z
        observed=float(1-c@np.linalg.solve(altered,p)/eta)
        assert abs(observed-f*z*m/(1+z*m))<1e-7
        measured.append(observed)
    a,b=measured;pair=infer(z2/z1,a,b,z1)
    assert pair and abs(pair[0]/m-1)<1e-5 and abs(pair[1]-f)<1e-6
    nuisance=[]
    # Worst ratios over an independently bounded absolute loss fraction +/- 0.01.
    for dr in [.001,.005,.01]:
        lo=(b-dr)/(a+dr) if a+dr>0 else 0
        hi=(b+dr)/(a-dr) if a>dr else np.inf
        gamma=z2/z1
        limits=[max(0.,(gamma-hi)/(gamma*(hi-1)*z1)) if 1<hi<gamma else 0.,
                (gamma-lo)/(gamma*(lo-1)*z1) if 1<lo<gamma else None]
        nuisance.append(dict(abs_error_in_each_fraction=dr,tau_local_us=limits))
    return dict(yield_unquenched=eta, photon_fraction_visiting=f,mean_occupation_us=m,
                expected_visits_after_first=m*K[h,h], half_saturation_s_inv=1e6/m, design_s_inv=[1e6*z1,1e6*z2],
                fractional_deficits=measured, inverse_recovered=list(pair), uncertainty=nuisance)


if __name__=="__main__":
    results={}
    for name in ("DQAO","DABNA-1"):
        j,loss,c=read_model(name)
        results[name]=analyze(generator(j,loss),c,3)
    for name,row in zip(names,rows):
        j,c,n=network(row,row[2:])
        results["OQAO "+name]=analyze(generator(j,c+n),c,1)
    for i,row in enumerate(calculate()):
        K=generator(np.array(row["jumps_per_us"]),np.array(row["total_loss_per_us"]))
        c=np.array([table()["kF(S1→S0)"][i]*1e-6,0,0])
        results[row["sample"]]=analyze(K,c,2)
    (RUN/"selective-quench.json").write_text(json.dumps(results,indent=2)+"\n")
    for name,row in results.items():print(name,round(row["photon_fraction_visiting"],5),round(row["half_saturation_s_inv"],1))
