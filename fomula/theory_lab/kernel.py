"""Public two-state calibration. Candidate input is a bounded, declarative JSON tree."""
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pint
import sympy as sp

HERE = Path(__file__).resolve().parent
UNITS = pint.UnitRegistry()
RATE = ("a", "b", "d", "u", "rH", "rL")
NAMES = (*RATE, "H0", "L0")
SYMBOLS = dict(zip(NAMES, sp.symbols(" ".join(NAMES), nonnegative=True)))


@dataclass(frozen=True)
class Model:
    a: float
    b: float
    d: float
    u: float
    rH: float
    rL: float
    H0: float
    L0: float

    @classmethod
    def from_quantities(cls, raw):
        if set(raw) != set(NAMES):
            raise ValueError("expected exactly the eight named quantities")
        values = {}
        for name in NAMES:
            value, unit = raw[name]
            if type(value) not in (int, float) or not np.isfinite(value):
                raise ValueError("expected a finite real number")
            values[name] = UNITS.Quantity(value, unit).to("1/s" if name in RATE else "").magnitude
        m = cls(**values)
        if min(values.values()) < 0 or m.rH > m.a or m.rL > m.b:
            raise ValueError("unphysical rates or populations")
        if m.a*m.b + m.a*m.u + m.b*m.d <= 0:
            raise ValueError("infinite-time stability condition failed")
        return m


def expression(tree, env):
    """Only eight names and binary +, *, / are supported. No executable strings."""
    remaining = 64

    def visit(node, depth):
        nonlocal remaining
        remaining -= 1
        if remaining < 0 or depth > 12:
            raise ValueError("expression budget exceeded")
        if isinstance(node, str) and node in env:
            return env[node]
        if not isinstance(node, list) or len(node) != 3 or node[0] not in ("+", "*", "/"):
            raise ValueError("unsupported expression")
        left, right = visit(node[1], depth + 1), visit(node[2], depth + 1)
        if node[0] == "+":
            return left + right
        if node[0] == "*":
            return left * right
        if right == 0:
            raise ValueError("zero denominator")
        return left / right

    return visit(tree, 0)


def calibration(tree):
    a, b, d, u, rh, rl, h, l = SYMBOLS.values()
    matrix = sp.Matrix([[a+d, -u], [-d, b+u]])
    total = matrix.inv() * sp.Matrix([h, l])
    env = {name: UNITS.Quantity(1, "1/s" if name in RATE else "") for name in NAMES}
    expression(tree, env).to("")
    residual = sp.factor(expression(tree, SYMBOLS) - rh*total[0]/(rl*total[1]))
    return {"algebra": "PASS" if residual == 0 else "FAIL", "residual": str(residual),
            "characteristic": str(matrix.charpoly().as_expr()), "determinant": str(matrix.det()),
            "domain": "stable rates; all candidate and observable denominators nonzero"}


if __name__ == "__main__":
    spec = json.loads((HERE / "integral-ratio.json").read_text())
    print(json.dumps(calibration(spec["expression"]), indent=2))
