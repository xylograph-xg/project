#!/bin/zsh
export PYTHONDONTWRITEBYTECODE=1
cd "${0:A:h}" || exit 1
exec "$HOME/venv/fig/bin/python" -m streamlit run viewer.py --server.address 127.0.0.1 --browser.gatherUsageStats false "$@"
