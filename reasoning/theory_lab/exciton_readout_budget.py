"""Translate event yields and finite-age readout uncertainty into energy budgets."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from math import atanh, exp, tanh

from theory_lab.exciton_bandwidth_bound import edge
from theory_lab.exciton_basin_network import KB, OUT


def main():
    width = 160.
    eps = (1/300 - 1/330)/KB
    bound = width * edge(eps*width)[0]
    assert round(bound, 5) == .02759
    budget = 4*atanh(bound/width)
    # A two-point likelihood tilt attains the TV term.
    for oscillation in (.0007, .3, 2.):
        mass = 1/(1+exp(oscillation/2))
        tilted = mass*exp(oscillation)/(1-mass+mass*exp(oscillation))
        assert abs(tilted-mass-tanh(oscillation/4)) < 1e-14
    bins = json.loads((OUT/'uncertain-bins.json').read_text())
    row, = [r for r in bins if r['halfwidth_e'] == .01 and r['relative_f_halfwidth'] == .01]
    examples = []
    for log_ratio, hazard_span in ((.001, .001), (.002, .002)):
        # Both observed arms are read via a proxy; numerator is a signed difference.
        width_kbt = 2 + 2*row['halfwidth_e']
        readout = 2*width_kbt*tanh((log_ratio+hazard_span)/4)
        half = readout + 2*.0002 + .0003
        examples.append(dict(units='kBT', observation=-.010, floor=row['lower'],
                             log_weight_ratio_each=log_ratio, age_times_rate_span_each=hazard_span,
                             proxy_offset_error_each=.0002, statistical_halfwidth_difference=.0003,
                             observable_interval=[-.010-half, -.010+half],
                             excludes=(-.010+half < row['lower'])))
    eta = {'370': .85, '400': .98}
    return dict(thermal=dict(temperature_K=[300, 330], real_support_meV=width,
                             finite_bound_meV=bound, cubic_only_meV=eps**3*width**4/1024,
                             one_arm_log_ratio_budget=budget, one_arm_rate_ratio=exp(budget),
                             two_arm_log_ratio_each=4*atanh(bound/(2*width)),
                             delta_k_per_ns_if_10ns_single_arm=budget/10,
                             two_arm_equal_proxy_error_meV=bound/2),
                event_design={pump:dict(yield_nominal=value,
                                       unknown_event_interval_width_meV=(1-value)*width,
                                       required_dark_bright_gap_meV=bound/(1-value))
                              for pump,value in eta.items()},
                minimum_yield_for_unknown_dark_energy=1-bound/width,
                absorbed_ensemble_tv_floor_nominal=eta['400']-eta['370'],
                equal_guest_source_relative_formation=eta['370']/eta['400'],
                histogram_design=examples)


if __name__ == '__main__':
    values = main()
    (OUT/'material-budget.json').write_text(json.dumps(values, indent=2, allow_nan=False)+'\n')
    print(json.dumps(values, indent=2))
