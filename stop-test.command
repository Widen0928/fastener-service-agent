#!/bin/zsh
cd "$(dirname "$0")"
exec .venv/bin/python stop_pilot.py
