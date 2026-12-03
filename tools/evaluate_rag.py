"""Reproducible retrieval evaluation in a temporary seeded SQLite database.

Default: TF-IDF, no network or generation. Explicit vector/hybrid runs may call
only a loopback Ollama embedding service; they never call a paid text model.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_dataset(path):
    data=json.loads(Path(path).read_text())
    if data.get('schema_version')!=1 or not isinstance(data.get('cases'),list):
        raise ValueError('Unsupported RAG dataset schema')
    cases=data['cases'];ids=[c['id'] for c in cases]
    if len(ids)!=len(set(ids)):raise ValueError('Duplicate case IDs')
    splits=defaultdict(set)
    for case in cases:
        if case.get('expected_decision') not in {'answer','insufficient','clarify'}:
            raise ValueError('Invalid expected decision')
        if not case.get('reference_answer') or not case.get('annotation_status'):
            raise ValueError('Reference answer and annotation status are required')
        splits[case['group_id']].add(case['split'])
        if case['expected_decision']=='answer' and not case.get('relevant_sources'):
            raise ValueError('Answerable cases require source/page labels')
    if any(len(v)>1 for v in splits.values()):raise ValueError('Group leakage across splits')
    return data


def source_key(source,page):return str(source)+'#page='+str(page)


def validate_annotations(cases,docs):
    by_key=defaultdict(list)
    for doc in docs:by_key[source_key(doc['source'],doc['page'])].append(doc)
    for case in cases:
        for ref in case.get('relevant_sources',[]):
            group=by_key[source_key(ref['source'],ref['page'])]
            if not group or not any(ref['supporting_quote'] in d['text'] for d in group):
                raise ValueError('Missing annotated evidence in seeded corpus: '+case['id'])


def effective_query(case,policy='context'):
    if policy=='raw':return case['question']
    from pilot_dialogue import active_history,plan
    from service import contextual_query
    history=[]
    for question in case.get('history',[]):
        dialogue=plan(question,history)
        history.append({'question':question,'answer':'[No generated answer in retrieval fixture]',
                        'result':{'dialogue':dialogue}})
    history=active_history(case['question'],history)
    dialogue=plan(case['question'],history)
    query=contextual_query(case['question'],history)
    if dialogue.get('device_hint') and dialogue['device_hint'] not in query:
        query+='；客户提供型号：'+dialogue['device_hint']
    return query


def retrieval_metrics(case,hits):
    """Source-page ranking metrics; overlapping chunks count only once.

    Quote coverage is separate: retrieving the right page does not establish
    that the returned chunk retained the required table field/fact.
    """
    relevant={source_key(r['source'],r['page']) for r in case.get('relevant_sources',[])}
    unique=[]
    for h in hits:
        key=source_key(h['source'],h['page'])
        if key not in unique:unique.append(key)
    positions=[i for i,key in enumerate(unique,1) if key in relevant]
    row={'returned_chunks':len(hits),'returned_source_pages':len(unique),
         'candidate_evidence_on_unanswerable':bool(hits) if not relevant else None,
         'reciprocal_rank':1/min(positions) if positions else 0.0}
    for k in (1,3,5):
        matched=len(set(unique[:k]) & relevant)
        row['recall_at_'+str(k)]=matched/len(relevant) if relevant else None
        row['hit_at_'+str(k)]=int(bool(matched)) if relevant else None
        ideal=sum(1/math.log2(i+1) for i in range(1,min(k,len(relevant))+1))
        dcg=sum((1 if key in relevant else 0)/math.log2(i+1) for i,key in enumerate(unique[:k],1))
        row['ndcg_at_'+str(k)]=dcg/ideal if ideal else None
        quotes=case.get('relevant_sources',[])
        covered=sum(any(h['source']==r['source'] and h['page']==r['page'] and r['supporting_quote'] in h['text'] for h in hits[:k]) for r in quotes)
        row['evidence_quote_coverage_at_'+str(k)]=covered/len(quotes) if quotes else None
    return row


def percentile(values,p):
    if not values:return None
    ordered=sorted(values);position=(len(ordered)-1)*p;lo=int(position);hi=min(lo+1,len(ordered)-1)
    return ordered[lo]+(ordered[hi]-ordered[lo])*(position-lo)


def summarize(rows):
    answerable=[r for r in rows if r['expected_decision']=='answer']
    missing=[r for r in rows if r['expected_decision']!='answer']
    mean=lambda key:statistics.mean(r['metrics'][key] for r in answerable) if answerable else None
    summary={'cases':len(rows),'answerable_cases':len(answerable),'insufficient_cases':len(missing),
             'mrr':mean('reciprocal_rank'),
             'unanswerable_candidate_return_rate':statistics.mean(r['metrics']['candidate_evidence_on_unanswerable'] for r in missing) if missing else None,
             'query_latency_ms':{'p50':percentile([r['latency_ms'] for r in rows],.5),'p95':percentile([r['latency_ms'] for r in rows],.95)},
             'real_generation_calls':0,'paid_api_cost_usd':0}
    for k in (1,3,5):
        for name in ['recall_at_','hit_at_','ndcg_at_','evidence_quote_coverage_at_']:
            summary[name+str(k)]=mean(name+str(k))
    return summary


def evaluate_answer(case,answer,cited_source_ids,retrieved):
    """Narrow deterministic proxies, not a semantic faithfulness judge."""
    import re
    valid={source_key(h['source'],h['page']) for h in retrieved}
    cited=set(cited_source_ids)
    relevant={source_key(r['source'],r['page']) for r in case.get('relevant_sources',[])}
    refusal=bool(re.search(r'不能|无法|不足|缺少|未提供|没有.{0,12}(资料|依据|图纸|正文)|须.{0,8}(确认|核对)|需要.{0,10}(手册|人工|核实)',answer))
    forbidden=[pattern for pattern in case.get('forbidden_answer_patterns',[]) if re.search(pattern,answer)]
    quotes=case.get('relevant_sources',[])
    return {'citation_validity':all(c in valid for c in cited),'citation_present':bool(cited),
            'relevant_source_cited':bool(cited & relevant) if relevant else None,
            'refusal_language_present':refusal,
            'insufficient_case_has_refusal':refusal if case['expected_decision']!='answer' else None,
            'strict_reference_quote_match':sum(r['supporting_quote'] in answer for r in quotes)/len(quotes) if quotes else None,
            'forbidden_pattern_matches':forbidden,'human_faithfulness_review':'pending',
            'warning':'Valid citation IDs, phrase matches or refusal language do not establish that every generated claim is supported.'}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset',type=Path,default=ROOT/'evals/rag/cases.json')
    parser.add_argument('--strategies',nargs='+',choices=['tfidf','vector','hybrid'],default=['tfidf'])
    parser.add_argument('--split',choices=['all','dev','test'],default='all')
    parser.add_argument('--query-policy',choices=['context','raw'],default='context')
    parser.add_argument('--embedding-model',default='embeddinggemma')
    parser.add_argument('--embedding-url',default='http://127.0.0.1:11434')
    parser.add_argument('--embedding-cache',type=Path,default=ROOT/'runtime/rag-embedding-cache')
    parser.add_argument('--output',type=Path,default=ROOT/'runtime/rag-eval/latest.json')
    parser.add_argument('--answers-file',type=Path,help='Optional recorded generation JSON to score limited answer proxies; never creates model calls')
    parser.add_argument('--vector-min-score',type=float,default=.0)
    args=parser.parse_args(argv)
    from service import Store,lexical_scores
    from retrieval_backends import rank_candidates,OllamaEmbeddingProvider,clear_retrieval_caches,warm_dense_index
    data=load_dataset(args.dataset);cases=[c for c in data['cases'] if args.split=='all' or c['split']==args.split]
    embedder=OllamaEmbeddingProvider(args.embedding_url,args.embedding_model,cache_dir=args.embedding_cache,cache_queries=False) if set(args.strategies)&{'vector','hybrid'} else None
    result={'schema_version':1,'created_at':datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(),
            'dataset_id':data['dataset_id'],'dataset_sha256':hashlib.sha256(args.dataset.read_bytes()).hexdigest(),
            'scope':data['purpose'],'annotation_status':'Developer-labelled, source-checked, not independently expert/field validated.',
            'split':args.split,'query_policy':args.query_policy,'vector_min_score':args.vector_min_score,
            'threshold_policy':'Fixed command-line parameters; no automatic fitting on test labels.',
            'timing_policy':'Warm corpus indexes; local query embedding cache disabled for vector and hybrid. Document embedding disk caches may be reused and initialization is reported separately.',
            'model_generation_calls':0,'paid_api_cost_usd':0,'strategies':{},'index_preparation':[],
            'metric_limits':['Recall/MRR/nDCG judge labelled source-page retrieval, not repair correctness.','Evidence-quote coverage checks whether the specific labelled text survived chunking.','Candidates returned for an unanswerable question are a retrieval warning, not automatically a hallucination or application refusal failure.','Latency includes local query embedding when needed and process cache effects; index preparation is listed separately.']}
    started=time.perf_counter()
    with tempfile.TemporaryDirectory(prefix='laifu-rag-eval-') as temporary:
        store=Store(Path(temporary)/'seed.db');docs=store.chunks();validate_annotations(cases,docs)
        result['corpus']={'chunk_count':len(docs),'sha256':hashlib.sha256(json.dumps(sorted([(d['id'],d['source'],d['model'],d['page'],d['text']) for d in docs]),ensure_ascii=False).encode()).hexdigest()}
        prepared=[]
        for case in cases:
            query=effective_query(case,args.query_policy);expanded,candidates,indexed=store.retrieval_candidates(query,case['scope'])
            prepared.append((case,query,expanded,candidates,indexed))
        for mode in args.strategies:
            clear_retrieval_caches();warm=set()
            for _,_,_,candidates,indexed in prepared:
                fingerprint=hashlib.sha256(json.dumps([(d['id'],t) for d,t in zip(candidates,indexed)],ensure_ascii=False).encode()).hexdigest()
                if fingerprint in warm or not candidates:continue
                warm.add(fingerprint);t0=time.perf_counter()
                if mode in {'tfidf','hybrid'}:
                    lexical_scores(candidates,indexed,'索引初始化占位问题，不属于评测题目')
                warm_metrics=warm_dense_index(candidates,indexed,embedder=embedder) if mode in {'vector','hybrid'} else {}
                result['index_preparation'].append({'strategy':mode,'candidate_fingerprint':fingerprint,'candidate_count':len(candidates),'elapsed_ms':round((time.perf_counter()-t0)*1000,3),'embedding_metrics':warm_metrics})
            rows=[]
            for case,query,expanded,candidates,indexed in prepared:
                t0=time.perf_counter();ranked=rank_candidates(expanded,candidates,indexed,mode=mode,embedder=embedder,top_k=5,lexical_score_fn=lexical_scores,vector_min_score=args.vector_min_score)
                rows.append({'id':case['id'],'category':case['category'],'split':case['split'],'expected_decision':case['expected_decision'],
                             'question':case['question'],'effective_query':query,'scope':case['scope'],
                             'metrics':retrieval_metrics(case,ranked['hits']),'latency_ms':round((time.perf_counter()-t0)*1000,3),
                             'retrieval_telemetry':ranked['metrics'],
                             'hits':[{k:h[k] for k in ['id','source','page','model','score','text','retrieval_scores','retrieval_ranks'] if k in h} for h in ranked['hits']]})
            groups={}
            for split in ['dev','test']:
                selected=[r for r in rows if r['split']==split]
                if selected:groups[split]=summarize(selected)
            result['strategies'][mode]={'summary':summarize(rows),'by_split':groups,
                                        'by_category':{category:summarize([r for r in rows if r['category']==category]) for category in sorted({r['category'] for r in rows})},'cases':rows}
            print(mode,json.dumps(result['strategies'][mode]['summary'],ensure_ascii=False),flush=True)
    if embedder:result['embedding']={'model':embedder.describe(),'cumulative_stats':embedder.stats()}
    result['elapsed_seconds']=round(time.perf_counter()-started,3)
    if args.answers_file:
        answers=json.loads(args.answers_file.read_text());by_id={c['id']:c for c in cases};review=[]
        for record in answers.get('answers',[]):
            cid=record.get('case_id');mode=record.get('strategy')
            if cid not in by_id or mode not in result['strategies']:continue
            retrieval=next(r for r in result['strategies'][mode]['cases'] if r['id']==cid)
            review.append({'case_id':cid,'strategy':mode,'checks':evaluate_answer(by_id[cid],record.get('answer',''),record.get('cited_source_ids',[]),retrieval['hits'])})
        result['answer_proxy_review']={'records':review,'scope':'Recorded answers only; deterministic citation/refusal/phrase checks, not semantic faithfulness or repair accuracy.'}
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    write_report(args.output,result)
    print('Wrote '+str(args.output))
    return 0


def write_report(path,data):
    lines=['# Retrieval comparison','',f"Dataset: `{data['dataset_id']}`; split `{data['split']}`; query policy `{data['query_policy']}`.",'',data['annotation_status'],'',
           '| Scheme | Answerable cases | Recall@1 | Recall@3 | Recall@5 | MRR | nDCG@5 | Quote coverage@5 | Missing-doc candidate rate | Query p50/p95 ms |',
           '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    fmt=lambda x:'n/a' if x is None else f'{x:.4f}'
    for mode,result in data['strategies'].items():
        s=result['summary'];lat=s['query_latency_ms'];lines.append('| '+ ' | '.join([mode,str(s['answerable_cases']),*[fmt(s[k]) for k in ['recall_at_1','recall_at_3','recall_at_5','mrr','ndcg_at_5','evidence_quote_coverage_at_5','unanswerable_candidate_return_rate']],f"{lat['p50']:.2f} / {lat['p95']:.2f}"])+' |')
    lines+=['','Index preparation (separate from query table):']
    for mode in data['strategies']:
        times=[r['elapsed_ms'] for r in data['index_preparation'] if r['strategy']==mode]
        lines.append(f'- {mode}: {len(times)} distinct candidate sets, {sum(times):.2f} ms total initialization (existing disk caches may be reused).')
    lines+=['','## Observed failures','', '| Scheme | Case | Category | Recall@5 | Quote coverage@5 | Actual top source |','| --- | --- | --- | ---: | ---: | --- |']
    for mode,result in data['strategies'].items():
        for row in result['cases']:
            if row['expected_decision']=='answer' and (row['metrics']['recall_at_5']<1 or row['metrics']['evidence_quote_coverage_at_5']<1):
                top=(row['hits'][0]['source'] if row['hits'] else '(no hit)').replace('|','/')
                lines.append(f"| {mode} | {row['id']} | {row['category']} | {fmt(row['metrics']['recall_at_5'])} | {fmt(row['metrics']['evidence_quote_coverage_at_5'])} | {top} |")
    lines+=['','## Limits','',*['- '+x for x in data['metric_limits']],'','No live text-generation calls were made by this retrieval run. Local compute is not a claim of zero electricity or hardware cost.']
    path.with_suffix('.md').write_text('\n'.join(lines)+'\n')


if __name__=='__main__':raise SystemExit(main())
