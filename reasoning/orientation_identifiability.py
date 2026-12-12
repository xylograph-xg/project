"""Exact partial identification from calibrated external yield and a single lifetime."""
import sympy as sp


def orientation_signs(rates, detected_rates):
    """Return the closed feasible interval of b and endpoint derivative numerators."""
    r0, r1 = map(sp.Rational, rates)
    s0, s1 = map(sp.Rational, detected_rates)
    if not (0 < s0 <= r0 and 0 < s1 <= r1):
        raise ValueError("Require 0 < detected rate <= total rate at each endpoint")
    upper = min(r0 - s0, r1 - s1)
    intercept = s1*r0 - s0*r1
    return upper, intercept, intercept - upper*(s1-s0)


def verify():
    h, b, r0, r1, s0, s1 = sp.symbols("h b r0 r1 s0 s1", real=True)
    total = (1-h)*r0 + h*r1
    detected = (1-h)*s0 + h*s1
    optical = detected/(total-b)
    intrinsic = (total-b)/total
    if sp.cancel(intrinsic*optical - detected/total) != 0:
        raise ArithmeticError("efficiency factorization failed")
    numerator = s1*r0 - s0*r1 - b*(s1-s0)
    if sp.cancel(sp.diff(optical,h)*(total-b)**2 - numerator) != 0:
        raise ArithmeticError("derivative identity failed")
    print("symbolic residuals = 0")
    print("B, N(0), N(B) =", orientation_signs((2,4), ("1/2","6/5")))


if __name__ == "__main__":
    verify()
