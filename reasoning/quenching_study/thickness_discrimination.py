"""Two-hypothesis overlap before reading the remaining film losses."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import brentq, linprog, minimize_scalar

from .same_film import RUN
from .thickness_field import Response, direct_loss


class Film:
    def __init__(self,L,width,nodes):
        self.lengths=np.unique(np.linspace(L-width,L+width,nodes))
        response=Response(self.lengths,384)
        self.curves=[response.coefficients(D) for D in (20.,40.)]
        self.L=L

    def intensity_bounds(self,hypothesis,u,R):
        a,h=self.curves[hypothesis]
        return np.array([min(a/(R*u+h)),max(a/(u+h))])

    def window(self,hypothesis,obs,R):
        a,h=self.curves[hypothesis]
        low=min(a/obs[1]-h)/R
        high=max(a/obs[0]-h) if obs[0]>0 else np.inf
        return np.array([max(0.,low),high])

    def realize(self,hypothesis,u,R,target):
        D=(20.,40.)[hypothesis]
        a,h=self.curves[hypothesis]
        v=a/target-h
        scores=np.maximum.reduce([u-v,v-R*u,np.zeros_like(v)])
        i=scores.argmin()
        if scores[i]<1e-9:
            L=self.lengths[i]
            inv=v[i]
        else:
            # A constant window can put the solution between thickness mesh nodes.
            level=u if min(v)<=u<=max(v) else R*u
            i=np.flatnonzero((v[1:]-level)*(v[:-1]-level)<=0)[0]
            def diff(x):
                aa,hh=Response([x],384).coefficients(D)
                return float((aa/target-hh)[0]-level)
            L=brentq(diff,self.lengths[i],self.lengths[i+1])
            inv=level
        computed=direct_loss(L,D,1/inv)
        np.testing.assert_allclose(computed,target,atol=3e-9,rtol=0)
        return dict(length=L,S=1/inv,d=computed)


class Design:
    def __init__(self,lengths,width,e,nodes=11):
        self.films=[Film(l,width,nodes) for l in lengths]
        self.error=e
        self.anchor=direct_loss(10.,20.,5.)
        if lengths[0]!=10:
            raise ValueError("First film must be the measured anchor.")

    def profile(self,R,witness=False):
        e=self.error
        band=np.array([self.anchor-e,self.anchor+e])
        base=self.films[0]
        alo,ahi=base.window(0,band,R)
        blo,bhi=base.window(1,band,R)
        def intervals(u):
            rows=[(blo,bhi)]
            for f in self.films[1:]:
                observed=f.intensity_bounds(0,u,R)+np.array([-2*e,2*e])
                rows.append(f.window(1,observed,R))
            return np.array(rows)
        def gap(u):
            bounds=intervals(u)
            return max(bounds[:,0])-min(bounds[:,1])
        t=np.linspace(alo,ahi,25)
        values=np.array([gap(u) for u in t])
        best=np.argmin(values)
        ux=t[best]
        score=values[best]
        for i in np.flatnonzero((values[1:-1]<values[:-2])&(values[1:-1]<=values[2:]))+1:
            sol=minimize_scalar(gap,bounds=t[[i-1,i+1]],method='bounded',options={'xatol':3e-15})
            if sol.fun<score:
                ux,score=sol.x,sol.fun
        if not witness:return score
        vs=intervals(ux)
        uy=(max(vs[:,0])+min(vs[:,1]))/2
        out=[]
        for j,f in enumerate(self.films):
            ai=f.intensity_bounds(0,ux,R)
            bi=f.intensity_bounds(1,uy,R)
            mid=(max(ai[0],bi[0])+min(ai[1],bi[1]))/2 if j else self.anchor
            true=[np.clip(mid,*interval) for interval in (ai,bi)]
            assert max(abs(x-mid) for x in true)<=e+5e-9
            out.append(dict(nominal=f.L,common_reading=mid,D20=f.realize(0,ux,R,true[0]),
                            D40=f.realize(1,uy,R,true[1])))
        return out

    def threshold(self):
        if self.profile(1.)<=0:
            return 1.
        return brentq(self.profile,1.,2.,xtol=1e-12)

    def linear_witness(self,R):
        # Exact fixed-thickness zero-error test in reciprocal readings p_i.
        n=len(self.films)
        A=[]; b=[]
        for i,f in enumerate(self.films):
            for j in (0,1):
                a,h=[float(v[0]) for v in f.curves[j]]
                row=np.zeros(n+2)
                row[n+j]=1.
                row[i]=-a
                A.append(row);b.append(-h)
                row=-row
                row[n+j]=-R
                A.append(row);b.append(h)
        box=[(1/self.anchor,1/self.anchor)]+[(1,None)]*(n-1)+[(0,None)]*2
        return linprog(np.zeros(n+2),A_ub=A,b_ub=b,bounds=box,method='highs').success


def main():
    rows=[]
    for lengths in ([10.,5.],[10.,5.,15.]):
        for w,e in ((0.,0.),(.1,0.),(.1,.001),(.25,.001)):
            design=Design(lengths,w,e)
            R=design.threshold()
            witness=design.profile(R+2e-9,True)
            if w==0 and e==0:
                assert design.linear_witness(R+1e-5) and not design.linear_witness(R-1e-5)
            fine=Design(lengths,w,e,31).threshold()
            assert abs(fine-R)<5e-7
            rows.append(dict(lengths=lengths,width=w,e=e,R=R,refined=fine,witness=witness))
    more=[]
    for L in (7.,12.,18.,20.,25.,30.):
        more.append(dict(third=L,R=Design([10.,5.,L],.1,.001).threshold()))
    (RUN/'thickness-discrimination.json').write_text(json.dumps(dict(main=rows,exploratory=more),indent=2)+'\n')
    print([(r['lengths'],r['width'],r['e'],r['R']) for r in rows],more)

if __name__=='__main__':
    main()
