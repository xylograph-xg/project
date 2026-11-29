#!/bin/sh
# Run from the isolated checkout on the deployment Mac.
set -eu
tool=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
root=$(dirname "$(dirname "$tool")")
venv=${PAPER_TEST_VENV:-"$HOME/project/paper/infrastructure/environments/web"}
py="$venv/bin/python"
site=$("$py" -BS -c 'import sys; print("lib/python%d.%d/site-packages" % sys.version_info[:2])')
scratch=$(mktemp -d "$tool/.offline.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
mkdir "$scratch/home" "$scratch/tmp"
cat > "$scratch/profile.sb" <<'PROFILE'
(version 1)
(allow default)
(deny network*)
(deny file-write*)
(allow file-write* (subpath (param "SCRATCH")) (literal "/dev/null"))
(deny process-exec (literal "/bin/launchctl") (literal "/bin/launchd") (regex #"/(bun|codex|open|osascript)$"))
(allow process-exec (subpath (param "SCRATCH")))
PROFILE
export HOME="$scratch/home" TMPDIR="$scratch/tmp"
export PAPER_WORKSPACE_ROOT="$root/paper" PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
export PYTHONPATH="$tool:$root/tools/codex_web_client:$root/tools/read:$root/paper/infrastructure:$root/paper:$venv/$site"
cd "$tool"
exec_test() {
    /usr/bin/sandbox-exec -D "SCRATCH=$scratch" -f "$scratch/profile.sb" "$py" -BS "$@"
}
exec_test -c 'import pathlib,sys,oled_formulas,core,codex_web_client,read
root=pathlib.Path.cwd().parents[1]
for m in (oled_formulas,core,codex_web_client,read):
    assert pathlib.Path(m.__file__).resolve().is_relative_to(root),m.__file__'
exec_test -m unittest discover -s oled_formulas/tests "$@"
exec_test -m unittest discover -s "$root/tools/codex_web_client/codex_web_client/tests" "$@"
exec_test "$root/paper/infrastructure/maintenance/test_runner.py" --project oled_formulas --pattern test_owner.py
