"""Laplace occupancy of a lossy spin-vibronic trimer with independent site dephasing."""
if not __debug__:
    raise RuntimeError("Scientific checks require Python without -O or -OO")

import json

import numpy as np


def residence(ham,loss,phase,gate=0.):
    """Use column-vectorized density matrices and explicit Lindblad projectors."""
    n=len(ham); ident=np.eye(n); diag=np.diag(loss)
    lv=-1j*(np.kron(ident,ham)-np.kron(ham.T,ident))-(np.kron(ident,diag)+np.kron(diag,ident))/2
    for i,rate in enumerate(phase):
        lab=np.diag(ident[i])
        lv+=rate*(np.kron(lab,lab)-(np.kron(ident,lab)+np.kron(lab,ident))/2)
    inputs=np.array([np.diag(v).ravel(order='F') for v in ident]).T
    result=inputs.T@np.linalg.solve(gate*np.eye(n*n)-lv,inputs)
    assert np.max(abs(result.imag))<1e-10
    return result.real


def resonant_kernel(j,k,loss,phase,s):
    edges=np.array([[1.,0.],[-1.,1.],[0.,-1.]])
    rates=(np.array(loss)+phase)/2
    a,b,c=[s+rates[i]+rates[h] for i,h in [(0,1),(1,2),(0,2)]]
    w=np.array([k,-j])
    local=np.diag([a,b]); amps=np.diag([j,k])
    currents=2*amps@np.linalg.solve(local+np.outer(w,w)/c,amps)
    return np.diag(s+np.array(loss))+edges@currents@edges.T


def detuned_rates(j,k,loss,phase,gate,d12,d23):
    """Effective edges at one Laplace argument, with arbitrary consecutive energy differences."""
    broad=(np.asarray(loss)+np.asarray(phase))/2
    a=gate+broad[0]+broad[1]+1j*d12
    b=gate+broad[1]+broad[2]+1j*d23
    c=gate+broad[0]+broad[2]+1j*(d12+d23)
    denom=a*b*c+a*j*j+b*k*k
    return np.array([2*j*j*np.real((b*c+j*j-k*k)/denom),
                     2*k*k*np.real((a*c+k*k-j*j)/denom),
                     2*j*j*k*k*np.real(1/denom)])


def witness(r,i,j,k):
    return r[i,j]*r[k,k]/(r[i,k]*r[k,j])


def main():
    loss=np.array([.3,.3,.3]);phase=np.array([.7,.7,.7])
    rows=[]
    for j,k,s in [(1.,1.,0.),(1.,3.,0.),(1.,3.,1.),(1.,3.,2.),(3.,1.,0.)]:
        h=np.array([[0.,j,0.],[j,0.,k],[0.,k,0.]])
        r=residence(h,loss,phase,s)
        m=resonant_kernel(j,k,loss,phase,s)
        assert np.allclose(m@r,np.eye(3),atol=1e-12)
        edges=[-m[0,1],-m[1,2],-m[0,2]]
        W=witness(r,0,1,2)
        rows.append(dict(couplings=[j,k],s=s,edges=edges,residence=r.tolist(),W12_via3=W,
                         max_symmetric_relative_error_for_sign=(1-np.sqrt(W))/(1+np.sqrt(W)) if W<1 else None))
    # Directed classical example with an unobserved conformation fixed for each trajectory.
    # The first population model can reach the intermediary but has no exit from it to i.
    # The second allows that exit but cannot reach it from j.
    results=[]
    for a,b in [(2.,0.),(0.,2.)]:
        q=np.array([[0.,0.,b],[0.,0.,0.],[0.,a,0.]])
        gen=q-np.diag(q.sum(axis=0)+1.)
        results.append(np.linalg.inv(-gen))
    mixed=sum(results)/2
    assert mixed[0,1]==0 and mixed[0,2]*mixed[2,1]>0
    return dict(resonant_rows=rows,static_conformation_counterexample=mixed.tolist())


if __name__=='__main__':
    print(json.dumps(main(),indent=2,allow_nan=False))
