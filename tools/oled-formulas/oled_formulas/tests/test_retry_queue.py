import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from codex_web_client.api import Client
from oled_formulas import retry_queue as queue


class RetryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript("""create table batches(id integer primary key,state,reason);
            create table pending_collections(batch);create table outputs(batch);
            create table formula_paper_order(batch,first_batch);
            insert into formula_paper_order values(1,1),(2,2),(3,3),(4,4),(5,5);
            insert into batches values(3,'app_queued',null);""")
        queue.init(db)
        self.sha = hashlib.sha256(b'frozen').hexdigest()
        for n in (1,2,4,5):
            f = self.root/'batches'/f'{n:06d}'
            f.mkdir(parents=True)
            (f/'batch.zip').write_bytes(b'frozen')
            (f/'packet.json').write_text(json.dumps(dict(batch=n,sha256=self.sha)))
            (f/'app-job.json').write_text(json.dumps(dict(key=f'oled-{n}-{self.sha}')))
            reason = 'TimeoutExpired' if n==4 else 'cli_exit_1'
            db.execute("insert into batches values(?,'review',?)",(n,'App 回执待核对：'+reason))
        db.execute('insert into outputs values(5)')
        queue.enqueue(db,self.root,Mock())

    def test_rotate_after_failure_restart_and_delay(self):
        db = self.db
        order = lambda: [t[0] for t in queue.candidates(db,5)]
        self.assertEqual(order(),[3,1,2])
        db.execute('delete from retry_queue where batch=1')
        queue.enqueue(db,self.root,Mock(),batch=1)
        self.assertEqual(order(),[3,2])
        db.execute('update retry_queue set ready=0')
        queue.init(db)
        queue.enqueue(db,self.root,Mock())
        self.assertEqual(order(),[3,2,1])

    def test_same_key_recovery_and_terminal_proof(self):
        client = Client(self.root/'client')
        key = 'oled-1-'+self.sha
        client.submit(key,'sample',guarded=True,require_command=True)
        f = client._receipt_dir(key)/'attempt-1'
        f.mkdir(parents=True)
        with client._connect() as db:
            db.execute("insert into model_attempts(job,number,model,effort) values(?,1,'test','high')",(key,))
            db.execute("update jobs set state='review',reason='cli_exit_1'")
        ticket = self.db.execute('select ticket from retry_queue where batch=1').fetchone()[0]
        reopen = lambda: queue.reopen(client,self.db,self.root/'batches/000001',1,ticket)
        with self.assertRaises(ValueError):
            reopen()
        (f/'events.jsonl').write_text('{"type":"turn.failed","error":{"message":"failed"}}\n')
        reopen()
        reopen()
        self.assertEqual(client.get(key)['state'],'queued')
        with client._connect() as db:
            self.assertEqual(db.execute('select count(*) from retry_history').fetchone()[0],1)
        self.assertTrue((f/'events.jsonl').exists())
