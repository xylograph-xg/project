"""Recover bulk diffusivity and a shared surface velocity in the uniform-film limit."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.integrate import solve_bvp
from scipy.optimize import brentq

from .lateral_sheet import OUT


def loss(L,diffusion,k,velocity):
    x=np.sqrt(k/diffusion)
    return 1/(L*(x/np.tanh(L*x)+k/velocity))


def invert(L1,L2,d1,d2,k):
    contrast=1/(L1*d1)-1/(L2*d2)
    if not 0<contrast<1/L1-1/L2:
        raise ValueError("Two thicknesses give no finite positive diffusion length.")
    def rhs(x):
        return x*(1/np.tanh(x*L1)-1/np.tanh(x*L2))-contrast
    x=brentq(rhs,1e-10,80/L1,xtol=1e-14)
    intercept=1/(L1*d1)-x/np.tanh(x*L1)
    if intercept<=0:
        raise ValueError("No positive finite surface velocity.")
    return k/x**2,k/intercept


def direct(L,D,k,S):
    z=np.linspace(0,L,101)
    def ode(x,y):
        return np.array([y[1],(k*y[0]-1)/D])
    def boundaries(left,right):
        return np.array([D*left[1]-S*left[0],right[1]])
    sol=solve_bvp(ode,boundaries,z,np.zeros((2,len(z))),tol=1e-10)
    if not sol.success:
        raise ValueError(sol.message)
    return 1-k*sol.sol.antiderivative()(L)[0]/L


def main():
    inputs=[5.,10.,15.]
    k,D,S=1.,20.,5.
    observed=[direct(L,D,k,S) for L in inputs]
    a,b=invert(*inputs[:2],*observed[:2],k)
    np.testing.assert_allclose([a,b],[D,S],rtol=1e-9)
    pred=loss(inputs[2],a,k,b)
    np.testing.assert_allclose(pred,observed[2],atol=1e-11)
    # A slower D can be impossible even with a perfect sink. A faster admissible D
    # gives constructive distinct velocities at every thickness.
    other_D=40.
    other_S=[k/(1/(L*d)-np.sqrt(k/other_D)/np.tanh(L*np.sqrt(k/other_D))) for L,d in zip(inputs,observed)]
    assert all(Si>0 for Si in other_S)
    np.testing.assert_allclose([loss(L,other_D,k,Si) for L,Si in zip(inputs,other_S)],observed)
    return dict(thickness_nm=inputs,loss=observed,k=k,D_recovered=a,S_recovered=b,heldout_pred=pred,
                alternative_D=other_D,thickness_specific_velocities=other_S)

if __name__=="__main__":
    result=main()
    (OUT/"thickness-pair.json").write_text(json.dumps(result,indent=2)+"\n")
    print(result)
