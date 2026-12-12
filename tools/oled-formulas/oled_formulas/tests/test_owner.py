import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from unittest.mock import patch

from core.api import paths__workspace_root as workspace_root
from codex_web_client.api import Client
from oled_formulas import app_queue, owner
from oled_formulas.display_equations import OUTPUT, POLICY
from oled_formulas.formula_only import CONTROLS, enabled
from oled_formulas.legacy_receipts import EntryTraces


class OwnerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.config = {'catalog_path': str(self.base/'catalog')}
        self.config_path = self.base/'config.json'
        self.config_path.write_text(json.dumps(self.config))
        home = patch.dict(os.environ, HOME=temp.name, PAPER_FORMULA_PYTHON=sys.executable)
        home.start()
        self.addCleanup(home.stop)
        folder = self.base/'original'
        self.output = folder/OUTPUT
        (self.output/'batches').mkdir(parents=True)
        self.queue = self.output/'queue.sqlite3'
        with closing(sqlite3.connect(self.queue)) as db:
            db.execute('create table batches(id integer primary key,state,reason)')
            db.execute("insert into batches values(1,'done',null)")
            db.commit()
        self.client = Client(owner.client_directory(self.output))
        (self.client.root/'worker.lock').touch()
        with closing(sqlite3.connect(folder/'jobs.sqlite3')) as db:
            db.execute('create table articles(id)')
        hashes = {}
        for name in CONTROLS:
            path = self.base/name
            path.write_text('{"paused_by_user": true}')
            hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.control = self.base/owner.CONTROL
        self.control.write_text(json.dumps(dict(enabled=True, folder=str(folder), pause_hashes=hashes,
                                               mode='temporary_queue', transport='codex_web_gpt', extraction=POLICY)))
        self.legacy_lock = self.base/'web-card-service.lock'
        self.legacy_lock.touch()

    def change(self, action):
        return owner.change(self.config, action)

    def adopt(self):
        self.change('pause')
        with patch.object(owner, 'verify_legacy_unloaded'):
            self.change('adopt')

    def cli(self, action):
        return [str(workspace_root()/'infrastructure/oled-formulas.command'), action, '--config', str(self.config_path)]

    def test_pause_handoff_double_start_fence_and_rollback(self):
        with self.assertRaises(ValueError):
            self.change('adopt')
        self.assertTrue(enabled(self.config))
        self.change('pause')
        with patch.object(owner, 'verify_legacy_unloaded'), owner.exclusive(self.legacy_lock):
            with self.assertRaises(RuntimeError):
                self.change('adopt')
            with self.assertRaises(RuntimeError):
                owner.check_legacy_drained(self.config)
        self.adopt()
        with self.assertRaisesRegex(ValueError, '离线'):
            self.change('start')
        resident = patch.object(owner,'live_pid',return_value=os.getpid())
        resident.start()
        self.addCleanup(resident.stop)
        record = self.change('start')
        self.assertFalse(enabled(self.config))
        self.assertEqual(record, self.change('start'))
        self.assertTrue(owner.eligible(self.base, record))
        self.change('pause')
        self.assertNotEqual(self.change('start')['app_epoch'],record['app_epoch'])
        self.change('pause')
        with owner.exclusive(self.base/owner.LOCK), self.assertRaises(RuntimeError):
            self.change('release')
        self.change('release')
        with self.assertRaises(ValueError):
            self.change('start')
        self.assertFalse(owner.read(self.control)['enabled'])

    def test_manual_start_releases_one_idle_probe_and_wakes_owner(self):
        self.adopt()
        with patch.object(owner, 'live_pid', return_value=os.getpid()), closing(sqlite3.connect(self.client.db)) as db:
            original = self.change('start')
            deadline = time.time() + 1800
            db.execute("INSERT INTO conversation_wait VALUES(1,?,NULL)", (deadline,))
            db.commit()
            resumed = self.change('start')
            self.assertNotEqual(original['app_epoch'], resumed['app_epoch'])
            self.assertEqual(db.execute('SELECT next_at,probe FROM conversation_wait').fetchone(), (0, None))
            self.assertEqual(self.change('start'), resumed)
            db.execute("INSERT INTO jobs(id,spec,state,created,updated) VALUES('a','{}','sending',0,0)")
            db.execute("UPDATE conversation_wait SET next_at=?,probe='a'", (deadline,))
            db.commit()
            self.assertEqual(self.change('start'), resumed)
            self.assertEqual(db.execute('SELECT next_at,probe FROM conversation_wait').fetchone(), (deadline, 'a'))

    def test_orphaned_app_worker_blocks_both_handoffs(self):
        self.change('pause')
        with owner.exclusive(self.client.root/'worker.lock'), patch.object(owner,'verify_legacy_unloaded'):
            with self.assertRaises(RuntimeError):
                owner.check_legacy_drained(self.config)
            with self.assertRaises(RuntimeError):
                self.change('adopt')
        self.adopt()
        with owner.exclusive(self.client.root/'worker.lock'):
            with self.assertRaises(RuntimeError):
                owner.check_app_drained(self.config)
            with self.assertRaises(RuntimeError):
                self.change('release')
        self.change('release')

    def test_disabled_and_bootout_are_both_required(self):
        from types import SimpleNamespace
        def result(code, stdout='', stderr=''):
            return SimpleNamespace(returncode=code, stdout=stdout, stderr=stderr)
        disabled = result(0, '"local.paper.web-cards" => disabled')
        gone = result(113, stderr='Could not find service "local.paper.web-cards"')
        for pair in ((disabled, result(0)), (result(0), gone), (disabled, result(1, stderr='permission denied'))):
            with patch.object(subprocess,'run',side_effect=pair), self.assertRaises(ValueError):
                owner.verify_legacy_unloaded()
        with patch.object(subprocess,'run',side_effect=(disabled,gone)):
            owner.verify_legacy_unloaded()

    def test_changed_pauses_or_receipt_database_fail_closed(self):
        self.adopt()
        for name in CONTROLS:
            path = self.base/name
            original = path.read_bytes()
            path.write_bytes(original+b' ')
            with self.assertRaises(ValueError):
                self.change('start')
            path.write_bytes(original)
        self.client.db.rename(self.client.db.with_suffix('.original'))
        with self.assertRaises(ValueError):
            self.change('start')
        self.assertFalse(self.client.db.exists())
        Client(self.client.root)
        with self.assertRaises(ValueError):
            self.change('start')
        with self.assertRaises(ValueError), patch.object(owner,'verify_legacy_unloaded'):
            self.change('adopt')

    def test_real_service_and_cli_resume_sending_into_review_without_resend(self):
        batch = self.output/'batches/000002'
        batch.mkdir()
        sha = '0'*64
        key = 'oled-2-'+sha
        (batch/'app-job.json').write_text(json.dumps(dict(key=key,sha256=sha,prompt='original')))
        (batch/'packet.json').write_text(json.dumps(dict(sha256=sha,batch=2)))
        self.client.submit(key,'original',guarded=True)
        with closing(sqlite3.connect(self.client.db)) as db, db:
            db.execute("update jobs set state='sending' where id=?",(key,))
        with closing(sqlite3.connect(self.queue)) as db, db:
            db.execute("insert into batches values(2,'app_prepared',null)")
            db.execute('create table crops(batch,job,paper,crop,unique(paper,crop))')
            db.execute("insert into crops values(2,'j','p','P0001')")
        self.adopt()
        def await_state(wanted):
            deadline = time.monotonic()+15
            while time.monotonic() < deadline:
                status = owner.status(self.config)
                if status['state'] == wanted:
                    return status
                self.assertIsNone(worker.poll())
                time.sleep(.05)
            self.fail(f'未观察到 {wanted}：{status}')
        worker = subprocess.Popen(self.cli('serve'))
        try:
            self.assertEqual(await_state('paused')['pid'],worker.pid)
            self.assertNotEqual(subprocess.run(self.cli('serve'),capture_output=True).returncode,0)
            self.legacy_lock.unlink()  # the dedicated runtime has no old service dependency
            subprocess.run(self.cli('start'),check=True,capture_output=True)
            status = await_state('finished')
            self.assertEqual(status['last_queue_observation']['counts'],{'done':1, 'review':1})
            self.assertEqual(self.client.get(key)['reason'],'interrupted_without_confirmed_exit')
            self.assertEqual(self.client.counts(),{'review':1})
            subprocess.run(self.cli('pause'),check=True,capture_output=True)
            await_state('paused')
        finally:
            worker.terminate()
            worker.wait(timeout=10)
        self.assertIsNone(owner.status(self.config)['pid'])
        self.change('release')

    def test_pause_drains_under_exclusive_lease(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        self.adopt()
        entered, release, stopping = Event(), Event(), Event()

        def ongoing(config, choice, *, stopping):
            entered.set()
            if not release.wait(10):
                raise AssertionError('test did not release in-flight client')
            self.assertFalse(owner.eligible(self.base, owner.read(self.control)))

        with patch('oled_formulas.formula_queue.run', side_effect=ongoing), ThreadPoolExecutor(1) as pool:
            worker = pool.submit(owner.serve, self.config, stopping)
            try:
                for _ in range(200):
                    if owner.status(self.config)['state'] == 'paused':
                        break
                    time.sleep(.01)
                self.change('start')
                self.assertTrue(entered.wait(5))
                self.change('pause')
                self.assertEqual(owner.status(self.config)['state'],'draining')
                self.assertNotEqual(subprocess.run(self.cli('check-app-drained'),capture_output=True).returncode,0)
                with self.assertRaises(RuntimeError):
                    self.change('release')
                release.set()
                for _ in range(200):
                    if owner.status(self.config)['state'] == 'paused':
                        break
                    time.sleep(.01)
                subprocess.run(self.cli('check-app-drained'),check=True,capture_output=True)
            finally:
                release.set()
                stopping.set()
            worker.result(timeout=5)

    def test_unbound_or_missing_traces_cannot_admit_an_old_batch(self):
        log = self.base/'events'
        with closing(sqlite3.connect(self.queue)) as db:
            db.executescript("""create table pending_collections(batch); create table entry_retries(batch);
                                create table outputs(batch); insert into batches values(2,'queued',null);""")
            for content in (None, b'partial', b'{"lane":"formula_only","job_id":"formula-display-2"}\n'):
                if content is not None:
                    log.write_bytes(content)
                app_queue.admit(db,self.output,traces=EntryTraces(log))
                self.assertEqual(db.execute('select state from batches where id=2').fetchone(),('queued',))

    def test_orphaned_client_request_cannot_create_a_new_batch_key(self):
        self.client.submit('oled-2-old','original',guarded=True)
        with patch.object(app_queue,'material') as build, self.assertRaises(ValueError):
            app_queue.prepare_job(self.client,None,self.config,self.output,self.output/'batches/000002',2)
        build.assert_not_called()
        self.assertEqual(self.client.counts(),{'queued':1})
