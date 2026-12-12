"""Snapshot contract exercised with catalog and App receipts in a private directory."""
from contextlib import closing
import fcntl
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from desktop_widget.snapshot import cli_rows, snapshot


class PanelSnapshotTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.data = self.root / 'data'
        self.data.mkdir()
        self.catalog = self.data / 'catalog.sqlite3'
        self.app = dict(formulaAppOnline=True, formulaAppTurns=4, formulaAppWindows={'registered': 2, 'tabs': []})
        self.observer = self.enterContext(patch('desktop_widget.snapshot.app_status', return_value=self.app))
        self.fetch = self.enterContext(patch('fetch.api.fetch_service__panel_status', create=True,
                                            return_value={'state': 'running'}))

    def test_host_badge_counts_only_confirmed_local_requests(self):
        config = self.root / 'config'
        config.mkdir()
        folder = self.root / 'live'
        folder.mkdir()
        (config / 'task_panel_projects.json').write_text(json.dumps({'hostQueue': '../live'}))

        def observe():
            return next(r for r in snapshot(self.root, panel=True)['rows'] if r['group'] == 'Host')

        missing = observe()
        self.assertIsNone(missing['hostParallel'])
        self.assertEqual(missing['title'], '本地模型 —')
        path = folder / 'queue.sqlite'
        self.assertFalse(path.exists())
        with closing(sqlite3.connect(path)) as db:
            db.executescript("""
                CREATE TABLE control(id,paused,next);
                INSERT INTO control VALUES(1,0,0);
                CREATE TABLE jobs(id,state);
                INSERT INTO jobs VALUES(1,'queued'),(2,'leased'),(3,'review'),(4,'imported');
                CREATE TABLE events(id,event);
            """)
            self.assertEqual(observe()['hostParallel'], 0)
            db.executescript("UPDATE jobs SET state='sending' WHERE id IN (1,2);")
            with (folder / 'worker.lock').open('w') as worker:
                fcntl.flock(worker, fcntl.LOCK_EX)
                current = observe()
                self.assertEqual(current['hostParallel'], 2)
                self.assertEqual(current['title'], '本地模型 2')
                self.assertIn('待审 1', current['detail'])
                self.assertIn('已入库 1', current['detail'])
                self.assertEqual(current['state'], '推理中')
            self.assertIsNone(observe()['hostParallel'])
            db.executescript("UPDATE jobs SET state='queued' WHERE id IN (1,2); INSERT INTO events VALUES(3,'codex_sent');")
            with (folder / 'review.lock').open('w') as reviewer:
                fcntl.flock(reviewer, fcntl.LOCK_EX)
                self.assertEqual(observe()['state'], '审核中')
                self.assertEqual(observe()['hostParallel'], 0)
            self.assertEqual(observe()['state'], '待核对')

    def test_default_and_panel_do_not_collect_retired_workflows(self):
        for name in ('web-card-service.json', 'literature-level1-service.json', 'seed-tracking-error.json'):
            (self.data / name).write_text('{"state":"running"}')
        folder = self.root / 'workbench/commands'
        folder.mkdir(parents=True)
        for name in ('旧调度.command', '启动文献工作台.command'):
            (folder / name).touch()
        for panel in (True, False):
            value = snapshot(self.root, panel=panel)
            self.assertEqual(value['app'], self.app)
            self.assertEqual([cmd['name'] for cmd in value['commands']], ['启动文献工作台'])
            self.assertEqual(set(value), {'app','rows','ended','warnings','commands','updated'})
            self.assertEqual({r['group'] for r in value['rows']}, {'paper · 拉取','paper · 公式整理'})
            self.assertFalse(self.catalog.exists())
        self.assertEqual(self.observer.call_count, 2)
        self.assertEqual(self.fetch.call_count, 2)

    def test_manual_marks_and_fetch_receipts_are_read_only(self):
        with closing(sqlite3.connect(self.catalog)) as db:
            db.executescript("""
                CREATE TABLE papers(id,title,decision,seed,acquisition,created);
                INSERT INTO papers VALUES ('p','Article','keep',1,'available','2026-01-01');
                CREATE TABLE manual_literature_items(path,state,error,paper_id,updated);
                INSERT INTO manual_literature_items VALUES ('source.pdf','seed_stored','','p',8);
                CREATE TABLE jobs(id,paper_id,kind,state,updated,attempts,error,payload);
                INSERT INTO jobs VALUES ('j','p','import','done',10,1,'','{"manual":true}');
                CREATE TABLE fetch_attempt_times(job_id,attempt,started_at,ended_at,result);
                INSERT INTO fetch_attempt_times VALUES ('j',1,NULL,'2026-01-02T00:00:00Z','done');
            """)
        initial = self.catalog.read_bytes()
        for expected, active in [('running',True),('paused_by_user',False),('stopped',False),('unknown',None)]:
            self.fetch.return_value = {'state':expected}
            value = snapshot(self.root)
            rows = {r['id']:r for r in value['rows']}
            self.assertEqual(rows['mark-p']['state'], '保留 · 种子')
            self.assertEqual(rows['import-j']['state'], '已导入')
            self.assertEqual(rows['manual-source.pdf']['state'], '已登记种子原文')
            service = next(r for r in rows.values() if r['group'] == 'paper · 拉取')
            self.assertIs(service['fetchRunning'], active)
            self.assertIn('已下载 1/1', service['detail'])
            self.assertEqual([r['state'] for r in value['ended']], ['已结束'])
        self.assertEqual(self.catalog.read_bytes(), initial)

    def test_formula_app_health_and_local_work_are_independent(self):
        output = self.root / 'formula/display-equations'
        output.mkdir(parents=True)
        path = self.data / 'formula-only-control.json'
        path.write_text('{}')
        status = dict(adopted=True, requested=True, folder=str(output.parent), pid=4, state='running',
                      last_observation={'time':3}, last_queue_observation=dict(pid=4, time=4, state='dispatching', batches=[7]))
        observer = self.enterContext(patch('oled_formulas.api.owner_status', return_value=status))
        def formula():
            return next(r for r in snapshot(self.root)['rows'] if r['label'] == 'P5')
        self.assertEqual(formula()['state'], '运行中')
        self.assertIn('数量待观测', formula()['detail'])
        with closing(sqlite3.connect(output / 'queue.sqlite3')) as db:
            db.executescript("CREATE TABLE batches(state); INSERT INTO batches VALUES ('app_queued'),('app_prepared'),('publishing'),('done'),('held');")
        self.assertEqual(formula()['queuedBatches'], 1)
        self.assertIn('排队 1 批 · 已备料 1 批（含处理中） · 归档中 1 批 · 已归档 1 批 · 待核对 1 批 · 处理批号 7', formula()['detail'])
        with closing(sqlite3.connect(output / 'queue.sqlite3')) as db:
            db.executescript('''ALTER TABLE batches ADD COLUMN id;
                UPDATE batches SET id=rowid;
                CREATE TABLE retry_queue(batch,blocked);
                INSERT INTO retry_queue VALUES(5,NULL),(4,NULL);''')
        self.assertEqual(formula()['queuedBatches'], 2)
        self.assertIn('含队尾重试 1 批', formula()['detail'])
        self.assertIn('暂不派发 0 批', formula()['detail'])
        self.app.update(formulaAppOnline=False, formulaAppTurns=None)
        self.assertIn('App 未就绪', formula()['detail'])
        status.update(state='offline', pid=None)
        self.assertEqual(formula()['state'], '所有者离线')
        self.assertTrue(formula()['formulaEnabled'])
        self.assertNotIn('批号 7', formula()['detail'])
        status.update(requested=False, state='paused')
        self.assertIs(formula()['formulaEnabled'], False)
        self.assertEqual(formula()['state'], '已暂停')
        status['adopted'] = False
        self.assertNotIn('formulaEnabled', formula())
        observer.assert_called_with({'catalog_path': str(self.catalog)})

    def test_unavailable_fetch_does_not_hide_app_or_enable_a_control(self):
        self.fetch.side_effect = OSError('读取失败')
        value = snapshot(self.root)
        self.assertEqual(value['app'], self.app)
        self.assertIsNone(next(r['fetchRunning'] for r in value['rows'] if 'fetchRunning' in r))
        self.assertIn('读取失败', value['warnings'][0])

    def test_desktop_job_counts_only_the_live_registered_turn(self):
        task = dict(id='01', title='研究', result='report.md', receipt='receipt.txt',
                    executionMode='desktop-thread', session='research', desktopTurn='stage')
        (self.root / 'task-status.json').write_text(json.dumps({'tasks': [task]}))
        locks = self.root / 'thread-writer-locks'
        locks.mkdir()

        def running():
            rows = []
            cli_rows(self.root, '科研', rows, [], [])
            return rows[-1]['cliRunning']

        with patch.dict(os.environ, CODEX_HOME=str(self.root)), closing(
                sqlite3.connect(self.root / 'thread_history_1.sqlite')) as db:
            db.execute('CREATE TABLE thread_turns(thread_id, turn_id, rollout_ordinal, status)')
            db.execute("INSERT INTO thread_turns VALUES ('research', 'stage', 1, 'inProgress')")
            db.commit()
            with (locks / 'research.lock').open('w') as writer:
                self.assertEqual(running(), 0)
                fcntl.flock(writer, fcntl.LOCK_EX)
                self.assertEqual(running(), 1)
                db.execute("UPDATE thread_turns SET status = 'completed'")
                db.execute("INSERT INTO thread_turns VALUES ('research', 'hourly', 2, 'inProgress')")
                db.commit()
                self.assertEqual(running(), 0)
