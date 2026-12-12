"""Acceptance check against retained native output, API records and cache receipts."""

import hashlib
import json
import math
import re
import sys
from pathlib import Path
from quantumlab.report import FACTORS, parse


def check(batch):
    rows = json.loads((batch / "manifest.json").read_text())
    assert rows
    for row in rows:
        assert row["status"] == "success", row
        folder = batch / row["result"]
        receipt = json.loads((folder.parent / "success.json").read_text())
        assert receipt["attempt"] == folder.name
        for name, expected in receipt["hashes"].items():
            assert (
                hashlib.sha256((folder / name).read_bytes()).hexdigest() == expected
            ), name
        raw, task, report = [
            json.loads((folder / name).read_text())
            for name in ("raw.json", "input.json", "report.json")
        ]
        assert parse(raw, task, folder) == report
        props = report["properties"]
        for value in props.values():
            sources = value["source"]
            for source in [sources] if isinstance(sources, str) else sources:
                if source.startswith("raw.json#/"):
                    pointer = raw
                    for token in source.split("/")[1:]:
                        pointer = (
                            pointer[int(token)]
                            if isinstance(pointer, list)
                            else pointer[token]
                        )
                else:
                    file, lines = source.split(":")
                    assert len((folder / file).read_text().splitlines()) >= int(
                        lines.split("-")[0]
                    )
        if "e_tot" in raw:
            logs = (folder / "stdout.log").read_text()
            scf = [
                float(s)
                for s in re.findall(
                    r"^converged SCF energy = ([-.0-9Ee+]+)", logs, re.M
                )
            ]
            assert any(abs(e - raw["e_tot"]) < 1e-8 for e in scf)
            assert abs(sum(raw["mulliken_e"]) - task["geometry"]["charge"]) < 1e-5
        if "response" in raw:
            diff = (
                raw["response"]["singlet"][0]["energy_Eh"]
                - raw["response"]["triplet"][0]["energy_Eh"]
            )
            assert math.isclose(
                diff * FACTORS["eV"],
                props["vertical_delta_EST"]["value"],
                abs_tol=1e-10,
            )
            for r in raw["response"]["singlet"]:
                f = (
                    2
                    * r["energy_Eh"]
                    * sum(v * v for v in r["transition_dipole_au"])
                    / 3
                )
                assert math.isclose(f, r["f_length"], abs_tol=1e-9)
                if "nto_weights" in r:
                    assert abs(sum(r["nto_weights"]) - 1) < 1e-8
        if "cation" in raw:
            for name, delta in [
                ("vertical_IP", raw["cation"]["e_tot"] - raw["e_tot"]),
                ("vertical_EA", raw["e_tot"] - raw["anion"]["e_tot"]),
            ]:
                assert math.isclose(delta * FACTORS["eV"], props[name]["value"])
    print(f"{batch.name}: verified {len(rows)} task records")


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        check(Path(arg))
