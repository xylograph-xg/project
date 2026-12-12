"""Three translated delay samples from the two PM6:Y6 nanoparticle TA archives."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

from hashlib import md5
import json
import tarfile

import numpy as np
from scipy.integrate import trapezoid

from theory_lab.exciton_basin_network import OUT

BANDS = [(600, 620), (665, 685)]
PUMPS = [(400, '16fb1440ef35dcb45db73f1f0805d096', ('0-067mW', '0-12mW')),
         (800, 'ea6526336031090d9c32b658b7f73341', ('0-41uW', '0-8uW'))]


def band_average(wavelength, values, lower, upper):
    inside = (wavelength > lower) & (wavelength < upper)
    grid = np.r_[lower, wavelength[inside], upper]
    return np.array([trapezoid(np.interp(grid, wavelength, col), grid) / (upper - lower)
                     for col in values.T])


def read_column(wave, checksum, power):
    archive = OUT / f'TA-PM6Y6-{wave}nm.tar.gz'
    assert md5(archive.read_bytes()).hexdigest() == checksum
    with tarfile.open(archive) as data:
        name, = [n for n in data.getnames() if n.endswith(f'_{power}_Corrected.csv')]
        table = np.loadtxt(data.extractfile(name), delimiter=',')
    time, wavelength = table[0, 1:], table[1:, 0]
    assert np.all(np.diff(time) >= 0) and np.all(np.diff(wavelength) > 0)
    bands = np.array([band_average(wavelength, table[1:, 1:], *b) for b in BANDS])
    idx = [np.argmin(abs(time - center)) for center in (4.5, 7., 9.5)]
    assert all(np.count_nonzero(time == time[i]) == 1 for i in idx)
    assert np.allclose(np.diff(time[idx]), 2.5, atol=1e-9, rtol=0)
    baseline = bands[:, (time >= -3) & (time <= -1)]
    bg = baseline.mean(axis=1)
    return dict(member=name, delays_ps=time[idx].tolist(), background=bg.tolist(),
                background_max_deviation=np.max(abs(baseline-bg[:, None]), axis=1).tolist(),
                negative_delay_samples=baseline.shape[1], bands_at_gates=bands[:, idx].tolist())


def score(y):
    y0, y1, y2 = y
    predicted = y1 @ np.linalg.solve(y0, y1)
    gain = np.vdot(y2, predicted) / np.vdot(predicted, predicted)
    rows = np.sum(y2 * predicted, axis=1) / np.sum(predicted**2, axis=1)
    scale = np.max(abs(y))
    h = np.block([[y0, y1], [y1, y2]])
    singular = np.linalg.svd(h, compute_uv=False)
    # For signed TA an unrestricted endpoint readout change is an alternative.
    change = np.linalg.solve(predicted.T, y2.T).T
    def residual(x):
        return float(np.linalg.norm(y2 - x) / np.linalg.norm(y2))
    return dict(matrices=y.tolist(), peak=float(scale), condition_first=np.linalg.cond(y0),
                singular_values=singular.tolist(), all_entry_noise_floor_fraction=singular[2]/(4*scale),
                fixed_residual=residual(predicted), scalar_gain=gain,
                scalar_residual=residual(max(0, gain)*predicted), row_gains=rows.tolist(),
                row_residual=residual(np.maximum(0, rows)[:, None]*predicted),
                exact_last_readout_matrix=change.tolist(),
                last_readout_spectral_distance=np.linalg.norm(change - np.eye(2), 2))


def main():
    cases = []
    for level in (0, 1):
        columns = [read_column(w, md, powers[level]) for w, md, powers in PUMPS]
        raw = np.stack([np.array(c['bands_at_gates']).T for c in columns], axis=2)
        bg = np.array([c['background'] for c in columns]).T
        cases.append(dict(columns=columns, subtracted=score(raw-bg), uncorrected=score(raw)))
    return dict(doi='10.25909/23812155.v1', bands_nm=BANDS,
                column_order_nm=[400, 800], dose_order=['lowest', 'next lowest'], cases=cases)


if __name__ == '__main__':
    (OUT/'material-gates.json').write_text(json.dumps(main(), indent=2, allow_nan=False)+'\n')
