"""Register the local user worker for queued selections and quota wakeups."""
import os
from pathlib import Path
import plistlib
import subprocess

root = Path(__file__).resolve().parents[1]
label = 'local.paper.manual-cards'
agents = Path.home()/'Library/LaunchAgents'
agents.mkdir(exist_ok=True)
program = root/'infrastructure/environments/web/bin/python'
config = dict(Label=label, WorkingDirectory=str(root), StartInterval=20, ProcessType='Background',
              EnvironmentVariables={'PYTHONPATH':str(root/'infrastructure/bootstrap')},
              ProgramArguments=['/bin/sh','-c','test ! -f infrastructure/data/manual-cards/queue.sqlite3 || exec "$1" -B -m manual_cards run','manual-cards',str(program)],
              StandardErrorPath=str((root/'infrastructure/data').resolve()/'manual-cards-worker.log'))
domain = f'gui/{os.getuid()}'
intake = dict(config, Label=label+'.intake', StartInterval=60, RunAtLoad=True,
              ProgramArguments=[str(program),'-B','-m','manual_cards.intake'],
              StandardErrorPath=str((root/'infrastructure/data').resolve()/'manual-cards-intake.log'))
for service in (config,intake):
    dest = agents/(service['Label']+'.plist')
    data = plistlib.dumps(service)
    if not dest.exists() or dest.read_bytes()!=data:
        dest.write_bytes(data)
    if subprocess.run(['launchctl','print',f"{domain}/{service['Label']}"],capture_output=True).returncode:
        subprocess.run(['launchctl','bootstrap',domain,str(dest)],check=True)
