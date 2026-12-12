"""Paired diluteness controls for the NPB pulse, with morphology-level sampling."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import zlib

import numpy as np
from theory_lab.npb_compare import spectra_modes
from theory_lab.npb_walks import OUT, parse_block

SOURCE = Path(__file__).with_name("exciton_encounters.cpp")
GATES = np.array([.5, 1, 2, 5, 10, 20, 30, 50, 75, 105, 250, 400])
DENSITY = [.0005, .002, .01, .04]
RULE = ["pass", "keep_resident", "remove_both"]
BLOCK = 4


def check(a):
    born, alive, one, two = np.moveaxis(a[..., :4], -1, 0)
    assert np.array_equal(born, alive + one + two * [1, 1, 2])
    assert np.array_equal(alive, a[..., 6:].sum(-1))
    assert np.all(a[:, :, 1:, 6:] <= a[:, :, :1, 6:])
    assert np.all(np.diff(alive, axis=0) <= 0)


def db_open():
    db = sqlite3.connect(OUT / "encounters.sqlite3", timeout=30)
    db.execute("create table if not exists runs(L integer,T integer,w real,tau real,"
               "b integer,sha text,data blob,primary key(L,T,w,tau,b))")
    return db


def collect(lengths, temps, shell, tau, blocks):
    sha = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(dir=OUT) as tmp, db_open() as db:
        exe = Path(tmp) / "pair"
        subprocess.run(["clang++", "-std=c++17", "-O3", str(SOURCE), "-o", str(exe)], check=True)
        for b in range(blocks):
            for length in lengths:
                for t in temps:
                    key = length, t, shell, tau, b
                    row = db.execute("select sha from runs where (L,T,w,tau,b)=(?,?,?,?,?)",key).fetchone()
                    if row:
                        if row[0] != sha:
                            raise ValueError("encounter source changed")
                        continue
                    command = [str(exe), *map(str, [length,t,shell,tau,b*BLOCK,BLOCK])]
                    output = subprocess.check_output(command)
                    arr = parse_block(output, len(GATES)*4*3, 508).reshape(len(GATES),4,3,508)
                    check(arr)
                    buf = io.BytesIO()
                    np.save(buf,arr,allow_pickle=False)
                    db.execute("insert into runs values(?,?,?,?,?,?,?)",(*key,sha,zlib.compress(buf.getvalue(),3)))
            db.commit()


def analyze():
    result = []
    sha = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    with db_open() as db:
        cases = list(db.execute("select distinct L,T,w,tau from runs order by L,T,w,tau"))
        for key in cases:
            blocks = []
            for tag,blob in db.execute("select sha,data from runs where (L,T,w,tau)=(?,?,?,?) order by b",key):
                if tag != sha:
                    raise ValueError("encounter source changed")
                blocks.append(np.load(io.BytesIO(zlib.decompress(blob)), allow_pickle=False))
            a = np.array(blocks)
            # Resample independent boxes, keeping the reaction-free control in each draw.
            rng = np.random.default_rng(243)
            weight = rng.multinomial(len(a), np.full(len(a),1/len(a)), size=120)
            weight = np.vstack([np.ones(len(a)),weight])
            for g in (4,6,9,10):
                for d in (1,2,3):
                    data = np.einsum("rb,bik->rik",weight,a[:,g,d],optimize=True)
                    if np.any(data[:,:,1] < 2):
                        continue
                    mode = spectra_modes(data[:,:,7:-1],10)
                    mass = data[:,:,1] / data[:,0:1,1]
                    mean = data[:,:,4] / data[:,:,1]
                    for rule in (1,2):
                        dm = mode[:,rule]-mode[:,0]
                        result.append(dict(L=key[0],T=key[1],second=key[2],lifetime_ms=key[3],
                                           morphologies=len(a)*BLOCK,gate_ms=GATES[g].item(),
                                           initial_fraction=DENSITY[d],rule=RULE[rule],
                                           retained=mass[0,rule],mass_ci=np.quantile(mass[1:,rule],[.025,.975]).tolist(),
                                           shift_meV=dm[0],shift_ci=np.quantile(dm[1:],[.025,.975]).tolist(),
                                           mean_shift_meV=mean[0,rule]-mean[0,0],
                                           control_mode=mode[0,0],mode=mode[0,rule]))
    (OUT/"encounter-check.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--lengths",nargs="+",type=int,default=[24,32])
    parser.add_argument("--temps",nargs="+",type=int,default=[12,30,60,85])
    parser.add_argument("--shell",type=float,default=0)
    parser.add_argument("--tau",type=float,default=243)
    parser.add_argument("--blocks",type=int,default=0)
    args = parser.parse_args()
    if args.blocks:
        collect(args.lengths,args.temps,args.shell,args.tau,args.blocks)
    else:
        analyze()
