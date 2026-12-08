"""Local user-library intake; notes never become source evidence or model input."""
import fcntl
import hashlib
import html
import json
import re
import subprocess
import sys
import time
import zipfile
from .library_index import is_reading_asset
from core.api import paths__WorkspacePath as Path
from xml.etree import ElementTree


def install(catalog):
    from fetch.api import manual_seed_lineage__install as install_lineage
    install_lineage(catalog)
    with catalog.connect() as db:
        db.execute('''CREATE TABLE IF NOT EXISTS manual_literature_items(
            path TEXT PRIMARY KEY, source_hash TEXT NOT NULL, paper_id TEXT,
            state TEXT NOT NULL, error TEXT NOT NULL, updated REAL NOT NULL, stored_path TEXT)''')
        db.execute('BEGIN IMMEDIATE')
        columns={row['name'] for row in db.execute('PRAGMA table_info(manual_literature_items)')}
        if 'stored_path' not in columns:
            db.execute('ALTER TABLE manual_literature_items ADD COLUMN stored_path TEXT')


_SUPPLEMENT_HEADING = re.compile(r'^(?:supplementary|supporting)\s+(?:information|materials?)\b', re.I)
_ARTICLE_BODY = re.compile(r'\babstract\b|Cite This|摘要', re.I)


def _supplement_cover(text):
    """True only for a supplement cover page, not an article's SI link line.

    Publisher front matter often contains a standalone ``Supporting
    Information`` link (ACS does this on the first page).  A real supplement
    cover has the heading but no abstract or citation immediately after it.
    """
    lines = [line.strip() for line in text.splitlines()[:25] if line.strip()]
    for index, line in enumerate(lines):
        if not _SUPPLEMENT_HEADING.match(line):
            continue
        following = '\n'.join(lines[index + 1:index + 13])
        return not _ARTICLE_BODY.search(following)
    return False


def _first_page_heading(doc):
    """Join the largest-font front-matter lines into the printed article title."""
    lines = []
    for block in doc[0].get_text('dict')['blocks']:
        for line in block.get('lines', []):
            spans = line.get('spans', [])
            if not spans or line['bbox'][1] >= doc[0].rect.height * .6:
                continue
            text = ''.join(s['text'] for s in spans).strip()
            if not text or text[0] in '■●◆▪▫◦':
                continue
            lines.append((max(s['size'] for s in spans), text))
    # Section headings use the largest font on some layouts; the title is
    # always in the front matter before the abstract or first section.
    cutoff = next((index for index, (_, text) in enumerate(lines)
                   if re.match(r'^(?:abstract|摘要|■?\s*(?:introduction|引言))\b', text, re.I)),
                  len(lines))
    front = lines[:cutoff] or lines
    largest = max((size for size, _ in front), default=0)
    return ' '.join(text for size, text in front if size >= largest - .5).strip()


def inspect_file(path):
    """Runs under the configured PDF Python, with no external metadata request."""
    from core.api import catalog__doi as doi
    path = Path(path)
    before = path.stat()
    if before.st_size>100*1024*1024:raise ValueError('输入文件超过100MB')
    with path.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
    if path.suffix.lower() == '.docx':
        with zipfile.ZipFile(path) as archive:
            entries=archive.infolist()
            if len(entries)>2000 or sum(i.file_size for i in entries)>100*1024*1024:
                raise ValueError('DOCX展开额度超限')
            info=archive.getinfo('word/document.xml')
            if info.file_size>8*1024*1024 or info.file_size>max(1,info.compress_size)*200:
                raise ValueError('DOCX正文展开额度超限')
            with archive.open(info) as stream:data=stream.read(8*1024*1024+1)
            if b'\x00' in data:raise ValueError('DOCX XML不接受UTF-16/32或NUL，保留原文件')
            if len(data)>8*1024*1024 or b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():
                raise ValueError('DOCX正文超限或包含实体声明')
            import io
            depth=nodes=0
            parser=ElementTree.iterparse(io.BytesIO(data),events=('start','end'))
            for event,node in parser:
                if event=='start':
                    depth+=1;nodes+=1
                    if depth>128 or nodes>100000:raise ValueError('DOCX XML结构额度超限')
                else:depth-=1
            root=parser.root
        # Return identifiers only. Personal scientific summaries stay local.
        text = ' '.join(n.text or '' for n in root.iter(
            '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t'))
        identifiers = sorted({doi(x.rstrip('.,;)')) for x in
            re.findall(r'10\.\d{4,9}/[^\s<>"\[\]]+', text)})
        result = {'kind': 'reading_reference', 'dois': identifiers}
    elif path.suffix.lower() == '.pdf':
        import pymupdf
        from core.api import services__validate_pdf as validate_pdf, services__verify_identity as verify_identity
        from core.api import services__pdf_dois as pdf_dois
        text = validate_pdf(path)
        with pymupdf.open(path) as doc:
            heading = _first_page_heading(doc)
            metadata_title = html.unescape(doc.metadata.get('title') or '').strip()
            # Publisher PDF metadata is often just a filename stem ("ci6c00425
            # 1..7").  Use the printed heading when the metadata title is not
            # actually present on the first page, so identity is verified
            # against the document instead of rejected.
            title = metadata_title
            if (not title or ' '.join(title.casefold().split()) not in ' '.join(text[:4000].casefold().split())) and heading:
                title = heading
            record = {'title': title}
            if _supplement_cover(text):
                raise ValueError('补充材料不能单独作为论文原文，保留待核对')
            identifiers = sorted(pdf_dois(path, text))
            if len(identifiers) == 1:
                record['doi'] = identifiers[0]
            if not record.get('doi'):
                # arXiv preprints have no DOI; the permanent arXiv id is the
                # catalog identity and avoids a permanent "missing DOI" hold.
                arxiv = re.search(r'arXiv[:\s]*(\d{4}\.\d{4,5})(?:v\d+)?', text, re.I)
                if arxiv:
                    record['arxiv_id'] = arxiv.group(1)
            verify_identity(path, record)
            result = {'kind': 'original_pdf', 'record': record, 'pages': len(doc)}
    else:
        raise ValueError('仅支持原文PDF或Word书目/阅读笔记')
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError('文件仍在写入，留待下一轮')
    return {**result, 'source_hash': digest}


def _store_item(catalog, path, source_hash, paper_id, state, error, stored_path=None, original_path=None):
    with catalog.connect() as db:
        if original_path is not None and str(original_path) != str(path):
            db.execute('DELETE FROM manual_literature_items WHERE path=?', (str(original_path),))
        db.execute('''INSERT INTO manual_literature_items(path,source_hash,paper_id,state,error,updated,stored_path)
                      VALUES(?,?,?,?,?,?,?)
                      ON CONFLICT(path) DO UPDATE SET source_hash=excluded.source_hash,paper_id=excluded.paper_id,
                      state=excluded.state,error=excluded.error,updated=excluded.updated,stored_path=excluded.stored_path''',
                   (str(path), source_hash, paper_id, state, error, time.time(),
                    str(stored_path) if stored_path else None))


def _bind_original(catalog, config, path, paper, expected):
    from core.api import services__store_asset as store_asset, services__verify_identity as verify_identity
    from core.api import catalog__now as now

    text = verify_identity(path, paper['metadata'])
    version = paper['metadata'].get('arxiv_version_id')
    if version and version.lower() not in text.lower():
        raise ValueError('预印本版本未核对，保留待确认')
    target, digest = store_asset(path, config)
    if digest != expected:
        raise ValueError('导入复制期间文件变化，阻止绑定')
    with catalog.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        current = db.execute('SELECT * FROM papers WHERE id=?', (paper['id'],)).fetchone()
        if current is None or json.loads(current['metadata']) != paper['metadata']:
            raise ValueError('文献身份已变化，保留原绑定')
        if current['asset_hash'] == digest and current['asset_path'] == target:
            return
        if current['asset_path'] or current['asset_hash'] not in (None, '', digest) or current['decision'] != 'unreviewed':
            raise ValueError('原文或人工决定已变化，保留原绑定')
        db.execute("UPDATE papers SET asset_path=?,asset_hash=?,acquisition='available' WHERE id=?",
                   (target, digest, paper['id']))
        db.execute('INSERT INTO events(paper_id,kind,payload,created) VALUES(?,?,?,?)',
                   (paper['id'], 'manual_library_import', json.dumps({'path':str(path), 'sha256':digest}), now()))


def _process_file(catalog, config, path, seed_lane, seed_storage=None, storage=None, *, upload=False):
    from core.api import catalog__ROOT as ROOT
    pid = None; digest = ''; error = ''; state = ''; stored = None
    try:
        command = [config.get('manual_literature', {}).get('pdf_python') or sys.executable, '-m', 'reading.manual_literature', str(path)]
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise ValueError(result.stderr[-1000:])
        info = json.loads(result.stdout); digest = info['source_hash']
        with path.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
                raise ValueError('文件在解析后变化，留待下一轮')
        with catalog.connect() as db:
            if info['kind'] == 'original_pdf':
                matches = list(db.execute('SELECT id FROM papers WHERE asset_hash=?', (digest,)))
            else:
                matches = [row for identifier in info['dois'] for row in db.execute(
                    "SELECT paper_id AS id FROM identifiers WHERE kind='doi' AND value=?", (identifier,))]
        ids = {row['id'] for row in matches}
        if len(ids) > 1:
            raise ValueError('对应多个文献身份，保留待核对')
        if ids:
            pid = next(iter(ids))
        elif info['kind'] == 'original_pdf':
            record = info['record']
            identifier = (('doi', record['doi']) if record.get('doi') else
                          ('arxiv_id', record['arxiv_id']) if record.get('arxiv_id') else None)
            if not identifier:
                raise ValueError('新PDF缺少唯一DOI或arXiv标识，保留待身份核对')
            with catalog.connect() as db:
                existing = db.execute("SELECT paper_id FROM identifiers WHERE kind=? AND value=?",
                                      identifier).fetchone()
            pid = existing['paper_id'] if existing else catalog.upsert(
                record, reason='文献库种子' if seed_lane else '手动DOI原文',
                candidate=not seed_lane)
        else:
            raise ValueError('阅读笔记没有唯一已登记论文；请放入论文原文PDF')
        paper = catalog.get(pid)
        if seed_lane and path.suffix.lower() != '.pdf':
            raise ValueError('文献库只接受原文PDF作为种子')
        alternate = False
        if info['kind'] == 'original_pdf':
            if paper.get('asset_hash') and paper['asset_hash'] != digest:
                # The same DOI is already stored from another copy.  Never
                # overwrite the canonical original. A library seed must still
                # register and leave the intake directory instead of looping.
                if not (seed_lane and paper['acquisition'] == 'available'
                        and paper.get('asset_path') and Path(paper['asset_path']).is_file()):
                    raise ValueError('同一文献原文版本/指纹不同，不覆盖现有原文')
                alternate = True
            if not paper.get('asset_path'):
                _bind_original(catalog, config, path, paper, digest)
                paper = catalog.get(pid)
        if paper['acquisition'] != 'available' or not paper.get('asset_hash') or not Path(paper.get('asset_path') or '').is_file():
            raise ValueError('论文原文尚未取得，笔记不替代原文')
        with Path(paper['asset_path']).open('rb') as stream:
            actual = hashlib.file_digest(stream, 'sha256').hexdigest()
        if actual != paper['asset_hash']:
            raise ValueError('已入库原文指纹变化，保留待核对')
        protected = any(paper['metadata'].get(k) for k in
                        ('identity_review_required', 'version_review_required', 'out_of_scope'))
        if seed_lane:
            from .storage import move_verified
            def seed_guard():
                current = catalog.get(pid)
                if current.get('asset_hash') != actual or not Path(current.get('asset_path') or '').is_file():
                    raise ValueError('种子原文指纹变化，保留原文件')
            keep = config.get('manual_literature', {}).get('keep_seed_originals') is True
            seed_guard()
            from fetch.api import manual_seed_lineage__register_root as register_root
            evidence = path if keep and not upload and not alternate else paper['asset_path']
            register_root(catalog, paper, evidence, actual)
            if upload:
                stored = Path(paper['asset_path'])
            elif keep:
                stored = path
            else:
                destination = seed_storage / 'alternates' if alternate else seed_storage
                stored = move_verified(path, destination, digest, seed_guard)
            state = 'seed_stored'
            if alternate:
                error = '文献库副本与已入库原文指纹不同；种子使用已入库原文'
        else:
            if not paper.get('seed') and paper.get('candidate_order') is None:
                catalog.upsert({'title': paper['title'], 'doi': paper['metadata'].get('doi')},
                               reason='手动DOI原文', candidate=True)
                paper = catalog.get(pid)
            if info['kind'] == 'original_pdf':
                from .storage import move_verified
                def guard():
                    current = catalog.get(pid)
                    if current.get('asset_hash') != digest or not Path(current.get('asset_path') or '').is_file():
                        raise ValueError('手动原文指纹变化，保留原文件')
                stored = move_verified(path, storage, digest, guard)
                state = 'stored'
            else:
                state = 'manual_protected' if protected else 'manual_registered'
    except Exception as exc:
        if upload:
            raise
        state = 'seed_needs_inspection' if seed_lane else 'needs_inspection'
        error = str(exc)[-1000:]
    _store_item(catalog, stored or path, actual if upload else digest, pid, state, error,
                stored_path=stored, original_path=path if stored and stored != path else None)
    return {'path': str(stored or path), 'source_path': str(path), 'paper_id': pid,
            'state': state, 'error': error, 'seed': seed_lane}


def import_selected_pdf(catalog, config, path):
    """Import one explicit selection and retain the canonical original as root evidence."""
    install(catalog)
    return _process_file(catalog, config, Path(path), True, upload=True)


def run_once(catalog, config):
    policy = config.get('manual_literature', {})
    if not policy.get('enabled'):
        return {'state': 'disabled'}
    install(catalog)
    manual_folder = Path(policy['directory']).expanduser().resolve()
    seed_folder = Path(policy.get('seed_directory') or Path.home() / 'Desktop/文献库').expanduser().resolve()
    seed_storage = Path(policy.get('seed_storage_directory') or seed_folder.parent / 'library/seeds').expanduser().resolve()
    storage = Path(policy.get('storage_directory') or seed_folder.parent / 'library/manual').expanduser().resolve()
    for folder in (manual_folder, seed_folder, seed_storage, storage):
        folder.mkdir(parents=True, exist_ok=True)
    if manual_folder == seed_folder or seed_folder.is_relative_to(manual_folder) or manual_folder.is_relative_to(seed_folder):
        raise ValueError('文献库种子目录不能与文献暂存目录重合或嵌套')
    for folder,label in ((seed_storage,'种子库'),(storage,'原文存储')):
        if folder in (manual_folder,seed_folder) or folder.is_relative_to(manual_folder) or manual_folder.is_relative_to(folder) or folder.is_relative_to(seed_folder) or seed_folder.is_relative_to(folder):
            raise ValueError(label+'目录不能与暂存/种子入口重合或嵌套')
    root = catalog.path.parent
    from core.api import services__atomic_json as atomic_json
    with (root / 'manual-literature.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {'state': 'waiting_scan_lock'}
        report = {'state': 'checked', 'updated': time.time(), 'directory': str(manual_folder),
                  'seed_directory': str(seed_folder), 'seed_storage_directory': str(seed_storage),
                  'storage_directory': str(storage), 'items': []}
        present = set()
        for folder, seed_lane in ((seed_folder, True), (manual_folder, False)):
            if not folder.is_dir():
                continue
            for path in sorted(folder.rglob('*')):
                if seed_lane and is_reading_asset(path,folder):
                    continue
                if not path.is_file() or path.is_symlink() or path.suffix.lower() not in ('.pdf', '.docx'):
                    continue
                present.add(str(path))
                report['items'].append(_process_file(catalog, config, path, seed_lane, seed_storage, storage))
        keep = {'stored','seed_stored'}
        reported = {str(item['path']) for item in report['items']}
        with catalog.connect() as db:
            for row in db.execute("SELECT path,source_hash,paper_id,state,error,stored_path FROM manual_literature_items "
                                  "WHERE state IN ('stored','seed_stored') ORDER BY path"):
                if row['path'] in reported:
                    continue
                report['items'].append({'path':row['path'],'source_path':row['path'],'stored_path':row['stored_path'],
                                        'paper_id':row['paper_id'],'state':row['state'],'error':row['error'],
                                        'seed':row['state']=='seed_stored'})
            for row in db.execute("SELECT path,state FROM manual_literature_items"):
                if row['state'] in keep:
                    continue
                if row['path'] not in present:
                    db.execute("UPDATE manual_literature_items SET state='removed',error='文件已移出手动库',updated=? WHERE path=?",
                               (time.time(), row['path']))
        from fetch.api import manual_seed_lineage__reconcile as reconcile
        report['lineage'] = reconcile(catalog)
        report['archive'] = {'state': 'disabled', 'reason': '文献库改为种子入口；原文存储目录为 ' + str(storage)}
        if policy.get('keep_seed_originals') is True:
            from .library_index import rebuild
            rebuild(seed_folder, [item for item in report['items']
                                                    if item['source_path'] in present],jobs=root/'manual-cards')
        atomic_json(root / 'manual-literature-status.json', report)
        return report


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('file')
    parser.add_argument('--import-config')
    parser.add_argument('--paper-id')
    parser.add_argument('--source-hash')
    args = parser.parse_args()
    info = inspect_file(args.file)
    if args.import_config:
        from core.api import catalog__Catalog as Catalog, catalog__load_config as load_config
        config = load_config(args.import_config)
        catalog = Catalog(config['catalog_path'])
        if info['source_hash'] != args.source_hash:
            raise ValueError('扫描后文件变化，阻止导入')
        _bind_original(catalog, config, Path(args.file), catalog.get(args.paper_id), args.source_hash)
    print(json.dumps(info, ensure_ascii=False))
