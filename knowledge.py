"""Curated public-source summaries and deterministic diagnostic workflow."""
import json
import uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parent
CATALOG=json.loads((ROOT/"data/catalog.json").read_text())+[{"model":"LAIFU-CATALOG","name":"徕富冲床 · 全本产品目录","scope":"用户提供的扫描产品目录，非维修手册","url":"/api/laifu/original"}]
ISSUES=json.loads((ROOT/"data/issues.json").read_text())
BY_ID={i["id"]:i for i in ISSUES}
BY_SOURCE={"official:"+i["id"]:i for i in ISSUES}

def install(store):
    with store.connect() as c:
        c.execute("CREATE TABLE IF NOT EXISTS kb_versions(version TEXT PRIMARY KEY)")
        c.execute("CREATE TABLE IF NOT EXISTS diagnostics(id TEXT PRIMARY KEY,state TEXT)")
        installed=c.execute("SELECT version FROM kb_versions WHERE version='fastener-production-v1'").fetchone()
    if installed: return
    with store.connect() as c:
        c.execute("DELETE FROM chunks WHERE source LIKE 'official:%'")
    for issue in ISSUES:
        text="【"+issue["evidence_status"]+"】"+issue["title"]+"。相关问法："+"、".join(issue["aliases"])+"。"+issue["summary"]+"\n"+"\n".join(issue["steps"])
        store.ingest("official:"+issue["id"],issue["model"],[(1,text)])
    with store.connect() as c:
        for index, profile in enumerate(CATALOG,1):
            for n in range(1,5):
                c.execute("INSERT OR IGNORE INTO devices VALUES (?,?,?)",(f"LF-{index:02d}-{n:02d}",profile["model"],"演示资产；真实保修待核验"))
        c.execute("INSERT OR IGNORE INTO kb_versions VALUES ('fastener-production-v1')")

def decorate(hit):
    i=BY_SOURCE.get(hit["source"])
    return {**hit,**({"issue_id":i["id"],"source_url":i["source_url"],"title":i["title"],"scope":i["scope"],"accessed":i["source_date"],"knowledge_kind":i["kind"],"evidence_status":i["evidence_status"]} if i else {})}

def save(store,state):
    with store.connect() as c:
        c.execute("INSERT OR REPLACE INTO diagnostics VALUES (?,?)",(state["id"],json.dumps(state,ensure_ascii=False)))
    return state

def begin(store,issue_id,device,session):
    issue=BY_ID.get(issue_id)
    if not issue: raise ValueError("未知诊断主题")
    if device:
        dev=store.device(device)
        if "error" in dev or dev["model"]!=issue["model"]: raise ValueError("请选择与主题匹配的设备编号")
    return save(store,{"id":uuid.uuid4().hex,"session":session,"issue_id":issue_id,"model":issue["model"],"device":device,
        "knowledge_kind":issue["kind"],"evidence_status":issue["evidence_status"],"title":issue["title"],"status":"collecting","question_index":0,"step_index":0,
        "prompt":issue["questions"][0],"answers":[],"checks":[],"source_url":issue["source_url"],"scope":issue["scope"]})

def advance(store,diagnostic_id,session,response):
    with store.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT state FROM diagnostics WHERE id=?",(diagnostic_id,)).fetchone()
        if not row: raise ValueError("诊断记录不存在")
        state=json.loads(row["state"])
        if state["session"]!=session: raise ValueError("诊断不属于当前会话")
        if state["status"] in ["resolved","escalated"]: return state
        if state["issue_id"] not in BY_ID: raise ValueError("旧领域诊断已归档，请新建工业设备诊断")
        issue=BY_ID[state["issue_id"]]
        if response=="转人工":
            state["status"]="escalated"
        elif state["status"]=="collecting":
            state["answers"].append({"question":state["prompt"],"answer":response})
            state["question_index"]+=1
            if state["question_index"]<len(issue["questions"]): state["prompt"]=issue["questions"][state["question_index"]]
            else:
                state["status"]="checking"
                state["prompt"]=issue["steps"][0]
        else:
            if response not in ["已解决","仍未解决"]: raise ValueError("请选择已解决、仍未解决或转人工")
            state["checks"].append({"step":state["prompt"],"result":response})
            if response=="已解决": state["status"]="resolved"
            else:
                state["step_index"]+=1
                if state["step_index"]>=len(issue["steps"]): state["status"]="escalated"
                else: state["prompt"]=issue["steps"][state["step_index"]]
        if state["status"] in ["resolved","escalated"]:
            state["prompt"]="问题已解决。" if state["status"]=="resolved" else "已转入本地人工接手队列；尚未联系真实厂商。"
            state["summary"]={"device":state["device"],"model":state["model"],"issue":state["title"],"evidence_status":state["evidence_status"],"collected":state["answers"],"attempted":state["checks"],"source":state["source_url"],"outcome":state["status"]}
        c.execute("UPDATE diagnostics SET state=? WHERE id=?",(json.dumps(state,ensure_ascii=False),diagnostic_id))
    return state
