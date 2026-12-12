"""Test physically bounded relabelling of an existing late-state loss channel."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from scipy.optimize import brentq
from theory_lab.window_deletion.channel_audit import RUN, PREVIOUS, generator
from theory_lab.window_deletion.rate_intervals import EDGES,CENTRES,PERIOD,measured_kernel,network,names,rows
from theory_lab.cross_material_kinetics.window import bin_signal,lifetime,modes


def observed_shape(K,c,kernel):
    init=np.array([1.,0.,0.])
    poles,amp=modes(K,init,c)
    shape=bin_signal(poles,amp,EDGES,*kernel,PERIOD)
    return shape,float(c@np.linalg.solve(K,init))


def alternate(row,share,route,kernel):
    j,c,loss=network(row,row[2:])
    extracted=share*loss[2]
    loss[2]-=extracted
    if route=="direct_photon":
        c[2]+=extracted
    else:
        j[0,2]+=extracted
    K=generator(j,c+loss)
    shape,phi=observed_shape(K,c,kernel)
    init=np.array([1.,0.,0.]);poles,amp=modes(K,init,np.eye(3)[1])
    tt=np.array([13.60,91.44])
    e=np.exp(-tt[:,None]*poles)@amp
    return shape,phi,e[-1]/e[0]


def main():
    source=json.loads((PREVIOUS/"oqao.json").read_text())
    kernel=measured_kernel()
    out=[]
    for name,row,data in zip(names,rows,source):
        obs=np.array(data["measured_bins"]);goal=data["measured_fit_us"]
        res={}
        for route in ["direct_photon","late_RISC"]:
            def error(z):
                bins,_,_=alternate(row,z,route,kernel)
                return 1/lifetime(bins,CENTRES)-1/goal
            scan=np.linspace(0.,1.,101)
            errors=[error(z) for z in scan]
            roots=[brentq(error,a,b) for a,b,y,w in zip(scan,scan[1:],errors,errors[1:]) if y*w<0]
            def result(z):
                bins,phi,relative=alternate(row,z,route,kernel)
                shape=np.log(bins/obs)
                fractions=None
                if route=="direct_photon":
                    base=alternate(row,0.,route,kernel)[0]
                    fractions=((bins-base).reshape(3,6).sum(axis=1)/bins.reshape(3,6).sum(axis=1)).tolist()
                return dict(share=z,lifetime_us=lifetime(bins,CENTRES),integrated_yield=phi,
                            direct_late_photon_fraction_by_30us_gate=fractions,
                            centered_log_shape_rms=float(np.std(shape)),early_TA_late_early_ratio=relative,
                            first_to_last_bin=bins[0]/bins[-1])
            res[route]=dict(at_zero=result(0.),at_one=result(1.),solutions=[result(z) for z in roots])
        out.append(dict(sample=name,measured_us=goal,hypotheses=res))
        print(name,[(route,[(round(r["share"],4),round(r["integrated_yield"],4),round(r["centered_log_shape_rms"],3))
                            for r in v["solutions"]]) for route,v in res.items()])
    (RUN/"late-channel.json").write_text(json.dumps(out,indent=2)+"\n")


if __name__=="__main__":
    main()
