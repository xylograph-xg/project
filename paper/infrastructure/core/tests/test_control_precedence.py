import json
from core.api import paths__WorkspacePath as Path
import tempfile
import time
import unittest
from unittest.mock import patch
from core.control import mutate_record, pause_decision


class ControlPrecedence(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.config={'catalog_path':str(self.root/'catalog.sqlite3')}


    def test_malformed_controls_never_resume(self):
        path=self.root/'fetch-control.json'
        for raw in ('[]','broken','{"paused_by_user":"false"}'):
            path.write_text(raw)
            self.assertFalse(pause_decision(self.config,'fetch').allowed)


    def test_controls_keep_other_fields_and_append_history(self):
        path=self.root/'fetch-control.json';path.write_text('{"paused_by_user":true,"marker":"keep"}')
        mutate_record(path,{'paused_by_user':False},event='user_resume')
        mutate_record(path,{'paused_by_user':True},event='user_pause')
        records=[json.loads(line) for line in (self.root/'control-events.jsonl').read_text().splitlines()]
        self.assertEqual([r['event'] for r in records],['user_resume','user_pause'])
        self.assertEqual(records[0]['before']['marker'],'keep')
        self.assertEqual(records[1]['after']['marker'],'keep')

    def test_interrupted_log_append_is_completed_once_without_reapplying_state(self):
        path = self.root/'fetch-control.json'
        log = self.root/'control-events.jsonl'
        def interrupt(journal, entry):
            line = json.dumps(entry['record'], ensure_ascii=False, sort_keys=True).encode()
            log.write_bytes(line[:19])
            raise OSError('interrupted append')
        with patch('core.control._finish_control_event', side_effect=interrupt):
            with self.assertRaises(OSError):
                mutate_record(path, {'paused_by_user':True}, event='user_pause')
        self.assertTrue(json.loads(path.read_bytes())['paused_by_user'])
        for _ in range(2):
            mutate_record(path, {'paused_by_user':True}, event='user_pause')
        self.assertEqual([json.loads(line)['event'] for line in log.read_bytes().splitlines()], ['user_pause'])
        self.assertFalse((self.root/'control-event-pending.json').exists())

    def test_interrupted_resume_intent_cannot_resume_the_queue(self):
        from core.services import atomic_json
        path = self.root/'fetch-control.json'
        mutate_record(path, {'paused_by_user':True}, event='user_pause')
        def interrupt(dest, data):
            if dest == path:
                raise OSError('stopped before publishing')
            atomic_json(dest, data)
        with patch('core.services.atomic_json', side_effect=interrupt):
            with self.assertRaises(OSError):
                mutate_record(path, {'paused_by_user':False}, event='user_resume')
        mutate_record(path, {'paused_by_user':True}, event='user_pause')
        self.assertTrue(json.loads(path.read_bytes())['paused_by_user'])
        log = self.root/'control-events.jsonl'
        self.assertEqual([json.loads(line)['event'] for line in log.read_bytes().splitlines()], ['user_pause'])
