"""Positive spectrum enclosure for an S-E-L chain with S preparation and readout.

Time in microseconds. Handles the post-IRF, equal-width box regime only.
"""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import itertools
import numpy as np
from theory_lab.window_deletion.rate_intervals import EDGES,PERIOD
from theory_lab.window_deletion.window_bounds import weights


def eigenpair(e,l,u,v):
    a,d=e+u,l+v
    dist=np.hypot(a-d,2*np.sqrt(u*v))
    # Stable lower root from determinant / upper root.
    upper=(a+d+dist)/2
    return (e*l+u*l+v*e)/upper,upper


def pole_bounds(rate_lo,rate_hi,h,isc):
    r,u,v,e,l=rate_lo
    R,U,V,E,L=rate_hi
    upper_all=R+U+E+V+L  # interlacing with the two-triplet principal block
    assert np.all(upper_all<h-isc)
    all_bounds=[]
    for branch in (0,1):
        lo=np.zeros_like(r);hi=upper_all
        for _ in range(3):
            low_kill=e+r*(1-isc/(h-hi))
            high_kill=E+R*(1-isc/(h-lo))
            # Both roots increase in each killing rate. At fixed killing rates
            # the lower root is monotone in u and v separately (sign determined
            # by their two killing rates). The upper root increases in both.
            low_choices=[eigenpair(low_kill,l,a,b)[branch] for a,b in itertools.product((u,U),(v,V))]
            high_choices=[eigenpair(high_kill,L,a,b)[branch] for a,b in itertools.product((u,U),(v,V))]
            lo=np.minimum.reduce(low_choices)-1e-13
            hi=np.maximum.reduce(high_choices)+1e-13
        all_bounds.append((lo,hi))
    return all_bounds


def triplet_E_weight(rate_lo,rate_hi,h,isc,poles,fast):
    r,u,v,e,l=rate_lo
    R,U,V,E,L=rate_hi
    z,Z=poles
    g=e+u+r*(1-isc/(h-Z))-V-L
    G=E+U+R*(1-isc/(h-z))-v-l
    divisors=[2*np.sqrt(u*v),2*np.sqrt(U*V)]
    vals=[a/b for a,b in itertools.product((g,G),divisors)]
    x,X=np.minimum.reduce(vals),np.maximum.reduce(vals)
    def proj(t):
        return (1+t/np.hypot(1,t))/2
    if fast:return proj(x),proj(X)
    return proj(-X),proj(-x)


def envelope(low_times,high_times,row,kernel):
    # One row per sub-box for vectorised exploration.
    rate_lo=(1/high_times).T
    rate_hi=(1/low_times).T
    isc,rad=1000/np.array(row[:2]);h=isc+rad
    slow,fast=pole_bounds(rate_lo,rate_hi,h,isc)
    p,P=slow;q,Q=fast
    assert np.all(p>0)
    e,E=triplet_E_weight(rate_lo,rate_hi,h,isc,slow,False)
    f,F=triplet_E_weight(rate_lo,rate_hi,h,isc,fast,True)
    r,R=rate_lo[0],rate_hi[0]
    assert np.all(e>0)
    m=e*isc*r/(h-p)**2;M=E*isc*R/(h-P)**2
    n=f*isc*r/(h-q)**2;N=F*isc*R/(h-Q)**2
    rho=(f/E)*((h-P)/(h-q))**2 * (1+m)/(1+N)
    Rho=(F/e)*((h-p)/(h-Q))**2 * (1+M)/(1+n)
    delays,mass=kernel
    ref=max(delays)
    width=EDGES[1]-EDGES[0]
    def transfer(s):
        return ((np.exp(-s[:,None]*(ref-delays))@mass) *
                (-np.expm1(-s*width)/s)/(-np.expm1(-s*PERIOD)))
    rho*=transfer(Q)/transfer(p); Rho*=transfer(q)/transfer(P)
    age=EDGES[:-2]-ref
    dmin=np.maximum(0.,q-P);dmax=Q-p
    ratios=rho[:,None]*np.exp(-dmax[:,None]*age)
    Ratios=Rho[:,None]*np.exp(-dmin[:,None]*age)
    frac=ratios/(1+ratios);Frac=Ratios/(1+Ratios)
    # The omitted third pole is >=h. Relative mass <1e-100 even in the first bin.
    min_A=m/(1+m)
    log_third_ratio=np.log(width)-np.log(-np.expm1(-h*PERIOD))-h*age[0]-(np.log(min_A)+np.log(transfer(P))-P*age[0])
    assert np.all(log_third_ratio<np.log(1e-100))
    step_hi=(1-frac)*np.exp(-p[:,None]*width)+frac*np.exp(-q[:,None]*width)
    step_lo=(1-Frac)*np.exp(-P[:,None]*width)+Frac*np.exp(-Q[:,None]*width)
    # Nonoverlapping rate enclosures are unnecessary: each point's fast pole
    # exceeds its own slow pole, and both branches have ordered lower/upper bounds.
    alpha=-width*np.cumsum(weights(EDGES))[:-1]
    assert np.all(alpha>0) and abs(sum(alpha)-1)<1e-12
    kl=-np.log(step_hi)@alpha/width-1e-11
    kh=-np.log(step_lo)@alpha/width+1e-11
    return kl,kh


if __name__=="__main__":
    from theory_lab.window_deletion.rate_intervals import SIGMA,rows,names,measured_kernel,exact,lifetime,CENTRES
    kernel=measured_kernel();rng=np.random.default_rng(8765)
    for i,row in enumerate(rows):
        times=np.array(row[2:]);lo=times-SIGMA[i];hi=times+SIGMA[i]
        kl,kh=envelope(lo[None,:],hi[None,:],row,kernel)
        for x in rng.uniform(lo,hi,(200,5)):
            kr=1/lifetime(exact(row,x,kernel),CENTRES)
            a,b=envelope(x[None,:],x[None,:],row,kernel)
            assert kl[0]<=kr<=kh[0] and a[0]-2e-10<=kr<=b[0]+2e-10
        print(names[i],1/kh[0],1/kl[0])
