"""Global synchronization tests use disposable projects, never business APIs."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap
import unittest
from unittest.mock import patch

import test_links

HUB = Path(__file__).absolute().parents[1]
sys.path.insert(0, str(HUB))
import sync_tools as sync


class GlobalSync(unittest.TestCase):
    write = test_links.LinkChecks.write

    def setUp(self):
        test_links.LinkChecks.setUp(self)
        self.state = Path(self.temp.name) / 'state'
        override = patch.dict(os.environ, TOOLS_STATE_DIR=str(self.state))
        override.start()
        self.addCleanup(override.stop)
        (self.root / 'tool_registry').mkdir()
        (self.root / 'tool_registry/README.md').write_text('Rules')

    def run_sync(self, *args):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return sync.main(['--root', str(self.root), *args])

    def files(self):
        return {str(p): p.read_bytes() for p in Path(self.temp.name).rglob('*') if p.is_file() and p.name != '.tools-sync.guard'}

    def test_check_is_readonly_and_update_is_idempotent(self):
        before = self.files()
        self.assertEqual(self.run_sync('check'), 1)
        self.assertEqual(self.files(), before)
        self.assertFalse((self.root / '.tools-sync.guard').exists())
        self.assertEqual(self.run_sync('update'), 0)
        after = self.files()
        self.assertEqual(self.run_sync('update'), 0)
        self.assertEqual(self.files(), after)
        self.assertEqual(self.run_sync('check'), 0)

    def test_register_preserves_project_rules(self):
        project = Path(self.temp.name) / 'new project'
        project.mkdir()
        (project / 'AGENTS.md').write_text('# My rules\nPreserve this.\n')
        self.assertEqual(self.run_sync('install', '--project', str(project)), 0)
        rules = (project / 'AGENTS.md').read_bytes()
        self.assertIn(b'Preserve this.', rules)
        self.assertFalse((project / 'all').exists())
        manifest = sync.read_json(project / 'tool-dependencies.json')
        self.assertEqual(manifest['tools'], [])
        self.assertEqual(manifest['exports'], [])
        self.assertEqual(self.run_sync('install', '--project', str(project)), 0)
        self.assertEqual((project / 'AGENTS.md').read_bytes(), rules)
        self.assertEqual(len(sync.read_json(self.root / 'projects.json')['projects']), 3)
        self.assertEqual(self.run_sync('update'), 0)
        self.assertEqual(self.run_sync('check'), 0)

    def test_drift_requires_explicit_source_and_consumer_review(self):
        self.assertEqual(self.run_sync('update'), 0)
        self.code.write_text('def fetch(query, /, *, limit=5):\n    return []\n')
        (self.source / 'extra.py').write_text('def extra():\n    pass\n')
        self.assertEqual(self.run_sync('update'), 1)
        tool = sync.read_json(self.root / 'registry.json')['tools'][0]
        self.assertEqual(tool['source_files_sha256'], self.hashes)
        self.assertEqual(tool['sync_state'], 'needs_review')
        snapshot = (self.root / 'INTERFACE.generated.md').read_text()
        self.assertIn('fetch(query, /, *, limit=…)', snapshot)
        self.assertIn('added: `extra.py`', snapshot)
        self.assertEqual(self.run_sync('accept', '--tool', 'demo', '--note', 'Reviewed signature and guide; no business execution'), 1)
        tool = sync.read_json(self.root / 'registry.json')['tools'][0]
        self.assertIsNone(tool['verified_at'])
        self.assertFalse(tool['verification']['live_generation_tested'])
        self.assertEqual(self.run_sync('acknowledge', '--project', 'user', '--tool', 'demo', '--note', 'Adapter checked statically'), 0)
        consumer = sync.read_json(self.user / 'tool-dependencies.json')['tools'][0]
        self.assertEqual(consumer['status'], 'source_inspected')
        self.assertIsNone(consumer['verified_at'])
        self.assertEqual(self.run_sync('check'), 0)

    def test_accept_rejects_source_changed_after_report(self):
        self.run_sync('update')
        self.code.write_text('VALUE = 3\n')
        before = self.files()
        self.assertEqual(self.run_sync('accept', '--tool', 'demo', '--note', 'old review'), 2)
        self.assertEqual(self.files(), before)

    def test_update_leaves_agent_declarations_intact(self):
        rules = self.user / 'AGENTS.md'
        rules.write_text(rules.read_text() + 'Local project rule\n')
        before = rules.read_bytes()
        self.assertEqual(self.run_sync('update'), 0)
        self.assertEqual(rules.read_bytes(), before)
        self.assertFalse((self.user / 'all').exists())

    def test_missing_backlink_is_rebuilt_from_project_manifest(self):
        self.registry['tools'][0]['consumers'] = []
        self.write(self.root / 'registry.json', self.registry)
        self.assertEqual(self.run_sync('update'), 0)
        self.assertEqual(sync.read_json(self.root / 'registry.json')['tools'][0]['consumers'][0]['project_name'], 'user')

    def test_invalid_source_aborts_before_writing(self):
        self.code.write_text('def broken(:')
        before = self.files()
        self.assertEqual(self.run_sync('update'), 2)
        self.assertEqual(self.files(), before)

    def test_removed_source_is_detected(self):
        self.code.unlink()
        self.assertEqual(sync.snapshot(self.registry['tools'][0])['changes'], [{'path': 'core.py', 'kind': 'removed'}])

    def test_lock_prevents_concurrent_update(self):
        with sync.locked(self.root):
            self.assertEqual(self.run_sync('update'), 2)
        self.assertFalse((self.root / '.tools-sync.lock').exists())

    def test_kill_during_update_releases_lock_and_retry_converges(self):
        plan, _ = sync.update_plan(self.root.resolve())
        expected = {path: data for path, (_, data) in plan.items.items()}
        target = list(expected)[2]
        child = textwrap.dedent("""
            import sys, time
            from pathlib import Path
            sys.path.insert(0, sys.argv[1])
            import sync_tools as sync
            original = sync.atomic
            def pause_after_write(path, data):
                original(path, data)
                if path == Path(sys.argv[3]):
                    print('third file written', flush=True)
                    time.sleep(30)
            sync.atomic = pause_after_write
            sys.exit(sync.main(['--root', sys.argv[2], 'update']))
        """)
        with subprocess.Popen([sys.executable, '-c', child, str(HUB), str(self.root), str(target)],
                              stdout=subprocess.PIPE, text=True) as process:
            try:
                self.assertEqual(process.stdout.readline().strip(), 'third file written')
                self.assertEqual(self.run_sync('update'), 2)
                self.assertEqual(self.run_sync('check'), 1)
            finally:
                process.kill()
                process.wait()
        self.assertEqual(self.run_sync('update'), 0)
        for path, data in expected.items():
            self.assertEqual(path.read_bytes(), data)
        self.assertEqual(self.run_sync('check'), 0)

    def test_review_replay_preserves_history_and_later_business_verification(self):
        self.code.write_text('VALUE = 42\n')
        accept = ('accept', '--tool', 'demo', '--note', 'review')
        ack = ('acknowledge', '--project', 'user', '--tool', 'demo', '--note', 'adapter')
        self.assertEqual(self.run_sync('update'), 1)
        self.assertEqual(self.run_sync(*accept), 1)
        self.assertEqual(self.run_sync(*ack), 0)
        before = self.files()
        self.assertEqual(self.run_sync(*accept), 0)
        self.assertEqual(self.run_sync(*ack), 0)
        self.assertEqual(self.files(), before)
        path = self.user / 'tool-dependencies.json'
        manifest = sync.read_json(path)
        entry = manifest['tools'][0]
        entry.update(status='verified', verified_at='2026-11-27',
                     verified_source_files_sha256=entry['observed_source_files_sha256'])
        self.write(path, manifest)
        registry = sync.read_json(self.root / 'registry.json')
        registry['tools'][0]['verified_at'] = '2026-11-27'
        self.write(self.root / 'registry.json', registry)
        self.assertEqual(self.run_sync('update'), 0)
        before = self.files()
        self.assertEqual(self.run_sync(*accept), 0)
        self.assertEqual(self.run_sync(*ack), 0)
        self.assertEqual(self.files(), before)

    def test_interrupted_review_restores_missing_changelog_receipt(self):
        self.code.write_text('VALUE = 9\n')
        self.assertEqual(self.run_sync('update'), 1)
        child = textwrap.dedent("""
            import os, sys
            sys.path.insert(0, sys.argv[1])
            import sync_tools as sync
            original = sync.atomic
            def exit_before_changelog(path, data):
                if path.name == 'CHANGELOG.md':
                    os._exit(77)
                original(path, data)
            sync.atomic = exit_before_changelog
            sys.exit(sync.main(sys.argv[2:]))
        """)
        for args, pending in [(('accept', '--tool', 'demo'), 1),
                              (('acknowledge', '--project', 'user', '--tool', 'demo'), 0)]:
            note = args[0] + ' review'
            result = subprocess.run([sys.executable, '-c', child, str(HUB), '--root', str(self.root),
                                     *args, '--note', note], timeout=15)
            self.assertEqual(result.returncode, 77)
            self.assertEqual(self.run_sync('update'), pending)
            self.assertEqual((self.root / 'CHANGELOG.md').read_text().count(note), 1)
            before = self.files()
            self.assertEqual(self.run_sync(*args, '--note', note), pending)
            self.assertEqual(self.files(), before)

    def test_invalid_project_links_rejected_before_commit(self):
        path = self.user / 'tool-dependencies.json'
        manifest = sync.read_json(path)
        manifest['registry_path'] = 'wrong.json'
        self.write(path, manifest)
        before = self.files()
        self.assertEqual(self.run_sync('check'), 1)
        self.assertEqual(self.run_sync('update'), 2)
        self.assertEqual(self.files(), before)

    def test_install_validates_existing_manifest_before_registration(self):
        project = self.root.parent / 'new'
        project.mkdir()
        manifest = sync.read_json(self.user / 'tool-dependencies.json')
        manifest.update(project_name='new', project_root='.', registry_path='wrong.json')
        self.write(project / 'tool-dependencies.json', manifest)
        before = self.files()
        self.assertEqual(self.run_sync('install', '--project', str(project)), 2)
        self.assertEqual(self.files(), before)
        manifest['registry_path'] = '../tools/registry.json'
        self.write(project / 'tool-dependencies.json', manifest)
        self.assertEqual(self.run_sync('install', '--project', str(project)), 0)
        self.assertFalse(sync.check_links.check(self.root)[0])

    def test_failed_write_rolls_back_already_written_files(self):
        first, second = self.root / 'first.md', self.root / 'second.md'
        first.write_text('original')
        plan = sync.Plan()
        plan.put(first, 'changed')
        plan.put(second, 'new')
        original_atomic = sync.atomic
        def failing_atomic(path, data):
            if path == second:
                raise OSError('simulated failure')
            return original_atomic(path, data)
        with patch.object(sync, 'atomic', side_effect=failing_atomic):
            with self.assertRaises(OSError):
                plan.commit(self.root)
        self.assertEqual(first.read_text(), 'original')
        self.assertFalse(second.exists())
        self.assertTrue(list((self.state / 'backups').glob('*/manifest.json')))

    def test_concurrent_edit_is_not_overwritten(self):
        path = self.root / 'guide.md'
        plan = sync.Plan()
        plan.put(path, 'new guide')
        path.write_text('Concurrent user edit')
        with self.assertRaises(ValueError):
            plan.commit(self.root)
        self.assertEqual(path.read_text(), 'Concurrent user edit')


if __name__ == '__main__':
    unittest.main()
