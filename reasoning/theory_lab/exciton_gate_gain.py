"""A projective three-gate closure test with a protected observable mode."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from scipy.linalg import eigvals, null_space

from theory_lab.exciton_basin_network import OUT
from theory_lab.exciton_projection import bins, gate_matrices, hankel, mixing, reference


def pencil(y):
    predicted=y[1]@np.linalg.solve(y[0],y[1])
    eig=eigvals(y[2],predicted)
    assert abs(eig.imag).max()<1e-8 and eig.real.min()>0
    return np.sort(eig.real)


def checks():
    rng=np.random.default_rng(688021)
    j=bins(); cases=[];err=0.
    for hidden in (False,True):
        a=reference(hidden);y=gate_matrices(a,j,.8,.65)
        base=pencil(y)
        assert abs(base[0]-1)<1e-13
        for _ in range(100):
            u=mixing(rng.uniform(.2,1.))*np.array([.8,1.])[:,None]
            v=mixing(rng.uniform(.2,1.))*np.array([1.3,.7])
            gains=np.exp(rng.uniform(-2.5,2.5,3))
            measured=gains[:,None,None]*(u@y@v)
            vals=pencil(measured); factor=gains[0]*gains[2]/gains[1]**2
            err=max(err,float(np.max(abs(vals/factor-base))))
        faulty=y*np.array([1.,1.8,.8])[:,None,None]
        cases.append(dict(hidden=hidden,absolute_eigenvalues=base.tolist(),
                          projective_spread=base[-1]/base[0],
                          naive_gain_drift_sigma3=float(np.linalg.svd(hankel(faulty),compute_uv=False)[2])))
    assert err<1e-10 and cases[1]['projective_spread']>1.1
    return dict(cases=cases,max_calibration_error=err)


def false_negative():
    # Two bands contain the same slow / fast dark subpopulations, with no interband hopping.
    env=np.array([[.4,-.3],[-.3,1.6]])
    j=bins();a=np.kron(np.eye(2),env)
    y=gate_matrices(a,j,.8,.65)
    eig=pencil(y)
    coupling=np.linalg.norm(j.T@a@null_space(j.T))
    assert coupling>.5 and abs(eig[0]-eig[1])<1e-12 and eig[0]>1.
    return dict(absolute_eigenvalues=eig.tolist(),projective_spread=eig[-1]/eig[0],
                coupling=coupling)


if __name__=='__main__':
    (OUT/'gate-gain.json').write_text(json.dumps(dict(verified=checks(),counterexample=false_negative()),
                                                 indent=2,allow_nan=False)+'\n')
