"""Exact endpoint trend bounds from one independent radiative-yield calibration."""
import argparse
from fractions import Fraction as F
from itertools import combinations
import json

from orientation_identifiability import orientation_signs


def endpoint_bounds(rates, collected, h, yield_interval, drift=0):
    """r,s affine, |b(x)-b(y)| <= drift*|x-y|, independent yield = 1-b/r."""
    r0, r1 = map(F, rates)
    s0, s1 = map(F, collected)
    orientation_signs((r0, r1), (s0, s1))
    h, drift = F(h), F(drift)
    lo, hi = map(F, yield_interval)
    if not (0 <= h <= 1 and 0 <= lo <= hi <= 1 and drift >= 0):
        raise ValueError("Invalid orientation, yield interval or drift")
    r = r0*(1-h) + r1*h
    cap0, cap1 = r0-s0, r1-s1
    low = r*(1-hi)
    high = min(r*(1-lo), cap0*(1-h)+cap1*h)
    if low > high:
        return {"feasible": False}
    # Project b(h) out: its calibration interval and its two Lipschitz
    # intervals must intersect pairwise. Linear interpolation attains each witness.
    lower0, upper0 = max(0, low-drift*h), min(cap0, high+drift*h)
    lower1, upper1 = max(0, low-drift*(1-h)), min(cap1, high+drift*(1-h))
    planes = [(1,0,upper0),(-1,0,-lower0),(0,1,upper1),(0,-1,-lower1),
              (1,-1,drift),(-1,1,drift)]
    values = []
    for (a,b,c),(d,e,f) in combinations(planes,2):
        det = a*e-b*d
        if not det:
            continue
        x, y = F(c*e-b*f,det), F(a*f-c*d,det)
        if all(i*x+j*y <= k for i,j,k in planes):
            score = s1*(r0-x)-s0*(r1-y)
            mid = max(low, x-drift*h, y-drift*(1-h))
            values.append((score,(x,mid,y)))
    if not values:
        return {"feasible": False}
    minimum, maximum = min(values), max(values)
    signs = [s for s,ok in [(-1,minimum[0]<0),(0,minimum[0]<=0<=maximum[0]),
                            (1,maximum[0]>0)] if ok]
    return dict(feasible=True, signs=signs, minimum=minimum, maximum=maximum)


def compare_designs(rates, collected, dark_pair, designs):
    """Cheapest single measurement separating two specified constant-b hypotheses."""
    upper, _, _ = orientation_signs(rates, collected)
    b0,b1 = map(F,dark_pair)
    if not (0 <= b0 <= upper and 0 <= b1 <= upper):
        raise ValueError("Infeasible design hypothesis")
    r0,r1 = map(F,rates)
    candidates = []
    for h,error,cost in designs:
        h,error,cost = map(F,(h,error,cost))
        if not (0 <= h <= 1 and error >= 0 and cost >= 0):
            raise ValueError("Invalid design")
        limit = abs(b1-b0)/(2*((1-h)*r0+h*r1))
        candidates.append(dict(h=h,cost=cost,error=error,exclusive_error_limit=limit,
                               separated=error<limit))
    feasible = [c for c in candidates if c["separated"]]
    return dict(candidates=candidates, cheapest=min(feasible,key=lambda c:c["cost"],default=None))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--rates",nargs=2,required=True)
    cli.add_argument("--collected",nargs=2,required=True)
    cli.add_argument("--h",required=True)
    cli.add_argument("--yield-interval",nargs=2,required=True)
    cli.add_argument("--drift",default="0")
    cli.add_argument("--compare",nargs=2,metavar=("B0","B1"))
    cli.add_argument("--design",nargs=3,action="append",metavar=("H","ERROR","COST"))
    args = cli.parse_args()
    result = endpoint_bounds(args.rates,args.collected,args.h,args.yield_interval,args.drift)
    if args.compare:
        result["design"] = compare_designs(args.rates,args.collected,args.compare,args.design or [])
    print(json.dumps(result,default=str,indent=2))
