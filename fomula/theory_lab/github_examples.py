"""Recheck pinned GitHub examples offline. Archived model-generated code is read only."""
import ast
import hashlib
import json
import math
import re
import statistics
from pathlib import Path
from typing import Optional, Tuple

import numpy as np

RUN = Path(__file__).resolve().parents[1] / "../../process/fomula/research/theory-trial-01"
UPSTREAM = RUN / "upstream"


def checked_source(name, expected):
    raw = (UPSTREAM / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"source revision mismatch: {name}")
    return raw


def circle_packing():
    # Only the reviewed constructor and validator functions; skip framework startup.
    scope = {"np": np, "Tuple": Tuple, "Optional": Optional}
    for filename, sha, names in [
        ("ShinkaEvolve_examples-circle_packing-initial.py",
         "09da8428a85792a94a9c6cc2193b6a0db1090ce598a17b75bc0db48d0953d098",
         {"construct_packing", "compute_max_radii", "run_packing"}),
        ("ShinkaEvolve_examples-circle_packing-evaluate.py",
         "b8c6de3144b0d1c77e41b9ec62c4845b1e87bbd30692279d17cb2a0d1a7f22ab",
         {"adapted_validate_packing"})]:
        parsed = ast.parse(checked_source(filename, sha))
        funcs = [fn for fn in parsed.body if isinstance(fn, ast.FunctionDef) and fn.name in names]
        assert {fn.name for fn in funcs} == names
        exec(compile(ast.Module(funcs, type_ignores=[]), filename, "exec"), scope)
    centers, radii, total = scope["run_packing"]()
    validate = scope["adapted_validate_packing"]
    ok, msg = validate((centers, radii, total))
    assert ok, msg
    altered = centers.copy()
    altered[1] = altered[0]
    faults = {}
    for label, values in {"reported_sum": (centers, radii, total+1),
                          "overlap": (altered, radii, total)}.items():
        valid, reason = validate(values)
        assert not valid
        faults[label] = reason
    return dict(seed_radius_sum=float(total), valid=ok, rejected=faults)


def oscillator():
    groups = {}
    for prefix in ("all_", "one_expall_"):
        rows = []
        for path in sorted(UPSTREAM.glob(f"*DrivenOsci-{prefix}*.json")):
            trace = json.loads(path.read_text())
            result = trace["result"]
            assert math.isclose(result["R2"], statistics.mean(result["R2_list"]))
            rows.append(dict(file=path.name, R2=result["R2"], components=result["R2_list"],
                             steps=trace["steps"], tool_calls=trace["tool_calls"]))
        assert len(rows) == 5
        groups[prefix] = dict(runs=rows, median_R2=statistics.median(r["R2"] for r in rows),
                              median_acceleration=statistics.median(r["components"][1] for r in rows))
    return groups


def law_coverage():
    filename = "AI-Newton_aiphy-test_human_operating-benchmark.ipynb"
    nb = json.loads((UPSTREAM / filename).read_text())
    cell = next(c for c in nb["cells"] if "".join(c["source"]).strip() == "print(debugger.law_info(prop_tx_vk))")
    output = "".join(s for o in cell["outputs"] for s in o.get("text", []))
    output = re.sub(r"\x1b\[[;\d]*m", "", output)
    supported = ast.literal_eval(re.search(r"valid_experiments=(\[.*?\])", output)[1])
    other = re.search(r"Not valid experiments: \[(.*?)\]", output)[1].split(", ")
    return dict(notebook=filename, supported=supported, not_valid=other)


if __name__ == "__main__":
    manifest = json.loads((UPSTREAM / "manifest.json").read_text())
    for item in manifest:
        checked_source(item["file"], item["sha256"])
    print(json.dumps(dict(files_verified=len(manifest), shinka=circle_packing(),
                          sciexplorer=oscillator(), ai_newton=law_coverage()), indent=2))
