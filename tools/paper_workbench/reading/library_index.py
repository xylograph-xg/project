"""Build the reader outside the library from verified original/reading PDF pairs."""
import fcntl
import hashlib
import html
import json
import os
import re
import unicodedata
from pathlib import Path
from urllib.parse import quote

from .storage import digest


_MARKER = r"(?:supplement(?:ary|al)?(?:[\s_-]+(?:information|material[s]?|data|file[s]?))?|sup(?:p(?:l)?)?|supporting[\s_-]+(?:information|material[s]?|data)|esi|si|补充(?:材料|资料|信息|数据)|附件)"
_SUFFIX = re.compile(r"(?:^|[\s._()\-]+|(?=补充|附件))(" + _MARKER + r")[\s._()\-]*\d*[\s)]*$", re.I)
_PREFIX = re.compile(r"^(" + _MARKER + r")(?:[\s._()\-]+|$)", re.I)


def supplement_key(path):
    """Return the possible original stem, empty for an unnamed sidecar, None for ordinary files."""
    stem = unicodedata.normalize('NFKC', path.stem).strip()
    suffix = _SUFFIX.search(stem)
    if suffix:
        return stem[:suffix.start()].strip()
    prefix = _PREFIX.match(stem)
    if prefix:
        return stem[prefix.end():].strip()
    return None


def is_reading_asset(path, root):
    relative = path.relative_to(root)
    if any(s.startswith('.') or s in ('手选精读','补充材料') for s in relative.parts[:-1]):
        return True
    return (path.name.startswith('.') or supplement_key(path) is not None or
            (path.parent != root and path.name == path.parent.name+'1.pdf'))


def versioned_url(url, path):
    stat = path.stat()
    return f'{url}?v={stat.st_mtime_ns:x}-{stat.st_ino:x}-{stat.st_size:x}'


def rebuild(folder, items=(), *, jobs=None):
    from read.api import atomic_io__atomic_text as atomic_text
    if jobs is None:
        from core.api import catalog__load_config
        jobs = Path(catalog__load_config()['catalog_path']).resolve().parent/'manual-cards'
    folder, jobs = Path(folder).resolve(), Path(jobs).resolve()
    fd = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        reports = {}
        keys = {}
        originals_by_size = {}
        for record in jobs.glob('*/edition.json'):
            state = json.loads(record.read_text())
            if not state.get('original'):
                continue
            original = folder/state['original']
            keys[original] = record.parent.name
            if original.is_file() and state.get('source_sha256'):
                originals_by_size.setdefault(original.stat().st_size,set()).add(state['source_sha256'])
            if not state.get('printed'):
                continue
            printed = original.with_name(state['printed'])
            if not original.is_file() or not printed.is_file():
                continue
            expected = state.get('source_sha256') or digest(record.parent/'source.pdf')
            if digest(original)==expected:
                reports[original] = (versioned_url(quote(printed.relative_to(folder).as_posix()), printed),record.parent.name)
        errors = {str(i['path']):i.get('error','') for i in items if i.get('seed')}
        options = []
        for pdf in sorted(folder.rglob('*'),key=lambda p:(p not in reports,str(p).casefold())):
            if (pdf not in keys and is_reading_asset(pdf,folder)) or pdf.is_symlink() or pdf.suffix.lower() not in {'.pdf','.docx'} or not pdf.is_file():
                continue
            if pdf not in keys and pdf.stat().st_size in originals_by_size:
                if digest(pdf) in originals_by_size[pdf.stat().st_size]:
                    continue
            source = quote(pdf.relative_to(folder).as_posix())
            report,key = reports.get(pdf,('',''))
            package = jobs/key/'data-package.zip'
            data = versioned_url('/reading-data/'+key, package) if key and package.is_file() else ''
            suffix = '' if report else '（仅原文）'
            error = html.escape(errors.get(str(pdf),'') or '',quote=True)
            options.append(f'<option value="{source}" data-key="{keys.get(pdf,"")}" data-source="{versioned_url(source, pdf)}" data-report="{report}" data-package="{data}" data-error="{error}">'
                           f'{html.escape(pdf.stem)}{suffix}</option>')
        template = Path(__file__).with_name('reader.html').read_text()
        index = jobs.parent/'library-reader'/'index.html'
        page = template.replace('<!-- PAPERS -->','\n'.join(options))
        version = hashlib.sha256(page.encode()).hexdigest()[:24]
        atomic_text(index,page.replace('@READER_VERSION@',version))
        return index
    finally:
        os.close(fd)
