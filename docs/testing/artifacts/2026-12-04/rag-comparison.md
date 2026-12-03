# Retrieval comparison

Dataset: `laifu-rag-development-150-v1`; split `all`; query policy `context`.

Developer-labelled, source-checked, not independently expert/field validated.

| Scheme | Answerable cases | Recall@1 | Recall@3 | Recall@5 | MRR | nDCG@5 | Quote coverage@5 | Missing-doc candidate rate | Query p50/p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| tfidf | 120 | 0.7667 | 0.8083 | 0.8167 | 0.7854 | 0.7933 | 0.8167 | 0.8333 | 1.46 / 1.61 |
| vector | 120 | 0.8500 | 0.9083 | 0.9167 | 0.8785 | 0.8882 | 0.9167 | 0.9333 | 13.10 / 17.27 |
| hybrid | 120 | 0.8167 | 0.8917 | 0.9083 | 0.8542 | 0.8679 | 0.9083 | 0.9333 | 13.82 / 16.05 |

Index preparation (separate from query table):
- tfidf: 12 distinct candidate sets, 75.38 ms total initialization (existing disk caches may be reused).
- vector: 12 distinct candidate sets, 90.76 ms total initialization (existing disk caches may be reused).
- hybrid: 12 distinct candidate sets, 13.28 ms total initialization (existing disk caches may be reused).

## Observed failures

| Scheme | Case | Category | Recall@5 | Quote coverage@5 | Actual top source |
| --- | --- | --- | ---: | ---: | --- |
| tfidf | rag-001 | model_alias | 0.0000 | 0.0000 | website:laifu-book-lfu |
| tfidf | rag-002 | model_alias | 0.0000 | 0.0000 | 徕富产品目录.pdf |
| tfidf | rag-004 | model_alias | 0.0000 | 0.0000 | website:laifu-book-lfn |
| tfidf | rag-006 | model_alias | 0.0000 | 0.0000 | 徕富产品目录.pdf |
| tfidf | rag-008 | model_alias | 0.0000 | 0.0000 | website:laifu-book-lfs2 |
| tfidf | rag-011 | model_alias | 0.0000 | 0.0000 | (no hit) |
| tfidf | rag-012 | model_alias | 0.0000 | 0.0000 | website:laifu-book-gph |
| tfidf | rag-013 | model_alias | 0.0000 | 0.0000 | website:laifu-book-gph |
| tfidf | rag-014 | model_alias | 0.0000 | 0.0000 | (no hit) |
| tfidf | rag-015 | configuration_conditions | 0.0000 | 0.0000 | 徕富产品目录.pdf |
| tfidf | rag-019 | configuration_conditions | 0.0000 | 0.0000 | 徕富产品目录.pdf |
| tfidf | rag-021 | configuration_conditions | 0.0000 | 0.0000 | 徕富产品目录.pdf |
| tfidf | rag-022 | configuration_conditions | 0.0000 | 0.0000 | 徕富产品目录.pdf |
| tfidf | rag-034 | configuration_conditions | 0.0000 | 0.0000 | website:laifu-book-lfn |
| tfidf | rag-038 | configuration_conditions | 0.0000 | 0.0000 | website:laifu-book-lfn |
| tfidf | rag-071 | fault_description | 0.0000 | 0.0000 | (no hit) |
| tfidf | rag-096 | multi_turn | 0.0000 | 0.0000 | 徕富产品目录.pdf |
| tfidf | rag-098 | multi_turn | 0.0000 | 0.0000 | website:laifu-book-lfu |
| tfidf | rag-100 | multi_turn | 0.0000 | 0.0000 | website:laifu-book-lfn |
| tfidf | rag-111 | model_confusion | 0.0000 | 0.0000 | 徕富产品目录.pdf |
| tfidf | rag-114 | model_confusion | 0.0000 | 0.0000 | 徕富LFU-N配置（人工核对） |
| tfidf | rag-115 | model_confusion | 0.0000 | 0.0000 | 徕富LFN配置（人工核对） |
| vector | rag-004 | model_alias | 0.0000 | 0.0000 | website:laifu-book-lfn |
| vector | rag-012 | model_alias | 0.0000 | 0.0000 | website:laifu-book-gph |
| vector | rag-013 | model_alias | 0.0000 | 0.0000 | 徕富产品目录.pdf |
| vector | rag-015 | configuration_conditions | 0.0000 | 0.0000 | 徕富产品目录.pdf |
| vector | rag-038 | configuration_conditions | 0.0000 | 0.0000 | website:laifu-book-lfn |
| vector | rag-096 | multi_turn | 0.0000 | 0.0000 | 徕富产品目录.pdf |
| vector | rag-100 | multi_turn | 0.0000 | 0.0000 | website:laifu-book-lfn |
| vector | rag-111 | model_confusion | 0.0000 | 0.0000 | 徕富产品目录.pdf |
| vector | rag-114 | model_confusion | 0.0000 | 0.0000 | 徕富LFU-N配置（人工核对） |
| vector | rag-115 | model_confusion | 0.0000 | 0.0000 | 徕富LFN配置（人工核对） |
| hybrid | rag-002 | model_alias | 0.0000 | 0.0000 | website:laifu-book-lfu |
| hybrid | rag-004 | model_alias | 0.0000 | 0.0000 | website:laifu-book-lfn |
| hybrid | rag-012 | model_alias | 0.0000 | 0.0000 | website:laifu-book-gph |
| hybrid | rag-013 | model_alias | 0.0000 | 0.0000 | website:laifu-book-gph |
| hybrid | rag-015 | configuration_conditions | 0.0000 | 0.0000 | 徕富产品目录.pdf |
| hybrid | rag-038 | configuration_conditions | 0.0000 | 0.0000 | website:laifu-book-lfn |
| hybrid | rag-096 | multi_turn | 0.0000 | 0.0000 | 徕富产品目录.pdf |
| hybrid | rag-100 | multi_turn | 0.0000 | 0.0000 | website:laifu-book-lfn |
| hybrid | rag-111 | model_confusion | 0.0000 | 0.0000 | 徕富产品目录.pdf |
| hybrid | rag-114 | model_confusion | 0.0000 | 0.0000 | 徕富LFU-N配置（人工核对） |
| hybrid | rag-115 | model_confusion | 0.0000 | 0.0000 | 徕富LFN配置（人工核对） |

## Limits

- Recall/MRR/nDCG judge labelled source-page retrieval, not repair correctness.
- Evidence-quote coverage checks whether the specific labelled text survived chunking.
- Candidates returned for an unanswerable question are a retrieval warning, not automatically a hallucination or application refusal failure.
- Latency includes local query embedding when needed and process cache effects; index preparation is listed separately.

No live text-generation calls were made by this retrieval run. Local compute is not a claim of zero electricity or hardware cost.
