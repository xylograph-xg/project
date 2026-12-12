"""Translate a finite two-angle variance bound into timing and photon-count requirements."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import brentq
from scipy.stats import norm

from quenching_bounds import ETL, optical_constants, pump
from .lateral_sheet import OUT, depth_inputs, point_sheet, solve_1d, solve_3d
from .lateral_moments import readouts


def pulse_accuracy():
    input_data=json.loads((OUT/"pulse-bounds.json").read_bytes())["data"]
    names=["405/45","405/0"]
    def gap(sh,ti,pr=0):
        return readouts(input_data,names,sh,ti,pr)["guaranteed_fraction"]
    cuts={}
    for name,func in (("joint",lambda x:gap(x,x)),
                      ("steady_only",lambda x:gap(x,0)),
                      ("moment_only",lambda x:gap(0,x)),
                      ("profile_with_read_error_0.0002",lambda x:gap(.0002,.0002,x))):
        cuts[name]=brentq(func,0,.02,xtol=1e-10)
    return cuts


def projected_counts(err):
    nx,nz=49,24
    box,q=point_sheet(nx,nz,64,20261201)
    z,k0,c,_=depth_inputs(nz)
    green=lambda u:solve_1d(k0,u,10/nz)
    h0=green(c)
    w0=green(h0)
    v0=green(w0)
    space=lambda u:solve_3d(k0[:,None,None]+q,u,10/nz,box/nx,20.,0.)[0]
    h=space(c)
    w=space(h)
    v=space(w)
    h,w,v=(a.mean(axis=(1,2)) for a in (h,w,v))
    nk=optical_constants()
    result=[]
    for angle in (45,0):
        p=pump(nk[405],405,angle,ETL[0],z)
        p/=p.mean()
        B0,M0,S0=(np.mean(p*a) for a in (h0,w0,2*v0))
        B,M,S=(np.mean(p*a) for a in (h,w,2*v))
        y,zeta=B/B0,M/M0
        mean0=M0/B0
        var_y=y*(1+y)
        var_z=(S/B0+zeta**2*S0/B0)/mean0**2
        cov=zeta*(1+y)
        cov_matrix=np.array([[var_y,cov],[cov,var_z]])
        assert np.linalg.eigvalsh(cov_matrix).min()>0.
        # Two channels times two ratios. Bonferroni needs no covariance assumption.
        quantile=norm.ppf(1-.05/(2*4))
        counts=(quantile/err)**2*max(var_y,var_z)
        # Relative to the baseline detector calibration: the intensity and first moment
        # both have exponentially bounded tails for every nonnegative quencher.
        k=k0.min()
        ceiling=c.max()*np.mean(p)
        def tail(t):
            decay=np.exp(-k*t)
            return (ceiling*decay/(k*B0),ceiling*decay*(1+k*t)/(k*k*M0))
        # q and unquenched tails can both move their full-window ratios. This conservative
        # bound uses measured ratios <= 1. Tail fractions are relative to the full reference.
        tmax=brentq(lambda t:2*max(tail(t))/(1-max(tail(t)))-err,
                    brentq(lambda t:max(tail(t))-.5,0,100),100)
        # For additive residual time-zero errors bounded in both acquisitions, the
        # worst-case absolute error of Z is e*(y+zeta)/(mean0-e).
        separate_delay=err*mean0/(y+zeta+err)
        common_delay=err*mean0/(abs(y-zeta)+err)
        result.append(dict(angle=angle,pl_ratio=y,time_sum_ratio=zeta,mean_reference_us=mean0,
                           mean_quenched_us=M/B,ratio_covariance_times_N0=cov_matrix.tolist(),
                           photon_N0_each=counts,photon_Nq_each=y*counts,
                           maximum_common_time_offset_ns=1000*common_delay,
                           maximum_independent_time_offset_ns=1000*separate_delay,
                           full_window_us_sufficient=tmax))
    return result

if __name__=="__main__":
    cut=pulse_accuracy()
    result=dict(crossovers=cut, scenario=dict(absolute_ratio_halfwidth=.0002,coverage=.95,
                scope="示例逐项占满误差额度，各项不能同时占满。仅计理想独立光子。",
                channels=projected_counts(.0002)))
    (OUT/"pulse-precision.json").write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")
    print(result)
