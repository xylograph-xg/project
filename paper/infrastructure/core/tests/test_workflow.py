import json
import tempfile
import unittest
from core.api import paths__WorkspacePath as Path
from unittest.mock import patch

from core.catalog import Catalog
from core.services import StorageUnavailable, archive_root, store_asset, verify_identity, public_url


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.catalog=Catalog(self.root/'catalog.db')
        self.config={'archive_volume':str(self.root),'archive_root':str(self.root/'archive'),'require_mounted_volume':False}
    def tearDown(self):
        self.temp.cleanup()

    def test_title_identity_survives_doi_enrichment_and_reopen(self):
        first=self.catalog.upsert({'title':'Triplet coherence in rubrene'},candidate=True)
        second=self.catalog.upsert({'title':'Triplet coherence in rubrene','doi':'https://doi.org/10.1000/ABC'})
        self.assertEqual(first,second)
        self.assertEqual(Catalog(self.root/'catalog.db').get(first)['metadata']['doi'],'10.1000/abc')
        self.assertEqual(self.catalog.get(first)['candidate_order'],1)

    def test_conflicting_dois_remain_separate(self):
        a=self.catalog.upsert({'title':'Same title','doi':'10.1/a'})
        b=self.catalog.upsert({'title':'Same title','doi':'10.1/b'})
        self.assertNotEqual(a,b)

    def test_source_identifiers_cannot_merge_two_existing_papers(self):
        self.catalog.upsert({'title':'A','doi':'10.1/a'})
        self.catalog.upsert({'title':'B','semantic_scholar_id':'s2-b'})
        with self.assertRaises(ValueError):
            self.catalog.upsert({'title':'A','doi':'10.1/a','semantic_scholar_id':'s2-b'})
        self.catalog.upsert({'title':'C','doi':'10.1/c','semantic_scholar_id':'s2-c'})
        with self.assertRaises(ValueError):
            self.catalog.upsert({'title':'C','doi':'10.1/other','semantic_scholar_id':'s2-c'})

    def test_queue_deduplicates_recovers_and_retries(self):
        pid=self.catalog.upsert({'title':'A'})
        job=self.catalog.enqueue('acquire',pid)
        self.assertEqual(job,self.catalog.enqueue('acquire',pid))
        claimed=self.catalog.claim();self.assertEqual(claimed['id'],job)
        reopened=Catalog(self.root/'catalog.db');reopened.recover()
        self.assertEqual(reopened.jobs()[0]['state'],'failed')
        reopened.retry(job);self.assertEqual(reopened.claim()['id'],job)


    def test_unmounted_ssd_does_not_create_fallback(self):
        self.config['require_mounted_volume']=True
        with self.assertRaises(StorageUnavailable):
            archive_root(self.config)
        self.assertFalse((self.root/'archive').exists())

    def test_pdf_asset_hash_dedup_and_wrong_paper(self):
        import pymupdf
        file=self.root/'source.pdf'
        doc=pymupdf.open();page=doc.new_page();page.insert_text((50,50),'Triplet coherence in rubrene DOI: 10.1000/abc');doc.save(file);doc.close()
        verify_identity(file,{'title':'Triplet coherence in rubrene','doi':'10.1000/abc'})
        with self.assertRaises(ValueError):
            verify_identity(file,{'title':'Entirely unrelated methods for galaxies','doi':'10.1000/other'})
        a=store_asset(file,self.config);b=store_asset(file,self.config)
        self.assertEqual(a,b)
        Path(a[0]).write_bytes(b'corrupted')
        with self.assertRaises(ValueError):
            store_asset(file,self.config)


    def test_download_rejects_private_destination_and_credentials(self):
        with patch('socket.getaddrinfo',return_value=[(None,None,None,None,('127.0.0.1',80))]):
            with self.assertRaises(ValueError):
                public_url('http://host/source.pdf')
        with self.assertRaises(ValueError):
            public_url('https://user:password@example.org/file.pdf')

    def test_download_accepts_dns_resolved_local_proxy_fake_ip_only(self):
        with patch('socket.getaddrinfo',return_value=[(None,None,None,None,('198.18.0.77',443))]):
            self.assertEqual(public_url('https://www.nature.com/article.pdf'),'https://www.nature.com/article.pdf')
        with patch('socket.getaddrinfo',return_value=[(None,None,None,None,('198.18.0.5',80))]):
            with self.assertRaises(ValueError):
                public_url('http://198.18.0.5/source.pdf')


class HistoricalJobTests(unittest.TestCase):
    def test_retired_jobs_are_inert_when_fetch_reopens_the_catalog(self):
        with tempfile.TemporaryDirectory() as directory:
            catalog = Catalog(Path(directory)/'catalog.db')
            rows = [('s', 'screen', 'queued'), ('r', 'deep_read', 'running'), ('a', 'auto_select', 'failed')]
            with catalog.connect() as db:
                db.executemany("INSERT INTO jobs(id,kind,state,payload,error,created,updated) "
                               "VALUES(?,?,?,'{}','original receipt','old','old')", rows)
            reopened = Catalog(catalog.path)
            reopened.recover()
            self.assertIsNone(reopened.claim())
            for job, kind, _ in rows:
                self.assertIsNone(reopened.claim((kind,)))
                with self.assertRaises(ValueError):
                    reopened.enqueue(kind)
                self.assertIsNone(reopened.finish(job, 'done'))
                with self.assertRaises(ValueError):
                    reopened.retry(job)
            with reopened.connect() as db:
                self.assertEqual([tuple(r) for r in db.execute(
                    "SELECT id,kind,state FROM jobs WHERE updated='old' AND attempts=0 AND error='original receipt' ORDER BY rowid")], rows)


    def test_p5_reads_the_original_with_an_older_receipt_schema(self):
        from core.api import literature_catalog__source_records
        with tempfile.TemporaryDirectory() as directory:
            catalog = Catalog(Path(directory)/'catalog.db')
            pid = catalog.upsert({'title':'OLED emitter'})
            catalog.update(pid, acquisition='available', asset_path='old-location.pdf', asset_hash='original')
            with catalog.connect() as db:
                db.execute('CREATE TABLE web_card_jobs(paper_id TEXT,receipt TEXT)')
                db.execute('INSERT INTO web_card_jobs VALUES(?,?)', (pid,'original receipt'))
            row, = literature_catalog__source_records(catalog.path,[pid])
            self.assertEqual((row['id'],row['asset_hash'],row['materials']), (pid,'original',[]))
            with catalog.connect() as db:
                self.assertEqual(db.execute('SELECT receipt FROM web_card_jobs').fetchone()[0], 'original receipt')


if __name__=='__main__':
    unittest.main()
