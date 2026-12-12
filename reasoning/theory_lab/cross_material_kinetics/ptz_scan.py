"""Trace-clock survival with the same preparation, including hidden starting mass."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
from theory_lab.cross_material_kinetics.paths import RUN

import numpy as np
from scipy.linalg import cho_factor, cho_solve, eigh

here = RUN
prior = here.parent / "midnight-20261202"
from scipy.sparse import coo_matrix, diags


def dataset(cut,scale):
    name=f'{cut}_{scale}.npz'
    with np.load(prior/'resolved'/name) as z:
        energy=z['energies'];rates=z['rates'];widths=z['width']
    with np.load(prior/'bath-modes'/name) as z:
        n=int(z['basis_size']);n0=len(z['energy0']);n1=len(z['energy1'])
        selection=np.r_[np.arange(n0),n+np.arange(n1)]
        e=np.r_[z['energy0'],z['energy1']]
        np.testing.assert_allclose(energy[selection],e,rtol=1e-9,atol=1e-7)
        pairs=[(z[f'i{k}'],z[f'j{k}']+n0,z[f'm{k}']) for k in range(3)]
    return e,rates[:,:,selection],widths,pairs,energy


def kinetic(e,pairs,temp,cutoff,modes,floor):
    # Unscaled gamma is a rate in s^-1; all edges simultaneously obey pi_i k_ij = pi_j k_ji.
    n=len(e);theta=.69503480049*temp;pi=np.exp(-(e-min(e))/theta);pi/=pi.sum()
    out=np.zeros(n);coup=None;active=0
    for mode in modes:
        i,j,m2=pairs[mode]
        keep=m2>=floor
        i,j,m2=i[keep],j[keep],m2[keep]
        diff=e[j]-e[i];gap=abs(diff)
        scalar=np.divide(gap, -np.expm1(-gap/theta),out=np.full(len(gap),theta),where=gap!=0)
        down=m2*scalar/100.*np.exp(-gap/cutoff)
        up=down*np.exp(-gap/theta)
        ij=np.where(diff>=0,up,down)
        ji=np.where(diff>=0,down,up)
        out+=np.bincount(i,ij,minlength=n)+np.bincount(j,ji,minlength=n)
        off=np.sqrt(ij*ji)
        active+=len(off)
        half=coo_matrix((off,(i,j)),shape=(n,n)).tocsr()
        coup=half if coup is None else coup+half
    L=diags(out)-coup-coup.T
    w=np.sqrt(pi)
    assert max(abs(L@w))<1e-10*max(1,out.max())
    return pi,L.tocsr(),active


def metrics(matrix, initial, readout):
    poles, modes = eigh(matrix, driver="evd")
    weights = (readout @ modes) * (initial @ modes)
    t = np.arange(10, 151, 5) * 1e-9
    signal = (
        np.exp(-t[:-1, None] * poles) * (-np.expm1(-5e-9 * poles) / (5e-9 * poles))
    ) @ weights
    return dict(
        mean_ns=float((weights / poles).sum() * 1e9),
        pole_s=float(poles[0]),
        amplitude=float(weights[0]),
        initial_survival=float(sum(weights)),
        fit_ns=float(-1 / np.polyfit((t[1:] + t[:-1]) * 5e8, np.log(signal), 1)[0]),
        signal=signal.tolist(),
        poles_per_s=poles.tolist(),
        survival_amplitudes=weights.tolist(),
    )


def run():
    e, rates, widths, edges, _ = dataset(2100, 1.0)
    pi, L, _ = kinetic(e, edges, 80, 300.0, [0, 1, 2], 1e-5)
    d = rates[list(widths).index(10.0)][0]
    matrix = (1e6 * L).toarray() + np.diag(d)
    rho = np.sqrt(pi)
    out = {"full": metrics(matrix, rho, rho), "thresholds": []}
    for threshold in (200, 500, 700):
        keep = e - e.min() <= threshold
        h = ~keep
        cross = matrix[np.ix_(h, keep)]
        U = -cho_solve(cho_factor(matrix[np.ix_(h, h)]), cross)
        reduced = matrix[np.ix_(keep, keep)] + cross.T @ U
        static = metrics(reduced, rho[keep] + U.T @ rho[h], rho[keep])
        # Hard deletion requires a replacement for hidden starts; here condition on retention.
        outgoing = -(cross.T @ rho[h]) / rho[keep]
        hard = metrics(
            matrix[np.ix_(keep, keep)] - np.diag(outgoing),
            rho[keep] / pi[keep].sum(),
            rho[keep],
        )
        out["thresholds"].append(
            dict(
                threshold_cm=threshold,
                hidden_mass=float(pi[h].sum()),
                static=static,
                hard_conditioned=hard,
            )
        )
    ref = json.loads((prior / "pole-visibility/2100_80_1e+06.json").read_text())
    assert np.isclose(ref["lambda_s"], out["full"]["pole_s"], rtol=1e-8)
    assert (
        abs(out["thresholds"][1]["static"]["pole_s"] / ref["lambda_s"] - 1 - 0.2232)
        < 0.0001
    )
    (here / "ptz.json").write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    run()
