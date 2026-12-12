"""Adversarial adjacent-layer generation with separate transfer yields by wavelength."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import itertools
import json
import numpy as np
from scipy.optimize import brentq
from quenching_bounds import Film, ETL, OUT, optical_constants, pump

def channels(film,nm,angle):
    nk=optical_constants()[nm]
    eml=pump(nk,nm,angle,ETL[0],film.x)
    left=np.linspace(0,20,401)
    right=np.linspace(0,ETL[0],1001)
    adj=[np.trapezoid(pump(nk,nm,angle,ETL[0],x,layer),x)
         for x,layer in [(left,4),(right,6)]]
    basis=np.zeros((3,len(film.x)))
    basis[0]=eml
    basis[1,0]=adj[0]/film.w[0]
    basis[2,-1]=adj[1]/film.w[-1]
    return basis,np.array(adj)/(eml@film.w)

def region_bounds(film,reference,test,eff,err):
    vertices=np.array([(1,l,r) for l,r in itertools.product((0,eff),repeat=2)])
    b0=film.sensors(vertices@reference)
    b1=film.sensors(vertices@test)
    s0,s1=b0@film.green,b1@film.green
    ratios=s1[:,None,:]/s0[None,:,:]
    cap=s0*film.h0/film.green.diagonal()
    # Linear-fractional coordinate extrema occur at endpoint yields.
    # Confirm all potential single-site optimizers have adequate reference capacity.
    output={}
    for label,keep in [('near',film.x<=2),('far',film.x>=8)]:
        rv=ratios[:,:,keep]
        for pick in [np.argmin,np.argmax]:
            _,i,j=np.unravel_index(pick(rv),rv.shape)
            assert cap[i,keep][j] > .267+err
        output[label]=[(.267-err)*rv.min()-err,(.267+err)*rv.max()+err]
    return output

def main():
    f=Film()
    ref,r0=channels(f,405,45)
    test,r1=channels(f,365,0)
    result=dict(model='relative transfer yield from each absorbed adjacent-layer photon, bounded independently from zero to beta at each wavelength', adjacent_to_eml_405=r0.tolist(),adjacent_to_eml_365=r1.tolist(),cases=[])
    for err in (0.,.005,.011):
        def gap(eff):
            r=region_bounds(f,ref,test,eff,err)
            return r['far'][0]-r['near'][1]
        threshold=brentq(gap,0,1) if gap(0)>0 and gap(1)<0 else None
        result['cases'].append(dict(error=err,threshold=threshold,intervals={str(e):region_bounds(f,ref,test,e,err) for e in (0,.01,.1,1.)}))
    return result
if __name__=='__main__':
    out=main()
    (OUT/'secondary_generation.json').write_text(json.dumps(out,indent=2)+'\n')
    print(out)
