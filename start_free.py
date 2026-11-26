"""Start the free local model and the web app. Does not configure public access."""
import os,shutil,subprocess,time,sys,webbrowser
from pathlib import Path
import httpx
from dotenv import load_dotenv
ROOT=Path(__file__).resolve().parent
load_dotenv(ROOT/".env")
os.environ.update({"FREE_MODEL_ONLY":"1","LLM_PROVIDER":"ollama","LLM_BASE_URL":"http://127.0.0.1:11434/v1","LLM_API_KEY":"","OLLAMA_HOST":"127.0.0.1:11434","OLLAMA_NO_CLOUD":"true","OLLAMA_CONTEXT_LENGTH":"8192"})
model=os.getenv("LLM_MODEL","qwen3:4b")
os.environ["LLM_MODEL"]=model
binary=os.getenv("OLLAMA_BIN") or shutil.which("ollama")
if not binary or not Path(binary).is_file():
    raise SystemExit("请先从 https://ollama.com 安装Ollama，或在本机.env设置OLLAMA_BIN。")
runtime=ROOT/"runtime";runtime.mkdir(exist_ok=True)
os.environ.setdefault("OLLAMA_MODELS",str(runtime/"models"))
def alive():
    try:return httpx.get("http://127.0.0.1:11434/api/tags",timeout=2).status_code==200
    except httpx.HTTPError:return False
if not alive():
    log=(runtime/"ollama.log").open("a")
    subprocess.Popen([binary,"serve"],env=os.environ,stdout=log,stderr=log,start_new_session=True)
    for _ in range(40):
        if alive():break
        time.sleep(.25)
    else:raise SystemExit("Ollama启动失败，请查看runtime/ollama.log")
names=[m["name"] for m in httpx.get("http://127.0.0.1:11434/api/tags").json().get("models",[])]
base_model="qwen3:4b" if model in ["qwen3:4b","fastener-qwen3:4b"] else model
if base_model not in names:
    print("首次下载模型，qwen3:4b约2.5GB。模型权重不会随源码打包。",flush=True)
    subprocess.run([binary,"pull",base_model],env=os.environ,check=True)
if base_model=="qwen3:4b":
    # Shared base weights; only the chat template changes, not model training.
    subprocess.run([binary,"create","fastener-qwen3:4b","-f",str(ROOT/"tools/Modelfile.qwen3")],env=os.environ,check=True)
    model="fastener-qwen3:4b"
    os.environ["LLM_MODEL"]=model
print("本地免费模型已就绪。浏览器：http://127.0.0.1:8000",flush=True)
webbrowser.open("http://127.0.0.1:8000")
raise SystemExit(subprocess.call([sys.executable,"-m","uvicorn","server:app","--host","127.0.0.1","--port","8000"],cwd=ROOT,env=os.environ))
