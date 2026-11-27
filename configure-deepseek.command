#!/bin/zsh
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then echo '请先安装项目依赖'; exit 1; fi
.venv/bin/python configure_deepseek.py
printf '\n按回车关闭窗口…'
read
