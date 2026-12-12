"""Thermal Condon profiles for two displaced harmonic mode groups with common frequencies."""
import argparse
import fcntl
from hashlib import sha256
import json
from functools import lru_cache
from pathlib import Path
from research_paths import RESEARCH

import numpy as np
from scipy.special import ive, gammaln
from scipy.stats import poisson


RUN = RESEARCH / "triplet-vibronic-balance"
CM = 1.239841984332e-4
KBT = 8.617333262e-5*300
KEYS = ['S1-T1','S2-T2','S1-T2','S2-T1']
TAIL = 2e-15


@lru_cache(maxsize=8192)
def sideband(freq, reorg):
    """Integer phonon increments, thermal weights, and a two-Poisson tail bound."""
    if reorg==0:
        return np.array([0.]), np.array([1.]), 0.
    nb = 1/np.expm1(freq/KBT)
    create = reorg/freq*(nb+1.)
    remove = reorg/freq*nb
    left, right = int(poisson.isf(TAIL,remove))+1, int(poisson.isf(TAIL,create))+1
    line = np.arange(-left,right+1)
    z=2*np.sqrt(create*remove)
    bess=ive(abs(line),z)
    with np.errstate(divide='ignore'):
        logweight=np.log(bess) - (np.sqrt(create)-np.sqrt(remove))**2 + .5*line*freq/KBT
    # At very small Bessel arguments, use an explicitly summed power series for
    # those positive-probability terms that underflowed before the thermal tilt.
    for idx in np.flatnonzero(bess==0):
        k=abs(line[idx]); t=1.; total=1.
        for j in range(1,201):
            t*=z*z/(4*j*(j+k))
            total+=t
            if t<1e-17*total:break
        logweight[idx]=(k*np.log(z/2)-gammaln(k+1)+np.log(total)-create-remove
                        +.5*line[idx]*freq/KBT)
    weights=np.exp(logweight)
    tail=poisson.sf(left,remove)+poisson.sf(right,create)
    assert abs(np.sum(weights)-1.) < 2e-11
    return freq*line, weights, tail


def spectrum(gap, lam, freq_lo, freq_hi, fraction, gamma):
    a,p,_=sideband(freq_lo,float(lam*fraction))
    b,q,_=sideband(freq_hi,float(lam*(1-fraction)))
    x=a[:,None]+b
    weight=p[:,None]*q
    scale=gamma/np.pi
    return [float(scale*np.sum(weight/((g-x)**2+gamma**2))) for g in (gap,-gap)]


def channel_spec(material):
    table=json.loads((RUN/'moments.json').read_bytes())[material]
    params=[]
    windows=[]
    for k in KEYS:
        pair=table[k]
        params.append((pair['energy_gap_eV'],pair['lambda_pair_eV']))
        windows.extend([pair['inferred_density_per_eV'],table[k[3:]+'-'+k[:2]]['inferred_density_per_eV']])
    return params,np.array(windows)


def scan_block(material, fractions, low_cm, high_cm, destination):
    params,window=channel_spec(material)
    gamma=10*CM
    for n,fraction in enumerate(fractions):
        path=destination/f'{material}_{n:02}.npz'
        if path.exists():
            with np.load(path) as previous:
                assert (np.array_equal(previous['low'],low_cm) and np.array_equal(previous['high'],high_cm)
                        and previous['fraction']==fraction and np.array_equal(previous['windows'],window))
            continue
        values=np.empty((len(low_cm),len(high_cm),8))
        for i,low in enumerate(low_cm):
            for j,high in enumerate(high_cm):
                if fraction==1 and j:
                    values[i,j]=values[i,0]
                elif fraction==0 and i:
                    values[i,j]=values[0,j]
                else:
                    values[i,j]=np.ravel([spectrum(g,l,low*CM,high*CM,fraction,gamma) for g,l in params])
        tmp=path.with_suffix('.part')
        with tmp.open('wb') as f:
            np.savez_compressed(f,low=low_cm,high=high_cm,fraction=fraction,windows=window,density=values)
        tmp.replace(path)
        print(material,n+1,'/',len(fractions),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('material',choices=['DOBNA','DiKTa','DABNA-1','DQAO'])
    parser.add_argument('--pilot',action='store_true')
    args=parser.parse_args()
    if args.pilot:
        low=np.arange(50,401,50); high=np.arange(450,1751,100); fr=np.linspace(0,1,6)
        dest=RUN/'sideband-pilot'
    else:
        low=np.arange(40,401,5); high=np.arange(450,1751,10); fr=np.linspace(0,1,21)
        dest=RUN/'sideband-grid'
    signature=sha256(Path(__file__).read_bytes()+(RUN/'moments.json').read_bytes()+
                     fr.tobytes()+low.tobytes()+high.tobytes()).hexdigest()[:16]
    dest=dest/signature
    dest.mkdir(exist_ok=True,parents=True)
    with (dest/(args.material+'.lock')).open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        scan_block(args.material,fr,low,high,dest)
