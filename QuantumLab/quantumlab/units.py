"""Codata constants supplied by the installed SciPy, recorded with each conversion."""

from scipy.constants import c, h, elementary_charge, physical_constants
import math
from .report import EH, FACTORS


def convert(value, source, target):
    dip = {
        "Debye": 1.0,
        "e a0": elementary_charge * physical_constants["Bohr radius"][0] / (1e-21 / c),
    }
    if not math.isfinite(value):
        raise ValueError("finite value required")
    if source in dip and target in dip:
        factor = dip[source] / dip[target]
        result = value * factor
        operation = f"multiply by {factor}"
    else:
        if source not in {*FACTORS, "nm"} or target not in {*FACTORS, "nm"}:
            raise ValueError("incompatible units")
        hc = h * c * 1e9 / EH
        if "nm" in (source, target) and value <= 0:
            raise ValueError(
                "photon wavelength conversion requires positive energy or wavelength"
            )
        eh = hc / value if source == "nm" else value / FACTORS[source]
        result = hc / eh if target == "nm" else eh * FACTORS[target]
        operation = dict(factors_per_Eh=FACTORS, hc_Eh_nm=hc, intermediate_Eh=eh)
    return dict(
        original=value,
        original_unit=source,
        value=result,
        unit=target,
        operation=operation,
    )
