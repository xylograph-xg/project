"""Two reversible three-state models share Gibbs weights and high-state lifetime."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from theory_lab.window_deletion.channel_audit import RUN, generator
from theory_lab.window_deletion.window_bounds import compress, weights
from theory_lab.cross_material_kinetics.window import bin_signal, modes, project


def pulse_summary(K,c,t):
    p,s = modes(K, np.eye(len(K))[0], c)
    mass = bin_signal(p,s,t,[0],[1])*np.diff(t)
    return dict(lifetime_us=-1/(weights(t) @ np.log(mass)), photons_in_window=sum(mass),
                last_bin_photons=mass[-1], bin_mass=mass.tolist())


def example(to_s):
    pi = np.array([.0005,.9994,.0001])
    conduct = np.array([[0.,.005,to_s],[.005,0.,.5-to_s],[to_s,.5-to_s,0.]])
    j = conduct / pi
    assert np.allclose(j*pi,(j*pi).T)
    loss = np.array([50.,0.,0.])
    K = generator(j,loss)
    reduced,_,read,_ = project(K,2,np.eye(3)[0],loss)
    hard = generator(j[:2,:2],loss[:2])
    t = np.arange(10.,101.,5.)
    models={s:pulse_summary(A,c,t) for s,A,c in [
        ("hard",hard,loss[:2]),("static",reduced,read),("full",K,loss)]}
    o=compress(K,loss,2,t)
    # Induced non-self branches are genuine new jumps in the compressed model.
    # Until the first such jump, a shared hard and static trajectory coincide.
    effective = to_s*(.5-to_s)/.5
    extra = effective / pi[:2]
    prob_extra = extra @ np.linalg.solve(hard + np.diag(extra),np.eye(2)[0])
    return dict(pi=pi.tolist(),flow_matrix=conduct.tolist(),dwell_us=1/K[2,2],
                equivalent_series_conductance=effective, probability_first_extra=prob_extra,
                models=models, compressed_interval_pct=o["shared_error_interval_pct"])


if __name__ == "__main__":
    output = {label:example(c) for label,c in [("weak_bridge",1e-7),("strong_bridge",.25)]}
    (RUN/"reversible-example.json").write_text(json.dumps(output,indent=2)+"\n")
    for name,row in output.items():
        print(name,{k:(v["lifetime_us"],v["photons_in_window"]) for k,v in row["models"].items()},
              row["probability_first_extra"],row["compressed_interval_pct"])
