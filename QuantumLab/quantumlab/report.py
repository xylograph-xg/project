import re
import numpy as np
from scipy.constants import physical_constants, Avogadro, c, h, electron_volt

EH = physical_constants["Hartree energy"][0]
FACTORS = {
    "Eh": 1.0,
    "eV": EH / electron_volt,
    "kJ/mol": EH * Avogadro / 1000,
    "kcal/mol": EH * Avogadro / 4184,
    "cm^-1": EH / (100 * h * c),
}
VERSION = "1.0"


def parse(raw, task, folder):
    g = task["geometry"]
    notes = [
        "Gas-phase electronic energies. No enthalpy, free energy or film correction.",
        "Root labels rank energies within this calculation. Cross-calculation state identity uncertain.",
    ]
    risk_notes = {
        "CT": "Charge transfer: test a suitable range-separated functional and diffuse basis.",
        "MR-TADF": "Check double-excitation character and benchmark correlated methods.",
        "diradical": "Single-reference response may fail; examine natural occupations and multireference states.",
        "metal": "Check spin ordering, relativistic effects, SOC and basis/ECP suitability.",
    }
    for tag in task["risk_tags"]:
        notes.append(risk_notes[tag])
    if g["multiplicity"] > 1:
        notes.append(
            "Open shell: inspect <S^2>, spin contamination and reference stability."
        )
    values = {}

    def put(key, value, unit, source, formula="identity"):
        values[key] = dict(value=value, unit=unit, source=source, operation=formula)

    def energy(key, x, src, op):
        put(
            key,
            x * FACTORS["eV"],
            "eV",
            src,
            op + "; multiply Eh by " + str(FACTORS["eV"]),
        )

    if task["kind"] == "xtb_opt":
        matches = [
            (i, line)
            for i, line in enumerate((folder / "xtb.log").read_text().splitlines(), 1)
            if re.search(r"TOTAL ENERGY\s+-?[\d.]+\s+Eh", line)
        ]
        i, line = matches[-1]
        put(
            "electronic_energy",
            float(re.search(r"TOTAL ENERGY\s+(-?[\d.]+)", line)[1]),
            "Eh",
            f"xtb.log:{i}",
        )
        put(
            "optimized_geometry",
            raw["geometry"]["angstrom"],
            "angstrom",
            "xtbopt.xyz:3-end",
        )
    else:
        if "geometry" in raw:
            put(
                "optimized_geometry",
                raw["geometry"]["angstrom"],
                "angstrom",
                "raw.json#/geometry/angstrom",
            )
        put("electronic_energy", raw["e_tot"], "Eh", "raw.json#/e_tot")
        put("dipole", raw["dip_moment_D"], "Debye", "raw.json#/dip_moment_D")
        put("mulliken_charges", raw["mulliken_e"], "e", "raw.json#/mulliken_e")
        put("spin_square", raw["spin_square"], "hbar^2", "raw.json#/spin_square")
        energies, occ = np.atleast_2d(raw["mo_energy"]), np.atleast_2d(raw["mo_occ"])
        for i, (es, oc) in enumerate(zip(energies, occ)):
            suffix = ("_alpha", "_beta")[i] if len(energies) > 1 else ""
            src = ["raw.json#/mo_energy", "raw.json#/mo_occ"]
            if any(oc > 0):
                energy(
                    "HOMO" + suffix,
                    max(es[oc > 0]),
                    src,
                    f"maximum occupied channel {i}",
                )
            if any(oc == 0):
                energy(
                    "LUMO" + suffix,
                    min(es[oc == 0]),
                    src,
                    f"minimum vacant channel {i}",
                )
            if any(oc > 0) and any(oc == 0):
                energy(
                    "orbital_gap" + suffix,
                    min(es[oc == 0]) - max(es[oc > 0]),
                    src,
                    f"LUMO-HOMO channel {i}",
                )
        if "response" in raw:
            for spin, roots in raw["response"].items():
                for i, r in enumerate(roots):
                    src = f"raw.json#/response/{spin}/{i}/"
                    label = spin[0].upper() + str(i + 1)
                    energy(
                        label, r["energy_Eh"], src + "energy_Eh", "vertical excitation"
                    )
                    put(
                        label + "_dominant_X",
                        r["dominant_X"],
                        "occupied MO, virtual MO (1-based), amplitude",
                        src + "dominant_X",
                    )
                    if "nto_weights" in r:
                        put(
                            label + "_nto_weights",
                            r["nto_weights"],
                            "1",
                            src + "nto_weights",
                        )
                    if "f_length" in r:
                        put(
                            label + "_oscillator_strength",
                            r["f_length"],
                            "1",
                            src + "f_length",
                        )
                        put(
                            label + "_transition_dipole",
                            r["transition_dipole_au"],
                            "e a0",
                            src + "transition_dipole_au",
                        )
            put(
                "vertical_delta_EST",
                values["S1"]["value"] - values["T1"]["value"],
                "eV",
                [values["S1"]["source"], values["T1"]["source"]],
                "vertical S1 minus vertical T1 at identical input geometry and method",
            )
        if "anion" in raw:
            energy(
                "vertical_IP",
                raw["cation"]["e_tot"] - raw["e_tot"],
                ["raw.json#/cation/e_tot", "raw.json#/e_tot"],
                "E(N-1)-E(N)",
            )
            energy(
                "vertical_EA",
                raw["e_tot"] - raw["anion"]["e_tot"],
                ["raw.json#/e_tot", "raw.json#/anion/e_tot"],
                "E(N)-E(N+1)",
            )
            notes.append(
                "Verify charged-state spin and basis convergence, especially anion binding with diffuse functions."
            )
    expected = (g["multiplicity"] ** 2 - 1) / 4
    if "spin_square" in raw and abs(raw["spin_square"] - expected) > 0.15:
        notes.append(
            "Spin contamination flag: <S^2> differs from S(S+1) by more than 0.15."
        )
    if "orbital_gap" in values and values["orbital_gap"]["value"] < 1.0:
        notes.append(
            "Small orbital gap (<1 eV) signals possible near-degeneracy. Check multireference character independently."
        )
    notes.append(
        "Single-reference diagnostics are incomplete. CT, MR-TADF and diradical labels require user assessment."
    )
    geometry_ref = task["geometry_reference"]
    coordinate_source = "input.json#/geometry"
    if task["kind"] in ("ground_opt", "xtb_opt"):
        geometry_ref = (
            "Final force-converged ground-state geometry, starting from " + geometry_ref
        )
        coordinate_source = "raw.json#/geometry"
    return dict(
        coordinate_source=coordinate_source,
        input_record="input.json",
        raw_record="raw.json",
        response_model=task["kind"],
        parser_version=VERSION,
        method=task["profile"],
        geometry_reference=geometry_ref,
        properties=values,
        confidence="local numerical calculation; no experimental calibration",
        limitations=notes,
    )
