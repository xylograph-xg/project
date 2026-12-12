"""Continuous depth certificate with unknown sinks anywhere inside known optical slabs."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import linprog

from quenching_bounds import ETL, optical_constants, pump
from .lateral_sheet import DZ_DIFFUSION, OUT, depth_inputs

LENGTH = 10.


class Stack:
    def __init__(self,rates,diffusion=DZ_DIFFUSION):
        n=len(rates)
        self.k=rates
        self.step=LENGTH/n
        wave=np.sqrt(rates/diffusion)
        arg=wave*self.step
        edge=diffusion*wave/np.sinh(arg)
        diag=diffusion*wave/np.tanh(arg)
        stiffness=np.diag(np.r_[diag,0]+np.r_[0,diag])-np.diag(edge,1)-np.diag(edge,-1)
        self.green=np.linalg.solve(stiffness,np.eye(n+1))
        self.lin=np.tanh(arg/2)/wave
        # Integrals of the two homogeneous shape functions squared and multiplied.
        # Evaluate small subtractions in extended precision where the host supports it.
        d=arg.astype(np.longdouble)
        self.aa=np.asarray(self.step*(np.sinh(2*d)/(4*d)-.5)/np.sinh(d)**2,dtype=float)
        self.ab=np.asarray(.5*self.step*(np.cosh(d)-np.sinh(d)/d)/np.sinh(d)**2,dtype=float)

    def solution(self,force):
        part=force/self.k[:,None]
        loads=self.lin[:,None]*force
        nd=np.zeros((len(self.k)+1,force.shape[1]))
        nd[:-1]+=loads
        nd[1:]+=loads
        return self.green@nd,part

    def product(self,left,right):
        u,cu=left
        v,cv=right
        ul,ur=u[:-1]-cu,u[1:]-cu
        vl,vr=v[:-1]-cv,v[1:]-cv
        def weight(a,b,coeff):
            return a.T@(coeff[:,None]*b)
        return (self.step*cu.T@cv+weight(cu,vl+vr,self.lin)+weight(ul+ur,cv,self.lin)
                +weight(ul,vl,self.aa)+weight(ur,vr,self.aa)
                +weight(ul,vr,self.ab)+weight(ur,vl,self.ab))/LENGTH

    def cell_integrals(self,field):
        u,cu=field
        return (cu*self.step+self.lin[:,None]*(u[:-1]+u[1:]-2*cu))/LENGTH


def pair_maximum(ratios,lo,hi,base,v,gram):
    # Each normalized first loss weights w >= 0 with first row all ones.
    # At most two sites at an extreme point. For two sites both bands are active.
    best=-np.inf
    sites=()
    weights=()
    for amp in (np.maximum(lo[0],lo[1]/ratios),np.minimum(hi[0],hi[1]/ratios)):
        ok=((amp>=lo[0]-2e-14)&(amp<=hi[0]+2e-14)&
            (amp*ratios>=lo[1]-2e-14)&(amp*ratios<=hi[1]+2e-14))
        norm=base-2*amp*v+amp**2*gram.diagonal()
        if ok.any():
            j=np.argmax(np.where(ok,norm,-np.inf))
            if norm[j]>best:
                best,sites,weights=norm[j],(int(j),),(float(amp[j]),)
    i,j=np.triu_indices(len(ratios),k=1)
    unequal=ratios[j]!=ratios[i]
    i,j=i[unequal],j[unequal]
    denom=ratios[j]-ratios[i]
    for total in (lo[0],hi[0]):
        for second in (lo[1],hi[1]):
            wj=(second-total*ratios[i])/denom
            wi=total-wj
            ok=(wj>=-2e-13)&(wi>=-2e-13)
            norm=(base-2*(wi*v[i]+wj*v[j])+gram[i,i]*wi**2
                  +gram[j,j]*wj**2+2*wi*wj*gram[i,j])
            if ok.any():
                idx=np.argmax(np.where(ok,norm,-np.inf))
                if norm[idx]>best:
                    best,sites,weights=norm[idx],(int(i[idx]),int(j[idx])),(float(wi[idx]),float(wj[idx]))
    if not np.isfinite(best):
        raise ValueError("Infeasible continuous-data outer approximation")
    return best,sites,weights


def evaluate(slab_count,subdivisions,ratios,time_ratios,err,diffusion=DZ_DIFFUSION):
    z,k0,c,_=depth_inputs(slab_count)
    nk=optical_constants()
    p=np.array([pump(nk[405],405,a,ETL[0],z) for a in (45,0)]).T
    stack=Stack(np.repeat(k0,subdivisions),diffusion)
    def repeat(a):
        return np.repeat(a,subdivisions,axis=0)
    h=stack.solution(repeat(c[:,None]))
    pumps=stack.solution(repeat(p))
    zeros=np.zeros_like(stack.green[:-1])
    nodes=(stack.green,zeros)
    b0=(repeat(p).T@stack.cell_integrals(h))[:,0]
    m0=stack.product(pumps,h)[:,0]
    sensor=pumps[0].T/(LENGTH*b0[:,None])
    base=stack.product(h,h).item()
    v=stack.product(h,nodes).ravel()/sensor[0]
    gram=stack.product(nodes,nodes)/sensor[0,:,None]/sensor[0,None,:]
    losses=1-np.array(ratios)
    mass_upper=LENGTH*b0[0]*(losses[0]+err)/(p[:,0].min()/k0.max())
    eps=p.max(axis=0)*mass_upper*stack.step**2/(8*diffusion*LENGTH*b0)
    upper,sites,weights=pair_maximum(sensor[1]/sensor[0],losses-err-eps,losses+err,base,v,gram)
    # Integrals of G²c in the optical slabs follow by reciprocity with slab indicator sources.
    bins=stack.solution(repeat(np.eye(slab_count)))
    cap=stack.product(bins,h).ravel()
    coeff=p.T*cap[None,:]/m0[:,None]
    a=np.r_[coeff,-coeff]
    rhs=np.r_[np.array(time_ratios)+err,err-np.array(time_ratios)]
    obj=c*cap
    fit=linprog(obj,A_ub=a,b_ub=rhs,bounds=(0.,1.),method="highs")
    if not fit.success:
        raise ValueError(fit.message)
    dual=np.maximum(0,-fit.ineqlin.marginals)
    lower=-dual@rhs+np.minimum(0,obj+a.T@dual).sum()
    np.testing.assert_allclose(fit.fun,lower,rtol=1e-7)
    return dict(slab_count=slab_count,diffusion=diffusion,nodes=len(v),step=stack.step,err=err,
                continuous_loss_relaxation=eps.tolist(),mass_upper=mass_upper,
                norm_upper=upper,time_lower=lower,raw_fraction=1-upper/lower,
                lower_fraction=max(0.,1-upper/lower),sites_nm=(np.array(sites)*stack.step).tolist(),
                weights=weights,B0=b0.tolist(),M0=m0.tolist())


def main():
    data=json.loads((OUT/"pulse-bounds.json").read_bytes())
    record=next(r for r in data["results"] if r["probes"]==["405/45","405/0"])
    res=[]
    for sub in (1,2,4,8,16):
        for err in (0,.0002,.001):
            res.append(evaluate(24,sub,record["steady_ratios"],record["moment_ratios"],err))
    return res

if __name__=="__main__":
    out=main()
    (OUT/"continuum-bounds.json").write_text(json.dumps(out,indent=2)+"\n")
    for row in out:
        print(row["nodes"],row["err"],round(row["raw_fraction"],7),row["continuous_loss_relaxation"])
