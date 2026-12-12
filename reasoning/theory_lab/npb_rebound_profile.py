"""Bounds on data-compatible excursions in strictly raw PH/DF gates."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
import heapq
import itertools
import json
import time

import numpy as np
from scipy.optimize import minimize

from theory_lab.npb_marker_balance import bracket
from theory_lab.npb_monotone_gates import monotone_problem, solve
from theory_lab.npb_photon_balance import OUT, load_series
from theory_lab.npb_raw_gates import Gates
from theory_lab.npb_rebound import ReboundCells
from theory_lab.npb_step_flux import write_receipt


def gate_arrays(gates):
    return [np.c_[gates.start[mask],gates.value[mask]] for mask in (gates.ph,~gates.ph)]


def necessary_box(gates, eps, r):
    p,f=gate_arrays(gates)
    ratio=gates.stop[0]/gates.start[0]-1
    data=monotone_problem(p,f,eps,gate_ratio=ratio,rebound=r)
    if solve(data) is None:
        return None
    bounds=[]
    for i in range(3):
        obj=np.zeros(len(data[-1]));obj[i]=1.
        bounds.append([max(0.,solve(data,obj).fun-1e-9),-solve(data,-obj).fun+1e-9])
    return np.asarray(bounds).T


def witnesses():
    gates=Gates.from_curves(*load_series(85))
    cells=ReboundCells(gates,1)
    p,f=gate_arrays(gates)
    relaxed=bracket(lambda r:solve(monotone_problem(p,f,.10,rebound=r)) is not None,1.,2.)
    results=[]
    start_at=np.array([.00025,.011,.045])
    for r in (1.5,2.,3.,5.,10.):
        root=necessary_box(gates,.20,r) if r<=3 else None
        # Only the physical curves exhibited by local optimization are used here.
        box=root if root is not None else np.array([[0,0,0],[.01,.1,.20]])
        local=minimize(lambda x:cells.minimax(x,r),start_at,bounds=list(zip(*box)),
                       method='Nelder-Mead',options={'maxiter':180,'xatol':3e-6,'fatol':2e-6})
        w=cells.minimax(local.x,r,witness=True)
        results.append(dict(cap=r,**w))
        start_at=local.x
        write_receipt(OUT/'rebound-witnesses.json',dict(relaxed_gate_rebound=relaxed,profiles=results))
    return results


def certify(r, split, eps, budget, tag):
    gates=Gates.from_curves(*load_series(85))
    root=necessary_box(gates,eps,r)
    out=OUT/(tag+'.json')
    if root is None:
        write_receipt(out,dict(cap=r,eps=eps,all_excluded=True,source='staircase'))
        return
    cells=ReboundCells(gates,split)
    start=time.monotonic()
    serial=itertools.count()
    heap=[(cells.minimax(root[0],r,root[1]),next(serial),root)]
    discarded=np.inf
    count=0
    def save():
        lower=min(heap[0][0] if heap else np.inf,discarded)
        write_receipt(out,dict(cap=r,eps=eps,split=split,root=root.tolist(),boxes=count,
                              active_boxes=len(heap),all_excluded=not heap,
                              floor_within_parameter_box=lower,elapsed_seconds=time.monotonic()-start))
    save()
    while heap and count + 2 <= budget:
        lb,_,box=heapq.heappop(heap)
        if lb>eps+1e-6:
            discarded=min(discarded,lb)
            continue
        mid=box.mean(axis=0)
        axis=np.argmax((box[1]-box[0])/np.maximum(1e-12,root[1]-root[0]))
        for side in (0,1):
            child=box.copy();child[side,axis]=mid[axis]
            score=cells.minimax(child[0],r,child[1])
            count+=1
            if score>eps+1e-6:
                discarded=min(discarded,score)
            else:
                heapq.heappush(heap,(score,next(serial),child))
        if count%100==0:
            save()
    save()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--certify',type=float)
    parser.add_argument('--split',type=int,default=1)
    parser.add_argument('--eps',type=float,default=.1)
    parser.add_argument('--boxes',type=int,default=10000)
    parser.add_argument('--tag',default='rebound-certificate')
    args=parser.parse_args()
    if args.certify is None:
        witnesses()
    else:
        certify(args.certify,args.split,args.eps,args.boxes,args.tag)
