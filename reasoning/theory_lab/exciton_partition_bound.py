"""Sharp steady optical ranges from reversible edge conductances and connected partitions."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

from itertools import combinations, product
import json
import numpy as np
from scipy.special import ndtr
from scipy.optimize import minimize_scalar, minimize
from scipy.linalg import expm

from theory_lab.exciton_basin_network import OUT
from theory_lab.exciton_equilibrium_order import eq


def components(n, edges):
    groups=[{i} for i in range(n)]
    for i,j in edges:
        a=next(g for g in groups if i in g)
        b=next(g for g in groups if j in g)
        if a is b:
            return None
        a.update(b); groups.remove(b)
    return tuple(sorted(tuple(sorted(g)) for g in groups))


def population(pi,k,q,edges,c):
    b=np.zeros((len(pi),len(edges)))
    for col,(i,j) in enumerate(edges):
        b[i,col]=1.;b[j,col]=-1.
    return pi*np.linalg.solve(np.diag(pi*k)+(b*c)@b.T,q)


def partition_population(parts,pi,k,q):
    out=np.zeros_like(pi)
    v=pi*k
    for g in parts:
        idx=list(g)
        out[idx]=pi[idx]*q[idx].sum()/v[idx].sum()
    return out


def forest(pi,k,q,edges,c):
    n=len(pi); v=pi*k; weights=[]; values=[]; unique={}
    for mask in product([False,True],repeat=len(edges)):
        m=np.array(mask)
        parts=components(n,[edges[j] for j in np.flatnonzero(m)])
        if parts is None:continue
        w=np.prod(c[m])*np.prod([v[list(g)].sum() for g in parts])
        p=partition_population(parts,pi,k,q)
        unique[parts]=p
        weights.append(w);values.append(p)
    return np.average(values,weights=weights,axis=0),unique


def finite_checks():
    rng=np.random.default_rng(663087); maxerr=0.; minslack=1.; maxattain=0.
    for case in range(100):
        n=5
        all_edges=list(combinations(range(n),2))
        edges=[(i,i+1) for i in range(n-1)]
        extra=[e for e in all_edges if e not in edges]
        edges+= [extra[i] for i in rng.choice(len(extra),size=2,replace=False)]
        pi=rng.dirichlet(np.ones(n)*2); q=rng.dirichlet(np.ones(n)*1.5)
        k=np.exp(rng.uniform(-2,1,n)); r=k*rng.uniform(.05,1,n)
        y=rng.normal(0,2,n)
        def optical(p):
            return float((r*y)@p/(r@p))
        lower=np.exp(rng.uniform(-6,-2,len(edges)));upper=np.exp(rng.uniform(0,3,len(edges)))
        c=np.exp(rng.uniform(np.log(lower),np.log(upper)))
        p=population(pi,k,q,edges,c)
        fp,parts=forest(pi,k,q,edges,c)
        maxerr=max(maxerr,abs(p-fp).max())
        vertices=[optical(population(pi,k,q,edges,np.where(mask,upper,lower)))
                  for mask in product([0,1],repeat=len(edges))]
        val=optical(p)
        minslack=min(minslack,val-min(vertices),max(vertices)-val)
        best=min(parts,key=lambda g:optical(parts[g]))
        on=[any(i in b and j in b for b in best) for i,j in edges]
        limiting=optical(population(pi,k,q,edges,np.where(on,1e5,1e-8)))
        maxattain=max(maxattain,abs(limiting-optical(parts[best])))
    assert maxerr<2e-11 and minslack>-1e-12 and maxattain<1e-3
    return dict(graphs=100,max_forest_error=maxerr,min_box_margin=minslack,max_limiting_gap=maxattain)


def pulse_only():
    e=np.array([0.,1.,2.]); pi=eq(e,1.);q=np.ones(3)/3
    root=np.sqrt(pi);u=root*(e-pi@e); v=(q-pi)/root
    slow=u/np.linalg.norm(u)-v/np.linalg.norm(v);slow/=np.linalg.norm(slow)
    base=np.eye(3)-np.outer(root,root)
    limits=[root[i]*root[j]/(-slow[i]*slow[j]) for i,j in combinations(range(3),2) if slow[i]*slow[j]<0]
    beta=.99*min(1.,min(limits))
    a=base-beta*np.outer(slow,slow)
    col=-root[:,None]*a/root[None,:]
    assert np.min(col[~np.eye(3,dtype=bool)])>0
    amplitude=(u@slow)*(slow@v)
    fast=u@v-amplitude
    # Evaluate the slow and fast modes separately to avoid cancellation at long delay.
    t=np.log(fast/(-(1-beta)*amplitude))/beta
    pulse=amplitude*np.exp(-(1-beta)*t)+fast*np.exp(-t)
    direct=float(e@(expm(col*t)@q-pi))
    assert abs(direct-pulse)<1e-13
    edges=list(combinations(range(3),2))
    _,parts=forest(pi,np.ones(3),q,edges,np.ones(3))
    values=[float(e@(p-pi)) for p in parts.values()]
    assert min(values)>-1e-14 and pulse<0.
    return dict(energy=e.tolist(),pi=pi.tolist(),rates_column=col.tolist(),slow_rate=1-beta,
                optimal_age=t,delta=pulse,all_partition_deltas=values)


def absorbed_selection():
    # Same E, same total loss. Energy-dependent radiative probability biases photon averaging.
    e=np.array([0.,1.,4.]);pi=eq(e,.1);r=np.array([.6,.4,.01])
    out=[]
    for x in (.03,.01,.003,.001):
        q=eq(e,.1-x); p=partition_population(((0,2),(1,)),pi,np.ones(3),q)
        delta=float((p-pi)@e)
        photon=float((r*e)@p/(r@p)-(r*e)@pi/(r@pi))
        assert delta>0>photon
        out.append([x,delta,photon])
    return out


def gaussian_intervals():
    phi=lambda x:np.exp(-x*x/2)/np.sqrt(2*np.pi)
    def quantized(x,edges):
        # In fixed bath units, y is N(0,1), source y is N(x,1).
        w=np.diff(ndtr(edges-x/4)-ndtr(-edges-x/4))
        q=np.diff(ndtr(edges-3*x/4)-ndtr(-edges-3*x/4))
        energy=np.diff(phi(edges-x/4)-phi(edges+x/4))
        return float(((q-w)/w)@energy)
    def two(args,x):
        left,right=args
        p=ndtr(right)-ndtr(left)
        if left>=right or p<1e-12 or p>1-1e-12:return 0.
        d=ndtr(right-x)-ndtr(left-x)-p
        return float((phi(left)-phi(right))*d/(p*(1-p)))
    def between(a):
        w=2*ndtr(a)-1
        return (2*a*phi(a))**2/(w*(1-w))
    opt=minimize_scalar(lambda a:-between(a),bounds=(.1,3.5),method='bounded')
    records=[]
    for x in (.02,.1,.3,.7,1.2):
        low=-.5*(np.sqrt(np.expm1(x*x))-x)
        solution=minimize(lambda v:two(v,x),[-opt.x+x/4,opt.x+x/4],method='Nelder-Mead',
                          options=dict(xatol=1e-9,fatol=1e-17))
        ring=np.r_[np.linspace(0,6,31),np.inf]
        shell_value=quantized(x,ring)
        assert low-1e-12<=shell_value<0 and low-1e-12<=solution.fun<0
        records.append(dict(x=x,lower=low,binary=float(solution.fun),interval=solution.x.tolist(),
                            thirty_one_shells=shell_value,shell_fraction=shell_value/low))
    return dict(binary_half_width=opt.x,limiting_binary_fraction=between(opt.x)/2,values=records)


if __name__=='__main__':
    data=dict(forest=finite_checks(),pulse_only=pulse_only(),photon_bias=absorbed_selection(),
              gaussian=gaussian_intervals())
    (OUT/'partition.json').write_text(json.dumps(data,indent=2,allow_nan=False)+'\n')
