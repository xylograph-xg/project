"""Recover original Word drawings omitted from a converted supplement PDF."""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from bs4 import BeautifulSoup
import pymupdf


def extract(path, caption_pattern, label):
    command = shutil.which('qlmanage')
    if not command or not path.is_file():
        return {}
    with tempfile.TemporaryDirectory() as tmp:
        try:
            subprocess.run([command, '-p', '-o', tmp, str(path.resolve())],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           check=True, timeout=120)
        except (OSError, subprocess.SubprocessError):
            return {}
        preview = Path(tmp) / (path.name + '.qlpreview')
        html = preview / 'Preview.html'
        if not html.is_file():
            return {}
        soup = BeautifulSoup(html.read_bytes(), 'html.parser')
        images = {}
        for img in soup.select('p img'):
            paragraph = img.find_parent('p')
            if paragraph.get_text(strip=True) or len(paragraph.select('img')) != 1:
                continue
            following = paragraph.find_next_sibling(['p', 'table', 'div'])
            if following is None or following.name != 'p':
                continue
            match = caption_pattern.match(following.get_text().strip())
            name = label(match) if match else ''
            src = img.get('src', '')
            if 'Figure' not in name or not re.fullmatch(r'Attachment\d+\.(?:pdf|png)', src, re.I):
                continue
            if name in images:
                images[name] = None
                continue
            attachment = preview / src
            if attachment.is_file():
                with pymupdf.open(attachment) as doc:
                    if len(doc) == 1:
                        page = doc[0]
                        scale = min(4, 1800 / max(page.rect.width, page.rect.height))
                        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                        if not pix.is_unicolor:
                            images[name] = pix.tobytes('png')
        return {name: data for name, data in images.items() if data}
