"""Finite local-loss witnesses at zero diffusion and transfer to tabulated emission weights."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.integrate import quad
from scipy.linalg import solve_banded
from scipy.optimize import brentq, linprog
from scipy.sparse import diags

from .lateral_sheet import depth_inputs
from .two_pump_envelope import Envelope
from .pulse_ratio import PAIR
from .same_film import RUN,DETECT,direct,field,intensity


def zero_witness(L):
    obs=np.array([direct(L,ch,20.,5.)[2] for ch in PAIR])
    env=Envelope(L,0.)
    cuts=[brentq(lambda dead:env.dead_loss(dead,far)[0]-obs[0],0.,L)
          for far in (False,True)]
    vals=[env.dead_loss(cut,far)[1] for cut,far in zip(cuts,(False,True))]
    frac=(obs[1]-vals[1])/(vals[0]-vals[1])
    assert 0<frac<1 and sum(cuts)<L
    qleft=frac/(1-frac);qright=(1-frac)/frac
    loss=[]
    for ch in PAIR:
        g=field(L,ch);c=field(L,DETECT)
        def local(z):return intensity(g,z)*intensity(c,z)
        total=quad(local,0,L)[0]
        term=(qleft/(1+qleft)*quad(local,0,cuts[0])[0]
              +qright/(1+qright)*quad(local,L-cuts[1],L)[0])/total
        loss.append(term)
    np.testing.assert_allclose(loss,obs,rtol=0,atol=1e-10)
    return dict(L=L,cuts_from_either_end=cuts,rates=[qleft,qright],loss=loss)


def archived(D,n,observed=None):
    x=np.linspace(0,10,n);dx=x[1]-x[0]
    z,k,c,_=depth_inputs(4*n)
    k,c=np.interp(x,z,k),np.interp(x,z,c)
    G=np.array([intensity(field(10,ch),x) for ch in PAIR])
    w=np.full(n,dx);w[[0,-1]]/=2
    off=np.full(n-1,-D/dx);diag=k*w+2*D/dx;diag[[0,-1]]-=D/dx
    band=np.zeros((3,n));band[0,1:]=band[2,:-1]=off;band[1]=diag
    norm=G@(w*solve_banded((1,1),band,w*c))
    if observed is None:
        band[1,0]+=5.
        return 1-G@(w*solve_banded((1,1),band,w*c))/norm
    stiffness=diags([off,diag,off],[-1,0,1],format='csc')
    sensors=G*w/norm[:,None]
    values=[]
    for sign in (-1.,1.):
        model=linprog(sign*sensors[1],A_ub=stiffness,b_ub=w*c,A_eq=sensors[:1],
                      b_eq=[1-observed[0]],bounds=(0,None),method='highs')
        if not model.success:raise ArithmeticError(model.message)
        values.append(1-sign*model.fun)
    return sorted(values)


def main():
    # For unit G1,C,k and G2=2-cos(2*pi*z), the most effective absorber
    # for a fixed .2 first loss is centered; an end interval misses it.
    d=.2
    end=d-np.sin(2*np.pi*d)/(4*np.pi)
    center=d+np.sin(np.pi*d)/(2*np.pi)
    assert center>end
    transfer=[]
    for n in (129,257,513):
        obs=archived(20.,n)
        distance=lambda D:archived(D,n,obs)[1]-obs[1]
        upper=brentq(distance,15.,70.,xtol=1e-7)
        transfer.append(dict(n=n,observed=obs.tolist(),D_upper=upper,
                             at_zero=archived(0.,n,obs),at_40=archived(40.,n,obs)))
    out=dict(finite_at_D0=[zero_witness(L) for L in (5.,10.,15.)],
             nonmonotone_example=dict(d1=d,end_d2=end,center_d2=center),
             archived_k_and_broadband_at_10nm=transfer,
             note="Archive baseline on 10 nm film only. Upper is the local crossing on the scanned interval [15,70]; thickness fixed; no measured quenching data.")
    (RUN/'depth-witness.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    print(out)

if __name__=='__main__':
    main()
