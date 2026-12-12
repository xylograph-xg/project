import json
from pathlib import Path

from .identity import register
from .store import encode


def seed(reg):
    rows = json.loads(
        Path(__file__).with_name("materials.json").read_text(encoding="utf-8")
    )
    results = []
    for item in rows:
        reference = json.loads(item["response"])
        (r,) = reference["PropertyTable"]["Properties"]
        locator = (
            "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/"
            + item["lookup"]
            + "/property/Title,IUPACName,SMILES,InChI,InChIKey,MolecularFormula/JSON"
        )
        digest = reg.put(encode(reference).encode())
        src = reg.source(locator, digest)
        original = reg.put(item["response"].encode())
        reg.db.execute(
            "INSERT OR IGNORE INTO dataset_files VALUES(?,?,?)",
            (src, "response.json", original),
        )
        role_basis = "项目材料清单中的用途标签"
        if item["name"] == "4CzIPN":
            role_basis = "10.1038/nature11687"
        elif item["name"] == "DABNA-1":
            role_basis = "10.1002/adma.201505491"
        elif item["name"] in ("Rubrene", "BCP"):
            role_basis = "初始用途标注，待文献复核"
        row = dict(
            name=item["name"],
            aliases=[r["IUPACName"], r["Title"]],
            smiles=r["SMILES"],
            formula=item["expected_formula"],
            inchi=r["InChI"],
            inchikey=r["InChIKey"],
            role=item["role"],
            basis=role_basis,
        )
        issue = None
        if item["name"] == "fac-Ir(ppy)3":
            issue = "PubChem 表示无法确证 fac 配位关系，保留原始记录"
        result = register(
            reg, src, digest, "1", row, "pubchem-json", problem=issue, verified=True
        )
        if result["status"] == "CHECKED":
            mid = result["molecule_id"]
            subject = "reference/CID-" + str(r["CID"])
            if not reg.db.execute(
                "SELECT 1 FROM review_records WHERE molecule_id=? AND source=? AND subject=?",
                (mid, src, subject),
            ).fetchone():
                reg.db.execute(
                    "INSERT INTO review_records(molecule_id,source,subject,reason,status,decision,reviewer,decided) VALUES(?,?,?,?,'CHECKED',?,'MolRegistry seed v1',CURRENT_TIMESTAMP)",
                    (
                        mid,
                        src,
                        subject,
                        item["identity_note"],
                        "核对系统名称、异构结构、式及 InChI",
                    ),
                )
        ref = item["registry_numbers"]
        rn = item["lookup"]
        if result["status"] == "CHECKED" and rn in ref["RN"]:
            refsrc = reg.source(
                f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/{r['CID']}/xrefs/RN/JSON",
                reg.put(encode(ref).encode()),
            )
            reg.db.execute(
                "INSERT OR IGNORE INTO aliases VALUES(?,?,?,?)",
                (result["molecule_id"], rn, "cas", refsrc),
            )
        results.append(result)
    return results
