"""Check uncertain E/L formation against the original OQAO electrical scenarios."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from scipy.optimize import brentq
from theory_lab.window_deletion.channel_audit import RUN, generator
from theory_lab.window_deletion.rate_intervals import network, measured_kernel, EDGES, PERIOD, names, rows
from theory_lab.cross_material_kinetics.window import modes, project, bin_signal
from theory_lab.window_deletion.window_bounds import weights


def curve(row,initial,kernel):
    j,c,n=network(row,row[2:])
    K=generator(j,c+n)
    K_s,b_s,c_s,_=project(K,1,initial,c)
    result=[]
    for A,b,read in [(K,initial,c),(K_s,b_s,c_s)]:
        pole,amp=modes(A,b,read)
        result.append(bin_signal(pole,amp,EDGES,*kernel,PERIOD))
    return np.array(result)


def rate(y):
    return -np.log(y) @ weights(EDGES)


def run():
    kernel=measured_kernel()
    output=[]
    for material,row in zip(names,rows):
        # x=0 injects triplets into L, x=1 injects them into E.
        late=curve(row,np.array([.25,0.,.75]),kernel)
        early=curve(row,np.array([.25,.75,0.]),kernel)
        opt=curve(row,np.array([1.,0.,0.]),kernel)
        x=np.linspace(0,1,1001)
        mixed=(1-x[:,None,None])*late+x[:,None,None]*early
        ks=rate(mixed)
        direction=np.diff(early/late,axis=1)
        upper_rates=[]
        for i in range(2):
            # For an interval of mixture fractions the count in any one bin is affine.
            # Box inclusion covers the entire interval between grid points.
            y=mixed[:,i,:]
            lo=np.minimum(y[:-1],y[1:])
            hi=np.maximum(y[:-1],y[1:])
            w=-weights(EDGES)
            lower=np.minimum(w*np.log(lo),w*np.log(hi)).sum(axis=1)
            upper=np.maximum(w*np.log(lo),w*np.log(hi)).sum(axis=1)
            upper_rates.append([min(lower),max(upper)])
        crossing={}
        for maximum in (.05,.10):
            def offset(z):
                f,s=rate((1-z)*late+z*early)
                return abs(f/s-1)-maximum
            crossings=[]
            for a,b in zip(x[:-1],x[1:]):
                if offset(a)*offset(b)<0:
                    crossings.append(brentq(offset,a,b))
            crossing[str(maximum)]=dict(pass_at_zero=bool(offset(0)<=0),transitions=crossings)
        negative=np.where(ks[:,0]<=0)[0]
        output.append(dict(sample=material, mixture="p=(.25,.75*x,.75*(1-x))",
                           PL_rates_per_us=rate(opt).tolist(), threshold_crossings=crossing, all_L_rate_per_us=ks[0].tolist(),
                           all_E_rate_per_us=ks[-1].tolist(),
                           contour_rate_bounds_per_us=upper_rates,
                           min_max_change_of_endpoint_ratio=np.column_stack((direction.min(axis=1),direction.max(axis=1))).tolist(),
                           nondecaying_full_x_sampled=[x[negative[0]],x[negative[-1]]] if len(negative) else None,
                           hard_deletion="disconnects delayed path; hidden initial E has undefined hard preparation without an additional choice"))
    (RUN/"preparation.json").write_text(json.dumps(output,indent=2)+"\n")
    for r in output: print(r["sample"],r["all_L_rate_per_us"],r["all_E_rate_per_us"],r["nondecaying_full_x_sampled"])


if __name__=="__main__":
    run()
