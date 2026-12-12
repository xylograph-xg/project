"""重算统一距离缩放下的供体面积界。仅需 Python 标准库。"""
from fractions import Fraction as F
from math import exp, isclose
from research_paths import RESEARCH
import json

OUT = RESEARCH / "donor-distance-scale"


def deficit(x, groups):
    return sum(weight / (1 + u*x) for weight, u in groups)


def lower_weight(first, second, c):
    return (c - 1)*first*second / (c*second - first)


def verify():
    xs = [1, 2, 4]
    mixture = [(F(1, 2), F(1, 9)), (F(1, 2), F(9))]
    first, second, third = [deficit(x, mixture) for x in xs]
    weight = lower_weight(first, second, 2)
    u = (first - second) / (2*second - first)
    single = [(weight, u)]
    assert weight == F(91, 155) and u == F(27, 155)
    assert [deficit(x, single) for x in xs[:2]] == [first, second]
    predicted = deficit(4, single)
    assert third - predicted == F(173, 481) - F(91, 263) > 0
    middle = 1/second
    chord = (2/first + 1/third)/3
    threshold = (middle - chord)/(middle + chord)
    assert threshold == F(288, 35869)
    for error, expected in [(F(8, 1000), True), (F(81, 10000), False)]:
        assert (middle/(1+error) > chord/(1-error)) == expected
    # Independent exact check using integrated site lifetimes for unequal native rates.
    a, b = F(1), F(3)
    initial = a*weight / (a*weight + b*(1-weight))
    control = initial/a + (1-initial)/b
    for x in xs:
        mixed = initial/(a+a/(u*x)) + (1-initial)/b
        assert 1 - mixed/control == deficit(x, single)
    # Independent second differences of the Dexter reciprocal on both sides of βs=5.
    h = 1e-3
    for beta in (3, 7):
        def reciprocal(x):
            return 1 + exp(beta*x**(1/6))
        numeric = (reciprocal(1+h) - 2*reciprocal(1) + reciprocal(1-h))/h**2
        assert isclose(numeric, exp(beta)*beta*(beta-5)/36, rel_tol=2e-5)
    # Jensen bound and chord signs on exact rational mixtures (including silence).
    cases = 0
    for n in range(1, 10):
        for v in range(1, 10):
            groups = [(F(n, 12), F(1, 3)), (F(10-n, 12), F(v, 3))]
            d1, d2, d4 = [deficit(x, groups) for x in xs]
            assert lower_weight(d1, d2, 2) <= F(10, 12)
            assert (3/d2 - 2/d1 - 1/d4 > 0) == (v != 1)
            cases += 1
    return dict(x=xs, mixed_D=[str(d) for d in (first, second, third)],
                single_D=[str(deficit(x, single)) for x in xs],
                sharp_weight=str(weight), single_u=str(u), third_gap=float(third-predicted),
                relative_error_threshold=str(threshold), initial_weight_if_C_range_1_to_3=str(initial),
                exact_mixture_checks=cases, dexter_curvature_checks=2)


if __name__ == "__main__":
    result = verify()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "checks.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
