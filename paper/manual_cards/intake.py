"""Register library originals and feed their matched local attachments into the card queue."""
import fcntl
import json
from pathlib import Path
import re
import unicodedata

from core.api import catalog__Catalog as Catalog, catalog__load_config as load_config
from reading.api import (library_index__is_reading_asset as reading_asset,
                         library_index__supplement_key as supplement_key,
                         manual_literature__import_selected_pdf as import_pdf,
                         manual_literature__install as install_intake,
                         storage__move_verified as move_verified)
from . import api, edition, library, materials, supplements


def normalized(stem):
    return ''.join(c for c in unicodedata.normalize('NFKC', stem).casefold() if c.isalnum())


def match(path, aliases, root):
    """Prefer the local directory and exact publisher identifier, then an attachment number."""
    explicit = path.parent.name == '补充材料'
    parent = path.parent.parent if explicit else path.parent
    hint = normalized(supplement_key(path) or '')
    neighbors = {p: ids for p, ids in aliases.items() if p.parent == parent}
    if explicit and parent != root:
        owners = {pid for ids in neighbors.values() for pid in ids}
        if len(owners) == 1:
            return owners.pop()
    for candidates in (neighbors, aliases):
        if not hint:
            break
        for name in (hint, re.sub(r'(?<=[^\d])\d+$', '', hint)):
            found = {pid for p, ids in candidates.items() if normalized(p.stem) == name for pid in ids}
            if found:
                return next(iter(found)) if len(found) == 1 else None
    if parent != root and (explicit or not hint or hint.isdigit()):
        found = {pid for ids in neighbors.values() for pid in ids}
        if len(found) == 1:
            return found.pop()
    return None


def register(path, root, db, catalog, config):
    relative = str(path.relative_to(root))
    info = path.stat()
    stamp = f'{info.st_dev}:{info.st_ino}:{info.st_size}:{info.st_mtime_ns}:{info.st_ctime_ns}'
    cached = db.execute('SELECT paper FROM library_inputs WHERE path=? AND stamp=?',(relative,stamp)).fetchone()
    if cached:
        return cached[0]
    digest = materials.digest(path)
    with catalog.connect() as cat:
        row = cat.execute('SELECT paper_id FROM manual_seed_roots WHERE input_hash=?',(digest,)).fetchone()
    if row:
        paper = row[0]
    else:
        item = import_pdf(catalog,config,path)
        paper = item['paper_id']
        with catalog.connect() as cat:
            verified = cat.execute('SELECT 1 FROM manual_seed_roots WHERE paper_id=? AND input_hash=?',
                                   (paper,digest)).fetchone()
        if not verified:
            raise ValueError('原文与已登记版本的指纹不同')
    db.execute('INSERT OR REPLACE INTO library_inputs(path,stamp,paper) VALUES(?,?,?)',(relative,stamp,paper))
    db.commit()
    return paper


def scan():
    root = library.library_root()
    if not root.is_dir():
        raise FileNotFoundError(root)
    api.ROOT.mkdir(parents=True,exist_ok=True)
    with (api.ROOT/'intake.lock').open('a') as lock, api.database(api.ROOT) as db:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return
        config = load_config()
        if not config.get('manual_literature',{}).get('enabled'):
            return
        catalog = Catalog(config['catalog_path'])
        install_intake(catalog)
        db.execute('CREATE TABLE IF NOT EXISTS library_inputs(path TEXT, stamp TEXT, paper TEXT, PRIMARY KEY(path,stamp))')
        papers, attachments, issues = {}, [], {}
        unavailable = set()
        originals = {root / info['original'] for record in api.ROOT.glob('*/edition.json')
                     if (info := edition.state(record.parent)).get('original')}
        for path in sorted(root.rglob('*')):
            rel = path.relative_to(root)
            if any(p.startswith('.') for p in rel.parts) or path.is_symlink() or not path.is_file():
                continue
            if path.suffix.lower() not in {'.pdf','.docx','.xlsx','.zip','.csv'} or path.name.lower().endswith('.docx.pdf'):
                continue
            if '手选精读' in rel.parts:
                continue
            if '补充材料' in rel.parts[:-1] and path.parent.name != '补充材料':
                continue
            if path not in originals and (path.parent.name=='补充材料' or supplement_key(path) is not None):
                attachments.append(path)
                continue
            if path.suffix.lower()!='.pdf' or (path not in originals and reading_asset(path,root)):
                continue
            try:
                paper = register(path,root,db,catalog,config)
                key, parts = api.plan(paper)
                folder = api.ROOT/key
                if not edition.state(folder).get('original'):
                    title = db.execute('SELECT title FROM jobs WHERE key=?',(key,)).fetchone()[0]
                    edition.publish(folder,title,parts,root)
                papers[paper] = folder
            except Exception as exc:
                issues[str(rel)] = str(exc)
                unavailable.add(path)

        aliases = {path: {None} for path in unavailable}
        for row in db.execute('SELECT DISTINCT path,paper FROM library_inputs'):
            if row['paper'] in papers:
                aliases.setdefault(root/row['path'],set()).add(row['paper'])
        canonical = {}
        for paper,folder in papers.items():
            current = root/edition.state(folder)['original']
            aliases.setdefault(current,set()).add(paper)
            canonical[current.parent/'补充材料'] = paper
        for path in attachments:
            if not path.is_file():
                continue
            paper = canonical.get(path.parent) or match(path,aliases,root)
            if not paper:
                issues[str(path.relative_to(root))] = '补件待匹配正文'
                continue
            try:
                with edition.lock(api.ROOT/'edition.lock'):
                    original = root/edition.state(papers[paper])['original']
                    target = original.parent/'补充材料'
                    if target != path.parent:
                        def check_target():
                            if target.is_symlink() or not original.is_file() or not target.resolve().is_relative_to(root):
                                raise ValueError('补件目标目录或正文已变化')
                        move_verified(path,target,materials.digest(path),check_target)
            except Exception as exc:
                issues[str(path.relative_to(root))] = str(exc)

        for paper,folder in papers.items():
            try:
                job = db.execute('SELECT state,parts,title FROM jobs WHERE key=?',(folder.name,)).fetchone()
                additions = False
                if job['state']=='done':
                    old = json.loads(job['parts'])
                    additions = supplements.has_new_files(folder,root)
                    if not additions and supplements.plan(folder,old)==old:
                        continue
                elif job['state'] not in ('prepared','awaiting_si'):
                    continue
                key,parts,_ = supplements.prepare_job(paper)
                if not supplements.enqueue_plan(key,parts) and additions and parts==old:
                    materials.publish(folder,job['title'],parts)
            except Exception as exc:
                issues[paper] = str(exc)
        report = api.ROOT/'intake-status.json'
        content = json.dumps(dict(papers=len(papers),issues=issues),ensure_ascii=False,indent=2)
        if not report.exists() or report.read_text()!=content:
            materials.write(report,content)


if __name__ == '__main__':
    scan()
