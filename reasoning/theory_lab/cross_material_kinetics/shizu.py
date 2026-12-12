"""Upper bound with any nonnegative T2 loss, starting at T1 in the T2 geometry."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
from theory_lab.cross_material_kinetics.paths import RUN
import numpy as np
from theory_lab.cross_material_kinetics.window import first_metrics, project


def main():
    def compute(u, v, r1, r2, l1):
        b = v + r2

        def err(l2):
            B = b + l2
            a = u + r1 + l1
            N = r1 * B + r2 * u
            U = u * (a * r2 + r1 * v)
            return U / (U + B * N)

        for l2 in [0.0, 1e8, 1e11, 1e14]:
            matrix = np.array([[u + r1 + l1, -v], [-u, b + l2]]) * 1e-6
            q = np.array([1.0, 0])
            r = np.array([r1, r2]) * 1e-6
            full = first_metrics(matrix, q, r)
            reduced = first_metrics(*project(matrix, 1, q, r))
            assert (
                abs(1 - reduced["conditional_us"] / full["conditional_us"] - err(l2))
                < 5e-12
            )
        eps = 0.001
        limit = eps / (1 - eps) * b * (r1 * b + r2 * u) / (u * r2) - u - r1 - r1 * v / r2
        return dict(
            exchange_weight=u / (u + v),
            bound_at_l1_per_s=l1,
            max_fraction=err(0),
            sufficient_l1_per_s_for_one_per_mille=limit,
        )


    out = {}
    for label, u, v, r in [("raw", 1.1e7, 1.8e11, 2.5), ("corrected", 3.3e8, 5.6e11, 40.0)]:
        out[label] = compute(u, v, r, 2.9e8, 0.2)
    (RUN / "shizu.json").write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
