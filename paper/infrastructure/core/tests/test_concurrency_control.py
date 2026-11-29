import json,tempfile,unittest
from core.api import paths__WorkspacePath as Path
from core.concurrency_control import set_limit

class ConcurrencyControl(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.config={'catalog_path':str(Path(self.tmp.name)/'catalog.sqlite3'),'fetch_pipeline':{'download_workers':8,'fallback_workers':4},'web_cards':{'target_pool_pages':10,'max_parallel_jobs':10,'max_total_pages':20}}
 def test_new_fetch_options_apply_full_download_capacity(self):
  from core.catalog import validate_fetch_capacity
  for total in (32,54,72,85,100,120,150):
   self.assertEqual(set_limit(self.config,'fetch',total)['fetch'],total)
   policy=self.config['fetch_pipeline']
   self.assertEqual(policy['download_workers']+policy['fallback_workers'],total)
   validate_fetch_capacity(policy)
   self.assertLessEqual(policy['seed_workers'],10)
   self.assertLessEqual(policy['topic_workers'],4)

 def test_legacy_page_settings_do_not_gate_fetch_or_change_on_edit(self):
  from core.concurrency_control import apply
  path=Path(self.config['catalog_path']).parent/'concurrency-control.json'
  legacy={'cards':0,'review_min_pages':99,'correction':None}
  raw=json.dumps(legacy).encode()
  path.write_bytes(raw)
  self.assertEqual(apply(self.config)['fetch'],12)
  self.assertEqual(path.read_bytes(),raw)
  self.assertEqual(set_limit(self.config,'fetch',8)['fetch'],8)
  current=json.loads(path.read_bytes())
  self.assertEqual({key:current[key] for key in legacy},legacy)

class LiveFetchAdjustment(unittest.TestCase):
 def test_increase_starts_more_and_reduction_drains_existing(self):
  import threading,time
  from unittest.mock import patch
  from fetch.tests.test_fetch_pipeline import FetchFixtures
  from fetch.fetching import fetch_loop
  fixture=FetchFixtures();fixture.setUp();self.addCleanup(fixture.tearDown)
  for i in range(5):fixture.catalog.enqueue('acquire',fixture.catalog.upsert(fixture.record(i)))
  set_limit(fixture.config,'fetch',1)
  lock=threading.Lock();started=[];gates=[];stop=threading.Event();errors=[]
  def acquire(catalog,config,job):
   gate=threading.Event()
   with lock:started.append(job['id']);gates.append(gate)
   if not gate.wait(12):raise AssertionError('test gate timed out')
   return {'available':False}
  def run():
   try:fetch_loop(fixture.catalog,fixture.config,True,stop.is_set)
   except BaseException as exc:errors.append(exc)
  def wait_for(count):
   deadline=time.monotonic()+5
   while len(started)<count and time.monotonic()<deadline:time.sleep(.05)
   self.assertEqual(len(started),count)
  with patch('fetch.fetching.run_acquisition',side_effect=acquire):
   thread=threading.Thread(target=run);thread.start()
   try:
    wait_for(1);set_limit(fixture.config,'fetch',4);wait_for(3)
    set_limit(fixture.config,'fetch',1);time.sleep(1.3)
    self.assertEqual(len(started),3);self.assertTrue(all(not g.is_set() for g in gates))
    gates[0].set();gates[1].set();time.sleep(1.3)
    self.assertEqual(len(started),3);self.assertFalse(gates[2].is_set())
   finally:
    stop.set()
    for gate in gates:gate.set()
    thread.join(8)
   self.assertFalse(thread.is_alive());self.assertEqual(errors,[])
