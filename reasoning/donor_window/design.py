"""Bounds independent of a chosen exponential fit and prospective count predictions."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
import matplotlib.pyplot as plt
from scipy.integrate import cumulative_trapezoid
from scipy.ndimage import gaussian_filter1d, maximum_filter1d, minimum_filter1d

from donor_window.analyze import OUT, C0, C1, CM, K, average, load, observe, save

WINDOWS = [(0.,.04),(.08,.12),(.36,.40)]
H = .0001


def possible_cells(obs, multiplier=1):
    """Outer enclosure, including the cell that reaches infinite extra rate."""
    edges,y,lo,hi=obs
    low,high=y-multiplier*(y-lo),y+multiplier*(hi-y)
    left=np.r_[0.,K]
    fast_low=np.vstack([average(C1+K,edges),np.zeros(len(y))])
    slow_low,slow_high=average(C1,edges),average(C0,edges)
    fast_high=average(C0+left,edges)
    # The lower intensity surface must reach below high, the upper above low.
    wmin=np.maximum(0,((slow_low-high)/(slow_low-fast_low)).max(axis=1))
    # k_left = 0 has a constant upper surface.
    wmax=np.ones(len(left))
    wmax[1:]=np.minimum(1,((slow_high-low)/(slow_high-fast_high[1:])).min(axis=1))
    if (slow_high<low).any(): wmax[0]=-1
    return int(np.sum(wmin<=wmax+1e-12))


def mean_gate(x,y,gate):
    t0,t1=gate
    i,j=round(t0/H),round(t1/H)
    return np.trapezoid(y[i:j+1],x[i:j+1])


def populations(x, s, c, a):
    e=np.exp(-a*x)
    return e-s+(a-c)*e*cumulative_trapezoid(s/e,x,initial=0)


def main():
    tr=load()
    nums=json.loads((OUT/"numbers.json").read_text())
    cal=json.loads((OUT/"calibration.json").read_text())["panels"]
    cert={}
    for key in nums["conditions"]:
        obs=observe(tr[key,"data"],cal[key[0]])
        cert[key]=[possible_cells(obs,tol) for tol in (1.,2.)]
    t,s=tr["R4","data"]
    x=np.arange(4451)*H
    data=np.interp(x,t,s)/s[0]
    dt=cal["R"]["stroke_pt"]/2/cal["R"]["pt_per_us"]
    fac=10**(cal["R"]["stroke_pt"]/cal["R"]["pt_per_decade"])
    n=int(np.ceil(dt/H))
    xp=np.arange(-n,len(x)+n)*H
    yp=np.interp(xp,t,s)/s[0]
    low=minimum_filter1d(yp,2*n+1)[n:-n]/fac
    high=maximum_filter1d(yp,2*n+1)[n:-n]*fac
    area_lo,area_hi=nums["conditions"]["R4"]["area_bounds"]
    bound=[1-high[-1]-C1*area_hi,1-low[-1]-C0*area_lo]
    alltime=[bound[0],1-C0*area_lo]
    result=dict(cells_at_1x_2x=cert,loss_to_T=bound,loss_all_time=alltime,
                tail_I=[low[-1],high[-1]],prospective=[],donor_gates=[])
    budget=10000
    # G is the photon count expected if all N0 excitations fully feed the
    # calibrated acceptor. Background beta is count per G per microsecond.
    beta=.05
    # Show the ambiguity for every member of the digitized full-curve band.
    for a in (.5,1.,2.):
        e=np.exp(-a*x)
        jlo=e*cumulative_trapezoid(low/e,x,initial=0)
        jhi=e*cumulative_trapezoid(high/e,x,initial=0)
        coef_low,coef_hi=a-C1,a-C0
        amin=np.maximum(0,e-high+coef_low*(jlo if coef_low>=0 else jhi))
        amax=np.maximum(0,e-low+coef_hi*(jhi if coef_hi>=0 else jlo))
        center=np.maximum(0,populations(x,data,CM,a))
        for fwhm_ns in (2.,10.,30.):
            sigma=fwhm_ns*.001/2.35482/H
            # Causal emission, time zero centred at the impulse maximum.
            curves=[a*gaussian_filter1d(v,sigma,mode="constant") for v in (amin,center,amax)]
            for gate in WINDOWS:
                slo,sc,shi=[mean_gate(x,v,gate) for v in curves]
                bg=beta*(gate[1]-gate[0])
                # Matched background calibration of equal exposure, Poisson variances add.
                z=budget*slo/np.sqrt(budget*(shi+2*bg))
                goal=9*(shi+2*bg)/slo**2
                result["prospective"].append(dict(a=a,irf_ns=fwhm_ns,gate=gate,lo=slo,central=sc,hi=shi,
                    null_counts=budget*bg,signal_counts=budget*sc,z_lower=z,G_3=goal))
    # Same-area pair, comparisons at identical excitation time and calibrated donor peak.
    pair=nums["conditions"]["R4"]["area_pair"]
    for gate in WINDOWS:
        vals=[float(((1-w)*average(CM,gate)[0,0]+w*average(CM+k,gate)[0,0])*(gate[1]-gate[0]))
              for w,k in pair]
        # Scale is counts/µs at donor time zero, independent of acceptor throughput.
        counts=np.array(vals)*budget
        b=budget*beta*(gate[1]-gate[0])
        result["donor_gates"].append(dict(gate=gate,counts=counts,background=b,
            z_pair=abs(np.diff(counts)[0])/np.sqrt(max(counts)+2*b),z_transfer_vs_loss=0))
    # Explicitly continue all area-compatible curves into future gates including common Kc.
    from donor_window.analyze import regions
    rows=regions(observe(tr["R4","data"],cal["R"]),"area")
    for row,gate in zip(result["donor_gates"],WINDOWS):
        k,wlo,whi,c=rows.T
        slow,fast=average(c,gate)[:,0],average(c+k,gate)[:,0]
        scale=budget*(gate[1]-gate[0])
        row["all_area_counts"]=[scale*np.min(slow-whi*(slow-fast)),scale*np.max(slow-wlo*(slow-fast))]
    save("design.json",result)
    fig,axes=plt.subplots(1,2,figsize=(10.6,4.1),layout="constrained")
    selected=[r for r in result["prospective"] if r["a"]==1. and r["irf_ns"]==2]
    labels=["0–40","80–120","360–400"]
    for i,r in enumerate(selected):
        axes[0].bar(i,r["central"]*budget,color=["#719493","#227e78","#6271a4"][i])
        axes[0].vlines(i,r["lo"]*budget,r["hi"]*budget,color="black",lw=2)
        eps=np.linspace(0,.38,80)
        z=budget*r["lo"]/np.sqrt(budget*(r["hi"]+.004)+(eps*budget*r["central"])**2)
        axes[1].plot(100*eps,z,label=labels[i]+" ns")
    axes[0].set(xticks=range(3),xticklabels=labels,xlabel="Gate after pulse (ns)",
                ylabel="Net sensitized photons",title="Same exposure • G = 10,000")
    axes[1].axhline(3,ls="--",color="#888")
    axes[1].set(xlabel="Calibration SD (% of nominal gate signal)",ylabel="Conservative separation (SD)",
                title="Full transfer vs pure extra loss")
    axes[1].legend(fontsize=8)
    fig.suptitle("Fig. 31a red 4% • conditional acceptor prediction • τA = 1 µs, Gaussian IRF 2 ns\nBars use donor I/I(0), lines span graphic + Kc bounds; 20 background photons/gate",fontsize=11)
    fig.savefig(OUT/"design.png",dpi=170)


if __name__=="__main__":
    main()
