"""Extract plotted centers and vertical endpoints from the archived vector PDF."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

from . import RUN
import hashlib
import json
import pymupdf


def main():
    root = RUN
    pdf = root/'Bangsund.pdf'
    assert hashlib.sha256(pdf.read_bytes()).hexdigest() == '89cc1187fcb7db991d385da5220908a17f5dfae24ff65894c63f7c971b6eb5d6'
    doc = pymupdf.open(pdf)
    p4, p5 = [doc[i].get_drawings() for i in (4,5)]
    def mid(p, i):
        r=p[i]['rect']
        return (r.y0+r.y1)/2

    def density(y):
        return (mid(p4,222)-y)/(mid(p4,222)-mid(p4,230))

    def pl(y):
        return .7+.3*(mid(p5,163)-y)/(mid(p5,163)-mid(p5,175))

    caps=p4[253]['items']
    rows=[]
    for i,temp in enumerate([25,47,61,72,87,107]):
        j=i+(i>=4)
        rows.append(dict(C=temp,sigma=density(mid(p4,254+2*i)),
             sigma_interval=[density(caps[12+i][1].y),density(caps[18+i][1].y)],
             pl=pl(mid(p5,228+2*j)),pl_interval=[pl(mid(p5,202+j)),pl(mid(p5,209+j))],
             modeled=pl(mid(p5,216+2*i))))
    (root/'figures.json').write_text(json.dumps(rows,indent=2)+'\n')
    print(rows)


if __name__ == "__main__":
    main()
