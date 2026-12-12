"""Invert continuous nonlocal dose, preserving every allowed discrete geometry and both colors."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
import itertools
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.optimize import brentq

from .sheet_resolvent import ROOT,AMAX
from .sheet_thickness import BOX,digest
from .same_film_lateral import atomic_json

OPTIONS=(1.,1.033,1.10,1.20)
LENGTHS=(5,10,15)
TARGET='1024-193-48'


class Curve:
    def __init__(self,record,D):
        self.L=record['L'];self.g=record['offset_shift'];self.nominal=record['nominal']
        models=[r['models'][str(D)] for r in record['records']]
        size=max(len(m['lam']) for m in models)
        self.lam=np.zeros((len(models),size));self.w=np.zeros((len(models),2,size))
        for i,m in enumerate(models):
            n=len(m['lam']);self.lam[i,:n]=m['lam'];self.w[i,:,:n]=m['w']
        self.n=len(models)
    @lru_cache(maxsize=128)
    def flux(self,a):
        each=np.einsum('sjm,sm->sj',self.w,a/(1+a*self.lam))
        return each.mean(axis=0),each.std(axis=0,ddof=1)/np.sqrt(self.n)
    def inverse(self,targets,e,stress=0.):
        def root(j,y,side):
            if y<=0:return 0.
            def value(a):
                mean,se=self.flux(a)
                return mean[j]+side*stress*se[j]-y
            if value(AMAX)<0:return float('inf')
            return brentq(value,0.,AMAX,xtol=1e-11)
        low=max(root(j,y-ee,1.) for j,(y,ee) in enumerate(zip(targets,e)))
        high=min([AMAX]+[root(j,y+ee,-1.) for j,(y,ee) in enumerate(zip(targets,e))])
        return (low,high) if low<=high else None


def unite(intervals):
    out=[]
    for a,b in sorted((p for p in intervals if p is not None and p[0]<=p[1])):
        if out and out[-1][1]>=a:out[-1][1]=max(b,out[-1][1])
        else:out.append([a,b])
    return out


def intersection(sets,R):
    pieces=[[0.,AMAX]]
    for ranges in sets:
        pieces=unite((max(a,c/R),min(b,d)) for a,b in pieces for c,d in ranges)
    return pieces


def all_cases(curves,ys,ee,stress,scope):
    regions=[(0,)] if scope=='nominal' else [(-1,), (0,), (1,)] if scope=='shared' else [(-1,0,1)]
    for region in regions:
        subset=[v for v in curves if v.g in region]
        allowed=[]
        for L,y,e in zip(LENGTHS,ys,ee):
            ranges=[v.inverse(y,e,stress) for v in subset if v.nominal==L]
            allowed.append(unite(ranges))
        yield region,subset,allowed


def prediction(candidates,R,stress):
    physical=[]
    for region,subset,allowed in candidates:
        windows=intersection(allowed,R)
        for lo,hi in windows:
            for v in subset:
                if v.nominal!=15:continue
                amin,se0=v.flux(lo);amax,se1=v.flux(min(AMAX,R*hi))
                physical.append([amin-stress*se0,amax+stress*se1])
    if not physical:return None
    table=np.array(physical)
    return [table[:,0].min(axis=0).tolist(),table[:,1].max(axis=0).tolist()]


def min_ratio(candidates):
    res=[]
    for region,_,sets in candidates:
        if not all(sets):continue
        for group in itertools.product(*sets):
            a,b=np.array(group).T
            res.append((max(1.,max(a)/min(b)),list(region)))
    return min(res) if res else (None,None)


def targets(stage):
    if stage=='train':
        rows=json.loads((BOX/f'train-{TARGET}.json').read_bytes())['films']
        arr=[np.array([r['d'] for r in rows[str(L)]])[:,None] for L in LENGTHS[:2]]
    else:
        rows=json.loads((BOX/f'color-evidence-{TARGET}.json').read_bytes())['rows']
        arr=[np.array([r['loss'] for r in rows[str(L)]]) for L in LENGTHS]
    return [a.mean(axis=0) for a in arr],[a.std(axis=0,ddof=1)/np.sqrt(len(a)) for a in arr]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--holes',type=int,required=True)
    p.add_argument('--stage',choices=('nominal','full'),required=True)
    p.add_argument('--n',type=int,required=True)
    args=p.parse_args()
    paths=sorted(ROOT.glob(f'sheet-{args.holes}-*.json'))
    if args.stage=='nominal':paths=[p for p in paths if p.name.endswith('-0-0.json')]
    expected=3 if args.stage=='nominal' else 27
    if len(paths)!=expected:raise ValueError(f"Only {len(paths)} of {expected} geometry cells")
    data=[json.loads(path.read_bytes()) for path in paths]
    if any(len(d['records'])<args.n for d in data):raise ValueError("Incomplete seed block")
    # Historical analysis of an initial block remains reproducible after appending seeds.
    for d in data:d['records']=d['records'][:args.n]
    tag=f'{args.holes}-{args.n}-{args.stage}'
    curves={D:[Curve(d,D) for d in data] for D in (20,40)}
    y,s=targets('train')
    scopes=('nominal',) if args.stage=='nominal' else ('nominal','shared','individual')
    dev=[]
    for D,series in curves.items():
        for e,stress,scope in itertools.product((.001,.0025),(0,2),scopes):
            opts=list(all_cases(series,y,[e+stress*x for x in s],stress,scope))
            dev.append(dict(D=D,e=e,stress=stress,scope=scope,min_R=min_ratio(opts)[0],
                       bands=[dict(R=R,predicted=prediction(opts,R,stress)) for R in OPTIONS]))
    pp=ROOT/f'prediction-{tag}.json'
    training=dict(target_train_hash=digest(BOX/f'train-{TARGET}.json'),predictions=dev)
    if pp.exists():
        if training!=json.loads(pp.read_bytes()):raise ArithmeticError("Conflicting forecast")
    else:atomic_json(pp,training)
    y,s=targets('all')
    final=[]
    for row in dev:
        D,e,stress,scope=[row[k] for k in ('D','e','stress','scope')]
        ee=[e+stress*x for x in s]
        scenarios=[]
        for yj,ej in (([a[:1] for a in y],[a[:1] for a in ee]),(y,ee)):
            c=list(all_cases(curves[D],yj,ej,stress,scope))
            val,where=min_ratio(c)
            scenarios.append(dict(min_R=val,offset_group=where))
        tests=[]
        for b in row['bands']:
            band=b['predicted']
            passed=None if band is None else ((y[2]>=band[0]-ee[2])&(y[2]<=band[1]+ee[2])).tolist()
            tests.append(dict(R=b['R'],heldout_marginal_pass=passed))
        final.append(dict(D=D,e=e,stress=stress,scope=scope,three_primary=scenarios[0],all_six=scenarios[1],
                          holdout=tests))
    atomic_json(ROOT/f'score-{tag}.json',dict(prediction_sha256=digest(pp),target_evidence_hash=digest(BOX/f'color-evidence-{TARGET}.json'),
         rows=final,target=[v.tolist() for v in y],target_se=[v.tolist() for v in s],
         n=args.n,cells=expected))
    print(tag,[(r['D'],r['scope'],r['three_primary'],r['all_six']) for r in final if r['e']==.001 and r['stress']==0])

if __name__=='__main__':
    main()
