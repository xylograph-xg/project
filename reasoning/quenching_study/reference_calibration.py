"""Prospective two-D discrimination including unequal thicknesses of physical reference films."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from functools import lru_cache

import numpy as np
from scipy.optimize import brentq

from .paired_thickness import Pair
from .same_film import RUN
from .thickness_discrimination import Design
from .thickness_optics import RUN as INPUT


class Readout:
    def __init__(self,L,delta,cal,eta):
        self.L,self.eta=L,eta
        self.film=Pair(L,.1,delta,cal,43)
        self.parts=[self.film.evaluate(D) for D in (20.,40.)]

    def intensity_bounds(self,hypothesis,u,R):
        # Includes photometric gain uncertainty but not the additional absolute error.
        rho,a,h=self.parts[hypothesis]
        signal_lo=min(1-(1+self.eta)*rho*(1-a/(R*u+h)))
        signal_hi=max(1-(1-self.eta)*rho*(1-a/(u+h)))
        return np.array([signal_lo,signal_hi])

    def window(self,hypothesis,obs,R):
        rho,a,h=self.parts[hypothesis]
        largest=(1+self.eta)*rho
        smallest=(1-self.eta)*rho
        lo=(largest*a/(obs[1]-1+largest)-h).min()/R
        hi=(smallest*a/(obs[0]-1+smallest)-h).max()
        return np.array([max(0.,lo),hi])


    def realize(self,hypothesis,u,R,target):
        D=(20.,40.)[hypothesis]
        rho,a,h=self.parts[hypothesis]
        i=np.argmin(1-(1+self.eta)*rho*(1-a/(R*u+h)))
        j=np.argmax(1-(1-self.eta)*rho*(1-a/(u+h)))
        end1=np.array([self.film.q[i],self.film.r[i],R*u,1+self.eta])
        end2=np.array([self.film.q[j],self.film.r[j],u,1-self.eta])
        def point(f):
            q,r,v,g=(1-f)*end1+f*end2
            y=1-g*(1-self.film.direct_read(D,1/v,q,r))
            return dict(Lq=q,Lref=r,S=1/v,relative_gain=g,d=y)
        left,right=point(0.),point(1.)
        if abs(target-left['d'])<4e-9:return left
        if abs(target-right['d'])<4e-9:return right
        return point(brentq(lambda f:point(f)['d']-target,0.,1.))


class FullDesign(Design):
    def __init__(self,delta,cal,eta,e):
        self.films=[Readout(L,delta,cal,eta) for L in (10.,5.,15.)]
        self.error=e
        self.anchor=json.loads((INPUT/'profiles.json').read_bytes())['loss'][1]


def main():
    rows=[]
    for cal in ('incident','absorbed'):
        for e in (0.,.001):
            for delta in (0.,.02,.05,.10,.20):
                for eta in (0.,.0005,.001,.002):
                    R=FullDesign(delta,cal,eta,e).threshold()
                    rows.append(dict(calibration=cal,delta=delta,e=e,eta=eta,R=R))
    contact=[]
    for cal in ('incident','absorbed'):
        for R in (1.,1.025,1.05):
            for e in (0.,.001):
                for v in ('delta','eta'):
                    xmax=.20 if v=='delta' else .015
                    def fun(x):
                        return FullDesign(x if v=='delta' else 0.,cal,x if v=='eta' else 0.,e).profile(R)
                    if fun(0)<=0:crit=0.
                    elif fun(xmax)>0:crit=None
                    else:crit=brentq(fun,0.,xmax,xtol=1e-11)
                    row=dict(calibration=cal,e=e,R=R,variable=v,critical=crit,tested_to=xmax)
                    if R==1. and e==.001 and crit is not None:
                        x=crit+1e-8
                        design=FullDesign(x if v=='delta' else 0.,cal,x if v=='eta' else 0.,e)
                        row['witness']=design.profile(R,True)
                    contact.append(row)
    file=RUN/'reference-calibration.json'
    file.write_text(json.dumps(dict(cases=rows,first_contact=contact),indent=2,allow_nan=False)+'\n')
    print([r for r in contact if r['e']==.001 and r['R']==1.])

if __name__=='__main__':
    main()
