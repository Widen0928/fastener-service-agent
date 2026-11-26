"""A small synthetic retrieval smoke benchmark, not production accuracy."""
import json
import tempfile
from pathlib import Path
from service import Store, ROOT

def evaluate():
    with tempfile.TemporaryDirectory() as tmp:
        s=Store(Path(tmp)/"eval.db")
        results=[]
        for c in json.loads((ROOT/"data/evaluation.json").read_text()):
            hits=s.retrieve(c["question"],c["model"])
            ok=(bool(hits) and c["expected_contains"] in hits[0]["text"]) if c["answerable"] else not hits
            results.append({**c,"passed":ok,"retrieved_ids":[h["id"] for h in hits]})
    report={"scope":"合成故障码与无答案冒烟评测；非独立真实业务测试，不评估 LLM 回答质量", "total":len(results),"passed":sum(r["passed"] for r in results),"results":results}
    out=ROOT/"evaluation_report.json"
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k!='results'},ensure_ascii=False))
    return report
if __name__=='__main__': evaluate()
