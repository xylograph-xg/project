"""Replay the frozen 270 K paired disorder test using the original lattice solver."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

import numpy as np
from scipy.stats import t

from theory_lab import exciton_basin_network as lattice


def run():
    receipt = lattice.OUT / "verification.json"
    plan = json.loads(receipt.read_text())["next"]
    start, stop = plan["seeds"]
    rows = []
    with patch.object(lattice, "TEMPS", [plan["T_K"]]), patch.object(lattice, "KAPPAS", [plan["kappa"]]):
        for seed in range(start, stop + 1):
            row = {"seed": seed}
            for model in plan["models"]:
                sample, = lattice.sample(plan["d"], plan["side"], model, seed)
                row[model], = sample["offsets"]
            rows.append(row)
    ma, opened, marcus = np.array([[row[m] for row in rows]
                                   for m in ("ma", "open", "marcus")])
    scores = []
    critical = t.ppf(1 - .05 / (2 * 3), len(rows) - 1)
    for name, values in zip(plan["three_simultaneous_tests"], (ma, opened, marcus - ma)):
        mean = float(np.mean(values))
        margin = critical * np.std(values, ddof=1) / np.sqrt(len(values))
        scores.append(dict(test=name, mean=mean, interval_meV=[mean-margin, mean+margin]))
    first, second, third = [s["interval_meV"] for s in scores]
    for score, passed in zip(scores, (first[1] < -.5, second[0] >= -.5 and second[1] <= .5,
                                      third[0] > 0)):
        score["passed"] = bool(passed)
    return dict(plan=plan, original_receipt_sha256=sha256(receipt.read_bytes()).hexdigest(),
                solver_sha256=sha256(Path(lattice.__file__).read_bytes()).hexdigest(),
                units="meV", n=len(rows), critical=critical, scores=scores, rows=rows)


if __name__ == "__main__":
    result = run()
    output = lattice.OUT / "lattice-holdout-270.json"
    payload = json.dumps(result, indent=2, allow_nan=False) + "\n"
    if output.exists():
        if output.read_text() != payload:
            raise ValueError("Existing receipt differs from replay")
    else:
        with output.open("x") as file:
            file.write(payload)
    print(json.dumps(result["scores"]))
