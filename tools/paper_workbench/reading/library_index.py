"""Build the reader outside the library from verified original/reading PDF pairs."""
import fcntl
import html
import json
import os
from pathlib import Path
from urllib.parse import quote

from .storage import digest


def is_reading_asset(path, root):
    relative = path.relative_to(root)
    if any(s.startswith('.') or s in ('手选精读','补充材料') for s in relative.parts[:-1]):
        return True
    return path.parent != root and path.name == path.parent.name+'1.pdf'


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
        for record in jobs.glob('*/edition.json'):
            state = json.loads(record.read_text())
            if not state.get('printed') or not state.get('original'):
                continue
            original = folder/state['original']
            printed = original.with_name(state['printed'])
            if not original.is_file() or not printed.is_file():
                continue
            expected = state.get('source_sha256') or digest(record.parent/'source.pdf')
            if digest(original)==expected:
                reports[original] = (quote(printed.relative_to(folder).as_posix()),record.parent.name)
        errors = {str(i['path']):i.get('error','') for i in items if i.get('seed')}
        options = []
        for pdf in sorted(folder.rglob('*'),key=lambda p:(p not in reports,str(p).casefold())):
            if is_reading_asset(pdf,folder) or pdf.is_symlink() or pdf.suffix.lower() not in {'.pdf','.docx'} or not pdf.is_file():
                continue
            source = quote(pdf.relative_to(folder).as_posix())
            report,key = reports.get(pdf,('',''))
            data = '/reading-data/'+key if key and (jobs/key/'data-package.zip').is_file() else ''
            suffix = '' if report else '（仅原文）'
            error = html.escape(errors.get(str(pdf),'') or '',quote=True)
            options.append(f'<option value="{source}" data-report="{report}" data-package="{data}" data-error="{error}">'
                           f'{html.escape(pdf.stem)}{suffix}</option>')
        template = Path(__file__).with_name('reader.html').read_text()
        index = jobs.parent/'library-reader'/'index.html'
        atomic_text(index,template.replace('<!-- PAPERS -->','\n'.join(options)))
        return index
    finally:
        os.close(fd)
