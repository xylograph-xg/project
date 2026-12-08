"""Locate artwork next to a numbered caption in the original PDF coordinates."""
import re

import pymupdf


def united(rects):
    box = pymupdf.Rect(rects[0])
    for rect in rects[1:]:
        box |= rect
    return box


def figure_box(page, anchor, captions, blocks, artwork):
    # Limit to a column only when prose or a second caption occupies the other
    # column beside the figure. Two-column journals also have full-width plates.
    width = page.rect.width
    left, right = 0, width
    prose = [r for r, text in blocks if len(text.strip()) >= 85 and len(re.findall(r"[a-zA-Z]{4,}", text)) >= 9]
    neighbors = [r for r in [*prose, *captions] if r != anchor and (
        r.y1 > anchor.y0 - 95 and r.y0 < anchor.y0 - 8
        or r in captions and abs(r.y0 - anchor.y0) < 6)]
    if anchor.x1 < width * .55 and any(r.x0 >= width * .49 for r in neighbors):
        right = min(r.x0 for r in neighbors if r.x0 >= width * .49) - 1
    elif anchor.x0 > width * .45 and any(r.x1 <= width * .51 for r in neighbors):
        left = max(r.x1 for r in neighbors if r.x1 <= width * .51) + 1

    def in_column(rect):
        return left <= (rect.x0 + rect.x1) / 2 <= right

    floor = max((r.y1 for r in [*prose, *captions] if in_column(r)
                 and r.y1 <= anchor.y0 + 1), default=0)
    top = anchor.y0
    hits = sorted((r for r in artwork if in_column(r) and r.y0 >= floor - 2
                   and r.y1 <= top + 3 and r.y1 > page.rect.height * .085),
                  key=lambda r: r.y1, reverse=True)
    if not hits or top - hits[0].y1 > 85:
        return None
    group = [hits[0]]
    ceiling = hits[0].y0
    for rect in hits[1:]:
        if ceiling - rect.y1 > 44:
            break
        group.append(rect)
        ceiling = min(ceiling, rect.y0)
    box = united(group)
    if box.width < 45 or box.height < 32 or box.x0 < left - 4 or box.x1 > right + 4:
        return None
    # Include adjacent axis labels and panel letters from the PDF text layer.
    labels = [r for r, text in blocks if in_column(r) and text.strip()
              and r.y0 >= max(floor, box.y0 - 26) and r.y1 <= top + 1
              and r.x1 >= box.x0 - 45 and r.x0 <= box.x1 + 45]
    box = united([box, *labels])
    return pymupdf.Rect(max(left, box.x0-5), max(floor, box.y0-5),
                        min(right, box.x1+5), min(top, box.y1+5)) & page.rect


def is_contents_page(page, anchors):
    if len(anchors) < 3:
        return False
    text = page.get_text()
    return bool(re.search(r'list of supplementary|table of contents', text, re.I)
                or len(re.findall(r'(?:\.\s*){4,}', text)) >= 2
                or len(anchors) >= 8 and not page.get_image_info())


def table_rules(page):
    # Many publisher PDFs draw adjoining cell edges as separate paths.
    rows = {}
    for drawing in page.get_cdrawings():
        for item in drawing['items']:
            if item[0] == 'l':
                (x0, y0), (x1, y1) = item[1:3]
            elif item[0] == 're':
                x0, y0, x1, y1 = item[1]
            else:
                continue
            if abs(y1-y0) <= 1.6 and abs(x1-x0) > 4:
                rows.setdefault(round((y0+y1)/2), []).append(sorted((x0,x1)))
    rules = []
    for y, segments in sorted(rows.items()):
        left, right = sorted(segments)[0]
        for start, end in sorted(segments)[1:]:
            if start > right + 3:
                rules.append(pymupdf.Rect(left, y, right, y))
                left, right = start, end
            else:
                right = max(right, end)
        rules.append(pymupdf.Rect(left, y, right, y))
    return rules


def ruled_table(anchor, captions, rules, bounds):
    candidates = [r for r in rules if r.width >= 85 and r.y0 >= anchor.y1 - 1
                  and min(r.x1, anchor.x1) - max(r.x0, anchor.x0) >= 60]
    if not candidates or candidates[0].y0 - anchor.y1 > 65:
        return None
    first = candidates[0]
    end = min((r.y0 for r in captions if r.y0 > first.y0
               and first.x0 <= r.x0 < first.x1), default=bounds.height)
    aligned = []
    for rule in candidates:
        if rule.y0 >= end:
            break
        if abs(rule.x0-first.x0) > 3 or abs(rule.x1-first.x1) > 3:
            continue
        if aligned and rule.y0 - aligned[-1].y1 > 180:
            break
        aligned.append(rule)
    if len(aligned) >= 3 and aligned[-1].y0 - first.y0 >= 18:
        return pymupdf.Rect(first.x0-3, first.y0-3, first.x1+3, aligned[-1].y1+3) & bounds
    return None


def text_table(page, anchor, captions):
    # Borderless tables have repeated rows of spatially separated cells.
    right = page.rect.width if anchor.x1 > page.rect.width * .53 else page.rect.width * .50
    left = page.rect.width * .50 if anchor.x0 > page.rect.width * .48 else 0
    bottom = min((r.y0 for r in captions if r.y0 > anchor.y1 and left <= r.x0 < right),
                 default=page.rect.height * .95)
    words = [w for w in page.get_text('words') if w[1] >= anchor.y1 - 1
             and w[3] < bottom and left <= (w[0]+w[2])/2 <= right]
    rows = []
    for word in sorted(words, key=lambda w: (w[1]+w[3])/2):
        center = (word[1]+word[3])/2
        if not rows or center - rows[-1][0] > 3:
            rows.append((center, []))
        rows[-1][1].append(word)
    grid = []
    for center, row in rows:
        cells = sorted(row)
        gaps = [b[0]-a[2] for a,b in zip(cells,cells[1:])]
        if grid and center-grid[-1][0] > 45:
            break
        if not grid and center-anchor.y1 > 110:
            return None
        if gaps and max(gaps) >= 10:
            grid.append((center, cells))
        elif grid and len(row) >= 8:
            break
    if len(grid) < 3:
        return None
    # Count a repeated column beyond the first. Prose with justified spacing
    # can have isolated large gaps without any underlying cell alignment.
    starts = [[w[0] for a,w in zip(row,row[1:]) if w[0]-a[2] >= 10] for _,row in grid]
    if not any(sum(any(abs(x-y)<7 for y in row) for row in starts) >= 3
               for row in starts for x in row):
        return None
    rects = [pymupdf.Rect(w[:4]) for _, row in grid for w in row]
    box = united([anchor, *rects])
    return (box + (-4,-3,4,4)) & page.rect


def locate(page, anchors):
    if page.rotation or not anchors:
        return {}
    blocks = [(pymupdf.Rect(b[:4]), b[4]) for b in page.get_text('blocks') if b[6] == 0]
    artwork = [pymupdf.Rect(obj['bbox']) for obj in page.get_image_info()]
    paths = [pymupdf.Rect(obj['rect']) for obj in page.get_cdrawings() if 'rect' in obj]
    artwork.extend(paths)
    artwork = [r for r in artwork if r.width >= 1 and r.height >= 1 and r.get_area() >= 5]
    all_anchors = [r for boxes in anchors.values() for r in boxes]
    boxes = {}
    tables = None
    for name, matches in anchors.items():
        if len(matches) != 1:
            continue
        anchor = matches[0]
        if 'Table' in name:
            if tables is None:
                rules = table_rules(page)
                tables = [pymupdf.Rect(t.bbox) for t in page.find_tables().tables
                          if t.row_count >= 2 and t.col_count >= 2]
            hits = [t for t in tables if -2 <= t.y0 - anchor.y1 <= 65
                    and min(anchor.x1, t.x1) - max(anchor.x0, t.x0) > 20
                    and not any(anchor.y1 < r.y0 < t.y0 and r.x0 < t.x1 and r.x1 > t.x0
                                for r in all_anchors)]
            box = (hits[0] + (-3,-3,3,3)) & page.rect if len(hits) == 1 else None
            if box is None:
                # A three-line table often has no vertical rules for the grid detector.
                box = ruled_table(anchor, all_anchors, rules, page.rect)
            if box is None:
                box = text_table(page, anchor, all_anchors)
        else:
            box = figure_box(page, anchor, all_anchors, blocks, artwork)
        if box and 0 < box.get_area() < .9 * page.rect.get_area():
            boxes[name] = box
    return boxes
