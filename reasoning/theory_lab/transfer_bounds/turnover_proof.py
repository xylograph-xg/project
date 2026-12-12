"""Exact rational Markov generators attaining the maximum number of branch extrema."""
import json
from research_paths import RESEARCH
import sympy as s


def main():
    g=s.Symbol('g',positive=True)
    out=[]
    for n in range(3,8):
        pi=s.ones(n,1)/n
        d=s.Matrix([4]+[1]*(n-1))
        V=s.diag(*[pi[j]*d[j] for j in range(n)])
        # A symmetric path with distinct positive edge weights. Only the first exit differs.
        L=s.zeros(n)
        for j in range(n-1):
            b=s.eye(n)[:,j]-s.eye(n)[:,j+1]
            L+=(j+1)*b*b.T/n
        roots=[s.Integer(3)**(2*j-n+3) for j in range(n-2)]
        response=[]
        for t in roots:
            A=(V+t*L).inv()
            response.append((-V*A*L*A*pi).T)
        constraints=s.Matrix.vstack(*response)
        assert constraints.rank()==n-2
        direction=next(z for z in constraints.nullspace() if len(set(z))>1)
        u=s.ones(n,1)/20+(direction-s.ones(n,1)*min(direction))*s.Rational(9,10)/(max(direction)-min(direction))
        assert 0<min(u)<=max(u)<1
        # Fraction-free neighboring-state equations in a separate, backward formulation.
        Y=s.cancel((pi.T*(V+g*L).inv(method='DM')*V*u)[0])
        deriv=s.factor(s.diff(Y,g))
        poly=s.Poly(s.fraction(deriv)[0],g)
        assert poly.count_roots(0,s.oo)==n-2
        assert all(s.simplify(deriv.subs(g,t))==0 and s.diff(deriv,g).subs(g,t)!=0 for t in roots)
        ys=[Y.subs(g,0),*(Y.subs(g,t) for t in roots),s.limit(Y,g,s.oo)]
        heights=[abs(float(b-a)) for a,b in zip(ys,ys[1:])]
        out.append(dict(n=n,wanted_turns=[str(t) for t in roots],d=list(map(int,d)),branch_fraction=list(map(str,u)),
                        Y=str(Y),derivative=str(deriv),positive_derivative_roots=n-2,
                        ordered_yields=list(map(float,ys)),min_adjacent_change= min(heights)))
    path=(RESEARCH / "triplet-ptz-vibronics/midnight-20261202")/'turnover-exact.json'
    path.write_text(json.dumps(out,indent=2)+'\n')


if __name__ == "__main__":
    main()
