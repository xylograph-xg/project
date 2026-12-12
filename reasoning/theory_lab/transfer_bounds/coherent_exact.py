"""Independent analytic certificates for three coherent centers and a two-center pole obstruction."""
from research_paths import RESEARCH
import sympy as s
import json


def main():
    g=s.symbols('g',positive=True)
    n=3
    H=s.Matrix([[0,0,2],[0,0,1],[2,1,0]])
    d=[s.Rational(1,10),s.Integer(1),s.Rational(1,2)]
    # Build the superoperator from actions on matrix units, independently of Kronecker indexing.
    A=s.zeros(9)
    for i in range(n):
        for j in range(n):
            E=s.zeros(n);E[i,j]=1
            K=s.I*(H*E-E*H)+s.Rational(1,2)*(s.diag(*d)*E+E*s.diag(*d))
            if i!=j:K+=g*E
            A[:,3*i+j]=s.Matrix(list(K))
    initial=s.zeros(9,1);initial[0]=1
    Y=s.factor(d[2]*(A.inv(method='DM')*initial)[8])
    num,den=s.fraction(s.cancel(s.diff(Y,g)));p=s.Poly(num,g)
    assert p.count_roots(0,s.oo)==2
    intervals=[(l,h) for (l,h),mult in p.intervals(eps=s.Rational(1,10**12)) if l>0]
    arg=[float((l+h)/2) for l,h in intervals]
    bounds=[float(Y.subs(g,0)),*[float(Y.subs(g,z)) for z in arg],float(s.limit(Y,g,s.oo))]
    # Dimer absorbed anywhere, but select 1/4 of events on the first site and 3/4 on the second.
    # d1=d2=1, J=1, mismatch=5. A nonzero offset prevents the trivial exclusion by a zero endpoint.
    z=g+1
    cross=s.factor(2*z/(z*z+4*z+25))
    branch=s.factor(s.Rational(1,4)+cross/2)
    poles=s.Poly(s.denom(branch),g).all_roots()
    assert len(poles)==2 and all(s.im(p)!=0 for p in poles)
    out=dict(three_center=dict(H=str(H),exit_rates=list(map(str,d)),yield_rational=str(Y),derivative_numerator=str(num),derivative_denominator=str(den),
            roots_isolating_intervals=[list(map(str,t)) for t in intervals],turning_scales=arg,yields=bounds),
            dimer=dict(gap=5,J=1,total_exits=[1,1],target_branch=[.25,.75],rational=str(branch),poles=list(map(str,poles))))
    ((RESEARCH / "triplet-ptz-vibronics/midnight-20261202")/'coherent-exact.json').write_text(json.dumps(out,indent=2)+'\n')


if __name__ == "__main__":
    main()
