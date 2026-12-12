#!/bin/sh
set -eu
prefix="$HOME/venv/MDWorkbench"
if ! command -v gmx >/dev/null || ! command -v packmol >/dev/null || ! command -v obabel >/dev/null; then
    HOMEBREW_NO_AUTO_UPDATE=1 brew install gromacs packmol open-babel
fi
if [ ! -x "$prefix/bin/python" ]; then
    py=$(command -v python3.13 || true)
    if [ -z "$py" ]; then
        for candidate in "$HOME"/venv/python/cpython-3.13*-macos-aarch64-none/bin/python3; do
            if [ -x "$candidate" ]; then py="$candidate"; break; fi
        done
    fi
    if [ -z "$py" ]; then
        brew install python@3.13
        py="$(brew --prefix python@3.13)/bin/python3.13"
    fi
    "$py" -m venv "$prefix"
fi
"$prefix/bin/python" -m pip install -r requirements.lock
"$prefix/bin/python" -m pip check
