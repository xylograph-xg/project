#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
tools=${CHEM_TOOLS:-$HOME/venv/ChemRuntime}
prefix=${CHEM_ENV:-$tools/runtime}
data=${CHEM_DATA:-$HOME/process/ChemRuntime}
[ "$(uname -sm)" = 'Darwin arm64' ] || { echo '当前锁文件要求原生 macOS arm64' >&2; exit 2; }
mkdir -p "$tools/tools" "$data"
mm="$tools/tools/micromamba"
if [ ! -x "$mm" ]; then
    archive=$(mktemp)
    trap 'rm -f "$archive"' EXIT
    curl -fLsS --retry 2 https://micro.mamba.pm/api/micromamba/osx-arm64/2.10.0 -o "$archive"
    tar -xjOf "$archive" bin/micromamba > "$mm.new"
    echo "c547639f5caf742236641c362746abb4a3505774753ecd08fe341643670c4c01  $mm.new" | shasum -a 256 -c -
    chmod 755 "$mm.new"
    mv "$mm.new" "$mm"
    rm -f "$archive"
fi
export MAMBA_ROOT_PREFIX="$tools/mamba"
if [ -d "$prefix/conda-meta" ]; then
    plan=$(mktemp)
    trap 'rm -f "$plan"' EXIT
    /usr/bin/python3 -I scripts/repair_plan.py "$prefix" locks/osx-arm64.txt > "$plan"
    if [ -s "$plan" ]; then
        "$mm" install --no-rc -y -p "$prefix" -f "$plan"
    fi
else
    "$mm" create --no-rc -y -p "$prefix" -f locks/osx-arm64.txt
fi
scripts/reference_data.sh
./chem init
