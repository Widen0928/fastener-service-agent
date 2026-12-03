"""Isolated, password-protected customer pilot. Never mount the admin app."""
import hashlib
import hmac
import os
import secrets
import threading
import time
import json
import uuid
from collections import defaultdict, deque
from weakref import WeakSet
from starlette.concurrency import run_in_threadpool
from cloud_limits import DurableLimits
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, UploadFile, File
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / '.env')
import server as admin

app = FastAPI(title='设备售后客户测试', docs_url=None, redoc_url=None, openapi_url=None)
RESTORE_FAILURE = '旧对话恢复链接无效、已使用或已过期'


@app.exception_handler(RequestValidationError)
async def private_restore_validation(request, exc):
    # Validation responses normally echo rejected input. Never return a private
    # recovery credential, even when its format is invalid or the body is bad.
    if request.url.path == '/api/history/restore':
        return JSONResponse({'detail': RESTORE_FAILURE}, status_code=400)
    return await request_validation_exception_handler(request, exc)


COOKIE = 'equipment_pilot'
MODEL_SLOT = threading.BoundedSemaphore(1)
RATE_LOCK = threading.Lock()
RATE_BUCKETS = defaultdict(deque)
PREPARE_LOCK = threading.Lock()
PREPARED_STORES = WeakSet()
SESSION_LOCK = threading.Lock()


def cloud_enabled():
    return getattr(admin.store, "backend", "sqlite") == "postgres"


def prepare():
    # Schema checks are per store/process, never per model or history request.
    with PREPARE_LOCK:
        if admin.store in PREPARED_STORES:
            return
        with admin.store.connect() as c:
            if cloud_enabled():
                c.execute('SELECT pg_advisory_xact_lock(?)', (714032001,))
            c.executescript('''
            CREATE TABLE IF NOT EXISTS pilot_sessions(token_hash TEXT PRIMARY KEY, owner TEXT, expires REAL);
            CREATE TABLE IF NOT EXISTS pilot_trials(token_hash TEXT PRIMARY KEY, deadline REAL);
            CREATE TABLE IF NOT EXISTS pilot_runs(run_id TEXT PRIMARY KEY, owner TEXT, created TEXT);
            CREATE TABLE IF NOT EXISTS pilot_images(id TEXT PRIMARY KEY, owner TEXT, observation TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
            ''')
            if 'created' not in {r[1] for r in c.execute('PRAGMA table_info(pilot_runs)')}:
                c.execute('ALTER TABLE pilot_runs ADD COLUMN created TEXT')
            DurableLimits(admin.store).prepare(c)
        PREPARED_STORES.add(admin.store)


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
    with admin.store.connect() as c:
        trial=c.execute('SELECT deadline FROM pilot_trials WHERE token_hash=?',(digest(token),)).fetchone()
    if trial and time.time()>=trial['deadline']:
        raise HTTPException(401,'3分钟体验已结束，请输入口令继续')
    return row['owner']


def rate(key, limit, seconds=60):
    if cloud_enabled():
        prepare()
        if not DurableLimits(admin.store).allow(key,limit,seconds):
            raise HTTPException(429, '请求较多，请稍后重试')
        return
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


SECURITY_HEADERS = {
    'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY',
    'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"}


def secure_response(response):
    response.headers.update(SECURITY_HEADERS)
    return response


def new_session(request, trial=False):
    prepare()
    limits=DurableLimits(admin.store)
    admission=limits.acquire('session-admission',seconds=15) if cloud_enabled() else None
    if cloud_enabled() and not admission:
        raise HTTPException(429,'正在创建其他访客会话，请稍后重试')
    try:
        with SESSION_LOCK:
            token,owner=secrets.token_urlsafe(32),secrets.token_hex(16)
            now=time.time()
            with admin.store.connect() as c:
                old_hash=digest(request.cookies.get(COOKIE,''))
                old=c.execute('SELECT owner FROM pilot_sessions WHERE token_hash=? AND expires>?',(old_hash,now)).fetchone()
                if old and not trial:
                    owner=old['owner']
                    c.execute('DELETE FROM pilot_sessions WHERE token_hash=?',(old_hash,))
                    c.execute('DELETE FROM pilot_trials WHERE token_hash=?',(old_hash,))
                c.execute('DELETE FROM pilot_trials WHERE token_hash IN (SELECT token_hash FROM pilot_sessions WHERE expires<=?)',(now,))
                c.execute('DELETE FROM pilot_sessions WHERE expires<=?',(now,))
                if c.execute('SELECT COUNT(*) FROM pilot_sessions').fetchone()[0]>=200:
                    raise HTTPException(429,'测试会话已满，请联系测试负责人')
                c.execute('INSERT INTO pilot_sessions VALUES (?,?,?)',(digest(token),owner,now+8*3600))
                if trial:
                    c.execute('INSERT INTO pilot_trials VALUES (?,?)',(digest(token),now+180))
            response=JSONResponse({'authenticated':True,'trial_remaining':180 if trial else None,'upload_limit_bytes':(3 if cloud_enabled() else 5)*1024*1024})
            response.set_cookie(COOKIE,token,httponly=True,
                secure=request.url.hostname not in ['127.0.0.1','localhost','::1'],
                samesite='strict',max_age=8*3600,path='/')
            return response
    finally:
        if admission:
            limits.release(admission,'session-admission')


def bootstrap_visitor(request):
    if request.url.path!='/api/me':
        return None
    public=os.getenv('PILOT_PUBLIC_ACCESS','0')=='1'
    trial=os.getenv('PILOT_TRIAL_ACCESS','0')=='1'
    if not public and not trial:
        return None
    token=request.cookies.get(COOKIE,'')
    if token:
        prepare()
        with admin.store.connect() as c:
            existing=c.execute('SELECT expires FROM pilot_sessions WHERE token_hash=?',(digest(token),)).fetchone()
        # Existing trial/session cookies keep their original deadline, including
        # after expiry; refresh cannot silently grant a second trial.
        if existing:
            if public and existing['expires']<=time.time():
                rate('login-global',20)
                return new_session(request)
            return None
    rate('trial-global' if trial and not public else 'login-global',20)
    return new_session(request,trial=trial and not public)


@app.middleware('http')
async def guard(request, call_next):
    if os.getenv('PILOT_PUBLIC_ACCESS','0')!='1' and not os.getenv('TEST_ACCESS_CODE', '').strip():
        return secure_response(JSONResponse({'detail': '测试服务尚未配置口令'}, status_code=503))
    if request.method not in ['GET', 'HEAD']:
        origin = request.headers.get('origin')
        if origin:
            parsed = urlparse(origin)
            if parsed.scheme not in ['http', 'https'] or parsed.netloc.lower() != request.headers.get('host', '').lower():
                return secure_response(JSONResponse({'detail': '不允许跨站提交'}, status_code=403))
        try:
            length = int(request.headers.get('content-length', '-1'))
        except ValueError:
            length = -1
        if length < 0:
            return secure_response(JSONResponse({'detail': '请求须携带内容长度'}, status_code=411))
        image_limit=4*1024*1024 if cloud_enabled() else 6*1024*1024
        limit=image_limit if request.url.path=='/api/images/analyze' else 16384
        if length > limit:
            return secure_response(JSONResponse({'detail': '请求过大'}, status_code=413))
    try:
        response=await run_in_threadpool(bootstrap_visitor,request)
    except HTTPException as exc:
        response=JSONResponse({'detail':exc.detail},status_code=exc.status_code)
    if response is None:
        response=await call_next(request)
    return secure_response(response)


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
    if os.getenv('PILOT_PUBLIC_ACCESS','0')!='1' and (not actual or not hmac.compare_digest(data.code.strip().encode(), actual.encode())):
        raise HTTPException(401, '测试口令不正确')
    return new_session(request)


@app.post('/api/logout')
def logout(request: Request):
    prepare()
    with admin.store.connect() as c:
        c.execute('DELETE FROM pilot_trials WHERE token_hash=?', (digest(request.cookies.get(COOKIE, '')),))
        c.execute('DELETE FROM pilot_sessions WHERE token_hash=?', (digest(request.cookies.get(COOKIE, '')),))
    response = JSONResponse({'authenticated': False})
    response.delete_cookie(COOKIE, path='/')
    return response


@app.get('/api/me')
def me(request: Request):
    identity(request)
    from model_config import config
    c=config()
    with admin.store.connect() as db:
        trial=db.execute('SELECT deadline FROM pilot_trials WHERE token_hash=?',(digest(request.cookies.get(COOKIE,'')),)).fetchone()
    return {'authenticated': True,'provider':c['provider'],'model':c['model'],'trial_remaining':max(0,trial['deadline']-time.time()) if trial else None,'upload_limit_bytes':(3 if cloud_enabled() else 5)*1024*1024}


@app.get('/api/catalog')
def catalog(request: Request):
    identity(request)
    return [{'model':'PRESS','name':'徕富冲床售后','questions':['设备有报警，先看什么？','LFU的标准配置有哪些？','黄油官方教程在哪里？']}]



class Ask(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    model: str = Field(default='AUTO',pattern=r'^[A-Za-z0-9_-]{1,40}$')
    image_id: str = Field(default='',max_length=80)
    image_confirmed: bool = False
    image_confirmation: str = Field(default='',max_length=1500)
    thread: str = Field(pattern=r'^[a-f0-9-]{32,36}$')
    business_mode:str|None=Field(default=None,pattern=r'^(model|guided_demo)$')


def check_model(model):
    if model not in ['AUTO','PRESS','LAIFU-CATALOG']:
        raise HTTPException(400, '当前客户测试只支持徕富冲床售后')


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
            'citations': citations, 'elapsed_ms': result.get('elapsed_ms', 0),
            'dialogue':result.get('dialogue',{}),'evidence_level':result.get('evidence_level','document'),
            'suggestions':result.get('suggestions',[]),'handoff':result.get('handoff'),
            'business':result.get('business')}


def acquire_model_slot():
    if cloud_enabled():
        prepare()
        holder=DurableLimits(admin.store).acquire('model',seconds=300)
        if holder is None:
            raise HTTPException(429,'另一位测试者正在咨询，请稍后重试')
        return holder
    if not MODEL_SLOT.acquire(blocking=False):
        raise HTTPException(429,'另一位测试者正在咨询，请稍后重试')
    return None


def consume_daily_budget(kind="ask"):
    if not cloud_enabled():
        return
    try:
        maximum=int(os.getenv('PILOT_DAILY_IMAGE_LIMIT','20') if kind=='image' else os.getenv('PILOT_DAILY_ASK_LIMIT','100'))
    except ValueError:
        raise HTTPException(503,'每日咨询额度配置无效，请联系负责人')
    # UTC calendar day. The counter lives in the shared database, so clearing
    # cookies, starting a new worker or re-deploying does not replenish it.
    day=int(time.time()//86400)
    if not DurableLimits(admin.store).allow(('daily-images:' if kind=='image' else 'daily-consultations:')+str(day),maximum,86400):
        raise HTTPException(429,'今日图片识别额度已用完，请明天再试或联系人工' if kind=='image' else '今日演示咨询额度已用完，请明天再试或联系人工')


def release_model_slot(holder):
    if holder is not None:
        DurableLimits(admin.store).release(holder,'model')
    else:
        MODEL_SLOT.release()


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
    model_lease=acquire_model_slot()
    try:
        consume_daily_budget()
        from pilot_dialogue import plan,suggestions,SCOPE,active_history
        from model_client import chat
        session='pilot:'+owner+':'+data.thread
        history=admin.store.history(session,SCOPE,'')
        question=data.question.strip()
        history=active_history(question,history)
        image_note=''
        if data.image_id:
            with admin.store.connect() as c:
                photo=c.execute('SELECT observation FROM pilot_images WHERE id=? AND owner=?',(data.image_id,owner)).fetchone()
            if not photo:raise HTTPException(404,'当前会话中未找到图片识别记录')
            if not data.image_confirmed:raise HTTPException(400,'请先核对并确认图片识别文字，再继续分析')
            image_note=data.image_confirmation.strip() or json.loads(photo['observation'])['visible_text']
        elif history and not any(w in question for w in ['换台','另一台','新设备']):
            image_note=(history[-1].get('result') or {}).get('confirmed_image_context','')
        effective=question+('；客户确认的图片文字：'+image_note if image_note else '')
        dialogue=plan(effective,history)
        from business_agent import business_request,sync_context,run_business_agent
        from pilot_dialogue import DEVICE_SWITCH_MARKERS
        business=business_request(question,dialogue,history)
        if not business and (dialogue.get('facts',{}).get('business_context') or any(w in question for w in DEVICE_SWITCH_MARKERS)):
            sync_context(admin.store,owner,data.thread,dialogue,question)
        if dialogue.get('device_hint'):effective+='；本对话客户提供的型号：'+dialogue['device_hint']
        started=time.perf_counter()
        from consultation import handoff
        handoff_answer=handoff(question)
        if dialogue['intent']=='wiring':
            from repair_policy import wiring_reply
            result=wiring_reply(dialogue)
            level='requires_manual'
        elif business and dialogue['intent']!='out_of_scope':
            dialogue['intent']='business'
            result=run_business_agent(question,history,dialogue,admin.store,owner,data.thread,mode=data.business_mode)
            level='simulated_business'
        elif dialogue['intent'] in ['general','purchase'] and not handoff_answer:
            from consultation import general_chat
            result=general_chat(effective,history,dialogue)
            level='conversation'
        elif handoff_answer or dialogue.get('clarification'):
            result={'answer':handoff_answer or dialogue['clarification'],'citations':[],'trace':[],'mode':'clarify','proposal':None}
            level='clarification'
        else:
            result=admin.Engine(admin.store).ask(effective,dialogue['resolved_model'],mode='rag',history=history,dialogue=dialogue)
            real=[x for x in result.get('citations',[]) if x.get('knowledge_kind')!='official_article_index_only']
            level='document' if real else 'index_only' if result.get('citations') else 'none'
            # Product catalogues describe equipment; they do not establish an
            # alarm meaning or a repair procedure even when words match.
            catalog_kinds={'user_catalog_ocr','user_catalog_verified_index','user_catalog_verified_section'}
            if dialogue['intent']=='fault' and real and all(x.get('knowledge_kind') in catalog_kinds for x in real):
                level='none'
            if any(t.get('step')=='no_evidence_consultation' for t in result.get('trace',[])):
                level='model_general'
            if level in ['none','index_only'] and dialogue['intent']=='fault' and model_config['provider']=='deepseek':
                context='\n'.join(x['question'][:500] for x in history[-6:])+ '\n已记录用户观察：'+json.dumps(dialogue.get('facts',{}),ensure_ascii=False)
                messages=[{'role':'system','content':'你是徕富冲床咨询助手。本次没有可验证的厂家维修依据。自动提供待核验的通用分析，绝不声称已联网或代表厂家。不得猜报警编号含义、压力、间隙、接线、屏蔽保护或拆解步骤。最多给2个低风险核对方向，再只追问1个最关键问题。用户描述是观察，不是确定故障结论。不能从屏幕亮或电机无声排除气压联锁，不知道结构不能判断水压系统；仅限外部观察，不要求打开电柜。若客户不知道型号，接受并继续按现象分析，不重复索要型号；根据已回答信息问下一个问题。直接自然回答，不添加通用分析或模型名称标题；涉及尚不能确认的具体结论时，在对应句子说明不确定性。'},{'role':'user','content':'对话背景：'+context+'\n当前问题：'+effective}]
                from repair_policy import REPAIR_PROMPT
                messages.insert(1,{'role':'system','content':REPAIR_PROMPT})
                with __import__('httpx').Client(timeout=90) as client:
                    generated=chat(client,model_config,messages)
                result['answer']=generated['choices'][0]['message']['content']
                result['trace'].append({'step':'automatic_general_advice','provider':'deepseek','model':model_config['model']})
                level='model_general'

        from consultation import offer_handoff
        offer_handoff(result,dialogue,level in ['none','index_only','model_general'])
        if handoff_answer:
            from repair_policy import human_contact,repair_summary
            result['handoff']=human_contact('客户请求联系商家人工售后。',repair_summary(dialogue,question))
        result.update({'dialogue':dialogue,'evidence_level':level,'suggestions':suggestions(dialogue,level),
                       'elapsed_ms':round((time.perf_counter()-started)*1000),'history_turns':len(history),'run_id':uuid.uuid4().hex,
                       'confirmed_image_context':image_note})
        admin.prepare_reviews()
        with admin.store.connect() as c:
            c.execute('INSERT INTO query_runs VALUES (?,?,?,?)',(result['run_id'],question,dialogue['resolved_model'],json.dumps(result,ensure_ascii=False)))
            c.execute('INSERT INTO pilot_runs(run_id,owner,created) VALUES (?,?,CURRENT_TIMESTAMP)', (result['run_id'], owner))
        admin.store.remember(session,SCOPE,'',question,result['answer'],result)
        return public_reply(result)
    except HTTPException:raise
    except ValueError as exc:raise HTTPException(400,str(exc))
    except Exception:raise HTTPException(502,'模型咨询暂时失败，请稍后重试；不会自动切换付费服务或伪造回答')
    finally:
        release_model_slot(model_lease)


class BusinessConfirmation(BaseModel):
    thread:str=Field(pattern=r'^[a-f0-9-]{32,36}$')
    draft_id:str=Field(pattern=r'^[a-f0-9]{32}$')
    context_token:str=Field(pattern=r'^[a-f0-9]{32}$')
    confirmed:bool=Field(default=False,strict=True)


@app.post('/api/business/confirm')
def confirm_business(data:BusinessConfirmation,request:Request):
    owner=identity(request)
    rate('business-confirm:'+owner,10)
    from business_tools import BusinessTools
    result=BusinessTools(admin.store).confirm_service_ticket(owner,data.thread,data.draft_id,data.context_token,data.confirmed)
    if result['status']!='created':raise HTTPException(404 if result['status']=='not_found' else 409,result.get('message','草稿暂不可确认'))
    if not result.get('reused'):
        from pilot_dialogue import SCOPE
        session='pilot:'+owner+':'+data.thread
        history=admin.store.history(session,SCOPE,'')
        dialogue=(history[-1].get('result') or {}).get('dialogue',{}) if history else {}
        reply={'answer':'模拟工单已保存：'+result['ticket_id']+'。未联系商家、安排维修或扣减库存。',
               'citations':[],'dialogue':dialogue,'business':{'demo':True,'ticket':result['ticket']},'elapsed_ms':0}
        admin.store.remember(session,SCOPE,'','确认创建模拟工单',reply['answer'],reply)
    return result


class HistoryRestore(BaseModel):
    token: str = Field(min_length=32, max_length=128, pattern=r'^[A-Za-z0-9_-]+$')


@app.post('/api/history/restore')
def restore_history(data: HistoryRestore, request: Request):
    owner = identity(request)
    rate('history-restore:' + owner, 3)
    rate('history-restore-global', 10)
    from history_migration import claim_archive
    try:
        restored = claim_archive(admin.store, data.token, owner)
    except ValueError:
        raise HTTPException(400, RESTORE_FAILURE) from None
    return {'threads': restored['threads'], 'turns': restored['turns']}


@app.get('/api/history')
def history(request: Request, thread: str, model: str="AUTO"):
    owner = identity(request)
    check_model(model)
    import re
    if not re.fullmatch(r'[a-f0-9-]{32,36}', thread):
        raise HTTPException(400, '无效对话编号')
    from pilot_dialogue import SCOPE
    records = admin.store.transcript('pilot:' + owner + ':' + thread, SCOPE)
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


@app.post('/api/images/analyze')
async def analyze_image(request: Request,file: UploadFile=File(...)):
    owner=identity(request)
    from model_config import config,pilot_allowed
    c=config()
    if not pilot_allowed(c) or c['provider']!='deepseek':raise HTTPException(503,'图片功能需要已授权的DeepSeek官方接口')
    rate('image:'+owner,3)
    max_bytes=(3 if cloud_enabled() else 5)*1024*1024
    data=await file.read(max_bytes+1)
    if len(data)>max_bytes:raise HTTPException(413,'图片大小限'+('3MB' if cloud_enabled() else '5MB'))
    model_lease=acquire_model_slot()
    try:
        consume_daily_budget('image')
        from vision import analyze
        import asyncio
        observation=await asyncio.to_thread(analyze,data,c)
        image_id=uuid.uuid4().hex
        with admin.store.connect() as db:
            db.execute('INSERT INTO pilot_images(id,owner,observation) VALUES (?,?,?)',(image_id,owner,json.dumps(observation,ensure_ascii=False)))
        return {'image_id':image_id,'observation':observation,'message':'请核对识别文字；确认后才用于设备判断和RAG检索。原图不保存在服务器。'}
    except HTTPException:raise
    except (ValueError,OSError):raise HTTPException(400,'图片无法读取或识别结果无效，请使用清晰的JPG/PNG/WebP图片')
    except Exception:raise HTTPException(502,'图片识别暂时失败，请稍后重试')
    finally:release_model_slot(model_lease)

@app.get('/api/threads')
def conversation_threads(request:Request):
    from pilot_dialogue import SCOPE
    owner=identity(request)
    return admin.store.conversation_list('pilot:'+owner+':',SCOPE)
