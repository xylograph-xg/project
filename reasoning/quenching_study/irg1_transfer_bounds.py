"""Compare absolute yields with the independent annihilation scale and thin-film time traces."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import brentq

from .irg1_quantum_yield import ERROR,LENGTH,YIELD,analysis,cap_and_length
from .same_film import RUN


def main():
    need=1-(YIELD[0]+ERROR[0])/(YIELD[1]-ERROR[1])
    td=json.loads((RUN/'irg1-compatibility.json').read_bytes())
    table=[]
    for row in td['fits']:
        if row['D'] is None or row['reference']=='same' or not row['free_amplitudes']:
            continue
        D=row['D']
        hi=[v[1] for v in row['independent']['boxes'][-1]['speed_intervals']]
        for k in (1.,1.15,1.3):
            ell=np.sqrt(D/k)
            # Any nonnegative absorption profile has average collection
            # probability no greater than that for generation at the reactive wall.
            S=need/(1-need)*np.sqrt(D*k)*np.tanh(60/ell)
            uniform=cap_and_length(60,ell,0.)[0]
            table.append(dict(D=D,k=k,reference_speed=row['reference'],thin_speed_upper=hi,
                              minimum_S_any_G=S,min_scatter_lower_bound=max(1.,S/min(hi)),
                              perfect_uniform_capacity=uniform))
    exact=[analysis(R,0.,YIELD[:2],np.zeros(2),True) for R in (1.,1.1,np.inf)]
    def mid_gap(R):
        # Exact endpoint readings with heterogeneous speeds. Lowest possible
        # middle-film yield determines first contact for these inputs.
        return analysis(R,0.,YIELD[:2],np.zeros(2),True)['forecast_140'][0]-.54
    rcrit=brentq(mid_gap,1.1,5.,xtol=2e-8)
    (RUN/'irg1-transfer-bounds.json').write_text(json.dumps(dict(
        required_d60=need,uniform_S_lower_over_k=60*need/(1-need),rows=table,
        exact_endpoints=exact,uniform_scatter_exact_three=rcrit,
        calibrated_rates="The bulk rate is a sensitivity input. The 180 nm paper rate is effective.",
        thin_fit="Unknown independent amplitudes, log halfwidth .15, same reference for the thin pair."),
        indent=2,allow_nan=False)+'\n')
    print(rcrit, [r for r in table if r['reference_speed']==4 and r['k']==1.15])

if __name__=='__main__':
    main()
