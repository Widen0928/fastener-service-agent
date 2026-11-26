"""Full-document local OCR import with original PDF citations."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parent
SOURCE="俫富产品目录.pdf"
PAGES=json.loads((ROOT/"data/laifu/pages.json").read_text())
SERIES=json.loads((ROOT/"data/laifu/series.json").read_text())
WARNING="用户提供的产品目录扫描件 OCR；未逐字校对，参数表行列可能错位，数字与型号须核对原页；不是维修手册"

def install(store):
    digest=hashlib.sha256((ROOT/"data/laifu/pages.json").read_bytes()+(ROOT/"data/laifu/series.json").read_bytes()).hexdigest()
    with store.connect() as c:
        c.execute("CREATE TABLE IF NOT EXISTS document_imports(id TEXT PRIMARY KEY,digest TEXT,pages INTEGER,characters INTEGER,chunks INTEGER)")
        old=c.execute("SELECT digest FROM document_imports WHERE id='laifu' ").fetchone()
    if old and old["digest"]==digest: return
    count=store.ingest(SOURCE,"LAIFU-CATALOG",[(p["page"],p["text"]) for p in PAGES])
    store.ingest("俫富系列目录（人工核对）","LAIFU-CATALOG",[(2,"俫富冲床系列目录（对照原PDF第2页核对）："+"；".join(x["series"]+"："+x["name"] for x in SERIES))])
    with store.connect() as c:
        c.execute("INSERT OR REPLACE INTO document_imports VALUES (?,?,?,?,?)",("laifu",digest,len(PAGES),sum(len(p["text"]) for p in PAGES),count))
        c.execute("INSERT OR IGNORE INTO devices VALUES (?,?,?)",("LAIFU-DEMO","LAIFU-CATALOG","产品目录查询，不代表真实资产"))

def decorate(hit):
    if hit["source"]=="俫富系列目录（人工核对）":
        return {**hit,"source_url":"/api/laifu/original#page=2","knowledge_kind":"user_catalog_verified_index","evidence_status":"系列名称已对照PDF第2页核对；不包含设备维修步骤","scope":"用户提供的产品目录"}
    if hit["source"]!=SOURCE:return hit
    return {**hit,"source_url":"/api/laifu/original#page="+str(hit["page"]),"knowledge_kind":"user_catalog_ocr","evidence_status":WARNING,"scope":"俫富产品样本；PDF物理页码，跨页样本含左右印刷页","title":"俫富目录第 "+str(hit["page"])+" 页"}
