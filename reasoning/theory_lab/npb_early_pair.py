"""A short analytic equivalent pair on the twelve NPB markers between 1 and 2 ms."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import numpy as np
from scipy.optimize import linprog
from scipy.special import exprel

from theory_lab.npb_photon_balance import OUT, load_series
from theory_lab.npb_step_flux import write_receipt

K=1/243
T=2.2
RATES=np.array([.20,1.50])


def basis(a,b):
    bterm=np.exp(K*(T-a))*exprel(-K*(b-a))
    df=np.exp(-RATES[None,:]*(a[:,None]-1))*exprel(-RATES[None,:]*(b-a)[:,None])
    area=(df-bterm[:,None]*np.exp(-RATES*(T-1)))/(RATES-K)
    return bterm,area.mean(axis=1),df.mean(axis=1)


def fit(leak):
    p,d=load_series(85)
    records=sorted((t,i,y) for i,v in enumerate((p,d)) for t,y in v if 1<=t<=2)
    label,which,values=np.array(records).T
    matrices=[]
    for a,b in [(label,1.1*label),(.95*label,1.05*label)]:
        bt,area,f=basis(a,b)
        is_ph=which==0
        response=np.c_[is_ph*bt,is_ph*area,np.where(is_ph,leak*f,f)]
        matrices.append(response/values[:,None])
    mat=np.vstack(matrices)
    opt=linprog([0.,0.,0.,1.],A_ub=np.c_[np.vstack((mat,-mat)),-np.ones(2*len(mat))],
                b_ub=np.r_[np.ones(len(mat)),-np.ones(len(mat))],
                bounds=[(1e-9,None)]*4,method='highs')
    if not opt.success:
        raise RuntimeError(opt.message)
    terminal,unit,amp=opt.x[:3]
    c=unit/amp
    components=np.exp(-(np.array([1.,2.])[:,None]-1)*RATES)
    hazard=components@RATES/components.sum(axis=1)
    cb=c+leak*(hazard-K)
    # A positive radiative rate and constant net loss m=2 put both yields below one.
    rad=min(K/2,c/4,min(cb)/4)
    return dict(leak=leak,terminal_PH=terminal,df_amplitude_at_1ms=amp,c= c,k_per_ms=K,
                max_error_either_gate_label=opt.fun,PH_radiative_rate_per_ms=rad,
                event_net_loss=2,constant_eta=2*rad/c,zero_leak_eta_at_1_and_2ms=(2*rad/cb).tolist(),
                shared_gate_readings=[
                    dict(label=name,maximum_error=max(abs(m@opt.x[:3]-1)),
                         nominal_ms=label.tolist(),channel=['PH' if j==0 else 'DF' for j in which],
                         observed=values.tolist(),predicted=(values*(m@opt.x[:3])).tolist())
                    for name,m in zip(('opening','centered'),matrices)])


if __name__=='__main__':
    write_receipt(OUT/'early-analytic-pair.json',dict(rates_per_ms=RATES.tolist(),terminal_ms=T,
                  equal_exponential_weights=True,pair=fit(.02),pure_constant_control=fit(0.)))
