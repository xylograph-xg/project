import unittest
import hashlib
import tempfile
from pathlib import Path
from core.catalog import Catalog
from fetch import manual_seed_lineage as lineage

class ManualLineageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.catalog = Catalog(self.root/'catalog.db')
        self.source = self.root/'original.pdf'
        self.source.write_bytes(b'synthetic original')
        self.source_hash = hashlib.sha256(self.source.read_bytes()).hexdigest()

    def tearDown(self):
        self.temp.cleanup()

    def paper(self, title):
        return self.catalog.upsert({'title':title, 'doi':'10.1000/'+title})

    def register(self,pid):
        lineage.install(self.catalog)
        lineage.register_root(self.catalog,self.catalog.get(pid),self.source,self.source_hash)

    def test_descendant_promotion_keeps_recursive_manual_origin_and_cycles_are_bounded(self):
        root=self.paper('root');self.register(root)
        child=self.catalog.upsert({'title':'child','doi':'10.1000/child','discovered_from_seed_dois':['10.1000/root']})
        self.catalog.upsert({'title':'child','doi':'10.1000/child'},seed=True)
        grand=self.catalog.upsert({'title':'grand','doi':'10.1000/grand','discovered_from_seed_dois':['10.1000/child']})
        self.catalog.upsert({'title':'root','doi':'10.1000/root','discovered_from_seed_dois':['10.1000/grand']})
        self.assertEqual(lineage.reconcile(self.catalog),{'manual_seeds':1,'derived':2})
        with self.catalog.connect() as db:
            self.assertEqual({r[0] for r in db.execute('SELECT paper_id FROM manual_seed_lineage')},{child,grand})
        self.assertTrue(self.catalog.get(child)['seed'])

    def test_exact_legacy_reason_backfills_but_ambiguous_parent_does_not(self):
        root=self.paper('root');child=self.paper('child')
        self.catalog.upsert({'title':'child','doi':'10.1000/child'},reason='参考文献：root')
        self.register(root)
        self.assertEqual(lineage.reconcile(self.catalog)['derived'],1)
        self.catalog.upsert({'title':'same','doi':'10.1000/one'})
        self.catalog.upsert({'title':'same','doi':'10.1000/two'})
        self.catalog.upsert({'title':'ambiguous','doi':'10.1000/ambiguous'},reason='引用种子：same')
        with self.catalog.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM seed_discovery_origins WHERE seed_doi IN ('10.1000/one','10.1000/two')").fetchone()[0],0)

    def test_library_filters_split_roots_derived_and_ordinary(self):
        root = self.paper('root')
        self.register(root)
        child = self.catalog.upsert({'title':'child', 'discovered_from_seed_dois':['10.1000/root']})
        ordinary = self.paper('ordinary')
        lineage.reconcile(self.catalog)
        with self.catalog.connect() as db:
            for group, expected in [('deep_manual_seeds',root), ('deep_manual_derived',child), ('deep_regular',ordinary)]:
                condition = lineage.library_condition(db,group)
                self.assertEqual([r[0] for r in db.execute('SELECT id FROM papers WHERE '+condition)], [expected])

    def test_multiple_roots_are_preserved_and_repeated_scan_is_stable(self):
        a=self.paper('a');b=self.paper('b');self.register(a);self.register(b)
        self.catalog.upsert({'title':'child','doi':'10.1000/child','discovered_from_seed_dois':['10.1000/a']})
        self.catalog.upsert({'title':'child','doi':'10.1000/child','discovered_from_seed_dois':['10.1000/b']})
        lineage.reconcile(self.catalog)
        with self.catalog.connect() as db:before=db.execute('SELECT value FROM catalog_revision').fetchone()[0]
        self.register(a);lineage.reconcile(self.catalog)
        with self.catalog.connect() as db:self.assertEqual(db.execute('SELECT value FROM catalog_revision').fetchone()[0],before)
        with self.catalog.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM manual_seed_lineage').fetchone()[0],2)
