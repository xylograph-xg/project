"""Build the local App release into a new, empty staging directory, without pip/network."""
import argparse
from email.parser import BytesParser
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile


TOOL = Path(__file__).resolve().parent
ROOT = TOOL.parents[1]
PACKAGES = ('tools/oled-formulas/oled_formulas', 'tools/codex_web_client/codex_web_client',
            'paper/infrastructure/core', 'tools/read/read', 'paper/fetch', 'paper/fetch/crawler',
            'paper/infrastructure/maintenance', 'tools/literature_explorer/literature_explorer')


def verify(wheels):
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name
    from packaging.version import Version

    packages = {}
    for wheel in wheels.glob('*.whl'):
        with zipfile.ZipFile(wheel) as archive:
            if archive.testzip():
                raise ValueError(f'wheel CRC failure: {wheel.name}')
            metadata, = (n for n in archive.namelist() if n.endswith('.dist-info/METADATA'))
            meta = BytesParser().parsebytes(archive.read(metadata))
        name = canonicalize_name(meta['Name'])
        if name in packages:
            raise ValueError(f'duplicate distribution: {name}')
        packages[name] = Version(meta['Version']), meta.get_all('Requires-Dist', [])
    seen = set()
    todo = ['paper-oled-formulas']
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        for spec in packages[name][1]:
            req = Requirement(spec)
            dep = canonicalize_name(req.name)
            if dep.startswith('paper-') or dep == 'codex-web-client':
                if dep not in packages or packages[dep][0] not in req.specifier:
                    raise ValueError(f'missing local requirement: {spec}')
                todo.append(dep)
    if set(packages) != seen:
        raise ValueError(f'unused distributions: {set(packages)-seen}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', type=Path)
    args = parser.parse_args()
    stage = args.stage.resolve()
    stage.mkdir(parents=True, exist_ok=False)
    wheels = stage/'wheels'
    wheels.mkdir()
    with tempfile.TemporaryDirectory(dir=stage) as temp:
        scratch = Path(temp)
        env = dict(os.environ, HOME=temp, TMPDIR=temp, PYTHONDONTWRITEBYTECODE='1',
                   SOURCE_DATE_EPOCH='1704067200', PYTHONHASHSEED='0', PIP_NO_INDEX='1')
        for index, relative in enumerate(PACKAGES):
            source = ROOT/relative
            copy = scratch/str(index)
            shutil.copytree(source, copy, symlinks=True,
                            ignore=shutil.ignore_patterns('__pycache__', 'build', 'dist', '*.egg-info',
                                                        'environments', 'data', 'runtime', '.git'))
            # setuptools builds in a disposable source copy.
            subprocess.run([sys.executable, '-BS', '-c',
                            'from setuptools.build_meta import build_wheel; '
                            'import sys; build_wheel(sys.argv[1])', str(wheels)],
                           cwd=copy, env=env, check=True)
    verify(wheels)
    sums = [f'{hashlib.sha256(p.read_bytes()).hexdigest()}  wheels/{p.name}'
            for p in sorted(wheels.glob('*.whl'))]
    (stage/'SHA256SUMS').write_text('\n'.join(sums)+'\n')


if __name__ == '__main__':
    main()
