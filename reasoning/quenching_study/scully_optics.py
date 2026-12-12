"""Reconstruct the 442 nm pump in the published glass/TiO2/MDMO-PPV samples."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import minimize_scalar

from .same_film import RUN


def optics(L,oxide,angle):
    n=np.array([1.,1.3+.35j,2.53,1.53],complex)
    k=np.sqrt(n*n-np.sin(np.deg2rad(angle))**2)*2*np.pi/442
    f,b=1.+0j,0.+0j
    for j,w in ((2,oxide),(1,L),(0,0.)):
        eta=k[j+1]/k[j]
        f,b=((1+eta)*f+(1-eta)*b)/2,((1-eta)*f+(1+eta)*b)/2
        phase=np.exp(1j*k[j]*w)
        f,b=f/phase,b*phase
        if j==1:fg,bg=f,b
    # z increases away from the quencher. The physical incident unit wave
    # propagates toward decreasing z, from air to polymer to the substrate.
    return bg*np.exp(-1j*k[1]*L)/f,fg*np.exp(1j*k[1]*L)/f,k[1],abs(1/f)**2,b/f


def main():
    # Axis calibration and plateau ranges are independently read from native Fig.2.
    ys=np.array([404.5,445.5,397.5,400.5])
    read=(541.5-ys)/242.7
    oxide=[0.,50.,0.,5.]
    def values(angle):return np.array([optics(10.,w,angle)[3] for w in oxide])
    fit=minimize_scalar(lambda a:np.sum((values(a)-read)**2),bounds=(0.,60.),method='bounded')
    angles=(0.,fit.x,30.,45.)
    results=[dict(angle_deg=angle,plateau=values(angle).tolist(),
                  residual=(values(angle)-read).tolist()) for angle in angles]
    (RUN/'scully-optics.json').write_text(json.dumps(dict(plateau_read=read.tolist(),oxide_nm=oxide,
       models=results,apparent_best_angle=fit.x,notes="A single angular parameter cannot reconcile both plotted glass reference levels exactly. No PL points enter this calibration."),
       indent=2)+'\n')
    print(results)

if __name__=='__main__':
    main()
