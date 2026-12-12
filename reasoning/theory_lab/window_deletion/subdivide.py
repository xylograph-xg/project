"""Certify constant OQAO rate boxes by subdivision; archive every decided leaf."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import ctypes
import fcntl
import hashlib
import json
import os
import sqlite3
import subprocess
import tempfile
import argparse
from pathlib import Path

import numpy as np

from theory_lab.window_deletion.channel_audit import RUN, PREVIOUS, SOURCE
from theory_lab.window_deletion.rate_intervals import CENTRES, EDGES, PERIOD, SIGMA, exact, measured_kernel, network, names, rows
from theory_lab.window_deletion.uniformized import phase
from theory_lab.cross_material_kinetics.window import lifetime
from theory_lab.window_deletion.window_bounds import box_rates


def rate_bound(library,row,low,high,kernel):
    # S-to-S readout on a reversible chain is a positive exponential mixture.
    # Each preceding pulse is <= exp(-beta*period) times the preceding one.
    # This is used only for constant rates inside each sub-box.
    jlo,c,nrlo=network(row,high)
    jhi,_,nrhi=network(row,low)
    beta=min(c+nrlo)
    lam=float(np.ceil(1.01*max(jhi.sum(axis=0)+c+nrhi)))
    delays,mass=kernel
    left=EDGES[:-1,None]-delays
    out=[]
    for maximum in (False,True):
        nr=nrlo if maximum else nrhi
        end=phase(library,np.zeros(3),5.,jlo,jhi,c,nr,lam,maximum,True)
        bins=phase(library,end,left,jlo,jhi,c,nr,lam,maximum,False)[...,0]@mass
        if maximum: bins/=(-np.expm1(-beta*PERIOD))
        out.append(bins)
    return box_rates(*out,EDGES)


def choose_split(row,lo,hi,kernel):
    x=(lo+hi)/2
    scores=[]
    for i in range(len(x)):
        a=x.copy();b=x.copy()
        a[i]=lo[i];b[i]=hi[i]
        spread=np.max(np.abs(np.log(exact(row,a,kernel)/exact(row,b,kernel))))
        scores.append(spread)
    return int(np.argmax(scores))


def run_one(db,lib,material,measured,kernel,max_nodes=10000):
    j=names.index(material)
    row=rows[j]
    low=np.array(row[2:])-SIGMA[j]
    high=np.array(row[2:])+SIGMA[j]
    # Consistency with at least one value in the plot-based interval at 10% tolerance.
    target=[1. / (1.1*measured[1]), 1. / (.9*measured[0])]
    if not db.execute("select 1 from cells where sample=? limit 1",(material,)).fetchone():
        db.execute("insert into cells(sample,id,lo,hi,result) values(?,?,?,?,?)",
                   (material,"r",json.dumps(low.tolist()),json.dumps(high.tolist()),"pending"))
        db.commit()
    for _ in range(max_nodes):
        stored=db.execute("select 1 from cells where sample=? and result='witness' limit 1",(material,)).fetchone()
        if stored: break
        record=db.execute("select id,lo,hi from cells where sample=? and result='pending' order by length(id),id limit 1",(material,)).fetchone()
        if not record: break
        key,low,high=record[0],np.array(json.loads(record[1])),np.array(json.loads(record[2]))
        centre=(low+high)/2
        k=1 / lifetime(exact(row,centre,kernel),CENTRES)
        interval=None
        if target[0] <= k <= target[1]:
            outcome="witness"
        else:
            interval=rate_bound(lib,row,low,high,kernel)
            if interval is not None and (interval[1]<target[0] or target[1]<interval[0]):
                outcome="excluded"
            else:
                outcome="split"
        with db:
            db.execute("update cells set result=?,k=?,klo=?,khi=? where sample=? and id=?",
                       (outcome,k,None if interval is None else interval[0],
                        None if interval is None else interval[1],material,key))
            if outcome=="split":
                axis=choose_split(row,low,high,kernel)
                mid=centre[axis]
                if not low[axis] < mid < high[axis]:
                    raise ArithmeticError("subdivision at machine precision")
                for bit in (0,1):
                    a=low.copy();b=high.copy()
                    if bit: a[axis]=mid
                    else: b[axis]=mid
                    db.execute("insert into cells(sample,id,lo,hi,result) values(?,?,?,?,?)",
                               (material,key+str(bit),json.dumps(a.tolist()),json.dumps(b.tolist()),"pending"))
    results={}
    for kind,count,fraction in db.execute("select result,count(*),sum(pow(0.5,length(id)-1)) from cells where sample=? group by result",(material,)):
        results[kind]={"nodes":count,"fraction_of_root":fraction} if kind!="split" else {"nodes":count}
    status = "witness" if "witness" in results else ("budget_exhausted" if "pending" in results else "excluded")
    return dict(sample=material, status=status, done=status != "budget_exhausted",observed_conditional_us=measured,target_rate_per_us=target,
                results=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-nodes", type=int, default=10000, help="每个样品本次最多处理的节点数")
    args = parser.parse_args()
    if args.max_nodes < 1:
        parser.error("--max-nodes 必须为正数")
    kernel=measured_kernel()
    obs=json.loads((PREVIOUS/"oqao.json").read_text())
    files=[Path(__file__),SOURCE/"uniformized.py", SOURCE/"window_bounds.py", SOURCE/"channel_audit.py",
           SOURCE.parent/"cross_material_kinetics/window.py",SOURCE.parent/"cross_material_kinetics/oqao.py",SOURCE/"interval_steps.c",SOURCE/"rate_intervals.py",
           PREVIOUS/"oqao.json",PREVIOUS.parent.parent/"triplet-identifiability/OQAO-SI.pdf"]
    fingerprint=hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()
    with (RUN/".subdivide.lock").open("a") as lock, tempfile.TemporaryDirectory(dir=RUN) as build:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        db=sqlite3.connect(RUN/("subdivision-"+fingerprint[:12]+".sqlite"))
        db.executescript("create table if not exists cells(sample text,id text,lo text,hi text,result text,k real,klo real,khi real, primary key(sample,id)); create index if not exists queue on cells(sample,result,length(id),id);")
        so=Path(build)/"steps.so"
        subprocess.run(["cc","-O2","-fPIC","-shared",str(SOURCE/"interval_steps.c"),"-o",str(so)],check=True)
        lib=ctypes.CDLL(str(so));lib.interval_steps.restype=None
        summary=dict(done=False, max_nodes_per_sample=args.max_nodes, fingerprint=fingerprint, database=Path(db.execute("pragma database_list").fetchone()[2]).name, outcomes=[])
        for x in obs:
            result=run_one(db,lib,x["sample"],x["measured_fit_conditional_90_us"],kernel,args.max_nodes)
            summary["outcomes"].append(result)
            summary["done"] = len(summary["outcomes"]) == len(obs) and all(r["done"] for r in summary["outcomes"])
            temp=RUN/".subdivision-summary.tmp"
            temp.write_text(json.dumps(summary,indent=2)+"\n")
            os.replace(temp,RUN/"subdivision.json")
            print(result,flush=True)
        db.close()
        if not summary["done"]:
            raise SystemExit("节点预算已用完，保留未决队列。再次运行本命令可续算。")


if __name__=="__main__":
    main()
