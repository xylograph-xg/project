"""Cross-check independent source tables, published calibration and time-domain integrals."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import hashlib
import json
import platform
import re
import sys

import numpy as np
import pymupdf
import scipy
from scipy.integrate import quad
from scipy.linalg import expm

from theory_lab.cross_material_kinetics.paths import RUN
from theory_lab.cross_material_kinetics.oqao import rows, names, pdf
from theory_lab.cross_material_kinetics.window import project, modes, first_metrics, bin_signal


def load(name):
    return json.loads((RUN / name).read_text())


def main():
    with pymupdf.open(pdf) as doc:
        lines = doc[29].get_text().split("Table S2: Time constants")[-1].splitlines()
        for sample, row in zip(
            ["Toluene", "Chloroform", "Chlorobenzene", "o-Dichlorobenzene"], rows
        ):
            i = lines.index(sample) + 1
            extracted = [float(line.split("±")[0]) for line in lines[i : i + 5]]
            np.testing.assert_allclose(row[2:], extracted, rtol=0, atol=0)
    p = load("ptz.json")
    prev = load("../midnight-20261202/pole-visibility/2100_80_1e+06.json")
    assert abs(p["full"]["amplitude"] / prev["slow_mode_weight"] - 1) < 1e-8
    assert abs(p["full"]["mean_ns"] / prev["mean_ns"] - 1) < 1e-9
    assert (
        abs(p["thresholds"][1]["static"]["pole_s"] / p["full"]["pole_s"] - 1 - 0.2232)
        < 0.0001
    )
    integrals = []
    for name, row, record in zip(names, rows, load("oqao.json")):
        assert name == record["sample"]
        isc, rad = 1000 / np.array(row[:2])
        r, u, v, le, ll = 1 / np.array(row[2:])
        K = np.array([[isc + rad, -r, 0], [-isc, r + u + le, -v], [0, -u, v + ll]])
        obs = np.array([rad, 0, 0])
        init = np.array([1.0, 0, 0])
        # Matrix exponential versus spectral binning, including a 100 us segment.
        l, a = modes(K, init, obs)
        seg = np.array([0.0, 0.05, 5.0, 100.0])
        pred = bin_signal(l, a, seg, [0.0], [1.0])
        exact = [
            obs @ np.linalg.solve(K, (expm(-K * t) - expm(-K * s)) @ init) / (s - t)
            for t, s in zip(seg, seg[1:])
        ]
        np.testing.assert_allclose(pred, exact, rtol=3e-9)
        f = K[1:, 1:]
        q = np.array([1.0, 0])
        out = np.array([r, 0])
        den = quad(lambda t: out @ expm(-t * f) @ q, 0, np.inf, epsabs=1e-11)[0]
        num = quad(lambda t: t * (out @ expm(-t * f) @ q), 0, np.inf, epsabs=1e-11)[0]
        assert abs(num / den / record["first_full"]["conditional_us"] - 1) < 1e-10
        for c in [v / (v + ll), (u + le) / u]:
            T = np.diag([1.0, c])
            fx = T @ f @ np.linalg.inv(T)
            fc = first_metrics(*project(fx, 0, T @ q, out @ np.linalg.inv(T)))
            assert (
                abs(fc["conditional_us"] / record["first_schur"]["conditional_us"] - 1)
                < 1e-9
            )
        integrals.append(float(num / den))
    pen = load("pentacene.json")
    np.testing.assert_allclose(
        pen["models"]["2019"]["saturation"], [0.0066, 0.0003, 0.015], atol=0.00005
    )
    assert pen["within_2019_box"]["maximum_residual"] < 1e-12
    assert np.array_equal(
        np.sign([s["band_mean"] for s in pen["spectra"]]), [-1, 1, -1]
    )
    assert np.array_equal(
        np.sign([s["raw_band_mean"] for s in load("holdout.json")]), [1, -1, 1]
    )
    source_digests = {
        "figure_1_c.txt": "e2779c073be25c1d247c457ee2bd9974",
        "singh-Fig1.zip": "0a5bc2934a6fd6060debb14fe84e5c09",
        "singh-Fig2.zip": "465a27e2504d616a83cf9431f65eaa65",
        "singh-readme.md": "64e026494dcb77cf3d5edadd4fd214a4",
        "pentacene-si.pdf": "ea6ef3735e5bf79ca08b56279a6424dd",
    }
    for filename, digest in source_digests.items():
        assert hashlib.md5((RUN / filename).read_bytes()).hexdigest() == digest
    links = 0
    for filename in [
        "report.md",
        "search.md",
        "intervention.md",
        "conditional.md",
        "checkpoints.md",
        "protocol.md",
    ]:
        for url in re.findall(r"\]\(([^)]+)\)", (RUN / filename).read_text()):
            if "://" in url:
                continue
            path = RUN / url.split("#")[0]
            if path.name not in {"verification.json", "reverse-index.json"}:
                assert path.exists(), path
            links += 1
    receipt = {
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "pymupdf": pymupdf.__version__,
        "platform": platform.system() + " " + platform.machine(),
        "md5_matching_source_files": len(source_digests),
        "relative_report_links_checked": links,
        "oqao_independent_time_domain_conditional_us": integrals,
        "oqao_source_cells_checked": 20,
        "ptz_prior_slow_weight": prev["slow_mode_weight"],
        "ptz_prior_half_survival": 10 ** prev["log10_survival_at_majority"],
        "calibration_box_three_state_max_residual": pen["within_2019_box"][
            "maximum_residual"
        ],
        "observed_t2_witness": "signed CW band contrasts under fixed symmetric exchange",
        "unobserved": "direct RISC timestamps, per-tone action calibration, cooling response, raw OQAO photon counts",
    }
    (RUN / "verification.json").write_text(json.dumps(receipt, indent=2) + "\n")


if __name__ == "__main__":
    main()
