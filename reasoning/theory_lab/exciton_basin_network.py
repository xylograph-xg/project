"""Thermal energy of pumped excitons in two spatial domains; energies in meV."""
import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from research_paths import RESEARCH
import sqlite3
import numpy as np
from scipy.sparse import coo_matrix, diags, eye
from scipy.sparse.linalg import spsolve

OUT=RESEARCH / "exciton-loss-clock"
KB=.08617333262
TEMPS=[150,190,230,270,310,375,450]
KAPPAS=np.geomspace(1.e-6,1.,10)


def landscape(d,side,seed,correlated=False,control=False):
    shape=(2*side,)+(side,)*(d-1)
    idx=np.arange(np.prod(shape)).reshape(shape)
    phase=(idx//side**(d-1)<side).ravel()
    rng=np.random.default_rng(np.random.SeedSequence([8933,d,side,seed]))
    z=rng.normal(size=shape)
    if correlated:
        z=(z+sum(.35*(np.roll(z,1,i)+np.roll(z,-1,i)) for i in range(d)))/np.sqrt(1+2*d*.35**2)
    energy=65.*phase+np.where(phase,20. if control else 50.,20.)*z.ravel()
    left=np.tile(idx.ravel(),d)
    right=np.concatenate([np.roll(idx,-1,i).ravel() for i in range(d)])
    return phase,energy,left,right


def sample(d,side,model,seed):
    phase,e,i,j=landscape(d,side,seed,model=="correlated",model=="shift")
    n=len(e)
    bare=np.where(phase[i]==phase[j],1., 1. if model=="open" else .0001)/(2*d)
    delta=e[j]-e[i]
    rows=[]
    for t in TEMPS:
        beta=1/(KB*t)
        mass=np.exp(-beta*(e-e.min()))
        pi=mass/mass.sum()
        cold=pi@e
        p0=np.full(n,1/n)
        pintra=np.where(phase,.5*pi/pi[phase].sum(),.5*pi/pi[~phase].sum())
        if model=="marcus":
            forward=bare*np.exp(-beta*(delta/2+delta**2/(4*160.)))
            back=bare*np.exp(-beta*(-delta/2+delta**2/(4*160.)))
        else:
            forward=bare*np.exp(-beta*np.maximum(delta,0.))
            back=bare*np.exp(-beta*np.maximum(-delta,0.))
        if not np.allclose(forward*pi[i],back*pi[j],rtol=2e-12,atol=1e-18):
            raise ArithmeticError("detailed balance")
        jumps=coo_matrix((np.r_[forward,back],(np.r_[j,i],np.r_[i,j])),shape=(n,n)).tocsc()
        m=diags(np.asarray(jumps.sum(axis=0)).ravel(),format="csc")-jumps
        ident=eye(n,format='csc')
        offsets=[]
        for k in KAPPAS:
            p=spsolve(m+k*ident,k*p0)
            if abs(p.sum()-1)>3e-8 or p.min()<0:raise ArithmeticError("mass")
            offsets.append(float(p@e-cold))
        rows.append(dict(T=t,eq=cold,plateau=pintra@e-cold,eqA=pi[phase].sum(),
                         iprA=np.sum((pi[phase]/pi[phase].sum())**2),offsets=offsets))
    return rows


def collect(cases,seeds,until):
    OUT.mkdir(parents=True,exist_ok=True)
    digest=sha256(Path(__file__).read_bytes()).hexdigest()
    with sqlite3.connect(OUT/"basins.sqlite3",timeout=60) as db:
        db.execute("create table if not exists draws(d int,side int, model text,seed int,sha text,result text,primary key(d,side,model,seed))")
        for seed in range(seeds):
            for d,side,model in cases:
                if until and datetime.now(until.tzinfo)>=until:return
                key=(int(d),int(side),model,seed)
                old=db.execute("select sha from draws where (d,side,model,seed)=(?,?,?,?)",key).fetchone()
                if old:
                    if old[0]!=digest: raise ValueError("source changed")
                    continue
                data=sample(*key)
                db.execute("insert into draws values(?,?,?,?,?,?)",(*key,digest,json.dumps(data,allow_nan=False)))
                db.commit()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--cases",nargs="+",required=True,help="d:side:model, e.g. 2:16:ma")
    parser.add_argument("--seeds",type=int,required=True)
    parser.add_argument("--until",type=datetime.fromisoformat)
    args=parser.parse_args()
    cases=[s.split(":") for s in args.cases]
    for d,side,model in cases:
        if model not in ("ma","marcus","correlated","open","shift") or int(side)<3 or int(d) not in (1,2,3):
            parser.error("invalid lattice or kernel")
    collect(cases,args.seeds,args.until)
