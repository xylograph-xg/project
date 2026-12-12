"""Summarize matched morphologies, a joint lifetime/yield bound and source tables."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import xml.etree.ElementTree as ET

import numpy as np
from scipy.spatial import ConvexHull
from theory_lab.exciton_basin_network import KB, OUT
from theory_lab.exciton_equilibrium_order import eq
from theory_lab.exciton_landscape_summary import interval
from theory_lab.exciton_morphology import KAPPAS
from theory_lab.exciton_partition_bound import forest


def morphology():
    digest=sha256(Path(__file__).with_name("exciton_morphology.py").read_bytes()).hexdigest()
    runs=defaultdict(dict)
    with sqlite3.connect(OUT/'morphology.sqlite3') as db:
        for seed,sha,row in db.execute('select seed,sha,data from samples order by seed'):
            assert sha==digest
            for r in json.loads(row):
                runs[r['cell'],r['radius'],r['interface']][seed]=np.array(r['delta'])
    out=[]
    for (cell,radius,eta),samples in sorted(runs.items()):
        common=sorted(samples)
        assert len(common)==512
        v=np.array([samples[s] for s in common]); ref=runs[cell,1,eta]
        paired=v-np.array([ref[s] for s in common])
        out.append(dict(cell=cell,radius=radius,interface=eta,n=len(common),
                        k=KAPPAS,delta=[interval(y) for y in v.T],
                        difference_to_nearest=[interval(y) for y in paired.T]))
    return out


def joint():
    e=np.array([0.,20.,45.,85.]);q=np.ones(4)/4;pi=eq(e,1/(KB*300))
    k=np.array([.08,.16,.4,1.1]); r=np.array([.012,.13,.06,.75])
    edges=[(0,1),(1,2),(2,3),(0,3)]
    _,parts=forest(pi,k,q,edges,np.ones(len(edges)))
    pairs=np.array([[p.sum(),r@p] for p in parts.values()])
    hull=ConvexHull(pairs)
    t=6.
    lower=max(-(a*t+c)/b for a,b,c in hull.equations if b<0)
    upper=min(-(a*t+c)/b for a,b,c in hull.equations if b>0)
    assert lower < upper
    return dict(energy_meV=e.tolist(),temperature_K=300,edges_zero_based=edges,
                losses_per_us=k.tolist(),radiative_per_us=r.tolist(),
                patches=len(parts),hull_tau_us_yield=pairs[hull.vertices].tolist(),
                tau_us=t,yield_bounds=[lower,upper])


def source_table():
    xml=OUT/'nfa-source.xml'
    root=ET.parse(xml)
    result=[]
    for row in root.findall('.//table-wrap//tbody/tr'):
        c=[''.join(col.itertext()).strip() for col in row]
        if len(c)!=10:continue
        result.append(dict(material=c[0],film_shift_meV=float(c[1]),
                           absorption_width_fit_meV=float(c[2]),
                           emission_shift_fit_meV=float(c[6].rstrip('d')),
                           emission_width_fit_meV=float(c[7]),special_peak_method=c[6].endswith('d')))
    assert len(result)==6
    return dict(doi='10.1039/D5MH00547G',table=1,sha256=sha256(xml.read_bytes()).hexdigest(),rows=result)


if __name__=='__main__':
    x=dict(morphology=morphology(),lifetime_yield=joint(),nfa=source_table())
    (OUT/'crosschecks.json').write_text(json.dumps(x,indent=2,allow_nan=False)+'\n')
