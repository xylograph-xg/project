"""ChemRuntime job schema v1. Only local files pass between the applications."""

import hashlib
import json
import math
import os
import re
import subprocess
from pathlib import Path

from rdkit import Chem

from .ingest import xyz_frames
from .store import encode


def parent_data(reg, parent):
    row = reg.db.execute(
        """SELECT c.id,g.molecule_id,g.id AS gid,s.charge,s.multiplicity,
        s.id AS sid,f.path FROM conformers c JOIN geometries g ON c.geometry=g.id
        JOIN files f ON f.sha256=g.file_hash JOIN calculation_records r ON r.id=c.collection
        JOIN states s ON s.id=r.state_id WHERE c.id=? AND c.status='KEPT' AND g.format='mol'""",
        (parent,),
    ).fetchone()
    if not row:
        raise ValueError("需要已收敛且保留的预优化构象")
    mol = Chem.MolFromMolFile(str(reg.root / row["path"]), removeHs=False)
    return row, Chem.MolToXYZBlock(mol, precision=8)


def job(reg, parent, engine, timeout):
    r, xyz = parent_data(reg, parent)
    return dict(
        engine=engine,
        task_type="optimize" if engine == "xtb" else "search",
        molecule_id=r["molecule_id"],
        geometry_id=str(r["gid"]),
        xyz=xyz,
        charge=r["charge"],
        multiplicity=r["multiplicity"],
        resources=dict(threads=1, memory_mb=2048, timeout_s=timeout),
    )


def receive(reg, folder):
    folder = Path(folder)
    raw = (folder / "record.json").read_bytes()
    record = json.loads(raw)
    if (
        record["schema_version"] != 1
        or record["status"] not in ("SUCCEEDED", "FAILED", "CANCELLED", "BLOCKED")
        or record["engine"] not in ("xtb", "crest")
    ):
        raise ValueError("需要 ChemRuntime v1 终态回执")
    engine = record["engine"]
    files = {}
    for entry in record["input_files"] + record["output_files"]:
        name = entry["path"]
        path = folder / name
        if name != path.name or path.is_symlink() or name in files:
            raise ValueError("回执文件路径异常")
        with path.open("rb") as f:
            actual = reg.put_stream(f)
        if actual != entry["sha256"]:
            raise ValueError("回执文件摘要不符 " + name)
        files[name] = reg.root / "objects" / actual[:2] / actual
    req = json.loads(files["input.json"].read_text(encoding="utf-8"))
    parent = reg.db.execute(
        "SELECT id FROM conformers WHERE geometry=?", (req["geometry_id"],)
    ).fetchone()
    if not parent:
        raise ValueError("父构象不存在")
    expected = job(reg, parent[0], engine, req["resources"]["timeout_s"])
    for key in (
        "engine",
        "task_type",
        "molecule_id",
        "geometry_id",
        "xyz",
        "charge",
        "multiplicity",
    ):
        if expected[key] != req[key] or (key != "xyz" and req[key] != record[key]):
            raise ValueError("输入与注册构象不匹配 " + key)
    r, _ = parent_data(reg, parent[0])
    digest = reg.put(raw)
    src = reg.source("ChemRuntime/job/" + record["job_id"], digest)
    existing = reg.db.execute(
        "SELECT id,status FROM calculation_records WHERE source=?", (src,)
    ).fetchone()
    if existing:
        return dict(collection=existing[0], status=existing[1], reused=True)
    for name, path in files.items():
        reg.db.execute(
            "INSERT OR IGNORE INTO dataset_files VALUES(?,?,?)", (src, name, path.name)
        )
    method = record["method"]
    calc = reg.db.execute(
        "INSERT INTO calculation_records(molecule_id,state_id,method,version,parameters,status,source) VALUES(?,?,?,?,?,?,?)",
        (
            r["molecule_id"],
            r["sid"],
            method,
            record["engine_version"],
            encode(req["resources"]),
            record["status"],
            src,
        ),
    ).lastrowid
    if record["status"] != "SUCCEEDED":
        return dict(collection=calc, status=record["status"], error=record.get("error"))
    values = json.loads(files["values.json"].read_text(encoding="utf-8"))
    target = "xtbopt.xyz" if engine == "xtb" else "crest_conformers.xyz"
    frames = list(xyz_frames(files[target].read_text(encoding="utf-8")))
    if len(frames) != (1 if engine == "xtb" else values["conformers"]) or not frames:
        raise ValueError("构象数量与回执不符")
    symbols = [line.split()[0] for line in req["xyz"].splitlines()[2:]]
    for frame in frames:
        if symbols != [line.split()[0] for line in frame.splitlines()[2:]]:
            raise ValueError("输出原子数或元素顺序发生变化")
        gh = reg.put(frame.encode())
        geom = reg.db.execute(
            "INSERT INTO geometries(molecule_id,file_hash,format,stage,source,calculation) VALUES(?,?,'xyz',?,?,?)",
            (r["molecule_id"], gh, "semiempirical_optimized", src, calc),
        ).lastrowid
        energy = (
            values["total_energy"]
            if engine == "xtb"
            else float(frame.splitlines()[1].split()[0])
        )
        if not math.isfinite(energy) or (engine == "xtb" and values["unit"] != "Eh"):
            raise ValueError("能量单位或数值异常")
        reg.db.execute(
            "INSERT INTO conformers(collection,geometry,parent,energy,unit,method,status) VALUES(?,?,?,?,'Eh',?,'PENDING')",
            (calc, geom, parent[0], energy, method),
        )
    reg.issue(
        r["molecule_id"], src, f"collection/{calc}", "核验优化后键连、构型与构象集合"
    )
    return dict(collection=calc, frames=len(frames))


def refine(reg, parent, engine, timeout, executable):
    if not 1 <= timeout <= 86400:
        raise ValueError("timeout 必须在 1–86400 秒之间")
    request = job(reg, parent, engine, timeout)
    # A dedicated queue isolates worker draining and binds resumption to the
    # exact input. A persisted terminal failure is also a completed attempt.
    fingerprint = hashlib.sha256(encode(request).encode()).hexdigest()
    root = reg.root / "chemruntime" / fingerprint
    root.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, CHEM_DATA=str(root))
    path = root / "request.json"
    path.write_text(encode(request))
    saved_id = root / "submitted.id"
    if saved_id.exists():
        jid = saved_id.read_text(encoding="utf-8").strip()
    else:
        prior = sorted((root / "jobs").glob("*/record.json"))
        if len(prior) > 1:
            raise ValueError("同一输入存在多个回执，需要核对")
        if prior:
            jid = prior[0].parent.name
        else:
            jid = subprocess.check_output(
                [executable, "submit", str(path)], env=env, text=True
            ).strip()
        if not re.fullmatch("[0-9a-f]{32}", jid):
            raise ValueError("ChemRuntime 返回未知任务编号")
        temporary = root / "submitted.tmp"
        temporary.write_text(jid)
        temporary.replace(saved_id)
    if not re.fullmatch("[0-9a-f]{32}", jid):
        raise ValueError("已保存的任务编号损坏")
    folder = root / "jobs" / jid
    record = json.loads((folder / "record.json").read_text(encoding="utf-8"))
    if record["status"] in ("PENDING", "RUNNING"):
        subprocess.run([executable, "work"], env=env, check=True)
    return receive(reg, folder)
