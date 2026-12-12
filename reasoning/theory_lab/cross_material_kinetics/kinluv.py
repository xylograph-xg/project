"""Directed S10 rate tables in us^-1 with both singlets as first-RISC targets."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
from theory_lab.cross_material_kinetics.paths import RUN
import numpy as np
from theory_lab.cross_material_kinetics.window import project, modes, first_metrics, bin_signal, lifetime


def main():
    here = RUN
    source = here.parent.parent / "triplet-exchange-response/rates-input.json"
    tables = json.loads(source.read_text())["materials"]
    states = ["S1", "S2", "T1", "T2"]
    results = []
    bounds = np.arange(1, 31.0)
    for name, rad, nr1, nr2, gaps in [
        ("DABNA-1", 9.05e7, 2.02e7, 5.88e6, [0.67, 0.0]),
        ("DQAO", 6.46e7, 1.88e7, 1.12e6, [0.37, 0.29]),
    ]:
        table = tables[name]
        jump = np.zeros((4, 4))
        for edge, k in table["internal"].items():
            a, b = edge.split("-")
            jump[states.index(b), states.index(a)] = k * 1e-6
        loss = np.array([rad + nr1, nr2, *table["triplet_loss"]]) * 1e-6
        K = np.diag(jump.sum(axis=0) + loss) - jump
        p = np.array([1.0, 0.0, 0.0, 0.0])
        op = np.array([rad * 1e-6, 0, 0, 0])
        f = K[2:, 2:]
        q = jump[2:, 0] / jump[2:, 0].sum()
        r = jump[:2, 2:].sum(axis=0)
        full = first_metrics(f, q, r)
        static = first_metrics(*project(f, 1, q, r))
        # Count the actual first triplet entry after S1 preparation, allowing prior S1/S2 exchange.
        entered = jump[2:, :2] @ np.linalg.solve(K[:2, :2], p[:2])
        isc_yield = entered.sum()
        assert np.isclose(isc_yield + loss[:2] @ np.linalg.solve(K[:2, :2], p[:2]), 1)
        entry = entered / isc_yield
        first_entry = dict(
            probability=isc_yield,
            triplet_probabilities=entry.tolist(),
            direct_S1_probabilities=q.tolist(),
            full=first_metrics(f, entry, r),
            static=first_metrics(*project(f, 1, entry, r)),
        )
        # Hard deletion: remove T2 entry edges and condition ISC preparation on T1.
        kh = K[:3, :3] - np.diag(jump[3, :3])
        hard = first_metrics(kh[2:, 2:], np.ones(1), r[:1])
        assert abs(full["success"] - static["success"]) < 2e-10
        optics = {}
        for tag, (A, b, c) in [
            ("full", (K, p, op)),
            ("static", project(K, 3, p, op)[:3]),
            ("hard", (kh, p[:3], op[:3])),
        ]:
            pole, amp = modes(A, b, c)
            sig = bin_signal(pole, amp, bounds, [0], [1])
            optics[tag] = dict(
                fit_us=lifetime(sig, (bounds[:-1] + bounds[1:]) / 2),
                slow_per_us=pole[0],
                amplitude_per_us=amp[0],
                flux_bins=sig.tolist(),
                poles_per_us=pole.tolist(),
                optical_amplitudes_per_us=amp.tolist(),
                window_photons=sig.sum(),
                required_peak_to_last_bin=float(rad * 1e-6 / sig[-1]),
            )
        results.append(
            dict(
                sample=name,
                first_optical_isc=first_entry,
                internal_mass=jump[3, 2] / (jump[2, 3] + jump[3, 2]),
                electronic_only_300K=[
                    1 / (1 + np.exp(g / (8.617333262e-5 * 300))) for g in gaps
                ],
                cycle_ratio=np.prod(
                    [
                        jump[2, 0] / jump[0, 2],
                        jump[1, 2] / jump[2, 1],
                        jump[3, 1] / jump[1, 3],
                        jump[0, 3] / jump[3, 0],
                    ]
                ),
                full=full,
                static=static,
                hard=hard,
                optics=optics,
            )
        )
    (here / "kinluv.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
