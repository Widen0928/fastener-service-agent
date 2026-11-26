import json,tempfile
from pathlib import Path
from service import Store,ROOT
with tempfile.TemporaryDirectory() as tmp:
    s=Store(Path(tmp)/'eval.db')
    results=[]
    for q in json.loads((ROOT/'data/questions.json').read_text()):
        hits=s.retrieve(q['question'],q['model'])
        results.append({**q,'hit_at_3':q['expected_issue'] in [h.get('issue_id') for h in hits], 'retrieved':[h.get('issue_id',h['id']) for h in hits]})
report={'scope':'由知识条目派生的开发练习集，非独立留出测试；只测检索不测诊断或 LLM','total':len(results),'hit_at_3':sum(x['hit_at_3'] for x in results),'results':results}
(ROOT/'knowledge_eval_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
print({k:v for k,v in report.items() if k!='results'})
