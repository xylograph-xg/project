"""Five equal gates: rigorous model inequalities, evaluated in floating point."""
import csv
import hashlib
import json
import math
from fractions import Fraction
from itertools import product
from research_paths import RESEARCH

RUN = RESEARCH / "donor-five-gates"
INPUT = RUN.parent / "donor-window/observations.csv"


def moments(y, r):
    diff = [a-b for a, b in zip(y, y[1:])]
    return [r*a-b for a, b in zip(diff, diff[1:])]


def margin(y, rlo, rhi, e):
    """Minimum over rlo <= r <= rhi and 0 <= z <= r at the worst data corner."""
    def evaluate(r, z):
        a, b, c = moments(y, r)
        return a*z*z-2*b*z+e*c
    candidates = []
    for r in (rlo, rhi):
        a, b, _ = moments(y,r)
        candidates.extend([(r,0.),(r,r)])
        if a>0 and 0 < b/a < r:
            candidates.append((r,b/a))
    # On z=r the derivative is 3*d0*r² - 6*d1*r + (2+e)*d2.
    d0,d1,d2 = [y[i]-y[i+1] for i in range(3)]
    a,b,c = 3*d0,-6*d1,(2+e)*d2
    if a:
        disc = b*b-4*a*c
        if disc >= 0:
            q = -.5*(b+math.copysign(math.sqrt(disc),b))
            roots = [q/a,c/q] if q else [0.]
        else:
            roots = []
    else:
        roots = [-c/b] if b else []
    candidates.extend((r,r) for r in roots if rlo<r<rhi)
    return min(evaluate(r,z) for r,z in candidates)


def schedule(rows, start, step, width):
    gates = [rows[start+j*step:start+j*step+width] for j in range(5)]
    return [
        [sum(row[k] for row in gate)/width for k in ("mean_I","low_graphic","high_graphic")] for gate in gates]


def certify(gates, h, tol):
    y = [m+tol*((hi if i%2 else lo)-m) for i,(m,lo,hi) in enumerate(gates)]
    rlo,rhi = math.exp(-h/1.15),math.exp(-h/1.20)
    # Conservative guard relative to numerical cancellation in the polynomial.
    tiny = 1e-13*max(map(abs,y))
    if margin(y,rlo,rhi,1.) <= tiny:
        return 0.
    low,high = 0.,1.
    for _ in range(50):
        e=(low+high)/2
        if margin(y,rlo,rhi,e)>tiny:
            high=e
        else:
            low=e
    return 2*math.acosh(1/math.sqrt(high))/h


def tail_bound(rows, offset=0.):
    """Bounds in total-rate units. Subtracting the two cancels the shared C."""
    dt=rows[0]["end_us"]-rows[0]["start_us"]
    lo=[row["low_graphic"]+offset for row in rows]
    hi=[row["high_graphic"]+offset for row in rows]
    n=len(rows)
    caps=[min((hi[l]*math.exp(dt*(l-j)/1.15),l) for l in range(j,n)) for j in range(n)]
    fast=(0.,None,None)
    slow=None
    for j in range(1,n):
        cap,tail=caps[j]
        for i in range(j):
            lag=(j-i)*dt
            if lo[i]>0:
                estimate=math.log(lo[i]/hi[j])/lag
                if estimate>fast[0]:
                    fast=(estimate,i,j)
            if lo[j]>cap and hi[i]>=lo[j]:
                estimate=math.log((hi[i]-cap)/(lo[j]-cap))/lag
                if slow is None or estimate<slow[0]:
                    slow=(estimate,i,j,tail)
    spread=max(0.,fast[0]-slow[0]) if slow else 0.
    return dict(fast=fast, slow=slow, spread=spread)


def offset_threshold(rows, initial=None):
    if not (initial or tail_bound(rows))["spread"]:
        return 0.
    low,high=0.,1.
    for _ in range(64):
        if high + max(row["high_graphic"] for row in rows) == high:
            break
        if tail_bound(rows,high)["spread"] <= 0:
            for _ in range(45):
                mid=(low+high)/2
                if tail_bound(rows,mid)["spread"]>0:
                    low=mid
                else:
                    high=mid
            return low
        low, high = high, high*2
    raise ArithmeticError("offset threshold unresolved at representable precision")


def case(rows):
    n=len(rows)
    dt=rows[0]["end_us"]-rows[0]["start_us"]
    assert all(abs(row["start_us"]-j*dt)<1e-12 and abs(row["end_us"]-(j+1)*dt)<1e-12
               for j,row in enumerate(rows))
    trials=[]
    for step in range(1,(n-1)//4+1):
        for width in range(1,step+1):
            for start in range(n-4*step-width+1):
                gates=schedule(rows,start,step,width)
                row=dict(start_us=start*dt, h_us=step*dt, width_us=width*dt,
                         gates=gates, spread=certify(gates,step*dt,1.))
                trials.append(row)
    best=max(trials,key=lambda r:r["spread"])
    counts=sum(row["spread"]>0 for row in trials)
    sensitivity=[]
    for tol in (0,.25,.5,1.,1.5,2.):
        sensitivity.append([tol,best["spread"] if tol == 1 else max(certify(q["gates"],q["h_us"],tol) for q in trials)])
    tail=tail_bound(rows)
    assert tail["fast"][0]>1/1.15
    width_c=1/1.15-1/1.20
    tail["heterogeneous_extra_lower"]=max(0.,tail["spread"]-width_c)
    return dict(n=len(trials),positive=counts,best=best if counts else None,
                sensitivity_without_feasibility_check=sensitivity,
                tail=tail, offset_limit=offset_threshold(rows, tail))


def checks():
    # Two distinct positive rates with equality at the harmonic mean.
    r, x, u = Fraction(4,5), Fraction(1,5), Fraction(3,5)
    def make(bg,base,amp):
        return [bg+base*r**j+sum(b*t**j/((1-t)*(r-t)) for t,b in amp) for j in range(5)]
    y=make(2,3,[(x,3),(u,1)])
    v0,v1,v2=moments(y,r)
    assert v0*v2/v1**2 == (u+x)**2/(4*u*x)
    z=v1/v0
    # The quadratic minimum is interior at the equality example.
    assert abs(margin(list(map(float,y)),float(r),float(r),.75))<1e-13
    assert z==Fraction(3,10)
    assert moments(make(17,11,[(x,3),(u,1)]),r)==[v0,v1,v2]
    v=moments(make(2,3,[(x,1)]),r)
    assert v[0]*v[2]==v[1]**2
    # Second system: relaxing RC currents with a linearly drifting dark current.
    # A negative additive linear slope contributes a negative filtered weight at x=1.
    # A positive slope instead creates a false-positive determinant.
    single=make(2,3,[(x,1)])
    drift=[value+Fraction(j,100) for j,value in enumerate(single)]
    a,b,c=moments(drift,r)
    drift_h=a*c-b*b
    assert drift_h>0
    # Independent test of the minimization: enumerate 32 measurement corners
    # and sweep control/unknown rates; the analytic minimum encloses every sample.
    import random
    rng=random.Random(29)
    worst=0
    for _ in range(12):
        boxes=[sorted([rng.random(),rng.random()]) for _ in range(5)]
        e=rng.random()
        corner=[box[i%2] for i,box in enumerate(boxes)]
        lower=margin(corner,.55,.94,e)
        sampled=math.inf
        for point in product(*boxes):
            for n in range(11):
                rr=.55+(.94-.55)*n/10
                a,b,c=moments(point,rr)
                sample=min(a*(rr*j/40)**2-2*b*rr*j/40+e*c for j in range(41))
                sampled=min(sampled,sample)
        assert sampled+1e-12>=lower and sampled-lower<.002
        worst=max(worst,sampled-lower)
    # Independent passive RC examples sampled at equal delays. Gate integration
    # only rescales each positive amplitude. Vary amplitude and baseline.
    def rc_rows(rates, amps, bg):
        dt=.02225
        vals=[bg+sum(a*math.exp(-t*dt*j) for t,a in zip(rates,amps)) for j in range(20)]
        return [dict(start_us=j*dt,end_us=(j+1)*dt,low_graphic=v,high_graphic=v) for j,v in enumerate(vals)]
    for amp in (.02,.4,1.):
        for bg in (0.,.005,.07):
            pure=tail_bound(rc_rows([.85,4.85],[amp,1.],bg))
            assert pure["spread"]<1e-10
            two=tail_bound(rc_rows([.85,8.,85.],[amp,.3,1.],bg))
            assert two["spread"]<=77.+1e-10
    # Continuous uniform total-rate distribution [6,80] plus background and control.
    # Integrate its positive exponentials analytically at each sampling time;
    # equivalently these are positive amplitudes after equal-width gating.
    def continuum(j):
        t=j*.02225
        return (math.exp(-6*t)*(-math.expm1(-74*t))/(74*t) if j else 1.)+.02*math.exp(-.85*t)+.001
    cont=rc_rows([],[],0.)
    for j,row in enumerate(cont):
        row["low_graphic"]=row["high_graphic"]=continuum(j)
    continuous_bound=tail_bound(cont)["spread"]
    assert 0<continuous_bound<=74
    rc_two=tail_bound(rc_rows([.85,8.,85.],[.02,.3,1.],.005))
    assert rc_two["spread"]>0
    neg=-.99*2*math.exp(-.85*.02225*19)
    false=tail_bound(rc_rows([.85,2.85],[2.,1.],neg))
    assert false["spread"]>2 and tail_bound(rc_rows([.85,2.85],[2.,1.],neg),-neg)["spread"]<1e-10
    # Exact attainment of the intrinsic-rate subtraction, including equal k.
    for rates in ([Fraction(2),Fraction(5,2)], [Fraction(2),Fraction(3),Fraction(7)]):
        cmin,cmax=Fraction(1),Fraction(2)
        extra=[max(min(rates)-cmin,total-cmax) for total in rates]
        intrinsic=[total-k for total,k in zip(rates,extra)]
        assert all(cmin<=c<=cmax for c in intrinsic)
        assert max(extra)-min(extra)==max(0,max(rates)-min(rates)-(cmax-cmin))
    return dict(continuous_span_bound=continuous_bound,rc_synthetic_two=rc_two, negative_offset_false= false["spread"], exact_moments=[str(v) for v in (v0,v1,v2)],span_per_stride=math.log(3),
                rc_drift_false_H=str(drift_h),grid_gap=worst)


def main():
    groups={}
    with INPUT.open() as handle:
        for row in csv.DictReader(handle):
            key=row.pop("condition")
            groups.setdefault(key,[]).append({k:float(v) for k,v in row.items()})
    prior=INPUT.parent/"numbers.json"
    witness={}
    for key,rows in groups.items():
        fit=json.loads(prior.read_bytes())["conditions"][key]["3"]
        worst=0.
        for row in rows:
            start,end=row["start_us"],row["end_us"]
            pred=0.
            for rate,weight in zip(fit["rates"],fit["weights"]):
                total=rate+fit["c"]
                pred+=weight*math.exp(-total*start)*(-math.expm1(-total*(end-start)))/(total*(end-start))
            mid=row["mean_I"]
            bound=row["high_graphic"]-mid if pred>mid else mid-row["low_graphic"]
            worst=max(worst,abs(pred-mid)/bound)
        assert worst<1 and min(fit["weights"])>=0 and 1/1.20<=fit["c"]<=1/1.15+1e-13
        witness[key]=worst
    result=dict(nonempty_witness=witness,prior_sha256=hashlib.sha256(prior.read_bytes()).hexdigest(),input_sha256=hashlib.sha256(INPUT.read_bytes()).hexdigest(),
                checks=checks(),cases={k:case(v) for k,v in groups.items()})
    RUN.mkdir(parents=True,exist_ok=True)
    (RUN/"results.json").write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+"\n")
    for k,v in result["cases"].items():
        print(k, v["positive"],"/",v["n"], v["tail"], v["offset_limit"])


if __name__=="__main__":
    main()
