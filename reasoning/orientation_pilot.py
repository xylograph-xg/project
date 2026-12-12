"""Synthetic bounded-error calibration audit and lifetime mixture bounds."""
from fractions import Fraction as F
import json
import random

from scipy.integrate import solve_ivp
from orientation_calibration import endpoint_bounds


def lifetime_bounds(slowest_rate, fastest_rate, mean_rate):
    """Sharp population-integral lifetime interval given support and mean of rates."""
    a,b,m = map(F,(slowest_rate,fastest_rate,mean_rate))
    if not 0 < a <= m <= b:
        raise ValueError("Require positive rate support containing the mean")
    # Jensen lower bound and the endpoint chord of the convex reciprocal.
    return 1/m, (a+b-m)/(a*b)


def audit(seed=20261206, count=96):
    rng = random.Random(seed)
    correct = identified = 0
    for _ in range(count):
        h = F(rng.randrange(9),8)
        b0, b1 = (F(rng.randrange(41),40) for _ in range(2))
        r = 2+2*h
        dark = (1-h)*b0+h*b1
        # Numerically integrate population decay and accumulated radiative events.
        def dynamics(t, state):
            return [-float(r)*state[0], float(r-dark)*state[0]]
        run = solve_ivp(dynamics,(0,40/float(r)),(1,0),rtol=1e-10,atol=1e-12)
        if not run.success:
            raise RuntimeError(run.message)
        readout = F(round(run.y[1,-1]*10000),10000) + F(rng.randint(-99,99),10000)
        error = F(1,100)
        interval = max(0,readout-error), min(1,readout+error)
        # The estimator sees the simulated readout, exact endpoint rates, and
        # the prespecified global drift bound only. Dark rates stay with the scorer.
        estimate = endpoint_bounds((2,4),("1/2","6/5"),h,interval,drift=1)
        left, right = F(1,2)/(2-b0), F(6,5)/(4-b1)
        direction = (right>left)-(right<left)
        signs = estimate.get("signs",[])
        correct += direction in signs
        identified += len(signs)==1
    return dict(seed=seed,trials=count,truth_covered=correct,unique=identified)


if __name__ == "__main__":
    import argparse
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--rate-support-mean", nargs=3, metavar=("MIN","MAX","MEAN"))
    args = cli.parse_args()
    if args.rate_support_mean:
        print(json.dumps(lifetime_bounds(*args.rate_support_mean), default=str))
    else:
        print(json.dumps(audit()))
