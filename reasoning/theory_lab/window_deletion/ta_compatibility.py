"""Cross-readout necessary condition for a reversible network with one feeder into S."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import itertools
import json

import numpy as np
from scipy.linalg import expm
from scipy.optimize import brentq
from theory_lab.window_deletion.channel_audit import PREVIOUS, RUN, generator
from theory_lab.window_deletion.rate_intervals import EDGES, PERIOD, exact, measured_kernel, network, rows

TA_PERIOD = 1.e6/700.
PERIOD_FACTOR = TA_PERIOD/PERIOD


def bound(ta_ratio):
    if ta_ratio>=1.:
        return 1.
    return PERIOD_FACTOR*ta_ratio/(1+(PERIOD_FACTOR-1)*ta_ratio)


def comparisons(times, levels, pl, delays):
    # Worst chronological order over every nonnegative IRF weight in the measured core.
    early_end = EDGES[1]-min(delays)
    late_start = EDGES[-2]-max(delays)
    observed = pl[-1]/pl[0]
    records = []
    for a,b in itertools.combinations(range(len(times)),2):
        slack = min(times[a]-early_end, late_start-times[b])
        if slack < 0:
            continue
        case = dict(early_us=times[a], late_us=times[b], TA_kernel_symmetric_slack_us=slack)
        if min(levels[a],levels[b]) <= 0:
            records.append(dict(**case, status="nonpositive TA endpoint; unresolved"))
            continue
        ratio = levels[b]/levels[a]
        limit = bound(ratio)
        factor = observed/limit
        case.update(TA_ratio=ratio, plain_upper=PERIOD_FACTOR*ratio, upper_PL_ratio=limit,
                    PL_ratio_over_bound=factor, status="exceeds" if factor>1. else "compatible")
        if factor>1.:
            def margin(delta):
                attenuation=(1-delta)/(1+delta)
                return observed*attenuation-bound(ratio/attenuation)
            case['four_value_relative_error_to_equality']=brentq(margin,0.,.9999)
            case['constant_PL_offset_to_subtract']=(pl[-1]-limit*pl[0])/(1-limit)
            target = observed/(PERIOD_FACTOR-(PERIOD_FACTOR-1)*observed)
            if target<1.:
                case['constant_TA_offset_to_add']=(target*levels[a]-levels[b])/(1-target)
        records.append(case)
    return dict(first_last_PL_ratio=observed,comparisons=records)


def check_models(kernel, native_times):
    rng=np.random.default_rng(1098)
    worst=0.
    for row in rows:
        for _ in range(35):
            times=np.array(row[2:])*np.exp(rng.uniform(-2.,2.,5))
            pl=exact(row,times,kernel)
            j,c,n=network(row,times)
            k=generator(j,c+n)
            init=np.linalg.solve(np.eye(3)-expm(-k*TA_PERIOD),np.array([1.,0.,0.]))
            E=np.array([(expm(-k*t)@init)[1] for t in native_times])
            records=comparisons(native_times,E,pl,kernel[0])['comparisons']
            worst=max(worst,max(x['PL_ratio_over_bound'] for x in records))
    assert worst<1.+1e-7
    return dict(models=4*35, maximum_ratio_to_bound=worst)


def main():
    si=json.loads((PREVIOUS/'oqao.json').read_text())
    panels=json.loads((RUN/'oqao-figure5.json').read_text())
    ta=json.loads((RUN/'ta-shape.json').read_text())
    kernel=measured_kernel()
    out={}
    for p,s in zip(si,ta):
        name=p['sample']
        assert name==s['sample']
        e=s['TA_measured_early']
        traces={'SI_S2':p['measured_bins'],'Fig5_ink_center':panels[name]['mid_gates_in_pixel_height']}
        out[name]={key:comparisons(e['native_us'],e['native_y'],y,kernel[0]) for key,y in traces.items()}
    result=dict(period_factor=PERIOD_FACTOR, PL_IRF_support_us=[min(kernel[0]),max(kernel[0])],
                first_PL_gate_us=EDGES[:2].tolist(),last_PL_gate_us=EDGES[-2:].tolist(),
                samples=out, simulation_check=check_models(kernel,ta[0]['TA_measured_early']['native_us']))
    (RUN/'ta-compatibility.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    for name, entry in out.items():
        for key,row in entry.items():
            usable=[x for x in row['comparisons'] if 'upper_PL_ratio' in x]
            worst=max(usable,key=lambda x:x['PL_ratio_over_bound'])
            print(name,key,sum(x['status']=='exceeds' for x in usable),len(usable),
                  worst['PL_ratio_over_bound'],worst['early_us'],worst['late_us'])


if __name__=='__main__':
    main()
