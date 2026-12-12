"""Independent interval replay of the continuous OQAO parameter box (mpmath.iv)."""
import gzip
import hashlib
import itertools
import json
from pathlib import Path
from research_paths import RESEARCH
import sys

import mpmath
from mpmath import iv

iv.dps=32
D=iv.mpf
RUN=RESEARCH / "triplet-ptz-vibronics/morning-20261203"
WIDTH=D(5)
PERIOD=D(1000000)/1326
ALPHA=[D((j+1)*(17-j))/969 for j in range(17)]


def hull(values):
    values=list(values)
    return D([min(x.a for x in values),max(x.b for x in values)])


def ends(x):
    return x.a,x.b


def eigen(e,l,u,v,branch):
    a=e+u
    d=l+v
    upper=(a+d+iv.sqrt((a-d)**2+4*u*v))/2
    return upper if branch else (e*l+u*l+v*e)/upper


def modes(data,isc,h):
    r,u,v,e,l=(1/x for x in data)
    ceiling=(r+u+v+e+l).b
    assert ceiling<(h-isc).a
    poles=[]
    amplitudes=[]
    for branch in (0,1):
        pole=D([0,ceiling])
        for _ in range(3):
            loss=e+r*(1-isc/(h-pole))
            small=hull(eigen(loss.a,l.a,j,k,branch) for j,k in itertools.product(ends(u),ends(v)))
            large=hull(eigen(loss.b,l.b,j,k,branch) for j,k in itertools.product(ends(u),ends(v)))
            pole=D([small.a,large.b])
        poles.append(pole)
        x=(e+u+r*(1-isc/(h-pole))-v-l)/(2*iv.sqrt(u*v))
        if not branch:
            x=-x
        proj=hull((1+z/iv.sqrt(1+z**2))/2 for z in ends(x))
        assert proj.a>0
        amplitudes.append(proj)
    return r,poles,amplitudes


def transfer(z,delay,mass):
    def at(p):
        shift=sum(m*iv.exp(-p*d) for d,m in zip(delay,mass))
        return shift*((1-iv.exp(-p*WIDTH))/p)/(1-iv.exp(-p*PERIOD))
    return hull(at(p) for p in ends(z))


def rate_bounds(box,kernel,singlet):
    ref,delay,mass=kernel
    isc,rad=singlet
    h=isc+rad
    r,(p,q),(e,f)=modes(box,isc,h)
    assert p.a<=q.a and p.b<=q.b
    m=e*isc*r/(h-p)**2
    n=f*isc*r/(h-q)**2
    slow=transfer(p,delay,mass)
    fast=transfer(q,delay,mass)
    ratio=f/e*((h-p)/(h-q))**2*(1+m)/(1+n)*fast/slow
    dp=q-p
    delta=D([max(D(0),dp.a),dp.b])
    young=D(10)-ref
    min_slow=m.a/(1+m.a)
    # In units of the S-return transfer, the third residue is <=1 and its pole >=h.
    third=WIDTH*sum(mass)*iv.exp(-h*young)/((1-iv.exp(-h*PERIOD))*min_slow*slow.a*iv.exp(-p.b*young))
    assert third.b<D('1e-100')
    p0,p1=[iv.exp(-s*WIDTH) for s in ends(p)]
    q0,q1=[iv.exp(-s*WIDTH) for s in ends(q)]
    kl=D(0)
    kh=D(0)
    for j,alpha in enumerate(ALPHA):
        R=ratio*iv.exp(-delta*(young+WIDTH*j))
        frac=hull(z/(1+z) for z in ends(R))
        upper=(1-frac.a)*p0+frac.a*q0
        lower=(1-frac.b)*p1+frac.b*q1
        kl-=alpha*iv.ln(upper)/WIDTH
        kh-=alpha*iv.ln(lower)/WIDTH
    return D([kl.a,(kh+iv.ln(1+third)/WIDTH).b])


def inputs(data):
    # Published central times and deviations are integers; s=6.18 and the
    # singlet lifetimes use their exact printed decimals. The recorded IRF
    # samples and tree cuts are the binary64 numbers saved by the digitiser.
    scale=D(data['scale'])
    root=[]
    for t,d in zip(data['nominal_times_us'],data['deviations_us']):
        t,d=D(str(t)),D(str(d))
        lo=t*iv.exp(scale*iv.ln((t-d)/t))
        hi=t*iv.exp(scale*iv.ln((t+d)/t))
        root.append(D([lo.a,hi.b]))
    delays=[D(t) for t,x in zip(data['delays_us'],data['mass']) if x>0]
    mass=[D(x) for x in data['mass'] if x>0]
    ref=max(delays)
    kernel=ref,[ref-d for d in delays],mass
    singlet=[1000/D(str(t)) for t in data['singlet_ns']]
    return root,kernel,singlet


def main():
    tree=RUN/'tolerance-tree.json.gz'
    previous=RUN/'tolerance.json'
    result=RUN/'outward-rounding.json'
    fingerprint=hashlib.sha256(tree.read_bytes()+previous.read_bytes()+Path(__file__).read_bytes()
                               +mpmath.__version__.encode()).hexdigest()
    if result.is_file() and '--fresh' not in sys.argv:
        old=json.loads(result.read_text())
        if old['fingerprint']==fingerprint and old['status']=='pass':
            print('Verified interval receipt matches source and input hashes')
            return
    target=json.loads(previous.read_text())
    data=json.loads(gzip.decompress(tree.read_bytes()))
    root,kernel,singlet=inputs(data)
    boxes=[root]
    count=0
    lower_rate=None
    goal=D(str(target['target_min_lifetime_us']))
    for decisions,mids in data['levels']:
        assert len(decisions)==len(boxes)
        left,right=[],[]
        j=0
        for box,axis in zip(boxes,decisions):
            if axis==-1:
                k=rate_bounds(box,kernel,singlet)
                assert k.a>1/goal,(k,goal,count)
                lower_rate=k.a if lower_rate is None else min(lower_rate,k.a)
                count+=1
            else:
                assert 0<=axis<5
                mid=D(mids[j])
                j+=1
                low,high=ends(box[axis])
                assert low<mid and mid<high
                a,b=box.copy(),box.copy()
                a[axis]=D([low,mid])
                b[axis]=D([mid,high])
                left.append(a)
                right.append(b)
        assert j==len(mids)
        boxes=left+right
    assert not boxes and count==target['tested_lower'][-1]['leaves']
    witness=[D(x) for x in target['feasible_times_us']]
    # Verify that this precise numerical witness falls within s=6.195, where
    # its true lifetime must be sufficient.
    enclosing,_,_=inputs(dict(data,scale='6.195'))
    assert all(a.a<x.a and x.b<a.b for a,x in zip(enclosing,witness))
    tau=1/rate_bounds(witness,kernel,singlet)
    assert tau.a>goal and tau.b<D('52.1')
    rec=dict(status='pass',fingerprint=fingerprint,arithmetic='mpmath.iv '+mpmath.__version__,
             decimal_digits=iv.dps,root_scale=data['scale'],leaves=count,
             maximum_lifetime_us_upper_interval=str(1/lower_rate),
             logical_threshold_us=str(goal),witness_lifetime_us_range=str(tau),
             verified_feasible_at_scale='6.195')
    result.write_text(json.dumps(rec,indent=2)+'\n')
    print(rec)


if __name__=='__main__':
    main()
