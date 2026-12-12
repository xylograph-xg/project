import csv
import json
import math
from pathlib import Path

from rdkit import Chem

from .identity import register
from .store import encode


def records(path, fmt):
    if fmt in ("sdf", "mol", "mol2", "pdb"):
        if fmt == "sdf":
            with path.open("rb") as f:
                yield from (
                    ({}, mol, None)
                    for mol in Chem.ForwardSDMolSupplier(
                        f, removeHs=False, sanitize=False
                    )
                )
            return
        readers = dict(
            mol=Chem.MolFromMolFile, mol2=Chem.MolFromMol2File, pdb=Chem.MolFromPDBFile
        )
        opts = dict(removeHs=False, sanitize=False)
        if fmt == "mol2":
            opts["cleanupSubstructures"] = False
        if fmt == "pdb":
            opts["proximityBonding"] = False
        mol = readers[fmt](str(path), **opts)
        yield {}, mol, "PDB 键级与电子状态需核验" if fmt == "pdb" else None
        return
    with path.open(encoding="utf-8-sig", newline="") as f:
        if fmt == "csv":
            for row in csv.DictReader(f):
                yield row, None, None
        elif fmt == "json":
            value = json.load(f)
            if isinstance(value, dict) and "PropertyTable" in value:
                for r in value["PropertyTable"]["Properties"]:
                    yield (
                        dict(
                            name=r.get("Title") or r.get("IUPACName"),
                            external_id=r["CID"],
                            smiles=r.get("SMILES"),
                            inchi=r.get("InChI"),
                            inchikey=r.get("InChIKey"),
                            formula=r.get("MolecularFormula"),
                        ),
                        None,
                        None,
                    )
                return
            for row in value if isinstance(value, list) else [value]:
                yield row, None, None
        elif fmt in ("smi", "smiles", "jsonl"):
            for line in f:
                if not line.strip():
                    continue
                if fmt == "jsonl":
                    try:
                        yield json.loads(line), None, None
                    except ValueError as err:
                        yield {}, None, str(err)
                else:
                    fields = line.split(maxsplit=1)
                    yield (
                        dict(
                            smiles=fields[0],
                            name=fields[1].strip() if len(fields) > 1 else "",
                        ),
                        None,
                        None,
                    )
        else:
            raise ValueError("未知导入格式 " + fmt)


def xyz_frames(text):
    lines = iter(text.splitlines())
    for line in lines:
        if not line.strip():
            continue
        n = int(line)
        comment = next(lines, None)
        if n < 1 or comment is None:
            raise ValueError("无效 XYZ 头")
        frame = [str(n), comment]
        for _ in range(n):
            fields = next(lines, "").split()
            if len(fields) != 4 or not all(math.isfinite(float(v)) for v in fields[1:]):
                raise ValueError("无效 XYZ 坐标")
            Chem.GetPeriodicTable().GetAtomicNumber(fields[0])
            frame.append(" ".join(fields))
        yield "\n".join(frame) + "\n"


def ingest(reg, path, locator=None, fmt=None):
    path = Path(path)
    fmt = (fmt or path.suffix[1:]).lower()
    with path.open("rb") as f:
        digest = reg.put_stream(f)
    src = reg.source(locator or path.name, digest)
    immutable = reg.root / "objects" / digest[:2] / digest
    results = []
    try:
        if fmt in ("xyz", "log", "out"):
            if fmt == "xyz":
                frames = xyz_frames(immutable.read_text(encoding="utf-8"))
            else:
                import cclib

                parsed = cclib.io.ccread(str(immutable))
                if parsed is None or not hasattr(parsed, "atomcoords"):
                    raise ValueError("量化输出无可解析的坐标")
                frames = [parsed.writexyz(indices=[-1])]
            for index, frame in enumerate(frames, 1):
                key = str(index)
                if reg.db.execute(
                    "SELECT 1 FROM imports WHERE source=? AND record=?", (src, key)
                ).fetchone():
                    prev = reg.db.execute(
                        "SELECT molecule_id,status FROM imports WHERE source=? AND record=?",
                        (src, key),
                    ).fetchone()
                    results.append(dict(prev))
                    continue
                result = register(
                    reg,
                    src,
                    digest,
                    key,
                    dict(name=path.stem),
                    fmt,
                    problem="坐标不确定键级、电荷及电子态",
                )
                gh = reg.put(frame.encode())
                mid = result["molecule_id"]
                calc = None
                if fmt != "xyz":
                    calc = reg.db.execute(
                        "INSERT INTO calculation_records(molecule_id,method,version,parameters,status,source) VALUES(?,?,?,?,?,?)",
                        (
                            mid,
                            "cclib final frame",
                            cclib.__version__,
                            encode(
                                {
                                    "package": parsed.metadata.get("package"),
                                    "charge": getattr(parsed, "charge", None),
                                    "multiplicity": getattr(parsed, "mult", None),
                                }
                            ),
                            "IMPORTED",
                            src,
                        ),
                    ).lastrowid
                reg.db.execute(
                    "INSERT INTO geometries(molecule_id,file_hash,format,stage,source,calculation) VALUES(?,?,'xyz','imported',?,?)",
                    (mid, gh, src, calc),
                )
                results.append(result)
        else:
            for index, (row, mol, err) in enumerate(records(immutable, fmt), 1):
                if not isinstance(row, dict):
                    row, err = {}, "预期对象记录"
                if mol and mol.HasProp("_Name"):
                    row["name"] = mol.GetProp("_Name")
                results.append(
                    register(reg, src, digest, str(index), row, fmt, mol, err)
                )
        if not results:
            raise ValueError("空输入或缺少记录")
    except (
        ValueError,
        RuntimeError,
        KeyError,
        TypeError,
        csv.Error,
        UnicodeError,
    ) as err:
        results.append(
            register(reg, src, digest, "parse-error", {}, fmt, problem=str(err))
        )
    return results


def add_property(reg, mid, source, row):
    value = float(row["value"])
    if (
        not math.isfinite(value)
        or row["kind"] not in ("experimental", "calculated")
        or not row["unit"]
        or not row["locator"]
    ):
        raise ValueError("需要有限数值、单位、类型、证据定位")
    cond = row["conditions"]
    if not isinstance(cond, dict) or not cond:
        raise ValueError("请提供条件对象，缺失字段显式填 unknown")
    db = reg.db
    conditions = encode(cond)
    db.execute("INSERT OR IGNORE INTO conditions(details) VALUES(?)", (conditions,))
    cid = db.execute(
        "SELECT id FROM conditions WHERE details=?", (conditions,)
    ).fetchone()[0]
    args = (
        mid,
        row["name"],
        value,
        row["unit"],
        row["kind"],
        cid,
        source,
        row["locator"],
        "PENDING",
        row.get("state") or "",
    )
    cur = db.execute(
        "INSERT OR IGNORE INTO properties(molecule_id,name,value,unit,kind,condition_id,source,locator,status,state_label) VALUES(?,?,?,?,?,?,?,?,?,?)",
        args,
    )
    if cur.rowcount:
        different = db.execute(
            "SELECT 1 FROM properties WHERE molecule_id=? AND name=? AND unit=? AND kind=? AND condition_id=? AND state_label=? AND value<>?",
            (
                mid,
                row["name"],
                row["unit"],
                row["kind"],
                cid,
                row.get("state") or "",
                value,
            ),
        ).fetchone()
        reason = (
            "同条件下存在不同数值，核对来源"
            if different
            else "核对原文、数值、单位与条件"
        )
        reg.issue(mid, source, f"property/{cur.lastrowid}", reason)
