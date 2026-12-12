"""Test pump fluence proportionality and a pure-spectrum mixture on PM6:Y6 data."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import csv
import io
import json
import tarfile
from hashlib import md5

import numpy as np
from scipy.optimize import nnls

from theory_lab.exciton_material_gates import OUT, PUMPS, read_column


def dose(wave, checksum, powers, labels):
    reference = None
    rows = []
    for power, label in zip(powers, labels):
        col = read_column(wave, checksum, label)
        value = np.array(col['bands_at_gates']) - np.array(col['background'])[:, None]
        if reference is None:
            reference = value
        gain = np.vdot(reference, value) / np.vdot(reference, reference)
        rows.append(dict(member=col['member'], delays_ps=col['delays_ps'],
                         power_ratio=power/powers[0], free_gain=gain,
                         power_residual=np.linalg.norm(value-reference*power/powers[0])/np.linalg.norm(value),
                         shape_residual=np.linalg.norm(value-gain*reference)/np.linalg.norm(value)))
    return rows


def absorption():
    path = OUT/'Steady-state-abs-emission.tar.gz'
    assert md5(path.read_bytes()).hexdigest() == 'f6544bde285f5c025533e595ad4eadbb'
    with tarfile.open(path) as data:
        name, = [s for s in data.getnames() if 'September' in s]
        rows = list(csv.reader(io.TextIOWrapper(data.extractfile(name))))
    arr = np.array([[float(r[i]) for i in (0, 1, 5, 9, 13)]
                    for r in rows[2:] if len(r)>13 and all(r[i].strip() for i in (0, 1, 5, 9, 13))
                    and r[0].replace('.', '', 1).isdigit()])
    # Files label even columns as wavelength. Verify all four records are aligned.
    for r in rows[2:2+len(arr)]:
        assert max(abs(float(r[0])-float(r[i])) for i in (4, 8, 12)) < 1e-5
    wave = arr[:, 0]
    pure_y, pure_p, blend = (arr[:, 1:4] - arr[:, 4:5]).T
    domain = (wave >= 399) & (wave <= 801)
    pure = np.column_stack((pure_y, pure_p))
    scale, residual = nnls(pure[domain], blend[domain])
    pumps = []
    for target in (400, 800):
        j = np.argmin(abs(wave-target))
        y, p = pure[j]
        fit_y, fit_p = scale*pure[j]
        pumps.append(dict(nearest_nm=wave[j], corrected_OD_Y6=y, corrected_OD_PM6=p,
                          corrected_OD_blend=blend[j], equal_mix_OD=(p+y)/2,
                          PM6_share_equal=p/(p+y), PM6_share_fitted=fit_p/(fit_p+fit_y),
                          fitted_OD=fit_p+fit_y))
    return dict(member=name, window_nm=[399,801], points=int(domain.sum()), pumps=pumps,
                fitted_weights_Y6_PM6=scale.tolist(), fit_relative_l2=residual/np.linalg.norm(blend[domain]),
                equal_weight_relative_l2=np.linalg.norm((pure.mean(axis=1)-blend)[domain])/
                                         np.linalg.norm(blend[domain]))


if __name__ == '__main__':
    # Measured powers at the power meter frequency, from each Pulse_Energies.xlsx.
    doses = [dose(400, PUMPS[0][1], [.0671,.121,.256,.552,1.11],
                  ['0-067mW','0-12mW','0-25mW','0-55mW','1-11mW']),
             dose(800, PUMPS[1][1], [.0405,.082,.16,.36,.73],
                  ['0-41uW','0-8uW','1-6uW','3-6uW','7-3uW'])]
    result = dict(doses=doses, absorption=absorption())
    (OUT/'material-pumps.json').write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
    print(result['absorption'])
    for rows in doses:
        print([(round(r['power_residual'], 4), round(r['shape_residual'], 4)) for r in rows])
