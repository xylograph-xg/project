"""Independent 50-digit matrix-exponential verification of the stiff S10 fluorescence curves."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
import mpmath as mp
from theory_lab.cross_material_kinetics.paths import RUN


def main():
    mp.mp.dps = 50
    tables = json.loads(
        (RUN / "../../triplet-exchange-response/rates-input.json").read_text(),
        parse_float=mp.mpf,
    )["materials"]
    records = json.loads((RUN / "kinluv.json").read_text())
    states = ["S1", "S2", "T1", "T2"]
    out = {}
    for rec, exits in zip(records, [(9.05e7, 2.02e7, 5.88e6), (6.46e7, 1.88e7, 1.12e6)]):
        name = rec["sample"]
        info = tables[name]
        rad, nr, nr2 = map(mp.mpf, exits)
        K = mp.diag([rad + nr, nr2, *info["triplet_loss"]])
        for edge, k in info["internal"].items():
            a, b = [states.index(s) for s in edge.split("-")]
            K[a, a] += k
            K[b, a] -= k
        K *= mp.mpf("1e-6")
        schur = K[:3, :3] - K[:3, 3:4] * K[3:4, :3] / K[3, 3]
        errors = {}
        for label, A in [("full", K), ("static", schur)]:
            initial = mp.eye(A.rows)[:, 0]
            step = mp.expm(-A)
            pulse = step * initial
            areas = []
            for i in range(29):
                after = step * pulse
                areas.append(mp.lu_solve(A, pulse - after)[0] * rad * mp.mpf("1e-6"))
                pulse = after
            saved = rec["optics"][label]["flux_bins"]
            errors[label] = max(
                float(abs(mp.mpf(v) / ref - 1)) for ref, v in zip(areas, saved)
            )
            assert errors[label] < 1e-6
        out[name] = errors
    (RUN / "precision.json").write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
