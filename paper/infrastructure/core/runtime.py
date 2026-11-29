"""Supervise the fetch worker with a pipe lease and bounded restart delay."""
from __future__ import annotations
import argparse
import json
import os
import signal
import subprocess
import sys
import time
import uuid
import threading
from .paths import WorkspacePath as Path
from .catalog import Catalog,ROOT,load_config
from .services import atomic_json


def alive(pid):
    if type(pid) is not int or pid<=0:return False
    try:
        os.kill(pid,0)
        if sys.platform=='darwin':
            import ctypes
            library=ctypes.CDLL('/usr/lib/libproc.dylib')
            data=ctypes.create_string_buffer(512)
            count=library.proc_pidinfo(int(pid),3,0,data,len(data))
            if count>=8:return int.from_bytes(data.raw[4:8],sys.byteorder)!=5
            return False
        if sys.platform.startswith('linux'):
            stat=Path('/proc')/str(pid)/'stat'
            return stat.read_text().rsplit(')',1)[1].strip().split()[0]!='Z'
        state=subprocess.run(['ps','-p',str(pid),'-o','stat='],text=True,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL).stdout.strip()
        return bool(state) and not state.startswith('Z')
    except PermissionError:return True  # EPERM confirms existence, not signalability.
    except (OSError,ValueError,TypeError,OverflowError):return False


def watch_supervisor(fd):
    """EOF is a kernel-backed lease loss, including a supervisor killed by SIGKILL."""
    os.set_inheritable(fd,False)
    cancelled=threading.Event()
    reason=['收到停止信号']
    def terminated(*_):
        signal.signal(signal.SIGTERM,signal.SIG_IGN)
        raise SystemExit(reason[0]+'，worker 停止')
    signal.signal(signal.SIGTERM,terminated)
    def watch():
        try:
            while os.read(fd,1):pass
            reason[0]='监督进程租约 EOF'
        except OSError as exc:
            reason[0]='监督进程租约读取失败：'+str(exc)
        if cancelled.is_set():return
        # Workers have their own process group, including active bridge children.
        if os.getpgrp()==os.getpid():os.killpg(os.getpid(),signal.SIGTERM)
        else:os.kill(os.getpid(),signal.SIGTERM)
        # Python signal handlers can wait behind a native SQLite busy wait.
        # Lease loss must stay bounded even when graceful cleanup is blocked.
        time.sleep(3)
        if os.getpgrp()==os.getpid():os.killpg(os.getpid(),signal.SIGKILL)
        else:os._exit(75)
    threading.Thread(target=watch,daemon=True,name='supervisor-lease').start()
    return cancelled


def stop_requested(folder,identity):
    try:
        request=json.loads((folder/'worker-stop.json').read_text())
        return request.get('pid')==identity['pid'] and request.get('token')==identity['token']
    except (OSError,ValueError):
        return False


def publish(folder,status):
    atomic_json(folder/'runtime.json',status,durable=False)


def runtime_status(folder):
    """The UI must not trust an old 'running' snapshot after a crash."""
    try:status=json.loads((Path(folder)/'runtime.json').read_text())
    except (OSError,ValueError):return {'state':'stopped','lanes':{}}
    if status.get('state')=='running' and (time.time()-status.get('updated',0)>15 or not status.get('pid') or not alive(status['pid'])):
        return {**status,'state':'stale','lanes':{},'error':'监督进程已停止或心跳过期，请重启工作台'}
    return status


def supervise(config_path=None,parent=None,fetch_only=True):
    config=load_config(config_path);catalog=Catalog(config['catalog_path'])
    from fetch.api import fetch_service__paused as fetch_paused
    if fetch_paused(config):return
    folder=Path(config['catalog_path']).parent
    (folder/'logs').mkdir(parents=True,exist_ok=True)
    import fcntl
    lock=(folder/'runtime.lock').open('a')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        raise RuntimeError('已有后台监督进程或单 worker；请复用当前后台') from None
    child = lease = None
    next_start = started = failures = 0
    stopping = False
    token = uuid.uuid4().hex

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        while not stopping and (not parent or alive(parent)):
            if child and child.poll() is not None:
                os.close(lease)
                lease = None
                failures = 1 if time.time() - started >= 60 else failures + 1
                next_start = time.time() + min(300, 5 * 2**min(6, failures))
                catalog.event(None, 'worker_exit', {'lane': 'fetch', 'returncode': child.returncode})
                child = None
            if not child and time.time() >= next_start and not fetch_paused(config):
                args = [sys.executable, '-m', 'core.cli']
                if config_path:
                    args.extend(['--config', str(config_path)])
                read_fd, lease = os.pipe()
                args.extend(['worker', '--loop', '--lane', 'fetch', '--supervisor-fd', str(read_fd)])
                try:
                    with (folder/'logs/worker-fetch.log').open('a') as log:
                        child = subprocess.Popen(args, cwd=ROOT, stdout=log, stderr=log,
                                                 start_new_session=True, pass_fds=(read_fd,))
                    started = time.time()
                finally:
                    os.close(read_fd)
            lanes = {}
            if child:
                try:
                    heartbeat = json.loads((folder/'worker-fetch.json').read_text())
                except (OSError, ValueError):
                    heartbeat = {}
                if heartbeat.get('pid') != child.pid:
                    heartbeat = {}
                lanes['fetch'] = {'pid': child.pid, 'alive': child.poll() is None, 'job': heartbeat.get('kind'),
                                  'job_id': heartbeat.get('job_id'), 'state': heartbeat.get('state')}
            publish(folder, {'pid': os.getpid(), 'token': token, 'updated': time.time(),
                             'revision': config.get('runtime_revision', 'durable-v2'), 'mode': 'fetch_only',
                             'state': 'running', 'lanes': lanes})
            time.sleep(2)
    finally:
        if lease is not None:
            os.close(lease)
        if child and child.poll() is None:
            try:
                os.killpg(child.pid, signal.SIGTERM)
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait(timeout=5)
            except ProcessLookupError:
                child.wait(timeout=5)
        publish(folder, {'pid': os.getpid(), 'updated': time.time(), 'state': 'stopped', 'lanes': {}})
        lock.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--config');parser.add_argument('--parent',type=int)
    parser.add_argument('--fetch-only',action='store_true')
    args=parser.parse_args()
    supervise(args.config,args.parent)
