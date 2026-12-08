"""Bundle original PDF illustrations and the extracted experimental records for offline reading."""
import json
import os
import re
import tempfile
import zipfile
from pathlib import Path

import pymupdf

from .figure_crop import is_contents_page, locate

LABEL = re.compile(
    r'(?:(Extended\s+Data|Supplementary)\s+)?(Fig(?:ure)?s?\.?|Tables?|图|表)\s*(S?\d+)', re.I
)
CAPTION = re.compile(LABEL.pattern + r'(?:\s*[.:：|｜]|[^\S\n]*(?:$|\n))', re.I)


def label(match):
    prefix, kind, number = match.groups()
    kind = 'Table' if kind.lower() in ('table', 'tables', '表') else 'Figure'
    return ' '.join(filter(None, ((prefix or '').title(), kind, number.upper())))


def caption_anchors(page):
    blocks = page.get_text('dict', flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)['blocks']
    anchors, explicit = {}, {}
    for block in blocks:
        lines = block.get('lines', [])
        texts = [''.join(span['text'] for span in line['spans']).strip() for line in lines]
        # Contents entries can wrap before their dotted leader and page number.
        if re.search(r'(?:\.\s*){3,}(?:S?\d+|[ivxlcdm]+)\b', ' '.join(texts), re.I):
            continue
        for i, (line, value) in enumerate(zip(lines, texts)):
            match = CAPTION.match(value)
            if not match and i == 0:
                # Some publishers put the number on the next line.
                match = CAPTION.match('\n'.join(texts[:2]))
            if not match:
                # A bold caption may start directly after the number with no punctuation.
                bold_prefix = ''
                for span in line['spans']:
                    if not span['flags'] & pymupdf.TEXT_FONT_BOLD:
                        break
                    bold_prefix += span['text']
                candidate = LABEL.match(value)
                if (candidate and candidate.end() <= len(bold_prefix.lstrip())
                        and re.match(r'\s+\S', value[candidate.end():])
                        and not re.match(r'\s+(?:shows?|illustrates?|depicts?|presents?)\b',
                                         value[candidate.end():], re.I)):
                    match = candidate
            if match:
                box = pymupdf.Rect(line['bbox'])
                anchors.setdefault(label(match), []).append(box)
                if CAPTION.match(value) and re.match(r'\s*[.:：|｜]', value[match.end(3):]):
                    explicit.setdefault(label(match), []).append(box)
    anchors.update(explicit)
    return anchors


def page_captions(page):
    return list(caption_anchors(page))


def heading_labels(line):
    if not re.match(r'^\s*#{1,6}\s', line):
        return []
    names = []
    for match in LABEL.finditer(line):
        name = label(match)
        names.append(name)
        # A grouped heading can cover several consecutive main or supplementary figures.
        end = re.match(r'\s*[–−至~-]\s*(S?\d{1,4})(?![\dA-Za-z])', line[match.end():], re.I)
        if end:
            start_number = match[3].upper()
            end_number = end[1].upper()
            prefix = start_number.rstrip('0123456789')
            if not end_number.startswith('S') or prefix == 'S':
                for n in range(int(start_number.lstrip('S')) + 1, int(end_number.lstrip('S')) + 1):
                    names.append(name[:-len(start_number)] + prefix + str(n))
    return list(dict.fromkeys(names))


def illustrate(folder, parts, results):
    # Reviewed crops, when provided, use unrotated PDF points and original page numbers.
    regions_file = folder/'figure-regions.json'
    regions = json.loads(regions_file.read_text()) if regions_file.exists() else {}
    assets = folder/'assets'
    assets.mkdir(exist_ok=True)
    sections, files = [], set()
    by_document = {}
    per_part = []
    word_figures = {}
    for index,part in enumerate(parts):
        with pymupdf.open(folder/part.get('document','source.pdf')) as doc:
            figures = {}
            document = part.get('document','source.pdf')
            supplement = part.get('supplement', '')
            if supplement.lower().endswith('.docx') and document not in word_figures:
                from .word_figures import extract
                from .materials import digest
                raw = folder/'supplements'/Path(supplement).name
                # The frozen supplement directory is keyed by the original Word bytes.
                word_figures[document] = (extract(raw, CAPTION, label) if raw.is_file()
                    and digest(raw) == Path(document).parent.name else {})
            for number in range(part['first'], part['last']+1):
                page = doc[number-1]
                captions = caption_anchors(page)
                page_regions = regions.get(document, {}) if part.get('supplement') else regions
                reviewed = page_regions.get(str(number), {})
                contents = is_contents_page(page, captions)
                automatic = locate(page, captions) if not contents and captions.keys() - reviewed.keys() else {}
                for name in dict.fromkeys([*captions, *reviewed]):
                    region = reviewed.get(name, automatic.get(name))
                    clip = pymupdf.Rect(region) & page.rect if region else page.rect
                    if name in reviewed and (not region or clip.is_empty):
                        raise ValueError(f'图表裁框无效：{document} p{number} {name}')
                    desc = f"{name} · {part.get('supplement','原文 PDF')} 第 {number} 页"
                    original = word_figures.get(document, {}).get(name) if not contents and not region else None
                    if not region and not original:
                        # Point into the bundled segment. The reader maps its page to the full PDF.
                        segment_page = number - part['first'] + 1
                        target = part.get('file', document)
                        note = '目录页' if contents else '查看原页'
                        figures.setdefault(name, []).append(f'[{desc}（{note}）]({target}#page={segment_page})')
                        continue
                    suffix = '-' + name.lower().replace(' ', '-')
                    prefix = f'si-{index+1}-' if part.get('supplement') else ''
                    image = assets/f'{prefix}p{number}{suffix}.png'
                    if image not in files:
                        if original:
                            image.write_bytes(original)
                        else:
                            page.get_pixmap(matrix=pymupdf.Matrix(2.5, 2.5), clip=clip,
                                            alpha=False).save(image)
                        files.add(image)
                    figures.setdefault(name, []).append(f'![{desc}]({image.relative_to(folder).as_posix()})')
            per_part.append(figures)
            available = by_document.setdefault(document, {})
            for name, images in figures.items():
                available.setdefault(name, []).extend(images)

    missing = []
    for part, result, local in zip(parts, results, per_part, strict=True):
        available = by_document[part.get('document','source.pdf')]
        lines, placed = [], set()
        for line in result['notes'].splitlines():
            lines.append(line)
            for name in heading_labels(line):
                if part.get('supplement') and name not in available and 'Supplementary ' + name in local:
                    name = 'Supplementary ' + name
                if name in placed:
                    continue
                placed.add(name)
                images = local.get(name) or available.get(name)
                if images:
                    crops = [image for image in available[name] if image.startswith('![')]
                    if crops:
                        images = [image for image in images if image.startswith('![')] or crops
                    lines.extend(['', *images, ''])
                else:
                    missing.append(f"{part.get('supplement','主文')} p{part['first']}–{part['last']} {name}")
        remaining = [image for name, images in local.items() if name not in placed for image in images
                     if image.startswith('![') or not any(ref.startswith('![') for ref in available[name])]
        if remaining:
            lines.extend(['', '### 本段原文图表', '', *remaining])
        sections.append('\n'.join(lines))
    if missing:
        raise ValueError('图解缺少可定位的原文配图，请核对图注或裁框：' + '；'.join(missing))
    return sections, sorted(files)


def archive(folder, name, paths):
    with tempfile.NamedTemporaryFile(dir=folder, suffix='.zip.tmp', delete=False) as temp:
        temp_path = Path(temp.name)
    try:
        with zipfile.ZipFile(temp_path, 'w') as output:
            for path in dict.fromkeys(paths):
                method = zipfile.ZIP_DEFLATED if path.suffix in ('.csv', '.md') else zipfile.ZIP_STORED
                output.write(path, path.relative_to(folder), compress_type=method)
        os.replace(temp_path, folder/name)
    finally:
        temp_path.unlink(missing_ok=True)
