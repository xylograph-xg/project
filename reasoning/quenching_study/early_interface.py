"""Initial boundary flux and its short-time correction measured by paired PL transients."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.integrate import quad
from scipy.stats import norm

from .ribierre_holdout import modes
from .pulse_ratio import PAIR
from .same_film import RUN,DETECT,field,intensity


def expmean(x):
    out=np.ones_like(x,dtype=complex)
    keep=abs(x)>1e-13
    out[keep]=np.expm1(x[keep])/x[keep]
    return out


def projection(optics,L,u):
    f,b,k=optics
    def overlap(a):
        return np.exp(a*L)*(expmean(-a*L+1j*u)+expmean(-a*L-1j*u))/2
    return (abs(f)**2*overlap(-2*k.imag).real +abs(b)**2*overlap(2*k.imag).real
            +2*(f*b.conjugate()*overlap(2j*k.real)).real)


def coefficients(optics):
    f,b,k=optics
    return abs(f+b)**2,2*(1j*k*(f-b)/(f+b)).real


def trace(L,D,S,times,terms):
    g=[field(L,ch) for ch in PAIR]
    c=field(L,DETECT)
    I0=np.array([quad(lambda z:intensity(f,z)*intensity(c,z),0,L,epsabs=1e-14)[0] for f in g])
    if S==0:u=np.arange(terms)*np.pi
    else:u,_=modes(S*L/D,terms)
    mass=.5+.5*np.sinc(2*u/np.pi)
    W=np.array([projection(f,L,u) for f in g])*projection(c,L,u)*L/mass/I0[:,None]
    lam=1+D*(u/L)**2
    return W@np.exp(-lam[:,None]*times), W@(-np.expm1(-lam[:,None]*times)/lam[:,None])


def study(L,D,S):
    cf,cp=coefficients(field(L,DETECT))
    gen=[field(L,ch) for ch in PAIR]
    c=field(L,DETECT)
    normal=np.array([quad(lambda z:intensity(f,z)*intensity(c,z),0,L)[0] for f in gen])
    g,gp=np.array([coefficients(f) for f in gen]).T
    lead=cf*g/normal
    sub=4/(3*np.sqrt(np.pi))*(np.sqrt(D)*(gp+cp)-S/np.sqrt(D))
    times=np.array([.000001,.00001,.0001,.001,.005,.02,.05])
    base,ib=trace(L,D,0.,times,10001)
    quench,iq=trace(L,D,S,times,10001)
    delta=base-quench
    d=1-iq/ib
    est=delta/(lead[:,None]*times)
    gest=2*d/(lead[:,None]*times)
    slope=(delta[1]/delta[0])/(lead[1]/lead[0])-1
    c_sqrt=4/(3*np.sqrt(np.pi))*(gp[1]-gp[0])
    Dhat=(slope/(np.sqrt(times)*c_sqrt))**2
    err=max(abs((est[:,1]/S-1)/np.sqrt(times[1])-sub))
    assert err<.025
    assert abs(Dhat[1]/D-1)<.02
    half,_=trace(L,D,S,times,6001)
    assert np.max(abs(half-quench))<2e-12
    return dict(L=L,D=D,S=S,lead=lead.tolist(),relative_t_3_over_2=sub.tolist(),
                asymptotic_check=err,rows=[
                dict(t=t,d=d[:,j].tolist(),S_secant=est[:,j].tolist(),S_integrated=gest[:,j].tolist(),
                     normalized_color_excess=slope[j],D_from_early_colors=Dhat[j])
                for j,t in enumerate(times)])


def design(films):
    rows=[]
    z=norm.isf(.05/(2*3))
    for j in (3,4,5,6):
        sub=[f['rows'][j] for f in films]
        d=np.array([r['d'][0] for r in sub])
        S=np.array([r['S_integrated'][0] for r in sub])
        drift=max(S)/min(S)
        noise=(1-d)*(2-d)/d**2
        worst=sum(sorted(noise)[-2:])
        # Same count allowance per reference early gate. Pointwise high-count
        # normal approximation with a Bonferroni correction for three film pairs.
        counts=[]
        for R in (1.0331295978,1.0522197401,1.1305232229):
            bound=np.log(R)-np.log(drift)
            counts.append(dict(R=R,N_reference_per_gate=None if bound<=0 else z*z*worst/bound**2))
        rows.append(dict(t=sub[0]['t'],apparent_ratio=drift,normalized_deficits=d.tolist(),counts=counts))
    return rows


def main():
    baseline=[study(L,20.,5.) for L in (5.,10.,15.)]
    variable=[study(L,D,S) for L,D,S in ((5.,40.,5.),(10.,20.,5.25),(15.,20.,4.75))]
    (RUN/'early-interface.json').write_text(json.dumps(dict(equal=baseline,stress=variable,
                 design=design(baseline),noise_assumptions="Independent paired Poisson reads, perfect initial cross-state calibration; N is the expected reference count inside EACH early gate."),
                 indent=2,allow_nan=False)+'\n')
    print(design(baseline))

if __name__=='__main__':
    main()
