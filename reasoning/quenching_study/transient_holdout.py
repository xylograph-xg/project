"""Lock monotone one-dimensional fits before evaluating a held-out 405 nm angle."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import least_squares

from .lateral_sheet import OUT
from .lateral_transient import channels, histogram, line_spectrum, synthetic


def predictions(nz,angles,q,d):
    k,c,p=channels(nz,angles)
    baseline=histogram(*line_spectrum(k,c,p,d,np.zeros(nz)))
    quenched=histogram(*line_spectrum(k,c,p,d,q))
    ref=baseline.sum(axis=1)
    return np.r_[quenched/ref[:,None],baseline/ref[:,None]]


def profile(tag,x,z,edges):
    if tag=="steps":
        return np.repeat(np.cumsum(x[::-1])[::-1],np.diff(edges))
    # Average exponentials across a finite volume, including the first layer.
    dz=10/len(z)
    a,b,l1,l2,base=x
    edges=z-dz/2
    return (base+a*np.exp(-edges/l1)*(-np.expm1(-dz/l1))*l1/dz
            +b*np.exp(-edges/l2)*(-np.expm1(-dz/l2))*l2/dz)


def train():
    source=json.loads((OUT/"transient-65-48-96.json").read_bytes())
    truth=np.array(source["truth"])
    nz=96
    z=(np.arange(nz)+.5)*10/nz
    edges=np.array([0,1,2,3,5,8,12,17,21,24])*nz//24
    models=[]
    for tag in ("steps","exp_mixture"):
        for fixed in (False,True):
            if tag=="steps":
                x0=np.array([2.2,1.2,.5,.1,.1,.05,.05,.01,.15])
                lo=np.zeros(len(x0))
                hi=np.full(len(x0),80.)
            else:
                x0=np.array([5.,.4,.6,3.,.1])
                lo=np.array([0.,0.,.1,.1,0.])
                hi=np.array([80.,80.,20.,20.,80.])
            if not fixed:
                x0=np.r_[x0,8.]
                lo,hi=np.r_[lo,1.],np.r_[hi,100.]
            def get(x):
                return (profile(tag,x if fixed else x[:-1],z,edges),20. if fixed else x[-1])
            def objective(x):
                q,d=get(x)
                pred=predictions(nz,(45,0),q,d)
                return (np.sqrt(pred)-np.sqrt(truth)).ravel()*1000
            fit=least_squares(objective,x0,bounds=(lo,hi),max_nfev=170,ftol=1e-10,
                              gtol=1e-10,xtol=1e-10,x_scale="jac")
            q,d=get(fit.x)
            if np.max(np.diff(q))>1e-12:
                raise ValueError("Profile is not monotone.")
            models.append(dict(tag=tag,fixed_D=fixed,d=d,parameter=fit.x.tolist(),q=q.tolist(),
                               converged=fit.success,development_information=np.sum((fit.fun/1000)**2)))
    free=source["comparison"]["fitted"]
    models.append(dict(tag="unrestricted",fixed_D=False,d=free["diffusion"],
                       q=np.repeat(free["q"],np.diff(edges)).tolist(),
                       development_information=free["hellinger_sum"]))
    return models


def main():
    models=train()
    # Persist fits before calculating any target at 70 degrees.
    (OUT/"heldout-fits.json").write_text(json.dumps(models,indent=2)+"\n")
    truth,metadata=synthetic(65,48,380,angles=(70,))
    for model in models:
        q=np.array(model["q"])
        prediction=predictions(len(q),(70,),q,model["d"])
        s=np.sum((np.sqrt(truth)-np.sqrt(prediction))**2)
        total=model["development_information"]+s
        model.update(heldout_information=s,fraction_added=s/model["development_information"],
                     N0_required_three_angles=-np.log(1-.9**2)/total,
                     heldout_prediction=prediction.tolist())
    return dict(heldout_angle=70,synthetic=metadata,observed=truth.tolist(),models=models)

if __name__=="__main__":
    result=main()
    (OUT/"heldout-70.json").write_text(json.dumps(result,indent=2)+"\n")
    for row in result["models"]:
        print(row["tag"],row["d"],row["development_information"],
              row["heldout_information"],row["N0_required_three_angles"])
