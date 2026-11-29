"""Offline rebuild in a fresh run directory; compare bytes with the archived run."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE = (ROOT / "../../process/fomula").resolve()
ARCHIVE = BASE / "research/donor-window"
SNAP = "ed62bb936935acc7fb78c70685964a8e488773faac9e55fa8c34cf41d93504aa"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="新的空目录，默认在课题目录内建立")
    args = parser.parse_args()
    if args.out:
        target = args.out.resolve()
        if target.exists() and any(target.iterdir()):
            parser.error("输出目录已有内容")
        target.mkdir(parents=True, exist_ok=True)
    else:
        target = Path(tempfile.mkdtemp(prefix="replay-", dir=ARCHIVE))
    src = target/"sources"
    src.mkdir(exist_ok=True)
    pdf_python = os.environ.get("DONOR_PDF_PYTHON", Path.home()/"venv/bin/python")
    num_python = os.environ.get("DONOR_NUM_PYTHON", Path.home()/"venv/oled-round01/bin/python")
    env = dict(os.environ, DONOR_WINDOW_OUT=str(target), MPLBACKEND="Agg")
    route = subprocess.check_output([sys.executable, ROOT/"study.py", "route", "donor-area-transfer",
                                    "--snapshot", BASE/"snapshots"/(SNAP+".json.gz")])
    assert route==(ARCHIVE/"sources/route.json").read_bytes(), "路线与冻结版本不同"
    (src/"route.json").write_bytes(route)
    for interpreter, name in [(pdf_python,"extract"),(num_python,"analyze"),(num_python,"design"),(num_python,"channels")]:
        subprocess.run([interpreter, HERE/(name+".py")], check=True, env=env)
    files={str(p.relative_to(target)):digest(p) for p in sorted(target.rglob("*")) if p.is_file()}
    changed=[name for name,sha in files.items() if not (ARCHIVE/name).is_file() or digest(ARCHIVE/name)!=sha]
    receipt=dict(archive=os.path.relpath(ARCHIVE,target), entry=os.path.relpath(__file__,target),
                 files=files, mismatches=changed)
    (target/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
    print(f"{target}/receipt.json • {len(files)} files • {len(changed)} differences")
    if changed: sys.exit("重放差异 " + ", ".join(changed))


if __name__=="__main__":
    main()
