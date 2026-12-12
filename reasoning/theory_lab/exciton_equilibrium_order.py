"""Finite-state witnesses and independent checks for kinetic versus thermal energy order."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from pathlib import Path
import numpy as np
from scipy.integrate import quad
from scipy.linalg import expm
from scipy.special import expit
from theory_lab.exciton_basin_network import KB,OUT
from theory_lab.exciton_basin_limits import normal


def ma(e,beta,bonds):
    rates=bonds*np.exp(-beta*np.maximum(0,e[:,None]-e[None,:]))
    return rates-np.diag(rates.sum(axis=0))


def eq(e,beta):
    w=np.exp(-beta*(e-e.min()))
    return w/w.sum()


def basin(e,groups,beta,q):
    pi=eq(e,beta)
    w=np.bincount(groups,pi)
    plateau=pi*q[groups]/w[groups]
    d=q@np.log(q/w)
    return float((plateau-pi)@e),float(d),plateau


def thermo_checks():
    rng=np.random.default_rng(7593)
    errors=[]; areas=[]
    for _ in range(150):
        groups=np.repeat(np.arange(4),rng.integers(2,10,4))
        e=rng.normal(0,45,len(groups))
        q=rng.dirichlet(np.ones(4))
        beta=rng.uniform(.02,.07);h=1e-6
        offset,d,_=basin(e,groups,beta,q)
        derivative=(basin(e,groups,beta+h,q)[1]-basin(e,groups,beta-h,q)[1])/(2*h)
        errors.append(abs(offset-derivative))
        integrated=quad(lambda b:basin(e,groups,b,q)[0],.015,beta,epsabs=1e-11)[0]
        areas.append(abs(integrated-d+basin(e,groups,.015,q)[1]))
    assert max(errors)<2e-6 and max(areas)<1e-10
    return dict(networks=len(errors),derivative_max_meV=max(errors),area_max=max(areas))


def three_site():
    e=np.array([-np.log(1.5),np.log(1000.),0.]);group=np.array([0,0,1])
    p0=np.ones(3)/3;pi=eq(e,1.)
    b=np.array([[0.,2.,1.e-6],[2.,0.,0.],[1.e-6,0.,0.]])
    L=ma(e,1.,b)
    offsets={}
    for t in (0,1,3,10,30,1000,1e6):
        p=expm(L*t)@p0
        offsets[t]=float((p-pi)@e)
    scan={}
    for k in (1e-6,1e-4,1e-3,.01,.1):
        p=np.linalg.solve(k*np.eye(3)-L,k*p0)
        scan[k]=float((p-pi)@e)
    assert offsets[0]>0>offsets[10] and scan[.001]<0
    a,d,_=basin(e,group,1.,np.array([2/3,1/3]))
    return dict(energy=e.tolist(),bonds=b.tolist(),thermal=pi.tolist(),plateau=a,KL=d,
                pulse=offsets,pump=scan)


def ordered():
    rng=np.random.default_rng(2007); worst=-1.
    for _ in range(200):
        n=rng.integers(3,11);e=np.sort(rng.normal(0,1,n))
        bonds=np.diag(np.exp(rng.normal(size=n-1)),1);bonds+=bonds.T.copy()
        L=ma(e,1,bonds);q=eq(e,.2);pi=eq(e,1)
        r=np.exp(rng.uniform(-3,3,n));k=rng.uniform(.05,1,n)
        # Red-channel probabilities fall with energy even for broad emission.
        H=expit((np.median(e)-e)/.3)
        f_eq=(r*pi)@H/(r@pi)
        prev=q@e
        for t in (.1,1.,4.):
            p=expm(t*L)@q
            assert p@e<=prev+1e-10 and np.min(np.diff(p/pi))>=-1e-9
            prev=p@e
            survived=expm(t*(L-np.diag(k)))@q
            f=(r*survived)@H/(r@survived)
            upper=expit(np.log(f_eq/(1-f_eq))+t*np.ptp(k))
            worst=max(worst,float(f-upper))
    assert worst<1e-10
    # No jumps limit. Two equal energy-independent initial/reporting weights.
    t=2.;k=np.array([.1,.8]);mass=.5*np.exp(-k*t)
    attained=mass[0]/mass.sum()
    assert abs(attained-expit(t*np.ptp(k)))<1e-12
    return dict(networks=200,max_signed_CDF_excess=worst,sharp_equal_input=attained)


def reset():
    out=[]
    for temp in [150,190,230,270,310,375,450]:
        b=1/(KB*temp);odds,de=normal(b);pi_a=expit(odds)
        internal_a=65-b*2500;internal_b=-b*400
        thermal=pi_a*internal_a+(1-pi_a)*internal_b
        a=(.5-pi_a)*de;B=32.5-thermal-a
        for h in (.0001,.01):
            g=1.
            opt=None
            if a<0 and B>0:
                # Derivative of stationary offset wrt kappa, analytic interior extremum.
                x=np.sqrt(-a*h);y=np.sqrt(B*(g+h))
                k=(x*(g+h)-y*h)/(y-x)
                if k>0:opt=k
            k=opt if opt else .0001
            delta=a*k/(k+h)+B*k/(k+h+g)
            direct=quad(lambda u:a*np.exp(-u*(1+h/k))+B*np.exp(-u*(1+(h+g)/k)),
                        0, min(40.,40*k/(h+g)),epsabs=1e-13)[0]
            edge=min(40.,40*k/(h+g))
            direct+=a*np.exp(-edge*(1+h/k))/(1+h/k)+B*np.exp(-edge*(1+(h+g)/k))/(1+(h+g)/k)
            assert abs(delta-direct)<1e-9
            out.append(dict(T=temp,h=h,plateau_delta=a,thermal=thermal,optimal_k=opt,
                            k_used=k,steady_delta=delta))
    return out


def mirror():
    u=38.;bc=65/2100
    test=[]
    for bs in (0.,.005,.015,.020):
        image=2*bc-bs
        for name,func in [('gaussian',lambda b:normal(b)[0]),
                          ('two-lines',lambda b:np.log(np.cosh(u*(b-bc))/np.cosh(u*bc)))]:
            assert abs(func(bs)-func(image))<1e-12
            test.append(dict(model=name,preparation_beta=bs,other_beta=image,
                             other_T=1/(KB*image),logZratio=func(image)))
    return test


if __name__=='__main__':
    data=dict(thermodynamics=thermo_checks(),three_site=three_site(),order=ordered(),
              reset=reset(),mirror=mirror())
    (OUT/'analytic.json').write_text(json.dumps(data,indent=2,allow_nan=False)+'\n')
