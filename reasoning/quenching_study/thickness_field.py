"""Weighted steady PL for one Robin interface in a variable-thickness reference film."""
from functools import lru_cache

import numpy as np
from scipy.integrate import solve_bvp

from quenching_bounds import ETL, layer_field, optical_constants

DECAY = 1.0  # per microsecond
CHANNELS = [(405, 45), (520, 0)]  # incident s pump and reciprocal detection mode
NK = optical_constants


def amplitudes(length):
    fields = []
    for nm, angle in CHANNELS:
        fwd, back, incident, wave, _ = layer_field(NK()[nm], nm, angle, ETL[0], eml_nm=length)
        fields.append((fwd/incident, back/incident, wave))
    return fields


def intensity(field, z):
    forward, backward, wave = field
    return abs(forward*np.exp(1j*wave*z) + backward*np.exp(-1j*wave*z))**2


def cosine_coefficients(field, length, modes):
    """Exact cosine integrals of the four exponentials in the standing-wave intensity."""
    fwd, back, wave = field
    index = np.arange(modes)
    sq_freq = (np.pi * index[1:])**2
    parity = (-1.)**index[1:]

    def integral(exponent):
        # integral_0^1 exp(v*t) cos(m*pi*t) dt, doubled for m>0
        v = exponent * length
        if v == 0:
            return np.r_[1., np.zeros(modes-1)]
        return np.r_[np.expm1(v)/v, 2*v*(parity*np.exp(v)-1)/(v*v+sq_freq)]

    return (abs(fwd)**2 * integral(-2*wave.imag) + abs(back)**2 * integral(2*wave.imag)
            + 2*(fwd*back.conjugate()*integral(2j*wave.real)).real)


@lru_cache(maxsize=2048)
def spectrum(length, modes):
    generation, collection = [cosine_coefficients(f, length, modes) for f in amplitudes(length)]
    overlap = length * generation * collection / 2
    overlap[0] *= 2
    return np.array([generation, collection, overlap])


class Response:
    """Vectorized d=A/(1/S + H) at one or more known physical thicknesses."""
    def __init__(self, lengths, modes=768):
        self.lengths = np.atleast_1d(lengths)
        self.spectra = np.stack([spectrum(length, modes) for length in self.lengths])
        self.wave_sq = (np.pi*np.arange(modes)[None, :]/self.lengths[:, None])**2

    def coefficients(self, diffusion):
        if np.isinf(diffusion):
            surface = 1/(DECAY*self.lengths)
            return surface, surface
        resolvent = 1/(DECAY + diffusion*self.wave_sq)
        n0, h0, baseline = np.einsum('lcm,lm->cl', self.spectra, resolvent)
        scale = np.sqrt(diffusion*DECAY)
        surface = 1/(scale*np.tanh(self.lengths*DECAY/scale))
        return n0*h0/baseline, surface

    def loss(self, diffusion, inverse_speed):
        amplitude, surface = self.coefficients(diffusion)
        return amplitude/(inverse_speed + surface)


def direct_loss(length, diffusion, speed, detector=None):
    """Independent coupled BVP for quenched and reflecting films, integrating PL as a state."""
    generation, collection = amplitudes(length)

    if detector is None:
        detector = lambda z: intensity(collection, z)
    signal, reference = paired_signals(length, diffusion, speed, lambda z: intensity(generation, z), detector)
    return float(1-signal/reference)


def paired_signals(length, diffusion, speed, generation, detector, tol=2e-10):
    """Solve Robin and reflecting films with the same pump and detector profiles."""
    def ode(z, state):
        pump = generation(z)
        detect = detector(z)
        n, grad, ref, ref_grad, _, _ = state
        return np.array([grad, (DECAY*n-pump)/diffusion, ref_grad,
                         (DECAY*ref-pump)/diffusion, detect*n, detect*ref])

    def walls(left, right):
        return [diffusion*left[1]-speed*left[0], right[1], left[3], right[3], left[4], left[5]]

    grid = np.linspace(0, length, 101)
    result = solve_bvp(ode, walls, grid, np.zeros((6, len(grid))), tol=tol)
    if not result.success:
        raise ValueError(result.message)
    return result.y[-2:, -1]
