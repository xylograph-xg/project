"""Dose/temperature transfer stress test for a software spectral band."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.interpolate import make_interp_spline
from scipy.optimize import brentq, linprog
from scipy.special import ndtr

from theory_lab.npb_photon_balance import OUT
from theory_lab.npb_step_flux import write_receipt


class Spectra:
    def __init__(self):
        fit=json.loads((OUT/'npb-band.json').read_text())['band_fits']
        self.mu,self.sigma,self.amp=np.array([[v[1][k] for k in ('center_meV','sigma_meV','height')]
                                              for v in fit]).T
        ref=json.loads((OUT/'reference-spectrum.json').read_text())
        x,y=np.array(ref['prompt_eV_AU']).T
        self.x,self.y=1000*x,y
        self.integral=make_interp_spline(self.x,self.y,k=1).antiderivative()
        self.edges=np.arange(1940.,2361.,5.)
        self.total=self.amp*self.sigma*np.sqrt(2*np.pi)

    def probabilities(self,shifts):
        e=self.edges[None,:]-np.asarray(shifts)[:,None]
        z=ndtr((e[:,:,None]-self.mu)/self.sigma)
        ph=np.diff(z,axis=1)@self.total
        df=np.diff(self.integral(e),axis=1)
        return ph/ph.sum(axis=1)[:,None],df/df.sum(axis=1)[:,None]

    def lipschitz(self,span):
        # Bounds per meV on d E_mask / d shift for every possible mask in [0,1].
        ends=self.edges[[0,-1]]
        cdf=ndtr((ends[None,:,None]-np.array([-span,span])[:,None,None]-self.mu)/self.sigma)
        ph_mass=np.min(np.diff(cdf,axis=1)[:,0,:],axis=0)@self.total
        a,b=ends
        x=np.r_[a-span,self.x[(self.x>a-span)&(self.x<b+span)],b+span]
        tv=sum(abs(np.diff(np.interp(x,self.x,self.y))))
        # The intersection of all possible translated parents lies in each.
        df_mass=(self.integral(b-span)-self.integral(a+span)).item()
        return np.array([2*sum(self.amp)/ph_mass,tv/df_mass])


def solve_mask(ph,df,floor):
    n=ph.shape[1]
    # L <= PH retention, U >= PH retention, V >= DF retention.
    mat=np.vstack([np.c_[-ph,np.ones(len(ph)),np.zeros((len(ph),2))],
                   np.c_[ph,np.zeros(len(ph)),-np.ones(len(ph)),np.zeros(len(ph))],
                   np.c_[df,np.zeros((len(df),2)),-np.ones(len(df))]])
    sol=linprog(np.r_[np.zeros(n),-1.,1-floor,floor],A_ub=mat,b_ub=np.zeros(len(mat)),
                bounds=(0,1),method='highs')
    if not sol.success:
        raise RuntimeError(sol.message)
    return sol.x[:n]


def single_red(ph,df,floor):
    p,d=np.cumsum(ph,axis=1),np.cumsum(df,axis=1)
    score=p.min(axis=0)-(1-floor)*p.max(axis=0)-floor*d.max(axis=0)
    return np.arange(ph.shape[1])<=score.argmax()


def validate(spectra,span,mask,floor):
    grid=np.linspace(-span,span,max(1,round(2*span/.05)+1))
    ph,df=spectra.probabilities(grid)
    radius=.5*max(np.diff(grid),default=0.)
    padp,padd=radius*spectra.lipschitz(span)
    g,h=ph@mask,df@mask
    pure=max(0.,g.min()-padp)
    high=min(1.,g.max()+padp)
    hmax=min(1.,h.max()+padd)
    mix=max(hmax,(1-floor)*high+floor*hmax)
    return dict(w_min=floor,PH_shift_range_meV=[-span,span],DF_shift_range_meV=[-span,span],
                g_range=[pure,high],h_max=hmax,certified_gap=pure-mix,
                grid_spacing_meV=2*radius,lipschitz_padding=[padp,padd],
                mask=mask.astype(float).tolist())


def run():
    s=Spectra()
    rows=[]
    for span in (0.,5.,15.,30.):
        ph,df=s.probabilities(np.linspace(-span,span,max(1,int(2*span)+1)))
        for floor in (.05,.2138):
            for method,mask in [('red',single_red(ph,df,floor)),('software',solve_mask(ph,df,floor))]:
                rows.append(dict(method=method,**validate(s,span,mask,floor)))
    p,d=s.probabilities([0])
    cutoff=np.argmin(abs(np.cumsum(p[0])-.5))+1
    mask=np.arange(p.shape[1])<cutoff
    g0,h0=p[0]@mask,d[0]@mask
    imitation=[]
    for frac in (.05,.10,.2138):
        goal=g0+frac*(h0-g0)
        def err(shift):
            return (s.probabilities([shift])[0][0]@mask)-goal
        grid=np.linspace(-30,30,241)
        roots=[brentq(err,a,b) for a,b in zip(grid,grid[1:]) if err(a)*err(b)<0]
        imitation.append(dict(fraction=frac,desired_probability=goal,matching_pure_shifts_meV=roots))
    peaks=json.loads((OUT/'npb-peaks.json').read_text())
    earliest={k:min(r['t_ms'] for r in peaks if r['temp']==k) for k in (12,30,60,85)}
    return dict(source_PH_temperature_K=12,source_PH_delay_ms_at_least=100,source_DF_proxy='prompt 12 K',
                earliest_fig_6_11_ms=earliest,edges_meV=s.edges.tolist(),red_cut_meV=s.edges[cutoff],
                g0=g0,h0=h0,shift_only_counterexamples=imitation,profiled_filters=rows)


if __name__=='__main__':
    write_receipt(OUT/'shift-mask.json',run())
