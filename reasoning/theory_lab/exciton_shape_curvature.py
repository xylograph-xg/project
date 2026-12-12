"""Sharp curvature-response bound for mixtures of broken-power-law exciton decays."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from scipy.optimize import linprog
from theory_lab.npb_walks import OUT


def derivative(p,u,w):
    m,s,h=[np.sum(w*u**j,axis=-1) for j in (1,2,3)]
    g2=p*(p+1)*s-p*p*m*m
    minus_g3=p*(p+1)*(p+2)*h-3*p*p*(p+1)*m*s+2*p**3*m**3
    return np.sqrt(p)*minus_g3/(2*g2**1.5)-1


def bound(p):
    z=max(1.,3*p/(p+2))
    v=((p+2)*np.sqrt(z)+p*(1-p)/np.sqrt(z)+p*p/z**1.5)/(2*(p+1))-1
    return v,(z+p)/(p+1)


def theory():
    rng=np.random.default_rng(138)
    u=np.exp(rng.uniform(-18,0,(60000,5)))
    w=rng.dirichlet(np.full(5,.3),size=len(u))
    result=[]
    for p in (.5,1.,1.04,2.,4.,7.,8.,10.):
        sharp,r=bound(p)
        closed=0. if p<=1 else (7-p)*np.sqrt(p*(p+2))/(3*np.sqrt(3)*(p+1))-1
        assert abs(closed-sharp)<1e-12
        val=derivative(p,u,w)
        almost=derivative(p,np.array([1e-9,1.]),np.array([1-1/r,1/r]))
        assert val.min()>=sharp-1e-10 and abs(almost-sharp)<2e-7
        # Use independently differentiated smooth two-domain intensity at t=.1.
        import decimal
        D=decimal.Decimal;decimal.getcontext().prec=65
        step=D('0.0000001');td=D('.1');pd=D(str(p));mass=D(str(1/r))
        # For upper u=1 at td choose tau=.9; set local weights at td as prescribed.
        ts=[D(10)**9-td,1-td]
        amp=[(1-mass)*(td+ts[0])**pd,mass*(td+ts[1])**pd]
        def g(x):
            return sum(a*(x+tau)**(-pd) for a,tau in zip(amp,ts)).ln()
        g2=(g(td+step)-2*g(td)+g(td-step))/step**2
        g3=(g(td+2*step)-2*g(td+step)+2*g(td-step)-g(td-2*step))/(2*step**3)
        diff=float(-pd.sqrt()*g3/(2*g2**D('1.5'))-1)
        assert abs(diff-almost)<1e-9
        result.append(dict(p=p,sharp=sharp,random_min=val.min(),witness=almost,decimal_check=diff,
                           weighted_fast_fraction=1/r,minimum_gamma_skewness=2*(1+sharp)/np.sqrt(p)))
    return result


def convex_band(series,start,stop,exponents,monotone,third=False):
    t,y=series.T
    take=(t>=start)&(t<=stop)
    t,y=t[take],y[take]
    # Variables: corrected log(t^a*DF), uniform log error, common a within the given range.
    n=len(t); ident=np.eye(n); logt=np.log(t); ones=np.ones(n); zero=np.zeros(n)
    diff=ident[1:]-ident[:-1]
    slopes=diff/np.diff(t)[:,None]
    rows=[np.column_stack([ident,-ones,-logt]),np.column_stack([-ident,-ones,logt]),
          np.column_stack([slopes[:-1]-slopes[1:],np.zeros((n-2,2))])]
    rhs=[np.log(y),-np.log(y),np.zeros(n-2)]
    if monotone:
        rows.append(np.column_stack([diff,np.zeros((n-1,2))]));rhs.append(np.zeros(n-1))
    if third:
        second=(slopes[1:]-slopes[:-1])/(t[2:]-t[:-2])[:,None]
        dec=second[1:]-second[:-1]
        dec/=np.max(abs(dec),axis=1)[:,None]
        rows.append(np.column_stack([dec,np.zeros((n-3,2))]));rhs.append(np.zeros(n-3))
    sol=linprog(np.r_[zero,1.,0.],A_ub=np.vstack(rows),b_ub=np.concatenate(rhs),
                bounds=[(None,None)]*n+[(0,None),exponents],method="highs")
    if not sol.success:raise ValueError(sol.message)
    return dict(count=n,min_symmetric_relative_error=np.tanh(sol.fun),best_a=sol.x[-1])


def repeat_check(points):
    repeats=json.loads((OUT/'npb-repeat-cold.json').read_bytes())
    ref=np.array(points['12']['time_ms_intensity'])
    out={}
    for name,series in repeats.items():
        a=np.array(series);matched=[]
        for t,z in ref:
            if not 1<=t<=300:continue
            j=int(np.argmin(abs(np.log(a[:,0]/t))))
            if abs(np.log(a[j,0]/t))<.045:
                matched.append((t,z,a[j,0],a[j,1]))
        m=np.array(matched); ratio=m[:,3]/m[:,1];norm=np.median(ratio)
        nearest=np.argsort(abs(np.log(a[:,0]/92.425)))[:2]
        out[name]=dict(total=len(a),matched=len(m),arbitrary_scale=norm,
                       median_abs_fractional_residual=np.median(abs(ratio/norm-1)),
                       worst_time_ms=m[np.argmax(abs(ratio/norm-1)),0],
                       points_nearest_92ms=a[nearest].tolist(),
                       original_92ms_sample_present=bool(min(abs(np.log(a[:,0]/92.425)))<.045),
                       data_in_1_100ms=convex_band(a,1,100,(.96,.96),True))
    return out


def bounded_rate_check(p=1.04):
    from scipy.optimize import brentq
    skew=2*(1+bound(p)[0])/np.sqrt(p)
    def lower(s,d):
        upper=s+d/2
        return skew*np.maximum(0,s-d/2)**3-3*d*upper**2-3*d*d*upper-d**3
    critical=brentq(lambda x:lower(x,1),1.,20.)
    rng=np.random.default_rng(291)
    scale=np.exp(rng.uniform(-3,3,(20000,5)))
    shift=rng.uniform(0,1,(20000,5))
    w=rng.dirichlet(np.full(5,.4),len(scale))
    def moments(u,b,weight):
        mu=p*u+b
        mid=mu-np.sum(weight*mu,axis=-1,keepdims=True)
        var=np.sum(weight*(p*u*u+mid*mid),axis=-1)
        third=np.sum(weight*(2*p*u**3+3*mid*p*u*u+mid**3),axis=-1)
        return np.sqrt(var),third
    v,third=moments(scale,shift,w)
    assert np.all(third>=lower(v,1)-1e-9)
    sd,bad=moments(np.full(2,.001),np.array([0.,1.]),np.array([.1,.9]))
    assert bad<0 and sd<critical
    return dict(p=p,sd_over_rate_span_sufficient=critical,
                threshold_per_ms_at_fractional_gate_0_1_and_tau243=critical*.1/243,
                trials=len(w),certified_fraction=np.mean(lower(v,1)>0),
                positive_rate_counterexample_skew=bad/sd**3)


if __name__=='__main__':
    points=json.loads((OUT/'npb-df-decays.json').read_bytes())
    rows=[]
    for temp in (12,85):
        for a,b in [(0.001,100),(.1,100),(1.,100),(1.,300)]:
            for ran in [(.96,.96),(.85,1.05)]:
                for mono in (False,True):
                    row=convex_band(np.array(points[str(temp)]['time_ms_intensity']),a,b,ran,mono)
                    rows.append(dict(T=temp,start_ms=a,end_ms=b,a_range=ran,monotonicity=mono,**row))
    signs=[]
    for temp in (12,85):
        dat=np.array(points[str(temp)]['time_ms_intensity'])
        for end in (25.,75.,100.):
            shapes=[convex_band(dat,1,end,(.96,.96),True,third=s)['min_symmetric_relative_error']
                    for s in (False,True)]
            signs.append(dict(T=temp,end_ms=end,order2=shapes[0],order3=shapes[1]))
    import itertools
    witnesses=[]
    for temp in (12,85):
        dat=np.array(points[str(temp)]['time_ms_intensity'])
        sub=dat[(dat[:,0]>=1)&(dat[:,0]<=100)]
        t,y=sub.T;g=np.log(y)+.96*np.log(t)
        delta,i,j,k=max((g[j]-((t[k]-t[j])*g[i]+(t[j]-t[i])*g[k])/(t[k]-t[i]),i,j,k)
                        for i,j,k in itertools.combinations(range(len(t)),3))
        witnesses.append(dict(T=temp,worst_triple=sub[[i,j,k]].tolist(),triple_error=np.tanh(delta/2),
                              ending_at_75ms=convex_band(dat,1,75,(.96,.96),True),
                              without_worst_last=convex_band(np.delete(sub,k,axis=0),1,100,(.96,.96),True)))
    (OUT/'curvature-test.json').write_text(json.dumps(dict(theory=theory(),bounded_rates=bounded_rate_check(),measured=rows,third_sign=signs,witnesses=witnesses,repeat=repeat_check(points)),
                                                    indent=2,allow_nan=False)+'\n')
