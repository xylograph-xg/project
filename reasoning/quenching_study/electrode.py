"""Separate geometric displacement, induced charge centroid and hole injection."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import linprog
from scipy.integrate import quad

from quenching_bounds import ETL
from quenching_charge import SHEETS
from . import RUN
from .voltage_test import OUT as VOLTAGE, area, feasibility, robust_triple

OUT=RUN.parent/"quench-electrode"
EPS0=8.8541878128e-12


def induced_charge_check():
    # Normalized length, voltage and permittivity. Interface conductances and 3 interior
    # charges are arbitrary; boundary reactions from the discrete Poisson solve are independent.
    widths=np.array([.15,.25,.21,.39])
    permittivities=np.array([3.1,2.6,3.5,2.8])
    resistance=widths/permittivities
    a=np.diff(np.eye(len(widths)+1),axis=0)
    stiffness=a.T@np.diag(1/resistance)@a
    voltage=1.7
    rho=np.array([.2,.5,.3])
    v=np.r_[voltage,np.linalg.solve(stiffness[1:-1,1:-1],rho-stiffness[1:-1,0]*voltage),0.]
    qa,qc=(stiffness@v)[[0,-1]]
    w=np.cumsum(resistance)[:-1]/resistance.sum()
    cap_v=voltage/resistance.sum()
    np.testing.assert_allclose([qa,qc],[cap_v-(1-w)@rho,-cap_v-w@rho],atol=2e-14)
    return dict(electrodes=[qa,qc],weighted_charge=w@rho,charge_balance=qa+qc+rho.sum())


def laplace_witness(x,data):
    # Completely monotone model with an unconstrained nonnegative lifetime exposure law.
    # The mixture is a wider class than constant-rate Markov diffusion in the archived film.
    grid=np.r_[0,np.geomspace(.005,200,201)]
    basis=np.exp(-x[:,None]*grid)
    lo=np.array([r["low"] for r in data])
    hi=np.array([min(1.,r["high"] or 1.) for r in data])
    constraints=np.r_[np.c_[basis,-np.ones(len(x))],np.c_[-basis,-np.ones(len(x))],
                      np.r_[np.ones(len(grid)),0][None,:]]
    limits=np.r_[hi,-lo,1.]
    opt=linprog(np.r_[np.zeros(len(grid)),1],A_ub=constraints,b_ub=limits,bounds=(0.,None),method="highs")
    if not opt.success:
        raise ValueError(opt.message)
    active=opt.x[:-1]>1e-8
    return dict(extra_PL_halfwidth=opt.fun,exposures=grid[active].tolist(),
                weights=opt.x[:-1][active].tolist(),fitted=(basis@opt.x[:-1]).tolist())


def main():
    trace=json.loads((VOLTAGE/"voltage-traces.json").read_bytes())
    current=np.array(trace["current"])
    data=trace["pl"]
    htl,eml,etl=20.,10.,ETL[0]
    length=htl+eml+etl
    baseline=EPS0*3/(length*1e-9)*1e5 # F/m² -> nF/cm², then at 1 V/s -> nA/cm².
    windows=[(-2.2,-1.8),(-.4,0.),(1.8,2.2)]
    groups=[]
    for a,b in windows:
        j=area(current,a,b)/(b-a)
        w=1-baseline/j
        groups.append(dict(volts=[a,b],current=j.tolist(),effective_position_from_anode_nm=(w*length).tolist(),
                           epsilon_r_for_all_increment_in_EML=[j[0]*(etl*1e-9)/EPS0/1e5,
                                                               j[1]*((etl+eml)*1e-9)/EPS0/1e5]))
    rows=[next(r for r in data if r["V"]==v) for v in (-2.2,-.2,2.2)]
    inc=np.array([area(current,a["V"],b["V"]).mean()-baseline*(b["V"]-a["V"])
                 for a,b in zip(data,data[1:])])
    x=np.r_[0,np.cumsum(inc)]
    x/=x[-1]
    examples=[]
    for test in json.loads((RUN/"nonlocal.json").read_bytes()):
        gap=test["sheet_offset_nm"]
        cloud_mean=quad(lambda z:z/(z+gap)**4,0,eml)[0]/quad(lambda z:1/(z+gap)**4,0,eml)[0]
        wcloud=(htl+cloud_mean)/length
        wsheet=(htl-gap)/length
        charge_nC=SHEETS[0]*160.2176634
        examples.append(dict(gap_nm=gap,cloud_mean_from_left_nm=cloud_mean,
            cloud_weight=wcloud,sheet_weight=wsheet,delta_weight=wcloud-wsheet,
            difference_nC_cm2=charge_nC*(wcloud-wsheet)))
    # Full terminal charge = newly injected holes when the anode surface charge is pinned.
    # The charge-weighted cathode distance then bounds ratios without knowing uniform epsilon.
    ratio=groups[-1]["current"][0]/groups[0]["current"][1]
    wmin,wmax=htl/length,(htl+eml)/length
    width=wmax-wmin
    geometric=(1-wmin)/(1-wmax)
    def envelope(nu,eta):
        return (1-(1-eta)*(wmin-nu*width))/(1-(1+eta)*(wmax+nu*width))
    trade=[]
    for depletion in (0.,.1,.25,.4):
        wl,wh=wmin-depletion*width,wmax+depletion*width
        eta=max(0,(ratio*(1-wh)-(1-wl))/(ratio*wh+wl))
        assert abs(envelope(depletion,eta)-ratio)<1e-12
        trade.append(dict(depleted_over_net=depletion,anode_over_terminal=eta))
    nu=(ratio*(1-wmax)-(1-wmin))/(width*(ratio+1))
    assert abs(envelope(nu,0)-ratio)<1e-12
    # Independently solve the signed two-endpoint charge budget with a common unknown
    # geometric current. Unit net charge, negative endpoint weights bounded by nu.
    # Unknowns are early and late deep-end weights, common scale c, and nu.
    je=groups[0]["current"][1]
    jl=groups[-1]["current"][0]
    opt=linprog([0,0,0,1],A_eq=[[width,0,1/je,0],[0,width,1/jl,0]],
                b_eq=[1-wmin]*2,A_ub=[[-1,0,0,-1],[1,0,0,-1],[0,-1,0,-1],[0,1,0,-1]],
                b_ub=[0,1,0,1],bounds=[(None,None),(None,None),(0,None),(0,None)],method="highs")
    assert opt.success and abs(opt.fun-nu)<1e-12
    bounds=dict(observed_ratio_lower=ratio,allowed_ratio=geometric,
                required_eps_ETL_over_EML=(ratio-1)*etl/eml,
                min_depleted_over_net=nu,endpoint_witness=opt.x.tolist(),
                contact_depletion_trade=trade,required_common_relative_J_error=(ratio-geometric)/(ratio+geometric),
                late_only_parasitic_nA_cm2=jl-geometric*je)
    return dict(layer_nm=[htl,eml,etl],eps_r=3,nominal_J0=baseline,windows=groups,
                fixed_EML_J_nA_cm2=[baseline*length/(etl+eml),baseline*length/etl],
                triple=robust_triple(current,rows,baseline),
                pooled_logconvex=feasibility(current,data,baseline,1.),
                positive_laplace_witness=laplace_witness(x,data),equivalent_optical_fields=examples,
                poisson_check=induced_charge_check(),two_window_bound=bounds)

if __name__=="__main__":
    result=main()
    (OUT/"electrode.json").write_text(json.dumps(result,indent=2)+"\n")
    print(result["nominal_J0"],result["fixed_EML_J_nA_cm2"],result["windows"],
          result["positive_laplace_witness"]["extra_PL_halfwidth"],result["equivalent_optical_fields"])
