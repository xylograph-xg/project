"""Check the source Orbach rate, pole bound, sharpness, and two-target mass identity."""
import json
from research_paths import RESEARCH
import numpy as np
import sympy as sp


def main():
    here=(RESEARCH / "triplet-ptz-vibronics/midnight-20261202")
    a,b,c,d,z=sp.symbols('a b c d z',positive=True)
    Q=sp.Matrix([[a,0,-a],[0,b,-b],[-c,-d,c+d]])
    P=a*b+a*d+b*c;S=a+b+c+d
    k=(a*d+b*c)/(c+d)
    assert sp.expand((z*sp.eye(3)-Q).det()-z*(z*z-S*z+P))==0
    assert sp.simplify(k*k-S*k+P-(k-a)*(k-b))==0
    x,y,C,D=sp.symbols('x y C D',positive=True)
    source=C*D*(x+y)/(C*x*(y-1)+D*y*(x-1))
    assert sp.simplify(k.subs({a:C/(x-1),b:D/(y-1),c:C*x/(x-1),d:D*y/(y-1)})-source)==0
    rng=np.random.default_rng(20261202)
    records=[]
    for eps in (.001,.1,.5,.99):
        ex=[]
        for ratio in (1e-2,1e-4,1e-6,1e-8):
            # c/d -> 0 and a/c -> 0 make the relative bound tight while retaining all edges.
            c0,d0=ratio,1.;a0,b0=ratio*ratio,eps
            s=a0+b0+c0+d0;p=a0*b0+a0*d0+b0*c0
            pole=2*p/(s+np.sqrt(s*s-4*p));eff=(a0*d0+b0*c0)/(c0+d0)
            ex.append([ratio,eff/pole-1])
        records.append(dict(epsilon=eps,relative_errors=ex))
    worst=0
    for j in range(800):
        n=int(rng.integers(3,16))
        prob=np.exp(rng.uniform(-4,1,n));prob/=prob.sum()
        cmat=np.triu(rng.uniform(0,1,(n,n))*(rng.random((n,n))<.3),1)
        cmat[np.arange(n-1),np.arange(1,n)]+=.2
        cmat+=cmat.T.copy()
        L=np.diag(cmat.sum(axis=1))-cmat
        qr=np.r_[1.,0.,np.linalg.solve(L[2:,2:],-L[2:,0])]
        cap=(L@qr)[0];assert cap>0
        avg=[]
        for src,target in [(0,1),(1,0)]:
            m=np.arange(n)!=target
            t=np.linalg.solve(L[np.ix_(m,m)],prob[m])
            avg.append(t[np.flatnonzero(np.flatnonzero(m)==src)[0]])
        direct=np.array([prob@qr,prob@(1-qr)])/cap
        err=max(abs(np.array(avg)-direct)/direct);worst=max(worst,err)
        assert err<1e-11
    temperature={}
    for tag,delta in [('E',12.),('H',22.)]:
        temperature[tag]={str(T):float(np.exp(-delta/(.69503480049*T))) for T in [1.5,2.,2.7,3.5,4.]}
    result=dict(source_equation='Finkenzeller Eq. 19',verified_symbolically=True,polynomial=str(P-S*z+z*z),
                approach_to_supremum=records,relative_upper_from_measured_gaps=temperature,
                random_capacity_trials=800,max_relative_mean_time_error=worst)
    (here/'orbach-check.json').write_text(json.dumps(result,indent=2)+'\n')


if __name__ == "__main__":
    main()
