"""Repeat sheet draws at fixed density and check convergence on the same particle positions."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np

from .lateral_sheet import OUT, observe, point_sheet


def collect(nx,nz,n_holes,seeds):
    rows = []
    for seed in seeds:
        box, q = point_sheet(nx,nz,n_holes,seed)
        r = observe(q,box,20.,0.)
        compact = {key:r[key] for key in ("loss","homogeneous_loss","variance_fraction",
                                           "bin_bounds","relative_residual")}
        rows.append(dict(seed=seed, **compact))
    return dict(nx=nx,nz=nz,n_holes=n_holes,box_nm=box,results=rows)


def summarize(rows):
    return {key:dict(mean=np.mean(values),sample_sd=np.std(values,ddof=1),
                     range=[min(values),max(values)],se=np.std(values,ddof=1)/np.sqrt(len(values)))
            for key in ("variance_fraction","loss")
            for values in [[r[key] for r in rows]]}


def main():
    trials = []
    for holes, nx in ((64,49),(256,97)):
        block=collect(nx,24,holes,range(301,317))
        block["summary"]=summarize(block["results"])
        trials.append(block)
    mesh=[collect(nx,nz,64,[20261201]) for nx,nz in ((33,16),(49,24),(65,48),(97,64))]
    return dict(diffusion_parallel_nm2_us=20.,s_per_us=0.,trials=trials,mesh=mesh)

if __name__=="__main__":
    result=main()
    (OUT/"ensemble.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    for b in result["trials"]:
        print(b["n_holes"],b["summary"])
