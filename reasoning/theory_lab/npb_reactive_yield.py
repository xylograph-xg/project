"""Distinguish per-reactive-collision yield from per-contact yield in the local assay."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import numpy as np
from scipy.optimize import brentq
from scipy.special import exprel

from theory_lab.npb_early_contrast import strongest
from theory_lab.npb_gated_witness import quadrature
from theory_lab.npb_joint_assay import optimize
from theory_lab.npb_photon_balance import OUT, load_series
from theory_lab.npb_step_flux import write_receipt


def physical_design(t,q):
    a,b=t,1.1*t
    nodes,weights=quadrature(a[0],b[-1],np.r_[a,b])
    cdf=np.clip((nodes[:,None]-a)/(b-a),0.,1.)
    kernels=-np.diff(cdf,axis=1)/np.diff(t)
    def ratio(lam):
        area=(weights*np.exp(-lam*nodes))@kernels
        return area[1]/area[0]
    lam=brentq(lambda v:ratio(v)-.90,0.,10.)
    k,extra=1/243,.01
    kp=k+extra
    height=q/(np.exp(-kp*a)*exprel(-kp*(b-a)))
    assert np.all(np.diff(height)<0)
    def state(x):
        block=np.minimum(np.searchsorted(b,x),2)
        v=height[block].copy()
        dv=np.zeros_like(x)
        for j in range(2):
            inside=(x>b[j])&(x<a[j+1])
            width=a[j+1]-b[j]
            u=(x[inside]-b[j])/width
            delta=height[j+1]-height[j]
            v[inside]=height[j]+delta*u*u*(3-2*u)
            dv[inside]=delta*6*u*(1-u)/width
        ph=np.exp(-kp*x)*v
        flux=np.exp(-lam*x)
        slope=np.exp(-kp*x)*(dv-kp*v)
        c=(-slope-k*ph)/flux
        return ph,flux,slope,c
    grid=np.unique(np.r_[np.linspace(a[0],b[-1],6001),a,b])
    ph,flux,slope,c=state(grid)
    cmin=extra*q[-1]*np.exp(-kp*(b[-1]-a[-1]))/max(flux)
    rad=min(k/2,cmin/4)
    eta=2*rad/c
    assert min(eta)>0 and max(eta)<1 and rad<k
    residual=np.max(abs(slope+k*ph+2*rad*flux/eta))
    means=[]
    for l,h in zip(a,b):
        x,w=quadrature(l,h,np.r_[a,b])
        means.append(w@state(x)[0]/(h-l))
    assert np.allclose(means,q,rtol=0,atol=1e-11)
    cmax=(extra*max(height)+1.5*max(-np.diff(height)/(a[1:]-b[:-1])))*np.exp(lam*b[-1])
    eta0=rad/cmax
    # On the finite interval extra contacts may be added in proportion to the reactive rate.
    # For an all-time construction choose v(t)=eta(t)/eta0 with eta0 below the true infimum.
    return dict(k_per_ms=k,extra_loss_per_ms=extra,ph_nodes=height.tolist(),
                smoothstep_gap_edges_ms=np.c_[b[:-1],a[1:]].tolist(),opens_ms=a.tolist(),closes_ms=b.tolist(),
                true_three_means=means,lambda_DF_per_ms=lam,B=ratio(lam),r_per_ms=rad,
                c_range_sampled=[min(c),max(c)],eta_range_sampled=[min(eta),max(eta)],
                max_particle_balance_error=residual,
                all_time_c_bounds=[cmin,cmax],constant_all_contact_yield=eta0,
                sampled_invisible_contact_multiplier_range=[min(eta)/eta0,max(eta)/eta0])


def run():
    ph,_=load_series(85)
    t,q=strongest(ph[(ph[:,0]>=1)&(ph[:,0]<=2)])[0].T
    a=np.array([1.2,2.]);eta=.20
    c=a/eta
    different=2/c
    assert np.allclose(c,2/different)
    return dict(physically_realizable_design=physical_design(t,q),
                stoichiometry_counterexample=dict(
                    constant_eta=eta,net_losses=a.tolist(),loss_per_fluorescent_photon=c.tolist(),
                    equivalent_fixed_losses=2,variable_eta=different.tolist()),
                sufficient_joint_plans=[optimize(q,t,span,.02,1.02) for span in (2.,2.2)])


if __name__=='__main__':
    write_receipt(OUT/'reactive-yield.json',run())
