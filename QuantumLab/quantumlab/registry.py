"""Read a retained conformer using the public MolRegistry job export."""

import json
import os
import subprocess
from pathlib import Path


def export(item, base, target):
    cli = os.getenv(
        "MOLREGISTRY_CLI", str(Path.home() / "venv/MolRegistry/bin/molregistry")
    )
    args = [cli]
    if "registry_root" in item:
        args.extend(["--root", str((base / item["registry_root"]).resolve())])
    payload = json.loads(
        subprocess.check_output(
            args + ["job", str(item["registry_conformer"]), "xtb"], text=True
        )
    )
    if any(payload[k] != item[k] for k in ("charge", "multiplicity")):
        raise ValueError("declared electronic state conflicts with MolRegistry")
    target.write_text(payload["xyz"])
    target.with_suffix(".registry.json").write_text(json.dumps(payload, indent=2))
    return f"MolRegistry molecule {payload['molecule_id']}, geometry {payload['geometry_id']}"
