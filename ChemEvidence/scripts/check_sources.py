"""Read-only interoperability check using the paper workspace's public PDF reader."""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT.parent / "paper"
CODE = """
import json,sys
from read.api import parser__parse_pdf
doc=parser__parse_pdf(sys.argv[1],{'max_figures':0})
print(json.dumps(doc.page_texts,ensure_ascii=False))
"""
# Separate acceptance assertions bind a named method to decisive source passages.
CHECKS = {
    "cho-md": (
        "si",
        25,
        [
            "324 host MADN molecules doped with 6 radicals TTM-TPA",
            "3.1%",
            "1 fs",
            "1.125 g/cm3",
        ],
        {"molecule_counts": "324 + 6", "timestep": "1 fs"},
    ),
    "aizawa-adc": (
        "si",
        7,
        [
            "ADC(2)c 2.199 2.233 –34 0.018",
            "T1 geometry optimized by unrestricted MP2/cc-pVDZ",
            "Q-Chem 5.3.0",
        ],
        {"basis_set": "cc-pVDZ"},
    ),
    "ehrmaier-adc": (
        "main",
        3,
        ["For Hz, ΔST = −0.28 eV.", "vertical energy gap"],
        {"geometry_method": "MP2 on S0"},
    ),
    "kim-tddft": (
        "main",
        2,
        ["GFN2-xTB", "B3LYP functional50 and the 6-31g(d) basis set", "64 failed"],
        {"functional": "B3LYP", "basis_set": "6-31G(d)"},
    ),
    "murto-radical": (
        "main",
        7,
        [
            "UB3LYP/def2-SVP level (for radicals)",
            "vertical excitation energies were evaluated at UCAM- B3LYP/def2-TZVP",
        ],
        {"basis_set": "def2-TZVP (excitation)"},
    ),
}


def main():
    sys.path.insert(0, str(ROOT))
    from chemevidence.core import Library, norm

    root = (
        Path(os.environ.get("CHEMEVIDENCE_DATA", Path.home() / "process/ChemEvidence"))
        / "demo"
    )
    db = Library(root)
    pages = {}
    for row in json.loads((ROOT / "seed/sources.json").read_text()):
        meta = row["metadata"]
        key = meta["pdf_hash"]
        db.bytes(key)
        r = subprocess.run(
            [
                str(PAPER / "infrastructure/environments/test/bin/python"),
                "-B",
                "-c",
                CODE,
                str(db.assets / key),
            ],
            cwd=PAPER,
            env={**os.environ, "PYTHONPATH": "infrastructure/bootstrap:."},
            capture_output=True,
            text=True,
            check=True,
        )
        pages[meta["source_id"]] = [norm(t) for t in json.loads(r.stdout)]
    report = []
    for method, (role, pg, terms, expected) in CHECKS.items():
        rev, c = db.latest(method)
        for e in c["evidence"]:
            if norm(e["quote"]) not in pages[e["source_id"]][e["page"] - 1]:
                raise ValueError(e["evidence_item_id"])
        t = pages[method + "-" + role][pg - 1]
        if not all(s in t for s in terms) or any(
            c["parameters"][k]["value"] != v for k, v in expected.items()
        ):
            raise ValueError(method)
        if method == "aizawa-adc":
            assert (
                abs((2.199 - 2.233) * 1000 - c["calculated_properties"][0]["value"])
                < 1e-8
            )
        report.append(
            dict(
                method=method,
                revision=rev,
                page=pg,
                source=role,
                checked_terms=terms,
                fields=expected,
            )
        )
    (root / "source-review.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    )
    print(f"paper.read: {len(pages)} PDF, {len(report)} method cards")


if __name__ == "__main__":
    main()
