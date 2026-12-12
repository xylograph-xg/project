"""Replay the fluorescence-only RISC intervals for Tsuchiya et al. (2025), SI Tables 4–5."""
import json
import math
from research_paths import RESEARCH
from statistics import mean


RUN = RESEARCH / "triplet-transfer-rates"
KB_MEV = 0.08617333262145


def rate_interval(row):
    fast, slow = row["k_p_s"], row["k_d_s"]
    fast_weight = row["A_p"] / (row["A_p"] + row["A_d"])
    slow_weight = 1 - fast_weight
    yield_pl = row["PLQY_percent"] / 100
    assert fast > slow > 0 and 0 < fast_weight < 1 and 0 < yield_pl <= 1
    singlet_exit = fast_weight * fast + slow_weight * slow
    triplet_exit = slow_weight * fast + fast_weight * slow
    product = fast_weight * slow_weight * (fast - slow) ** 2
    radiative = yield_pl / (fast_weight / fast + slow_weight / slow)
    lower = product / (singlet_exit - radiative)
    upper = triplet_exit
    if yield_pl == 1:
        assert math.isclose(lower, upper)
        lower = upper
    assert 0 < lower <= upper

    # Reconstruct the decay poles, prompt amplitude and integrated fluorescence
    # from microscopic rates at both extremes of the loss allocation.
    for risc in (lower, upper):
        isc = product / risc
        assert min(singlet_exit - radiative - isc, triplet_exit - risc) >= -1e-6
        trace = singlet_exit + triplet_exit
        determinant = singlet_exit * triplet_exit - isc * risc
        split = math.sqrt(trace**2 - 4 * determinant)
        p, d = (trace + split) / 2, (trace - split) / 2
        for actual, reference in ((p, fast), (d, slow), ((singlet_exit-d)/(p-d), fast_weight),
                                  (radiative * triplet_exit / determinant, yield_pl)):
            assert math.isclose(actual, reference, rel_tol=1e-10)
    return [lower, upper]


def slope_check():
    temperature = 300
    beta = 1 / (KB_MEV * temperature)
    gap = math.log(3) / beta
    channel_slope = 5  # meV
    def log_rate(inverse_energy, gap_slope):
        temp = 1 / (KB_MEV * inverse_energy)
        delta = gap + gap_slope * (temp - temperature)
        return -channel_slope * inverse_energy - math.log1p(math.exp(-inverse_energy * delta))

    fraction = 1 / (1 + math.exp(-beta * gap))
    for gap_slope in (0, 0.1):
        h = 1e-7
        numerical = -(log_rate(beta+h, gap_slope)-log_rate(beta-h, gap_slope)) / (2*h)
        expected = channel_slope - (1-fraction) * (gap - temperature * gap_slope)
        assert math.isclose(numerical, expected, abs_tol=1e-7)
    return channel_slope - (1-fraction) * gap


def main():
    rows = json.loads((RUN / "observations.json").read_text())["rows"]
    by_solvent = {}
    for row in rows:
        series = by_solvent.setdefault(row["solvent"], {})
        assert row["T_K"] not in series
        series[row["T_K"]] = rate_interval(row)
    ratios = {}
    temperatures = range(250, 301, 10)
    for solvent, series in by_solvent.items():
        assert set(series) == set(temperatures)
        low, high = series[250]
        warm_low, warm_high = series[300]
        ratios[solvent] = [low / warm_high, high / warm_low]

    # Same temperatures and equal weights for both linear regressions.
    xs = [1 / t for t in temperatures]
    ys = [math.log(t) / 2 for t in temperatures]
    offset = -KB_MEV * sum((x-mean(xs))*(y-mean(ys)) for x,y in zip(xs,ys)) / sum((x-mean(xs))**2 for x in xs)
    print(json.dumps(dict(intervals_per_second=by_solvent, ratio_250_to_300=ratios,
                          example_local_slope_meV=slope_check(), marcus_plot_offset_meV=offset),
                     indent=2))


if __name__ == "__main__":
    main()
