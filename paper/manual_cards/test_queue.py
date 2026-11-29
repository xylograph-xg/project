"""One offline queue rehearsal. Never contacts the desktop service."""
import contextlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import zipfile
from unittest.mock import Mock

import pymupdf
from . import api, edition, materials


class ManualCardsTest(unittest.TestCase):
    def test_split_wait_interleave_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            library = Path(tmp)/'文献库'
            library.mkdir()
            root = Path(tmp)/'queue'
            catalog = Path(tmp)/'catalog'
            with contextlib.closing(sqlite3.connect(catalog)) as db:
                db.executescript("""CREATE TABLE papers(id,title,asset_path); CREATE TABLE manual_seed_roots(
                                 paper_id,source_path,input_hash,registered);""")
                for name,pages in [('long',70),('short',1)]:
                    path = Path(tmp)/(name+'.pdf')
                    with pymupdf.open() as doc:
                        for n in range(pages):
                            page = doc.new_page()
                            page.insert_text((70,70),f'Original page {n+1}')
                            if name == 'short':
                                page.insert_text((70,150),'Figure 1. Spectrum')
                        doc.save(path)
                    db.execute('INSERT INTO papers VALUES(?,?,?)',(name,name,str(path)))
                    db.execute('INSERT INTO manual_seed_roots VALUES(?,?,?,0)',(name,str(path),materials.digest(path)))
                db.commit()
            key,parts = api.plan('long',catalog,root)
            short,_ = api.plan('short',catalog,root)
            self.assertEqual([(p['first'],p['last']) for p in parts],[(1,18),(19,36),(37,54),(55,70)])
            for p in parts:
                with pymupdf.open(root/key/p['file']) as doc:
                    self.assertEqual(doc[0].get_text().strip(),f"Original page {p['first']}")
            api.enqueue(key,root)
            api.enqueue(short,root)
            client = Mock()
            calls = []
            profiles = []
            def turn(prompt,pdf,*,profile):
                profiles.append(profile)
                calls.append(pdf)
                if len(calls)==1:
                    return dict(state='pro_wait',detail='Pro model unavailable: 2099-11-28T21:05:00+08:00')
                content = dict(overview=['问题与结论'],notes='## 图 1\n\n光谱',handoff='已覆盖图 1',data=[])
                if len(calls)==4:
                    self.assertIn('已覆盖图 1',prompt)
                return dict(state='answered',id='example',answer=json.dumps(content))
            client.document_turn.side_effect = turn
            with api.database(root) as db:
                while (job:=db.execute("SELECT * FROM jobs WHERE state='queued' ORDER BY ticket LIMIT 1").fetchone()):
                    api.execute(db,job,root,client,output_library=library)
                    if len(calls)==1:
                        self.assertTrue(api.pending_quota(db))
                    if len(calls)==3:
                        db.execute('UPDATE quota SET reset=1')
            self.assertEqual(profiles,['pro','xhigh','xhigh','pro','pro','pro','pro'])
            self.assertEqual([p.parent.name if p else None for p in calls],[key,key,short,key,key,key,None])
            self.assertIn('pages-55-70.pdf',(root/key/'report.md').read_text())
            self.assertTrue((root/key/'data.csv').is_file())
            delivered = (root/short/'library-result').resolve()
            self.assertTrue(delivered.is_relative_to(library.resolve()))
            self.assertEqual(delivered.suffix,'.pdf')
            self.assertFalse(list(library.rglob('*.html')))
            self.assertEqual(len(list(library.glob('*/*.pdf'))), 4)
            index=(root.parent/'library-reader/index.html').read_text()
            self.assertIn(delivered.name,index)
            self.assertIn('/reading-data/'+short,index)
            input_hash = materials.digest(root/short/'source.pdf')
            changes = dict(name='光谱对照', markdown='## 光谱比较\n\n峰值已修改', notes=[dict(quote='峰值已修改',text='复核条件')])
            version = edition.state(root/short)['revision']
            edited = edition.publish(root/short,'short',[dict(first=1,last=1,file='source.pdf')],library,changes,version)
            self.assertFalse(delivered.exists())
            self.assertEqual(materials.digest(edited.with_name('光谱对照.pdf')),input_hash)
            with pymupdf.open(edited.with_name('光谱对照1.pdf')) as doc:
                self.assertIn('复核条件',''.join(p.get_text() for p in doc))
            with self.assertRaisesRegex(ValueError,'已有新修改'):
                edition.publish(root/short,'short',[],library,changes,version)
            with zipfile.ZipFile(root/short/'reading-card.zip') as package:
                self.assertIsNone(package.testzip())
                self.assertIn('](assets/p1.png)', package.read('report.md').decode())
                self.assertIn('assets/p1.png', package.namelist())
            with zipfile.ZipFile(root/short/'data-package.zip') as data:
                self.assertEqual(data.read('data.csv'), (root/short/'data.csv').read_bytes())


if __name__=='__main__':
    unittest.main()
