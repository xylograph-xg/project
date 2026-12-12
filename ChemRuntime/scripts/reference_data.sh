#!/bin/sh
set -eu
data=${CHEM_DATA:-$HOME/process/ChemRuntime}
name=regressiontests-2026.3.tar.gz
expected=ec28a220729e8ad5e2a668919d201b3f283d37ecd3d6e7aa0f7c8a2fa278fa6a
cd "$data"
if ! echo "$expected  $name" | shasum -a 256 -c - >/dev/null 2>&1; then
    download=$(mktemp "./$name.XXXXXX")
    trap 'rm -f "$download"' EXIT
    curl -fLsS --retry 2 "https://ftp.gromacs.org/regressiontests/$name" -o "$download"
    echo "$expected  $download" | shasum -a 256 -c -
    mv "$download" "$name"
fi
