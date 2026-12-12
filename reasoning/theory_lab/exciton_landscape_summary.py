"""Summarize quenched samples with fixed held-out seeds and paired uncertainty."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import sqlite3
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

import numpy as np
from scipy.stats import t as student

from theory_lab.exciton_basin_network import KB, KAPPAS, OUT, TEMPS


def interval(values):
    values = np.asarray(values)
    mean = float(np.mean(values))
    half = float(student.ppf(.975, len(values)-1) * np.std(values, ddof=1) / np.sqrt(len(values)))
    return [mean, mean-half, mean+half]


def summarize_lattice():
    family = defaultdict(dict)
    digest = sha256(Path(__file__).with_name("exciton_basin_network.py").read_bytes()).hexdigest()
    with sqlite3.connect(OUT/'basins.sqlite3') as db:
        for d, side, model, seed, sha, raw in db.execute('select * from draws order by seed'):
            assert sha == digest
            family[d, side, model][seed] = np.array([r["offsets"] for r in json.loads(raw)])
    rows, held, paired = [], {}, {}
    at = TEMPS.index(270)
    for (d, side, model), samples in sorted(family.items()):
        seeds = sorted(samples)
        train = [s for s in seeds if s % 2 == 0]
        test = [s for s in seeds if s % 2]
        i = int(np.mean([samples[s][at] for s in train],axis=0).argmin())
        fixed = {s: samples[s][at,i] for s in test}
        shared = {s: samples[s][at,1] for s in test}
        name = f"{d}d-{side}-{model}"
        held[name] = shared
        values = list(fixed.values())
        rows.append(dict(name=name, sites=2*side**d, draws=len(samples), held=len(test),
                         chosen_k=KAPPAS[i], delta=interval(values),
                         fraction_below_minus_half=float(np.mean(np.array(values)<-.5)),
                         common_k=KAPPAS[1], common_delta=interval(list(shared.values())),
                         temperature_curve=[interval([samples[s][j,i] for s in test]) for j in range(len(TEMPS))]))
    for name, sample in held.items():
        root = name.rsplit('-',1)[0]+'-ma'
        if root == name or root not in held:
            continue
        common_seeds = sample.keys() & held[root].keys()
        paired[name] = interval([sample[s]-held[root][s] for s in sorted(common_seeds)])
    return dict(T=TEMPS, kappas=KAPPAS.tolist(), samples=sum(len(v) for v in family.values()),
                results=rows, common_k_paired_against_ma=paired)


def summarize_dos():
    family = defaultdict(list)
    digest = sha256(Path(__file__).with_name("exciton_basin_limits.py").read_bytes()).hexdigest()
    with sqlite3.connect(OUT/'finite-dos.sqlite3') as db:
        for n, law, seed, sha, raw in db.execute('select * from samples order by seed'):
            assert sha == digest
            family[n,law].append(json.loads(raw))
    result = []
    for (n,law), rows in sorted(family.items()):
        def column(key):
            return np.array([r[key] for r in rows])
        def roots(key):
            found = [row[key] for row in rows if row[key]]
            single = [r[0] for r in found if len(r)==1]
            return dict(any_fraction=len(found)/len(rows), multi_count=len(found)-len(single),
                        single_quantiles=np.quantile(single,[.1,.5,.9]).tolist() if single else [])
        expected = 65-50**2/(KB*270)*(1-column('ipr_a_270'))
        result.append(dict(n=n,law=law,draws=len(rows),offset=interval(column('offset_270')),
                           negative_fraction=float(np.mean(column('offset_270')<0)),
                           ipr_a=float(np.mean(column('ipr_a_270'))),
                           gaussian_ibp=interval(column('internal_a_270')-expected) if law=='gaussian' else None,
                           mirror=roots('null_uniform'), mirror_600=roots('null_600'),
                           internal_cross=roots('mean_cross')))
    return result


if __name__ == '__main__':
    (OUT/'ensembles.json').write_text(json.dumps(dict(lattice=summarize_lattice(), dos=summarize_dos()),
                                               indent=2, allow_nan=False)+'\n')
