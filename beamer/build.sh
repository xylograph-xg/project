#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$root"
data="$HOME/process/beamer"
# 项目私有 TinyTeX 与外部 TeX Live 均可编译。
for bin in "$data"/toolchain/TinyTeX/bin/* /Library/TeX/texbin; do
    if [ -x "$bin/xelatex" ] && [ -x "$bin/latexmk" ]; then
        PATH="$bin:$PATH"
        export PATH
        break
    fi
done
if ! command -v latexmk >/dev/null || ! command -v xelatex >/dev/null; then
    echo '请安装带 XeLaTeX、latexmk、ctex 和 beamer 的 TeX Live。' >&2
    exit 1
fi
# macOS Office 随附的微软雅黑可供本次 XeLaTeX 编译直接读取。
for app in Word PowerPoint Excel; do
    fonts="/Applications/Microsoft $app.app/Contents/Resources/DFonts"
    if [ -r "$fonts/msyh.ttc" ] && [ -r "$fonts/msyhbd.ttc" ]; then
        export TTFONTS="$fonts:${TTFONTS:-}:"
        break
    fi
done
output=${YANYUAN_BUILD_DIR:-"$HOME/process/${root##*/}/build"}
mkdir -p "$output"
# 即使源文件未变，也要让封面的日期取本次编译日期。
exec latexmk -g -xelatex -interaction=nonstopmode -halt-on-error -file-line-error "-outdir=$output" main.tex presentation.tex
