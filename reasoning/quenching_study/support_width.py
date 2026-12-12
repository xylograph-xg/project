"""D-independent depth-width certificate under unknown lateral killing; test its attainable scale."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import brentq

from .same_film import RUN,field
from .depth_support import PAIR,DETECT
from .ratio_calibration import Geometry


def optical_limits(L,channels,etl=58.7,relative_rate_slope=0.):
    grid=np.linspace(0,L,513)
    dz=grid[1]-grid[0]
    log_values=[]
    lips=[]
    variable_rate_terms=[]
    for ch in channels:
        f,b,k=field(L,ch,etl)
        p=f*np.exp(1j*k*grid)
        m=b*np.exp(-1j*k*grid)
        E=p+m
        bound_prime=abs(k)*(max(abs(p))+max(abs(m)))
        nonzero=min(abs(E))-dz*bound_prime/2
        if nonzero<=0:raise ArithmeticError("Need a tighter interval at a field node")
        curvature=2*(abs(k)**2+(bound_prime/nonzero)**2)
        slope=2*(1j*k*(p-m)/E).real
        lips.append(max(abs(slope))+curvature*dz/2+1e-13)
        log_values.append(np.log(abs(E)**2))
        dynamic_range=np.exp(np.ptp(log_values[-1])+lips[-1]*dz)
        variable_rate_terms.append(relative_rate_slope*dynamic_range)
    log_ratio=log_values[1]-log_values[0]
    # Each true extreme can be up to one half-grid times the Lipschitz constant away.
    return sum(lips)+sum(variable_rate_terms),np.ptp(log_ratio)+sum(lips)*dz+1e-13


def required_log_range(log_K,log_s):
    if log_K<=0:return 0.
    t,v=np.exp(log_K/2),np.exp(log_s/2)
    if t>=v:raise ValueError("Data violate all physical range bounds")
    return 2*np.log((t*v-1)/(v-t))


def certified_width(L,pumps,detectors,measured,e,relative_rate_slope=0.):
    cov=max(0.,abs(measured)-4*np.arctanh(e))
    lip_g,spread_g=optical_limits(L,pumps,relative_rate_slope=relative_rate_slope)
    lip_c,spread_c=optical_limits(L,detectors,relative_rate_slope=relative_rate_slope)
    return max(required_log_range(cov,spread_g)/lip_c,required_log_range(cov,spread_c)/lip_g)


def site(L,D,z,etl=58.7):
    geom=Geometry(L,etl)
    prop=geom.response(D,1.,0.)[:,0]
    harmonics=np.cos(np.arange(len(prop))*np.pi*z/L)
    n=geom.g@(prop*harmonics)
    hh=geom.c@(prop*harmonics)
    H=np.cosh(z/np.sqrt(D))*np.cosh((L-z)/np.sqrt(D))/(np.sqrt(D)*np.sinh(L/np.sqrt(D)))
    I0=(geom.g@(prop*geom.c*np.r_[1.,np.full(len(prop)-1,.5)]))*L
    a=n*hh/I0
    return a[1]/a[0],a[0]/H,a[0],H


def zones(L,reference,e,width,etl_halfwidth):
    # The two candidate observations may use different points inside the same measured
    # reference interval. Their tested second measurements each have error halfwidth e.
    def at(w,D,lower):
        z=w if lower else 0.
        def value(p):
            r,cap,_,_=site(p[0],D,z,p[1])
            anchor=reference-e if lower else reference+e
            if cap<=anchor:
                raise ValueError("Endpoint lacks capacity; use a support-restricted obstacle solve")
            return r*anchor
        bounds=[(L-width,L+width),(58.7-etl_halfwidth,58.7+etl_halfwidth)]
        corners=[(x,y) for x in set(bounds[0]) for y in set(bounds[1])]
        sgn=1 if lower else -1
        best=min((sgn*value(p),p) for p in corners)
        # Check interior stationary points independently of the optical monotonicity in depth.
        if width or etl_halfwidth:
            from scipy.optimize import minimize
            fit=minimize(lambda p:sgn*value(p),[L,58.7],bounds=bounds,method='L-BFGS-B',
                         options={'ftol':1e-14,'gtol':1e-12})
            if fit.fun<best[0]:best=(fit.fun,tuple(fit.x))
        return sgn*best[0],best[1]
    rival,rgeom=at(0.,40.,False)
    def gap(w):
        return at(w,20.,True)[0]-rival-2*e
    nominal=gap(0.)
    if nominal<=0:
        return dict(width_nm=0.,zero_width_gap=nominal)
    high=min(4.,L-width)
    if gap(high)>0:raise ValueError("Extend search bracket")
    w=brentq(gap,0.,high,xtol=1e-9)
    v,p=at(w,20.,True)
    witness=[]
    for D,geom,z,anchor in [(20.,p,w,reference-e),(40.,rgeom,0.,reference+e)]:
        r,cap,a,h=site(geom[0],D,z,geom[1])
        S=1/(a/anchor-h)
        witness.append(dict(D=D,L=geom[0],etl=geom[1],depth=z,S=S,loss=[anchor,r*anchor],capacity=cap))
    return dict(width_nm=w,zero_width_gap=nominal,witness=witness)


def main():
    ds=json.loads((RUN/'depth-support.json').read_bytes())
    ss=json.loads((RUN/'same-film.json').read_bytes())
    det=(DETECT,tuple(ds['detector']))
    res=[]
    for L in (5.,10.,15.):
        q=next(x for x in ds["cases"] if x["length"]==L)
        witness=q["scenarios"]["two_ends"]["log_cross_ratio"]
        anchor=next(x["loss"][0] for x in ss["results"] if x["length"]==L)
        res.append(dict(L=L,unknown_D_widths=[dict(e=e,lower_nm=certified_width(L,PAIR,det,witness,e))
                        for e in (0.,.0001,.0005,.001)],zones=[dict(err=e,Lhalf=w,ETLhalf=et,
                        **zones(L,anchor,e,w,et)) for e,w,et in
                        [(0.,0.,0.),(0.,.1,0.),(.0005,.1,0.),(.001,.1,1.)]]))
    from quenching_pilot import columns
    optics=columns("optical-simulation-data.csv")
    # Archive interpolates lifetime tau before inversion, k=1e-6/tau(z).
    tau=optics[7]
    relative_rate_slope=max(abs(np.diff(tau)/np.diff(10*optics[0])))*max(tau)/min(tau)**2
    pooled=[]
    for label in ("lateral-64-49-24.json","lateral-256-97-24.json"):
        case=json.loads((RUN/label).read_bytes())["summary"]
        cr=case["pooled"]["log_cross"][0]
        pooled.append(dict(source=label,log_cross=cr,relative_rate_slope=relative_rate_slope,
                           zero_error_width_nm=certified_width(10.,PAIR,det,cr,0.,relative_rate_slope),
                           width_nm_at_relative_error_0p00005=certified_width(10.,PAIR,det,cr,5e-5,relative_rate_slope)))
    out=dict(artificial_constant_k=res,pooled_variable_k=pooled,sharp_product_check=[])
    for r,s in [(1.2,3.1),(4.,4.),(10.,1.05)]:
        p=1/(1+np.sqrt(r*s))
        observed=((1-p)+p*r*s)/((1-p+p*r)*(1-p+p*s))
        upper=((1+np.sqrt(r*s))/(np.sqrt(r)+np.sqrt(s)))**2
        np.testing.assert_allclose(observed,upper,atol=1e-14)
        out['sharp_product_check'].append(upper)
    (RUN/'width-and-zone.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    print([(z['L'],z['unknown_D_widths'],[p['width_nm'] for p in z['zones']]) for z in res])

if __name__=="__main__":
    main()
