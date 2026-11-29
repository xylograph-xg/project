"""Control the dedicated OLED App owner and its paused handoff."""
import argparse
import json
from pathlib import Path
import sys
import sqlite3
import subprocess
import signal
from threading import Event

from core.api import paths__workspace_root as workspace_root
from . import owner


def load_config(path):
    source = Path(path or workspace_root()/'infrastructure/config/first_round.json')
    catalog = json.loads(source.read_text())['catalog_path']
    if not isinstance(catalog, str) or not catalog.strip():
        raise ValueError('catalog_path 缺失')
    return {'catalog_path': str((source.parent/Path(catalog).expanduser()).resolve())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('status', 'pause', 'check-legacy-drained', 'adopt',
                                          'start', 'serve', 'check-app-drained', 'release'))
    parser.add_argument('--config', type=Path)
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        if args.action == 'serve':
            stopping = Event()
            for signum in (signal.SIGTERM, signal.SIGINT):
                signal.signal(signum, lambda *_: stopping.set())
            return owner.serve(config, stopping)
        if args.action == 'check-legacy-drained':
            owner.check_legacy_drained(config)
        elif args.action == 'check-app-drained':
            owner.check_app_drained(config)
        elif args.action != 'status':
            owner.change(config, args.action)
        print(json.dumps(owner.status(config), ensure_ascii=False))
    except (ValueError, RuntimeError, OSError, KeyError, sqlite3.Error, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))


if __name__ == '__main__':
    main()
