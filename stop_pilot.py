"""Stop the owned pilot launcher, leaving the admin app and Ollama running."""
import json
import os
import signal
import subprocess
from pathlib import Path
state = Path(__file__).resolve().parent / 'runtime/pilot-processes.json'
if not state.exists():
    raise SystemExit('没有运行中的客户测试启动器。')
try:
    pid = int(json.loads(state.read_text())['launcher'])
    command = subprocess.run(['ps', '-p', str(pid), '-o', 'command='], capture_output=True, text=True).stdout
    if 'start_pilot.py' not in command:
        raise SystemExit('旧进程记录已失效，未终止其他程序。')
    os.kill(pid, signal.SIGTERM)
    print('已通知客户测试停止。管理页和模型保持运行。')
except (OSError, ValueError, KeyError):
    raise SystemExit('客户测试启动器已停止。')
