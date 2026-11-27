"""Start only the invite-only customer server; optionally share a quick tunnel."""
import argparse
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
import httpx
from dotenv import load_dotenv, set_key

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / 'runtime'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--share', action='store_true', help='Expose customer port 8001 through Cloudflare')
    parser.add_argument('--access-file', type=Path, default=RUNTIME / 'test-access.txt')
    args = parser.parse_args()
    load_dotenv(ROOT / '.env')
    from model_config import config,pilot_allowed
    model = config()
    if not pilot_allowed(model):
        raise SystemExit('请先运行 start-free.command，或配置DeepSeek并设置 PILOT_ALLOW_PAID_MODEL=1。')
    try:
        response = httpx.get(model['base'] + '/models', headers={'Authorization':'Bearer '+model['key']}, timeout=15)
        response.raise_for_status()
        if model['model'] not in [m['id'] for m in response.json().get('data', [])]:
            raise ValueError('model missing')
    except Exception:
        raise SystemExit('模型连接或认证失败，请检查本机配置；未启动外网测试。')
    binary = os.getenv('CLOUDFLARED_BIN') or shutil.which('cloudflared')
    if args.share and (not binary or not Path(binary).is_file()):
        raise SystemExit('请从 Cloudflare 官方来源安装 cloudflared，或设置 CLOUDFLARED_BIN。')
    RUNTIME.mkdir(exist_ok=True)
    code = os.getenv('TEST_ACCESS_CODE', '').strip()
    if not code:
        code = ''.join(secrets.choice('ABCDEFGHJKMNPQRSTUVWXYZ23456789') for _ in range(12))
        env_file = ROOT / '.env'
        env_file.touch(mode=0o600, exist_ok=True)
        set_key(env_file, 'TEST_ACCESS_CODE', code)
    os.environ['TEST_ACCESS_CODE'] = code
    state_file = RUNTIME / 'pilot-processes.json'
    if state_file.exists():
        try:
            prior = json.loads(state_file.read_text())
            os.kill(prior['launcher'], 0)
        except (OSError, ValueError, KeyError):
            pass
        else:
            raise SystemExit('已有测试启动器运行，请先使用 stop-test.command 停止。')
    with socket.socket() as probe:
        try:
            probe.bind(('127.0.0.1', 8001))
        except OSError:
            raise SystemExit('端口8001已占用，未开放任何新外网入口。请先确认原进程。')
    # Expire a stale access note only once we own the new launch attempt.
    args.access_file.parent.mkdir(parents=True, exist_ok=True)
    args.access_file.write_text('测试入口正在启动，旧链接请勿继续使用。\n')
    args.access_file.chmod(0o600)
    children = []
    handles = []
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        log = (RUNTIME / 'pilot.log').open('a')
        handles.append(log)
        server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'pilot_server:app', '--host', '127.0.0.1', '--port', '8001', '--workers', '1'], cwd=ROOT, stdout=log, stderr=log)
        children.append(server)
        state_file.write_text(json.dumps({'launcher': os.getpid(), 'customer_server': server.pid}))
        for _ in range(40):
            if server.poll() is not None:
                raise RuntimeError('客户服务启动失败，查看 runtime/pilot.log')
            try:
                if httpx.get('http://127.0.0.1:8001/healthz', timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(.25)
        else:
            raise RuntimeError('客户服务未就绪')
        url = 'http://127.0.0.1:8001'
        if args.share:
            tunnel_path = RUNTIME / 'tunnel.log'
            tunnel_log = tunnel_path.open('w')
            handles.append(tunnel_log)
            tunnel = subprocess.Popen([binary, 'tunnel', '--no-autoupdate', '--edge-ip-version', '4', '--protocol', 'http2', '--url', url], stdout=tunnel_log, stderr=tunnel_log)
            children.append(tunnel)
            for _ in range(120):
                if tunnel.poll() is not None:
                    raise RuntimeError('外网隧道启动失败，查看 runtime/tunnel.log')
                match = re.search(r'https://[a-z0-9-]+\.trycloudflare\.com', tunnel_path.read_text())
                if match:
                    url = match.group()
                    break
                time.sleep(.5)
            else:
                raise RuntimeError('未取得临时外网地址，查看 runtime/tunnel.log')
            print('正在验证外网连通性，取得地址不代表连接成功…', flush=True)
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                if tunnel.poll() is not None:
                    raise RuntimeError('外网隧道已退出')
                if 'Registered tunnel connection' in tunnel_path.read_text():
                    try:
                        check = httpx.get(url + '/healthz', timeout=5)
                        if check.status_code == 200 and check.json().get('status') == 'ok':
                            break
                    except (httpx.HTTPError, ValueError):
                        pass
                time.sleep(.5)
            else:
                raise RuntimeError('外网探测未通过，未发布测试入口。检查 runtime/tunnel.log 后重试。')
            if sys.platform == 'darwin' and shutil.which('caffeinate'):
                children.append(subprocess.Popen(['caffeinate', '-i', '-w', str(os.getpid())]))
        args.access_file.write_text('设备售后助手 · 邀请测试\n\n访问地址：' + url + '\n测试口令：' + code + '\n\n使用流程：手机打开地址 → 输入口令 → 选择设备类别 → 描述问题 → 查看依据 → 评价回答。\n请勿填写客户隐私。问题和反馈保存到测试负责人的 Mac。\n\n停止：双击 stop-test.command 或在启动终端按 Ctrl+C。停止后外网链接失效。\n链接每次启动可能变化。Mac须开机联网；启动器运行时会暂时防止系统空闲休眠，合盖仍可能断开。\n此链接仅供测试，不是正式售后上线。国内不同手机网络的连通性需要测试者实际确认。\n')
        print('客户测试入口：' + url, flush=True)
        print('口令及转发说明保存在：' + str(args.access_file), flush=True)
        print('保留此进程；Ctrl+C 或 stop-test.command 停止客户测试。管理端8000未开放。', flush=True)
        while True:
            if any(child.poll() is not None for child in children[:2 if args.share else 1]):
                raise RuntimeError('测试服务或隧道已停止，请查看日志后重新启动')
            time.sleep(1)
    except KeyboardInterrupt:
        print('正在停止客户测试…', flush=True)
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
        for handle in handles:
            handle.close()
        state_file.unlink(missing_ok=True)
        args.access_file.write_text('客户测试已停止，原临时链接已失效。下次启动会生成新入口。\n')


if __name__ == '__main__':
    main()
