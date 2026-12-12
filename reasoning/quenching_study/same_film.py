"""Same-film steady PL. Profile a shared physical thickness and one surface flux."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from functools import lru_cache

import numpy as np
from scipy.optimize import brentq, linprog, minimize_scalar

from quenching_bounds import ETL, layer_field, pump
from .lateral_sheet import OUT
from .thickness_field import DECAY, NK, cosine_coefficients, intensity, paired_signals

RUN = OUT / "same-film"
REFERENCE = (405, 45)
PUMPS = tuple((nm, angle) for nm in (405, 450, 473) for angle in (0, 30, 45, 60))
DETECT = (520, 0)


def field(length, channel, etl=ETL[0]):
    nm, angle = channel
    f, b, incident, wave, _ = layer_field(NK()[nm], nm, angle, etl, eml_nm=length)
    return f/incident, b/incident, wave


@lru_cache(maxsize=1024)
def shape(length, channel, modes):
    coeff = cosine_coefficients(field(length, channel), length, modes)
    return coeff/coeff[0]  # unit mean excitation/detection; PL loss is scale independent


class Film:
    def __init__(self, length, channels, modes=256, detector=DETECT):
        self.length = length
        self.channels = channels
        self.modes = np.arange(modes)
        self.q2 = (np.pi*self.modes/length)**2
        self.collection = shape(length, detector, modes)
        self.generation = np.array([shape(length, ch, modes) for ch in channels])
        self.overlap = self.generation*self.collection*length/2
        self.overlap[:, 0] *= 2

    def coefficients(self, D, k=DECAY):
        if np.isinf(D):
            n0 = np.ones(len(self.channels))/k
            return n0/self.length, 1/(self.length*k), n0
        propagator = 1/(k+D*self.q2)
        n0 = self.generation @ propagator
        h0 = self.collection @ propagator
        baseline = self.overlap @ propagator
        h = 1/(np.sqrt(k*D)*np.tanh(self.length*np.sqrt(k/D)))
        return n0*h0/baseline, h, n0

    def loss(self, D, S):
        a,h,_ = self.coefficients(D)
        return a/(1/S+h)


def direct(length, channel, D, S):
    """Absolute baseline, quenched PL and normalized loss, from a direct BVP."""
    g = field(length,channel)
    c = field(length,DETECT)
    norm = cosine_coefficients(g,length,1)[0]
    signal, ref = paired_signals(length, D, S, lambda z: intensity(g,z)/norm,
                                 lambda z: intensity(c,z), tol=3e-10)
    return signal, ref, 1-signal/ref


def minimum_error(a, h, observed):
    """Smallest identical absolute readout halfwidth compatible with 0 <= flux <= 1/H."""
    y = np.asarray(observed)
    pairwise = (y[:,None]*a-a[:,None]*y)/(a[:,None]+a)
    error = max(0., pairwise.max(), np.max(y-a/h), -min(y))
    low = max(0., max((y-error)/a))
    high = min(1/h,min((y+error)/a))
    if low > high+1e-10:
        raise ArithmeticError("Empty flux intersection")
    flux = (low+high)/2
    return error, flux


def minimum_over_thickness(objective, length, width, nodes=7):
    if width == 0:
        return objective(length), length
    grid = np.linspace(length-width,length+width,nodes)
    values = np.array([objective(L) for L in grid])
    idx = np.argmin(values)
    best = (values[idx],grid[idx])
    for i in np.flatnonzero((values[1:-1]<=values[:-2]) & (values[1:-1]<values[2:]))+1:
        fit = minimize_scalar(objective,bounds=(grid[i-1],grid[i+1]),method="bounded",
                              options={"xatol":1e-11})
        best = min(best, (fit.fun,fit.x))
    return best


def competitor(channels, length, width, D, observed):
    def at(L):
        a,h,_ = Film(L,channels).coefficients(D)
        return minimum_error(a,h,observed)[0]
    error, L = minimum_over_thickness(at,length,width)
    a,h,_ = Film(L,channels).coefficients(D)
    _,flux = minimum_error(a,h,observed)
    reciprocal = 1/flux-h
    return dict(error=error,length=L,S=1/reciprocal if reciprocal > 0 else None,
                prediction=(a*flux).tolist())


def conditional_secondary(length, candidate, beta, D=40., S=5.):
    """365 nm adjacent-layer excitations, normalized per integrated direct EML generation."""
    film = Film(length,[REFERENCE,candidate])
    y = film.loss(20.,S)
    a,h,n = film.coefficients(D)
    nm,theta = candidate
    row = NK()[nm]
    def integrated(layer,w):
        x = np.linspace(0,w,801)
        return np.trapezoid(pump(row,nm,theta,ETL[0],x,layer,eml_nm=length),x)
    budget = np.array([integrated(4,20.),integrated(6,ETL[0])])/integrated(5,length)
    # Adjoint response and normalized unquenched light at either wall.
    prop = 1/(DECAY+D*film.q2)
    hleft = film.collection@prop
    hright = (film.collection*(-1.)**film.modes)@prop
    boundary_right = 1/(np.sqrt(DECAY*D)*np.sinh(length*np.sqrt(DECAY/D)))
    signal0 = film.overlap[1]@prop
    lohi=[]
    for left in (0,beta*budget[0]):
        for right in (0,beta*budget[1]):
            n0 = n[1]+length*(left*h+right*boundary_right)
            baseline = signal0+length*(left*hleft+right*hright)
            lohi.append(n0*hleft/baseline)
    # Every value between the endpoint extrema of this linear-fractional map is reachable.
    match = np.clip(a[0]*y[1]/y[0],min(lohi),max(lohi))
    error, _ = minimum_error(np.array([a[0],match]),h,y)
    return dict(beta=beta,error=error,relative_adjacent_absorption=budget.tolist())


def run():
    base = Film(10.,PUMPS)
    y = base.loss(20.,5.)
    iref = PUMPS.index(REFERENCE)
    ranking = []
    for j, ch in enumerate(PUMPS):
        if ch == REFERENCE:
            continue
        pair = (REFERENCE,ch)
        fit = competitor(pair,10.,0.,40.,y[[iref,j]])
        ranking.append(dict(channel=list(ch),error=fit["error"]))
    ranking.sort(key=lambda r:r["error"],reverse=True)
    chosen = tuple(ranking[0]["channel"])
    pair = (REFERENCE,chosen)
    rows = []
    for length in (10.,5.,15.):
        model = Film(length,pair)
        reported = [direct(length,ch,20.,5.) for ch in pair]
        obs = np.array(reported)[:,2]
        np.testing.assert_allclose(obs, model.loss(20.,5.), atol=2e-9, rtol=0)
        candidates = [competitor(pair,length,w,40.,obs) for w in (0.,.1,.25)]
        a,h,n = model.coefficients(20.)
        _,_,n_alt = model.coefficients(40.)
        deficit_ratio = (reported[1][1]-reported[1][0])/(reported[0][1]-reported[0][0])
        np.testing.assert_allclose(deficit_ratio,n[1]/n[0],atol=1e-8)
        # Alternative uses a different S, recomputed with the independent BVP for both beams.
        best=candidates[1]
        pred=[direct(best["length"],ch,40.,best["S"])[2] for ch in pair]
        np.testing.assert_allclose(pred,best["prediction"],atol=2e-9,rtol=0)
        # Check if the depth ratio preserves a single derivative sign at this stack.
        z = np.linspace(0,length,1001)
        gs = [intensity(field(length,ch),z) for ch in pair]
        dlog = np.diff(np.log(gs[1]/gs[0]))/(z[1]-z[0])
        rows.append(dict(length=length,loss=obs.tolist(),D40=candidates,
                         deficit_ratio_D20=deficit_ratio,deficit_ratio_D40=n_alt[1]/n_alt[0],
                         log_generation_ratio_slope=[min(dlog),max(dlog)]))
    a,h,_=base.coefficients(40.)
    e,_=minimum_error(a,h,y)
    lp=linprog([0,1],A_ub=np.vstack([np.c_[a,-np.ones(len(y))],np.c_[-a,-np.ones(len(y))]]),
               b_ub=np.r_[y,-y],bounds=[(0,1/h),(0,None)])
    assert lp.success
    np.testing.assert_allclose(lp.fun,e,atol=1e-10)
    secondary=[conditional_secondary(10.,(365,0),b) for b in (0,.001,.01,.05,.1,1)]
    out=dict(ranking_10nm=ranking,chosen=list(chosen),results=rows,full_set_error_10nm=e,
             adjacent_365=secondary)
    (RUN/'same-film.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    print(json.dumps(out,indent=2))

if __name__=="__main__":
    run()
