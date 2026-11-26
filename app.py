"""基础教学版：检索、证据回答、工具执行。所有设备资料均为虚构。"""
import argparse
import json
import sqlite3
from pathlib import Path
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

ROOT = Path(__file__).resolve().parent

class Assistant:
    def __init__(self, db=":memory:"):
        self.docs = json.loads((ROOT / "data/manuals.json").read_text())
        # 中文使用字符 n-gram，无需分词服务；这是词法检索，不是语义向量模型。
        self.vectorizer = TfidfVectorizer(analyzer="char", ngram_range=(2, 3))
        self.matrix = self.vectorizer.fit_transform([d["text"] for d in self.docs])
        self.db = sqlite3.connect(db)
        self.db.execute("CREATE TABLE IF NOT EXISTS tickets (request_id TEXT PRIMARY KEY, model TEXT, question TEXT)")

    def retrieve(self, question, model, top_k=2):
        scores = cosine_similarity(self.vectorizer.transform([question]), self.matrix)[0]
        # 型号是硬过滤条件，避免同名故障码跨型号串答案。
        hits = [(float(scores[i]), d) for i, d in enumerate(self.docs)
                if d["model"] == model and scores[i] >= 0.12]
        return sorted(hits, key=lambda x: x[0], reverse=True)[:top_k]

    def run(self, question, model, create_ticket=False, confirmed=False, request_id=None):
        trace = [{"step": "retrieve", "model": model}]
        hits = self.retrieve(question, model)
        if not hits:
            return {"answer": "资料不足，无法确认，请联系人工售后。", "citations": [], "trace": trace}
        # 离线基线直接抽取证据，没有调用 LLM，避免把演示误称为生成式 RAG。
        citations = [{"id": d["id"], "title": d["title"], "section": d["section"],
                      "score": round(score, 3)} for score, d in hits]
        answer = "\n".join(d["text"] for _, d in hits)
        result = {"answer": answer, "citations": citations, "trace": trace}
        if create_ticket:
            if not confirmed:
                result["ticket_status"] = "awaiting_confirmation"
            elif not request_id:
                raise ValueError("创建工单需要 request_id，以防重复提交")
            else:
                # request_id 唯一约束保证相同请求只创建一张工单。
                existing = self.db.execute("SELECT model, question FROM tickets WHERE request_id=?", (request_id,)).fetchone()
                if existing and existing != (model, question):
                    raise ValueError("request_id 已用于其他请求")
                self.db.execute("INSERT OR IGNORE INTO tickets VALUES (?, ?, ?)", (request_id, model, question))
                self.db.commit()
                result["ticket_status"] = "existing" if existing else "created"
                trace.append({"step": "create_ticket", "request_id": request_id})
        return result

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("question")
    parser.add_argument("--model", default="P100")
    parser.add_argument("--ticket", action="store_true")
    parser.add_argument("--confirm", action="store_true")
    parser.add_argument("--request-id")
    args = parser.parse_args()
    bot = Assistant(str(ROOT / "tickets.db"))
    print(json.dumps(bot.run(args.question, args.model, args.ticket, args.confirm, args.request_id), ensure_ascii=False, indent=2))
