"""Enter the official API key locally; never pass it on the command line."""
from getpass import getpass
from pathlib import Path
import os
import httpx
from dotenv import dotenv_values, set_key

ROOT=Path(__file__).resolve().parent
print('配置DeepSeek官方API。客户调用费用由你的API账户承担。')
print('咨询问题和RAG检索片段将发送到DeepSeek官方服务。')
print('Key只在本机终端输入，不显示、不写日志、不上传GitHub。')
path=ROOT/'.env'
current=dotenv_values(path)
key=getpass('请粘贴DeepSeek API Key（输入不显示）：').strip()
if not key:raise SystemExit('没有输入Key，配置未改变。')
try:
    r=httpx.get('https://api.deepseek.com/models',headers={'Authorization':'Bearer '+key},timeout=20)
    if r.status_code!=200:raise SystemExit('认证未通过（HTTP '+str(r.status_code)+'），配置未改变。')
    names=[x['id'] for x in r.json().get('data',[])]
    if 'deepseek-flash' not in names:raise SystemExit('账号未返回deepseek-flash，配置未改变，请核对官方模型列表。')
except httpx.HTTPError:raise SystemExit('网络连接失败，配置未改变。')
if current.get('LLM_PROVIDER')=='ollama' and not (ROOT/'.env.local-backup').exists():
    (ROOT/'.env.local-backup').write_text(path.read_text());(ROOT/'.env.local-backup').chmod(0o600)
path.touch(mode=0o600,exist_ok=True)
for name,value in {'FREE_MODEL_ONLY':'0','LLM_PROVIDER':'deepseek','LLM_BASE_URL':'https://api.deepseek.com','LLM_MODEL':'deepseek-flash','LLM_API_KEY':key,'PILOT_ALLOW_PAID_MODEL':'1'}.items():set_key(path,name,value)
path.chmod(0o600)
print('官方接口认证成功，已保存本机.env；未发送聊天请求。')
print('运行中的服务还没有切换。停止客户测试后重新运行start-test.command；管理端也需重启。')
