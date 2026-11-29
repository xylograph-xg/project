"""Paginate original papers, manual roots and private reading records."""
import json
from .reading_library import ensure_installed


def page(catalog, *, tab='all', query='', limit=100, offset=0, channel=''):
    filters = {'all': '1', 'manual': 'm.paper_id IS NOT NULL', 'read': 'r.is_read=1',
               'seeds': 'p.seed=1', 'pending': "p.acquisition LIKE 'needs%'",
               'originals': "coalesce(p.asset_path,m.source_path) IS NOT NULL"}
    if tab not in filters or not 1 <= limit <= 200 or offset < 0:
        raise ValueError('列表类型或分页参数无效')
    ensure_installed(catalog)
    conditions = [filters[tab]]
    parameters = []
    if query.strip():
        conditions.append("""(instr(unicode_fold(p.title),unicode_fold(?)) OR
                            instr(unicode_fold(p.metadata),unicode_fold(?)) OR
                            instr(unicode_fold(r.note),unicode_fold(?)))""")
        parameters.extend([query.strip()] * 3)
    if channel:
        conditions.append("EXISTS (SELECT 1 FROM json_each(p.metadata,'$.channels') WHERE value=?)")
        parameters.append(channel)
    source = """FROM papers p LEFT JOIN manual_seed_roots m ON m.paper_id=p.id
                LEFT JOIN paper_reading_state r ON r.paper_id=p.id WHERE """ + ' AND '.join(conditions)
    with catalog.connect() as db:
        db.execute('BEGIN')
        revision = db.execute('SELECT value FROM catalog_revision WHERE id=1').fetchone()[0]
        total = db.execute('SELECT count(*) ' + source, parameters).fetchone()[0]
        rows = db.execute("""SELECT p.id,p.title,p.metadata,p.acquisition,p.asset_path,p.seed,
                             m.paper_id IS NOT NULL AS manual_selected,
                             coalesce(r.is_read,0) AS is_read,coalesce(r.note,'') AS note,
                             coalesce(r.note_version,0) AS note_version,r.read_at,
                             coalesce(p.asset_path,m.source_path) IS NOT NULL AS has_original """ + source +
                          ' ORDER BY p.created DESC,p.id LIMIT ? OFFSET ?', [*parameters,limit,offset])
        papers = []
        for row in rows:
            paper = dict(row)
            metadata = json.loads(paper['metadata'])
            paper['metadata'] = {key:metadata[key] for key in
                                 ('title','doi','year','venue','authors','abstract','arxiv_id','channels')
                                 if key in metadata}
            for key in ('manual_selected','is_read','seed','has_original'):
                paper[key] = bool(paper[key])
            papers.append(paper)
    return dict(papers=papers,total=total,offset=offset,limit=limit,revision=revision)
