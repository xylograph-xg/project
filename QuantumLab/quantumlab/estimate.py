import json
from pathlib import Path
from pyscf import gto
from .structure import load
from .workflow import profile, DEFAULTS


def estimate(config):
    cfg = json.loads(config.read_text())
    limits = DEFAULTS | cfg.get("limits", {})
    rows = []
    for i, item in enumerate(cfg["inputs"]):
        if "registry_conformer" in item:
            from tempfile import TemporaryDirectory
            from .registry import export
            from .workflow import DATA

            DATA.mkdir(exist_ok=True, parents=True)
            with TemporaryDirectory(dir=DATA) as tmp:
                path = Path(tmp) / "in.xyz"
                export(item, config.parent, path)
                frames = list(load(path, item["charge"], item["multiplicity"]))
        else:
            frames = load(
                config.parent / item["file"], item["charge"], item["multiplicity"]
            )
        for n, g in enumerate(frames, 1):
            for step in cfg["steps"]:
                p = profile(step, g)
                row = dict(
                    input=i,
                    frame=n,
                    step=step["id"],
                    atoms=len(g["symbols"]),
                    resources=limits,
                )
                if p["engine"] == "PySCF":
                    mol = gto.M(
                        atom=list(zip(g["symbols"], g["angstrom"])),
                        basis=p["basis_set"],
                        charge=g["charge"],
                        spin=g["multiplicity"] - 1,
                        verbose=0,
                    )
                    nao = mol.nao_nr()
                    row.update(
                        basis_functions=nao,
                        electrons=mol.nelectron,
                        bytes_one_dense_ao_matrix=8 * nao**2,
                        scf_references=3
                        if step["kind"] == "delta_scf"
                        else "one per geometry"
                        if step["kind"] == "ground_opt"
                        else 1,
                    )
                row["within_size_limits"] = (
                    row["atoms"] <= limits["max_atoms"]
                    and row.get("basis_functions", 0) <= limits["max_ao"]
                )
                rows.append(row)
    return rows
