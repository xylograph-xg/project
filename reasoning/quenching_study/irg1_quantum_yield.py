"""Three published absolute IrG1 yields, conditional on a single radiative bulk and one sink."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from functools import lru_cache

import numpy as np
from scipy.integrate import quad, solve_bvp
from scipy.optimize import brentq, minimize_scalar

from .same_film import RUN

LENGTH=np.array([60.,180.,140.])
YIELD=np.array([.29,.68,.54])
ERROR=np.array([.03,.07,.05])
SCALE=50.  # length for compactifying the reciprocal reduced speed k/S


def exp_integral(b,L):
    if abs(b*L)<1e-8:return L*(1-b*L/2+(b*L)**2/6)
    return -np.expm1(-b*L)/b


def cap_and_length(L,ell,alpha):
    if np.isinf(ell):return 1.,L
    h=ell*np.tanh(L/ell)
    if alpha==0:return h/L,h
    # Normalized generator exp(-|alpha| z), with negative alpha denoting incidence
    # at the reflecting side. cosh ratio is evaluated with nonpositive exponentials.
    a=abs(alpha)
    def term(p,q): # integral exp(-p z-q (L-z)) dz
        return np.exp(-min(p,q)*L)*exp_integral(abs(p-q),L)
    tau=1/ell
    norm=exp_integral(a,L)*(1+np.exp(-2*tau*L))
    if alpha>0:
        num=term(a+tau,0)+np.exp(-L*tau)*term(a,tau)
    else:
        num=term(tau,a)+np.exp(-L*tau)*term(0,a+tau)
    return num/norm,h


def real_roots(coef):
    a,b,c=coef[::-1]
    scale=max(abs(a),abs(b),abs(c),1.)
    if abs(a)<1e-13*scale:return [] if abs(b)<1e-13*scale else [-c/b]
    disc=b*b-4*a*c
    if disc<0:return []
    q=-(b+np.copysign(np.sqrt(disc),b))/2
    return [q/a,c/q] if q else [-b/(2*a)]


def affine_product(a,b):
    return np.array([a[0]*b[0],a[0]*b[1]+a[1]*b[0],a[1]*b[1]])


class Conditional:
    def __init__(self,ell,R,alpha,observed,halfwidth):
        self.ell,self.R,self.alpha=ell,R,alpha
        self.low,self.high=observed-halfwidth,observed+halfwidth
        self.params=np.array([cap_and_length(L,ell,alpha) for L in LENGTH])
        self.n=len(observed)
        def survival(factor):
            # P_bulk(v) = (num[0]+num[1]*v)/(den[0]+den[1]*v), v=50u/(1+50u)
            cap,h=self.params.T
            slope=h*factor/SCALE
            return np.array([1-cap,slope-(1-cap)]).T,np.array([np.ones(3),slope-1]).T
        self.near=survival(1.)
        self.far=None if np.isinf(R) else survival(R)

    def phi(self,v):
        c,h=self.params[:self.n].T
        t=(1-v)*SCALE
        floor=1-c*t/(t+h*v)
        ceiling=np.ones(self.n) if self.far is None else 1-c*t/(t+h*v*self.R)
        lo=max(self.low/np.maximum(ceiling,1e-100))
        hi=min(1.,min(self.high/np.maximum(floor,1e-100)))
        return lo,hi

    def cuts(self):
        if self.far is None:
            lo,hi=self.phi(0.)
            return [[0.,0.]] if lo<=hi+1e-12 else []
        low_num,low_den=self.far
        hi_num,hi_den=self.near
        roots=[0.,1.]
        for i,l in enumerate(self.low):
            # 1 >= l/survival_high_i, append phi<=1 as its own inequality.
            x=low_num[i]-l*low_den[i]
            if x[1]!=0:roots.append(-x[0]/x[1])
            for j,r in enumerate(self.high):
                coef=(r*affine_product(low_num[i],hi_den[j])
                      -l*affine_product(low_den[i],hi_num[j]))
                roots.extend(real_roots(coef))
        roots=np.unique([v for v in roots if 0<=v<=1])
        out=[]
        for a,b in zip(roots,roots[1:]):
            lo,hi=self.phi((a+b)/2)
            if lo<=hi+2e-13:out.append([a,b])
        for v in roots:
            if not any(a<=v<=b for a,b in out):
                lo,hi=self.phi(v)
                if lo<=hi+2e-13:out.append([v,v])
        return out

    def predict(self,pieces):
        c,h=self.params[2]
        if self.far is None:
            lo,hi=self.phi(0.)
            return lo*(1-c),hi
        def value(v,side):
            w=1. if side==0 else self.R
            survival=1-c*(1-v)*SCALE/((1-v)*SCALE+h*v*w)
            return self.phi(v)[side]*survival
        return [extrema(lambda v:value(v,j),pieces,j)[0] for j in (0,1)]


def extrema(fun,pieces,side,n=9):
    sign=1 if side==0 else -1
    best=(np.inf,None)
    for a,b in pieces:
        grid=np.unique(np.linspace(a,b,n))
        vals=sign*np.array([fun(v) for v in grid])
        i=np.argmin(vals)
        best=min(best,(vals[i],grid[i]))
        for i in np.flatnonzero((vals[1:-1]<vals[:-2])&(vals[1:-1]<=vals[2:]))+1:
            opt=minimize_scalar(lambda v:sign*fun(v),bounds=grid[[i-1,i+1]],method='bounded',
                                options={'xatol':2e-13})
            best=min(best,(opt.fun,opt.x))
    return sign*best[0],best[1]


def length_at(x):
    if x>=1:return np.inf
    return 50*x/(1-x)


def intervals(ok):
    xs=np.r_[np.linspace(.0001,.99,220),.999,.9999,1.]
    flags=[ok(x) for x in xs]
    roots=[brentq(lambda v:1. if ok(v) else -1.,a,b,xtol=1e-11)
           for a,b,f,g in zip(xs,xs[1:],flags,flags[1:]) if f!=g]
    bounds=[xs[0]]+roots+[1.]
    return [[a,b] for a,b in zip(bounds,bounds[1:]) if ok((a+b)/2)]


def encoded(pieces):
    return [[length_at(a),None if b==1. else length_at(b)] for a,b in pieces]


def analysis(R,alpha,obs,err,forecast):
    @lru_cache(maxsize=4096)
    def solve(x):
        model=Conditional(length_at(x),R,alpha,obs,err)
        return model,model.cuts()
    pieces=intervals(lambda x:bool(solve(x)[1]))
    data=dict(R=None if np.isinf(R) else R,alpha_per_nm=alpha,length_intervals_nm=encoded(pieces))
    if forecast and pieces:
        def prediction(x,side):
            model,p=solve(x)
            # At a numerically bisected feasibility edge move toward the interior.
            if not p:
                mid=next((a+b)/2 for a,b in pieces if a-1e-11<=x<=b+1e-11)
                return prediction(x+np.sign(mid-x)*2e-10,side)
            return model.predict(p)[side]
        data['forecast_140']=[extrema(lambda x:prediction(x,j),pieces,j,49)[0] for j in (0,1)]
    return data


def direct(L,ell,B,alpha):
    # Particle-density equation with weighted generation and direct flux integration.
    a=abs(alpha)
    def ode(z,y):
        g=np.exp(-a*(z if alpha>=0 else L-z))/exp_integral(a,L)
        return np.array([y[1],(y[0]-g)/ell**2,y[0]])
    def bc(left,right):return [ell**2*left[1]-B*left[0],right[1],left[2]]
    x=np.linspace(0,L,101)
    r=solve_bvp(ode,bc,x,np.zeros((3,len(x))),tol=2e-10)
    assert r.success
    cap,h=cap_and_length(L,ell,alpha)
    return abs(r.y[2,-1]-(1-cap/(1+h/B)))


def main():
    # First stage accepts only the two endpoint yields and their reported halfwidths.
    scenarios=[(R,a) for a in (0.,.01,-.01,.03,-.03) for R in (1.,1.1,np.inf)]
    train=[analysis(R,a,YIELD[:2],ERROR[:2],True) for R,a in scenarios]
    all_three=[analysis(R,a,YIELD,ERROR,False) for R,a in scenarios]
    needed=1-(YIELD[0]+ERROR[0])/(YIELD[1]-ERROR[1])
    lower=brentq(lambda ell:cap_and_length(60.,ell,0.)[0]-needed,1.,100.)
    ell=np.sqrt(268.9243027888446/1.15)
    min_alpha=brentq(lambda a:cap_and_length(60.,ell,a)[0]-needed,0,.3)
    # Estimate a dataset-wide finite-speed witness at a representative interior ell.
    witness=[]
    for E in (ell,40.,50.,70.,100.):
        case=Conditional(E,1.,0.,YIELD,ERROR)
        cuts=case.cuts()
        if not cuts:continue
        a,b=max(cuts,key=lambda t:t[1]-t[0]); v=(a+b)/2
        phi=np.mean(case.phi(v)); B=SCALE*(1-v)/v
        forecast=[phi*(1-c/(1+h/B)) for c,h in case.params]
        witness.append(dict(ell=E,phi=phi,S_over_k_nm=B,predicted=forecast))
    main_result=dict(length_order=LENGTH.tolist(),published_yield=YIELD.tolist(),reported_halfwidth=ERROR.tolist(),
             endpoint_predictions=train,all_three=all_three,uniform_free_S_length_lower=lower,
             D_lower_if_k_1p15=lower**2*1.15,independent_TTA_length_if_k_1p15=ell,
             min_alpha_face_for_free_S_at_TTA=min_alpha,witness=witness,
             BVP_max_error=max(direct(L,l,B,a) for L in LENGTH for l,B in ((15.,4.),(48.,65.))
                               for a in (0.,.03,-.03)))
    (RUN/'irg1-quantum-yield.json').write_text(json.dumps(main_result,indent=2,allow_nan=False)+'\n')
    print('free lower',lower,'alpha critical',min_alpha,'witness',witness)
    print([(r['R'],r['length_intervals_nm'],s.get('forecast_140')) for r,s in zip(all_three,train) if r['alpha_per_nm']==0])

if __name__=='__main__':
    main()
