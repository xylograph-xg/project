"""Bind a restricted rational LaTeX equality to a typed expression. Unsupported syntax fails closed."""
import ast
from itertools import combinations
import json
import re
import signal
import sys


# The worker runs on the main thread under the same POSIX platform as build.py.
FORMULA_SECONDS = 3


def _deadline(signum, frame):
    raise TimeoutError("单式数学绑定超时")


def _divide(a, b, guards):
    if b.is_zero is True:
        raise ValueError("分母恒为零")
    guards.append(b)
    return a/b


def bind(latex, spec, aliases):
    import sympy as sp
    if len(latex) > 4096 or len(spec["sympy_expr"]) > 2048 or len(spec["inputs"]) > 32:
        raise ValueError("表达式超过绑定规模限制")
    names = sorted(aliases,key=len,reverse=True)
    tokens = []
    text = re.sub(r"\s+", "",latex).rstrip(".,")
    while text:
        if len(tokens) >= 256:
            raise ValueError("公式记号过多")
        name = next((a for a in names if text.startswith(a)), None)
        if name:
            tokens.append(aliases[name]); text=text[len(name):]; continue
        token = re.match(r"\\frac|\\cdot|\d+|[=(){}/+*\-]",text)
        if not token: raise ValueError("unsupported LaTeX symbol")
        if len(token[0]) > 64:
            raise ValueError("整数过长")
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
        if pos >= len(tokens):
            raise ValueError("missing operand")
        t=tokens[pos];pos+=1
        if t in ("{","("): return group("}" if t=="{" else ")")
        if t==r"\frac":
            if tokens[pos:pos+1] != ["{"]: raise ValueError("missing numerator")
            n=atom()
            if tokens[pos:pos+1] != ["{"]: raise ValueError("missing denominator")
            return _divide(n, atom(), guards)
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
            if op=="/": v=_divide(v,w,guards)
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
        if len(sides) >= 8:
            raise ValueError("等式链过长")
        pos+=1;sides.append(expr())
    def rhs(n):
        if isinstance(n,ast.Name) and n.id in spec["inputs"]: return sp.Symbol(n.id)
        if isinstance(n,ast.Constant) and type(n.value) is int: return sp.Integer(n.value)
        if isinstance(n,ast.BinOp):
            a,b=rhs(n.left),rhs(n.right)
            if isinstance(n.op,ast.Add):return a+b
            if isinstance(n.op,ast.Sub):return a-b
            if isinstance(n.op,ast.Mult):return a*b
            if isinstance(n.op,ast.Div):return _divide(a,b,guards)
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
    if expr.has(sp.zoo, sp.nan, sp.oo, -sp.oo) or sp.cancel(expr) == 0:
        raise ValueError("表达式奇异或恒为零，无法计算对数灵敏度")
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
    import sympy as sp
    signal.signal(signal.SIGALRM, _deadline)
    for key,args in requests.items():
        dimensions = args.pop("dimensions", None)
        try:
            signal.setitimer(signal.ITIMER_REAL, FORMULA_SECONDS)
            check = bind(**args)
            result[key] = check
            if dimensions and check["passed"]:
                check["diagnostics"] = diagnostics(args["spec"], dimensions, registry)
        except (ValueError, ZeroDivisionError, SyntaxError, TimeoutError, RecursionError,
                sp.PolynomialError, pint.errors.PintError) as err:
            result[key]=dict(passed=False,reason=str(err))
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
    print(json.dumps(result))


if __name__=="__main__":main()
