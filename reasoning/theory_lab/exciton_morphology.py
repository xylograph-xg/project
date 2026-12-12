"""Same realized DOS in every morphology; vary only positions and spatial transfer range."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import numpy as np
from scipy.sparse import coo_matrix, diags, eye
from scipy.sparse.linalg import spsolve

from theory_lab.exciton_basin_network import KB, OUT

SIDE=24
KAPPAS=(1e-5,1e-4,1e-3)
CELLS=(1,3,6,12)
REGIMES=((1,.0001),(1,.01),(1,1.),(3,.0001),(3,.01),(3,1.))


@lru_cache(maxsize=None)
def geometry(cell,radius):
    coord=np.indices((SIDE,SIDE))
    a=(coord[0]//cell+coord[1]//cell)%2==0
    ids=np.arange(SIDE**2).reshape(a.shape)
    i=[]; j=[]; weights=[]
    for dx in range(radius+1):
        for dy in range(-radius,radius+1):
            distance=dx**2+dy**2
            if distance>radius**2 or (dx==0 and dy<=0):
                continue
            i.append(ids.ravel()); j.append(np.roll(ids,(dx,dy),(0,1)).ravel())
            weights.append(distance**-3.)
    spatial=np.repeat(np.array(weights)/(2*sum(weights)),ids.size)
    return a.ravel(),np.concatenate(i),np.concatenate(j),spatial


def case(energies,cell,radius,eta):
    phase,i,j,spatial=geometry(cell,radius)
    e=np.empty(SIDE**2)
    e[phase],e[~phase]=energies
    beta=1/(KB*270)
    p0=np.ones(len(e))/len(e)
    pi=np.exp(-beta*(e-e.min()));pi/=pi.sum()
    w=spatial*np.where(phase[i]==phase[j],1.,eta)
    delta=e[j]-e[i]
    forward=w*np.exp(-beta*np.maximum(delta,0.))
    reverse=w*np.exp(-beta*np.maximum(-delta,0.))
    assert np.max(np.abs(forward*pi[i]-reverse*pi[j]))<5e-15
    jumps=coo_matrix((np.r_[forward,reverse],(np.r_[j,i],np.r_[i,j])),shape=(len(e),len(e))).tocsc()
    a=diags(np.asarray(jumps.sum(axis=0)).ravel(),format='csc')-jumps
    ident=eye(len(e),format='csc')
    rows=[]
    for k in KAPPAS:
        p=spsolve(a+k*ident,k*p0)
        assert abs(p.sum()-1)<5e-9 and min(p)>0
        rows.append(float((p-pi)@e))
    return rows


def run(n):
    digest=sha256(Path(__file__).read_bytes()).hexdigest()
    with sqlite3.connect(OUT/'morphology.sqlite3',timeout=45) as db:
        db.execute('create table if not exists samples(seed integer primary key,sha text,data text)')
        for seed in range(n):
            old=db.execute('select sha from samples where seed=?',(seed,)).fetchone()
            if old:
                if old[0]!=digest:raise ValueError('source fingerprint changed')
                continue
            rng=np.random.default_rng(np.random.SeedSequence([602313,seed]))
            z=rng.normal(size=(2,SIDE**2//2))
            energy=(65+50*z[0],20*z[1])
            result=[dict(cell=c,radius=r,interface=eta,delta=case(energy,c,r,eta))
                    for c in CELLS for r,eta in REGIMES]
            db.execute('insert into samples values(?,?,?)',(seed,digest,json.dumps(result,allow_nan=False)))
            db.commit()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--seeds',type=int,default=192)
    run(parser.parse_args().seeds)
