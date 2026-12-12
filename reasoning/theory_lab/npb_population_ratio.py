"""Population-ratio contrast without an absolute triplet absorption calibration."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np

from theory_lab.npb_monotone_gates import bounds_at
from theory_lab.npb_photon_balance import OUT, load_series


def run():
    ph,df=load_series(85)
    ph=ph[(ph[:,0]>=1)&(ph[:,0]<=300)]
    df=df[(df[:,0]>=1)&(df[:,0]<=300)]
    times=ph[ph[:,0]<=df[-1,0],0]
    flo,fhi=bounds_at(df,times,.20)
    qlo,qhi=bounds_at(ph,times,.20)
    w=.2138
    timing=[]
    for candidate in (10,30,50,95,165,260):
        j=np.argmin(abs(times-candidate))
        # x_late/x_first, monotone gate-average envelope; instrument sensitivity cancels.
        ratio_max=(fhi[j]/qlo[j])/(flo[0]/qhi[0])
        if ratio_max >= 1:
            timing.append(dict(late_ms=times[j],early_ms=times[0],x_late_over_early_cap=ratio_max,
                               separated=False))
            continue
        corrected=(1-w)/(1-w*ratio_max)
        timing.append(dict(late_ms=times[j],early_ms=times[0],x_late_over_early_cap=ratio_max,
                           normalized_absorption_ratio_leak_max=corrected,
                           ideal_ratio_half_gap=(1-corrected)/2,
                           max_drift_factor_for_gap=1/np.sqrt(corrected),
                           nominal_ph_late_over_early=ph[j,1]/ph[0,1]))
    doses=[]
    for m in (1.,1.5,2.,3.,4.,5.):
        if m*w>=1:
            doses.append(dict(amplification=m,large_leak_already_excluded=bool(m*w>1)))
            continue
        corrected=(1-m*w)/(1-w)
        doses.append(dict(amplification=m,ratio_upper=corrected,ideal_half_gap=(1-corrected)/2,
                          drift_factor_limit=1/np.sqrt(corrected)))
    return dict(conditional_leak_floor=w,raw_tolerance=.20,time_pairs=timing,dose_pairs=doses)


if __name__=='__main__':
    (OUT/'population-ratio.json').write_text(json.dumps(run(),indent=2)+'\n')
