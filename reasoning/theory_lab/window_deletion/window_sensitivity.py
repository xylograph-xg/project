"""Replay contiguous sub-windows of the pre-registered grid without changing its score."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from theory_lab.window_deletion.channel_audit import RUN, PREVIOUS, generator
from theory_lab.cross_material_kinetics.window import project, modes, bin_signal


def fit(y,centres):
    if np.min(y)<=0: return None
    w=(centres-centres.mean())/sum((centres-centres.mean())**2)
    k=-w@np.log(y)
    return float(1/k) if k>0 else None


def scan(edges,obs,full,red):
    rows=[]
    for a in range(len(edges)-1):
        for b in range(a+4,len(edges)):
            centres=(edges[a:b]+edges[a+1:b+1])/2
            p,f,s=[fit(np.asarray(x)[a:b],centres) for x in (obs,full,red)]
            rows.append(dict(window=[edges[a],edges[b]],measured_us=p,full_us=f,static_us=s,
                             model_error_pct=100*(s/f-1) if s and f else None,
                             observed_error_pct=100*(s/p-1) if s and p else None))
    return rows


def main():
    edges=np.arange(10.,101.,5.)
    centres=(edges[1:]+edges[:-1])/2
    allrows={}
    for o in json.loads((PREVIOUS/"oqao.json").read_text()):
        opt=o["optical"]
        allrows["OQAO "+o["sample"]]=scan(edges,o["measured_bins"],opt["core_full"]["bin_flux_per_us"],
                                           opt["core_schur"]["bin_flux_per_us"])
    curves={}
    for p in json.loads((RUN/"hu-prediction.json").read_text()):
        K=generator(np.array(p["jumps_per_us"]),np.array(p["total_loss_per_us"]))
        init=np.eye(3)[0]
        c=init.copy()
        reduced=project(K,2,init,c)[:3]
        curves[p["sample"]]=[bin_signal(*modes(A,initial,read),edges,[0.],[1.])
                             for A,initial,read in [(K,init,c),reduced]]
    for o in json.loads((RUN/"hu-observations.json").read_text()):
        allrows[o["sample"]+" "+o["matrix"]]=scan(edges,o["observation"]["bin_means"],*curves[o["sample"]])
    summary={}
    for name,records in allrows.items():
        def acceptable(r,key):
            return r[key] is not None and abs(r[key])<=10
        summary[name]=dict(windows=len(records),
                           static_within_model_10pct=sum(acceptable(r,"model_error_pct") for r in records),
                           static_within_obs_10pct=sum(acceptable(r,"observed_error_pct") for r in records),
                           obs_nondecaying=sum(r["measured_us"] is None for r in records),
                           three_subwindows=[r for r in records if r["window"] in [[10,40],[40,70],[70,100]]])
        print(name,[(r["window"],r["measured_us"]) for r in summary[name]["three_subwindows"]])
    (RUN/"window-sensitivity.json").write_text(json.dumps(dict(summary=summary,scans=allrows),indent=2)+"\n")


if __name__=="__main__":
    main()
