#!/bin/zsh
cd "$(dirname "$0")"
env_dir="$HOME/venv/oled_doi_downloader"

if [ ! -x "$env_dir/bin/python" ]; then
  echo "[首次运行] 正在创建虚拟环境..."
  python3 -m venv "$env_dir" || exit 1
  echo "[首次运行] 正在安装依赖..."
  "$env_dir/bin/python" -m pip install --upgrade pip
  "$env_dir/bin/python" -m pip install -r requirements.txt
fi

echo -n "请输入 DOI（例如 10.1038/s41586-020-2649-2）："
read DOI
"$env_dir/bin/python" download_by_doi.py "$DOI"
result=$?
echo
read "?按回车退出..."
exit "$result"
