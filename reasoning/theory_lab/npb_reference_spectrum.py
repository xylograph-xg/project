"""Conditional subband performance on the 12 K Fig. 6.1 film and prompt traces."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import hashlib
import json

import numpy as np
import pymupdf

from theory_lab.npb_peak_order import PDF, SHA
from theory_lab.npb_pulse_data import RUN


def trace(drawings, x0,x1,y0,y1):
    points=[]
    for d in drawings:
        for op,a,b in d['items']:
            assert op=='l'
            points.extend([(a.x,a.y),(b.x,b.y)])
    xy=np.asarray(points)
    yy=[xy[xy[:,0]==x,1].mean() for x in np.unique(xy[:,0])]
    energy=1.8+(np.unique(xy[:,0])-x0)*1.4/(x1-x0)
    intensity=(np.array(yy)-y0)/(y1-y0)
    return np.c_[energy,intensity]


def read():
    if hashlib.sha256(PDF.read_bytes()).hexdigest()!=SHA:
        raise ValueError('Unexpected thesis version')
    with pymupdf.open(PDF) as doc:
        page=doc[81]
        d=page.get_drawings()
        assert len(d[38]['items'])==683 and all(1.20<r['width']<1.23 for r in d[39:71])
        axes=d[0]['rect'].x0,d[14]['rect'].x0,d[16]['rect'].y0,d[36]['rect'].y0
        late=trace(d[38:39],*axes)
        prompt=trace(d[39:71],*axes)
    return late,prompt


def fractional_mask(p,d,order,fraction=.5):
    cumul=np.cumsum(p[order])
    j=np.searchsorted(cumul,fraction)
    last=(fraction-(cumul[j-1] if j else 0.))/p[order[j]]
    mask=np.zeros(len(p))
    mask[order[:j]]=1.
    mask[order[j]]=last
    return d@mask,mask


def bands(late,prompt,window,coordinate_power):
    # Finite spectral cells, piecewise linear vector readout. Coordinate power covers
    # ambiguity in converting the ordinate to detected photons per eV.
    edges=np.linspace(*window,2001)
    energy=(edges[1:]+edges[:-1])/2
    weight=np.diff(edges)*energy**(-coordinate_power)
    lm=np.interp(energy,*late.T)*weight
    dm=np.interp(energy,*prompt.T)*weight
    ceiling=np.min(lm/dm)
    blue=np.linspace(2.65,2.93,300)
    lb=np.interp(blue,*late.T)
    fb=np.interp(blue,*prompt.T)
    blue_scale=np.dot(lb,fb)/np.dot(fb,fb)
    out=[]
    for s in sorted(set([0.,ceiling/2,ceiling]+([blue_scale] if blue_scale<=ceiling else []))):
        pure=np.maximum(0.,lm-s*dm)
        p,d=pure/sum(pure),dm/sum(dm)
        optimal=np.argsort(-p/d)
        h_opt,mask=fractional_mask(p,d,optimal)
        h_red,red=fractional_mask(p,d,np.arange(len(p)))
        idx=np.flatnonzero(mask>0)
        blocks=np.split(idx,np.flatnonzero(np.diff(idx)>1)+1)
        cutoff=np.flatnonzero(red>0)[-1]
        out.append(dict(prompt_scale=s,best_h_over_g=2*h_opt,red_h_over_g=2*h_red,
                        optimal_support_eV=[[edges[g[0]],edges[g[-1]+1]] for g in blocks],
                        red_cutoff_eV=edges[cutoff+1]))
    return dict(parent_eV=window,coordinate_power=coordinate_power,scale_ceiling=ceiling,
                blue_scale=blue_scale,blue_rms_over_peak=np.sqrt(np.mean((lb-blue_scale*fb)**2))/max(lb),
                blue_scale_nonnegative_in_parent=bool(blue_scale<=ceiling),cases=out)


if __name__=='__main__':
    late,prompt=read()
    result=dict(source_sha256=SHA,pdf_page=82,temperature_K=12,late_delay_ms=5,
                prompt_gate_ns=[0,10],mixed_late_eV_AU=late.tolist(),prompt_eV_AU=prompt.tolist(),
                bands=[bands(late,prompt,w,j) for w in [(1.94,2.36),(1.94,2.42),(1.94,2.50),(1.94,2.65)]
                       for j in (0,1,2,3)])
    (RUN/'reference-spectrum.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
