from pathlib import Path
import os
from dotenv import load_dotenv
load_dotenv(Path(__file__).with_name(".env"))
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from service import Store, Engine

app=FastAPI(title="设备售后助手",version="1.0.0")
store=Store()
class Question(BaseModel):
    question:str=Field(min_length=1,max_length=2000)
    model:str=Field(min_length=1,max_length=40)
    device_id:str=Field(default="",max_length=80)
    mode:str="demo"
    session_id:str=Field(default="",max_length=80)
@app.get("/")
def index(): return FileResponse(Path(__file__).parent/"static/index.html",headers={"Cache-Control":"no-store"})
@app.get("/api/status")
def status():
    from model_config import config
    c=config()
    docs=store.chunks()
    return {"free_only":c["free_only"],"provider":c["provider"],"local_model":c["local"],"models":sorted(set(d["model"] for d in docs)),"chunks":len(docs),"llm_configured":c["ready"],"model":c["model"]}
@app.post("/api/ask")
def ask(q:Question):
    try:
        history=store.history(q.session_id,q.model,q.device_id) if q.session_id else []
        result=Engine(store).ask(q.question,q.model,q.device_id,q.mode,history)
        result["history_turns"]=len(history)
        import uuid,json
        run_id=uuid.uuid4().hex
        prepare_reviews()
        with store.connect() as c:
            c.execute("INSERT INTO query_runs VALUES (?,?,?,?)",(run_id,q.question,q.model,json.dumps(result,ensure_ascii=False)))
        result["run_id"]=run_id
        if q.session_id: store.remember(q.session_id,q.model,q.device_id,q.question,result["answer"],result)
        return result
    except ValueError as exc: raise HTTPException(400,str(exc))
    except Exception: raise HTTPException(502,"模型服务调用失败，请检查接口地址、模型、余额及网络；不会自动伪造回答")

class RetrievalQuery(BaseModel):
    question:str=Field(min_length=1,max_length=2000)
    model:str=Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    top_k:int=Field(default=3,ge=1,le=8)
    strategy:str=Field(default='tfidf',pattern=r'^(tfidf|vector|hybrid)$')

@app.post("/api/retrieval/test")
def retrieval_test(q:RetrievalQuery):
    """Inspect retrieval without model calls or conversation/ticket writes."""
    import time
    started=time.perf_counter()
    embedder=None
    if q.strategy!='tfidf':
        from retrieval_backends import OllamaEmbeddingProvider
        embedder=OllamaEmbeddingProvider()
    try:hits=store.retrieve(q.question,q.model,q.top_k,strategy=q.strategy,embedder=embedder)
    except (ValueError,RuntimeError) as exc:raise HTTPException(503,'检索实验不可用，请核对本地向量模型配置；原TF-IDF仍可使用。')
    return {"hits":hits,"count":len(hits),"elapsed_ms":round((time.perf_counter()-started)*1000,1),
            "method":q.strategy,"threshold":0.12 if q.strategy=='tfidf' else None,
            "message":"找到候选片段，请检查原文是否真正回答问题。" if hits else "未找到足够相关的资料，请换关键词或导入对应机型资料。",
            "warning":"相似度只用于片段排序，不是答案可信度或维修成功率；此测试不调用模型。"}
@app.get("/api/jobs")
def jobs(): return store.jobs()
@app.post("/api/proposals/{pid}/confirm")
def confirm(pid:str):
    try: return store.confirm(pid)
    except ValueError as exc: raise HTTPException(404,str(exc))
@app.post("/api/documents")
async def upload(model:str=Form("SHARED"),file:UploadFile=File(...)):
    name=Path(file.filename or "document").name
    data=await file.read(5*1024*1024+1)
    if len(data)>5*1024*1024: raise HTTPException(413,"文件大小限 5MB")
    try:
        if name.lower().endswith(".pdf"):
            from pypdf import PdfReader
            import io
            reader=PdfReader(io.BytesIO(data))
            if len(reader.pages)>100: raise ValueError("PDF 页数限 100 页")
            pages=[(i+1,page.extract_text() or "") for i,page in enumerate(reader.pages)]
        elif name.lower().endswith((".txt",".md")): pages=[(1,data.decode("utf-8-sig"))]
        else: raise ValueError("支持 UTF-8 TXT、Markdown、文本 PDF")
        return {"chunks":store.ingest(name,model,pages),"source":name}
    except Exception as exc: raise HTTPException(400,"导入失败："+str(exc)[:200])

@app.get("/api/history")
def history(session:str,model:str,device:str=""):
    return store.history(session,model,device)
@app.get("/api/documents")
def documents():
    groups={}
    for d in store.chunks():
        key=(d["model"],d["source"])
        if key not in groups: groups[key]={"model":d["model"],"source":d["source"],"chunks":0,"characters":0}
        groups[key]["chunks"]+=1
        groups[key]["characters"]+=len(d["text"])
    from knowledge import BY_SOURCE
    for item in groups.values():
        known=BY_SOURCE.get(item["source"])
        if known: item.update({"title":known["title"],"evidence_status":known["evidence_status"]})
    return list(groups.values())
class JobStatus(BaseModel):
    status:str
@app.patch("/api/jobs/{jid}")
def update_job(jid:str,data:JobStatus):
    try: return store.update_job(jid,data.status)
    except ValueError as exc: raise HTTPException(400,str(exc))
@app.get("/api/jobs-export")
def export_jobs():
    import csv,io
    from fastapi.responses import Response
    buf=io.StringIO()
    writer=csv.DictWriter(buf,fieldnames=["id","proposal","device","question","status"])
    writer.writeheader()
    for row in store.jobs():
        writer.writerow({k:("'"+v if isinstance(v,str) and v.startswith(("=","+","-","@")) else v) for k,v in row.items()})
    return Response(content="\ufeff"+buf.getvalue(),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=jobs.csv"})

@app.get("/api/catalog")
def catalog():
    from knowledge import CATALOG,ISSUES
    with store.connect() as c: assets=[dict(r) for r in c.execute("SELECT * FROM devices")]
    return {"profiles":CATALOG,"issues":ISSUES,"assets":assets}
class DiagnosticStart(BaseModel):
    issue_id:str
    device_id:str=""
    session_id:str=Field(min_length=1,max_length=80)
@app.post("/api/diagnostics")
def diagnostic_start(data:DiagnosticStart):
    from knowledge import begin
    try: return begin(store,data.issue_id,data.device_id,data.session_id)
    except ValueError as exc: raise HTTPException(400,str(exc))
class DiagnosticReply(BaseModel):
    session_id:str=Field(min_length=1,max_length=80)
    response:str=Field(min_length=1,max_length=2000)
@app.post("/api/diagnostics/{did}/reply")
def diagnostic_reply(did:str,data:DiagnosticReply):
    from knowledge import advance
    try: return advance(store,did,data.session_id,data.response)
    except ValueError as exc: raise HTTPException(400,str(exc))
@app.get("/api/diagnostics")
def diagnostics(session:str):
    import json
    with store.connect() as c: states=[json.loads(r["state"]) for r in c.execute("SELECT state FROM diagnostics")]
    from knowledge import BY_ID
    return [s for s in states if s["session"]==session and s["issue_id"] in BY_ID]
@app.get("/api/question-bank")
def question_bank():
    import json
    return json.loads((Path(__file__).parent/"data/questions.json").read_text())

@app.get("/api/laifu/original")
def laifu_original():
    return FileResponse(Path(__file__).parent/"data/laifu/徕富产品目录.pdf",media_type="application/pdf")
@app.get("/api/laifu/pages")
def laifu_pages():
    from laifu import PAGES,SERIES,WARNING
    return {"warning":WARNING,"series":SERIES,"pages":[{"page":p["page"],"characters":len(p["text"]),"status":p["status"],"text":p["text"],"low_confidence_lines":sum(l["confidence"]<0.5 for l in p.get("lines",[]))} for p in PAGES]}

def prepare_reviews():
    with store.connect() as c:
        c.execute("CREATE TABLE IF NOT EXISTS query_runs(id TEXT PRIMARY KEY,question TEXT,model TEXT,result TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS feedback(run_id TEXT PRIMARY KEY,rating TEXT,note TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP)")
class Review(BaseModel):
    run_id:str=Field(min_length=1,max_length=80)
    rating:str
    note:str=Field(default="",max_length=2000)
@app.post("/api/feedback")
def feedback(data:Review):
    if data.rating not in ["helpful","incorrect","missing","repair"]: raise HTTPException(400,"无效反馈类型")
    prepare_reviews()
    with store.connect() as c:
        if not c.execute("SELECT id FROM query_runs WHERE id=?",(data.run_id,)).fetchone(): raise HTTPException(404,"原回答不存在")
        c.execute("INSERT INTO feedback(run_id,rating,note) VALUES (?,?,?) ON CONFLICT(run_id) DO UPDATE SET rating=excluded.rating,note=excluded.note,created=CURRENT_TIMESTAMP",(data.run_id,data.rating,data.note))
    if data.rating=="repair":
        from consultation import notify_feedback
        with store.connect() as c:
            question=c.execute("SELECT question FROM query_runs WHERE id=?",(data.run_id,)).fetchone()["question"]
        delivery=notify_feedback(data.run_id,question,data.note)
        message={"sent":"维修反馈已保存，邮件已发送；不代表已安排维修。","not_configured":("维修反馈已保存到服务端；邮箱尚未配置，未发送邮件。" if getattr(store,"backend","sqlite")=="postgres" else "维修反馈已保存到本机；邮箱尚未配置，未发送邮件。"),"failed":"维修反馈已保存，但邮件发送失败，请联系人工。"}[delivery]
        with store.connect() as c:
            c.execute("CREATE TABLE IF NOT EXISTS feedback_delivery(run_id TEXT PRIMARY KEY,status TEXT)")
            c.execute("INSERT OR REPLACE INTO feedback_delivery VALUES (?,?)",(data.run_id,delivery))
        return {"saved":True,"email_status":delivery,"message":message}
    return {"saved":True,"message":"反馈已保存，未经核验不会自动写入知识库"}
@app.get("/api/feedback/export")
def feedback_export():
    import json
    from fastapi.responses import Response
    prepare_reviews()
    with store.connect() as c:
        rows=c.execute("SELECT q.*,f.rating,f.note,f.created FROM query_runs q JOIN feedback f ON q.id=f.run_id ORDER BY f.created DESC").fetchall()
    data=[{**dict(r),"result":json.loads(r["result"])} for r in rows]
    return Response(json.dumps(data,ensure_ascii=False,indent=2),media_type="application/json",headers={"Content-Disposition":"attachment; filename=test-feedback.json"})

@app.get('/api/pilot/export')
def pilot_export():
    """Local admin-only report, never mounted by the customer application."""
    import json
    from fastapi.responses import Response
    prepare_reviews()
    with store.connect() as c:
        exists=c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pilot_runs'").fetchone()
        rows=c.execute('''SELECT p.created,q.id,q.question,q.model,q.result,f.rating,f.note
                          FROM pilot_runs p JOIN query_runs q ON q.id=p.run_id
                          LEFT JOIN feedback f ON f.run_id=q.id ORDER BY p.created DESC''').fetchall() if exists else []
    report=[{**dict(row),'result':json.loads(row['result'])} for row in rows]
    return Response(json.dumps(report,ensure_ascii=False,indent=2),media_type='application/json',
                    headers={'Content-Disposition':'attachment; filename=customer-pilot-report.json'})
@app.get("/api/laifu/search")
def laifu_search(q:str="",series:str=""):
    import re
    from laifu import PAGES,SERIES
    known={s["series"] for s in SERIES}
    if series and series not in known: raise HTTPException(400,"未知系列")
    def belongs(text):
        tokens=re.findall(r"[A-Z]{2,5}(?:-[0-9]+[A-Z]*|-[A-Z]+|[0-9]+)?",text.upper())
        for token in tokens:
            if token.startswith("LFU-") and token.endswith("N"):
                family="LFU-N"
            else: family=re.sub(r"[-]?[0-9].*$","",token)
            if token==series or family==series:return True
        return False
    results=[]
    for page in PAGES:
        if series and not belongs(page["text"]):continue
        if q and q.casefold() not in page["text"].casefold():continue
        offset=page["text"].casefold().find(q.casefold()) if q else 0
        results.append({"page":page["page"],"snippet":page["text"][max(0,offset-80):offset+320],"url":"/api/laifu/original#page="+str(page["page"]),"match_kind":"OCR文字匹配，非人工校对的型号适用性"})
    return {"matches":results,"total":len(results),"warning":"不匹配不代表目录没有该内容；OCR可能错字。表格参数须看原页。"}

@app.get("/api/terminology")
def terminology():
    from enrichment import TERMS
    return TERMS

@app.get("/api/model-health")
def model_health():
    import httpx
    from model_config import config
    c=config()
    if c["provider"]!="ollama":return {"provider":c["provider"],"connected":False,"detail":"此检查仅检测Ollama，不主动请求云服务"}
    try:
        response=httpx.get(c["base"]+"/models",timeout=3)
        response.raise_for_status()
        names=[m["id"] for m in response.json().get("data",[])]
        return {"provider":"ollama","connected":True,"model_available":c["model"] in names,"model":c["model"],"free_only":c["free_only"]}
    except Exception:return {"provider":"ollama","connected":False,"model_available":False,"model":c["model"],"detail":"Ollama未启动、模型未下载或地址不可达"}

class Consultation(BaseModel):
    question:str=Field(min_length=1,max_length=2000)
    session_id:str=Field(min_length=1,max_length=80)
    business_mode:str|None=Field(default=None,pattern=r'^(model|guided_demo)$')

@app.post('/api/consult')
def consult(data:Consultation):
    from pilot_dialogue import plan,active_history
    from consultation import handoff
    import uuid,json
    scope='CONSULTATION'
    history=active_history(data.question,store.history(data.session_id,scope,''))
    dialogue=plan(data.question,history)
    from business_agent import business_request,sync_context,run_business_agent
    from pilot_dialogue import DEVICE_SWITCH_MARKERS
    business=business_request(data.question,dialogue,history)
    business_owner='local:'+data.session_id.split(':',1)[0]
    if not business and (dialogue.get('facts',{}).get('business_context') or any(w in data.question for w in DEVICE_SWITCH_MARKERS)):
        sync_context(store,business_owner,data.session_id,dialogue,data.question)
    answer=handoff(data.question)
    if dialogue['intent']=='wiring':
        from repair_policy import wiring_reply
        result=wiring_reply(dialogue)
    elif business and dialogue['intent']!='out_of_scope':
        dialogue['intent']='business'
        try:result=run_business_agent(data.question,history,dialogue,store,business_owner,data.session_id,mode=data.business_mode)
        except ValueError as exc:raise HTTPException(400,str(exc))
        except Exception:raise HTTPException(502,'模拟业务工具暂未完成，请稍后重试；没有自动创建工单。')
    elif dialogue['intent'] in ['general','purchase'] and not answer:
        from consultation import general_chat
        try:result=general_chat(data.question,history,dialogue)
        except Exception:raise HTTPException(502,'模型咨询暂时失败，请稍后重试。')
    elif answer or dialogue.get('clarification'):
        result={'answer':answer or dialogue['clarification'],'citations':[],'trace':[],'mode':'consultation','proposal':None}
    else:
        effective=data.question+('；客户提供型号：'+dialogue['device_hint'] if dialogue.get('device_hint') else '')
        try:result=Engine(store).ask(effective,dialogue['resolved_model'],mode='rag',history=history,dialogue=dialogue)
        except Exception:raise HTTPException(502,'模型咨询暂时失败，请重试或提交维修反馈。')
    from consultation import offer_handoff
    offer_handoff(result,dialogue)
    if answer:
        from repair_policy import human_contact,repair_summary
        result['handoff']=human_contact('客户请求联系商家人工售后。',repair_summary(dialogue,data.question))
    result.update(dialogue=dialogue,run_id=uuid.uuid4().hex)
    prepare_reviews()
    with store.connect() as c:c.execute('INSERT INTO query_runs VALUES (?,?,?,?)',(result['run_id'],data.question,scope,json.dumps(result,ensure_ascii=False)))
    store.remember(data.session_id,scope,'',data.question,result['answer'],result)
    return result


class LocalBusinessConfirmation(BaseModel):
    session_id:str=Field(min_length=1,max_length=80)
    draft_id:str=Field(pattern=r'^[a-f0-9]{32}$')
    context_token:str=Field(pattern=r'^[a-f0-9]{32}$')
    confirmed:bool=Field(default=False,strict=True)


@app.post('/api/consult/business/confirm')
def confirm_local_business(data:LocalBusinessConfirmation):
    from business_tools import BusinessTools
    owner='local:'+data.session_id.split(':',1)[0]
    result=BusinessTools(store).confirm_service_ticket(owner,data.session_id,data.draft_id,data.context_token,data.confirmed)
    if result['status']!='created':raise HTTPException(404 if result['status']=='not_found' else 409,result.get('message','草稿暂不可确认'))
    return result

@app.get('/api/consult/threads')
def consultation_threads(owner:str):
    import uuid
    try:uuid.UUID(owner)
    except ValueError:raise HTTPException(400,'无效浏览器编号')
    return store.conversation_list(owner+':','CONSULTATION')

@app.get('/api/consult/history')
def consultation_history(owner:str,thread:str):
    import uuid
    try:uuid.UUID(owner);uuid.UUID(thread)
    except ValueError:raise HTTPException(400,'无效对话编号')
    return store.transcript(owner+':'+thread,'CONSULTATION')
