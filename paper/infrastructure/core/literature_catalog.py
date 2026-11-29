"""Read-only source identities and pointers to existing materials for P5."""
import json
from pathlib import Path
import sqlite3


def source_records(catalog_path, paper_ids):
    """Read current source identities and exact registered material pointers, max 100.

    No receipt bodies, scientific cards or workflow writes. Paths are local inputs,
    not authorization to resend or modify the original materials.
    """
    if not isinstance(paper_ids, list) or not 1 <= len(paper_ids) <= 100 or any(not isinstance(p, str) for p in paper_ids):
        raise ValueError('须指定1–100个文献ID')
    db = sqlite3.connect(Path(catalog_path).resolve().as_uri()+'?mode=ro', uri=True, timeout=3)
    db.row_factory = sqlite3.Row
    try:
        db.execute('PRAGMA query_only=ON'); db.execute('BEGIN')
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        marks = ','.join('?' for _ in paper_ids)
        rows = {r['id']:dict(r) for r in db.execute('SELECT id,title,metadata,acquisition,asset_path,asset_hash FROM papers WHERE id IN ('+marks+')',paper_ids)}
        for row in rows.values(): row['metadata']=json.loads(row['metadata']); row['materials']=[]
        for table in ('web_card_jobs','card_review_jobs','card_correction_jobs'):
            if table not in tables: continue
            identity = 'paper_id' if table=='web_card_jobs' else 'id'
            columns = {r['name'] for r in db.execute(f'PRAGMA table_info({table})')}
            if not {'paper_id','source_sha256','folder',identity} <= columns:
                continue
            for r in db.execute(f'SELECT paper_id,source_sha256,folder,{identity} AS original_job_id FROM {table} WHERE paper_id IN ({marks})',paper_ids):
                if r['paper_id'] in rows and r['folder']:
                    rows[r['paper_id']]['materials'].append({**dict(r),'lane':table})
        return list(rows.values())
    finally:
        db.close()
