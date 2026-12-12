"""Forward model for the 12 K phosphorescence band. Fit measured markers, not dashed components."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.optimize import least_squares
from theory_lab.npb_walks import CENTERS, OUT, database, read_blocks


def component_matrix(x, p, reference, wave):
    offset=p[0]
    sigmas=p[1:4]
    mats=[]
    for group in range(3):
        centers=reference[group*3:group*3+3]+offset
        if wave is None:
            f=np.exp(-.5*((x[:,None]-centers)/sigmas[group])**2)
        else:
            kernel,site_mean=wave
            z=gaussian_filter1d(kernel,sigmas[group],truncate=6,mode='constant')
            f=np.interp(x[:,None]-centers+site_mean,CENTERS,z,left=0.,right=0.)/z.max()
        mats.append(f)
    return np.column_stack(mats)


def fit_case(x,z,centers,heights,train,wave):
    def predicted(p):
        return component_matrix(x,p,centers,wave)@p[4:]
    lower=[-45,2,2,2,*([0.]*9)]
    upper=[45,75,75,75,*([50.]*9)]
    fits=[]
    for width in (5,15,23):
        init=[0,width,1.24*width,1.52*width,*heights]
        fit=least_squares(lambda p:(predicted(p)-z)[train],init,bounds=(lower,upper),
                          max_nfev=180,ftol=1e-9,xtol=1e-9)
        fits.append(fit)
    fit=min(fits,key=lambda v:v.cost)
    error=predicted(fit.x)-z
    metrics=dict(shift=fit.x[0],kernel_sigmas=fit.x[1:4].tolist(),heights=fit.x[4:].tolist(),
                 train_rms=np.sqrt(np.mean(error[train]**2)),
                 all_rms=np.sqrt(np.mean(error**2)),max_abs=np.max(abs(error)))
    if (~train).any():
        metrics["omitted_rms"]=np.sqrt(np.mean(error[~train]**2))
    return metrics


def main():
    data=json.loads((OUT/'npb-band.json').read_bytes())
    x,z=np.array(data['energy_intensity']).T
    centers=np.array([f[1]['center_meV'] for f in data['band_fits']])
    heights=[f[1]['height'] for f in data['band_fits']]
    all_channels=np.ones(len(x),bool)
    # An interleaved check and a contiguous block around the first blue shoulder.
    samples={'all':all_channels,'interleaved':np.arange(len(x))%3!=1,
             'blue_shoulder':~((x>=2320)&(x<=2355))}
    result={}
    with database() as db:
        for name in ('gaussian','nearest','shell','correlated','dexter'):
            wave=None
            result[name]={}
            if name!='gaussian':
                blocks=read_blocks(db,name,12)
                row=blocks[:,blocks[0,:,0]==105].sum(axis=(0,1))
                mu=row[2]/row[1]
                sd=np.sqrt(row[3]/row[1]-mu*mu)
                h=row[9:-1]/row[1]
                wave=(h,mu)
                result[name].update(site_mean=mu,site_sigma=sd,
                                    site_skew=np.sum((CENTERS-mu)**3*h)/sd**3)
            for label,train in samples.items():
                result[name][label]=fit_case(x,z,centers,heights,train,wave)
    (OUT/'band-models.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')


if __name__=='__main__':
    main()
