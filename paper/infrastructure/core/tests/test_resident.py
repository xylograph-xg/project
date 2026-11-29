import contextlib
import io
import json
import os
from pathlib import Path
import plistlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from core import resident


class FetchResident(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home/'project/paper'
        self.root.mkdir(parents=True)
        self.label = 'local.paper.fetch'
        self.path = self.home/'Library/LaunchAgents'/(self.label+'.plist')
        self.path.parent.mkdir(parents=True)
        self.config = {'_config_path': str(self.root/'config.json'),
                       'catalog_path': str(self.home/'state/catalog.sqlite3')}
        self.secret = 'synthetic-private-value'
        self.original = {'Label': self.label, 'WorkingDirectory': str(self.root),
                         'ProgramArguments': ['previous-fetch'],
                         'EnvironmentVariables': {'PROVIDER_KEY': self.secret, 'PATH': '/custom/bin',
                                                  'PYTHONPATH': str(self.root)+':/custom/lib'}}
        self.path.write_bytes(plistlib.dumps(self.original, fmt=plistlib.FMT_BINARY))
        self.active = self.original
        self.actions = []
        self.fail_loads = 0
        self.loaded_path = self.path
        self.enterContext(patch.object(resident, 'ROOT', self.root))
        self.enterContext(patch.object(Path, 'home', return_value=self.home))
        self.enterContext(patch.object(resident.subprocess, 'run', side_effect=self.launchctl))

    def launchctl(self, argv, *, stdout, stderr):
        self.assertEqual(argv[0], '/bin/launchctl')
        self.assertEqual(stderr, subprocess.DEVNULL)
        command = argv[1]
        self.actions.append(command)
        if command == 'print':
            self.assertEqual(stdout, subprocess.PIPE)
            if self.active is None:
                return subprocess.CompletedProcess(argv, 113, b'')
            output = '\tpath = '+str(self.loaded_path)+'\n\tenvironment = {\n\t\tKEY => '+self.secret+'\n\t}'
            return subprocess.CompletedProcess(argv, 0, output.encode())
        self.assertEqual(stdout, subprocess.DEVNULL)
        if command == 'bootout':
            self.assertEqual(argv[2:], [f'gui/{os.getuid()}/'+self.label])
            self.active = None
        elif command == 'bootstrap':
            self.assertEqual(argv[2:], [f'gui/{os.getuid()}', str(self.path)])
            self.assertIsNone(self.active)
            if self.fail_loads:
                self.fail_loads -= 1
                return subprocess.CompletedProcess(argv, 5)
            self.active = plistlib.loads(self.path.read_bytes())
        else:
            self.fail('unexpected launchctl action')
        return subprocess.CompletedProcess(argv, 0)

    def test_loaded_definition_is_replaced_with_merged_environment(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            result = resident.install(self.config)
            self.assertEqual(self.actions, ['print','bootout','print','bootstrap','print'])
            env = self.active['EnvironmentVariables']
            self.assertEqual(env['PYTHONPATH'].split(':'), [str(self.root/'infrastructure/bootstrap'),str(self.root),'/custom/lib'])
            self.assertEqual(env['PATH'], '/custom/bin')
            self.assertTrue(env['PROVIDER_KEY'] == self.secret)
            self.assertEqual(self.active['ProgramArguments'], resident.definitions(self.config)[self.label])
            resident.install(self.config)
            self.assertEqual(self.active['EnvironmentVariables']['PYTHONPATH'], env['PYTHONPATH'])
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        receipt = (self.home/'state/resident-services.json').read_text()
        self.assertNotIn(self.secret, receipt+output.getvalue()+json.dumps(result))

    def test_first_install_bootstraps_directly_with_workspace_import_paths(self):
        self.active = None
        self.path.unlink()
        resident.install(self.config)
        self.assertEqual(self.actions, ['print','bootstrap','print'])
        self.assertEqual(self.active['EnvironmentVariables']['PYTHONPATH'].split(':'),
                         [str(self.root/'infrastructure/bootstrap'), str(self.root)])

    def test_failed_reload_restores_original_plist_bytes_and_loaded_definition(self):
        raw = self.path.read_bytes()
        self.fail_loads = 1
        with self.assertRaises(RuntimeError) as error:
            resident.install(self.config)
        self.assertTrue(self.path.read_bytes() == raw)
        self.assertTrue(self.active == self.original)
        self.assertNotIn(self.secret, str(error.exception)+(self.home/'state/resident-services.json').read_text())

    def test_preexisting_unloaded_definition_stays_unloaded_if_bootstrap_fails(self):
        raw = self.path.read_bytes()
        self.active = None
        self.fail_loads = 1
        with self.assertRaises(RuntimeError):
            resident.install(self.config)
        self.assertTrue(self.path.read_bytes() == raw)
        self.assertIsNone(self.active)
        self.assertEqual(self.actions, ['print','bootstrap','print'])

    def test_foreign_loaded_or_on_disk_identity_is_never_replaced(self):
        raw = self.path.read_bytes()
        self.loaded_path = self.home/'other.plist'
        with self.assertRaisesRegex(RuntimeError, '路径不匹配'):
            resident.install(self.config)
        self.assertEqual(self.actions, ['print'])
        self.assertTrue(self.path.read_bytes() == raw)
        self.original['Label'] = 'another.agent'
        self.path.write_bytes(plistlib.dumps(self.original))
        with self.assertRaisesRegex(ValueError, '标签或工作目录'):
            resident.install(self.config)
        self.assertEqual(self.actions, ['print'])
