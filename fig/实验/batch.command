#!/bin/zsh
export PYTHONDONTWRITEBYTECODE=1
exec "$HOME/venv/fig/bin/python" "${0:A:h}/batch.py" "$@"
