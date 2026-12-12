"""Evaluate a measured three-gate experiment. Gate masses are uniform within each bin."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import linprog
from scipy.stats import beta


def order_factor(edges,kernels):
    """Sharp factor in E_right[P] <= factor E_left[P] for every decreasing P>=0."""
    area=np.zeros(2)
    best=1.
    witness=edges[-1]
    for j,h in enumerate(np.diff(edges)):
        linear=h*kernels[j]
        quad=h*(kernels[j+1]-kernels[j])/2
        l,r=np.stack([area,linear,quad],axis=1)
        derivative=[r[1]*l[0]-r[0]*l[1],2*(r[2]*l[0]-r[0]*l[2]),r[2]*l[1]-r[1]*l[2]]
        roots=np.polynomial.polynomial.polyroots(derivative)
        points=[1.,*[v.real for v in roots if abs(v.imag)<1e-12 and 0<v.real<1]]
        ln,rn=np.flatnonzero(l),np.flatnonzero(r)
        if len(rn):
            if not len(ln) or rn[0]<ln[0]:
                return np.inf,edges[j]
            if rn[0]==ln[0] and r[rn[0]]/l[ln[0]]>best:
                best=r[rn[0]]/l[ln[0]]
                witness=edges[j]
        for v in points:
            den=np.polynomial.polynomial.polyval(v,l)
            if den>0:
                value=np.polynomial.polynomial.polyval(v,r)/den
                if value>best:
                    best=value
                    witness=edges[j]+v*h
        area+=linear+quad
    if not np.allclose(area,1.,atol=2e-10,rtol=0):
        raise ValueError('The two temporal weights must each integrate to one')
    return best,witness


def calibrate(edges,mass):
    if edges.ndim!=1 or len(edges)<4 or not np.all(np.isfinite(edges)) or min(np.diff(edges))<=0:
        raise ValueError('Expected strictly increasing finite gate response bin edges')
    if mass.shape!=(3,len(edges)-1) or not np.all(np.isfinite(mass)) or np.min(mass)<0:
        raise ValueError('Expected three nonnegative gate histograms over common bins')
    sums=mass.sum(axis=1)
    if min(sums)<=0:
        raise ValueError('Each gate requires a positive calibration integral')
    mass=mass/sums[:,None]
    centers=mass@((edges[:-1]+edges[1:])/2)
    gaps=np.diff(centers)
    if min(gaps)<=0:
        raise ValueError('Calibrated gate centroids must increase')
    cdf=np.c_[np.zeros(3),np.cumsum(mass,axis=1)]
    cdf[:,-1]=1.
    kernels=-np.diff(cdf,axis=0).T/gaps
    if np.min(kernels)<-1e-12:
        raise ValueError('Signed gate differences require a different photon statistic')
    kernels=np.maximum(kernels,0.)
    zeta,where=order_factor(edges,kernels)
    return centers,kernels,zeta,where


def mark_photons(times,edges,kernels,seed,required):
    if required<=0:
        raise ValueError('A positive fixed accepted count is required')
    if times.ndim!=1 or not np.all(np.isfinite(times)):
        raise ValueError('Photon times must be one finite time in ms per row')
    keep=kernels/kernels.sum(axis=1).max()
    l,r=[np.interp(times,edges,p,left=0.,right=0.) for p in keep.T]
    uniform=np.random.default_rng(seed).random(len(times))
    passed=np.flatnonzero(uniform<l+r)
    if len(passed)<required:
        raise ValueError(f'Only {len(passed)} of {required} predeclared accepted photons available')
    chosen=passed[:required]
    left=int(np.sum(uniform[chosen]<l[chosen]))
    return left,required-left


def intervals(values):
    x=np.asarray(values,dtype=float)
    if x.shape!=(3,2) or np.min(x)<0 or not np.all(np.isfinite(x)) or np.any(x[:,1]<x[:,0]):
        raise ValueError('Supply three finite ordered nonnegative signal intervals')
    return x


def compatible(centers,q,f,cap,drift,k):
    identity=np.eye(3)
    ratio=np.diff(centers)[1]/np.diff(centers)[0]
    bounds=[(0,high) for high in q[:,1]]
    bounds[1]=((1-cap)*q[1,0],q[1,1])
    matrix=[[-1,1,0,0],[0,-1,1,0]]
    rhs=[0.,0.]
    if np.isfinite(k):
        matrix.append([-k*ratio,1+k*ratio,-1,0])
        rhs.append(0.)
    if f is not None:
        matrix.extend(np.c_[identity,f[:,0]/drift])
        matrix.extend(np.c_[-identity,-f[:,1]*drift])
        rhs.extend(q[:,1])
        rhs.extend(-q[:,0])
        # w_m<=cap on the true Q imposes ell_m F_m <= cap/(1-cap)*P_m.
        if cap<1:
            matrix.append([0.,-cap,0.,(1-cap)*f[1,0]/drift])
            rhs.append(0.)
    sol=linprog(np.zeros(4),A_ub=matrix,b_ub=rhs,bounds=bounds+[(0,None)],method='highs')
    if sol.status not in (0,2):
        raise RuntimeError(sol.message)
    return sol.success


def evaluate(doc,base):
    edges=np.asarray(doc['edges_ms'],float)
    centers,kernels,zeta,where=calibrate(edges,np.asarray(doc['gate_mass'],float))
    q=intervals(doc['PH_total_intervals'])
    f=intervals(doc['DF_same_gate_intervals']) if 'DF_same_gate_intervals' in doc else None
    cap=float(doc.get('middle_leak_upper',1.))
    drift=float(doc.get('leak_coefficient_drift_factor',1.))
    alpha=float(doc['weighted_DF']['alpha'])
    if not (0<=cap<=1 and drift>=1 and 0<alpha<1):
        raise ValueError('Check the contamination cap, response drift or one-sided risk')
    counts=doc['weighted_DF']
    if 'time_file' in counts:
        if 'counts_left_right' in counts:
            raise ValueError('Supply classified counts or ordered photon times')
        times=np.loadtxt(base/counts['time_file'],ndmin=1)
        left,right=mark_photons(times,edges,kernels,counts['seed'],counts['fixed_accepted'])
    else:
        left,right=counts['counts_left_right']
    if any(type(v) is not int or v<0 for v in (left,right)) or left+right==0:
        raise ValueError('Expected nonnegative integer photon counts with a positive total')
    p_upper=1. if left==0 else beta.ppf(1-alpha,right+1,left)
    efficiency=float(counts.get('early_over_late_efficiency_upper',1.))
    if not np.isfinite(efficiency) or efficiency<=0:
        raise ValueError('Expected a positive finite relative efficiency factor')
    b=np.inf if p_upper==1 else efficiency*p_upper/(1-p_upper)
    def passes(k):
        return compatible(centers,q,f,cap,drift,k)
    monotone=passes(np.inf)
    # Pure PH is the whole channel in the zero-leak class; imposes all three lower bounds.
    pure_monotone=np.all(np.maximum.accumulate(q[:,0][::-1])[::-1]<=q[:,1])
    tests=[]
    for goal in doc.get('test_conversion_spans',[1.,1.5]):
        if not np.isfinite(goal) or goal<1:
            raise ValueError('The tested max/min conversion ratio must be at least one')
        k=max(zeta,goal*b)
        tests.append(dict(max_over_min=goal,passes_necessary_test=bool(passes(k))))
    return dict(case=doc.get('case'),centroids_ms=centers.tolist(),kernel_vertices_per_ms=kernels.tolist(),
                order_factor=zeta if np.isfinite(zeta) else None,order_factor_unbounded=not np.isfinite(zeta),
                order_factor_extremizing_cut_ms=where,classification_time_scale_ms=1/kernels.sum(axis=1).max(),
                counts_left_right=[left,right],one_sided_alpha=alpha,
                B_upper=b if np.isfinite(b) else None,B_unbounded=not np.isfinite(b),
                depletion_with_allowed_leak_possible=bool(monotone),pure_PH_order_possible=bool(pure_monotone),
                tests=tests)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input',type=Path)
    args=parser.parse_args()
    print(json.dumps(evaluate(json.loads(args.input.read_text()),args.input.parent),
                     ensure_ascii=False,indent=2,allow_nan=False))
