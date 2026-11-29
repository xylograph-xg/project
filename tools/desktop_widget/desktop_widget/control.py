"""Explicit P1 control via the host fetch service."""
import argparse
import json

from core.api import catalog__load_config, control__mutate_record, paths__WorkspacePath as Path


def control_fetch(config, paused):
    if type(paused) is not bool:
        raise ValueError('paused 须为布尔值')
    try:
        from fetch.api import fetch_service__control
    except ImportError:
        pass
    else:
        return fetch_service__control(config, paused=paused)
    # Existing fetch owners expose pause persistence and process control separately.
    from fetch.api import fetch_service__request_stop, fetch_service__start

    path = Path(config['catalog_path']).parent / 'fetch-control.json'
    control__mutate_record(path, {'paused_by_user': paused, 'reason': '用户从任务面板' + ('暂停' if paused else '启动') + '拉取'},
                           event='user_pause' if paused else 'user_resume')
    if paused:
        return fetch_service__request_stop(config)
    return fetch_service__start(config, config.get('_config_path'))


def main(argv=None):
    parser = argparse.ArgumentParser(description="控制 P1 拉取")
    parser.add_argument('action', choices=('start', 'pause'))
    args = parser.parse_args(argv)
    result = control_fetch(catalog__load_config(), paused=args.action == 'pause')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
