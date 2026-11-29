"""Register the local user worker for queued selections and quota wakeups."""
import os
from pathlib import Path
import plistlib
import subprocess

root = Path(__file__).resolve().parents[1]
label = 'local.paper.manual-cards'
agents = Path.home()/'Library/LaunchAgents'
agents.mkdir(exist_ok=True)
dest = agents/(label+'.plist')
program = root/'infrastructure/environments/web/bin/python'
config = dict(Label=label, WorkingDirectory=str(root), StartInterval=20, ProcessType='Background',
              EnvironmentVariables={'PYTHONPATH':str(root/'infrastructure/bootstrap')},
              ProgramArguments=['/bin/sh','-c','test ! -f infrastructure/data/manual-cards/queue.sqlite3 || exec "$1" -B -m manual_cards run','manual-cards',str(program)],
              StandardErrorPath=str((root/'infrastructure/data').resolve()/'manual-cards-worker.log'))
data = plistlib.dumps(config)
if not dest.exists() or dest.read_bytes()!=data:
    dest.write_bytes(data)
domain = f'gui/{os.getuid()}'
if subprocess.run(['launchctl','print',f'{domain}/{label}'],capture_output=True).returncode:
    subprocess.run(['launchctl','bootstrap',domain,str(dest)],check=True)
