"""First PH gate compared with a matched pure-PH reference by discordant color pairs."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
import json
from pathlib import Path

from theory_lab.npb_photon_balance import OUT
from theory_lab.npb_step_flux import write_receipt
from theory_lab.npb_subband import photon_plan


def design(w, u):
    factor = 1 - (1-u)*w
    upper = factor / (1+factor)
    plan = photon_plan(upper, .5)
    # Disjoint red events, a valid extremal coupling attaining the bound exactly.
    g = .4
    extremal = dict(both_red=0., target_only=factor*g, reference_only=g, neither=1-(1+factor)*g)
    return dict(w_floor=w, h_over_g_upper=u, target_over_reference_red_max=factor,
                discordant_target_only_upper=upper, zero_leak_discordant_probability=.5,
                discordant_count_plan=plan, attaining_joint_probabilities=extremal)


def classify(path, plan):
    discordant = only_target = total = 0
    with path.open() as pairs:
        for line in pairs:
            record = tuple(line.split())
            if len(record) != 2 or any(x not in ('0', '1') for x in record):
                raise ValueError('Expected two 0/1 marks per row, reference then target')
            total += 1
            reference, target = record
            if reference != target:
                discordant += 1
                only_target += int(target)
            if discordant == plan['parent_signal_photons']:
                break
    decision = 'inconclusive'
    if discordant == plan['parent_signal_photons']:
        decision = 'leak_endpoint' if only_target <= plan['cutoff'] else 'pure_endpoint'
    return dict(input_pairs_used=total, discordant_pairs=discordant, target_only_red=only_target,
                decision=decision)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pairs', type=Path, help='Acquisition-order rows, reference and target color flags')
    args = parser.parse_args()
    early = json.loads((OUT/'early-pair-subband.json').read_text())
    result = design(early['first_gate_w_floor_for_this_pair'], early['h_over_g_upper'])
    if args.pairs:
        print(json.dumps(classify(args.pairs, result['discordant_count_plan']), indent=2))
    else:
        write_receipt(OUT/'paired-color.json', result)


if __name__ == '__main__':
    main()
