"""Figure checks and conditional upper/lower bounds; launch from project root."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from quenching_charge import ETL, PL, SHEETS, envelope, strongest, Film, OUT, optical_constants, pump

def required_spill(film, b, dose, target, min_dose, max_target):
    all_sites = film.x >= 0
    outside = film.x > 2
    # The low-dose near-only minimizer gives the low-loss witness for every cap.
    low_near = envelope(film,b,~outside,min_dose)['min_loss']
    if low_near > max_target:
        all_min = envelope(film,b,all_sites,min_dose)['min_loss']
        if all_min > max_target:
            return 'incompatible at any location'
        raise ValueError('A lower-envelope solve under the spill constraint is needed')
    near = envelope(film,b,~outside,dose)
    if near['max_feasible'] >= target:
        return [0,0]
    if strongest(film,b,all_sites,dose)['max_feasible'] < target:
        return None
    lo, hi = 0., 1.
    for _ in range(11):
        mid = (lo+hi)/2
        res = strongest(film,b,all_sites,dose,outside,mid)
        if res['max_upper'] < target:
            lo = mid
        elif res['max_feasible'] >= target:
            hi = mid
        else:
            break
    return [lo,hi]

def main():
    data = json.loads((OUT/'figures.json').read_text())
    nk=optical_constants()
    fig_replay, boxes, spill = [], [], []
    film=Film()
    for i,row in enumerate(data):
        # Paper plotted observable values checked against notebook; blue model retained separately.
        assert abs(row['sigma']-SHEETS[i])<.0001 and abs(row['pl']-PL[i])<.00002
        published=[]
        b_arch=film.sensors(pump(nk[405],405,45,int(ETL[i]),film.x))[0]
        b=film.sensors(pump(nk[405],405,45,ETL[i],film.x))[0]
        for k in (2.5,3.):
            q=np.exp(-film.x/4)
            q*=k*SHEETS[i]/(film.w@q)
            published.append(1-float(film.direct(b_arch[None,:],q)[0]))
            for tag,keep in [('near',film.x<=2),('far',film.x>=8),('any',film.x>=0)]:
                lo,hi = row['sigma_interval']
                lower = envelope(film,b,keep,k*lo)['min_loss']
                upper = envelope(film,b,keep,k*hi)
                obs = [1-x for x in reversed(row['pl_interval'])]
                overlaps = max(lower,obs[0]) <= min(upper['max_feasible'],obs[1])
                boxes.append(dict(temp=row['C'],k=k,site=tag,loss=[lower,upper['max_upper']],
                                  obs=obs,overlap=bool(overlaps)))
        fig_replay.append(dict(C=row['C'],figure=row['modeled'],replay_k2_5=published[0],replay_k3=published[1]))
    for n,d in [(101,20),(201,20),(101,100)]:
        film=Film(n,d)
        b=film.sensors(pump(nk[405],405,45,ETL[0],film.x))[0]
        for k in [2.5,3.]:
            for label,sigma,target in [('centers',SHEETS[0],1-PL[0]),
                                      ('box',data[0]['sigma_interval'][1],1-data[0]['pl_interval'][1])]:
                min_sigma = sigma if label=='centers' else data[0]['sigma_interval'][0]
                max_target = target if label=='centers' else 1-data[0]['pl_interval'][0]
                result=required_spill(film,b,k*sigma,target,k*min_sigma,max_target)
                spill.append(dict(n=n,D=d,k=k,inputs=label,spill=result))
    return dict(fig_replay=fig_replay,boxes=boxes,spill=spill)

if __name__=='__main__':
    result=main()
    (OUT/'charge_sensitivity.json').write_text(json.dumps(result,indent=2)+'\n')
    print(result['fig_replay']);print(result['spill'])
