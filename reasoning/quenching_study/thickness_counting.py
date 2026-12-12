"""Simultaneous exact conditional count intervals and a third-film decision."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from fractions import Fraction
from functools import lru_cache

import numpy as np
from scipy.special import betaincinv

from .counting_distance import binomial,from_p
from .same_film import RUN
from .thickness_certificate import coeff,cover,real,end
from .thickness_field import Response

ORDER=(10,5,15)
BUDGET=(50000,200000,1000000,5000000,20000000,100000000)
REPS=8000
ALPHA=.05/3


def simultaneous(n,x):
    # Deduplication speeds up evaluation at repeated counts without changing
    # any statistical rule. Binomial endpoint exceptions are exact.
    uniq,inv=np.unique(x,return_inverse=True)
    lo=np.zeros(len(uniq));hi=np.ones(len(uniq))
    use=uniq>0
    lo[use]=betaincinv(uniq[use],n-uniq[use]+1,ALPHA/2)
    use=uniq<n
    hi[use]=betaincinv(uniq[use]+1,n-uniq[use],1-ALPHA/2)
    return from_p(hi[inv]).reshape(x.shape),from_p(lo[inv]).reshape(x.shape)


def down(x):return np.nextafter(float(x.a),-np.inf)
def up(x):return np.nextafter(float(x.b),np.inf)


@lru_cache(maxsize=6)
def optics(D,L):
    a,b=real(Fraction(L)-Fraction(1,10)),real(Fraction(L)+Fraction(1,10))
    al,h,da,dh=coeff(cover(a,b),D)
    # Sufficient empirical d interval over which the inverse-speed extrema
    # for all possible y occur at the two physical thickness endpoints.
    # Else fall back to a wider outer box, preserving test size.
    safe=down(da.b/dh.a) if da.b<0 and dh.a<0 else 0.
    aa,hh=end(D,L,1)
    bb,jj=end(D,L,-1)
    return safe,[down(aa),up(hh),up(bb),down(jj)],[down(al),up(h),up(al),down(h)]


def compatible(D,R,lo,hi):
    lower=[];upper=[]
    for j,L in enumerate(ORDER):
        safe,close,wide=optics(D,L)
        certified=(hi[:,j]<safe)
        amin,hmax,amax,hmin=np.where(certified[:,None],close,wide).T
        # For a nonpositive lower loss there is no upper bound on 1/S.
        vmin=amin/np.maximum(hi[:,j],1e-60)-hmax
        vmax=np.where(lo[:,j]<=0,np.inf,amax/np.maximum(lo[:,j],1e-60)-hmin)
        lower.append(np.maximum(0.,vmin))
        upper.append(vmax)
    low,high=np.array(lower),np.array(upper)
    def intersection(count):
        return ((np.max(low[:count],axis=0)<=R*np.min(high[:count],axis=0)+2e-12)
                &(np.min(hi[:,:count],axis=1)>0))
    return intersection(2),intersection(3)


def one(R,true,y,N,seed):
    rng=np.random.default_rng(seed)
    x=rng.binomial(N,binomial(np.array(y)),size=(REPS,3))
    lo,hi=simultaneous(N,x)
    acc={D:compatible(D,R,lo-.001,hi+.001) for D in (20,40)}
    rival=60-true
    dev=acc[rival][0]
    keep=acc[true][1];other=acc[rival][1]
    counts=dict(correct_only=int(sum(keep&~other)),wrong_only=int(sum(~keep&other)),
                both=int(sum(keep&other)),neither=int(sum(~keep&~other)),
                rival_survived_development_then_rejected=int(sum(dev&~other)))
    assert sum(counts[k] for k in ('correct_only','wrong_only','both','neither'))==REPS
    return dict(N=N,seed=seed,reps=REPS,**counts)


def center(D):
    model=Response(ORDER)
    a,h=model.coefficients(D)
    anchor=Response(10.).loss(20.,.2)[0]
    u=a[0]/anchor-h[0]
    return (a/(u+h)).tolist()


def main():
    hard=json.loads((RUN/'counting-distance.json').read_text())
    rows=[]
    for i,row in enumerate(hard['rows']):
        R=row['R']
        for label,ys in [('center',[center(20.),center(40.)]),('difficult',row['hard']['signals'])]:
            for j,D in enumerate((20,40)):
                results=[one(R,D,ys[j],N,80261201+1000*i+100*j+10*(label=='difficult')+n)
                         for n,N in enumerate(BUDGET)]
                rows.append(dict(R=R,design=label,true=D,expected=ys[j],counts=results))
    (RUN/'thickness-counts.json').write_text(json.dumps(dict(per_pair_alpha=ALPHA,reps=REPS,
       measurement_order=ORDER,systematic_halfwidth=.001,cases=rows),separators=(',',':'))+'\n')
    print([(r['R'],r['design'],r['true'],r['counts'][3]['correct_only']/REPS) for r in rows])

if __name__=='__main__':
    main()
