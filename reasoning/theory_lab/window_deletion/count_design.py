"""A finite-sample count budget for two predeclared three-gate shape contrasts."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import math
import numpy as np
from theory_lab.window_deletion.channel_audit import RUN


def design(actual, predicted, extra_background, alpha=.025, miss=.10):
    r=predicted["ratio"]
    labels=np.array([1.,-1.-r,r])
    p=np.array(actual["bands"])/sum(actual["bands"])
    p=(1-extra_background)*p+extra_background/3
    effect=abs(labels@p)
    width=np.ptp(labels)
    n=math.ceil((width/effect)**2/2 * (math.sqrt(math.log(2/alpha))+math.sqrt(math.log(1/miss)))**2)
    threshold=width*math.sqrt(math.log(2/alpha)/(2*n))
    return dict(contrast=labels.tolist(),mean_effect=effect, gate_probabilities=p.tolist(),
                false_positive_per_model=alpha,miss_at_design_shape=miss, total_gated_photons=n,
                two_sided_rejection_cutoff=threshold,
                miss_bound=math.exp(-2*n*(effect-threshold)**2/width**2))


if __name__=="__main__":
    data=json.loads((RUN/"background.json").read_text())[0]
    out={}
    for extra in [0.,.25,.5,.75]:
        out[str(extra)]={tag:design(data["contrast"],pred,extra) for tag,pred in data["model_contrasts"].items()}
        print(extra,{k:v["total_gated_photons"] for k,v in out[str(extra)].items()})
    (RUN/"count-design.json").write_text(json.dumps(out,indent=2)+"\n")
