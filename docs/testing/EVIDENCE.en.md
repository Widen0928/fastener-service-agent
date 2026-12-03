# Test logs and verification evidence

[简体中文](EVIDENCE.md) · English · [Test plan](TEST_PLAN.en.md) · [Engineering implementation](../engineering/IMPLEMENTATION.en.md)

The December 4, 2026 engineering checkpoint targets `ac7dd505beb9d1111c7bc86c8d7063de72f77ccb`; retrieval and 60 generated-answer records use the earlier implementation `dadb3ad2e11997e7208a4d4d21a0989d53696bd0`. November 29 and earlier records retain their original scope and failures. Counts from separate stages are not added together, and later documentation commits do not imply another model-quality evaluation.

## December 4, 2026 evaluation and engineering checkpoint

This stage adds the three-scheme RAG comparison, actual local generation sample and business-tool checks. Questions are development-authored; no customer conversations were imported or paid model calls made. The [provenance](artifacts/2026-12-04/provenance.json) records implementation SHA256 values; methods are documented in the [150-question evaluation guide](../../evals/rag/README.en.md).

| Check | Actual checkpoint result | Record and limitation |
| --- | --- | --- |
| Python unit/API suite | 204 discovered: 199 passed, five PostgreSQL-specific tests skipped | [Offline log](artifacts/2026-12-04/offline-suite.log); skipped tests are not offline passes |
| Dual-surface dialogue regression | 16 scenarios × two surfaces, 32 groups passed | Same [offline log](artifacts/2026-12-04/offline-suite.log); not added to unit-test count |
| Gateway protocol/HTTP adapter | 16 passed | [Gateway log](artifacts/2026-12-04/gateway-suite.log) |
| Actual PostgreSQL contracts/work orders | Five passed | [Separate log](artifacts/2026-12-04/postgres-suite.log); existing Neon unpooled connection, random isolated schema, no production records overwritten. The initial pooled connection rejected the test search_path setting; the unpooled rerun passed |
| RAG retrieval development evaluation | 150 questions: 120 with designated evidence, 30 insufficient; Recall@5 TF-IDF 0.8167, Vector 0.9167, Hybrid 0.9083 | [Per-case JSON](artifacts/2026-12-04/rag-comparison.json), [comparison table](artifacts/2026-12-04/rag-comparison.md); source-grouped development holdout, not independent field gold or answer accuracy |
| Online guided DEMO flow | Nine checks passed; Chrome showed stock, history, draft and the confirmed DEMO ticket number | [Synthetic smoke result](artifacts/2026-12-04/online-smoke.json), [deployment observations](artifacts/2026-12-04/deployment-observations.json); zero model calls, no real merchant order, not long-term availability |
| Context ablation | Raw-query Recall@5 0.8000 versus context 0.8167 in the same implementation; two cases account for the difference | [Raw-query record](artifacts/2026-12-04/rag-tfidf-raw.json); not a production improvement across releases |
| Actual local Qwen generation | Fixed 20 cases × three schemes: 60 requests, 60 structured outputs; 52,996 input / 8,569 output tokens | [All answers](artifacts/2026-12-04/local-rag-answers.json), [failures](artifacts/2026-12-04/answer-review.en.md); independent semantic/repair-expert review remains pending; structure does not establish correctness |

Generation exposed uncalibrated-table interpretation, physical-model identity confusion, lost qualifiers and invented citations. Citation membership and phrase checks are narrow proxies, not semantic faithfulness, actual refusal success or repair accuracy. Retrieval query caches were disabled, document caches reused and initialization timed separately. Answer latency reflects cold loading and shared prompt caches. Paid API expense for the 60 local generations was zero; local hardware/electricity were not priced.

Retrieval/generation use `dadb3ad`; the final 204-test offline log uses `ac7dd50`, including the later regression that declining a work order must not prepare a draft. Subsequent checks should be recorded separately or explicitly replace the checkpoint; execution counts must not be accumulated as a quality claim. The offline suite already includes RAG/business tests; PostgreSQL runs and historical results are not added again.

To reproduce isolated PostgreSQL checks, safely configure the existing database environment variables and use the direct URL. Neon pooled URLs reject the startup `search_path` option used for random isolated schemas. The failed pooled attempt is not counted as a success, and its original hostname-bearing trace is not published.

```bash
TEST_POSTGRES_URL="$DATABASE_URL_UNPOOLED" .venv/bin/python -m unittest tests.test_database.PostgresContractTests tests.test_business_tools.BusinessPostgresTests -v
```

## November 29, 2026 recorded replay

The offline runner, gateway suite and UI component were replayed on November 29, 2026, Asia/Shanghai time. Console logs retain output with local filesystem prefixes normalized; originals remain local. The environment was Python 3.14.7 and Node v24.14.0. Cloud Python 3.12 deployment acceptance is separate. No new paid model calls were made.

| Check | Outcome | Log |
| --- | --- | --- |
| Python unit and API suite | 151 discovered, 147 passed, four dedicated PostgreSQL tests skipped | [Console output](artifacts/2026-11-29/offline-suite.log) |
| Dual-surface dialogue regression | 16 scenarios across two surfaces, 32 groups passed | [Per-case assertions and environment](artifacts/2026-11-29/execution.json) |
| Gateway protocol and HTTP adapter | 15 passed | [Gateway log](artifacts/2026-11-29/gateway-suite.log) |
| Human-contact UI script | Five component checks passed | [Component log](artifacts/2026-11-29/handoff-ui.log) |

The five UI checks run through one Python wrapper already included in the 151 discovered tests. Do not add them again. Offline mock invocations are not real model requests. The dependency deprecation notice remains in the console record.

## Historical regressions and failed baseline

| Record | Outcome and purpose | Limits |
| --- | --- | --- |
| [Initial dialogue baseline](artifacts/historical/baseline.offline.json) | 13 of 14 scenarios passed; a device switch still carried an old purchase request into model input, motivating isolation regression | Run date and commit were not embedded; the failure is preserved |
| [Historical dual-surface offline evaluation](artifacts/historical/promptfoo.offline.json) | November 28, 2026, 13:57 Asia/Shanghai: 28 of 28 groups passed | Then 14 scenarios across two surfaces, distinct from the current 32 |
| [Historical live-service evaluation](artifacts/historical/promptfoo.live.json) | November 28, 2026, 13:58 Asia/Shanghai: four groups passed, 13 actual calls, 8,918 tokens | Four provider scenario requests are not four model calls; synthetic dialogue integration, not field repairs |

Published copies retain outcomes, synthetic questions, HTTP status, routes, expected fields and invocation counts. Absolute paths, request identifiers, full model inputs and generated answers are omitted. Originals remain local. See the [manifest](artifacts/manifest.json) for hashes and transformations.

## Retrieval and generation experiments

These original JSON files were already retained with the code. Most do not embed a run date or commit; filesystem modification times are not substituted for run timestamps.

| Original record | What was checked | Interpretation |
| --- | --- | --- |
| [Early teaching baseline](../../evaluation_report.json) | Twenty synthetic fault-code/no-answer checks, 20 passed | Early pump teaching code, not the current press pilot |
| [Retrieval development set](../../knowledge_eval_report.json) | 121 Top-3 hits across 138 derived questions | Not independent generalization accuracy |
| [Reference-summary retrieval](../../research_validation.json) | Eight authored Top-5 questions, eight passed | A local check of 30 summaries from ten source groups |
| [Index-cache timing](../../retrieval_performance.json) | Thirty local questions: median 2.09ms rebuilding versus 0.41ms cached | Retrieval only, not full-answer latency or concurrent load |
| [Local-model smoke tests](../../local_model_validation.json) | Three retrieval, tool and empty-evidence checks | Small sample, not a quality benchmark |
| [Local answer-quality failures](../../answer_quality_validation.json) | Four experiments exposed counting and gauge-concept errors | Failures retained, not a quality pass |
| [Early cloud-model experiments](../../deepseek_validation.json) | Three examples; the first series answer claimed 15 while listing 14 | Later structured lookup computes the count; the initial error remains |
| [Follow-up and source regressions](../../deepseek_interaction_validation.json) | Five steps: three follow-ups, 14-series lookup and article-index boundaries | Generated and deterministic steps have different meanings |
| [Historical HTTPS integration](../../deepseek_live_validation.json) | Two synthetic turns with actual service calls, 2,681 tokens | Not customer cases |
| [Synthetic nameplate recognition](../../vision_validation.json) | One English LFU-80 nameplate, 1.13s | Not real-site image accuracy |
| [Historical public integration](../../pilot_validation.json) | Fifteen API, citation, feedback and isolation checks passed | Phone and visual QA were unverified then; that status remains |

## Data and deployment observations

- [Deployment and contact-dialog observations](artifacts/2026-11-29/deployment-observations.json) separate Vercel default-hostname phone failures, a Sites platform HTTP403 and successful Render page access over 5G. Desktop access and deployment READY are not phone acceptance.
- The real gateway path was checked for page/assets, visitor bootstrap, deterministic wiring boundary, model-only continuation, history ownership, unauthorized feedback and cross-origin rejection. A real browser separately checked the 390×844 dialog, close button and input focus. This records observations, not continuous monitoring.
- [Migration notes](../../LOCAL_HISTORY_MIGRATION.md) explain read-only snapshots, idempotent imports, one-time claims and ownership. Earlier real-database checks are separate from current skips; customer archives and recovery credentials are not published.
- [Local access-log aggregate](artifacts/historical/local-pilot-access-summary.json) exposes only saved-log line and HTTP-status counts, not cloud error rate, active users or availability statistics.

## Publication and reproduction boundaries

The [manifest](artifacts/manifest.json) identifies source hashes, published copies and transformations. Visitor addresses and identifiers are excluded. Environment files, access codes, cookies, databases, recovery tokens, customer records and personal resumes are not published. Original files are neither deleted nor overwritten.

See the [test plan](TEST_PLAN.en.md) and [RAG guide](../../evals/rag/README.en.md) for commands and assertions. These records do not validate physical repair accuracy, long-term reachability, production load or a complete electrical fault tree. New repair materials, table calibration and independent expert review remain maintenance work.
