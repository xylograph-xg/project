"""Plan sequential two-path spectral calibrations under a fixed photon budget."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
from theory_lab.flux_calibration import RUN, normalize
from scipy.optimize import minimize
from scipy.special import ndtr


def robust_allocation(spectra, noise):
    """Bound the minimax variance using a least favourable mixture of spectra."""
    costs = spectra**2 * noise
    active = [int(np.argmax(costs.sum(axis=1)))]
    weights = np.ones(1)
    for _ in range(100):
        subset = costs[active]

        def objective(theta):
            root = np.sqrt(theta @ subset)
            value = root.sum() ** 2
            allocation = root / root.sum()
            gradient = subset @ (1 / np.maximum(allocation, 1e-30))
            return -value, -gradient

        fit = minimize(
            objective,
            weights,
            jac=True,
            bounds=[(0, 1)] * len(active),
            constraints=[
                dict(
                    type="eq", fun=lambda z: z.sum() - 1, jac=lambda z: np.ones_like(z)
                )
            ],
            method="SLSQP",
            options=dict(ftol=1e-12, maxiter=500),
        )
        theta = normalize(np.maximum(0, fit.x))
        moment = theta @ subset
        mixture = np.sqrt(moment)
        lower = mixture.sum() ** 2
        # Tiny positive trial allocation gives a valid primal bound even while
        # the active mixture lacks support in an individual wavelength bin.
        allocation = normalize(np.maximum(mixture, 1e-14))
        variances = costs @ (1 / allocation)
        worst = int(np.argmax(variances))
        upper = variances[worst]
        if upper <= lower * (1 + 5e-6):
            return allocation, dict(
                lower=lower, upper=upper, active=active, weights=theta.tolist()
            )
        if worst in active:
            raise ArithmeticError((fit.message, upper / lower))
        active.append(worst)
        weights = np.r_[theta * 0.95, 0.05]
    raise ArithmeticError("no minimax certificate within iteration limit")


def poisson_trials(target, allocation, efficiency_a, efficiency_b, budget, rng):
    support = target > 0
    p, f = target[support], allocation[support]
    alpha, beta = efficiency_a[support], efficiency_b[support]
    count_a = rng.poisson(budget * f * alpha, size=(5000, len(p)))
    count_b = rng.poisson(budget * f * beta, size=count_a.shape)
    valid = np.all(count_b > 0, axis=1)
    errors = ((count_a[valid] / count_b[valid]) @ (p * beta / alpha)) - 1
    return dict(
        trials=len(valid),
        valid=int(valid.sum()),
        prob_valid=float(np.prod(-np.expm1(-budget * f * beta))),
        conditional_bias=float(errors.mean()) if len(errors) else None,
        conditional_rmse=float(np.mean(errors**2) ** 0.5) if len(errors) else None,
        first_order_sd=float(
            np.sqrt(np.sum(p**2 * (1 / alpha + 1 / beta) / f) / budget)
        ),
    )


def main():
    with np.load(RUN / "shapes.npz") as data:
        dev, held = (data["x"][data["split"] == k] for k in ("dev", "held"))
    edges = np.arange(400, 801, 20)
    centers = 0.5 * (edges[1:] + edges[:-1])
    alpha = 0.12 + 0.58 * np.exp(-0.5 * ((centers - 560) / 105) ** 2)
    beta = 0.10 + 0.65 * np.exp(-0.5 * ((centers - 610) / 95) ** 2)
    noise = 1 / alpha + 1 / beta

    # Stable Gaussian mass on each side of the mode avoids artificial tail zeros.
    def gaussian(center):
        z = (edges - center) / (40 / np.sqrt(8 * np.log(2)))
        return normalize(
            np.where(z[:-1] >= 0, ndtr(-z[:-1]) - ndtr(-z[1:]), np.diff(ndtr(z)))
        )

    gaussians = np.stack([gaussian(mu) for mu in np.arange(440, 661, 5)])
    ir, certificate = robust_allocation(dev, noise)
    augmented, augmented_certificate = robust_allocation(
        np.vstack([dev, gaussians]), noise
    )
    any_band = normalize(noise)
    plans = dict(
        uniform=np.full(len(noise), 1 / len(noise)),
        any_band=any_band,
        ir=ir,
        ir_gaussian=augmented,
    )
    groups = dict(
        development=dev, held=held, gaussian=gaussians, single_bin=np.eye(len(noise))
    )
    factors = {}
    for name, group in groups.items():
        factors[name] = {
            kind: np.quantile(group**2 @ (noise / f), [0.5, 0.9, 1]).tolist()
            for kind, f in plans.items()
        }
        factors[name]["oracle"] = np.quantile(
            (group @ np.sqrt(noise)) ** 2, [0.5, 0.9, 1]
        ).tolist()
    # Additional independent exact identity when prototypes are all single bands.
    check, proof = robust_allocation(np.eye(len(noise)), noise)
    assert (
        np.allclose(check, any_band, rtol=1e-5)
        and proof["upper"] / proof["lower"] < 1.000005
    )
    rng = np.random.default_rng(346091)
    targets = dict(
        held_mid=held[len(held) // 2], blue_440=gaussians[0], red_660=gaussians[-1]
    )
    trials = []
    for name, p in targets.items():
        for key, f in dict(**plans, oracle=normalize(p * np.sqrt(noise))).items():
            for budget in (300, 3000, 30000, 300000):
                trials.append(
                    dict(
                        target=name,
                        plan=key,
                        budget=budget,
                        **poisson_trials(p, f, alpha, beta, budget, rng),
                    )
                )
    result = dict(
        bands=edges.tolist(),
        alpha=alpha.tolist(),
        beta=beta.tolist(),
        fractions={k: v.tolist() for k, v in plans.items()},
        variance_factor_quantiles=factors,
        dual_certificate=certificate,
        augmented_certificate=augmented_certificate,
        trials=trials,
        rng_seed=346091,
    )
    (RUN / "photon-budget.json").write_text(json.dumps(result, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
