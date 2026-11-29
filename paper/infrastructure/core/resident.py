"""Install the user-session fetch service."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import plistlib
import subprocess
import tempfile
import time
from xml.parsers.expat import ExpatError

from .catalog import ROOT, load_config, now
from .services import atomic_json


def definitions(config):
    return {
        'local.paper.fetch': [str(Path.home()/'venv/bin/python'), '-u', '-m',
                              'fetch.fetch_service', '--config', config['_config_path']],
    }


def _spec(label, args, logs, previous):
    if previous is not None:
        workdir = previous.get('WorkingDirectory') if isinstance(previous, dict) else None
        if (not isinstance(workdir, str) or not Path(workdir).is_absolute()
                or Path(workdir).resolve() != ROOT.resolve() or previous.get('Label') != label):
            raise ValueError('已有常驻定义的标签或工作目录不匹配')
    environment = (previous or {}).get('EnvironmentVariables', {})
    if not isinstance(environment, dict) or any(
        not isinstance(k, str) or not isinstance(v, str) for k, v in environment.items()
    ):
        raise ValueError('已有常驻定义的环境字段格式无效')
    environment = dict(environment)
    environment.setdefault('PATH', '/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin')
    paths = [str(ROOT/'infrastructure/bootstrap'), str(ROOT)]
    paths.extend(item for item in environment.get('PYTHONPATH', '').split(os.pathsep) if item)
    environment['PYTHONPATH'] = os.pathsep.join(dict.fromkeys(paths))
    return {'Label': label, 'ProgramArguments': args, 'WorkingDirectory': str(ROOT), 'RunAtLoad': True,
            'KeepAlive': {'SuccessfulExit': False}, 'ThrottleInterval': 30,
            'StandardOutPath': str(logs/(label+'.log')), 'StandardErrorPath': str(logs/(label+'.log')),
            'EnvironmentVariables': environment}


def _loaded(target, path):
    # launchctl print includes the full authentication environment. Never log its output.
    result = subprocess.run(['/bin/launchctl', 'print', target], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if result.returncode == 113:  # launchctl's "Could not find service"
        return False
    if result.returncode:
        raise RuntimeError(f'launchctl print 未确认服务状态（{result.returncode}）')
    expected = b'\tpath = ' + os.fsencode(path)
    if expected not in result.stdout.splitlines():
        raise RuntimeError('已加载服务的 plist 路径不匹配')
    return True


def _launch(*args):
    result = subprocess.run(['/bin/launchctl', *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if result.returncode:
        raise RuntimeError(f'launchctl {args[0]} 失败（{result.returncode}）')


def _replace(path, data):
    # mkstemp creates a private file even when updating an older world-readable plist.
    fd, temp = tempfile.mkstemp(prefix='.'+path.name+'.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def _install_agent(domain, path, args, logs):
    label = path.stem
    target = domain+'/'+label
    previous = path.read_bytes() if path.exists() else None
    old_spec = None
    if previous is not None:
        try:
            old_spec = plistlib.loads(previous)
        except (plistlib.InvalidFileException, ValueError, TypeError, OverflowError, ExpatError):
            raise ValueError('已有常驻定义无法解析') from None
    spec = _spec(label, args, logs, old_spec)
    data = plistlib.dumps(spec)
    loaded = _loaded(target, path)
    if loaded and previous is None:
        raise RuntimeError('已加载服务缺少对应 plist')
    _replace(path, data)
    try:
        if loaded:
            _launch('bootout', target)
            deadline = time.monotonic() + 10
            while _loaded(target, path):
                if time.monotonic() >= deadline:
                    raise RuntimeError('原常驻定义卸载尚未确认')
                time.sleep(.1)
    except (RuntimeError, OSError):
        _replace(path, previous)
        if not _loaded(target, path):
            _launch('bootstrap', domain, str(path))
        raise

    try:
        _launch('bootstrap', domain, str(path))
    except (RuntimeError, OSError):
        # A failed command can have taken effect. Inspect before recovering or reissuing it.
        if _loaded(target, path):
            raise
    else:
        if _loaded(target, path):
            return

    if previous is None:
        path.unlink()
    else:
        _replace(path, previous)
        if loaded:
            _launch('bootstrap', domain, str(path))
            if not _loaded(target, path):
                raise RuntimeError('新定义加载失败，原定义恢复尚未确认')
    raise RuntimeError('新常驻定义未加载，已恢复安装前的 plist 状态')


def install(config):
    """Merge the existing plist environment and reload the owned fetch definition."""
    folder = Path(config['catalog_path']).parent
    logs = folder/'logs'
    logs.mkdir(parents=True, exist_ok=True)
    launch_dir = Path.home()/'Library/LaunchAgents'
    launch_dir.mkdir(parents=True, exist_ok=True)
    results = {}
    domain = f'gui/{os.getuid()}'
    for label, args in definitions(config).items():
        path = launch_dir/(label+'.plist')
        with (launch_dir/('.'+label+'.install.lock')).open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                _install_agent(domain, path, args, logs)
            except (RuntimeError, ValueError, OSError, plistlib.InvalidFileException):
                results[label] = {'plist': str(path), 'returncode': 1, 'error': '安装或加载确认失败'}
                atomic_json(folder/'resident-services.json', {'installed_at': now(), 'services': results, 'scope': 'fetch'})
                raise
            results[label] = {'plist': str(path), 'returncode': 0, 'error': ''}
            atomic_json(folder/'resident-services.json', {'installed_at': now(), 'services': results, 'scope': 'fetch'})
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=('install', 'status'))
    parser.add_argument('--config')
    args = parser.parse_args()
    config = load_config(args.config)
    if args.command == 'install':
        print(json.dumps(install(config), ensure_ascii=False, indent=2))
    else:
        from fetch.api import fetch_service__status as fetch_status
        print(json.dumps({'fetch': fetch_status(config)}, ensure_ascii=False, indent=2))
