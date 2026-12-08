"""One offline queue rehearsal. Never contacts the desktop service."""
import contextlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import zipfile
from unittest.mock import Mock, patch

import pymupdf
from . import api, edition, editor, materials


class ManualCardsTest(unittest.TestCase):
    def test_missing_answer_retries_and_publication_replays_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root/'paper'
            folder.mkdir()
            pdf = folder/'source.pdf'
            pdf.write_bytes(b'%PDF-test')
            parts = [dict(first=1,last=1,file='source.pdf',sha256=materials.digest(pdf))]
            client = Mock()
            answer = dict(overview=['结论'],notes='正文',handoff='下一段',data=[])
            client.document_turn.side_effect = [
                TimeoutError('附件上传超时'), dict(state='answered', answer='{}'),
                dict(state='answered', answer=json.dumps(answer))]
            with api.database(root) as db, patch.object(materials,'publish',
                    side_effect=[OSError('本地发布中断'),None]), patch.object(api.library,'deliver'):
                db.execute("INSERT INTO jobs(key,paper,title,parts,state,ticket) VALUES(?,?,?,?,?,1)",
                           ('paper','paper','title',json.dumps(parts),'queued'))
                for attempt in range(4):
                    job = db.execute('SELECT * FROM jobs').fetchone()
                    api.execute(db,job,root,client)
                    if attempt < 3:
                        self.assertEqual(db.execute('SELECT step,state FROM jobs').fetchone()[:], (0,'queued'))
                        self.assertEqual(db.execute('SELECT count(*) '+api.ELIGIBLE,(0,)).fetchone()[0],0)
                self.assertEqual(db.execute('SELECT step,state FROM jobs').fetchone()[:],(1,'done'))
                self.assertEqual(client.document_turn.call_count,3)
                self.assertEqual(materials.read_result(folder,0),answer)
                self.assertEqual(len(list(folder.glob('receipt-1-previous-*.json'))),1)

    def test_supplement_captions_in_merged_blocks_and_abbreviated_headings(self):
        from .reading_package import illustrate, page_captions
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with pymupdf.open() as doc:
                page = doc.new_page()
                page.insert_text((50, 50), 'Supplementary Fig. 8 Spectrum .... S23', fontname='hebo')
                page.insert_text((50, 100), 'Figure 3 shows the comparison.')
                page.insert_text((50, 150), 'Supplementary Fig. 18 Radical conversion', fontname='hebo')
                page.insert_text((50, 200), 'Other text\nSupplementary Table 1. Rates')
                self.assertEqual(page_captions(page), ['Supplementary Figure 18', 'Supplementary Table 1'])
                doc.save(folder/'si.pdf')
            sections, _ = illustrate(folder, [dict(first=1,last=1,document='si.pdf',supplement='SI')],
                                     [dict(notes='### Fig. 18a\n### Supplementary Table 1')])
            self.assertIn('### Fig. 18a\n\n[Supplementary Figure 18', sections[0])
            self.assertIn('（查看原页）](si.pdf#page=1)', sections[0])

    def test_page_geometry_distinguishes_real_caption_and_neighboring_table(self):
        from .figure_crop import locate
        from .reading_package import caption_anchors
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((50, 50), 'Figure 1 displays the measured signal.', fontname='hebo')
            page.draw_rect((50, 80, 260, 180), color=(0,0,0))
            page.insert_text((50, 200), 'Figure 1. Spectrum')
            page.insert_text((50, 260), 'Table 1. Results for each sample and temperature.')
            for i in range(5):
                page.insert_text((55, 285+20*i), f'Sample {i+1}')
                page.insert_text((200, 285+20*i), str(300+10*i))
            boxes = locate(page, caption_anchors(page))
            self.assertTrue(boxes['Figure 1'].contains(pymupdf.Rect(50,80,260,180)))
            self.assertLess(boxes['Figure 1'].y1, 200)
            self.assertTrue(boxes['Table 1'].contains(pymupdf.Point(200, 364)))
            self.assertGreater(boxes['Table 1'].y0, 230)

    def test_unmatched_figure_is_scoped_to_source(self):
        from .reading_package import illustrate
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            parts = []
            for filename, caption in [('source.pdf','Fig. 1'), ('si.pdf','Fig. 2')]:
                with pymupdf.open() as doc:
                    doc.new_page().insert_text((50,50),caption)
                    doc.save(folder/filename)
                parts.append(dict(first=1,last=1,document=filename))
            parts[1]['supplement'] = 'si.pdf'
            with self.assertRaisesRegex(ValueError, '主文 p1–1 Figure 2'):
                illustrate(folder,parts,[dict(notes='## Figs. 1–2'),dict(notes='## 图 2')])

    def test_local_summary_survives_registration_and_first_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            library = base/'library'
            library.mkdir()
            original = library/'thesis.pdf'
            with pymupdf.open() as doc:
                doc.new_page().insert_text((50,50),'Original')
                doc.save(original)
            key = materials.digest(original)
            catalog = base/'catalog.sqlite3'
            root = base/'manual-cards'
            with contextlib.closing(sqlite3.connect(catalog)) as db, db:
                db.executescript('CREATE TABLE papers(id,title,asset_path); '
                                 'CREATE TABLE manual_seed_roots(paper_id,source_path,input_hash,registered);')
            with patch.object(editor,'library_root',return_value=library), patch.object(api,'ROOT',root), patch.object(api,'CATALOG',catalog):
                draft = editor.lookup(original.name)
                draft.update(name='我的论文',summary='我的小结')
                saved = editor.save({k:draft[k] for k in ('key','source','name','summary','revision','notes')})
                self.assertFalse(original.exists())
                self.assertEqual(editor.lookup(saved['source'])['summary'],'我的小结')
            current = library/saved['source']
            with contextlib.closing(sqlite3.connect(catalog)) as db, db:
                db.execute('INSERT INTO papers VALUES(?,?,?)',('id','title',str(current)))
                db.execute('INSERT INTO manual_seed_roots VALUES(?,?,?,0)',('id',str(current),key))
            adopted,parts = api.plan('id',catalog,root)
            self.assertEqual(adopted,key)
            folder=root/key
            materials.write(folder/'result-1.json',json.dumps(dict(overview=['结论'],notes='正文',data=[])))
            materials.publish(folder,'title',parts)
            with pymupdf.open(edition.publish(folder,'title',parts,library)) as doc:
                self.assertTrue(doc[0].get_text().startswith('小结'))
                self.assertIn('我的小结',doc[0].get_text())
            with api.database(root) as db:
                db.execute('CREATE TABLE library_inputs(path,stamp,paper,PRIMARY KEY(path,stamp))')
                db.execute('INSERT INTO library_inputs VALUES(?,?,?)',(saved['source'],'stamp','id'))
            moved = edition.publish(folder,'title',parts,library,{'name':'学位论文'})
            new_source = moved.with_name('学位论文.pdf')
            with contextlib.closing(sqlite3.connect(catalog)) as db:
                self.assertEqual(db.execute('SELECT source_path FROM manual_seed_roots').fetchone()[0],str(new_source))
                self.assertEqual(db.execute('SELECT asset_path FROM papers').fetchone()[0],str(new_source))
            with api.database(root) as db:
                self.assertEqual(db.execute('SELECT path FROM library_inputs').fetchone()[0],str(new_source.relative_to(library)))
            self.assertEqual((folder/'library-result').resolve(),moved)
            self.assertFalse(current.exists())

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
                                page.draw_rect(pymupdf.Rect(70,85,270,135), color=(0,0,0))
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
                content = dict(overview=['问题与结论'],notes='## 图 1\n\n光谱' if pdf and pdf.parent.name==short else '本段正文',handoff='已覆盖图 1',data=[])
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
            changes['summary'] = '我自己的结论。'
            attachment = delivered.parent/'补充材料'/'光谱.csv'
            attachment.parent.mkdir()
            attachment.write_text('原始数据')
            version = edition.state(root/short)['revision']
            edited = edition.publish(root/short,'short',[dict(first=1,last=1,file='source.pdf')],library,changes,version)
            self.assertFalse(delivered.exists())
            self.assertEqual(materials.digest(edited.with_name('光谱对照.pdf')),input_hash)
            with pymupdf.open(edited.with_name('光谱对照1.pdf')) as doc:
                self.assertTrue(doc[0].get_text().strip().startswith('小结'))
                self.assertIn('我自己的结论。',doc[0].get_text())
                self.assertIn('复核条件',''.join(p.get_text() for p in doc))
            self.assertEqual((edited.parent/'补充材料'/'光谱.csv').read_text(),'原始数据')
            self.assertFalse(delivered.parent.exists())
            cleared = edition.publish(root/short,'short',[],library,{'summary':''},version+1)
            with pymupdf.open(cleared) as doc:
                self.assertNotIn('我自己的结论。',doc[0].get_text())
            with self.assertRaisesRegex(ValueError,'已有新修改'):
                edition.publish(root/short,'short',[],library,changes,version)
            with zipfile.ZipFile(root/short/'reading-card.zip') as package:
                self.assertIsNone(package.testzip())
                self.assertIn('](assets/p1-figure-1.png)', package.read('report.md').decode())
                self.assertIn('assets/p1-figure-1.png', package.namelist())
            with zipfile.ZipFile(root/short/'data-package.zip') as data:
                self.assertEqual(data.read('data.csv'), (root/short/'data.csv').read_bytes())


if __name__=='__main__':
    unittest.main()
