"""Durable concurrency setting for the fetch owner."""
import argparse
import json
import time

from .catalog import load_config, validate_fetch_capacity
from .control import mutate_record, read_record
from .paths import WorkspacePath as Path

MAX_FETCH = 150


def _settings(config, record):
    policy = config.get('fetch_pipeline', {})
    total = record.get('fetch', policy.get('download_workers', 4) + policy.get('fallback_workers', 2))
    if type(total) is not int or not 1 <= total <= MAX_FETCH:
        raise ValueError('拉取并行数量超出允许范围')
    return {'fetch': total, 'updated': record.get('updated', 0)}


def settings(config):
    path = Path(config['catalog_path']).parent / 'concurrency-control.json'
    return _settings(config, read_record(path))


def apply(config):
    path = Path(config['catalog_path']).parent / 'concurrency-control.json'
    record = read_record(path)
    values = _settings(config, record)
    if 'fetch' in record:
        total = values['fetch']
        fast = (total * 2 + 2) // 3
        policy = config.setdefault('fetch_pipeline', {})
        policy.update(download_workers=fast, fallback_workers=total-fast,
                      seed_workers=min(10, max(1, total//2)), topic_workers=min(4, max(1, total//6)))
        validate_fetch_capacity(policy)
    return values


def set_limits(config, changes):
    if not isinstance(changes, dict) or set(changes) != {'fetch'}:
        raise ValueError('未知拉取并行设置')
    _settings(config, changes)
    path = Path(config['catalog_path']).parent / 'concurrency-control.json'
    mutate_record(path, {**changes, 'updated': time.time()}, event='user_concurrency_change')
    return apply(config)


def set_limit(config, target, value):
    return set_limits(config, {target: value})


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--target', choices=['fetch'], required=True)
    parser.add_argument('--value', type=int, required=True)
    parser.add_argument('--config')
    args = parser.parse_args()
    print(json.dumps(set_limit(load_config(args.config), args.target, args.value)))
