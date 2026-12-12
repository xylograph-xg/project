"""Independent continuous-time reference: integrate flux balances and count photons."""
import numpy as np
from scipy.integrate import solve_ivp


def photon_counts(m, end):
    def rhs(t, state):
        h, l, _, _ = state
        forward, reverse = m.d*h, m.u*l
        return [-m.a*h - forward + reverse, -m.b*l + forward - reverse,
                m.rH*h, m.rL*l]

    sol = solve_ivp(rhs, (0, end), (m.H0, m.L0, 0, 0), method="Radau",
                    rtol=1e-10, atol=1e-12)
    if not sol.success:
        raise ArithmeticError(sol.message)
    if sol.y[:2].min() < -1e-10 or np.diff(sol.y[:2].sum(axis=0)).max() > 1e-10:
        raise ArithmeticError("population balance failed")
    return sol.y[:, -1]
