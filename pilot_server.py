"""Isolated, password-protected customer pilot. Never mount the admin app."""
import hashlib
import hmac
import os
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / '.env')
import server as admin

app = FastAPI(title='设备售后客户测试', docs_url=None, redoc_url=None, openapi_url=None)
COOKIE = 'equipment_pilot'
MODEL_SLOT = threading.BoundedSemaphore(1)
RATE_LOCK = threading.Lock()
RATE_BUCKETS = defaultdict(deque)


def prepare():
    with admin.store.connect() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS pilot_sessions(token_hash TEXT PRIMARY KEY, owner TEXT, expires REAL);
        CREATE TABLE IF NOT EXISTS pilot_runs(run_id TEXT PRIMARY KEY, owner TEXT, created TEXT);
        ''')
        if 'created' not in {r[1] for r in c.execute('PRAGMA table_info(pilot_runs)')}:
            c.execute('ALTER TABLE pilot_runs ADD COLUMN created TEXT')


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def identity(request):
    token = request.cookies.get(COOKIE, '')
    if not token or len(token) > 100:
        raise HTTPException(401, '请先输入测试口令')
    prepare()
    with admin.store.connect() as c:
        row = c.execute('SELECT owner FROM pilot_sessions WHERE token_hash=? AND expires>?',
                        (digest(token), time.time())).fetchone()
    if not row:
        raise HTTPException(401, '测试登录已过期，请重新输入口令')
    return row['owner']


def rate(key, limit, seconds=60):
    now = time.monotonic()
    with RATE_LOCK:
        # All buckets expire; cap distinct keys rather than retaining arbitrary IPs.
        for old in list(RATE_BUCKETS):
            if not RATE_BUCKETS[old] or RATE_BUCKETS[old][-1] < now - seconds:
                del RATE_BUCKETS[old]
        bucket = RATE_BUCKETS[key]
        while bucket and bucket[0] <= now - seconds:
            bucket.popleft()
        if len(bucket) >= limit:
            raise HTTPException(429, '请求较多，请稍后重试')
        bucket.append(now)


@app.middleware('http')
async def guard(request, call_next):
    if not os.getenv('TEST_ACCESS_CODE', '').strip():
        return JSONResponse({'detail': '测试服务尚未配置口令'}, status_code=503)
    if request.method not in ['GET', 'HEAD']:
        origin = request.headers.get('origin')
        if origin:
            parsed = urlparse(origin)
            if parsed.scheme not in ['http', 'https'] or parsed.netloc.lower() != request.headers.get('host', '').lower():
                return JSONResponse({'detail': '不允许跨站提交'}, status_code=403)
        try:
            length = int(request.headers.get('content-length', '-1'))
        except ValueError:
            length = -1
        if length < 0:
            return JSONResponse({'detail': '请求须携带内容长度'}, status_code=411)
        if length > 16384:
            return JSONResponse({'detail': '请求过大'}, status_code=413)
    response = await call_next(request)
    response.headers.update({
        'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
        'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY',
        'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
    return response


@app.get('/')
def index():
    return FileResponse(ROOT / 'static/pilot.html')


@app.get('/assets/{name}')
def asset(name: str):
    if name not in ['pilot.css', 'pilot.js']:
        raise HTTPException(404)
    return FileResponse(ROOT / 'static' / name)


@app.get('/healthz')
def health():
    return {'status': 'ok'}


class Login(BaseModel):
    code: str = Field(min_length=1, max_length=100)


@app.post('/api/login')
def login(data: Login, request: Request):
    # Global limit also bounds proxy-IP spoofing and a small invite-only pilot.
    rate('login-global', 20)
    actual = os.getenv('TEST_ACCESS_CODE', '').strip()
    if not actual or not hmac.compare_digest(data.code.strip().encode(), actual.encode()):
        raise HTTPException(401, '测试口令不正确')
    token, owner = secrets.token_urlsafe(32), secrets.token_hex(16)
    prepare()
    with admin.store.connect() as c:
        c.execute('DELETE FROM pilot_sessions WHERE expires<=?', (time.time(),))
        if c.execute('SELECT COUNT(*) FROM pilot_sessions').fetchone()[0] >= 200:
            raise HTTPException(429, '测试会话已满，请联系测试负责人')
        c.execute('INSERT INTO pilot_sessions VALUES (?,?,?)', (digest(token), owner, time.time() + 8 * 3600))
    response = JSONResponse({'authenticated': True})
    secure = request.url.hostname not in ['127.0.0.1', 'localhost', '::1']
    response.set_cookie(COOKIE, token, httponly=True, secure=secure, samesite='strict', max_age=8 * 3600, path='/')
    return response


@app.post('/api/logout')
def logout(request: Request):
    prepare()
    with admin.store.connect() as c:
        c.execute('DELETE FROM pilot_sessions WHERE token_hash=?', (digest(request.cookies.get(COOKIE, '')),))
    response = JSONResponse({'authenticated': False})
    response.delete_cookie(COOKIE, path='/')
    return response


@app.get('/api/me')
def me(request: Request):
    identity(request)
    from model_config import config
    c=config()
    return {'authenticated': True,'provider':c['provider'],'model':c['model']}


@app.get('/api/catalog')
def catalog(request: Request):
    identity(request)
    from knowledge import CATALOG, ISSUES
    return [{'model': p['model'], 'name': p['name'],
             'questions': ['徕富有哪些冲床系列？', 'LFU 的标准配置有哪些？', '徕富提供哪些售后服务？']
             if p['model'] == 'LAIFU-CATALOG' else [i['aliases'][0] + '，先检查什么？' for i in ISSUES if i['model'] == p['model']][:4]}
            for p in CATALOG]


class Ask(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    model: str = Field(pattern=r'^[A-Za-z0-9_-]{1,40}$')
    thread: str = Field(pattern=r'^[a-f0-9-]{32,36}$')


def check_model(model):
    from knowledge import CATALOG
    if model not in {p['model'] for p in CATALOG}:
        raise HTTPException(400, '请选择支持的设备类别')


def public_reply(result):
    citations = []
    for i, hit in enumerate(result.get('citations', []), 1):
        url = hit.get('source_url', '')
        # Only external reference links are exposed, never local admin routes.
        url = url if url.startswith('https://') and not urlparse(url).username else ''
        citations.append({'number': i, 'title': hit.get('title', hit['source']),
                          'page': hit['page'], 'text': hit['text'][:1800],
                          'status': hit.get('evidence_status', '适用性待核对'), 'url': url,
                          'kind': hit.get('knowledge_kind','uploaded_document')})
    return {'run_id': result.get('run_id'), 'answer': result['answer'],
            'citations': citations, 'elapsed_ms': result.get('elapsed_ms', 0)}


@app.post('/api/ask')
def ask(data: Ask, request: Request):
    owner = identity(request)
    check_model(data.model)
    from model_config import config,pilot_allowed
    model_config = config()
    if not pilot_allowed(model_config):
        raise HTTPException(503, '模型未就绪或客户测试尚未授权此服务，请联系负责人检查配置')
    if not data.question.strip():
        raise HTTPException(400, '请先描述问题')
    rate('ask:' + owner, 6)
    if not MODEL_SLOT.acquire(blocking=False):
        raise HTTPException(429, '另一位测试者正在咨询，请稍后重试')
    try:
        result = admin.ask(admin.Question(question=data.question.strip(), model=data.model,
                           mode='rag', session_id='pilot:' + owner + ':' + data.thread))
        with admin.store.connect() as c:
            c.execute('INSERT INTO pilot_runs(run_id,owner,created) VALUES (?,?,CURRENT_TIMESTAMP)', (result['run_id'], owner))
        return public_reply(result)
    finally:
        MODEL_SLOT.release()


@app.get('/api/history')
def history(request: Request, model: str, thread: str):
    owner = identity(request)
    check_model(model)
    import re
    if not re.fullmatch(r'[a-f0-9-]{32,36}', thread):
        raise HTTPException(400, '无效对话编号')
    records = admin.store.history('pilot:' + owner + ':' + thread, model, '')
    return [{'question': r['question'], 'reply': public_reply(r['result'])}
            for r in records if r.get('result')]


@app.post('/api/feedback')
def feedback(data: admin.Review, request: Request):
    owner = identity(request)
    with admin.store.connect() as c:
        row = c.execute('SELECT 1 FROM pilot_runs WHERE run_id=? AND owner=?', (data.run_id, owner)).fetchone()
    if not row:
        raise HTTPException(404, '当前会话中未找到这条回答')
    return admin.feedback(data)
