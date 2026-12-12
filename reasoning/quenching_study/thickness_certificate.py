"""Outward interval enclosures for fixed D and continuous film thickness/speed boxes."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from fractions import Fraction
from functools import lru_cache

from mpmath import iv

from quenching_bounds import NK_SHA256, optical_constants
from .same_film import RUN
from .thickness_optics import RUN as INPUT

iv.dps=38
I=iv.mpc(0,1)


def real(x):
    if isinstance(x,Fraction):return iv.mpf(x.numerator)/x.denominator
    return iv.mpf(str(x))


def cover(a,b):
    return iv.mpf([a.a,b.b])


def enclosure(value):
    return [float(value.a),float(value.b)]


@lru_cache(maxsize=2)
def optical(wavelength,oblique):
    row=optical_constants()[wavelength]
    def nk(name):return iv.mpc(real(row[name+'_n']),real(row[name+'_k']))
    eml=real('.92')*nk('TPBi')+real('.08')*nk('Irppy')
    media=[eml,nk('TPBi'),nk('Al'),nk('Air')]
    sin2=nk('Air')**2/2 if oblique else 0
    adm=[(n*n-sin2)**real('.5') for n in media]
    k=[2*iv.pi*a/wavelength for a in adm]
    # Top and HTL enter only via an overall scale in each field, cancelled
    # in the quenched/unquenched PL ratio. x is measured from the ETL side.
    f,b=1,0
    for j in (2,1,0):
        ratio=adm[j+1]/adm[j]
        f,b=((1+ratio)*f+(1-ratio)*b)/2,((1-ratio)*f+(1+ratio)*b)/2
        width=(0,real('58.7'),100)[j]
        phase=iv.exp(I*k[j]*width)
        f,b=f/phase,b*phase
    r=b/f
    return [(2*k[0].imag,1),(-2*k[0].imag,abs(r)**2),
            (-2*I*k[0].real,iv.mpc(r.real,-r.imag)),(2*I*k[0].real,r)]


def sinh(x):return (iv.exp(x)-iv.exp(-x))/2
def cosh(x):return (iv.exp(x)+iv.exp(-x))/2


def integ(p,L):
    if p==0:return L
    return iv.expm1(p*L)/p


def coeff(L,D):
    g,c=optical(405,True),optical(520,False)
    m=1/iv.sqrt(real(D))
    sh,ch=sinh(m*L),cosh(m*L)
    def particular(waves):
        weights=[(p,w/(1-D*p**2)) for p,w in waves]
        def moment(z,i):
            return sum(w*p**i*iv.exp(p*z) for p,w in weights).real
        U=-moment(0,1)/m
        T=(-moment(L,1)/m-U*ch)/sh
        derivative=(-moment(L,2)/m-U*m*sh-T*m*ch)/sh
        wall=moment(L,0)+T*ch+U*sh
        return weights,T,U,derivative,wall
    wg,T,U,der,ng=particular(g)
    _,_,_,dc,hc=particular(c)
    weighted=sum(w*v*integ(p+q,L) for p,w in wg for q,v in c).real
    pos=sum(w*integ(p+m,L) for p,w in c).real
    neg=sum(w*integ(p-m,L) for p,w in c).real
    co=(pos+neg)/2
    baseline=weighted+T*co+U*(pos-neg)/2
    c_at=sum(w*iv.exp(p*L) for p,w in c).real
    db=c_at*ng+der*co
    a=ng*hc/baseline
    da=(der*ch*hc+dc*ch*ng-a*db)/baseline
    h=ch/(D*m*sh)
    dh=-1/(D*sh**2)
    return a,h,da,dh


def prove_decreasing(D,L,lo,hi):
    # Every slope numerator must be strictly negative. Split intervals whose
    # natural enclosure is inconclusive; no monotonicity assumed in this step.
    start=Fraction(L)-Fraction(1,10)
    stop=Fraction(L)+Fraction(1,10)
    pending=[(start,stop)]
    upper=-float('inf'); n=0
    u=cover(real(lo),real(hi))
    while pending:
        x,y=pending.pop()
        a,h,da,dh=coeff(cover(real(x),real(y)),D)
        bound=(da*(u+h)-a*dh).b
        if bound<0:
            upper=max(upper,float(bound));n+=1
        else:
            if y-x<Fraction(1,10**6):raise ArithmeticError((D,L,lo,hi,bound))
            mid=(x+y)/2
            pending.extend(((x,mid),(mid,y)))
    return dict(D=D,L=L,boxes=n,slope_numerator_upper=upper)


@lru_cache(maxsize=24)
def end(D,L,side):
    a,h,*_=coeff(real(Fraction(L)+Fraction(side,10)),D)
    return a,h


def inverse(D,L,side,y):
    a,h=end(D,L,side)
    return a/y-h


def loss(D,L,side,u):
    a,h=end(D,L,side)
    return a/(u+h)


def test(R,e,anchor,limit=1000000):
    # For given minimum reciprocal speed u20, the 10 nm anchor and all
    # four end-to-end overlap comparisons produce scalar bounds on u40.
    R,e=real(R),real(e)
    def anchored(D):
        return inverse(D,10,1,anchor+e)/R,inverse(D,10,-1,anchor-e)
    al,ah=anchored(20)
    bl,bh=anchored(40)
    def bounds(ua):
        lower=[bl];upper=[bh]
        for L in (5,15):
            reading_lo=loss(20,L,1,R*ua)-2*e
            reading_hi=loss(20,L,-1,ua)+2*e
            lower.append(inverse(40,L,1,reading_hi)/R)
            upper.append(inverse(40,L,-1,reading_lo))
        return lower,upper
    todo=[cover(al,ah)]
    rejected=0
    while todo:
        u=todo.pop()
        lower,upper=bounds(u)
        if max(x.a for x in lower)>min(x.b for x in upper):
            rejected+=1
            continue
        mid=(u.a+u.b)/2
        low,high=bounds(mid)
        lo=max(v.b for v in low);hi=min(v.a for v in high)
        if lo<hi and mid>al.b and mid<ah.a:
            return dict(overlap=True,boxes_excluded=rejected,u20=enclosure(mid),u40=enclosure((lo+hi)/2))
        if rejected+len(todo)>limit or u.delta<real('1e-28'):raise ArithmeticError("Refine precision")
        todo.extend([cover(u.a,mid),cover(mid,u.b)])
    return dict(overlap=False,boxes_excluded=rejected)


def anchor_proof():
    # Coarse anchor envelope independently of any speed prior, over the
    # entire 10 nm thickness box. This localizes all three reciprocal speeds
    # before a thickness derivative sign is invoked.
    anchor=real(json.loads((INPUT/'profiles.json').read_bytes())['loss'][1])
    out=[]
    for D in (20,40):
        values=[]
        for j in range(40):
            l=Fraction(99,10)+Fraction(j,200)
            a,h,*_=coeff(cover(real(l),real(l+Fraction(1,200))),D)
            values.append(a/cover(anchor-real('.001'),anchor+real('.001'))-h)
        low=min(x.a for x in values)/real('1.06')
        high=max(x.b for x in values)*real('1.06')
        if low<real('.12') or high>real('.4'):raise ArithmeticError((D,low,high))
        out.append(dict(D=D,all_speeds_reciprocal_range=[float(low.a),float(high.b)]))
    return anchor,out


def main():
    anchor,prior=anchor_proof()
    checks=[prove_decreasing(D,L,'.12','.4') for D in (20,40) for L in (5,10,15)]
    tests=[]
    for e,lo,hi in [('0','1.05221','1.05223'),('.001','1.03312','1.03314')]:
        lower,upper=test(lo,e,anchor),test(hi,e,anchor)
        if lower['overlap'] or not upper['overlap']:raise ArithmeticError((lower,upper))
        tests.append(dict(e=e,R_lo=lo,R_hi=hi,below=lower,above=upper))
    path=RUN/'thickness-certificate.json'
    path.write_text(json.dumps(dict(precision=iv.dps,anchor=enclosure(anchor),anchor_prior=prior,
        optical_constants_sha256=NK_SHA256,
        assumed_reciprocal_speed_bounds=[.12,.4],derivative_checks=checks,certificates=tests),indent=2)+'\n')
    print(prior,checks,tests)

if __name__=='__main__':
    main()
