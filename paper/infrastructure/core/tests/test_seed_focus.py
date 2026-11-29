import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from core import seed_focus as focus


class SeedFocus(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.path=self.root/'catalog.sqlite3';self.config={'catalog_path':str(self.path)}
        with sqlite3.connect(self.path) as db:
            db.executescript('CREATE TABLE manual_seed_roots(paper_id TEXT);CREATE TABLE papers(id TEXT,title TEXT,card_path TEXT);CREATE TABLE web_card_jobs(paper_id TEXT,state TEXT,error TEXT,updated TEXT);CREATE TABLE card_review_jobs(id TEXT,paper_id TEXT,state TEXT,error TEXT,result TEXT,updated TEXT);')
            db.execute("INSERT INTO manual_seed_roots VALUES('seed')");db.execute("INSERT INTO papers VALUES('seed','Seed',NULL)")
            db.execute("INSERT INTO web_card_jobs VALUES('seed','needs_inspection','original receipt missing','1970-01-01T00:01:40+00:00')")
        folder=self.root/'web_cards/seed/chatgpt';folder.mkdir(parents=True)
        (folder/'attempt.json').write_text('{"state":"submitted","send_click_started":true}')
        self.pause=self.root/'web-card-control.json';self.pause.write_text('{"paused_by_user":true}')

    def test_exclusive_filter_and_switch_never_changes_pause_or_receipts(self):
        old=self.pause.read_bytes();receipt=(self.root/'web_cards/seed/chatgpt/attempt.json').read_bytes()
        self.assertTrue(focus.allowed(self.config,'other'));focus.set_enabled(self.config,True)
        self.assertFalse(focus.allowed(self.config,'other'));self.assertTrue(focus.allowed(self.config,'seed'))
        focus.set_enabled(self.config,False);self.assertTrue(focus.allowed(self.config,'other'))
        self.assertEqual(self.pause.read_bytes(),old);self.assertEqual((self.root/'web_cards/seed/chatgpt/attempt.json').read_bytes(),receipt)


    def test_corrupt_focus_control_fails_closed_and_fetch_pause_is_separate(self):
        (self.root/'seed-focus-control.json').write_text('not json')
        self.assertTrue(focus.active(self.config));self.assertFalse(focus.allowed(self.config,'ordinary'))
        from core.control import pause_decision
        self.assertFalse(pause_decision(self.config,'fetch').allowed)
        self.assertEqual(self.pause.read_text(),'{"paused_by_user":true}')
