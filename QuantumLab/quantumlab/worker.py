"""Isolated scientific worker. raw.json is a lossless extract of the named API fields used by the parser."""

import json
import subprocess
from pathlib import Path
import numpy as np
from pyscf import gto, scf, dft, lib
from .structure import load, geometry


def ground(g, p, limits):
    mol = gto.M(
        atom=list(zip(g["symbols"], g["angstrom"])),
        unit="Angstrom",
        basis=p["basis_set"],
        charge=g["charge"],
        spin=g["multiplicity"] - 1,
        max_memory=limits["memory_mb"],
        verbose=4,
    )
    if mol.nao_nr() > limits["max_ao"]:
        raise ValueError(f"AO count {mol.nao_nr()} exceeds limit")
    if p["electronic_structure_method"] == "DFT":
        mf = dft.UKS(mol) if mol.spin else dft.RKS(mol)
        mf.xc = p["functional"]
        mf.grids.level = p["integration_grid"]
    else:
        mf = scf.UHF(mol) if mol.spin else scf.RHF(mol)
    mf.conv_tol = p["convergence_thresholds"]["energy_Eh"]
    mf.max_cycle = p["convergence_thresholds"]["max_cycles"]
    mf.kernel()
    if not mf.converged:
        raise RuntimeError("SCF failed to converge")
    return mf


def response(mf, p, method):
    if mf.mol.spin:
        raise ValueError(
            "spin-resolved response requires restricted closed-shell reference"
        )
    out = {}
    for state in ["singlet", "triplet"]:
        td = mf.TDA() if method == "tda" else mf.TDDFT()
        td.singlet = state == "singlet"
        td.nstates = p["number_of_roots"]
        td.conv_tol = p["convergence_thresholds"]["response"]
        e, pairs = td.kernel()
        if len(e) != td.nstates or not all(td.converged) or min(e) <= 0:
            raise RuntimeError("missing, unstable or unconverged response roots")
        if td.singlet:
            # get_nto normalizes X in place in PySCF 2.15.1.
            # Extract length-gauge observables before requesting any NTOs.
            oscillator = td.oscillator_strength()
            transition = td.transition_dipole()
        roots = []
        for i, (x, y) in enumerate(pairs):
            a, b = np.unravel_index(np.abs(x).argmax(), x.shape)
            root = {
                "energy_Eh": float(e[i]),
                "dominant_X": [int(a) + 1, int(b + x.shape[0]) + 1, float(x[a, b])],
            }
            if td.singlet:
                root.update(
                    f_length=float(oscillator[i]),
                    transition_dipole_au=transition[i].tolist(),
                )
            if td.singlet and method == "tda":
                weights, coeff = td.get_nto(state=i + 1, verbose=0)
                root["nto_weights"] = weights.tolist()
                root["nto_AO_coefficients"] = coeff.tolist()
                root["AO_labels"] = mf.mol.ao_labels()
            roots.append(root)
        out[state] = roots
    return out


def run(task):
    p, g, job, limits = (task[k] for k in ("profile", "geometry", "kind", "limits"))
    lib.num_threads(limits["threads"])
    if job == "xtb_opt":
        Path("input.xyz").write_text(
            str(len(g["symbols"]))
            + "\nangstrom\n"
            + "".join(
                f"{s} {x} {y} {z}\n"
                for s, (x, y, z) in zip(g["symbols"], g["angstrom"])
            )
        )
        from .runtime import CHEM, optimize

        if CHEM.is_file():
            optimize(Path("input.xyz").read_text(), g, limits)
        else:
            with open("xtb.log", "w") as log:
                subprocess.run(
                    [
                        "xtb",
                        "input.xyz",
                        "--gfn",
                        "2",
                        "--opt",
                        "--chrg",
                        str(g["charge"]),
                        "--uhf",
                        str(g["multiplicity"] - 1),
                    ],
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    check=True,
                )
        if "GEOMETRY OPTIMIZATION CONVERGED" not in Path("xtb.log").read_text():
            raise RuntimeError("xTB optimization did not converge")
        (final,) = load(Path("xtbopt.xyz"), g["charge"], g["multiplicity"])
        if final["symbols"] != g["symbols"]:
            raise RuntimeError("atom order changed")
        return {"geometry": final}
    if job == "ground_opt":
        from .optimize import minimum

        mf, g = minimum(g, p, limits, ground)
    else:
        mf = ground(g, p, limits)
    out = {
        "e_tot": float(mf.e_tot),
        "converged": mf.converged,
        "nao": mf.mol.nao_nr(),
        "mo_energy": mf.mo_energy.tolist(),
        "mo_occ": mf.mo_occ.tolist(),
        "dip_moment_D": mf.dip_moment(unit="Debye").tolist(),
        "mulliken_e": mf.mulliken_pop()[1].tolist(),
        "spin_square": float(mf.spin_square()[0]),
    }
    if job == "ground_opt":
        out["geometry"] = g
    if job in ("tda", "tddft"):
        out["response"] = response(mf, p, job)
    if job == "delta_scf":
        for label, delta in [("cation", 1), ("anion", -1)]:
            ion = geometry(
                g["symbols"],
                g["angstrom"],
                g["charge"] + delta,
                task["ion_multiplicities"][label],
            )
            charged = ground(ion, p, limits)
            out[label] = {
                "e_tot": float(charged.e_tot),
                "geometry": ion,
                "converged": charged.converged,
                "spin_square": float(charged.spin_square()[0]),
            }
    return out


if __name__ == "__main__":
    task = json.loads(Path("input.json").read_text())
    result = run(task)
    Path("raw.tmp").write_text(json.dumps(result, allow_nan=False, indent=2))
    Path("raw.tmp").replace("raw.json")
