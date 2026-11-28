# Test logs and verification evidence

[简体中文](EVIDENCE.md) · English · [Test plan](TEST_PLAN.en.md) · [Engineering implementation](../engineering/IMPLEMENTATION.en.md)

The current replay targets application commit `37878a2453c4adfad53171309c34b4f503b124c5`. Historical scope and failures remain visible. Counts from separate stages are not added together, and later documentation commits do not imply another model-quality evaluation.

## Current recorded replay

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

See the [test plan](TEST_PLAN.en.md) for commands and assertion code. These records do not validate physical repair accuracy, long-term reachability, production load or a complete electrical fault tree. New knowledge and RAG indexes remain deferred maintenance.
