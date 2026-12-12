"""Uncertainty in two integrated selective-quenching measurements before window PL."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from theory_lab.window_deletion.channel_audit import RUN, generator, read_model
from theory_lab.window_deletion.holdout_predictions import calculate,table
from theory_lab.cross_material_kinetics.window import modes,project
from theory_lab.window_deletion.window_bounds import integral,shared_rates,weights


def infer_upper(doses,deficits,error):
    z1,z2=np.array(doses)*1e-6
    a,b=deficits
    if a<=error: return None
    g=z2/z1
    lower_ratio=(b-error)/(a+error)
    upper_ratio=(b+error)/(a-error)
    if lower_ratio<=1 or lower_ratio>=g: return None
    def moment(r): return (g-r)/(g*(r-1)*z1)
    mhi=moment(lower_ratio)
    mlo=moment(upper_ratio) if upper_ratio<g else 0.
    fhi=min(1.,(a+error)*(1+z1*mlo)/(z1*mlo)) if mlo>0 else 1.
    return mhi,fhi


def certificate(poles,amp,edges,m,f):
    # The static model supplies only conditional-on-detection arrival times.
    area=sum(amp/poles)
    amp=amp/area
    offsets=m*np.geomspace(1e-4,1000,401)
    bounds=[]
    for edge in edges:
        d=np.r_[0.,offsets,edge]
        bounds.append(min(integral(poles,amp,edge-d,np.full_like(d,edge))+f*np.exp(-d/m)))
    P=integral(poles,amp,edges[:-1],edges[1:])
    k=-weights(edges)@np.log(P)
    interval=shared_rates(P,np.array(bounds),edges)
    return (100*(interval/k-1)).tolist() if interval is not None and interval[0]>0 else None


def run():
    quench=json.loads((RUN/"selective-quench.json").read_text())
    examples=[]
    for name in ("DQAO","DABNA-1"):
        j,l,c=read_model(name)
        examples.append((name,generator(j,l),c,3,np.arange(1.,31.)))
    for i,data in enumerate(calculate()):
        j=np.array(data["jumps_per_us"]); l=np.array(data["total_loss_per_us"])
        c=np.array([table()["kF(S1→S0)"][i]*1e-6,0.,0.])
        examples.append((data["sample"],generator(j,l),c,2,np.arange(10.,101.,5.)))
    output={}
    for name,K,c,h,edges in examples:
        A,b,read,_=project(K,h,np.eye(len(K))[0],c)
        poles,amp=modes(A,b,read)
        o=quench[name]
        records=[]
        for err in (0.,.001,.005,.01,.02):
            bound=infer_upper(o["design_s_inv"],o["fractional_deficits"],err)
            interval=certificate(poles,amp,edges,*bound) if bound else None
            records.append(dict(absolute_deficit_error=err,m_and_f_upper=bound,relative_lifetime_pct=interval))
        output[name]=records
        print(name,records[3])
    (RUN/"quench-certificate.json").write_text(json.dumps(output,indent=2)+"\n")


if __name__=="__main__":
    run()
