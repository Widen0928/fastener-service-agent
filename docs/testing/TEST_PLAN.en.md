# Test design and reproduction

[简体中文](TEST_PLAN.md) · English · [Evidence index](EVIDENCE.md)

The project verifies retrieval, dialogue state, API ownership, migration and the access gateway separately, then checks the combined customer flow. Tests aim to reproduce engineering defects and preserve both failure and repair evidence. Passing application tests does not establish the correctness of physical repair advice.

This plan describes the test code at `37878a2`, reviewed on November 29, 2026. This documentation update did not run paid inference, add knowledge entries or modify customer data.

## Scope and counting

| Layer | Latest recorded result | What it establishes | Counting boundary |
| --- | --- | --- | --- |
| Python automated suite | 151 discovered; 147 passed, 4 live PostgreSQL tests skipped | Application contracts, APIs, isolation, state and repair boundaries | Includes the earlier local teaching app and the current pilot; these are not all customer repair cases. |
| Multi-turn API scenarios | 16 scenarios on both admin and pilot surfaces: 32 groups passed | Per-turn routing, model identity, state, model inputs and isolation | Fixed mocked responses assess state and inputs, not real answer quality. |
| Customer UI scripts | 5 Node.js cases passed | Fresh-response popups, history restoration, closing, copying and text handling | One Python wrapper invokes these cases and is already included in the 151; do not add them again. |
| Node.js gateway | 15 passed | Fixed upstream, cookies, Origin, body limits, redirects and HTTP adapter | Separate suite; mocked upstream and temporary loopback ports for adapter tests. |
| Earlier database and cloud checks | Previously recorded: 4 PostgreSQL contract checks, 12 migration checks, 49 cloud smoke checks | Persistence, migration or release behavior of the version tested at that time | Historical batches are not added to the current 147 or treated as a fresh database rerun. |

Use the [evidence index](EVIDENCE.md) for run records, historical versions and known failures. Assertion counts, test functions, conversation groups and model request counts are different measurements.

## Retrieval and evidence

| Direction | Scenario and acceptance condition | Method and implementation |
| --- | --- | --- |
| Scope and model filtering | Do not cross equipment categories; unknown alarms must not become fuzzy matches; short follow-ups retain their original fault context. | Temporary SQLite and fixed inputs; [test_service.py](../../tests/test_service.py), [test_memory.py](../../tests/test_memory.py), [test_answer_quality_regressions.py](../../tests/test_answer_quality_regressions.py). |
| Cache invalidation | Replacing a document through another Store must invalidate stale results; the retrieval-only endpoint must not create conversations or tickets. | Cross-instance replacement and side-effect assertions; [test_retrieval_and_history.py](../../tests/test_retrieval_and_history.py). |
| Catalogue ingestion and pages | Repeated 29-page imports are idempotent; hits preserve sources; LFU configuration queries prefer reviewed sections; LFU-N does not inherit LFU locator rules. | Data and page contracts; [test_catalog_pdf.py](../../tests/test_catalog_pdf.py), [test_answer_quality_regressions.py](../../tests/test_answer_quality_regressions.py). This does not validate every OCR value. |
| Deterministic facts | Count series from reviewed structured data; locate parameter pages without inference or dumping a full OCR table as an answer. | Structured assertions and `assert_not_called`; [test_answer_quality_regressions.py](../../tests/test_answer_quality_regressions.py). |
| Evidence type and empty retrieval | Preserve article-index-only status; distinguish catalogues from repair evidence; retain brand and applicability on cross-brand references. | Provenance metadata and mocked generation-input checks; [test_consultation.py](../../tests/test_consultation.py), [test_conversation_history.py](../../tests/test_conversation_history.py), [test_answer_quality_regressions.py](../../tests/test_answer_quality_regressions.py). |
| Retrieval development set and timing | Historical runs compare rebuilding with cached indexes and check Top-3 hits on development questions. | [retrieval_performance.json](../../retrieval_performance.json), [knowledge_eval_report.json](../../knowledge_eval_report.json), [OPTIMIZATION.md](../../OPTIMIZATION.md). Small, knowledge-derived samples do not establish end-to-end latency or independent generalization. |

## Dialogue and repair boundaries

| Direction | Scenario and acceptance condition | Method and implementation |
| --- | --- | --- |
| Purchase follow-ups | “Price of an 80 → LFU-80 → new machine → standard configuration” preserves the model and pending request without restarting identification or inventing quotations. | State and mocked-input assertions; [test_conversation_history.py](../../tests/test_conversation_history.py), [cases.json](../../evals/dialogue/cases.json). Real quotation wording requires separate review. |
| Device and topic switches | An explicit device switch cuts old model and purchase context while preserving visible history; explicit resumption restores the business topic after small talk. | Both admin and pilot API paths; [test_conversation_history.py](../../tests/test_conversation_history.py), [provider.py](../../evals/dialogue/provider.py). |
| Observations and corrections | User reports survive beyond six turns; the latest 12 records each stay within 300 characters; corrections supersede prior reports; assistant questions are not completed checks. | Bounded-state, ordering and generation-input assertions; [test_repair_policy.py](../../tests/test_repair_policy.py). Context retention is not root-cause diagnosis. |
| Resolution and recurrence | Distinguish “resolved” from “not repaired” or conditional questions; negative feedback and recurrence reopen the request. | Negation, hypothetical statements and state transitions; [test_repair_policy.py](../../tests/test_repair_policy.py), [test_conversation_history.py](../../tests/test_conversation_history.py). |
| Electrical action requests | Wiring, terminal connections and bypass requests enter an explicit boundary; absent applicable diagrams, no model generates connections; ordinary motor concepts are not universally blocked; model-only follow-ups retain the original request. | Zero-model-call, no invented terminal/phone/citation, and handover-summary assertions; [test_repair_policy.py](../../tests/test_repair_policy.py). |
| Model protocols and tool loops | Compatible APIs, native Ollama tool messages and constrained final output; preserve tool citations; supplement retrieval if a model stops without evidence; ticket preparation stays separate from confirmation. | Mock HTTP and tool rounds with `unittest.mock`; [test_model_client.py](../../tests/test_model_client.py), [test_service.py](../../tests/test_service.py), [test_models_and_terms.py](../../tests/test_models_and_terms.py). This does not establish reliable autonomous planning by a real model. |
| Human contact within the chat | Open once for a fresh response, not for restored histories; closing returns focus to the same input; clipboard denial leaves manual copying available; opening sends no feedback or email. | Actual `pilot.js` under Node `vm` with DOM/API fixtures; [pilot_handoff_ui.cjs](../../tests/pilot_handoff_ui.cjs). Mobile dimensions and the X control were inspected in a real browser; Escape uses native dialog behavior, and a DOM fixture is not a real keyboard test. |
| Image handling | Reject invalid or oversized files; resize, re-encode and strip EXIF; require text confirmation; scope image observations to their visitor. | Pillow-generated images and mocked vision service; [test_pilot_features.py](../../tests/test_pilot_features.py). Earlier real API checks used a synthetic nameplate, not a field accuracy sample. |

## Ownership, persistence and deployment

| Direction | Scenario and acceptance condition | Method and implementation |
| --- | --- | --- |
| Customer access and trials | Configured anonymous bootstrap; refreshing does not reset the three-minute deadline; code-based unlock retains ownership; handle invalid cookies, capacity and private admin routes. | FastAPI `TestClient` with controlled time/configuration; [test_pilot.py](../../tests/test_pilot.py). |
| History and feedback ownership | Identical thread IDs under different cookies do not expose history; unauthorized feedback fails; shared Wi-Fi does not imply shared identity; refresh restores citations and run IDs. | Two-client ownership checks; [test_pilot.py](../../tests/test_pilot.py), [test_retrieval_and_history.py](../../tests/test_retrieval_and_history.py). This is not a full account or cross-device sync system. |
| Request controls | Reject cross-origin writes, large bodies and image overages early; workers share rate limits, model leases and UTC daily quotas; releasing an old lease cannot remove a new lease. | `TestClient`, controlled clock, SQLite transactions and thread concurrency; [test_cloud_limits.py](../../tests/test_cloud_limits.py), [test_pilot.py](../../tests/test_pilot.py). These are not production throughput/load tests. |
| Database contracts | Preserve named/positional rows, parameter rewriting, rollback, upserts and timestamp precision; a cloud deployment without persistent credentials must not fall back to ephemeral SQLite. | Offline contracts plus an explicitly enabled, isolated PostgreSQL schema; [test_database.py](../../tests/test_database.py). |
| History migration | Read-only source snapshot; idempotent archival; reject tampering and duplicate keys; roll back failures; single-use recovery belongs to the claiming visitor; preserve existing cloud history. | Temporary sources, failure injection and concurrent claims; [test_history_migration.py](../../tests/test_history_migration.py), [test_history_restore_api.py](../../tests/test_history_restore_api.py). Public records exclude recovery credentials and source customer conversations. |
| Browser recovery credentials | Remove URL fragments immediately; retain the credential only in memory until authenticated claim; generic invalid/expired errors; preserve pending recovery across authentication failure. | Actual client script with a Node DOM fixture; [test_history_restore_api.py](../../tests/test_history_restore_api.py). |
| Access gateway | Allow only fixed customer routes/upstream and the app cookie; reject hostile Origin, arbitrary proxy targets and oversized bodies; do not follow redirects or expose exception details; disable caching. | Built-in `node:test`, mocked fetch and loopback HTTP adapter; [gateway.test.mjs](../../deploy/mobile-gateway/gateway.test.mjs), [server.test.mjs](../../deploy/mobile-gateway/server.test.mjs). |
| Cloud packaging and mobile access | Match cloud/local dependency manifests; check hostname, page, assets, cookies and APIs separately; preserve Vercel/Sites failures separately from Render phone-on-5G success. | [test_deployment_manifest.py](../../tests/test_deployment_manifest.py), HTTP smoke checks and real-device observation; [deployment notes](../../VERCEL_DEPLOYMENT.md), [gateway notes](../../deploy/mobile-gateway/README.md). READY is not a guarantee of every carrier or continuous availability. |

The local teaching flows separately test synthetic assets, explicit guided diagnosis, ticket confirmation and idempotency: [test_app.py](../../tests/test_app.py), [test_workflow.py](../../tests/test_workflow.py), [test_api.py](../../tests/test_api.py). These features are not all exposed by the current customer page, and synthetic assets are not customer equipment.

## Default reproduction

From the project root with dependencies already installed:

```bash
env -u TEST_POSTGRES_URL .venv/bin/python tools/validate_dialogue_offline.py
```

The runner copies a temporary project excluding `.env*`, runtime data, the virtual environment and deployment credentials. It removes cloud database settings, uses mocked generation and temporary databases, and discards the copy afterwards. Python socket connections are blocked; UI assertions run in Node memory fixtures. This is test-level isolation, not an operating-system network sandbox. Explicitly unsetting `TEST_POSTGRES_URL` keeps the live database tests skipped.

Run gateway and UI checks separately when relevant:

```bash
node --test tests/pilot_handoff_ui.cjs
cd deploy/mobile-gateway
npm test
```

The HTTP adapter tests use temporary loopback ports and do not call an online model. Python dependencies and Node are required; see the gateway [package.json](../../deploy/mobile-gateway/package.json) for its supported runtime range.

Run real PostgreSQL contracts only against a dedicated test database: configure `TEST_POSTGRES_URL` securely on the local machine, then execute `.venv/bin/python -m unittest discover -s tests -p test_database.py -v`. The suite creates a unique schema and drops that test schema on completion. Do not place production URLs, credentials or private command history in public logs.

[tools/validate_local_model.py](../../tools/validate_local_model.py) permits only loopback Ollama, but still consumes local resources and overwrites its verification report. `promptfoo.live.json` and other real DeepSeek paths call the configured service and may incur charges; the default reproduction path does not run them. `promptfoo.offline.json` can be used with Promptfoo; the isolated runner also invokes its custom provider and external assertions directly without requiring the Promptfoo CLI. Reference version and licensing are in [UPSTREAM.json](../../evals/dialogue/UPSTREAM.json).

## Regression workflow after a failure

1. Reduce the issue to a fixture without customer identity data; preserve equipment scope, preceding turns, actual behavior and expected behavior.
2. Separate retrieval, state retention, ownership, generation wording and missing-source problems before selecting a repair.
3. Assert the concrete field, actual model input, citation provenance or side effect; do not rely only on whether the answer sounds plausible.
4. Run affected checks and offline conversation regressions after the change. Preserve the initial failure, subsequent result, code version and environment; do not change expectations merely to hide the defect.
5. Route physical repair conclusions to source or expert review. A mocked response passing tests does not promote a case to verified knowledge.

Label data as synthetic fixtures, source-derived development questions, historical real service calls or manual device observations. Existing results do not establish field repair accuracy, a complete electrical fault tree, long-term carrier reachability, streaming, production load behavior or a full account system.
