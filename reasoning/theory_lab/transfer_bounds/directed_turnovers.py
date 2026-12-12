"""Sturm and Wronskian checks of the common-scale bound without detailed balance."""
import json,random
import sympy as s
from research_paths import RESEARCH


def main():
    g=s.Symbol('g',positive=True)
    rng=random.Random(221208)
    out=[]
    for n in range(3,8):
        for trial in range(8):
            fixed=s.zeros(n);scaled=s.zeros(n)
            for i in range(n):
                for j in range(n):
                    if i==j:continue
                    if j==(i+1)%n or rng.random()<.45:
                        w=rng.randint(1,6)
                        L=scaled if trial%2==0 or rng.random()<.6 else fixed
                        L[i,i]+=w;L[i,j]-=w
            d=s.Matrix([rng.randint(1,8) for _ in range(n)])
            r=s.Matrix([rng.randint(0,v) for v in d])
            rho=s.Matrix([rng.randint(1,5) for _ in range(n)]);rho/=sum(rho)
            A=s.diag(*d)+fixed+g*scaled
            den=s.Poly(A.det(method='domain-ge'),g)
            assert all(c>=0 for c in den.all_coeffs()) and den.degree()<=min(n-1,scaled.rank())
            y=s.cancel((rho.T*A.inv(method='DM')*r)[0])
            dy=s.fraction(s.cancel(s.diff(y,g)))[0]
            roots=s.Poly(dy,g).count_roots(0,s.oo) if dy!=0 else 0
            assert roots<=max(0,den.degree()-1)
            out.append(dict(states=n,trial=trial,denominator_degree=int(den.degree()),positive_critical_roots=int(roots),branch=str(y) if trial==0 else None))
    # Exact check of W(1,(1/Q),...,x^(k-1)/Q) and of the variable-ratio two-state failure case.
    q=1+2*g+g**3+5*g**4
    for k in range(1,5):
        funcs=[s.Integer(1)]+[g**j/q for j in range(k)]
        fac=(-1)**k*s.prod(s.factorial(j) for j in range(k))
        assert s.cancel(s.wronskian(funcs,g)*q**(k+1)-fac*s.diff(q,g,k))==0
    A=s.Matrix([[1+g,-g],[-g*g,1+g*g]])
    y=(A.inv()*s.Matrix([0,1]))[0]
    assert s.cancel(y-g/(1+g+g*g))==0 and s.diff(y,g).subs(g,1)==0
    ((RESEARCH / "triplet-ptz-vibronics/midnight-20261202")/'directed-turnovers.json').write_text(json.dumps(dict(samples=out,wronskian=True,two_rate_powers_counterexample=str(y)),indent=2)+'\n')


if __name__ == "__main__":
    main()
