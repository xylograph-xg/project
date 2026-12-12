"""Independent finite-DOS and exact conditional-equilibrium calculations."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
from datetime import datetime
from hashlib import sha256
import json
import sqlite3
from pathlib import Path
import numpy as np
from scipy.integrate import quad
from scipy.optimize import brentq
from scipy.special import expit,logsumexp
from theory_lab.exciton_basin_network import OUT,KB


def tilt(e,beta):
    a=-beta*e
    w=np.exp(a-a.max())
    z=w.sum()
    w/=z
    return float(a.max()+np.log(z/len(a))),float(w@e),float(w@w)


def normal(beta):
    return -65*beta+1050*beta**2,65-2100*beta


def finite_draw(n,seed,law):
    rng=np.random.default_rng(np.random.SeedSequence([72842,n,seed]))
    if law=="gaussian":
        z=rng.normal(size=(2,n))
    elif law=="uniform":
        z=rng.uniform(-np.sqrt(3),np.sqrt(3),(2,n))
    elif law=="correlated":
        s=rng.normal(size=(2,n))
        z=(s+np.roll(s,1,axis=1)+np.roll(s,-1,axis=1))/np.sqrt(3)
    else:raise ValueError(law)
    ea,eb=65+50*z[0],20*z[1]
    def calc(beta):
        la,ma,ipra=tilt(ea,beta);lb,mb,iprb=tilt(eb,beta)
        return np.array([la-lb,ma-mb,ipra,iprb])
    source=1/(KB*600)
    lo,hi=1/(KB*550),1/(KB*95)
    grid=np.linspace(lo,hi,29)
    vals=np.array([calc(b) for b in grid]); src=calc(source)[0]
    def roots(column,level):
        indices=np.where((vals[:-1,column]-level)*(vals[1:,column]-level)<0)[0]
        return [1/(KB*brentq(lambda x:calc(x)[column]-level,grid[j],grid[j+1],xtol=1e-10)) for j in indices]
    b,delta,ia,ib=calc(1/(KB*270))
    return dict(null_uniform=roots(0,0.),null_600=roots(0,src),mean_cross=roots(1,0.),
                offset_270=(.5-expit(b))*delta,ipr_a_270=ia,ipr_b_270=ib,
                internal_a_270=tilt(ea,1/(KB*270))[1],internal_b_270=tilt(eb,1/(KB*270))[1])


def collect(sizes,laws,seeds,until):
    source=sha256(Path(__file__).read_bytes()).hexdigest()
    with sqlite3.connect(OUT/'finite-dos.sqlite3',timeout=40) as db:
        db.execute("create table if not exists samples(n integer,law text,seed int,sha text,result text,primary key(n,law,seed))")
        for seed in range(seeds):
            for n in sizes:
                for law in laws:
                    if until and datetime.now(until.tzinfo)>=until:return
                    key=n,law,seed
                    old=db.execute("select sha from samples where (n,law,seed)=(?,?,?)",key).fetchone()
                    if old:
                        if old[0]!=source:raise ValueError("changed DOS sampler")
                        continue
                    data=finite_draw(n,seed,law)
                    db.execute("insert into samples values(?,?,?,?,?)",(*key,source,json.dumps(data,allow_nan=False)))
                    db.commit()


if __name__=='__main__':
    c=argparse.ArgumentParser()
    c.add_argument('--sizes',type=int,nargs='+',required=True)
    c.add_argument('--laws',nargs='+',default=['gaussian','uniform','correlated'])
    c.add_argument('--seeds',type=int,required=True)
    c.add_argument('--until',type=datetime.fromisoformat)
    a=c.parse_args(); collect(a.sizes,a.laws,a.seeds,a.until)
