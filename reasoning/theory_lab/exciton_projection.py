"""Tests for hidden exciton dynamics with reciprocal preparations and spectral bands."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from scipy.linalg import null_space
from scipy.stats import beta

from theory_lab.exciton_basin_network import OUT


def reference(hidden):
    # State order: A1,A2,B1,B2. The stationary distribution of the hopping chain is uniform.
    bonds=np.zeros((4,4))
    for i,j,rate in [(0,1,.06),(2,3,.06),(0,2,.03 if hidden else .9),(1,3,3.5 if hidden else .9)]:
        bonds[i,j]=bonds[j,i]=rate
    return np.diag(bonds.sum(axis=0)+.5)-bonds


def bins():
    return np.repeat(np.eye(2),2,axis=0)/np.sqrt(2)


def mixing(contrast):
    return np.array([[1+contrast,1-contrast],[1-contrast,1+contrast]])/2


def gate_matrices(a,j,tau,width):
    rate, modes=np.linalg.eigh(a)
    projected=modes.T@j
    weights=-np.expm1(-rate*width)/rate
    return np.array([projected.T@((weights*np.exp(-n*tau*rate))[:,None]*projected) for n in range(3)])


def hankel(y):
    # Last three axes correspond to gate number, output channel and preparation.
    top=np.concatenate((y[...,0,:,:],y[...,1,:,:]),axis=-1)
    bottom=np.concatenate((y[...,1,:,:],y[...,2,:,:]),axis=-1)
    return np.concatenate((top,bottom),axis=-2)


def coefficients(x):
    return np.array([1/np.prod(x[i]-np.delete(x,i)) for i in range(len(x))])


def closure_checks():
    rng=np.random.default_rng(617109)
    s=np.array([.09,.35,1.1,3.8])
    maxima=dict(resolvent=0.,curvature=0.,hidden_mean=0.,gate_gram=0.)
    gaps=[]
    for _ in range(240):
        n=9
        # Construct a reversible generator with a nonuniform Gibbs distribution.
        pi=rng.dirichlet(np.full(n,2.))
        groups=np.repeat(np.arange(3),3)
        j=np.sqrt(pi[:,None])*np.eye(3)[groups]/np.sqrt(np.bincount(groups,pi))
        q=null_space(j.T)
        edges=rng.uniform(.001,.03,(n,n))
        edges=(edges+edges.T)/2
        graph=np.diag(edges.sum(axis=1))-edges
        a=graph/np.sqrt(pi[:,None]*pi[None,:])+np.diag(rng.uniform(.1,.8,n))
        b=j.T@a@q
        c=q.T@a@q
        rc, vc=np.linalg.eigh(c)
        bspec=b@vc
        app=[]
        for si in s:
            rs=j.T@np.linalg.solve(si*np.eye(n)+a,j)
            ap=np.linalg.inv(rs)-si*np.eye(j.shape[1])
            app.append(ap)
            err=ap-j.T@a@j+(bspec/(si+rc))@bspec.T
            maxima['resolvent']=max(maxima['resolvent'],float(abs(err).max()))
        app=np.array(app)
        direction=rng.normal(size=3)
        weights=(direction@bspec)**2
        apparent=[]
        for pos in (0,1):
            x=s[pos:pos+3]
            contracted=app[pos:pos+3]
            curve=np.tensordot(coefficients(x),contracted,axes=1)
            den=np.prod(x[:,None]+rc,axis=0)
            maxima['curvature']=max(maxima['curvature'],float(abs(curve+(bspec/den)@bspec.T).max()))
            y=contracted@direction
            slopes=np.diff(y@direction)/np.diff(x)
            c_est=(x[2]*slopes[1]-x[0]*slopes[0])/(slopes[0]-slopes[1])
            true=np.average(rc,weights=weights/den)
            maxima['hidden_mean']=max(maxima['hidden_mean'],float(abs(c_est-true)))
            apparent.append(c_est)
        gaps.append(apparent[1]-apparent[0])
        tau=.41
        eig, vec=np.linalg.eigh(a)
        v=vec.T@j
        weight=-np.expm1(-.23*eig)/eig
        columns=np.column_stack((v,np.exp(-tau*eig)[:,None]*v))
        gram=columns.T@(weight[:,None]*columns)
        y=gate_matrices(a,j,tau,.23)
        maxima['gate_gram']=max(maxima['gate_gram'],float(abs(hankel(y)-gram).max()))
    assert max(maxima.values())<2e-7 and min(gaps)>-1e-8
    return dict(networks=240, max_abs_errors=maxima,min_rate_increase=min(gaps))


def photon_power(hidden,contrast,n,repeats,rng):
    j=bins(); a=reference(hidden); u=mixing(contrast)
    # Radiative rate .4, total .5; positive unobserved mass includes missing photons.
    actual=.4*u@gate_matrices(a,j,.8,.65)@u
    truth=float(np.linalg.svd(hankel(actual),compute_uv=False)[2])
    counts=np.empty((repeats,3,2,2),dtype=int)
    for col in range(2):
        p=actual[:,:,col].ravel()
        draws=rng.multinomial(n,np.r_[p,1-p.sum()],size=repeats)
        counts[:,:,:,col]=draws[:,:-1].reshape(repeats,3,2)
    measured=counts/n
    # Each marginal is binomial; Bonferroni remains valid under dependence.
    tail=.05/(2*actual.size)
    distinct,inverse=np.unique(counts,return_inverse=True)
    lower=np.where(distinct==0,0,beta.ppf(tail,distinct,n-distinct+1))
    upper=np.where(distinct==n,1,beta.ppf(1-tail,distinct+1,n-distinct))
    radii=np.maximum(distinct/n-lower,upper-distinct/n)
    radius=radii[inverse].reshape(counts.shape)
    perturbation=np.linalg.svd(hankel(radius),compute_uv=False)[:,0]
    sigma=np.linalg.svd(hankel(measured),compute_uv=False)[:,2]
    rejection=sigma>perturbation
    return dict(hidden=hidden,contrast=contrast,births_per_prep=n,repeats=repeats,
                sigma3=truth, median_bound=float(np.median(perturbation)),
                reject=int(rejection.sum()),median_detected_photons=(float(np.median(counts.sum(axis=(1,2,3))))))


def invisible():
    # With a nonreciprocal preparation only the fast environment is pumped.
    # No exchange between environments; detector sees both. Observed two-state kinetics close.
    a=reference(True)
    for i,j in ((0,1),(2,3)):
        a[i,i]-=.06; a[j,j]-=.06
        a[i,j]=a[j,i]=0.
    j=bins(); rate,vec=np.linalg.eigh(a)
    read=np.sqrt(2)*j.T
    pump=np.array([[1.,0.],[0.,0.],[0.,1.],[0.,0.]])
    y=[]
    for n in range(3):
        f=np.exp(-n*.8*rate)*(-np.expm1(-.65*rate)/rate)
        y.append((read@vec*f)@vec.T@pump)
    exact=np.linalg.svd(hankel(np.array(y)),compute_uv=False)
    b=j.T@a@null_space(j.T)
    assert exact[2]<1e-13 and np.linalg.norm(b)>1
    return dict(rank_test_sigma3=float(exact[2]),hidden_coupling=float(np.linalg.norm(b)))


if __name__=='__main__':
    rng=np.random.default_rng(772091)
    power=[photon_power(h,c,n,1200,rng) for h in (False,True) for c in (1.,.6,.3)
           for n in (10000,100000,1000000,10000000)]
    out=dict(exact=closure_checks(),unmatched_preparation=invisible(),power=power)
    (OUT/'projection.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
