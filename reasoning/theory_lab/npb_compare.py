"""Compare retarded equilibration against gated NPB peak data in a common energy unit."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.special import ndtr
from scipy.linalg import expm
from theory_lab.npb_walks import OUT, CENTERS, database, read_blocks

TEMPS=(12,30,60,85)
GATES=(10.,30.,105.,250.)
K_B=.08617333262


def spectra_modes(hist, width, step=1., centers=CENTERS):
    band=gaussian_filter1d(np.asarray(hist,float), width/step, axis=-1, mode='constant',
                           truncate=6.)
    index=np.argmax(band,axis=-1)
    if np.any((index<1)|(index>=len(centers)-1)):
        raise ValueError('peak at edge')
    y0=np.take_along_axis(band,(index-1)[...,None],axis=-1)[...,0]
    y1=np.take_along_axis(band,index[...,None],axis=-1)[...,0]
    y2=np.take_along_axis(band,(index+1)[...,None],axis=-1)[...,0]
    return centers[index]+.5*step*(y0-y2)/(y0-2*y1+y2)


def observed():
    raw=json.loads((OUT/'npb-peaks.json').read_bytes())
    result={}
    for temp in TEMPS:
        for gate in GATES:
            ys=[r['peak_meV'] for r in raw if r['temp']==temp
                and abs(np.log10(r['t_ms']/gate))<=.10]
            if ys:
                result[temp,gate]=dict(count=len(ys),peak=np.median(ys),lo=min(ys),hi=max(ys))
    return result


def annealed(step, temperature, times):
    # Poisson proposals from the Gaussian DOS, each accepted by its MA factor.
    energy=np.arange(-350,220+step, step,dtype=float)
    g=ndtr((energy+step/2)/43)-ndtr((energy-step/2)/43)
    g/=g.sum()
    delta=energy[:,None]-energy[None,:]
    gen=g[:,None]*np.exp(-np.maximum(0,delta)/(K_B*temperature))
    gen-=np.diag(gen.sum(axis=0))
    tick=.05  # ms, exact integer submultiple of all sampled gates
    base=expm(gen*tick/(257e-6))
    states=[]
    for t in times:
        n=round(t/tick)
        state=np.linalg.matrix_power(base,n) @ g
        if abs(state.sum()-1)>3e-8 or np.min(state)<-1e-11:
            raise ValueError('annealed probability mass')
        states.append(state)
    return energy,np.array(states)


def compare(bootstrap=120, models=('nearest','shell','correlated','dexter')):
    obs=observed()
    data={'observed':[dict(T=t,t_ms=g,**v) for (t,g),v in obs.items()], 'models':{}}
    rng=np.random.default_rng(128)
    with database() as db:
        for model in models:
            blocks={t:read_blocks(db,model,t) for t in TEMPS}
            n=min(map(len,blocks.values()))
            if n<3:continue
            times=blocks[12][0,:,0]
            bins=[np.where(times==g)[0][0] for g in GATES]
            weights=rng.multinomial(n,np.ones(n)/n,size=bootstrap)
            weights=np.vstack([np.ones(n),weights])
            peaks={}
            for t,b in blocks.items():
                h=b[:n,bins,9:-1]
                pooled=np.einsum('rb,bge->rge',weights,h,optimize=True)
                for width in (5.,10.,20.):
                    peaks[t,width]=spectra_modes(pooled,width)
            rows=[]
            for t in TEMPS[1:]:
                for width in (5.,10.,20.):
                    contrast=peaks[12,width]-peaks[t,width]
                    for col,g in enumerate(GATES):
                        q=np.quantile(contrast[1:,col],[.025,.975])
                        rows.append(dict(T=t,t_ms=g,width=width,delta=contrast[0,col],
                                         mc_interval=q.tolist()))
            data['models'][model]=dict(blocks=n, paths=int(blocks[12][0,0,1]*n), contrasts=rows)
    return data


def threshold_check():
    # Full finite-state generators, unrelated to the proof by shared uniform clocks.
    states=np.array([-4.,-2.,-1.,1.])
    dos=np.array([.02,.12,.36,.5])
    initial=np.array([0.,0.,0.,1.])
    def snapshot(beta,clock):
        delta=states[:,None]-states[None,:]
        gen=dos[:,None]*np.exp(-beta*np.maximum(delta,0))
        gen-=np.diag(gen.sum(axis=0))
        return np.cumsum(expm(clock*gen)@initial)
    cold=snapshot(2., 2.)
    hot=snapshot(1., 2.)
    faster=snapshot(1., 7.)
    increase=faster-cold
    ceiling=-np.expm1(-5.*np.cumsum(dos))
    assert np.all(hot-cold<1e-12)
    assert max(increase)>.15 and np.all(increase-ceiling<1e-12)
    need=-np.log1p(-np.maximum(0.,increase))/np.cumsum(dos)
    return dict(thresholds=states.tolist(), cold=cold.tolist(), hot=hot.tolist(),
                faster=faster.tolist(), cdf_excess=increase.tolist(), ceiling=ceiling.tolist(),
                minimum_extra_exposure=need.tolist(), true_extra=5.)



def annealed_check():
    out={}
    for step in (2.,1.):
        for t in TEMPS:
            x,state=annealed(step,t,GATES)
            out[str((step,t))]=dict(peak=spectra_modes(state,10.,step,x).tolist(),
                                    mean=(state@x).tolist())
    return out


if __name__=='__main__':
    data=compare()
    (OUT/'temperature-check.json').write_text(json.dumps(data,indent=2)+'\n')
    for model,v in data['models'].items():
        print(model, v['paths'],[(r['T'],round(r['delta'],1),np.round(r['mc_interval'],1))
                               for r in v['contrasts'] if r['width']==10 and r['t_ms']==105])
    for name,result in (("annealed",annealed_check()),("clock-order",threshold_check())):
        (OUT/(name+".json")).write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
