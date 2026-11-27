"""Official album discovery records. Titles are not treated as article bodies."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parent
ARTICLES=json.loads((ROOT/'data/laifu/wechat_articles.json').read_text())
BY_SOURCE={'wechat-index:'+a['id']:a for a in ARTICLES}

def install(store):
    signature=hashlib.sha256((ROOT/'data/laifu/wechat_articles.json').read_bytes()).hexdigest()
    version='wechat-index:'+signature
    with store.connect() as c:
        if c.execute('SELECT 1 FROM kb_versions WHERE version=?',(version,)).fetchone():return
        c.execute("DELETE FROM chunks WHERE source LIKE 'wechat-index:%'")
    for source,item in BY_SOURCE.items():
        text='徕富机械公众号《徕富售后》文章索引：'+item['title']+'。已核对专辑目录和原文链接，正文尚未取得，不能根据标题推断故障原因、油品、参数或操作步骤。可打开原文阅读；本记录不是文章正文。'
        for model in ['PRESS','LAIFU-CATALOG']:store.ingest(source,model,[(1,text)])
    with store.connect() as c:c.execute('INSERT INTO kb_versions VALUES (?)',(version,))

def decorate(hit):
    a=BY_SOURCE.get(hit['source'])
    if not a:return hit
    return {**hit,'title':'徕富官方文章索引：'+a['title'],'knowledge_kind':'official_article_index_only',
            'source_url':a['url'],'evidence_status':'仅核对官方专辑目录，未读取正文，不能作为维修操作依据',
            'scope':'徕富机械公众号；具体机型适用性待正文核对'}
