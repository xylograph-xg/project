"""Run from the project root with its module path on PYTHONPATH."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from quenching_bounds import ETL, Film, OUT, optical_constants, pump

def run():
    nk = optical_constants()
    rows = []
    for samples, d, etl in [(51,20,58.7),(101,20,58.7),(201,20,58.7),
                             (101,1.4,58.7),(101,2.5,58.7),(101,10,58.7),(101,100,58.7),
                             (101,20,58.),(101,20,59.4)]:
        film = Film(samples,d)
        for nm in (365,405):
            sensors = film.sensors([pump(nk[405],405,45,etl,film.x),pump(nk[nm],nm,0,etl,film.x)])
            regions = [film.x<=2,film.x>=8]
            intervals = [film.bounds(sensors,keep,.267) for keep in regions]
            errors = [.011,.0]
            broadened = [[film.bounds(sensors,keep,.267+s*err) for keep in regions for s in (-1,1)]
                         for err in errors]
            row = dict(n=samples,D=d,etl=etl,nm=nm,near_far=intervals,reference_pm_011=broadened[0])
            if all(intervals):
                near,far=intervals
                row["gap"]=far[0]-near[1]
                _,caps=film.fingerprints(sensors)
                if caps.min()>.29:
                    row["both_error_threshold"]=row["gap"]/(2+(near[1]+far[0])/.267)
            rows.append(row)
    return rows
if __name__ == "__main__":
    rows=run()
    (OUT/'sensitivity.json').write_text(json.dumps(rows,indent=2)+'\n')
    for r in rows:print(r['n'],r['D'],r['etl'],r['nm'],r['near_far'],r.get('both_error_threshold'))
