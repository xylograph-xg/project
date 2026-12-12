"""Exact finite example and independent time-domain checks of the lateral variance test."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.integrate import quad
from scipy.linalg import eigh
import sympy as sp

from .lateral_sheet import OUT


def symbolic():
    s,k,u,v,g,c=sp.symbols("s k u v g c", real=True)
    a=s+k+u
    h=sp.Matrix([[a+v+g,-g],[-g,a-v+g]]).inv()*sp.Matrix([c,c])
    avg=sum(h)/2
    qeff=((u+v)*h[0]+(u-v)*h[1])/(2*avg)
    moment=h.dot(h)/2
    variance=moment-avg**2
    exact={name:sp.factor(eq) for name,eq in {
        "effective_rate_error":qeff-(u-v**2/(a+2*g)),
        "variance_fraction_error":variance/moment-v**2/((a+2*g)**2+v**2),
        "time_derivative_error":-sp.diff(c*avg,s)-moment,
        "weighted_derivative_error":avg**2*sp.diff(qeff,s)-variance}.items()}
    if any(exact.values()):
        raise ValueError(exact)
    return {key:str(val) for key,val in exact.items()}


def grid(rate,depth,lateral):
    nz,nx=rate.shape
    lapz=np.diff(np.eye(nz),axis=0)
    # In the two-site example lateral is the single edge jump rate.
    lapx=np.diff(np.eye(nx),axis=0)
    return (np.kron(depth*lapz.T@lapz,np.eye(nx))+
            np.kron(np.eye(nz),lateral*lapx.T@lapx)+np.diag(rate.ravel()))


def inspect(q,c,k0,depth,lateral,s):
    nz,nx=q.shape
    hmat=grid(q+k0[:,None],depth,lateral)
    det=np.repeat(c,nx)
    h=np.linalg.solve(hmat+s*np.eye(q.size),det)
    w=np.linalg.solve(hmat+s*np.eye(q.size),h)
    hm,wm=h.reshape(q.shape).mean(axis=1),w.reshape(q.shape).mean(axis=1)
    source=(q*h.reshape(q.shape)).mean(axis=1)
    eff=source/hm
    deriv=(-(q*w.reshape(q.shape)).mean(axis=1)+eff*wm)/hm
    v=np.mean((h.reshape(q.shape)-hm[:,None])**2)
    np.testing.assert_allclose(np.mean(hm**2*deriv),v,atol=2e-14)
    lam,modes=eigh(hmat)
    weights=(modes.T@det)**2/q.size
    pulse=lambda t: weights@np.exp(-lam*t)
    m=quad(lambda t:t*np.exp(-s*t)*pulse(t),0,np.inf,epsabs=1e-12)[0]
    np.testing.assert_allclose(m, h@h/q.size, rtol=2e-12)
    return dict(q=q.tolist(),k0=k0.tolist(),detector=c.tolist(),depth=depth,lateral=lateral,
                s=s,qeff=eff.tolist(),derivative=deriv.tolist(),weighted_derivative=v,
                temporal_quadrature=m,direct_norm=np.mean(h*h))


def main():
    # Seek an explicit depth-local sign failure. Order of the enumeration is fixed.
    for qlow in (1.,2.,3.):
        q=np.array([[qlow,0.],[0.,12.]])
        out=inspect(q,np.ones(2),np.ones(2),4.,1.,0.)
        if min(out["derivative"])<0:
            break
    else:
        raise RuntimeError("Counterexample not reproduced")
    flat=inspect(np.array([[1.,1.],[0.,0.]]),np.ones(2),np.ones(2),4.,1.,0.)
    assert flat["weighted_derivative"]<1e-25
    one_way=sp.Matrix([[sp.Rational(1,2),sp.Rational(1,2)],[0,1]])
    c=sp.Matrix([2,1])
    h=one_way*c
    spurious=(c.dot(one_way*h)-h.dot(h))/2
    assert spurious==sp.Rational(1,8)
    return dict(symbolic=symbolic(),local_sign_counterexample=out,uniform_control=flat,
                nonreversible_false_positive=str(spurious))

if __name__=="__main__":
    result=main()
    (OUT/"exact-checks.json").write_text(json.dumps(result,indent=2)+"\n")
    print(result)
