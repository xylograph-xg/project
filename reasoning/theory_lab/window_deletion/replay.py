"""Recompute the report from local inputs. Never rewrite prospective prediction locks."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import subprocess
import sys

from theory_lab.window_deletion.channel_audit import RUN, SOURCE
from theory_lab.window_deletion.catalog import digest
from theory_lab.window_deletion import holdout_predictions
from theory_lab.window_deletion import hu_observations
from theory_lab.window_deletion.verify import compare_nested


def verify_archives():
    for lock in sorted(RUN.glob('*.sha256')):
        for line in lock.read_text().splitlines():
            checksum, name = line.split(None,1)
            assert digest(RUN/name.strip())==checksum, (lock.name,name)
    for module, name in [(holdout_predictions,'hu-prediction.json'),(hu_observations,'hu-observations.json')]:
        # Regenerate from the publisher's table or workbook in memory.
        compare_nested(module.calculate(),json.loads((RUN/name).read_text()))


def main():
    verify_archives()
    steps = ('channel_audit background zou_trace hua_trace window_bounds reversible_example '
             'rate_intervals uniformized subdivide preparation calibration_budget count_design '
             'selective_quench quench_certificate ta_shape main_figure figure_consistency '
             'window_sensitivity late_channel two_mode_bounds tolerance first_hit ta_compatibility '
             'score evidence_figure').split()
    for step in steps:
        subprocess.run([sys.executable,str(SOURCE/(step+'.py'))],check=True)
    for step in ('precision_check','rounding_check'):
        subprocess.run([sys.executable,str(SOURCE/(step+'.py'))],check=True)
    verify_archives()
    for step in ('catalog','verify','catalog'):
        subprocess.run([sys.executable,str(SOURCE/(step+'.py'))],check=True)


if __name__=='__main__':
    main()
