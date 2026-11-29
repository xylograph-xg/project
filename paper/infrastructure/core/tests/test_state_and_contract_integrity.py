# Regression invariants retained from test_audit_1246.py; historical audit reports remain unchanged.
"""Independent local integration boundaries for the 12:46 audit."""
import io,json,os,sqlite3,subprocess,sys,tempfile,time,unittest
from core.api import paths__WorkspacePath as Path
from unittest.mock import patch
from core.catalog import Catalog
from core.runtime import alive
from core.services import atomic_json
from fetch import fetch_policy

class AuditBoundaries(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.catalog = Catalog(self.root/'catalog.sqlite3')
        self.config = {'catalog_path': str(self.catalog.path)}

    def target(self):
        record={'title':'OLED synthetic retry evidence','doi':'10.1000/retry','pdf_urls':['https://example.test/a.pdf']}
        self.catalog.retain_discovery([record],{});pid=self.catalog.upsert(record)
        with self.catalog.connect() as db:key=db.execute('SELECT key FROM discovery_pending').fetchone()[0]
        return pid,key

    def test_parent_lease_loss_bounds_native_sqlite_busy_wait(self):
        database=self.root/'blocked-native.db'
        lock=sqlite3.connect(database);lock.execute('CREATE TABLE ready(value INTEGER)');lock.commit();lock.execute('BEGIN EXCLUSIVE')
        read_fd,write_fd=os.pipe();process=None
        try:
            code="from core.runtime import watch_supervisor; import sqlite3,sys; watch_supervisor(int(sys.argv[1])); print('ready',flush=True); sqlite3.connect(sys.argv[2],timeout=30).execute('INSERT INTO ready VALUES(1)')"
            process=subprocess.Popen([sys.executable,'-c',code,str(read_fd),str(database)],cwd=Path.cwd(),pass_fds=(read_fd,),start_new_session=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            os.close(read_fd);read_fd=None
            self.assertEqual(process.stdout.readline().strip(),b'ready')
            time.sleep(.2);started=time.monotonic();os.close(write_fd);write_fd=None
            process.wait(timeout=8)
            self.assertLess(time.monotonic()-started,7)
            self.assertNotEqual(process.returncode,0)
        finally:
            if read_fd is not None:os.close(read_fd)
            if write_fd is not None:os.close(write_fd)
            if process:
                if process.poll() is None:process.kill();process.wait()
                process.stdout.close();process.stderr.close()
            lock.rollback();lock.close()


    def test_target_retry_count_survives_new_job_ids_and_legacy_writes(self):
        pid,key=self.target();paper=self.catalog.get(pid)
        for i in range(6):
            self.assertTrue(fetch_policy.begin(self.catalog,paper,self.config,key))
            self.catalog.event(pid,'acquisition_pending',{'attempts':[{'kind':'timeout','error':'timeout'}]})
            fetch_policy.finish(self.catalog,pid,False,'fallback',self.config)
            with self.catalog.connect() as db:
                db.execute("UPDATE discovery_pending SET state='pending',retry_at=0 WHERE key=?",(key,))
                self.assertGreater(db.execute('SELECT retry_at FROM discovery_pending WHERE key=?',(key,)).fetchone()[0],time.time())
                if i<5:db.execute('UPDATE fetch_targets SET retry_at=0 WHERE paper_id=?',(pid,))
        self.assertFalse(fetch_policy.begin(self.catalog,paper,self.config,key))
        job=self.catalog.enqueue('acquire',pid)
        with self.catalog.connect() as db:
            self.assertEqual(db.execute('SELECT attempts FROM fetch_targets WHERE paper_id=?',(pid,)).fetchone()[0],6)
            self.assertEqual(db.execute('SELECT state FROM jobs WHERE id=?',(job,)).fetchone()[0],'cancelled')
            self.assertEqual(db.execute('SELECT state FROM discovery_pending WHERE key=?',(key,)).fetchone()[0],'blocked_fetch')
        self.assertTrue(fetch_policy.begin(self.catalog,paper,self.config,key,manual=True))

    def test_new_url_recovers_target_and_failed_url_is_not_selected(self):
        pid,key=self.target();paper=self.catalog.get(pid)
        fetch_policy.begin(self.catalog,paper,self.config,key)
        a='https://example.test/a.pdf';b='https://example.test/b.pdf'
        fetch_policy.record_url(self.catalog,pid,a,ValueError('identity mismatch'))
        self.assertEqual(fetch_policy.select_urls(self.catalog,pid,[a,b],2),[b])
        with self.catalog.connect() as db:db.execute("UPDATE fetch_targets SET state='terminal' WHERE paper_id=?",(pid,))
        self.catalog.retain_discovery([{**paper['metadata'],'pdf_urls':[a,b]}],{})
        self.catalog.upsert({**paper['metadata'],'pdf_urls':[a,b]})
        self.assertTrue(fetch_policy.begin(self.catalog,self.catalog.get(pid),self.config,key))
        with self.catalog.connect() as db:self.assertEqual(db.execute('SELECT attempts FROM fetch_targets WHERE paper_id=?',(pid,)).fetchone()[0],1)

    def test_legacy_done_without_pdf_cannot_be_reported_as_success(self):
        pid,key=self.target();fetch_policy.install(self.catalog)
        job=self.catalog.enqueue('acquire',pid);self.catalog.finish(job,'done')
        with self.catalog.connect() as db:self.assertEqual(db.execute('SELECT state FROM jobs WHERE id=?',(job,)).fetchone()[0],'deferred')


    def test_abstract_and_identity_merge_preserves_better_evidence(self):
        pid=self.catalog.upsert({'title':'OLED identity evidence','abstract':'Detailed full abstract with conditions'})
        self.catalog.upsert({'title':'OLED identity evidence','abstract':'Short'})
        self.assertEqual(self.catalog.get(pid)['metadata']['abstract'],'Detailed full abstract with conditions')
        self.catalog.retain_discovery([{'title':'OLED no DOI identity','openalex_id':'W1'}],{})
        self.catalog.retain_discovery([{'title':'OLED no DOI identity','semantic_scholar_id':'S1'}],{})
        with self.catalog.connect() as db:self.assertEqual(db.execute("SELECT count(*) FROM discovery_pending WHERE state='quarantined'").fetchone()[0],0)
        self.catalog.retain_discovery([{'title':'OLED no DOI identity','openalex_id':'W2'}],{})
        with self.catalog.connect() as db:self.assertEqual(db.execute("SELECT count(*) FROM discovery_pending WHERE state='quarantined'").fetchone()[0],1)


    def test_atomic_write_failure_preserves_existing_json(self):
        path=self.root/'durable.json';atomic_json(path,{'version':1})
        with patch('read.app.atomic_io.os.replace',side_effect=OSError('synthetic disk fault')):
            with self.assertRaises(OSError):atomic_json(path,{'version':2})
        self.assertEqual(json.loads(path.read_text()),{'version':1});self.assertEqual(list(self.root.glob('.durable.json.*')),[])

    def test_alive_permission_denied_means_exists_but_invalid_pid_is_false(self):
        with patch('core.runtime.os.kill',side_effect=PermissionError):self.assertTrue(alive(123))
        for pid in (0,-1,None,'bad'):self.assertFalse(alive(pid))


    def test_child_process_group_timeout_terminates_grandchild(self):
        from core.process_runner import run
        file=self.root/'grandchild.pid'
        script="import subprocess,sys,time; p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)']);open(sys.argv[1],'w').write(str(p.pid));time.sleep(30)"
        with self.assertRaises(subprocess.TimeoutExpired):run([sys.executable,'-c',script,str(file)],timeout=.6,capture_output=True)
        pid=int(file.read_text());time.sleep(.1)
        self.assertFalse(alive(pid))


    def test_channel_callback_failure_does_not_poison_other_channel(self):
        from fetch.discovery_bridge import discover
        def pages(config,on_page):
            on_page({'channel':'arxiv','pool':[],'warnings':['synthetic arxiv failure'],'positions':{},'raw':[]})
            on_page({'channel':'chemrxiv','pool':[{'title':'OLED synthetic channel','doi':'10.26434/chemrxiv-fixture-v1','channels':['chemrxiv']}],'warnings':[],'positions':{},'raw':[]})
        with patch('fetch.preprints.discover',side_effect=pages):result=discover({'state_dir':str(self.root),'topics':[],'seeds':[],'discovery_channels':['arxiv','chemrxiv']})
        self.assertEqual(result['channels']['arxiv']['state'],'failed');self.assertEqual(result['channels']['chemrxiv']['state'],'ok')
        self.assertEqual(result['warnings'].count('synthetic arxiv failure'),1)
