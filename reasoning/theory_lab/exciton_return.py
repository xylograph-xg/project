"""Local return, occupation and photon-yield calculations for disordered excitons."""
import json
from research_paths import RESEARCH
import numpy as np

OUT = RESEARCH / "exciton-return-disorder"


def generator(rates):
    matrix = np.array(rates, dtype=float)
    np.fill_diagonal(matrix, 0.)
    return matrix - np.diag(matrix.sum(axis=0))


def split_site(loss_minus_generator, source, i):
    """A first arrival flux, return probability, and the bare departure rate."""
    other = np.arange(len(source)) != i
    outside = loss_minus_generator[np.ix_(other, other)]
    coming = -loss_minus_generator[i, other]
    going = -loss_minus_generator[other, i]
    attempts = going.sum()
    hit = np.linalg.solve(outside.T, coming)
    return source[i] + hit @ source[other], hit @ going / attempts, attempts


def first_return():
    rates = np.array([[0., 4., .2], [1., 0., 2.], [2., .3, 0.]])
    losses = np.array([.5, 1., .1])
    source = np.array([.2, .6, .2])
    predictions = []
    for scaling in (.01, 1., 100.):
        varied = rates.copy()
        varied[:, 0] *= scaling
        m = np.diag(losses) - generator(varied)
        influx, back, attempts = split_site(m, source, 0)
        predicted = influx / (losses[0] + attempts * (1. - back))
        observed = np.linalg.solve(m, source)[0]
        assert abs(predicted - observed) < 1e-12
        predictions.append([scaling, influx, back, predicted])
    return predictions


def save(name, data):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / (name + ".json")).write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def reciprocal_marker():
    x = np.array([.2, 1., 1.8])
    weights = np.array([.4, .6])
    escape = np.array([.05, 2.])
    occ = (1 / (1 + x[:, None]*escape)) @ weights
    inverse = 1/occ
    curvature = inverse[1] - (inverse[0]+inverse[2])/2
    # A single host at zero energy, source only on this host, unit loss.
    def crossed(value):
        u, b = min(1., value), min(1., 1/value)
        return np.linalg.solve(np.eye(2) - generator([[0, b], [u, 0]]), [0, 1])[0]
    broken = 1 / np.array([crossed(v) for v in x])
    assert curvature > 0 and broken[1] < (broken[0]+broken[2])/2
    return dict(x=x.tolist(), inverse=inverse.tolist(), chord_gap=curvature,
                crossed_inverse=broken.tolist())


def ma(thermal_energies, couplings):
    """Miller–Abrahams generator, energy units kBT, symmetric bare rates."""
    e = np.asarray(thermal_energies)
    delta = e[:, None] - e[None, :]
    return generator(couplings * np.exp(-np.maximum(0., delta)))


def trap_scan():
    weights = np.array([[0, .01, 0], [.01, 0, 100], [0, 100, 0]])
    loss = np.array([1., .01, 1.e5])
    source = np.array([1., 0., 0.])
    rows = []
    for e in (-.2, 0., .2):
        m = np.diag(loss) - ma([-2., e, 2.], weights)
        a, r, u = split_site(m, source, 1)
        n = np.linalg.solve(m, source)
        e_lo, e_hi = np.exp(-2.), np.exp(-2.)
        b = .01*e_lo*np.exp(-e)
        effective = .01/(1+b) + 100*e_hi*np.exp(e)*1.e5/(1.e5+100)
        by_hand = (b/(1+b))/(.01+effective)
        assert np.isclose(by_hand, n[1], rtol=1e-12, atol=0)
        rows.append([e, n[1], a, .01+u*(1-r)])
    slope = np.log(rows[0][1]/rows[-1][1])/.4
    assert 1.99 < slope < 2
    return dict(thermal_energy_population_influx_denominator=rows, slope=slope)


def finite_step_checks():
    rng = np.random.default_rng(61201)
    slopes, arrival_ratios, denominator_ratios = [], [], []
    for _ in range(600):
        n = rng.integers(3, 11)
        e = rng.uniform(-4, 4, n)
        w = np.exp(rng.uniform(-3, 3, (n, n)))
        w = np.tril(w, -1)
        w = w + w.T
        s = rng.dirichlet(np.full(n, .4))
        k = np.exp(rng.uniform(-4, 4, n))
        step = rng.uniform(.01, 2.)
        records = []
        for offset in (0., step):
            moved = e.copy()
            moved[0] += offset
            m = np.diag(k)-ma(moved, w)
            p = np.linalg.solve(m, s)
            a, r, u = split_site(m, s, 0)
            den = k[0] + u*(1-r)
            # Unit voltage at i, all death channels lead to ground.
            mass = np.exp(-moved)
            lap = m*mass
            h = np.r_[1., np.linalg.solve(lap[1:, 1:], -lap[1:, 0])]
            cap = h @ lap @ h
            assert abs(cap/mass[0]-den) < 1.e-8*den
            records.append((p[0], a, den))
        ratios = np.log(np.array(records[0])/records[1])/step
        slopes.append(ratios[0])
        arrival_ratios.append(ratios[1])
        denominator_ratios.append(-ratios[2])
    for values, limit in ((slopes, 2), (arrival_ratios, 1), (denominator_ratios, 1)):
        assert min(values) >= -1e-9 and max(values) <= limit+1e-9
    return {name: [min(values),max(values)] for name,values in
            (("beta_multiple",slopes),("entrance",arrival_ratios),("departure",denominator_ratios))}


def marcus_checks():
    # Energies and lambda in units of kBT; rate prefactor sets time units.
    def population(start, stop, lam, step, k):
        values = []
        for offset in (0., step):
            e = np.array([start, stop+offset])
            delta = e[:, None]-e[None, :]
            rates = np.exp(-(lam+delta)**2/(4*lam))
            m = np.diag(k)-generator(rates)
            n = np.linalg.solve(m, [1., 0.])[1]
            values.append((n, rates[1, 0]))
        ratio = values[1][0]/values[0][0]
        capture = values[1][1]/values[0][1]
        lo = min(1., capture)
        hi = max(1., capture)
        c = np.exp(step)
        lower, upper = lo/(c*hi), hi/(c*min(lo, 1/c))
        assert lower-1e-12 <= ratio <= upper+1e-12
        return dict(occupation_ratio=ratio, lower=lower, upper=upper,
                    bath_slope=-np.log(ratio)/step, capture_ratio=capture)
    normal = population(0., -.4, 2., .6, [1.,1.])
    inverted = population(0., -7., 1., .4, [3.,3.])
    assert inverted["occupation_ratio"] > 1. and 0 < normal["bath_slope"] < 2.
    return dict(normal=normal, inverted=inverted)


def measurement_bound():
    e = np.array([-1., 0., 2.])
    w = np.array([[0., 1., .3], [1., 0., 5.], [.3, 5., 0.]])
    k = np.array([.3, 1., 4.])
    s = np.array([.8, .2, 0.])
    factor = 2.
    m = np.diag(k)-ma(e,w)
    a,r,u = split_site(m,s,1)
    alpha = s[1]/a
    f = k[1]/(k[1]+u*(1-r))
    diagonal = np.linalg.inv(m)[1,1]
    assert abs(diagonal*k[1]-f) < 1e-12
    improved = (alpha + (1-alpha)/factor)/(f+(1-f)*factor)
    e[1] += np.log(factor)
    ratio = np.linalg.solve(np.diag(k)-ma(e,w),s)[1]/np.linalg.solve(m,s)[1]
    assert .25 < improved <= ratio <= 1
    return dict(direct_fraction=alpha, local_loss=f, bare_bound=.25,
                optical_bound=improved, actual=ratio)


def ensemble_check():
    c = 2.
    w = np.array([[0., .01, 0.], [.01, 0., 100.], [0., 100., 0.]])
    k = np.array([1., .01, 1.e5])
    s = np.array([1., 0., 0.])
    def photon(e):
        return k[1]*np.linalg.solve(np.diag(k)-ma([-2., e, 2.], w), s)[1]
    ratio_sensitized = photon(np.log(c))/photon(0.)
    # Mix the source powers so each subensemble emits half the control photons.
    ratio = .5 + .5*ratio_sensitized
    direct_yield = 1.
    fraction = .5
    corrected = fraction/(c-(c-1)*direct_yield) + (1-fraction)/c**2
    naive = (fraction+(1-fraction)/c)/(c-(c-1)*direct_yield)
    assert corrected <= ratio < naive
    return dict(actual=ratio, direct_yield=direct_yield, direct_photon_fraction=fraction,
                naive_bound=naive, robust_bound=corrected, source_ratio=1/photon(0.))


def conditional_disorder():
    from numpy.polynomial.hermite import hermgauss
    w = np.array([[0, 1., 0], [1., 0, 1.], [0, 1., 0]])
    loss = np.diag([3., 2., 3.])
    source = [1., 0., 0.]
    grids = {order: hermgauss(order) for order in (16, 24)}
    def occupancy(e, order, rho):
        grid, weights = grids[order]
        a = rho[0]*e + .25*np.sqrt(2*(1-rho[0]**2))*grid[:,None]
        b = 4. + rho[1]*e + .25*np.sqrt(2*(1-rho[1]**2))*grid[None,:]
        field = np.stack(np.broadcast_arrays(a,b,e), axis=-1)
        delta = field[..., :, None] - field[..., None, :]
        rates = w * np.exp(-np.maximum(0., delta))
        matrices = loss - rates + np.eye(3)*rates.sum(axis=-2)[...,None,:]
        densities = np.linalg.solve(matrices, np.asarray(source))
        return weights @ densities[...,2] @ weights / np.pi
    pairs = {}
    for name, rho in (("independent", [0., 0.]), ("common", [.7,.7]),
                      ("correlated_feeder", [.95, 0.])):
        a, b = [occupancy(e, 16, rho) for e in (-.35, .35)]
        higher = occupancy(.35, 24, rho)
        assert abs(higher-b) < 1e-11
        pairs[name] = dict(low=a, high=b, slope=np.log(a/b)/.7)
    assert pairs['correlated_feeder']['slope'] < 0 < pairs['common']['slope'] < .6
    return pairs


def downhill_extremes():
    from math import factorial
    from scipy.optimize import brentq
    from scipy.special import ndtri
    result = []
    for time_ms in (1, 10, 100):
        count = time_ms*1e-3 / 257e-9
        rank = brentq(lambda y: np.log1p(-y)-count*y+np.log(2.), 0., .99,
                      xtol=1e-17)
        result.append([time_ms, rank, 43*ndtri(rank)])
    return dict(annealed_median_meV=result, frozen_at_birth=1/7,
                quenched_path_tail={m:6*5**(m-1)/factorial(m+1) for m in (12,16,20)})


def persistence():
    from scipy.integrate import quad, quad_vec
    from scipy.special import ndtr
    from math import exp, pi, sqrt
    rng = np.random.default_rng(12012)
    disorder = rng.normal(size=(250000, 7))
    values = []
    def pdf(x):
        return exp(-x*x*.5)/sqrt(2*pi)
    for temp in (12., 30., 60., 85.):
        theta = .08617333262*temp/43
        u = np.exp(-np.maximum(0, disorder[:, 1:]-disorder[:, :1])/theta).mean(axis=1)
        for t_ms in (1., 105.):
            tau = t_ms*1e-3/257e-9
            def kernel(x):
                lower = ndtr(x)*exp(-tau/6)
                uphill = quad(lambda y: pdf(y)*exp(-(tau/6)*exp(-(y-x)/theta)),
                              x, 12., epsabs=2e-11)[0]
                return pdf(x)*(lower + uphill)**6
            (p, first), err = quad_vec(lambda x: np.array([1., x])*kernel(x),
                                       -10., 10., epsabs=5e-10, epsrel=1e-10)
            if not err <= 5e-10 or p <= err:
                raise ArithmeticError("unresolved persistence integral")
            moment = 43*first/p
            survival = np.exp(-tau*u)
            se = survival.std(ddof=1)/np.sqrt(len(u))
            assert abs(survival.mean()-p) < 5*se+1e-8
            values.append(dict(T=temp, t_ms=t_ms, no_hop=p, no_hop_mean_meV=moment,
                               mc=survival.mean(), mc_se=se))
    return values


if __name__ == "__main__":
    save("return-checks", {"single_site": first_return()})
    for name, calculate in [
        ("reciprocal", reciprocal_marker), ("thermal-counterexample", trap_scan),
        ("finite-step", finite_step_checks), ("marcus-window", marcus_checks),
        ("photon-budget", measurement_bound), ("ensemble-yield", ensemble_check),
        ("correlated-energies", conditional_disorder), ("downhill", downhill_extremes),
        ("persistence", persistence),
    ]:
        save(name, calculate())
