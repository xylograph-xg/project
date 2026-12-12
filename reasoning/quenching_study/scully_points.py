"""Read individual experimental symbols and their horizontal-bar extents in Scully Fig. 1b."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import hashlib
import json

import numpy as np
from PIL import Image,ImageDraw
from scipy.ndimage import distance_transform_edt,find_objects,label,maximum_filter

from .same_film import RUN


def clusters(mask):
    dist=distance_transform_edt(mask)
    peak=(dist>=7.4)&(dist==maximum_filter(dist,size=11))
    peak[:55]=False;peak[489:]=False;peak[:,:923]=False;peak[:220,:1200]=False
    ids,_=label(peak)
    points=[]
    for i,box in enumerate(find_objects(ids),1):
        y,x=np.argwhere(ids[box]==i).mean(axis=0)+[box[0].start,box[1].start]
        points.append((round(x),round(y)))
    return sorted(points)


def template_score(mask,cx,cy):
    # Identify an uninterrupted, rectangular core. Across nearby translations
    # a printed square is at least 16x15 pixels; a printed disk has cut corners.
    scores=[]
    for y in range(cy-2,cy+3):
        for x in range(cx-2,cx+3):
            core=mask[y-7:y+8,x-7:x+9]
            scores.append((core.size-int(core.sum()),abs(x-cx)+abs(y-cy),x,y))
    return min(scores)


def main():
    path=RUN/'scully-fig1.png'
    mask=np.asarray(Image.open(path))>128
    points=clusters(mask)
    square_ids={2,4,5,7,8,10,11,14,17,18,19,24,27}  # inspected against the legend
    gallery=Image.new('RGB',(7*135,4*104),'white');dr=ImageDraw.Draw(gallery)
    rows=[]
    for i,(x,y) in enumerate(points):
        pre=template_score(mask,x,y)
        patch=Image.fromarray((255*(~mask[y-19:y+20,x-26:x+27])).astype('uint8')).resize((106,78),Image.Resampling.NEAREST)
        dx=i%7*135;dy=i//7*104
        gallery.paste(patch,(dx,dy))
        dr.text((dx+1,dy+80),f'{i+1}: {x},{y}  c={pre[0]}',fill='black')
        nearest=min(np.hypot(x-u,y-v) for u,v in points if (u,v)!=(x,y))
        use=y<487.5-11 and nearest>=18
        rows.append(dict(id=i+1,x=x,y=y,missing_square_core=pre[0],nearest_center_px=nearest,
                         substrate='glass' if i+1 in square_ids else 'titania',
                         use=bool(use),thickness_nm=(x-911.5)/39.075,
                         PL_millions=(488.5-y)/85.4))
    gallery.save(RUN/'scully-symbols-qa.png')
    print([(r['id'],r['x'],r['y'],r['missing_square_core']) for r in rows])
    for substrate in ('glass','titania'):
        visible=[r for r in rows if r['use'] and r['substrate']==substrate]
        for r in visible:r['role']='endpoint' if r is visible[0] or r is visible[-1] else 'holdout'
    records=dict(doi='10.1063/1.2226687',image_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                 pdf_sha256=hashlib.sha256((RUN/'jap034907.pdf').read_bytes()).hexdigest(),
                 axis_pixels=dict(x_zero=911.5,x_per_nm=39.075,y_zero=488.5,y_per_million=-85.4),
                 points=rows)
    (RUN/'scully-points.json').write_text(json.dumps(records,indent=2,allow_nan=False)+'\n')
    return rows


if __name__=='__main__':
    main()
