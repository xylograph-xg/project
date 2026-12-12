"""How much independent log-shape uncertainty can an accepted reduction tolerate?"""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from theory_lab.window_deletion.channel_audit import RUN, PREVIOUS
from theory_lab.window_deletion.window_bounds import weights
from theory_lab.cross_material_kinetics.window import bin_signal, modes
from theory_lab.window_deletion.channel_audit import generator


def budget(full,reduced,edges):
    kf,kr=1/full,1/reduced
    scale=sum(abs(weights(edges)))
    out=dict(full_us=full,reduced_us=reduced,model_error_pct=100*(kf/kr-1),sum_abs_weights_per_us=scale)
    for tol in (.05,.10):
        allowed=(tol*kr-abs(kf-kr))/scale
        out[f"abs_log_residual_{int(tol*100)}pct"]=float(allowed) if allowed>=0 else None
        out[f"relative_factor_{int(tol*100)}pct"]=float(np.expm1(allowed)) if allowed>=0 else None
    return out


if __name__=="__main__":
    short=np.arange(1.,31.)
    long=np.arange(10.,101.,5.)
    data={}
    for o in json.loads((RUN/"channel-audit.json").read_text()):
        m=o["predictions"]
        data[o["source"]]=budget(m["full"]["primary_us"],m["static"]["primary_us"],short)
    for o in json.loads((PREVIOUS/"oqao.json").read_text()):
        m=o["optical"]
        data["OQAO "+o["sample"]]=budget(m["core_full"]["fit_us"],m["core_schur"]["fit_us"],long)
    for o in json.loads((RUN/"hu-prediction.json").read_text()):
        m=o["readouts"]["fluorescence"]["lifetime_us"]
        data[o["sample"]]=budget(m["full"],m["static"],long)
        j=np.array(o["jumps_per_us"])
        K=generator(j,np.array(o["total_loss_per_us"]))
        pole,amp=modes(K,np.eye(3)[0],np.array([1.,0.,0.]))
        shape=bin_signal(pole,amp,long,[0],[1])
        first_to_last=shape[0]/shape[-1]
        b=data[o["sample"]]
        b["full_first_to_last_gate"]=float(first_to_last)
        b["positive_background_ceiling_fraction_of_first_for_uncentred_log_guarantee"]=b["relative_factor_10pct"]/first_to_last
    (RUN/"calibration-budget.json").write_text(json.dumps(data,indent=2)+"\n")
    for k,v in data.items():print(k,v["model_error_pct"],v["relative_factor_10pct"])
