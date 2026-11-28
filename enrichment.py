import json,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parent
WEB=json.loads((ROOT/"data/official_web.json").read_text())+json.loads((ROOT/"data/press_references.json").read_text())+json.loads((ROOT/"data/laifu/official_catalogues.json").read_text())
TERMS=json.loads((ROOT/"data/terminology.json").read_text())
BY_SOURCE={"website:"+x["id"]:x for x in WEB}
BY_SOURCE.update({"term:"+str(i):t for i,t in enumerate(TERMS)})
def install(store):
    signature=hashlib.sha256((ROOT/"data/official_web.json").read_bytes()+(ROOT/"data/terminology.json").read_bytes()+(ROOT/"data/press_references.json").read_bytes()+(ROOT/"data/laifu/official_catalogues.json").read_bytes()).hexdigest()
    version="enrichment:"+signature
    with store.connect() as c:
        if c.execute("SELECT version FROM kb_versions WHERE version=?",(version,)).fetchone():return
        c.execute("DELETE FROM chunks WHERE source LIKE 'website:%' OR source LIKE 'term:%'")
    for x in WEB:
        for model in x["models"]:store.ingest("website:"+x["id"],model,[(x.get("pdf_page",1),x["title"]+"。"+x["text"])])
    for i,t in enumerate(TERMS):
        for model in ["PRESS","LAIFU-CATALOG","COLD-HEADING","FLAT-ROLLING","NUT-TAPPING","CNC-LATHE"]:
            store.ingest("term:"+str(i),model,[(t["pdf_page"] or 1,t["term"]+"（"+"、".join(t["aliases"])+"）："+t["definition"]+"【"+t["status"]+"】")])
    with store.connect() as c:c.execute("INSERT INTO kb_versions VALUES (?)",(version,))
def decorate(hit):
    x=BY_SOURCE.get(hit["source"])
    if not x:return hit
    if hit["source"].startswith("website:"):
        return {**hit,"title":x["title"],"source_url":x["url"],"knowledge_kind":x["kind"],"evidence_status":x.get("evidence_status") or ("其他厂商资料，必须核对品牌与适用工艺" if x["kind"]!="official_website_summary" else "官网说明摘要，不包含未公开的维修参数"),"scope":x["scope"],"accessed":x["checked"],"brand":x.get("brand",""),"page_type":x.get("page_type","网页"),"diagnostic_questions":x.get("diagnostic_questions",[])}
    return {**hit,"title":x["term"],"source_url":("/api/laifu/original#page="+str(x["pdf_page"])) if x["pdf_page"] else "","knowledge_kind":"editorial_definition","evidence_status":x["status"],"scope":"术语解释，非现场检修指令"}
