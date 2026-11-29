"""Manual seed admission for fetch and formula processing."""
import sqlite3
import time
from contextlib import closing
from .paths import WorkspacePath as Path
from .control import read_record, mutate_record


def root(config):return Path(config['catalog_path']).parent

def active(config):
    if not config.get('catalog_path'):return False
    try:return read_record(root(config)/'seed-focus-control.json').get('enabled',False) is True
    except ValueError:return True  # Damaged admission control never opens ordinary work.


def allowed(config,paper_id):
    if not active(config):return True
    try:
        with closing(sqlite3.connect(Path(config['catalog_path']).as_uri()+'?mode=ro',uri=True,timeout=.3)) as db:
            return db.execute('SELECT 1 FROM manual_seed_roots WHERE paper_id=?',(paper_id,)).fetchone() is not None
    except (OSError,sqlite3.Error):return False


def set_enabled(config,enabled):
    if type(enabled) is not bool:raise ValueError('手选开关必须为布尔值')
    value=mutate_record(root(config)/'seed-focus-control.json',
        {'enabled':enabled,'updated':time.time(),'reason':'用户手选种子独占开关'},event='seed_focus_changed')
    return {'enabled':enabled,'control':value}
