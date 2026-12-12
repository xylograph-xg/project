"""Fit the published 12 K late PH and prompt spectra to an earlier mixed spectrum."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import lsq_linear, minimize_scalar

from theory_lab.npb_photon_balance import OUT
from theory_lab.npb_shift_masks import Spectra
from theory_lab.npb_step_flux import write_receipt


def fit(x,y,prompt,model,train,constant):
    def solve(shift,return_fit=False):
        pure=np.exp(-.5*((x[:,None]-shift-model.mu)/model.sigma)**2)@model.amp
        matrix=np.column_stack((pure,prompt,np.ones(len(x)))) if constant else np.c_[pure,prompt]
        lower=[0.,0.,-np.inf] if constant else [0.,0.]
        # An additive signed offset is a sensitivity case; the two spectral signals remain positive.
        sol=lsq_linear(matrix[train],y[train],bounds=(lower,np.inf),lsq_solver='exact')
        pred=matrix@sol.x
        if not return_fit:
            return np.mean((pred[train]-y[train])**2)
        red=x<=2170
        test=~train if not np.all(train) else train
        total=sum(pred)
        return dict(shift_meV=shift,coefficients=sol.x.tolist(),
                    training_rms_over_peak=np.sqrt(np.mean((pred[train]-y[train])**2))/max(y),
                    heldout_rms_over_peak=np.sqrt(np.mean((pred[test]-y[test])**2))/max(y),
                    heldout_mean_error_over_peak=np.mean(pred[test]-y[test])/max(y),
                    observed_red_fraction=sum(y[red])/sum(y),predicted_red_fraction=sum(pred[red])/total,
                    inferred_DF_fraction_among_components=sol.x[1]*sum(prompt)/(sol.x[0]*sum(pure)+sol.x[1]*sum(prompt)),
                    minimum_full_prediction=min(pred))
    mesh=np.arange(-30.,30.01,1.)
    j=np.argmin([solve(d) for d in mesh])
    res=minimize_scalar(solve,bounds=(mesh[max(0,j-1)],mesh[min(len(mesh)-1,j+1)]),method='bounded')
    return solve(res.x,True)


def run():
    ref=json.loads((OUT/'reference-spectrum.json').read_text())
    late,pr=[np.array(ref[k]) for k in ('mixed_late_eV_AU','prompt_eV_AU')]
    x=np.arange(1940.5,2360.,1.)
    y,prompt=[np.interp(x/1000,*v.T) for v in (late,pr)]
    model=Spectra()
    regions=[('all',np.ones(len(x),bool)),
             ('red_1940_2080',x>=2080),('middle_2080_2220',(x<2080)|(x>=2220)),
             ('blue_2220_2360',x<2220)]
    return dict(source_temperature_K=12,late_PH_gate_ms_at_least=100,
                mixed_delay_ms=5,prompt_gate_ns=[0,10],allowed_shift_meV=[-30.,30.],
                discrepancy_cases=[dict(heldout=name,free_signed_baseline=free,**fit(x,y,prompt,model,train,free))
                                   for name,train in regions for free in (False,True)])


if __name__=='__main__':
    write_receipt(OUT/'spectrum-transfer.json',run())
