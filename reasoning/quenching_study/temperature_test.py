"""Common charge-shape feasibility with individual DCM and PL uncertainty intervals."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from scipy.optimize import brentq
from quenching_charge import Film, OUT, ETL, PL, SHEETS, TEMPERATURES, optical_constants, pump


def main():
    f=Film()
    nk=optical_constants()
    sensors=f.sensors([pump(nk[405],405,45,d,f.x) for d in ETL])
    fig=json.loads((OUT/'figures.json').read_text())
    sens=sensors@f.green
    pairs=[]
    for low in range(6):
        for high in range(low):
            ratio_hi=float(np.max(sens[high]/sens[low]))
            def upper(d,t):
                return 1-max(0,1-ratio_hi*d)**t
            ratios=sensors[high]/sensors[low]
            hilbert=ratios.max()/ratios.min()
            def transport_free(d,t):
                tilted=hilbert*d/(1-d+hilbert*d)
                return 1-(1-tilted)**t
            t=SHEETS[high]/SHEETS[low]
            centers=upper(1-PL[low],t)
            # If the two density intervals overlap, the fixed ordering is not guaranteed.
            guaranteed=fig[high]['sigma_interval'][0]>=fig[low]['sigma_interval'][1]
            tz=fig[high]['sigma_interval'][1]/fig[low]['sigma_interval'][0]
            outer=upper(1-fig[low]['pl_interval'][0],tz)
            def gap(scale,bound=upper):
                loss_low=1-PL[low]+scale*(PL[low]-fig[low]['pl_interval'][0])
                loss_high=1-PL[high]-scale*(fig[high]['pl_interval'][1]-PL[high])
                sig_low=SHEETS[low]-scale*(SHEETS[low]-fig[low]['sigma_interval'][0])
                sig_high=SHEETS[high]+scale*(fig[high]['sigma_interval'][1]-SHEETS[high])
                return loss_high-bound(loss_low,sig_high/sig_low)
            critical=brentq(gap,0,1) if guaranteed and gap(0)>0 and gap(1)<0 else None
            def free_gap(u):
                return gap(u,transport_free)
            free_scale=brentq(free_gap,0,1) if guaranteed and free_gap(0)>0 and free_gap(1)<0 else None
            pairs.append(dict(error_bar_scale=critical,odds_spread=hilbert,
                              transport_free_gap=free_gap(0),transport_free_error_scale=free_scale,low_C=TEMPERATURES[low],high_C=TEMPERATURES[high],pump_factor=ratio_hi,
                              max_high_from_centers=centers,high_observed=1-PL[high],
                              center_gap=1-PL[high]-centers,ordering_fixed=guaranteed,
                              box_gap=(1-fig[high]['pl_interval'][1]-outer) if guaranteed else None))
    shapes={'uniform':np.ones(len(f.x)), 'exponential 4 nm':np.exp(-f.x/4),
            'near 2 nm uniform':(f.x<=2).astype(float), 'far 2 nm uniform':(f.x>=8).astype(float),
            'external sheet a=3.585 nm':(f.x+3.585)**-4}
    feasible={}
    for label,shape in shapes.items():
        shape=shape/(f.w@shape)
        doses=[]
        intervals=[]
        for sensor,row in zip(sensors,fig):
            def loss(dose):
                return f.direct(sensor[None,:],shape*dose)[0]
            bounds=[brentq(lambda v:loss(v)-target,0,20) for target in (1-row['pl_interval'][1],1-row['pl_interval'][0])]
            doses.append(bounds)
            intervals.append([bounds[0]/row['sigma_interval'][1],bounds[1]/row['sigma_interval'][0]])
        lo=max(v[0] for v in intervals);hi=min(v[1] for v in intervals)
        entry=dict(shared=[lo,hi] if lo<=hi else None, lower=lo,upper=hi,by_temperature=intervals)
        if lo<=hi:
            k=(lo+hi)/2
            witness=[]
            for i,row in enumerate(fig):
                s_lo=max(row['sigma_interval'][0],doses[i][0]/k)
                s_hi=min(row['sigma_interval'][1],doses[i][1]/k)
                sigma=(s_lo+s_hi)/2
                pl=1-f.direct(sensors[i:i+1],shape*k*sigma)[0]
                assert s_lo<=s_hi and row['pl_interval'][0]<=pl<=row['pl_interval'][1]
                witness.append([sigma,pl])
            entry.update(k=k,witness_sigma_pl=witness)
        feasible[label]=entry
    out=dict(pairs=pairs,shared_shapes=feasible)
    (OUT/'temperature_test.json').write_text(json.dumps(out,indent=2)+'\n')
    print('center violations',sum(r['center_gap']>0 for r in pairs),'worst',max(pairs,key=lambda r:r['center_gap']))
    print({k:[v['lower'],v['upper']] for k,v in feasible.items()})


if __name__ == "__main__":
    main()
