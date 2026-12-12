"""Make conditionally instrument-free predictions without reading experimental data."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import re
from xml.etree import ElementTree as ET
import numpy as np
from theory_lab.window_deletion.channel_audit import RUN, generator, fit
from theory_lab.cross_material_kinetics.window import project


def number(cell):
    # Keep the calculated value only, excluding parenthesised experimental values.
    value = ET.tostring(cell, encoding="unicode", method="xml")
    value = value.replace("<sup>", "^").replace("−", "-")
    value = re.sub(r"<[^>]+>|\s+", "", value).split("(")[0]
    mantissa, _, exponent = value.partition("×10^")
    return float(mantissa) * 10 ** int(exponent or 0)


def table():
    root = ET.parse(RUN / "shizu2024-aws.xml")
    rows = {}
    for row in root.findall(".//table//tr"):
        key = re.sub(r"\s+", "", "".join(row[0].itertext())).split("(s−1)")[0]
        if key.startswith(("kF(", "kNR(", "kISC(", "kRISC(", "kIC(", "kPhos(", "ΔE(T1→T2)")):
            rows[key] = [number(cell) for cell in row[1:4]]
    return rows


def calculate():
    rows = table()
    results = []
    for i, material in enumerate(("BNOO", "BNSS", "BNSeSe")):
        def rate(label):
            return rows[label][i] * 1e-6
        s1, t1, t2 = range(3)
        j = np.zeros((3, 3))
        for a, b, key in [(s1, t1, "kISC(S1→T1)"), (s1, t2, "kISC(S1→T2)"),
                          (t1, s1, "kRISC(T1→S1)"), (t2, s1, "kRISC(T2→S1)"),
                          (t1, t2, "kIC(T1→T2)"), (t2, t1, "kIC(T2→T1)")]:
            j[b, a] = rate(key)
        radiative = np.array([rate("kF(S1→S0)"), rate("kPhos(T1→S0)"), rate("kPhos(T2→S0)")])
        loss = radiative + np.array([rate(f"kNR({x}→S0)") for x in ["S1", "T1", "T2"]])
        full, hard = generator(j, loss), generator(j[:2, :2], loss[:2])
        start = np.array([1., 0., 0.])
        gap = rows["ΔE(T1→T2)(eV)"][i]
        item = dict(sample=material, gap_eV=gap,
                    electronic_fraction_298K=1 / (1 + np.exp(gap / (8.617333262e-5 * 298))),
                    jumps_per_us=j.tolist(), total_loss_per_us=loss.tolist(), readouts={})
        for label, op in [("fluorescence", [radiative[0], 0, 0]), ("all_radiative", radiative)]:
            op = np.array(op)
            reduced, p, read, atom = project(full, 2, start, op)
            assert not atom and np.allclose(p, start[:2])
            models = [(full, op), (hard, op[:2]), (reduced, read)]
            bounds = np.arange(10., 101., 5.)
            fits = dict(zip(("full", "hard", "static"),
                            (fit(A, c, bounds) for A, c in models)))
            item["readouts"][label] = {"lifetime_us": fits,
                "assumed": "S1 impulse; delta IRF; zero additive background; single pulse",
                "model_choice_10pct": next((s for s in ("hard","static")
                    if abs(fits[s] / fits["full"] - 1) <= .10), "keep"),
                "experiment_choice": "abstain (external model discrepancy and IRF/background bounds unavailable)"}
        results.append(item)
    return results


if __name__ == "__main__":
    (RUN / "hu-prediction.json").write_text(json.dumps(calculate(), indent=2) + "\n")
