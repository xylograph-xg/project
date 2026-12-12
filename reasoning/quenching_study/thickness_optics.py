"""Profile thickness, optical readout and finite interface-speed scatter; reserve 15 nm."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from functools import lru_cache

import numpy as np
from scipy.optimize import brentq, minimize_scalar

from quenching_bounds import ETL, optical_constants, pump
from quenching_pilot import columns
from .lateral_sheet import OUT
from .thickness_field import DECAY, Response, amplitudes, direct_loss, intensity
from .thickness_pair import loss as uniform_loss

RUN = OUT / "thickness-optics"
LENGTHS = [5., 10., 15.]
RATIOS = [1., 1.025, 1.05, 1.1, np.inf]
CASES = [(w, 0.) for w in (0., .05, .1, .25, .5)] + [(.1, .001)]
TOL = 2e-10  # speed reciprocals, microseconds/nm


def extremes(points, values, evaluate):
    """Bracket and refine any interior extrema; endpoints always participate."""
    lo, hi = min(values), max(values)
    for sign in (1, -1):
        y = sign*values
        for i in np.flatnonzero((y[1:-1] < y[:-2]) & (y[1:-1] <= y[2:])) + 1:
            fit = minimize_scalar(lambda x: sign*evaluate(x), bounds=points[[i-1, i+1]],
                                  method="bounded", options={"xatol": 1e-11})
            if not fit.success:
                raise RuntimeError(fit.message)
            lo, hi = min(lo, sign*fit.fun), max(hi, sign*fit.fun)
    return float(lo), float(hi)


class FilmBox:
    def __init__(self, length, width, nodes, modes):
        self.lengths = np.unique(np.linspace(length-width, length+width, nodes))
        self.response = Response(self.lengths, modes)
        self.modes = modes

    def span(self, values, evaluate):
        return extremes(self.lengths, values, lambda L: evaluate(Response([L], self.modes))[0])

    def inverse_bounds(self, diffusion, observed, error):
        amplitude, surface = self.response.coefficients(diffusion)
        bounds = []
        for idx, target in enumerate((observed+error, observed-error)):
            def inverse(response):
                a, h = response.coefficients(diffusion)
                return a/target-h
            bounds.append(self.span(amplitude/target-surface, inverse)[idx])
        return bounds

    def predict(self, diffusion, inverse_min, inverse_max):
        low = lambda model: model.loss(diffusion, inverse_max)
        high = lambda model: model.loss(diffusion, inverse_min)
        return [self.span(low(self.response), low)[0], self.span(high(self.response), high)[1]]


def diffusivity(u):
    # Compactify the entire positive half-line, retaining the well-mixed limit.
    return np.inf if u == 1 else 20*u/(1-u)


class Fit:
    def __init__(self, development, width, error, nodes=9, modes=768):
        self.boxes = [FilmBox(L, width, nodes, modes) for L in LENGTHS]
        self.observed = tuple(development)
        self.error = error
        self.bounds = lru_cache(maxsize=4096)(self._bounds)

    def _bounds(self, u):
        return np.array([box.inverse_bounds(diffusivity(u), d, self.error)
                         for box, d in zip(self.boxes, self.observed)])

    def margin(self, u, ratio):
        if u == 0:
            return -1.  # saturated loss -> 0 as D -> 0 for bounded positive optics
        lo, hi = self.bounds(u).T
        if np.isinf(ratio):
            return min(hi)
        return min(hi) - max(0., max(lo))/ratio

    def min_ratio(self, diffusion):
        low, high = self.bounds(diffusion/(20+diffusion)).T
        if min(high) <= 0:
            return np.inf
        return max(1., max(low)/min(high))

    def domains(self, ratio, steps=384):
        # Find all observed components on the compact coordinate; include the
        # zero-width shared-speed solution at the two-data root, even if off-grid.
        grid = np.linspace(0, 1, steps+1)
        def pair(u):
            bounds = self.bounds(u)
            return bounds[0].mean()-bounds[1].mean()
        if ratio == 1 and self.error == 0 and len(self.boxes[0].lengths) == 1:
            probes = grid[1:]
            y = np.array([pair(u) for u in probes])
            roots = [brentq(pair, a, b, xtol=1e-14) for a, b, f, g
                     in zip(probes, probes[1:], y, y[1:]) if f*g <= 0]
            return [[r, r] for r in roots if self.margin(r, ratio) >= -TOL]
        margins = np.array([self.margin(u, ratio) for u in grid])
        edges = [0.]
        for a,b,fa,fb in zip(grid, grid[1:], margins, margins[1:]):
            if (fa >= 0) != (fb >= 0):
                edges.append(brentq(lambda u: self.margin(u, ratio), a, b, xtol=1e-14))
        edges.append(1.)
        return [[a,b] for a,b in zip(edges, edges[1:]) if self.margin((a+b)/2, ratio) > 0]

    def forecast(self, u, ratio):
        if len(self.observed) != 2:
            raise ValueError("Forecast requires exactly two development observations")
        if self.margin(u, ratio) < -TOL:
            return None
        low, high = self.bounds(u).T
        r_min, r_max = (0., np.inf) if np.isinf(ratio) else (max(0.,max(low))/ratio,
                                                              ratio*min(high))
        return self.boxes[2].predict(diffusivity(u), r_min, max(r_min, r_max))

    def forecast_all(self, pieces, ratio):
        bands = []
        for a, b in pieces:
            grid = np.unique(np.linspace(a, b, 33))
            band = np.array([self.forecast(u, ratio) for u in grid])
            limits = [extremes(grid, band[:,i], lambda u: self.forecast(u, ratio)[i])[i]
                      for i in range(2)]
            bands.append(limits)
        return bands


def encode_domains(pieces):
    return [[float(diffusivity(a)), None if b == 1 else float(diffusivity(b))] for a,b in pieces]


def forecast_case(dev, width, error, **options):
    fit = Fit(dev, width, error, **options)
    rows = []
    for ratio in RATIOS:
        pieces = fit.domains(ratio)
        rows.append(dict(R=None if np.isinf(ratio) else ratio, D_dev=encode_domains(pieces),
                         predicted_loss=fit.forecast_all(pieces, ratio),
                         predicted_at_D20=fit.forecast(.5, ratio),
                         predicted_at_D40=fit.forecast(2/3, ratio)))
    return dict(thickness_halfwidth_nm=width, loss_halfwidth=error,
                R40_dev=fit.min_ratio(40.), profiles=rows)


def log_span(fit, ratio):
    pieces = fit.domains(ratio)
    return np.log(diffusivity(pieces[-1][1])/diffusivity(pieces[0][0]))


def score_case(row, data, **options):
    error = row["loss_halfwidth"]
    fit = Fit(data, row["thickness_halfwidth_nm"], error, **options)
    row["R40_all"] = fit.min_ratio(40.)
    def width_excess(ratio):
        return log_span(fit, ratio) - np.log(2)
    row["R_for_Dmax_over_Dmin_2"] = (brentq(width_excess, 1., 1.5)
                                      if width_excess(1.) < 0 else None)
    for r in row["profiles"]:
        ratio = np.inf if r["R"] is None else r["R"]
        r["D_all"] = encode_domains(fit.domains(ratio))
        for field in ("predicted_at_D20", "predicted_at_D40"):
            band = r[field]
            r[field+"_passes"] = (band is not None and band[0] <= data[2]+error+TOL
                                  and band[1] >= data[2]-error-TOL)
    return row


def alternative_witness(data, width):
    """Construct actual thicknesses and speeds at the minimum allowed scatter for D=40."""
    fit = Fit(data, width, 0.)
    intervals = fit.bounds(2/3)
    ratio = fit.min_ratio(40.)
    ceiling = min(intervals[:,1])
    rows = []
    for L, observed, (lo, hi) in zip(LENGTHS, data, intervals):
        # Place each reciprocal inside its measured interval and [ceiling,R*ceiling].
        target = np.clip(ceiling, lo, hi)
        def residual(length):
            a,h = Response(length).coefficients(40.)
            return (a[0]/observed-h[0])-target
        ends = [L-width, L+width]
        nearest = min(ends, key=lambda length: abs(residual(length)))
        actual = nearest if abs(residual(nearest)) < 1e-12 else brentq(residual,*ends)
        speed = 1/target
        predicted = direct_loss(actual,40.,speed)
        np.testing.assert_allclose(predicted, observed, atol=TOL, rtol=0)
        rows.append(dict(length_nm=actual, speed_nm_per_us=speed, direct_loss=predicted))
    speeds = [r["speed_nm_per_us"] for r in rows]
    np.testing.assert_allclose(max(speeds)/min(speeds), ratio, atol=TOL, rtol=0)
    return rows


def checks(data):
    profiles, archived = [], columns("dETL-variation-heated-devices.csv")
    beam = pump(optical_constants()[405],405,45,int(ETL[0]),np.linspace(0,10,101))
    archive_error = float(max(abs(beam/max(beam) - archived[0]/max(archived[0]))))
    assert archive_error < 1e-7
    witness = []
    for L, obs in zip(LENGTHS, data):
        z = np.linspace(0,L,101)
        profiles.append([float(np.ptp(intensity(f,z))/intensity(f,z).mean()) for f in amplitudes(L)])
        response = Response(L)
        np.testing.assert_allclose(response.loss(20.,.2), obs, atol=TOL, rtol=0)
        a,h = response.coefficients(40.)
        speed = float(1/(a/obs-h)[0])
        witness.append(speed)
        np.testing.assert_allclose(direct_loss(L,40.,speed), obs, atol=TOL, rtol=0)
        # Constant G=C=1 isolates the boundary and the PL normalization.
        response.spectra[:] = 0
        response.spectra[0,:,0] = [1,1,L]
        np.testing.assert_allclose(response.loss(20.,.2),uniform_loss(L,20.,DECAY,5.),atol=1e-14)
    optics = columns("optical-simulation-data.csv")
    # Alternate observable at the only available archived EML thickness.
    # Piecewise linear collection is continuous but its derivative jumps at knots.
    broad = lambda z: np.interp(z, 10*optics[0], 1e-6*optics[6]*optics[8])
    return dict(nominal_optical_peak_to_peak_over_mean_G_C=profiles, archived_pump_error=archive_error,
                archived_broadband_10nm_loss_fixed_k=direct_loss(10.,20.,5.,broad),
                D40_specific_speeds=witness)


def main():
    dev = [direct_loss(L,20.,5.) for L in LENGTHS[:2]]
    rows = [forecast_case(dev, w, e) for w,e in CASES]
    # No held-out loss enters any feasible development parameter or forecast.
    data = dev + [direct_loss(LENGTHS[2],20.,5.)]
    for row in rows:
        score_case(row, data)
    audit = checks(data)
    reference = next(row for row in rows if row["thickness_halfwidth_nm"] == .1
                     and row["loss_halfwidth"] == 0.)
    stress = next(p for p in reference["profiles"] if p["R"] == 1.1)
    assert stress["predicted_at_D20_passes"]
    assert stress["predicted_at_D40"] is not None and not stress["predicted_at_D40_passes"]
    def shared_margin(width):
        return Fit(data,width,0.).margin(2/3,1.)
    audit["D40_shared_critical_thickness_nm"] = brentq(shared_margin,0.,.5)
    audit["shared_critical_thickness_for_Dmax_over_Dmin_2_nm"] = brentq(
        lambda width: log_span(Fit(data, width, 0.), 1.) - np.log(2), .1, .25)
    audit["D40_witness_at_0p1_nm"] = alternative_witness(data,.1)
    audit["D40_witness_at_shared_threshold"] = alternative_witness(
        data,audit["D40_shared_critical_thickness_nm"])
    # Change both depth series length and thickness mesh, and rescan D more densely.
    fine = Fit(data,.1,0.,nodes=17,modes=1536)
    convergence = []
    for row in rows[2]["profiles"]:
        ratio = np.inf if row["R"] is None else row["R"]
        refined = encode_domains(fine.domains(ratio,steps=768))
        first = np.array(row["D_all"],float)
        second = np.array(refined,float)
        np.testing.assert_allclose(first,second,atol=1e-5,rtol=1e-8,equal_nan=True)
        convergence.extend(abs(first-second)[np.isfinite(first)].tolist())
    audit["max_refined_finite_endpoint_change"] = max(convergence)
    result = dict(loss=data, k_per_us=DECAY, lengths_nm=LENGTHS, cases=rows, checks=audit,
                  null_convention="Null R or upper D means unbounded. Null fixed-D forecast means development-infeasible. Null width-ratio threshold means even shared speeds give width >= 2.")
    (RUN/"profiles.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(json.dumps(dict(loss=data,checks=audit),indent=2))


if __name__ == "__main__":
    main()
