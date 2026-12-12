"""Cross-dose upper limit on DF contamination, with a 12 K figure-only check."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import hashlib
import json

import numpy as np
import pymupdf

from theory_lab.npb_peak_order import PDF, SHA
from theory_lab.npb_pulse_data import RUN


def read_pairs():
    if hashlib.sha256(PDF.read_bytes()).hexdigest()!=SHA:
        raise ValueError("Wrong version of the source figure")
    with pymupdf.open(PDF) as doc:
        ds=doc[82].get_drawings()
    assert all(d['items'][0][0]=='re' for d in ds[84:118])
    assert all(d['items'][0][0]=='c' for d in ds[118:151])
    xlo,xhi=ds[8]['rect'].x0,ds[35]['rect'].x0
    ylo,yhi=ds[41]['rect'].y0,ds[77]['rect'].y0
    def xy_to_data(x,y):
        return 10**(3*(x-xlo)/(xhi-xlo)),10**(4*(y-ylo)/(yhi-ylo))
    def center(d):
        rect=d['rect']
        return (rect.x0+rect.x1)/2,(rect.y0+rect.y1)/2
    noise=xy_to_data(xlo,ds[155]['rect'].y0)[1]
    ph=np.array([center(d) for d in ds[84:118]])
    rows=[]
    for d in ds[118:151]:
        x,y=center(d)
        j=np.argmin(abs(ph[:,0]-x))
        assert abs(x-ph[j,0])<.02
        dose,df=xy_to_data(x,y)
        q=xy_to_data(*ph[j])[1]
        rows.append(dict(dose_uJ_cm2=dose,ph=q,df=df,df_to_ph=df/q,
                         above_plot_bottom=bool(y<=ds[38]['rect'].y0),df_to_noise_line=df/noise))
    return noise,rows


def run():
    noise,rows=read_pairs()
    high=rows[-1]
    selected=[]
    for nominal in (3.,10.,30.,100.,300.,1000.):
        r=min(rows,key=lambda v:abs(np.log(v['dose_uJ_cm2']/nominal)))
        m=high['df_to_ph']/r['df_to_ph']
        selected.append(dict(nominal_dose=nominal,target=r,high_dose=high['dose_uJ_cm2'],
                             amplification=m,leak_upper_nominal=min(1.,1/m),
                             leak_upper_at_5percent=min(1.,(1.05/.95)**2/m)))
    designs=[]
    for w in (.165,.2138,.4864):
        for relative_gain_drift in (1.,1.1):
            for eps in (0.,.03,.05,.10):
                threshold=relative_gain_drift*((1+eps)/(1-eps))**2/w
                designs.append(dict(target_fraction_floor=w,ell_target_over_ell_high_cap=relative_gain_drift,
                                    per_reading_tolerance=eps,required_observed_amplification=threshold))
    return dict(source_sha256=SHA,temperature_K=12,nominal_delay_ms=6,gate_width_ms=5,
                noise_line_AU=noise,ph_marker_count=34,df_marker_count=33,
                visible_paired_above_three_times_noise=sum(v['df_to_noise_line']>3 for v in rows),
                high_reference=high,all_pairs=rows,examples=selected,designs=designs)


if __name__=='__main__':
    (RUN/'dose-ratio.json').write_text(json.dumps(run(),indent=2,allow_nan=False)+'\n')
