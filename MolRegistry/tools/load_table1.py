"""Import the three measured observables in Zhou et al., Table 1, first row."""

import argparse
import csv
import hashlib
from pathlib import Path

from molregistry.cli import resolve
from molregistry.ingest import add_property
from molregistry.store import Registry

PDF_HASH = "7402520d335ac5001bd30b992f3c98c06a432cab8e42c16e8956b27c2e535645"
DOI = "https://doi.org/10.1002/advs.202505338"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("card_directory", type=Path)
    p.add_argument("--root", type=Path, default=Path.home() / "process/MolRegistry")
    args = p.parse_args()
    pdf = args.card_directory / "source.pdf"
    raw = pdf.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PDF_HASH:
        raise ValueError("与查验的 PDF 版本不符")
    with (args.card_directory / "data.csv").open(encoding="utf-8-sig") as f:
        table = list(csv.DictReader(f))
    reg = Registry(args.root)
    with reg.db:
        reg.db.execute("BEGIN IMMEDIATE")
        mid = resolve(reg.db, "4CzIPN")
        source = reg.source(DOI, reg.put(raw))
        csv_hash = reg.put((args.card_directory / "data.csv").read_bytes())
        reg.db.execute(
            "INSERT OR IGNORE INTO dataset_files VALUES(?,?,?)",
            (source, "literature-card.csv", csv_hash),
        )
        for idx, name, value, unit in [
            (0, "PLQY", 94.0, "%"),
            (3, "prompt fluorescence lifetime", 14.2, "ns"),
            (4, "delayed fluorescence lifetime", 1.8, "μs"),
        ]:
            r = table[idx]
            if (
                float(r["value"]) != value
                or r["unit"] != unit
                or "4CzIPN" not in r["sample"]
            ):
                raise ValueError("数据卡与已核对的表 1 不符")
            cond = dict(solvent="toluene", atmosphere="degassed")
            if idx:
                cond.update(
                    concentration="20 μM",
                    temperature="room temperature",
                    method="TCSPC",
                    excitation_nm=375,
                    repetition_kHz=50,
                    detection_nm=550,
                )
            add_property(
                reg,
                mid,
                source,
                dict(
                    name=name,
                    kind="experimental",
                    value=value,
                    unit=unit,
                    conditions=cond,
                    locator="PDF p.3, Table 1 row 1; Figure 1",
                ),
            )
    print("Table 1 imported")


if __name__ == "__main__":
    main()
