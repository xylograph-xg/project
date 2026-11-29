"""Persist reader revisions and publish paired originals, annotated reading PDFs."""
from contextlib import contextmanager
import fcntl
import html
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile

from . import materials
from .library import reading_html


@contextmanager
def lock(path):
    with path.open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def state(folder):
    path = folder/'edition.json'
    return json.loads(path.read_text()) if path.exists() else dict(revision=0, notes=[])


def valid_name(name):
    if not isinstance(name,str) or not name.strip() or name.strip() in ('.','..'):
        raise ValueError('请输入文献简称')
    name = name.strip()
    if name.startswith('.') or re.search(r'[/:\\\x00-\x1f]',name) or len(name.encode())>210:
        raise ValueError('简称过长或含文件名禁用字符')
    return name


def annotated(body, notes):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(body,'html.parser')
    main = soup.find('main') or soup.body or soup
    blocks = main.find_all(['p','li','h1','h2','h3','h4','td','th','blockquote'])
    for i,note in reversed(list(enumerate(notes,1))):
        quote_text = note['quote']
        matches = [node for node in blocks if quote_text and quote_text in node.get_text(' ',strip=True)]
        aside = soup.new_tag('aside', attrs={'class':'reader-note'})
        aside.string = f'批注 {i} · ' + (f'「{quote_text}」 ' if quote_text else '') + note['text']
        if matches:
            matches[-1].insert_after(aside)
        else:
            main.append(aside)
    return str(soup)


def print_pdf(page, output, temp):
    browser = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
    subprocess.run([browser,'--headless','--disable-background-networking','--disable-extensions',
                    '--no-first-run',f'--user-data-dir={temp}/chrome','--no-pdf-header-footer',
                    '--timeout=15000',f'--print-to-pdf={output}',page.as_uri()],
                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=75,check=True)
    import pymupdf
    with pymupdf.open(output) as doc:
        if not doc.page_count or not doc[0].get_text().strip():
            raise ValueError('精读 PDF 输出不完整')


def update_paths(folder, old, new):
    catalog = folder.parent.parent/'catalog.sqlite3'
    if not catalog.exists():
        return
    with sqlite3.connect(catalog,timeout=15) as db:
        for table,column in [('manual_seed_roots','source_path'),('papers','asset_path'),
                             ('manual_literature_items','stored_path'),('manual_literature_items','path')]:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
                db.execute(f'UPDATE {table} SET {column}=? WHERE {column}=?',(str(new),str(old)))


def publish(folder,title,parts,library,changes=None,expected=None):
    from reading.api import library_index__rebuild
    library = library.resolve()
    if not library.is_dir():
        raise FileNotFoundError(library)
    with lock(folder.parent/'edition.lock'):
        record = state(folder)
        if expected is not None and record['revision']!=expected:
            raise ValueError('此文献已有新修改，请刷新后再编辑')
        record.update(changes or {})
        source = folder/'source.pdf'
        sha = materials.digest(source)
        original = next((p for p in library.rglob('*.pdf') if '补充材料' not in p.relative_to(library).parts and
                         not p.is_symlink() and p.stat().st_size==source.stat().st_size and materials.digest(p)==sha),None)
        if original is None:
            original = library/(sha+'.pdf')
            if original.exists():
                raise ValueError('原文文件名冲突')
            with tempfile.NamedTemporaryFile(dir=library) as tmp:
                shutil.copyfile(source,tmp.name)
                os.link(tmp.name,original)
        auto = None
        if (folder/'result-1.json').exists():
            auto = materials.read_result(folder,0).get('short_name')
        if changes and 'name' in changes:
            record['named_by_user'] = True
        elif 'named_by_user' not in record:
            record['named_by_user'] = bool(record.get('name'))
        preferred = record.get('name') if record['named_by_user'] else auto
        name = valid_name(preferred or record.get('name') or original.stem)
        collection = library/name
        if collection.is_symlink() or (collection.exists() and collection!=original.parent and any(collection.iterdir())):
            raise ValueError('已有同名文献文件夹，请换一个简称')
        collection.mkdir(exist_ok=True)
        new = collection/(name+'.pdf')
        pdf = collection/(name+'1.pdf')
        previous = folder/'library-result'
        previous_page = previous.resolve() if previous.is_symlink() else None
        previous_pdf = previous_page.parent/record['printed'] if previous_page and record.get('printed') else None
        if new!=original and new.exists() and not os.path.samefile(new,original):
            raise ValueError('已有同名原文，请换一个简称')
        managed_old = bool(record.get('original') and original.parent!=library
                           and original.parent.name==original.stem and original.parent!=collection)
        if pdf.exists() and pdf!=previous_pdf:
            raise ValueError('已有同名精读，请换一个简称')
        ready = (folder/'report.md').exists()
        with tempfile.TemporaryDirectory(prefix='.reading-',dir=folder) as tmp:
            stage = Path(tmp)
            if ready:
                body = reading_html(folder,title,parts,new,collection,record)
                if record['notes']:
                    body = annotated(body,record['notes'])
                css = ('<style>.reader-note{border-left:3px solid #698767;padding:.55em 1em;background:#f0f5eb}'
                       '@page{size:A4;margin:17mm} @media print{body{margin:0;padding:0;font-size:10.5pt}'
                       'img{max-width:100%;max-height:205mm;object-fit:contain}h1,h2,h3,h4{break-after:avoid}'
                       'table{max-width:100%}.reader-note,figure{break-inside:avoid}}</style>')
                body = re.sub(r'<title>.*?</title>',lambda _:css+'<title>'+html.escape(name)+'</title>',body,count=1,flags=re.S)
                (stage/'reading.html').write_text(body)
                print_pdf(stage/'reading.html',stage/'reading.pdf',stage)
            with lock(folder.parent.parent/'manual-literature.lock'):
                if new!=original:
                    if not new.exists():
                        os.link(original,new)
                    try:
                        update_paths(folder,original,new)
                    except Exception:
                        new.unlink()
                        raise
                    original.unlink()
                old_supp = original.parent/'补充材料'
                if original.parent!=collection and record.get('original') and old_supp.is_dir():
                    old_supp.rename(collection/'补充材料')
                if ready:
                    for part in parts:
                        sup = part.get('supplement','')
                        if sup.lower().endswith('.docx'):
                            companion = collection/'补充材料'/(sup+'.pdf')
                            companion.parent.mkdir(exist_ok=True)
                            if not companion.exists():
                                with tempfile.NamedTemporaryFile(dir=companion.parent) as temp_pdf:
                                    shutil.copyfile(folder/part['document'],temp_pdf.name)
                                    os.link(temp_pdf.name,companion)
                    with tempfile.TemporaryDirectory(prefix='.publish-',dir=collection) as out:
                        pending = Path(out)/'reading.pdf'
                        shutil.copyfile(stage/'reading.pdf',pending)
                        os.replace(pending,pdf)
                    with tempfile.TemporaryDirectory(dir=folder) as t:
                        link = Path(t)/'pointer'
                        link.symlink_to(os.path.relpath(pdf,folder.resolve()))
                        os.replace(link,previous)
                    for old in {previous_page,previous_pdf}:
                        if old and old.is_relative_to(library) and old!=pdf:
                            old.unlink(missing_ok=True)
                    record['printed'] = pdf.name
                    record['published_parts'] = len(parts)
                if managed_old:
                    for extra in original.parent.iterdir():
                        target = collection/extra.name
                        if extra.name=='.DS_Store' and target.exists():
                            extra.unlink()
                        elif not target.exists():
                            extra.rename(target)
                record.update(source_sha256=sha,name=name,original=new.relative_to(library).as_posix(),revision=record['revision']+1)
                materials.write(folder/'edition.json',json.dumps(record,ensure_ascii=False))
            stale_dirs = {original.parent}
            if previous_page: stale_dirs.add(previous_page.parent)
            for stale in stale_dirs - {collection,library}:
                if stale.is_dir() and not list(stale.iterdir()):
                    stale.rmdir()
            library_index__rebuild(library,jobs=folder.parent)
        return pdf if ready else new
