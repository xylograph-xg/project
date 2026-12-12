"""Check the analytic layer integrals and search for genuine one-dimensional alternatives."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import least_squares

from quenching_bounds import ETL, optical_constants, pump
from .continuum_bounds import Stack, evaluate
from .lateral_sheet import OUT, depth_inputs


def intensities(k,q,c,p,d):
    slab=Stack(k+q,d)
    hs=slab.solution(c[:,None])
    return np.r_[p.T@slab.cell_integrals(hs)[:,0],slab.product(slab.solution(p),hs)[:,0]]


def direct_quadrature():
    n=24
    z,k,c,p=depth_inputs(n)
    s=Stack(k)
    # Off-grid positive sheet. The reflecting-interval constant-rate Green function is exact.
    g=1.1
    diffusion=20.
    alpha=np.sqrt(g/diffusion)
    t=np.linspace(0,10,12001)
    def green(x,site):
        return np.cosh(alpha*np.minimum(x,site))*np.cosh(alpha*(10-np.maximum(x,site)))/(
            diffusion*alpha*np.sinh(10*alpha))
    residual=[]
    for site in (.031,1.821,5.012,9.998):
        delta=.5
        left=delta*int(site/delta)
        right=left+delta
        weights=np.sinh(alpha*np.array([right-site,site-left]))/np.sinh(alpha*delta)
        diff=green(t,site)-weights[0]*green(t,left)-weights[1]*green(t,right)
        bound=delta**2/(8*diffusion)
        assert diff.min()>=-1e-13 and np.trapezoid(diff,t)<=bound+2e-10
        residual.append(dict(site=site,min=float(diff.min()),integral=np.trapezoid(diff,t),bound=bound))
    # Independent 8-point quadrature of the same fields against their analytic hyperbolic product.
    f1=np.c_[c,p]
    h,part=s.solution(f1)
    x,w=np.polynomial.legendre.leggauss(8)
    pos=(x+1)/2
    length=10/n
    a=length*np.sqrt(k/20)
    a1=np.sinh(a[:,None]*(1-pos))/np.sinh(a[:,None])
    a2=np.sinh(a[:,None]*pos)/np.sinh(a[:,None])
    wave=part[:,None,:]+a1[:,:,None]*(h[:-1]-part)[:,None,:]+a2[:,:,None]*(h[1:]-part)[:,None,:]
    moment=np.einsum("tzp,tzq,z->pq",wave,wave,w)/(2*n)
    exact=s.product((h,part),(h,part))
    np.testing.assert_allclose(moment,exact,rtol=5e-12,atol=1e-15)
    return dict(quadrature_max_error=np.max(abs(exact-moment)),dirichlet_tests=residual)


def depth_confounder():
    d0=json.loads((OUT/"pulse-bounds.json").read_bytes())
    obs=next(r for r in d0["results"] if r["probes"]==["405/45","405/0"])
    target=np.r_[obs["steady_ratios"],obs["moment_ratios"]]
    z,k,c,_=depth_inputs(24)
    p=np.array([pump(optical_constants()[405],405,a,ETL[0],z) for a in (45,0)]).T
    groups=np.array([0,1,2,3,5,8,12,17,21,24])
    step=np.diff(groups)
    fits=[]
    for d in (5.,10.,15.,20.,40.,100.):
        unquenched=intensities(k,np.zeros(24),c,p,d)
        try:
            bound=evaluate(24,4,target[:2],target[2:],.0002,d)
        except ValueError as exc:
            if str(exc)!="Infeasible continuous-data outer approximation":
                raise
            fits.append(dict(diffusion=d,steady_feasible=False,
                            baseline_mean_us=(unquenched[2:]/unquenched[:2]).tolist()))
            continue
        # Fit only when the certificate leaves room, to seek a constructive countermodel.
        item=dict(diffusion=d,lower_fraction=bound["lower_fraction"],raw_gap=bound["raw_fraction"],
                  baseline_mean_us=(unquenched[2:]/unquenched[:2]).tolist())
        if item["lower_fraction"]==0.:
            def difference(x):
                q=np.repeat(x,step)
                return (intensities(k,q,c,p,d)/unquenched-target)*1000
            best=None
            for init in ((3.,.2,.02),(.5,.3,.02)):
                x0=np.interp(groups[:-1],[0,8,24],init)
                fit=least_squares(difference,x0,bounds=(0,100),max_nfev=250,
                                  gtol=2e-12,ftol=1e-12,xtol=1e-13)
                if best is None or np.linalg.norm(fit.fun)<np.linalg.norm(best.fun):
                    best=fit
                if np.max(abs(best.fun))<1e-5:
                    break
            item.update(rates=best.x.tolist(),max_error=max(abs(best.fun))/1000,
                        ratios=(best.fun/1000+target).tolist())
        fits.append(item)
    # A laterally uniform continuous sheet with multiple sharp positive layers. Steady and
    # pulsed ratios derived analytically at 96 layers, independently bounded at 24 optical layers.
    q=np.zeros(96)
    q[[1,7,27,53,94]]=[5,13,7,4,2]
    args=[np.repeat(k,4),np.repeat(c,4),np.repeat(p,4,axis=0)]
    def signal(q):
        return intensities(args[0],q,args[1],args[2],20.)
    ref=signal(q*0)
    ctrl=signal(q)/ref
    bound=evaluate(24,4,ctrl[:2],ctrl[2:],0.)
    assert bound["raw_fraction"]<1e-11
    return dict(target=target.tolist(),group_edges_nm=(groups*10/24).tolist(),models=fits,
                deterministic_control=bound,checks=direct_quadrature())

if __name__=="__main__":
    result=depth_confounder()
    (OUT/"diffusion-checks.json").write_text(json.dumps(result,indent=2)+"\n")
    for r in result["models"]:
        print(r["diffusion"],r.get("lower_fraction"),r.get("max_error"),r["baseline_mean_us"])
