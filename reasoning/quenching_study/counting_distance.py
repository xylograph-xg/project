"""Uniform sufficient count bound and a hard pair for conditional two-model discrimination."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import differential_evolution

from .same_film import RUN
from .thickness_certificate import cover,inverse,loss,real
from .thickness_discrimination import Design
from .thickness_optics import RUN as INPUT


def binomial(d):return (1-d)/(2-d)
def from_p(p):return (1-2*p)/(1-p)


def certified_contact(R0,gamma,anchor):
    e=real('.001');R=real(R0);g=real(gamma)
    def anchored(D):
        return inverse(D,10,1,anchor+e)/R,inverse(D,10,-1,anchor-e)
    al,ah=anchored(20);bl,bh=anchored(40)
    def constraints(u):
        low=[bl];high=[bh]
        for L in (5,15):
            x=loss(20,L,1,R*u)-e
            y=loss(20,L,-1,u)+e
            left=from_p(binomial(x)+g)-e
            right=from_p(binomial(y)-g)+e
            low.append(inverse(40,L,1,right)/R)
            high.append(inverse(40,L,-1,left))
        return low,high
    if R0==1 and float((ah-al).b)<1e-16:raise ArithmeticError("Need adapt for exact anchor")
    stack=[cover(al,ah)]
    checked=0
    while stack:
        u=stack.pop()
        lower,upper=constraints(u)
        checked+=1
        if max(x.a for x in lower)>min(x.b for x in upper):continue
        mid=(u.a+u.b)/2
        low,high=constraints(mid)
        if max(v.b for v in low)<min(v.a for v in high) and mid>al.b and mid<ah.a:
            return True,checked
        if u.delta<real('1e-22'):raise ArithmeticError("Near contact, increase separation")
        stack.extend([cover(u.a,mid),cover(mid,u.b)])
    return False,checked


def closest(R,objective):
    design=Design([10.,5.,15.],.1,.001,31)
    base=design.films[0]
    band=np.array([design.anchor-.001,design.anchor+.001])
    boxes=[base.window(i,band,R) for i in (0,1)]
    def select(u):
        ys=[[design.anchor],[design.anchor]]
        for f in design.films[1:]:
            a=f.intensity_bounds(0,u[0],R)+[-.001,.001]
            b=f.intensity_bounds(1,u[1],R)+[-.001,.001]
            lo,hi=max(a[0],b[0]),min(a[1],b[1])
            center=(lo+hi)/2
            for row,span in zip(ys,(a,b)):
                row.append(np.clip(center,*span))
        return np.array(ys)
    def distance(u):
        ps=binomial(select(u))
        if objective=='max_abs_p':
            return max(abs(ps[0]-ps[1]))
        theta=np.arcsin(np.sqrt(ps))
        return -np.sum(np.log1p(-2*np.sin((theta[0]-theta[1])/2)**2))
    opt=differential_evolution(distance,boxes,seed=20261201,popsize=10,tol=1e-9,atol=1e-20,polish=True)
    ys=select(opt.x)
    witnesses=[]
    for i in (0,1):
        rows=[]
        for y,f in zip(ys[i],design.films):
            true=np.clip(y,*f.intensity_bounds(i,opt.x[i],R))
            rows.append(dict(expected_measured=y,readout_bias=y-true,**f.realize(i,opt.x[i],R,true)))
        witnesses.append(rows)
    return dict(score=opt.fun,windows=opt.x.tolist(),signals=ys.tolist(),witness=witnesses)


def main():
    anchor=real(json.loads((INPUT/'profiles.json').read_bytes())['loss'][1])
    rows=[]
    for R in (1.,1.01,1.025,1.0330,1.05,1.1):
        best=closest(R,'max_abs_p')
        hard=closest(R,'affinity')
        gamma=best['score']
        if gamma>1e-12:
            # Two rational decimal points, then directed interval arithmetic to
            # verify separation below and a common pair above the threshold.
            lo=f'{gamma*.998:.14f}';hi=f'{gamma*1.002:.14f}'
            out,n1=certified_contact(R,lo,anchor)
            inside,n2=certified_contact(R,hi,anchor)
            if out or not inside:raise ArithmeticError((R,gamma,out,inside))
            upper_n=2*np.log(4/.05)/float(lo)**2
            lower_n=-np.log(1-.9**2)/(2*hard['score'])
        else:
            # R>1.06 uses the 1.05 overlap pair by nesting.
            n1=n2=0;lo=hi='0';upper_n=lower_n=None
        rows.append(dict(R=R,delta_p_interval=[lo,hi],classified_boxes=[n1,n2],
                         necessary_N_each=lower_n,sufficient_N_each=upper_n,closest=best,hard=hard))
        print(R,gamma,lower_n,upper_n,flush=True)
    (RUN/'counting-distance.json').write_text(json.dumps(dict(order=[10,5,15],e=.001,rows=rows),
                                             indent=2,allow_nan=False)+'\n')

if __name__=='__main__':
    main()
