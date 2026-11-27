import os
from urllib.parse import urlparse

def config():
    provider=os.getenv("LLM_PROVIDER","compatible").lower()
    defaults={"deepseek":("https://api.deepseek.com","deepseek-flash"),"ollama":("http://127.0.0.1:11434/v1","qwen3:4b"),"compatible":("https://api.openai.com/v1","gpt-4o-mini")}
    if provider not in defaults: raise ValueError("LLM_PROVIDER 支持 deepseek、ollama、compatible")
    base,model=defaults[provider]
    base=os.getenv("LLM_BASE_URL",base).rstrip("/")
    local=urlparse(base).hostname in ["localhost","127.0.0.1","::1"]
    free_only=os.getenv("FREE_MODEL_ONLY","0")=="1"
    if free_only and (provider!="ollama" or urlparse(base).hostname not in ["localhost","127.0.0.1","::1","ollama","host.docker.internal"]):
        raise ValueError("免费本地模式拒绝云模型地址；只允许指定的本机/容器Ollama")
    key=os.getenv("LLM_API_KEY","")
    if provider=="ollama" and (local or free_only): key="local-no-key"
    return {"provider":provider,"base":base,"model":os.getenv("LLM_MODEL",model),"key":key or ("local-no-key" if local else ""),"local":local,"ready":bool(key) or local,"free_only":free_only}

def options(c):
    # DeepSeek 默认可能启用思考模式；基础工具示例关闭思考，避免丢失推理消息的回填要求。
    if c["provider"]=="ollama": return {"reasoning_effort":"none"}
    return {"thinking":{"type":"disabled"}} if c["provider"]=="deepseek" else {}

def pilot_allowed(c):
    """Paid inference requires an explicit local configuration, never a browser flag."""
    if c['provider']=='ollama' and c['local'] and c['free_only']:
        return True
    return (not c['free_only'] and c['provider']=='deepseek'
            and c['base']=='https://api.deepseek.com' and c['ready']
            and os.getenv('PILOT_ALLOW_PAID_MODEL','0')=='1')
