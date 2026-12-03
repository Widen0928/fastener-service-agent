# After-sales RAG effectiveness evaluation

This directory contains 150 source-labelled development questions, separating retrieval, generated-answer checks and application regression. Cases are authored from the existing corpus and deliberately missing information. They are neither customer transcripts nor expert-reviewed field gold.

`cases.json` contains 120 evidence-backed questions and 30 insufficient-evidence questions. Coverage includes model spellings, symptoms, terminology, 15 contextual follow-ups, ten model-confusion cases, wiring, unknown alarms, missing business facts and title-only article indexes. Each case carries the question, history, scope, bounded reference answer, source/page, exact supporting text, origin file and review status. `build_cases.py` materializes these authored specifications without model calls or network access.

Dev/test allocation is deterministic by source-page group; missing-evidence cases are grouped by missing-information category. A source page and its paraphrases never span the two splits. This is a grouped development holdout, not external independent validation; thresholds are not automatically fitted to test labels.

## Reproduction

```bash
.venv/bin/python tools/evaluate_rag.py --strategies tfidf --output runtime/rag-eval/tfidf.json
.venv/bin/python tools/evaluate_rag.py --strategies tfidf vector hybrid --output runtime/rag-eval/comparison.json
.venv/bin/python tools/evaluate_rag.py --strategies tfidf --query-policy raw --output runtime/rag-eval/tfidf-raw.json
```

Vector/hybrid runs require an explicitly installed local embedding model, default `embeddinggemma`. They use the same scope/series/alarm-filtered candidate corpus as TF-IDF and rank fusion uses RRF. The runner uses temporary seeded SQLite, never production history, `.env` or a paid cloud provider. Vector mode only reaches a plain loopback Ollama origin and never downloads weights automatically.

Recall@1/3/5, MRR and nDCG judge source-page retrieval with duplicate chunks collapsed. Evidence-quote coverage separately tests whether the required fact survived chunking. Candidate returns on insufficient-evidence questions are retrieval warnings, not application refusal accuracy or hallucination rates.

Index preparation is reported apart from query p50/p95. Query embedding caches are disabled for vector/hybrid; document caches may be reused. Logs include corpus/model hashes, requests, tokens and cache state. Retrieval latency is not answer latency, and zero paid API cost is not zero local compute cost. JSON and Markdown retain failed cases rather than presuming that hybrid always improves results.

## Actual local answer sample

```bash
.venv/bin/python tools/generate_rag_answers.py --retrieval-report runtime/rag-eval/comparison.json --sample-size 20 --output runtime/rag-eval/local-answers.json
```

This opt-in command uses an already installed local text model, default `fastener-qwen3:4b`. A fixed category/hash policy chooses 20 cases before inspecting outcomes; three schemes therefore produce 60 local requests. Gold answers, source labels and expected refusal decisions are not sent to the model. Smaller explicit samples or `--schemes tfidf hybrid` are allowed but must not be represented as 150 generated-answer quality checks.

Raw answers, citations, measured load/generation latency and tokens remain available. Automatic checks are limited to citation membership, target-source citations, refusal language and forbidden patterns. These proxies do not establish semantic faithfulness or physical repair accuracy; expert review remains pending.

## Measured results December 4, 2026

All 150 development questions were evaluated: 120 with designated source targets and 30 with insufficient evidence. Group allocation produced 129 dev / 21 test cases; only ten test cases are answerable, with limited category coverage. This is not a representative independent test set.

| Scheme | Recall@1 | Recall@3 | Recall@5 | MRR | nDCG@5 | Retrieval p50 / p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| tfidf | 0.7667 | 0.8083 | 0.8167 | 0.7854 | 0.7933 | 1.46 / 1.61 |
| vector | 0.8500 | 0.9083 | 0.9167 | 0.8785 | 0.8882 | 13.10 / 17.27 |
| hybrid | 0.8167 | 0.8917 | 0.9083 | 0.8542 | 0.8679 | 13.82 / 16.05 |

The run used local EmbeddingGemma with 768-dimensional vectors. Model/corpus digests and per-case results are in the [JSON](../../docs/testing/artifacts/2026-12-04/rag-comparison.json) and [generated table](../../docs/testing/artifacts/2026-12-04/rag-comparison.md). The seed corpus has 402 chunks; scoped candidates are shared. Vector and hybrid each made 148 actual query-embedding requests, with two unknown alarms filtered to empty candidates. Query caches were disabled; document caches and a warm local model were reusable. This is not first-download or cold-machine timing.

Labels designate source-page targets and do not exhaustively enumerate every acceptable alternative source. Consequently, retrieval of another valid source can be under-counted. These labels need human expansion; the scores are not answer correctness. Pure vector retrieval led on this sample, while hybrid did not surpass it.

### Failures and controlled comparisons

| Case | Observed result | Interpretation |
| --- | --- | --- |
| `rag-097`, `rag-101`: model references in short follow-ups | TF-IDF Recall@5 changes from zero to one for both after carrying context; overall answerable Recall@5 moves from 0.8000 to 0.8167 | [Raw-query ablation](../../docs/testing/artifacts/2026-12-04/rag-tfidf-raw.json) compares query policies in the same code version, not field generalization or two releases. |
| `rag-071`: oil level keeps falling after filling | TF-IDF returns nothing; vector and hybrid place the AIDA reference first | Colloquial wording shares few characters with the summary; reference retrieval is not a diagnosis. |
| `rag-001`: LFU structure name | Vector ranks the labelled series index first; RRF ranks the website first, retaining the target only within five | Fusion can reintroduce lexical ranking bias; hybrid is not universally better. |
| `rag-002`: LFU-N structure | The designated series index enters vector top five but not hybrid top five | Similar model names and competing valid explanations require richer relevance annotation before rule tuning. |
| `rag-030`, `rag-031`: configuration caveat/page provenance | TF-IDF retrieves the correct source page within three, but the labelled quote appears only within five | A measured chunk/ranking omission, not proof of an OCR parsing defect. |
| Thirty insufficient-evidence questions | Candidates appear for 25 under TF-IDF and 28 under each semantic scheme | Retrieved candidates cannot establish answerability. Generated refusals and document applicability require separate review. |

The fixed 20-question sample (12 source-backed, eight insufficient-evidence cases) has completed all three schemes: 60 actual local Qwen generations, retained in the [answer record](../../docs/testing/artifacts/2026-12-04/local-rag-answers.json). This is neither 150 generated-answer quality checks nor production routing/handoff acceptance.

| Scheme | Structured output | Citation IDs in retrieved set¹ | Source-backed cases cite target | Missing cases match refusal wording² | Answer p50 / p95 seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| TF-IDF | 20/20 | 18/20 | 10/12 | 3/8 | 2.86 / 8.84 |
| Vector | 20/20 | 19/20 | 11/12 | 4/8 | 3.98 / 9.06 |
| Hybrid | 20/20 | 18/20 | 10/12 | 3/8 | 3.88 / 6.79 |

¹Empty arrays pass; membership does not check each claim's meaning. ²Fixed wording rules miss reasonable refusals, so this is not a true refusal-success rate. The model's insufficiency flag can also contradict its text. Generation uses a fixed order, shared model and prompt caches; the first request includes cold loading. Answer timing is not a rigorous scheme-speed ranking.

Independent repair-expert review remains pending for all 60 answers. Actual failures include all schemes converting uncalibrated GPH height text into a definitive number in `rag-128` despite valid citations; losing equality in the “60N and below” qualifier in `rag-026`; confusing catalogue existence with machine identity in Hybrid `rag-136`; and inventing citation IDs in `rag-028`. Conversely, sensible missing-information wording in `rag-138` escapes the refusal matcher. The [failure analysis](../../docs/testing/artifacts/2026-12-04/answer-review.en.md) records answer locations, evidence discrepancies and next work. Citation membership is not semantic faithfulness or repair accuracy.

The run records 52,996 input / 8,569 output tokens. All 60 requests used loopback Ollama, with zero paid API calls or expense; local compute was not priced. Text-model digest: `a8689cc4b150195b04258eea1a92393aed35d5eec9a6f9da1fa49c9d0206d90a`; EmbeddingGemma digest: `b44b2e244cc37dabe08d767b6405d17dbbbdd026bff3797ae37a0f245786d400`.

### Version, provenance and public copies

[provenance.json](../../docs/testing/artifacts/2026-12-04/provenance.json) records implementation commit `dadb3ad`, source/corpus SHA256 values, original/public artifact hashes, contact redactions, model configuration and sampling. The run used uncommitted changes subsequently saved in this implementation commit. `b31eb9b` is a baseline only, not the implementation version. Published files exclude customer conversations, visitor IDs, access codes, database URLs and model weights. The initial timing report with inconsistent query-cache settings is not published.

To reproduce the published experiment, use the recorded implementation and matching installed model digests, then run the three-scheme benchmark, raw ablation and 20-question generation commands above. Save reruns to new `runtime` paths. Cache state, dependencies and inference versions may change latency or text. Terminology definitions explicitly labelled as project-authored are not manufacturer quotations. Development labels still need domain review and broader alternative-source annotation.
