"""Eliminate two amplitude variables at fixed rate pair; design a branch-specific rise test."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import csv
import json

import numpy as np
from scipy.ndimage import gaussian_filter1d

import matplotlib.pyplot as plt

from donor_window.analyze import OUT, C0, C1, average, load, observe, save
from donor_window.design import H, WINDOWS, mean_gate


def slices(obs, grid):
    """Project the exact feasible polygon onto its slow amplitude, for each grid node."""
    edges, _, lo, hi = obs
    for c in np.linspace(C0,C1,9):
        slow=average(c,edges)
        diffs=slow-average(c+grid,edges)
        for i,ks in enumerate(grid[:-1]):
            fast=grid[i+1:]
            d=diffs[i+1:]
            # w_fast lower lines / upper lines, all affine in w_slow.
            z=np.zeros((len(fast),1))
            b_lo=np.c_[z,(slow-hi)/d]
            b_hi=np.c_[z+1,(slow-lo)/d]
            m_lo=np.c_[z,-diffs[i]/d]
            m_hi=np.c_[z-1,-diffs[i]/d]
            slope=m_lo[:,:,None]-m_hi[:,None,:]
            rhs=b_hi[:,None,:]-b_lo[:,:,None]
            parallel=np.abs(slope)<1e-12
            crossing=np.divide(rhs,slope,out=np.zeros_like(rhs),where=~parallel)
            wl=np.maximum(0,np.max(np.where(slope < -1e-12,crossing,-np.inf),axis=(1,2)))
            wh=np.minimum(1,np.min(np.where(slope > 1e-12,crossing,np.inf),axis=(1,2)))
            ok=(wl<=wh) & ~np.any(parallel & (rhs < -1e-12),axis=(1,2))
            for j in np.flatnonzero(ok):
                yield [c,ks,fast[j],wl[j],wh[j]]


def branch_shape(c,k,a,grid,fwhm):
    # Probability density per initially excited member, up to common throughput.
    rate=c+k
    if np.isclose(rate,a):
        v=a*k*grid*np.exp(-a*grid)
    else:
        v=a*k*(np.exp(-a*grid)-np.exp(-rate*grid))/(rate-a)
    return gaussian_filter1d(v,fwhm*.001/(2.35482*H),mode="constant")


def outer_cells(obs):
    """Enclose every compatible rate pair, including zero and infinite endpoint limits.

    With nonnegative amplitudes, increasing either rate or the control rate
    decreases every box mean. Necessary inequalities use opposite box corners.
    """
    edges, _, low, high = obs
    cut=np.r_[0.,np.geomspace(.05,2000,401),np.inf]
    upper=average(C0,edges)
    lower=average(C1,edges)
    dmax=lower-np.vstack([average(C1+cut[1:-1],edges),np.zeros(len(low))])
    dmin=upper-average(C0+cut[:-1],edges)
    for i in range(len(cut)-1):
        j0=max(1,i)
        a=dmax[j0:]
        b=dmin[j0:]
        if not len(a): continue
        z=np.zeros((len(a),1))
        blo=np.c_[z,(lower-high)/a]
        bhi=np.c_[z+1,(upper-low)/b]
        mlo=np.c_[z,-dmax[i]/a]
        mhi=np.c_[z-1,-dmin[i]/b]
        slope=mlo[:,:,None]-mhi[:,None,:]
        rhs=bhi[:,None,:]-blo[:,:,None]
        # Tiny parallel slopes: allow their full [0,1] excursion in the comparison.
        small=np.abs(slope)<1e-12
        cross=np.divide(rhs,slope,out=np.zeros_like(rhs),where=~small)
        wl=np.maximum(0,np.max(np.where(slope < -1e-12,cross,-np.inf),axis=(1,2)))
        wh=np.minimum(1,np.min(np.where(slope > 1e-12,cross,np.inf),axis=(1,2)))
        ok=(wl<=wh+1e-12) & ~np.any(small & (rhs < -2e-12),axis=(1,2))
        for j in np.flatnonzero(ok)+j0:
            yield [cut[i],cut[i+1],cut[j],cut[j+1]]
    # Degenerate first cell for both extra rates, omitted to avoid division by zero.
    assert np.any(average(C1+cut[1],edges)[0]>high)


def main():
    tr=load()
    cal=json.loads((OUT/"calibration.json").read_text())["panels"]["R"]
    obs=observe(tr["R4","data"],cal)
    nodes=np.array(list(slices(obs,np.geomspace(.05,2000,201))))
    with (OUT/"three-rate-slices.csv").open("w") as fh:
        writer=csv.writer(fh)
        writer.writerow(["Kc","k_slow","k_fast","w_slow_min","w_slow_max"])
        writer.writerows(nodes)
    # For a fixed total of signal photons in 0–400 ns, the conditional shapes
    # cancel the unknown brightness of a single sensitizing branch.
    grid=np.arange(4451)*H
    cells=np.array(list(outer_cells(obs)))
    assert np.all(np.isfinite(cells)) and np.all(cells>0)
    # After removing the k multiplier, each causal convolved intensity is
    # monotone in (c+k); bound gate numerator and denominator separately.
    def enclosure(rates,a=1.,irf=2.):
        candidates=[]
        for k0,k1 in np.unique(rates,axis=0):
            vmax=branch_shape(C0,k0,a,grid,irf)/k0
            vmin=branch_shape(C1,k1,a,grid,irf)/k1
            dmin=mean_gate(grid,vmin,(0,.4))
            dmax=mean_gate(grid,vmax,(0,.4))
            candidates.append([[mean_gate(grid,vmin,g)/dmax,mean_gate(grid,vmax,g)/dmin] for g in WINDOWS])
        arr=np.array(candidates)
        return np.vstack([arr[:,:,0].min(axis=0), arr[:,:,1].max(axis=0)])
    a=enclosure(cells[:,:2])
    b=enclosure(cells[:,2:])
    envelopes=[]
    for j,g in enumerate(WINDOWS):
        s,f=a[:,j],b[:,j]
        gap=max(0,max(s.min(),f.min())-min(s.max(),f.max()))
        # Bound binomial variance with max p(1-p)<=1/4; include fixed 10% known flat background.
        fsignal=.9
        gap*=fsignal
        envelopes.append(dict(gate=g,slow=[min(s),max(s)],fast=[min(f),max(f)],
            gap_with_background=gap,N3=np.ceil(9*.25/gap**2) if gap>0 else None))
    fig,ax=plt.subplots(figsize=(7.8,3.7),layout="constrained")
    for label,data,offset,color in [("Only slow branch feeds red",a,-.11,"#c47b32"),("Only fast branch feeds red",b,.11,"#366e89")]:
        x=np.arange(3)+offset
        ax.errorbar(x,100*data.mean(axis=0),yerr=50*(data[1]-data[0]),fmt="o",capsize=6,label=label,color=color)
    ax.set(xticks=range(3),xticklabels=["0–40","80–120","360–400"],xlabel="Acceptor gate (ns)",
           ylabel="Sensitized photons in gate / 0–400 ns (%)",title="Same donor curve, different sensitizing branch • red 4% + green 4%")
    ax.legend(fontsize=8)
    ax.text(.01,.02,"Bounds from Fig. 31a reading envelope; τA = 1 µs, IRF FWHM = 2 ns",transform=ax.transAxes,fontsize=8)
    ax.set_ylim(0,max(100*b.max(),100*a.max())*1.3)
    fig.savefig(OUT/"branches.png",dpi=180)
    sensitivity=[]
    for ka,width in ((.5,2.),(2.,2.),(1.,10.),(1.,30.)):
        sband=enclosure(cells[:,:2],ka,width)
        fband=enclosure(cells[:,2:],ka,width)
        gap=.9*max(0,fband[0,0]-sband[1,0])
        sensitivity.append(dict(ka=ka,IRF_ns=width,gap=gap,N3=np.ceil(2.25/gap**2) if gap else None))
    save("channels.json",dict(sensitivity=sensitivity,outer_rate_bounds=[cells[:,0].min(),cells[:,1].max(),cells[:,2].min(),cells[:,3].max()],
         outer_cells=len(cells), grid_nodes=len(nodes),ks=[min(nodes[:,1]),max(nodes[:,1])],
         kf=[min(nodes[:,2]),max(nodes[:,2])],ws=[min(nodes[:,3]),max(nodes[:,4])],
         windows=envelopes))
    

if __name__=="__main__":
    main()
