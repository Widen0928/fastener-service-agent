#!/bin/zsh
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then python3 -m venv .venv; fi
.venv/bin/python -m pip install -q -r requirements.txt || exit 1
open http://127.0.0.1:8000
exec .venv/bin/python -m uvicorn server:app --host 127.0.0.1 --port 8000
