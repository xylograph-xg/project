"""Bind a restricted rational LaTeX equality to a typed expression. Unsupported syntax fails closed."""
import ast
from itertools import combinations
import json
import re
import sys


def bind(latex, spec, aliases):
    import sympy as sp
    names = sorted(aliases,key=len,reverse=True)
    tokens = []
    text = re.sub(r"\s+", "",latex).rstrip(".,")
    while text:
        name = next((a for a in names if text.startswith(a)), None)
        if name:
            tokens.append(aliases[name]); text=text[len(name):]; continue
        token = re.match(r"\\frac|\\cdot|\d+|[=(){}/+*\-]",text)
        if not token: raise ValueError("unsupported LaTeX symbol")
        tokens.append(token[0]); text=text[token.end():]
    pos = 0
    guards = []
    def group(end):
        nonlocal pos
        v = expr()
        if pos>=len(tokens) or tokens[pos]!=end: raise ValueError("missing group delimiter")
        pos+=1
        return v
    def atom():
        nonlocal pos
        t=tokens[pos];pos+=1
        if t in ("{","("): return group("}" if t=="{" else ")")
        if t==r"\frac":
            if tokens[pos]!="{": raise ValueError("missing numerator")
            n=atom()
            if tokens[pos]!="{": raise ValueError("missing denominator")
            d=atom();guards.append(d)
            return n/d
        if t.isdecimal(): return sp.Integer(t)
        if t in aliases.values(): return sp.Symbol(t)
        if t=="-": return -atom()
        raise ValueError("unsupported atom")
    def product():
        nonlocal pos
        v=atom()
        while pos<len(tokens) and tokens[pos] not in ("=",")","}","+","-"):
            op=tokens[pos]
            if op in ("/","*",r"\cdot"):pos+=1
            w=atom()
            if op=="/":guards.append(w);v/=w
            else:v*=w
        return v
    def expr():
        nonlocal pos
        v=product()
        while pos<len(tokens) and tokens[pos] in ("+","-"):
            op=tokens[pos];pos+=1
            w=product();v=v+w if op=="+" else v-w
        return v
    sides=[expr()]
    while pos<len(tokens):
        if tokens[pos]!="=": raise ValueError("expected equality")
        pos+=1;sides.append(expr())
    def rhs(n):
        if isinstance(n,ast.Name) and n.id in spec["inputs"]: return sp.Symbol(n.id)
        if isinstance(n,ast.Constant) and type(n.value) is int: return sp.Integer(n.value)
        if isinstance(n,ast.BinOp):
            a,b=rhs(n.left),rhs(n.right)
            if isinstance(n.op,ast.Add):return a+b
            if isinstance(n.op,ast.Sub):return a-b
            if isinstance(n.op,ast.Mult):return a*b
            if isinstance(n.op,ast.Div):guards.append(b);return a/b
        raise ValueError("unsupported expression")
    target=sp.Symbol(spec["output"])
    expected=rhs(ast.parse(spec["sympy_expr"],mode="eval").body)
    for left,right in combinations(sides,2):
        num,_=sp.fraction(sp.together(left-right))
        p=sp.Poly(num,target)
        if p.degree()==1:
            a,b=p.all_coeffs()
            if sp.cancel(-b/a-expected)==0:
                return dict(passed=True,nonzero=sorted({str(sp.factor(x)) for x in [*guards,a] if x.free_symbols}))
    return dict(passed=False,reason="原式未推出登记的有理表达式")


def diagnostics(spec, dimensions, registry):
    """Dimensionless monomial basis and partial elasticities for a bound equality."""
    import sympy as sp
    names = [*spec["inputs"], spec["output"]]
    symbols = {name: sp.Symbol(name) for name in names}
    units = [registry.get_dimensionality(dimensions[name]) for name in names]
    bases = sorted({base for unit in units for base in unit})
    matrix = sp.zeros(len(bases), len(names))
    for i, base in enumerate(bases):
        for j, unit in enumerate(units):
            matrix[i, j] = sp.Rational(str(unit.get(base, 0)))
    groups = [str(sp.prod(symbols[q]**power for q, power in zip(names, vector)))
              for vector in matrix.nullspace()]
    # bind() has already validated the arithmetic AST against these exact inputs.
    expr = sp.sympify(spec["sympy_expr"], locals=symbols)
    elasticities = {q: str(sp.factor(symbols[q]*sp.diff(expr, symbols[q])/expr))
                    for q in spec["inputs"]}
    pivots = set(matrix.rref()[1])
    free = [j for j in range(len(names)) if j not in pivots]
    substitutions = {symbols[q]: 1 for j,q in enumerate(names) if j in pivots}
    substitutions.update({symbols[names[j]]: sp.Symbol(f"Pi{i+1}") for i,j in enumerate(free)})
    normalized = str(sp.factor(expr.xreplace(substitutions)))
    return dict(pi_basis=groups, pi_equation=f"{substitutions[symbols[spec['output']]]} = {normalized}",
                log_elasticity=elasticities,
                domain="固定其他独立输入；对数灵敏度要求相应输入与输出为正，归一化分母非零")


def main():
    requests=json.load(sys.stdin); result={}
    import pint
    registry = pint.UnitRegistry()
    for key,args in requests.items():
        dimensions = args.pop("dimensions", None)
        try:
            check = bind(**args)
            result[key] = check
            if dimensions and check["passed"]:
                check["diagnostics"] = diagnostics(args["spec"], dimensions, registry)
        except (ValueError,IndexError,ZeroDivisionError,SyntaxError) as err:
            result[key]=dict(passed=False,reason=str(err))
    print(json.dumps(result))


if __name__=="__main__":main()
