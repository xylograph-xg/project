"""Install the read-only macOS literature reader and its Chrome login tab."""
import getpass
import os
from pathlib import Path
import plistlib
import shlex
import subprocess
import sys

from .library import library_root
from .api import ROOT

PORT = 8770
LABEL = 'local.paper.library-reader'
GUI = f'gui/{os.getuid()}'
AGENTS = Path.home()/'Library/LaunchAgents'
STATE = ROOT.parent/'library-reader'


def config():
    library = library_root()
    from reading.api import library_index__rebuild
    index = library_index__rebuild(library,jobs=ROOT)
    access = 'Require ip 127.0.0.1 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16'
    mods = ('mpm_event', 'unixd', 'authz_core', 'authz_host', 'dir', 'mime', 'headers')
    lines = [f'LoadModule {m}_module /usr/libexec/apache2/mod_{m}.so' for m in mods]
    lines += [f'ServerRoot "{STATE}"', f'DefaultRuntimeDir "{STATE}"', f'PidFile "{STATE}/server.pid"',
              f'ErrorLog "{STATE}/apache.log"', 'ServerName localhost', f'Listen 0.0.0.0:{PORT}',
              'ServerTokens Prod', 'ServerSignature Off', 'StartServers 1', 'ServerLimit 2', 'ThreadsPerChild 16',
              'MaxRequestWorkers 32', 'MinSpareThreads 1', 'MaxSpareThreads 32', 'TypesConfig /dev/null',
              'AddType text/html .html', 'AddType application/pdf .pdf', 'AddType application/zip .zip', 'AddDefaultCharset UTF-8',
              'Header always set Cache-Control "no-cache, must-revalidate"', 'FileETag INode MTime Size',
              'Header always set X-Content-Type-Options nosniff', 'Header always set Referrer-Policy same-origin',
              'DirectoryIndex disabled', f'DocumentRoot "{library}"',
              '<Directory />', 'AllowOverride None', 'Options None', 'Require all denied', '</Directory>',
              f'<Directory "{library}">', 'AllowOverride None', 'Options None', 'Require all denied',
              '<FilesMatch "(?i)^(?!\\.).+\\.pdf$">', access,
              '</FilesMatch>', '</Directory>']
    # An explicit index URL mapping also works with directory browsing disabled.
    lines.extend(['LoadModule alias_module /usr/libexec/apache2/mod_alias.so',
                  f'AliasMatch "^/$" "{index}"', f'Alias "/文献库索引.html" "{index}"',
                  f'<Directory "{index.parent}">','<Files "index.html">',access,'</Files>','</Directory>',
                  f'AliasMatch "^/reading-data/([0-9a-f]{{64}})$" "{ROOT}/$1/data-package.zip"',
                  f'<Directory "{ROOT}">','<Files "data-package.zip">',access,'</Files>','</Directory>' ])
    path = STATE/'httpd.conf'
    path.write_text('\n'.join(lines)+'\n')
    subprocess.run(['/usr/sbin/httpd','-t','-f',str(path)],check=True)
    return path


def agent(label,args,keep=False,cwd=None):
    path = AGENTS/(label+'.plist')
    job = dict(Label=label,ProgramArguments=args,RunAtLoad=True,KeepAlive=keep,
               StandardErrorPath=str(STATE/(label+'.log')))
    if cwd: job['WorkingDirectory'] = str(cwd)
    data = plistlib.dumps(job)
    if service_loaded(GUI,label) and path.is_file() and path.read_bytes()==data:
        return
    if service_loaded(GUI,label):
        subprocess.run(['launchctl','bootout',f'{GUI}/{label}'],check=True)
    path.write_bytes(data)
    subprocess.run(['launchctl','bootstrap',GUI,str(path)],check=True)


def service_loaded(domain,label):
    return subprocess.run(['launchctl','print',f'{domain}/{label}'],capture_output=True).returncode==0


def install(system=False):
    STATE.mkdir(parents=True,exist_ok=True)
    AGENTS.mkdir(parents=True,exist_ok=True)
    args = ['/usr/sbin/httpd','-DFOREGROUND','-f',str(config())]
    if not service_loaded('system',LABEL):
        agent(LABEL,args,keep=True)
    # Chrome persists the native pin in the user's profile. Launch Services
    # restores it without requesting Apple Events or Accessibility at login.
    agent(LABEL+'.tab',['/usr/bin/open','-a','Google Chrome'])
    project = Path(__file__).resolve().parents[1]
    agent(LABEL+'.editor',[str(project/'infrastructure/environments/web/bin/python'),'-B','-m','manual_cards.editor'],
          keep=True,cwd=project)
    if not system or service_loaded('system',LABEL):
        return
    draft = STATE/(LABEL+'.plist')
    draft.write_bytes(plistlib.dumps(dict(Label=LABEL,UserName=getpass.getuser(),ProgramArguments=args,
                                           RunAtLoad=True,KeepAlive=True)))
    dest = Path('/Library/LaunchDaemons')/draft.name
    command = (shlex.join(['/usr/bin/install','-o','root','-g','wheel','-m','644',str(draft),str(dest)])
               +' && '+shlex.join(['/bin/launchctl','bootstrap','system',str(dest)]))
    subprocess.run(['/usr/bin/osascript','-e',
                    'on run argv\n do shell script (item 1 of argv) with administrator privileges with prompt '
                    '"让文献库在登录前自动启动"\nend run',command],check=True)
    if service_loaded('system',LABEL) and service_loaded(GUI,LABEL):
        subprocess.run(['launchctl','bootout',f'{GUI}/{LABEL}'],check=True)
        (AGENTS/(LABEL+'.plist')).unlink(missing_ok=True)


if __name__=='__main__':
    install('--system' in sys.argv[1:])
