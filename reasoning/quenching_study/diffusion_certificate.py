"""Whole-positive-axis interval inversion of the three fixed optical thickness readings."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from fractions import Fraction
from functools import lru_cache

from mpmath import iv

from .thickness_certificate import cover,optical,real
from .thickness_optics import RUN as INPUT
from .same_film import RUN

MODES=28
N=MODES
RATIOS=(1,1.025,1.05,1.1,None)
@lru_cache(maxsize=1)
def losses():
    return json.loads((INPUT/'profiles.json').read_text())['loss']
CONDITIONS=[(e,R) for e in (0.,.001) for R in RATIOS]


def symmetric(x):return cover(-x.b,x.b)
def upward(x):return float(x.b)
def downward(x):return float(x.a)


def spectra(waves,L):
    data=[];derivatives=[]
    for n in range(N+1):
        total=0;prime=0
        for p,w in waves:
            v=p*L
            ex=iv.exp(v)
            if n==0:
                f=1 if p==0 else iv.expm1(v)/v
                fp=(ex-f)/L
            else:
                E=(-1)**n*ex
                den=v*v+(iv.pi*n)**2
                f=2*v*(E-1)/den
                fp=2*p*(E-1+v*E)/den-f*(2*v*p)/den
            total+=w*f
            prime+=w*fp
        data.append(total.real);derivatives.append(prime.real)
    M=0;Mp=0
    for p,w in waves:
        v=p*L
        K=iv.pi**2-(abs(v)/(N+1))**2
        exp_hi=iv.exp(v.real).b
        A=2*abs(v)*(exp_hi+1)/K.a
        Aprime=(2*abs(p)*(exp_hi+1+abs(v)*exp_hi)+2*abs(v*p)*A/(N+1)**2)/K.a
        M+=abs(w)*A
        Mp+=abs(w)*Aprime
    return data,derivatives,M.b,Mp.b


@lru_cache(maxsize=512)
def optics(a,b):
    L=cover(real(a),real(b))
    g,gp,Mg,Dg=spectra(optical(405,True),L)
    c,cp,Mc,Dc=spectra(optical(520,False),L)
    gpairs=[u*v*(1 if n==0 else real('.5')) for n,(u,v) in enumerate(zip(g,c))]
    mpairs=[(u*dv+du*v)*(1 if n==0 else real('.5')) for n,(u,v,du,dv) in
            enumerate(zip(g,c,gp,cp))]
    return L,g,c,gp,cp,gpairs,mpairs,Mg,Mc,Dg,Dc


def x_coth(x):
    if x==0:return real(1)
    z=iv.exp(-2*x)
    return x*(1+z)/(1-z)


def x_csch_sq(x):
    if x==0:return real(1)
    return 4*x*x*iv.exp(-2*x)/(1-iv.exp(-2*x))**2


@lru_cache(maxsize=2048)
def evaluated(a,b,ta,tb):
    L,g,c,gp,cp,gc,gcp,Mg,Mc,Dg,Dc=optics(a,b)
    t=cover(real(ta),real(tb))
    # t=1/D includes t=0 (D=infinity).
    xlo=L.a*iv.sqrt(t.a);xhi=L.b*iv.sqrt(t.b)
    h=cover(x_coth(xlo),x_coth(xhi))/L
    minus_hp=cover(x_csch_sq(xhi),x_csch_sq(xlo))/L**2
    nG,nC,B=g[0],c[0],gc[0]
    dG,dC,dB=gp[0],cp[0],gcp[0]
    for n in range(1,N+1):
        ratio=t/(t+(iv.pi*n/L)**2)
        # Dependency in t/(t+a) can be avoided by monotonic endpoints.
        floor=(iv.pi*n/L.b)**2
        ceil=(iv.pi*n/L.a)**2
        ratio=cover(t.a/(t.a+ceil),t.b/(t.b+floor))
        d_ratio=2/L*ratio*(1-ratio)
        sign=(-1)**n
        nG+=sign*g[n]*ratio
        nC+=sign*c[n]*ratio
        B+=gc[n]*ratio
        dG+=sign*(gp[n]*ratio+g[n]*d_ratio)
        dC+=sign*(cp[n]*ratio+c[n]*d_ratio)
        dB+=gcp[n]*ratio+gc[n]*d_ratio
    # Integral test for positive p-series beyond N. Tail bounds hold over
    # the entire t and L boxes and include the parameter derivatives.
    kt=t.b*(L.b/iv.pi)**2
    s2=min((1/real(N)).b,(kt/(3*N**3)).b)
    s4=min((1/real(3*N**3)).b,(kt/(5*N**5)).b)
    nG+=symmetric(Mg*s2); nC+=symmetric(Mc*s2)
    B+=symmetric(Mg*Mc*s4/2)
    dG+=symmetric((Dg+2*Mg/L.a)*s2)
    dC+=symmetric((Dc+2*Mc/L.a)*s2)
    dB+=symmetric((Mg*Dc+Dg*Mc+2*Mg*Mc/L.a)*s4/2)
    amp=nG*nC/(L*B)
    damp=(dG*nC+nG*dC)/(L*B)-amp*(1/L+dB/B)
    return amp,h,damp,minus_hp


def bounds(length,y,e,ta,tb):
    lower=Fraction(length)-Fraction(1,10)
    upper=Fraction(length)+Fraction(1,10)
    vals=[evaluated(z,z,ta,tb) for z in (lower,upper)]
    low,high=real(y)-real(e),real(y)+real(e)
    candidates=[[v[0]/d-v[1] for v in vals] for d in (high,low)]
    # The endpoint intervals already provide an inner box for every diffusion.
    innerlo=min(x.b for x in candidates[0]);innerhi=max(x.a for x in candidates[1])
    sup=cover(low,high)
    outerlo=min(x.a for x in candidates[0]);outerhi=max(x.b for x in candidates[1])
    work=[(lower,upper,0)]
    while work:
        a,b,level=work.pop()
        amp,h,da,minus_hp=evaluated(a,b,ta,tb)
        if (da/sup+minus_hp).b<0:
            # These extrema occur at the two ends of THIS subinterval.
            if level:
                la,lh,*_=evaluated(b,b,ta,tb);ra,rh,*_=evaluated(a,a,ta,tb)
                outerlo=min(outerlo,(la/high-lh).a);outerhi=max(outerhi,(ra/low-rh).b)
            continue
        if level==2:
            outerlo=min(outerlo,(amp/high-h).a);outerhi=max(outerhi,(amp/low-h).b)
        else:
            mid=(a+b)/2
            work.extend(((a,mid,level+1),(mid,b,level+1)))
    return outerlo,outerhi,innerlo,innerhi


def labels(ta,tb):
    result=[]
    for e in (0.,.001):
        films=[bounds(L,y,e,ta,tb) for L,y in zip((5,10,15),losses())]
        for R in RATIOS:
            ol,oh,il,ih=zip(*films)
            if min(oh)<=0 or (R and max(ol)>real(R)*min(oh)):
                result.append(-1)
            elif min(ih)>0 and (R is None or max(il)<=real(R)*min(ih)):
                result.append(1)
            else:result.append(0)
    return result


def small_tail():
    # The 5-nm observed loss must be reached even by a perfectly absorbing
    # face. Use the total optical dynamic ranges and d_max <= gain*sqrt(D)/L.
    ratios=[]
    for fields in [optical(405,True),optical(520,False)]:
        ranges=[]
        for j in range(64):
            x=cover(real(Fraction(51*j,640)),real(Fraction(51*(j+1),640)))
            ranges.append(sum(w*iv.exp(p*x) for p,w in fields).real)
        ratios.append(max(v.b for v in ranges)/min(v.a for v in ranges))
    # D<=1 uses the highest possible perfect-absorber loss in this region.
    cap=ratios[0]*ratios[1]/real('4.9')
    assert cap.b<real(losses()[0])-real('.001')
    return upward(cap)


def classify(max_boxes=100000, max_depth=64):
    queue=[(Fraction(0),Fraction(1,256))]+[(Fraction(1,2**(j+1)),Fraction(1,2**j)) for j in range(8)]
    queue = [(a,b,0) for a,b in queue]
    records=[];iterations=0
    while queue:
        if iterations >= max_boxes:
            raise ArithmeticError("diffusion interval budget exhausted, no certificate issued")
        a,b,depth=queue.pop()
        tags=labels(a,b)
        if 0 not in tags or (a and 1/a-1/b < Fraction(1,400)) or depth >= max_depth:
            records.append(dict(t=[str(a),str(b)],D=[float(1/b),float(1/a) if a else None],classes=tags))
        else:
            m=(a+b)/2
            queue.extend(((a,m,depth+1),(m,b,depth+1)))
        iterations+=1
        if iterations%500==0:print(iterations,len(queue),len(records),flush=True)
    return records, iterations


def main():
    path=RUN/'diffusion-certificate.json'
    tail=small_tail()
    records,iterations=classify()
    records.sort(key=lambda r:r['D'][0])
    compact=[]
    for j,(e,R) in enumerate(CONDITIONS):
        blocks=[[0.,1.,-1]]
        for row in records:
            lo,hi=row['D'];tag=row['classes'][j]
            if blocks[-1][2]==tag:blocks[-1][1]=hi
            else:blocks.append([lo,hi,tag])
        compact.append(dict(e=e,R=R,blocks=blocks))
    out=dict(unresolved_boxes=sum(0 in r["classes"] for r in records), interval_precision_decimal_digits=iv.dps,modes=N,small_D_le_1_capacity_upper=tail,
             conditions=CONDITIONS,visited_boxes=iterations,classification='-1 impossible, +1 feasible for every D, 0 unresolved outer bracket; null denotes infinity.',
             summary=compact,boxes=records)
    path.write_text(json.dumps(out,separators=(',',':'),allow_nan=False)+'\n')
    print(compact)

if __name__=='__main__':
    main()
