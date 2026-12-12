"""Robust fixed-bin energy floors with unknown microscopic energies and source weights."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from itertools import product
import numpy as np
from scipy.optimize import linprog, minimize

from theory_lab.exciton_basin_network import OUT
from theory_lab.exciton_equilibrium_order import eq


def interval_bound(energy, pi, source, eu, rf):
    groups=[];points=[]
    for i,(e,f) in enumerate(zip(energy,source/pi)):
        corner=set(product([e-eu,e+eu],[f*(1-rf),f*(1+rf)]))
        for p in sorted(corner):
            groups.append(i);points.append(p)
    u,f=np.array(points).T;g=np.array(groups)
    d=u*(f-1.);n=len(g);k=len(pi)
    ii,jj=np.triu_indices(n,1)
    w=(u[ii]-u[jj])*(f[ii]-f[jj])
    ii,jj,w=ii[w>0],jj[w>0],w[w>0]
    inc=np.zeros((len(w),n));r=np.arange(len(w))
    inc[r,ii]=1;inc[r,jj]=1
    membership=np.eye(k)[g]
    def concave_constraints(x):
        return d-x[:n]**2-x[n:n+k][g]-x[-1]*(f-1)
    def jac(x):
        return np.column_stack((-2*np.diag(x[:n]),-membership,1-f))
    linear=np.column_stack((inc,np.zeros((len(w),k+1))))
    gradient=np.r_[np.zeros(n),-pi,0.]
    res=minimize(lambda x:gradient@x,np.r_[np.full(n,3.),np.full(k,-15.),0.],
                 jac=lambda x:gradient,bounds=[(0,None)]*n+[(None,None)]*(k+1),
                 constraints=[dict(type='ineq',fun=concave_constraints,jac=jac),
                              dict(type='ineq',fun=lambda x:linear@x-np.sqrt(w),jac=lambda _:linear)],
                 method='SLSQP',options=dict(ftol=5e-13,maxiter=1200))
    l=np.maximum(0,res.x[:n]);l+=max(0.,max(np.sqrt(w)-inc@l))/2+1e-12
    offset=res.x[-1]
    local=d-l*l-offset*(f-1)
    lo=pi@np.array([min(local[g==group]) for group in range(k)])
    frac=l[jj]/(l[ii]+l[jj])
    mixed=np.zeros((n,len(w)))
    mixed[ii,r]=frac;mixed[jj,r]=1-frac
    allocation=np.column_stack((np.eye(n),mixed))
    cost=d@allocation-np.r_[np.zeros(n),frac*(1-frac)*w]
    moments=np.vstack((membership.T,f-1))
    a=moments@allocation;b=np.r_[pi,0.]
    lp=linprog(cost,A_eq=a,b_eq=b,bounds=(0,None),method='highs',
               options=dict(primal_feasibility_tolerance=1e-10,dual_feasibility_tolerance=1e-10))
    assert lp.success
    residual=max(abs(a@lp.x-b))
    assert residual<1e-9 and lp.fun>=lo-1e-9 and lp.fun-lo<5e-6
    return dict(halfwidth_e=eu,relative_f_halfwidth=rf,lower=lo,feasible=lp.fun,
                gap=lp.fun-lo,linear_residual=residual,corner_states=n)


if __name__=='__main__':
    energy=np.array([0.,1.,2.]);pi=eq(energy,1.);q=np.ones(3)/3
    out=[interval_bound(energy,pi,q,eu,rf) for eu in (0.,.001,.01,.05)
         for rf in (0.,.001,.01,.05)]
    (OUT/'uncertain-bins.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
