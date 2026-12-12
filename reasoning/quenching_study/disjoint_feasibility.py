"""Measured magnitude of the disjoint-window identity and support of archived far-field modes."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.integrate import quad

from .disjoint_windows import OUT,log_cross
from .same_film import RUN,PUMPS,field,intensity


def fractions(channel,intervals):
    wave=field(10.,channel)
    fun=lambda x:intensity(wave,x)
    norm=quad(fun,0.,10.)[0]
    return [quad(fun,a,b)[0]/norm for a,b in intervals]


def main():
    development=json.loads((OUT/'development.json').read_text())
    a,b,c,d=development['starts'];w=development['width']
    cut=(b+w+c)/2
    intervals=[(0.,cut),(cut,10.)]+[(x,x+w) for x in (a,b,c,d)]
    groups={}
    for name,channels in [('pump',PUMPS),('detect',[(l,ang) for l in (500,520,540,560)
                                                   for ang in (0,30,45,60)])]:
        data=np.array([fractions(ch,intervals) for ch in channels])
        groups[name]=dict(channels=channels,maximum_mass_fraction=data.max(axis=0).tolist(),
                          attaining_channel=[channels[i] for i in data.argmax(axis=0)])
    rows=[]
    for path in sorted(OUT.glob('validation-*.json')):
        vals=json.loads(path.read_text())
        matrices=np.array([r['signals'] for r in vals])
        cr=log_cross(matrices.mean(axis=0))
        controls=vals[0]
        leakage=controls['leakage_examples'][0]
        # For independent, equal expected counts per positive cross response.
        N=(1.95996398454*2/cr)**2
        rows.append(dict(file=path.name,n=len(vals),log_cross=cr,minmax_individual=[
                    min(r['log_cross'] for r in vals),max(r['log_cross'] for r in vals)],
                    max_per_signal_relative_error=np.tanh(abs(cr)/4),
                    asymptotic_count_each_95_halfwidth=N,
                    scalar_check=controls['scalar_variable_D_and_k_max_log_cross'],
                    one_side=controls['lateral_only_on_one_side'],scalar_false_signal=leakage))
    (RUN/'disjoint-feasibility.json').write_text(json.dumps(dict(cut=cut,intervals=intervals,
            archived_fields=groups,validations=rows),indent=2,allow_nan=False)+'\n')
    print(groups['pump']['maximum_mass_fraction'],groups['detect']['maximum_mass_fraction'])

if __name__=='__main__':
    main()
