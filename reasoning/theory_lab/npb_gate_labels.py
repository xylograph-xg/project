"""Compare opening- and center-labelled rectangular gates in the two NPB decay plots."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np

from theory_lab.npb_photon_balance import OUT, analysis, load_series
from theory_lab.npb_raw_gates import Gates, exclusive_witness, smooth_minimax


def run():
    ph,df = load_series(85)
    results = []
    for name, first, last in [('opening',1.,1.10),('center',.95,1.05)]:
        raw=Gates.from_curves(ph,df)
        raw.stop = last*raw.start
        raw.start = first*raw.start
        exact = exclusive_witness(raw)
        grid=raw.edges()
        grid=np.sort(np.r_[grid,(grid[:-1]+grid[1:])/2])
        eps,coef=smooth_minimax(raw,grid,.0001,.0001,0.)
        thresholds = {}
        for start in (1.,2.):
            gates=np.geomspace(start,300,10)
            # Scale k,c by the common lower dilation. The free-rate feasibility
            # test then depends on last/first only.
            thresholds[str(start)]=analysis(ph,df,gates,last/first-1)['required_tolerance']
        results.append(dict(label=name,first_factor=first,last_factor=last,
                            nine_window_pure_constant=thresholds,
                            first_actual_PH_gate=[raw.start[raw.ph][0],raw.stop[raw.ph][0]],
                            exact_marker_error=exact['max_marker_residual'],
                            shortest_exclusive_width_us=exact['min_private_width_us'],
                            pure_constant_raw_tolerance=eps))
    return results


if __name__=='__main__':
    (OUT/'gate-labels.json').write_text(json.dumps(run(),indent=2)+'\n')
