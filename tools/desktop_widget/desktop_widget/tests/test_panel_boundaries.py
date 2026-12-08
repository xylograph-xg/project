"""User actions and health observations have separate entry points."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import unittest
from unittest.mock import patch

from desktop_widget import control
from desktop_widget.snapshot import app_status


class PanelBoundaries(unittest.TestCase):
    def test_control_sends_only_explicit_p1_action(self):
        with patch.object(control, 'catalog__load_config', return_value={'catalog_path':'fixture'}) as config, \
             patch('fetch.api.fetch_service__control', create=True, return_value={'state':'accepted'}) as fetch, \
             redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            for action, paused in [('start',False),('pause',True)]:
                control.main([action])
                fetch.assert_called_with({'catalog_path':'fixture'}, paused=paused)
            with self.assertRaises(SystemExit):
                control.main(['cards'])
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(config.call_count, 2)

    def test_active_workflows_reconciles_sending_rows_with_browser(self):
        from contextlib import closing
        from pathlib import Path
        import sqlite3
        from tempfile import TemporaryDirectory
        from desktop_widget.snapshot import active_workflows

        with TemporaryDirectory() as temp:
            data = Path(temp)
            cards = data / 'manual-cards'
            cards.mkdir()
            (data / 'formula-only-control.json').write_text(json.dumps({'folder':temp}))
            with closing(sqlite3.connect(cards / 'queue.sqlite3')) as db, db:
                db.execute('CREATE TABLE jobs(state)')
                db.executemany('INSERT INTO jobs VALUES (?)', [('sending',), ('done',)])
            with closing(sqlite3.connect(data / 'jobs.sqlite3')) as db, db:
                db.execute('CREATE TABLE jobs(id,state)')
                db.executemany('INSERT INTO jobs VALUES (?,?)', [
                    ('oled-1-a','sending'), ('oled-2-b','sending'), ('oled-3-c','queued'), ('other','sending')])
            with patch('oled_formulas.api.desktop_queue_directory', return_value=data):
                self.assertEqual(active_workflows(data, 3), (1, 2))
                self.assertEqual(active_workflows(data, 1), (None, None))
                self.assertEqual(active_workflows(data, 0), (0, 0))
                self.assertEqual(active_workflows(data, None), (None, None))
                (cards / 'queue.sqlite3').unlink()
                self.assertEqual(active_workflows(data, 2), (None, None))

    def test_health_requires_real_count(self):
        with patch('http.client.HTTPConnection') as factory, \
             patch('desktop_widget.app_windows.app_windows', return_value={'registered':2,'tabs':[]}):
            conn = factory.return_value
            response = conn.getresponse.return_value
            response.status = 200
            for count, expected in [(0,0),(3,3),(None,None),(False,None),(-1,None)]:
                response.read.return_value = json.dumps(dict(status='ok', mode='full', accepting_turns=True,
                                                               active_browser_turns=count)).encode()
                result = app_status()
                self.assertTrue(result['formulaAppOnline'])
                self.assertEqual(result['formulaAppTurns'], expected)
            conn.request.assert_called_with('GET', '/healthz')
            conn.request.side_effect = ConnectionRefusedError()
            result = app_status()
            self.assertFalse(result['formulaAppOnline'])
            self.assertIsNone(result['formulaAppTurns'])
            self.assertEqual(result['formulaAppWindows']['registered'], 2)

    def test_existing_fetch_control_persists_intent_before_dispatch(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import ModuleType
        from unittest.mock import Mock
        from core.api import services__atomic_json  # load the host's control writer before substituting fetch

        with TemporaryDirectory() as folder:
            config = {'catalog_path': str(Path(folder) / 'catalog.sqlite3'), '_config_path': 'config.json'}
            service = ModuleType('fetch.api')
            start = service.fetch_service__start = Mock(return_value={'state':'running'})
            stop = service.fetch_service__request_stop = Mock(return_value={'state':'stop_requested'})
            with patch.dict('sys.modules', {'fetch.api': service}):
                path = Path(folder) / 'fetch-control.json'
                for paused, result in [(True,'stop_requested'),(False,'running')]:
                    self.assertEqual(control.control_fetch(config, paused)['state'], result)
                    self.assertIs(json.loads(path.read_text())['paused_by_user'], paused)
                start.assert_called_once_with(config, 'config.json')
                stop.assert_called_once_with(config)
                with self.assertRaises(ValueError):
                    control.control_fetch(config, 1)
                self.assertFalse(Path(config['catalog_path']).exists())

    def test_keeper_heartbeat_uses_no_writable_catalog(self):
        import os
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import ModuleType
        from unittest.mock import Mock
        from desktop_widget.snapshot import fetch_status

        service = ModuleType('fetch.api')
        service.fetch_service__paused = Mock(return_value=False)
        with TemporaryDirectory() as folder, patch.dict('sys.modules', {'fetch.api':service}), \
             patch('desktop_widget.snapshot.time.time', return_value=100):
            catalog = Path(folder) / 'catalog.sqlite3'
            config = {'catalog_path': str(catalog)}
            path = catalog.parent / 'fetch-service.json'
            self.assertEqual(fetch_status(config)['state'], 'stopped')
            for stamp, state in [(85, 'running'), (50, 'stopped'), (110, 'stopped')]:
                contents = json.dumps(dict(state='running', pid=os.getpid(), updated=stamp))
                path.write_text(contents)
                self.assertEqual(fetch_status(config)['state'], state)
                self.assertEqual(path.read_text(), contents)
            service.fetch_service__paused.return_value = True
            self.assertEqual(fetch_status(config)['state'], 'paused_by_user')
            self.assertFalse(catalog.exists())
