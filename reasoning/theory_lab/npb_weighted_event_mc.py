"""Check the three-gate contrast by independently tallying individual KMC losses."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
from concurrent.futures import ThreadPoolExecutor
import fcntl
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import zlib

import numpy as np

from theory_lab.npb_dose_gate_mc import instrument, replace_once
from theory_lab.npb_early_contrast import strongest
from theory_lab.npb_encounters import BLOCK, DENSITY, GATES, RULE
from theory_lab.npb_photon_balance import OUT, load_series
from theory_lab.npb_step_flux import write_receipt

FIRST_SEED=8192
GROUP=32
SHELLS=(0.,.08)


def source_at(times):
    source,original=instrument(times)
    source=replace_once(source,'double weighted_loss_time=0;',
                        'double weighted_loss_time=0, encounter_time_sum=0;')
    source=replace_once(source,'int previously_lost=c.single+m*c.encounters;',
                        'int prior_encounters=c.encounters; int previously_lost=c.single+m*c.encounters;')
    source=replace_once(source,'c.react(ev.id,p.site,dest);',
                        'c.react(ev.id,p.site,dest); c.encounter_time_sum+=ev.time*(c.encounters-prior_encounters);')
    source=replace_once(source,'constexpr int columns=7+bins;','constexpr int columns=8+bins;')
    source=replace_once(source,'row[6+bins]+=gates[g]*alive+c.weighted_loss_time;',
                        'row[7+bins]+=c.encounter_time_sum; row[6+bins]+=gates[g]*alive+c.weighted_loss_time;')
    source=replace_once(source,'{0,1,2,3,6+bins}','{0,1,2,3,6+bins,7+bins}')
    return source,original


def sample(exe,times,key):
    shell,first,n=key
    result=subprocess.run([str(exe),'32','85',str(shell),'243',str(first),str(n)],
                          check=True,capture_output=True)
    data=np.fromstring(result.stdout.decode(),sep=' ').reshape(len(times),4,3,6)
    born,alive,one,coll,_,_=np.moveaxis(data,-1,0)
    assert np.array_equal(born,alive+one+coll*np.array([1,1,2]))
    return key,data


def collect(times,groups,workers):
    source,original=source_at(times)
    sha=hashlib.sha256(source.encode()).hexdigest()
    keys=[(s,0,BLOCK) for s in SHELLS]+[(s,FIRST_SEED+i*GROUP,GROUP)
                                               for i in range(groups) for s in SHELLS]
    path=OUT/'weighted-event-blocks.sqlite3'
    with (OUT/'.weighted-event-model.lock').open('a+b') as lock,tempfile.TemporaryDirectory(dir=OUT) as work:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        cpp=Path(work)/'events.cpp'
        cpp.write_text(source)
        exe=Path(work)/'events'
        subprocess.run(['clang++','-std=c++17','-O3',str(cpp),'-o',str(exe)],check=True)
        with sqlite3.connect(path) as db:
            db.execute('create table if not exists blocks(shell real,first integer,n integer,sha text,data blob,primary key(shell,first,n))')
            data={}
            for s,first,n,stamp,blob in db.execute('select shell,first,n,sha,data from blocks'):
                if stamp!=sha:
                    raise ValueError('An existing sample used another model fingerprint')
                data[(s,first,n)]=np.load(io.BytesIO(zlib.decompress(blob)),allow_pickle=False)
            with ThreadPoolExecutor(max_workers=workers) as pool:
                for key,arr in pool.map(lambda k:sample(exe,times,k),[k for k in keys if k not in data]):
                    buf=io.BytesIO()
                    np.save(buf,arr,allow_pickle=False)
                    db.execute('insert into blocks values(?,?,?,?,?)',(*key,sha,zlib.compress(buf.getvalue())))
                    db.commit()
                    data[key]=arr
            assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
    shared=np.intersect1d(times,GATES)
    with sqlite3.connect((OUT/'encounters.sqlite3').resolve().as_uri()+'?mode=ro',uri=True) as old:
        for shell in SHELLS:
            prior,blob=old.execute('select sha,data from runs where (L,T,w,tau,b)=(32,85,?,243,0)',(shell,)).fetchone()
            assert prior==original
            ref=np.load(io.BytesIO(zlib.decompress(blob)),allow_pickle=False)
            assert np.array_equal(ref[GATES.searchsorted(shared),:,:,:4],
                                  data[(shell,0,BLOCK)][times.searchsorted(shared),:,:,:4])
    return {k:data[k] for k in keys if k[1]>=FIRST_SEED},sha,original,shared


def event_integral(t,counts,first_moment,weights):
    dn=np.diff(counts,axis=1)
    dt=np.diff(first_moment,axis=1)
    slope=np.diff(weights)/np.diff(t)
    constant=weights[:-1]-slope*t[:-1]
    return dn@constant+dt@slope


def summarize(arr,t,labels,centered,rule,weights):
    low,high=(.95,1.05) if centered else (1.,1.1)
    opens,closes=low*labels,high*labels
    idx,idy=t.searchsorted(opens),t.searchsorted(closes)
    assert np.array_equal(t[idx],opens) and np.array_equal(t[idy],closes)
    born,alive,one,coll,exposure,t_coll=np.moveaxis(arr[:,:,rule,:],-1,0)
    m=2 if rule==2 else 1
    t_one=exposure-t*alive-m*t_coll
    ph=(exposure[:,idy]-exposure[:,idx])/(closes-opens)
    cdf=np.clip((t[:,None]-opens)/(closes-opens),0.,1.)
    kernels=-np.diff(cdf,axis=1)/np.diff(labels)
    scan=[np.column_stack([event_integral(t,c,moment,wt) for wt in kernels.T])
          for c,moment in [(one,t_one),(coll,t_coll)]]
    single,encounter=scan
    slopes=-np.diff(ph,axis=1)/np.diff(labels)
    relative_closure=np.max(abs(slopes-single-m*encounter)/np.maximum(1.,abs(slopes)))
    assert relative_closure < 1e-7
    samples=[weights@q for q in (ph,slopes,single,encounter)]
    p,h,s,j=samples
    def ratio(a,b):
        assert min(b)>0
        v=a/b
        return dict(value=v[0],paired_bootstrap_95=np.quantile(v[1:],[.025,.975]).tolist())
    return dict(B=ratio(j[:,1],j[:,0]),loss_slope_ratio=ratio(h[:,1],h[:,0]),
                pure_PH_last_over_first=ratio(p[:,-1],p[:,0]),
                late_collision_share=ratio(m*j[:,1],h[:,1]),
                maximum_per_block_balance_error=relative_closure,
                per_morphology_weighted_events=(j[0]/(len(arr)*GROUP)).tolist())


def run(groups,workers):
    ph,_=load_series(85)
    v,_=strongest(ph[(ph[:,0]>=1)&(ph[:,0]<=2)])
    labels=v[:,0]
    times=np.unique(np.r_[.5,1.,2.,.95*labels,labels,1.05*labels,1.10*labels])
    data,sha,original,shared=collect(times,groups,workers)
    rng=np.random.default_rng(930517)
    weights=np.vstack([np.ones(groups),rng.multinomial(groups,np.ones(groups)/groups,size=2000)])
    rows=[]
    for shell in SHELLS:
        all_data=np.stack([v for (s,first,n),v in sorted(data.items()) if s==shell])
        assert len(all_data)==groups
        for j,density in enumerate(DENSITY):
            for rule in (1,2):
                for centered in (False,True):
                    rows.append(dict(second_shell=shell,initial_fraction=density,rule=RULE[rule],
                                centered=centered,**summarize(all_data[:,:,j],times,labels,centered,rule,weights)))
    write_receipt(OUT/'weighted-event-model.json',dict(input_source_sha256=original,
                  instrumented_sha256=sha,length=32,temperature_K=85,lifetime_ms=243,
                  group_size=GROUP,groups_per_condition=groups,paired_first_seed=FIRST_SEED,
                  morphologies_per_condition=groups*GROUP,control_shared_times_ms=shared.tolist(),
                  nominal_ms=labels.tolist(),physical_edges_ms=times.tolist(),results=rows))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--groups',type=int,default=512)
    parser.add_argument('--workers',type=int,default=2)
    args=parser.parse_args()
    run(args.groups,args.workers)
