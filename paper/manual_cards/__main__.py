import argparse
import sys
import os
import subprocess
from . import api, supplements

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('plan','enqueue','run','recheck'))
    parser.add_argument('id', nargs='?')
    args = parser.parse_args()
    if args.action=='run':
        api.run()
    elif args.action=='recheck':
        with api.database(api.ROOT) as db:
            db.execute('DELETE FROM quota WHERE reset IS NULL')
    else:
        key,parts,step = supplements.prepare_job(args.id)
        if args.action=='enqueue':
            supplements.enqueue_plan(key,parts)
            print('已加入手选制卡队列')
        else:
            print(f'{len(parts)} 份 PDF，尚需 {max(0,len(parts)+int(len(parts)>=4)-step)} 轮制卡；Pro 额度不足时使用 Sol Extra High。')

    if args.action in ('enqueue','recheck'):
        subprocess.run(['launchctl','kickstart',f'gui/{os.getuid()}/local.paper.manual-cards'],check=True)

if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,RuntimeError) as exc:
        sys.exit(str(exc))
