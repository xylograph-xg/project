"""Observe exact early PH particle-time and encounter counts on the pinned NPB simulator."""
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

from theory_lab.npb_encounters import BLOCK, DENSITY, GATES, RULE, SOURCE
from theory_lab.npb_photon_balance import OUT, load_series
from theory_lab.npb_step_flux import write_receipt


def observation_times():
    ph,_=load_series(85)
    t=ph[ph[:,0]>=1,0][0]
    windows={'first_opening':(t,1.1*t),'first_center':(.95*t,1.05*t),
             'old_1_to_2':(1.,2.),'later_2_to_2p2':(2.,2.2),'power_6_to_11':(6.,11.)}
    return np.unique([.5,5.,10.,*[time for pair in windows.values() for time in pair]]),windows


def replace_once(source, old, new):
    if source.count(old)!=1:
        raise ValueError("Unexpected simulator version at observation adapter")
    return source.replace(old,new)


def instrument(times):
    source=SOURCE.read_text()
    original_sha=hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    source=replace_once(source,'std::array<double,12> gates{.5,1,2,5,10,20,30,50,75,105,250,400}',
                        'std::array<double,'+str(len(times))+'> gates{'+','.join(format(t,'.17g') for t in times)+'}')
    source=replace_once(source,'int n, encounters=0, single=0;',
                        'int n, encounters=0, single=0; double weighted_loss_time=0;')
    source=replace_once(source,'constexpr int columns=6+bins;', 'constexpr int columns=7+bins;')
    source=replace_once(source,'for(auto& c:cases)c.react(ev.id,p.site,dest);','''for(auto& c:cases) {
                    int m=(c.rule==remove_both ? 2 : 1);
                    int previously_lost=c.single+m*c.encounters;
                    c.react(ev.id,p.site,dest);
                    c.weighted_loss_time+=ev.time*(c.single+m*c.encounters-previously_lost);
                }''')
    source=replace_once(source,'row[0]+=c.n;','row[6+bins]+=gates[g]*alive+c.weighted_loss_time; row[0]+=c.n;')
    source=replace_once(source,"for(auto v:row)std::cout<<v<<' ';",
                        "for(int col : {0,1,2,3,6+bins})std::cout<<row[col]<<' ';")
    return source,original_sha


def one_block(exe, block, times):
    proc=subprocess.run([str(exe),'32','85','0','243',str(block*BLOCK),str(BLOCK)],
                        check=True,capture_output=True)
    data=np.fromstring(proc.stdout.decode(),sep=' ').reshape(len(times),4,3,5)
    born,alive,one,two,exposure=np.moveaxis(data,-1,0)
    assert np.array_equal(born,alive+one+two*np.array([1,1,2]))
    widths=np.diff(times)[:,None,None]
    integ=np.diff(exposure,axis=0)
    assert np.all(integ >= widths*alive[1:]-1e-6) and np.all(integ <= widths*alive[:-1]+1e-6)
    return block,data


def calculate(data, times, windows, sha, original_sha, controls):
    # Production starts beyond every morphology in the original 32 x four development blocks.
    production=np.stack([d for i,d in sorted(data.items()) if i>=32])
    n=len(production)
    rng=np.random.default_rng(615081)
    weights=np.vstack([np.ones(n),rng.multinomial(n,np.ones(n)/n,size=2000)])
    result=[]
    for name,(start,stop) in windows.items():
        lo,hi=times.searchsorted([start,stop])
        diff=production[:,hi]-production[:,lo]
        for rule in (1,2):
            flux=weights@diff[:,:,rule,3]
            exposure=weights@diff[:,:,rule,4]
            rate=flux/exposure
            for j in (0,1,2):
                keep=rate[:,j]>0
                if not keep[0]:
                    continue
                ratio=rate[keep,3]/rate[keep,j]
                result.append(dict(window=name,start_ms=start,stop_ms=stop,rule=RULE[rule],
                                   initial_fraction=DENSITY[j],reference_fraction=DENSITY[3],
                                   target_events=flux[0,j],reference_events=flux[0,3],
                                   target_particle_ms=exposure[0,j],reference_particle_ms=exposure[0,3],
                                   intrinsic_amplification=ratio[0],
                                   bootstrap_95=np.quantile(ratio[1:],[.025,.975]).tolist(),
                                   valid_bootstrap=int(sum(keep[1:]))))
    return dict(original_source_sha256=original_sha,instrumented_source_sha256=sha,
                independent_production_morphologies=n*BLOCK,first_new_seed=128,
                control_matched=controls,temperature_K=85,length=32,second_shell=0,lifetime_ms=243,
                gate_edges_ms=times.tolist(),paired_results=result)


def run(blocks, workers):
    times,windows=observation_times()
    source,original_sha=instrument(times)
    sha=hashlib.sha256(source.encode()).hexdigest()
    dbfile=OUT/'dose-gate-blocks.sqlite3'
    with (OUT/'.dose-gate-model.lock').open('a+b') as lock, tempfile.TemporaryDirectory(dir=OUT) as tmp:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        path=Path(tmp)/'dose.cpp'
        path.write_text(source)
        exe=Path(tmp)/'dose'
        subprocess.run(['clang++','-std=c++17','-O3',str(path),'-o',str(exe)],check=True)
        with sqlite3.connect(dbfile) as db:
            db.execute('create table if not exists samples(block integer primary key, sha text, data blob)')
            records=list(db.execute('select block,sha,data from samples order by block'))
            if any(tag!=sha for _,tag,_ in records):
                raise ValueError("Saved block fingerprint differs")
            data={i:np.load(io.BytesIO(zlib.decompress(blob)),allow_pickle=False) for i,_,blob in records}
            need=[i for i in [0,*range(32,32+blocks)] if i not in data]
            with ThreadPoolExecutor(max_workers=workers) as pool:
                for block,arr in pool.map(lambda i:one_block(exe,i,times),need):
                    buffer=io.BytesIO()
                    np.save(buffer,arr,allow_pickle=False)
                    db.execute('insert into samples values (?,?,?)',(block,sha,zlib.compress(buffer.getvalue())))
                    db.commit()
                    data[block]=arr
            with sqlite3.connect((OUT/'encounters.sqlite3').resolve().as_uri()+'?mode=ro',uri=True) as old:
                tag,blob=old.execute('select sha,data from runs where (L,T,w,tau,b)=(32,85,0,243,0)').fetchone()
            assert tag==original_sha
            old_data=np.load(io.BytesIO(zlib.decompress(blob)),allow_pickle=False)
            shared=np.intersect1d(times,GATES)
            assert np.array_equal(data[0][times.searchsorted(shared),:,:,:4],
                                  old_data[GATES.searchsorted(shared),:,:,:4])
            selected={k:v for k,v in data.items() if k==0 or 32<=k<32+blocks}
            result=calculate(selected,times,windows,sha,original_sha,
                             dict(morphologies=BLOCK,matching_times_ms=shared.tolist(),
                                  cumulative_fields=['initial','alive','single','encounter']))
            assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
    write_receipt(OUT/'dose-gate-model.json',result)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--blocks',type=int,default=1024)
    parser.add_argument('--workers',type=int,default=3)
    args=parser.parse_args()
    run(args.blocks,args.workers)
