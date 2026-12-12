"""Collect and replay independent trajectory blocks for the NPB pulse comparison."""
import argparse
from datetime import datetime
import hashlib
import io
from pathlib import Path
from research_paths import RESEARCH
import sqlite3
import subprocess
import tempfile
import zlib
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = RESEARCH / "exciton-return-disorder"
BLOCK = 512
MODELS = {"nearest": ("nearest", 0., 7.), "shell": ("shell", 0., 7.),
          "correlated": ("nearest", 1/3, 7.), "dexter": ("dexter", 0., 7.),
          "dexter-correlated": ("dexter", 1/3, 7.)}
CENTERS = np.arange(-299.5, 200., 1)


def parse_block(raw, rows, columns):
    lines = raw.splitlines()
    if len(lines) != rows or any(row.strip().count(b" ") != columns - 1 for row in lines):
        raise ValueError("invalid simulation block dimensions")
    values = np.fromstring(raw, sep=" ")
    if len(values) != rows * columns or not np.isfinite(values).all():
        raise ValueError("invalid simulation data")
    return values.reshape(rows, columns)


def fingerprint():
    src = ROOT / "theory_lab/exciton_walk.cpp"
    return hashlib.sha256(src.read_bytes()).hexdigest()


def database():
    db = sqlite3.connect(OUT / "walks.sqlite3", timeout=20)
    db.execute("create table if not exists batches(model text, temp real, batch integer, "
               "source text, data blob, primary key(model,temp,batch))")
    return db


def read_blocks(db, model, temp):
    rows = db.execute("select source,data from batches where model=? and temp=? order by batch",
                      (model, temp))
    sha = fingerprint()
    result = []
    for source, data in rows:
        if source != sha:
            raise ValueError("trajectory formula changed")
        result.append(np.load(io.BytesIO(zlib.decompress(data)), allow_pickle=False))
    return np.array(result)


def collect(models, temps, limit, until):
    sha = fingerprint()
    # Build from the same source to which all block records are bound.
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        executable = Path(tmp)/"walk"
        subprocess.run(["clang++", "-std=c++17", "-O3", str(ROOT/"theory_lab/exciton_walk.cpp"),
                        "-o", str(executable)], check=True)
        with database() as db:
            for batch in range(limit):
                for model in models:
                    family, gamma, alpha = MODELS[model]
                    for temp in temps:
                        if until and datetime.now(until.tzinfo) >= until:
                            return
                        old = db.execute("select source from batches where model=? and temp=? and batch=?",
                                         (model,temp,batch)).fetchone()
                        if old:
                            if old[0]!=sha:
                                raise ValueError("unmatched trajectory source")
                            continue
                        raw = subprocess.check_output([str(executable),family,str(temp),str(gamma),
                                                       str(alpha),str(BLOCK*batch),str(BLOCK)])
                        arr = parse_block(raw, 23, 510)
                        if arr.shape!=(23,510) or not np.all(arr[:,8:].sum(axis=1)==BLOCK):
                            raise ValueError("incomplete trajectory block")
                        if not (np.all(arr[:,4]<=arr[:,5]) and np.all(arr[:,5]<=BLOCK)
                                and np.all(np.diff(arr[:,4])<=0)):
                            raise ValueError("invalid persistence")
                        buf = io.BytesIO()
                        np.save(buf,arr,allow_pickle=False)
                        db.execute("insert into batches values(?,?,?,?,?)",
                                   (model,temp,batch,sha,zlib.compress(buf.getvalue(),3)))
                db.commit()


if __name__=="__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--models",nargs="+",choices=list(MODELS),required=True)
    cli.add_argument("--temps",nargs="+",type=float,required=True)
    cli.add_argument("--blocks",type=int,required=True)
    cli.add_argument("--until",type=datetime.fromisoformat)
    args=cli.parse_args()
    collect(args.models,args.temps,args.blocks,args.until)
