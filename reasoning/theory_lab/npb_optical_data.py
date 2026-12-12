"""Read a gated NPB band decomposition and the four PH decay curves from the pinned PDF."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import hashlib
import json
import numpy as np
import pymupdf
from theory_lab.npb_peak_order import SHA, PDF
from theory_lab.npb_pulse_data import RUN


def major_ticks(shapes, width):
    x = sorted(s["rect"].x0 for s in shapes if s["rect"].width==0 and abs(s["rect"].height-width)<.15)
    y = sorted(s["rect"].y0 for s in shapes if s["rect"].height==0 and abs(s["rect"].width-width)<.15)
    return np.array(x),np.array(y)


def strokes(shape):
    points = []
    for op,a,b in shape["items"]:
        assert op=="l"
        points.extend([(a.x,a.y),(b.x,b.y)])
    return points


def band(page):
    shapes = page.get_drawings()
    xs,ys = major_ticks(shapes[:30],5.3)
    assert len(xs)==7 and len(ys)==6
    def energy(x):
        return 1800+(np.asarray(x)-xs[0])*600/(xs[-1]-xs[0])
    def intensity(y):
        return (ys[-1]-np.asarray(y))*25/(ys[-1]-ys[0])
    solid = next(i for i,s in enumerate(shapes) if len(s["items"])==352)
    groups = []
    prev = np.inf
    for s in shapes[solid+1:]:
        if s["rect"].x0 < prev-8:
            groups.append([])
        groups[-1].extend(strokes(s))
        prev = s["rect"].x0
    assert len(groups)==9
    params = []
    for group in groups:
        xy = np.unique(np.asarray(group),axis=0)
        e,z = energy(xy[:,0]),intensity(xy[:,1])
        fits = []
        for cutoff in (.05,.1,.2):
            mask=z>cutoff*z.max()
            anchor = e[z.argmax()]
            a,b,c = np.polyfit(e[mask]-anchor,np.log(z[mask]),2)
            sigma = np.sqrt(-.5/a)
            peak = anchor-b/(2*a)
            amp = np.exp(c-b*b/(4*a))
            fits.append(dict(cutoff=cutoff,center_meV=peak,sigma_meV=sigma,
                             fwhm_meV=sigma*np.sqrt(8*np.log(2)),height=amp))
        params.append(fits)
    measured=[]
    for s in shapes[:solid]:
        if s["type"]=="fs" and len(s["items"])==4:
            r=s["rect"]
            measured.append([energy((r.x0+r.x1)/2).item(),intensity((r.y0+r.y1)/2).item()])
    assert len(measured)==89
    solid_xy=np.unique(np.array(strokes(shapes[solid])),axis=0)
    xfit=energy(solid_xy[:,0]); yfit=intensity(solid_xy[:,1])
    zfit=sum(f[1]["height"]*np.exp(-.5*((xfit-f[1]["center_meV"])/f[1]["sigma_meV"])**2)
             for f in params)
    x,z=np.array(measured).T
    residual=z-np.interp(x,xfit,yfit)
    return dict(pdf_page=91,band_fits=params,energy_intensity=measured,
                total_curve_rms=float(np.sqrt(np.mean((yfit-zfit)**2))),
                data_minus_author_rms=float(np.sqrt(np.mean(residual**2))),
                max_intensity=float(yfit.max()))


def decays(page):
    shapes=page.get_drawings()
    xs,ys=major_ticks(shapes[:70],4.2)
    assert len(xs)==len(ys)==4
    series={}
    for temp,lo,hi,kind in [(14,70,125,"fs"),(30,125,180,"fs"),(60,180,235,"fs"),(85,236,291,"s")]:
        rows=[]
        for s in shapes[lo:hi]:
            assert s["type"]==kind
            r=s["rect"];x=(r.x0+r.x1)/2;y=(r.y0+r.y1)/2
            t=10**((x-xs[0])*3/(xs[-1]-xs[0]))
            intensity=10**(1-(y-ys[0])*3/(ys[-1]-ys[0]))
            rows.append([t,intensity])
        assert len(rows)==55 and np.all(np.diff(np.asarray(rows)[:,0])>0)
        ref=np.array(rows); t=ref[:,0]; z=ref[:,1]
        gates=np.array([1,5,10,30,75,105,250,400.])
        assert t[0]<gates.min() and t[-1]>gates.max()
        iz=np.exp(np.interp(np.log(gates),np.log(t),np.log(z)))
        series[temp]=dict(time_ms_intensity=rows,gates_ms=gates.tolist(),
                          relative_to_10ms=(iz/iz[2]).tolist())
    return series


def cold_ph(page):
    shapes=page.get_drawings()
    xs,ys=major_ticks(shapes[:42],3.95)
    assert len(xs)==3 and len(ys)==2
    out=[]
    for s in shapes[42:158:2]:
        assert s["type"]=="fs" and s["items"][0][0]=="c"
        r=s["rect"]
        x=(r.x0+r.x1)/2;y=(r.y0+r.y1)/2
        out.append([10**((x-xs[0])*2/(xs[-1]-xs[0])),10**((ys[0]-y)/(ys[-1]-ys[0]))])
    assert len(out)==58
    return dict(time_ms_intensity=out)


def delayed(page):
    shapes=page.get_drawings()
    xs,ys=major_ticks(shapes[:170],3.27)
    assert len(xs)==8 and len(ys)==11
    # Full-decade ticks include unlabeled decades. 171 pt = 1e-7 s; 182.9 pt = 1e-1 AU.
    scale_x=(xs[-1]-xs[0])/7
    scale_y=(ys[-1]-ys[0])/10
    series={}
    for temp,first,kind in [(12,170,"re"),(85,320,"c")]:
        rows=[]
        for s in shapes[first:first+150]:
            assert s["type"]=="fs" and s["items"][0][0]==kind
            rect=s["rect"];x=(rect.x0+rect.x1)/2;y=(rect.y0+rect.y1)/2
            rows.append([1e-4*10**((x-xs[1])/scale_x),.1*10**((ys[-2]-y)/scale_y)])
        assert np.all(np.diff(np.asarray(rows)[:,0])>0)
        series[temp]=dict(time_ms_intensity=rows)
    return series


def film_series(page):
    shapes=page.get_drawings()
    out=[]
    for panel,markers,err,ticks in [("sigma",30,42,shapes[:30]),("tau",90,102,shapes[150:179])]:
        xs,ys=major_ticks(ticks,3.6)
        assert len(xs)==6
        if panel=="sigma":
            assert len(ys)==9
            unit,start=8,44
        else:
            assert len(ys)==7
            unit,start=300,350
        def yvalue(y):
            return start-(y-ys[0])*unit/(ys[-1]-ys[0])
        for k in range(12):
            r=shapes[markers+k]["rect"]
            x=(r.x0+r.x1)/2
            thickness=(x-xs[0])*250/(xs[-1]-xs[0])
            # The two error-bar caps are horizontal and share the marker abscissa.
            top=shapes[err+4*k+1]["rect"]
            bottom=shapes[err+4*k+3]["rect"]
            assert top.height==bottom.height==0 and abs((top.x0+top.x1)/2-x)<.5
            out.append(dict(panel=panel,film="capped" if k<6 else "bare",
                            thickness_nm=thickness,nominal_nm=[250,120,80,40,25,13][k%6],
                            marker=yvalue((r.y0+r.y1)/2),lower=yvalue(bottom.y0),upper=yvalue(top.y0)))
    return out


def bare_turnovers(page):
    d=page.get_drawings()
    xs=[d[i]["rect"].x0 for i in (522,524)]
    ys=[d[i]["rect"].y0 for i in (534,543,552)]
    assert abs((ys[0]+ys[-1])/2-ys[1])<.2
    out=[]
    for k,thickness in enumerate((250,120,80,40,25,13)):
        for j,temp in enumerate((155,225,293)):
            r=d[496+3*k+j]["rect"]
            assert d[496+3*k+j]["type"]=="fs"
            x=(r.x0+r.x1)/2;y=(r.y0+r.y1)/2
            inv=2e-5*(1+(x-xs[0])/(xs[1]-xs[0]))
            value=1.e-6*10**(2*(ys[0]-y)/(ys[0]-ys[-1]))
            assert abs(temp-1/np.sqrt(inv))<2
            out.append(dict(film_nm=thickness,temperature=temp,from_axis_K=1/np.sqrt(inv),
                            time_us=value*1.e6,log_graphic_halfheight=r.height*np.log(10)/(ys[0]-ys[-1])))
    return out


def repeat_cold(paper):
    result={}
    for page,label,end,kind,xw,yw,first_ms,lowest in [
        (85,"6.5",385,"c",5.29,5.28,1.e-6,100.),
        (87,"6.7",335,"re",4.28,4.29,1.e-5,.1),
        (88,"6.8",476,"re",3.86,4.62,1.e-5,.1)]:
        shapes=paper[page].get_drawings()
        first=next(i for i,s in enumerate(shapes) if s["type"]=="fs")
        xs,_=major_ticks(shapes[:first],xw);_,ys=major_ticks(shapes[:first],yw)
        rows=[]
        for s in shapes[first:end]:
            if s["type"]!="fs" or s["items"][0][0]!=kind:continue
            r=s["rect"];x=(r.x0+r.x1)/2;y=(r.y0+r.y1)/2
            rows.append([first_ms*10**((x-xs[0])*(len(xs)-1)/(xs[-1]-xs[0])),
                         lowest*10**((ys[-1]-y)*(len(ys)-1)/(ys[-1]-ys[0]))])
        assert len(rows)>=45 and np.all(np.diff(np.array(rows)[:,0])>0)
        result[label]=rows
    return result


if __name__=="__main__":
    assert hashlib.sha256(PDF.read_bytes()).hexdigest()==SHA
    with pymupdf.open(PDF) as paper:
        for name,data in [("npb-band",band(paper[90])),("npb-ph-decays",decays(paper[84])),
                          ("npb-df-decays",delayed(paper[86])),("npb-cold-ph",cold_ph(paper[83])),
                          ("npb-film-pairs",film_series(paper[96])),
                          ("npb-bare-turnovers",bare_turnovers(paper[93])),
                          ("npb-repeat-cold",repeat_cold(paper))]:
            (RUN/(name+".json")).write_text(json.dumps(data,indent=2,allow_nan=False)+"\n")
