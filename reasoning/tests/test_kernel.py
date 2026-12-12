import json

import pint
import pytest

from theory_lab.kernel import HERE, Model, NAMES, RATE, calibration, expression
from theory_lab.reference import photon_counts


TREE = json.loads((HERE / "integral-ratio.json").read_text())["expression"]


def quantities(**changes):
    base = dict(a=3, b=1, d=1, u=2, rH=1, rL=0.5, H0=1, L0=1)
    base.update(changes)
    return {k: (v, "1/s" if k in RATE else "") for k, v in base.items()}


@pytest.mark.parametrize("changes,end", [
    ({}, 50), ({"H0": 0}, 50), ({"d": 0, "u": 0}, 50),
    ({"a": 1e-6, "b": 2e-6, "rH": 1e-6, "rL": 1e-6}, 4e7),
    ({"b": 0, "rL": 0}, 60)])
def test_integral_against_flux_ode(changes, end):
    m = Model.from_quantities(quantities(**changes))
    h, l, ph, pl = photon_counts(m, end)
    assert abs(h) + abs(l) < 1e-9
    if pl == 0:
        with pytest.raises(ValueError, match="zero denominator"):
            expression(TREE, vars(m))
    else:
        assert expression(TREE, vars(m)) == pytest.approx(ph/pl, rel=3e-8)


@pytest.mark.parametrize("changes", [{"d": -1}, {"a": 0, "b": 0, "rH": 0, "rL": 0},
                                      {"rH": 4}, {"H0": -1}, {"u": float("nan")}])
def test_invalid_domain(changes):
    with pytest.raises(ValueError):
        Model.from_quantities(quantities(**changes))


def test_units():
    raw = quantities()
    raw["a"] = (0.003, "1/ms")
    assert Model.from_quantities(raw).a == pytest.approx(3)
    raw["u"] = (2, "m")
    with pytest.raises(pint.DimensionalityError):
        Model.from_quantities(raw)
    with pytest.raises(pint.DimensionalityError):
        calibration(["+", "a", "H0"])


def test_expression_rejections():
    assert calibration(TREE)["algebra"] == "PASS"
    assert calibration(["/", "rH", "rL"])["algebra"] == "FAIL"
    for tree in (["call", "a", "b"], "unknown"):
        with pytest.raises(ValueError):
            expression(tree, dict.fromkeys(NAMES, 1))
    with pytest.raises(ValueError, match="zero denominator"):
        expression(TREE, vars(Model.from_quantities(quantities(d=0, L0=0))))
