from core.api import paths__WorkspacePath as Path
import tempfile
import unittest
from core.catalog import Catalog


class AssetIntegrity(unittest.TestCase):
    def test_fresh_catalog_never_reports_acquisition_without_asset_as_done(self):
        with tempfile.TemporaryDirectory() as td:
            catalog=Catalog(Path(td)/'catalog.sqlite3');pid=catalog.upsert({'title':'Synthetic source'})
            for kind in ('acquire','acquire_fallback'):
                jid=catalog.enqueue(kind,pid);catalog.claim((kind,));catalog.finish(jid,'done')
                with catalog.connect() as db:
                    self.assertEqual(db.execute('SELECT state FROM jobs WHERE id=?',(jid,)).fetchone()[0],'deferred')
            path = Path(td) / 'source.pdf'
            catalog.update(pid, acquisition='available', asset_path=str(path))
            for kind in ('acquire', 'acquire_fallback'):
                jid = catalog.enqueue(kind, pid)
                catalog.finish(jid, 'done')
                with catalog.connect() as db:
                    self.assertEqual(db.execute('SELECT state FROM jobs WHERE id=?',(jid,)).fetchone()[0], 'deferred')
            path.write_bytes(b'%PDF-1.4\nfixture\n%%EOF')
            jid=catalog.enqueue('acquire',pid);catalog.claim(('acquire',));catalog.finish(jid,'done')
            with catalog.connect() as db:self.assertEqual(db.execute('SELECT state FROM jobs WHERE id=?',(jid,)).fetchone()[0],'done')

    def test_terminal_fetch_policy_survives_base_guard(self):
        from fetch.fetch_policy import install
        with tempfile.TemporaryDirectory() as td:
            catalog=Catalog(Path(td)/'catalog.sqlite3');pid=catalog.upsert({'title':'Synthetic terminal source'});install(catalog)
            with catalog.connect() as db:db.execute("INSERT INTO fetch_targets(paper_id,input_hash,state) VALUES(?,?,'terminal')",(pid,'hash'))
            catalog.update(pid, acquisition='available', asset_path=str(Path(td)/'missing.pdf'))
            jid=catalog.enqueue('acquire',pid,{'manual_retry':True});catalog.claim(('acquire',));catalog.finish(jid,'done')
            with catalog.connect() as db:self.assertEqual(db.execute('SELECT state FROM jobs WHERE id=?',(jid,)).fetchone()[0],'needs_manual')

    def test_asset_replaced_during_stat_allows_writer_and_defers_completion(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as td:
            catalog = Catalog(Path(td)/'catalog.sqlite3')
            pid = catalog.upsert({'title': 'Synthetic changing source'})
            source = Path(td)/'a.pdf'
            source.touch()
            catalog.update(pid, acquisition='available', asset_path=str(source))
            jid = catalog.enqueue('acquire', pid)
            def replace_source(path):
                with catalog.connect() as writer:
                    writer.execute('PRAGMA busy_timeout=0')
                    writer.execute('UPDATE papers SET asset_path=? WHERE id=?', (str(path)+'-new', pid))
                return True
            with patch('core.catalog.Path.is_file', replace_source):
                self.assertEqual(catalog.finish(jid, 'done'), 'deferred')
