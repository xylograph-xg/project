"""Realize the support-only optimum with integer site counts and local MA hopping."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from scipy.linalg import solve_banded
from theory_lab.exciton_basin_network import KB, OUT
from theory_lab.exciton_bandwidth_bound import edge


def screened_path(mass,source,conductance,k):
    n=len(mass)
    # Eliminate left-to-right. Positive effective shunts avoid subtracting nearly equal rates.
    shunt=k*mass.copy()
    rhs=k*(source-mass)
    coeff=np.empty(n-1)
    const=np.empty(n-1)
    for i,c in enumerate(conductance):
        d=c+shunt[i]
        coeff[i]=c/d
        const[i]=rhs[i]/d
        shunt[i+1]+=coeff[i]*shunt[i]
        rhs[i+1]+=coeff[i]*rhs[i]
    f=np.empty(n)
    f[-1]=rhs[-1]/shunt[-1]
    for i in range(n-2,-1,-1):
        f[i]=const[i]+coeff[i]*f[i+1]
    return mass*f


def sample(multiplicity,hot,seed):
    bath=300.;span=160.;beta=1/(bath*KB);eps=(1/bath-1/hot)/KB
    limit,w,h,mid=edge(eps*span)
    target=np.array([w*(1-h),1-w,w*h]); energies=np.array([0.,span*mid,span])
    counts=np.rint(multiplicity*target/target[0]*np.exp(beta*energies)).astype(int)
    rng=np.random.default_rng(np.random.SeedSequence([246802,seed,multiplicity]))
    broad=rng.permutation(np.repeat(energies[[0,2]],counts[[0,2]]))
    actual=np.r_[broad,np.full(counts[1],energies[1])]
    pi=np.exp(-beta*actual);pi/=pi.sum()
    q=np.exp(-(beta-eps)*actual);q/=q.sum()
    q_b=q[:len(broad)].sum();pi_b=pi[:len(broad)].sum()
    ideal=(q_b-pi_b)*((pi[:len(broad)]@broad)/pi_b-energies[1])
    results=[]
    for eta in (1.,1e-5,1e-12):
        c=np.minimum(pi[:-1],pi[1:])
        c[len(broad)-1]*=eta
        for k in (1e-5,1e-8,1e-11):
            delta=screened_path(pi,q,c,k)
            actual_delta=delta@actual
            assert abs(delta.sum())<2e-10 and actual_delta>=-span*limit-1e-8
            if seed==0 and k==1e-5 and multiplicity==4:
                bands=np.zeros((3,len(pi)));bands[0,1:]=-c;bands[-1,:-1]=-c
                bands[1,:]=k*pi;bands[1,:-1]+=c;bands[1,1:]+=c
                check=solve_banded((1,1),bands,k*(q-pi))
                assert abs((check*pi)@actual-actual_delta)<1e-8
            results.append([eta,k,float(actual_delta)])
    return dict(counts=counts.tolist(),hot_K=hot,seed=seed,width_meV=span,limit_meV=span*limit,
                ideal_plateau_meV=float(ideal),results=results)


if __name__=='__main__':
    out=[sample(n,t,s) for n in (4,16) for t in (310.,330.,360.) for s in range(12)]
    (OUT/'physical-chain.json').write_text(json.dumps(out,allow_nan=False,separators=(',',':'))+'\n')
