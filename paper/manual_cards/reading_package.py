"""Bundle original PDF illustrations and the extracted experimental records for offline reading."""
import json
import os
import re
import tempfile
import zipfile
from pathlib import Path

import pymupdf

LABEL = re.compile(
    r'(?:(Extended\s+Data|Supplementary)\s+)?(Fig(?:ure)?\.?|Table|图|表)\s*(S?\d+)', re.I
)
CAPTION = re.compile(LABEL.pattern + r'\s*[.:：|｜]', re.I)


def label(match):
    prefix, kind, number = match.groups()
    kind = 'Table' if kind.lower() in ('table', '表') else 'Figure'
    return ' '.join(filter(None, ((prefix or '').title(), kind, number.upper())))


def illustrate(folder, parts, results):
    # Reviewed crops, when provided, use unrotated PDF points and original page numbers.
    regions_file = folder/'figure-regions.json'
    regions = json.loads(regions_file.read_text()) if regions_file.exists() else {}
    assets = folder/'assets'
    assets.mkdir(exist_ok=True)
    sections, files = [], set()
    for index,(part,result) in enumerate(zip(parts,results)):
        with pymupdf.open(folder/part.get('document','source.pdf')) as doc:
            figures = {}
            for number in range(part['first'], part['last']+1):
                page = doc[number-1]
                captions = [label(m) for b in page.get_text('blocks') if (m := CAPTION.match(b[4].strip()))]
                for name in dict.fromkeys(captions):
                    region = None if part.get('supplement') else regions.get(str(number), {}).get(name)
                    clip = pymupdf.Rect(region) & page.rect if region else page.rect
                    cropped = bool(region and not clip.is_empty)
                    suffix = '-' + name.lower().replace(' ', '-') if cropped else ''
                    prefix = f'si-{index+1}-' if part.get('supplement') else ''
                    image = assets/f'{prefix}p{number}{suffix}.png'
                    if image not in files:
                        page.get_pixmap(matrix=pymupdf.Matrix(2.5, 2.5), clip=clip if cropped else None,
                                        alpha=False).save(image)
                        files.add(image)
                    desc = f"{name} · {part.get('supplement','原文 PDF')} 第 {number} 页" + ('' if cropped else '（整页）')
                    figures.setdefault(name, []).append(f'![{desc}]({image.relative_to(folder).as_posix()})')
            lines = []
            for line in result['notes'].splitlines():
                lines.append(line)
                if re.match(r'^\s*#{1,6}\s', line):
                    match = LABEL.search(line)
                    if match and (images := figures.pop(label(match), None)):
                        lines.extend(['', *images, ''])
            if figures:
                lines.extend(['', '### 本段原文图表', ''])
                for images in figures.values():
                    lines.extend([*images, ''])
            sections.append('\n'.join(lines))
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
