# Engineering implementation and technical choices

[简体中文](IMPLEMENTATION.md) · [Project overview](../../README.en.md) · [Design references and licenses](../../GITHUB_REFERENCE.md)

This document describes the implementation, code locations and tradeoffs as of November 29, 2026. The live customer application focuses on Laifu press consultation. The local administration application also retains teaching and diagnostic flows for other fastener equipment. Their exposed capabilities differ; historical experiments are not automatically current production features.

The requirements incorporate feedback from conversations with repair personnel: wiring information can be difficult to obtain, faults require stepwise checks, and generic answers may not support site decisions. This is requirements discovery, not evidence that experts reviewed every knowledge entry or validated field cases.

## Request flow

```mermaid
flowchart TD
    B[One customer chat box] --> G[Render Node.js fixed-target gateway]
    G --> P[Vercel FastAPI customer application]
    P --> A[Visitor identity / rate limits / shared budget]
    A --> S[Thread history and structured state]
    S --> Q{Current intent}
    Q -->|Wiring without applicable diagrams| H[Human-review guidance and handover summary]
    Q -->|General chat or purchase follow-up| C[Direct conversation generation]
    Q -->|Catalogue / tutorial / fault query| R[Scope filtering and TF-IDF retrieval]
    R --> E[Deterministic lookup or bounded evidence generation]
    C --> D[(Neon PostgreSQL)]
    E --> D
    H --> D
    D --> U[Restored citations / feedback / dismissible contact dialog]
```

Ordinary conversation is not presented as retrieval. The wiring boundary does not depend on the model deciding to refuse a request. Unsupported general fault analysis carries an evidence limitation and a human-contact option. There is no live web search, physical equipment control or connected support agent.

## Decisions and tradeoffs

| Problem | Current method and rationale | Cost or boundary | Code |
| --- | --- | --- | --- |
| Build an inspectable consultation pipeline | Python, FastAPI and Pydantic keep APIs, validation, retrieval and storage in a small application | The customer and local administration entrypoints must remain separate | [pilot_server.py](../../pilot_server.py), [server.py](../../server.py) |
| Retrieve a small Chinese document collection | scikit-learn character 2–3 gram TF-IDF and cosine similarity make matching inspectable without a vector service | Limited semantic/paraphrase coverage; scores are not confidence probabilities | `Store.retrieve` and `lexical_scores` in [service.py](../../service.py) |
| Avoid fitting an index on each request | Fingerprint document IDs and indexed text; retain up to 12 indexes with cache locking | Process-local cache, not a shared distributed cache; no customer-answer cache | `INDEX_CACHE` in [service.py](../../service.py) |
| Retain conversation facts | Persist the transcript separately from the latest six turns and structured state; retain 12 user observations of up to 300 characters each | Bounded context is not unlimited memory; reports are not verified diagnoses | [pilot_dialogue.py](../../pilot_dialogue.py), [service.py](../../service.py) |
| Preserve cloud state through restarts | Local SQLite and hosted Neon PostgreSQL share the Store interface | SQL adaptation supports this project's statements, not arbitrary SQLite compatibility | [database.py](../../database.py), [service.py](../../service.py) |
| Separate visitors sharing Wi-Fi | A random visitor cookie identifies an owner; thread scope and ownership constrain history and feedback | No account system; expiry, clearing cookies or a new hostname does not automatically restore identity | [pilot_server.py](../../pilot_server.py) |
| Handle unsupported electrical work | Recognize action requests before generation and return diagram requirements and human-review material | Not a complete expert-approved fault tree or exhaustive hazard classifier | [repair_policy.py](../../repair_policy.py) |
| Limit demo resource consumption | Three-minute trials, visitor rate limits, database-shared budgets and model leases | Request counts are not hard token/currency limits; free hosting has quotas and cold starts | [cloud_limits.py](../../cloud_limits.py), [pilot_server.py](../../pilot_server.py) |
| Address the observed mobile access failure | Keep the existing backend/database and add a Render gateway with a customer-route allowlist | An extra network hop; one successful phone test is not universal availability | [Gateway source](../../deploy/mobile-gateway/worker.js), [deployment notes](../../deploy/mobile-gateway/README.md) |

Full platforms were not added merely for framework names. LangGraph, Rasa, AnythingLLM, RAGFlow and Dify informed persistence, slots, citation and evidence-boundary design. The application uses explicit Python flows and small tables; it does not inherit their workspace systems, vector retrieval, rerankers or model-review capabilities. Specific reference files and licenses are recorded in [design references](../../GITHUB_REFERENCE.md).

## From documents to retrievable evidence

The press-service knowledge collection combines manufacturer catalogues, official website material and maintenance reference summaries while retaining source, page and applicability. Equipment identity and reported symptoms guide retrieval and make the supporting evidence traceable. It does not currently contain a collection of real cases verified by field repair personnel.

1. **Keep evidence types distinct.** Product catalogues, official summaries, other-brand references, unverified general knowledge and title-only indexes carry separate labels. The 17 official service article entries still lack full bodies; their titles are not repair instructions.
2. **Chunk by source and page.** The local import endpoint accepts TXT, Markdown and text-extractable PDFs. Default chunks use 600 characters with a 450-character stride, preserving source, equipment scope and physical page. Reimporting a source in the same scope replaces its chunks transactionally.
3. **OCR scanned catalogues separately.** The supplied 29-page catalogue was rendered into page images and processed with macOS Vision. Line text, coordinates and confidence were retained. Fourteen series names and selected configuration sections received separate source-page checks; the entire specification table is not claimed to be calibrated.
4. **Filter before ranking.** Equipment scope, the shared layer, series/version rules and literal alarm constraints limit candidates before lexical ranking. Similar alarm numbers from another brand are not substituted for missing exact evidence.
5. **Keep provenance in the result.** Answers retain excerpts and evidence status. Verified structured facts such as the series count can be looked up directly rather than recounted by a model. Catalogue specifications do not automatically become repair settings.

[laifu.py](../../laifu.py), [enrichment.py](../../enrichment.py) and [wechat_articles.py](../../wechat_articles.py) import and label the different evidence sources. The [catalogue import notes](../../LAIFU_IMPORT.md) describe OCR coverage and unverified content. Future additions follow the [knowledge review workflow](../../KNOWLEDGE_EXPANSION.md); this documentation update adds no RAG content.

## Why state is separate from the transcript

Each response persists its question, answer, citations, run ID and result snapshot. Refresh restores the saved response rather than generating it again. The model receives a bounded history and current structured fields: equipment identity or unknown status, business topic, pending request, purchase condition, fault status, observations and corrections.

- A price question followed by a model and a new/used condition continues the original purchase request. Missing quotation data is not replaced with an invented price.
- Observations remain chronological, with the latest correction taking precedence. An assistant asking whether a display is lit is not a user confirmation that it is lit.
- An explicit device switch makes `active_history` cut the old model context while preserving the visible transcript.
- Resolution reports are distinguished from negated and hypothetical statements. A user reporting resolution is still not an objective field acceptance test.
- A model-only follow-up to a wiring request keeps the original request in the handover summary. A new response can open the contact dialog; restoring old history does not repeatedly open it.

These are persistent application state and rules, not model training. Keyword-based intent handling still has limitations and requires independent phrasing tests.

## Storage, migration and concurrency

### Database adaptation

[database.py](../../database.py) preserves parameterized queries while translating the bind syntax, table definitions, schema inspection and registered-table upserts used by the application. Its scanner distinguishes literals, comments and statement separators; parameter values are not interpolated into SQL. Failed transactions roll back. Ticket confirmation uses uniqueness constraints to avoid duplicate creation.

Cloud initialization fingerprints code and seed JSON, then uses a transactional lock to prevent duplicate initialization by concurrent cold starts. Seed version changes do not clear customer histories. A Vercel instance without persistent database configuration fails explicitly rather than silently storing data in temporary SQLite.

### Local-history migration

[history_migration.py](../../history_migration.py) separates a read-only snapshot, checksummed archive and private recovery claim. Reimporting the same snapshot adds no duplicate records; changed source content cannot overwrite an existing archive. The database retains only a hash of the time-limited, single-use claim credential. Claimed display records belong to the current authenticated visitor. The browser reads the URL fragment and removes it before requesting recovery. Real claim credentials, customer records and database backups are excluded from public documentation.

### Coordinating stateless instances

Local operation uses a process slot. Cloud operation uses atomic upserts in [DurableLimits](../../cloud_limits.py) to coordinate instances. A model lease has an expiry and holder identity; a late request cannot release a replacement holder's lease. UTC day keys govern shared daily usage, so clearing cookies or redeploying does not replenish the budget.

## Model services and tool execution

[model_config.py](../../model_config.py) loads configuration; [model_client.py](../../model_client.py) adapts provider protocols. DeepSeek supplies current online generation and visible-image text recognition. Ollama is an optional local inference path, not a second model that continuously reviews cloud answers.

The local Qwen3 experiments adapt a conversation template and constrain final output with JSON Schema. They do not train, distill or fine-tune weights. Valid structure is not proof of factual correctness; observed historical errors remain part of the evidence.

The local Agent mode exposes six allowlisted tools: `search_manual`, `lookup_device`, `list_diagnostic_topics`, `get_diagnostic_guide`, `get_ticket_status` and `prepare_ticket`. An explicit loop limits rounds, validates names and arguments, and returns real tool results under matching call IDs. Preparing a ticket does not create it; confirmation remains required. The live customer application uses consultation routing and RAG and does not expose local ticket or document-management capabilities.

## Software and tools used

| Software or tool | Use in this project | Layer |
| --- | --- | --- |
| Python, FastAPI, Uvicorn, Pydantic | APIs, validation, application flows and serving | Runtime dependencies |
| scikit-learn | Character TF-IDF and cosine similarity | Retrieval |
| SQLite, psycopg, Neon PostgreSQL | Local storage, hosted connections, persistence and transactions | Data |
| HTTPX, python-dotenv | Provider/HTTP requests and local configuration | Integration and configuration |
| pypdf | Extract text PDFs; scanned documents need separate OCR | Document import |
| Poppler `pdftoppm`, Swift, macOS Vision | Render pages and recognize scanned catalogue text | Offline preparation, not cloud dependencies |
| Pillow | Image orientation, size limits and EXIF-free re-encoding | Image processing |
| HTML, CSS, native JavaScript, `dialog` | One chat box, history, citations, feedback and contact UI | Browser interface |
| DeepSeek API, Ollama, Qwen3 | Hosted inference and local experiments | Configurable model services |
| Node.js, Web Request/Response APIs | Customer-route forwarding without third-party packages | Render gateway |
| Vercel, Render, Neon | Customer backend, mobile entry and persistent database | Current hosting |
| Git, GitHub, GitHub CLI, Vercel CLI | Version history, source publication and deployment | Development and releases |
| `unittest`, `unittest.mock`, FastAPI TestClient | Unit/API regression, temporary databases and model stubs | Automated tests |
| promptfoo, a custom Python provider, JavaScript assertions | Multi-turn scenarios on local and customer API surfaces | Evaluation, not an application dependency |
| Node `node:test`, `vm` | Gateway protocol checks and DOM simulation of the actual UI script | Automated tests |
| Browser-control tools, Chrome, mobile Safari/WeChat | UI interaction, mobile-width checks and phone-network access | Browser/manual acceptance, not runtime dependencies |
| Cloudflare temporary tunnels, Sites entry | Earlier invitation tests and an alternative-entry experiment | Historical paths; Render is the current recommended entry |
| Codex, the `create-readme` skill | Development assistance, code/document organization and browser-verification collaboration | Development tools, not application capabilities or metrics |

Coding assistance was used for development and documentation. Technical choices, business state and validation conclusions are supported by source and reproducible records. Personal information and real customer records are excluded from public test material.

## Reproducing the checks

First check routing, state propagation and visitor ownership; then check whether evidence supports the answer. The former can be automated. The latter still needs independent questions and applicable maintenance material.

```bash
# Temporary copy, blocked network and temporary database; no production settings
.venv/bin/python tools/validate_dialogue_offline.py

# Customer gateway protocol and HTTP adaptation; no model calls
cd deploy/mobile-gateway
npm test
```

Tests cover retrieval, state restoration, device switches, ownership, image confirmation, budgets, migration, wiring boundaries and the contact dialog. Simulated outputs validate routing, protocol and context propagation. Live inference, network access, database integration and physical repair correctness need distinct records rather than one combined accuracy score. This documentation work adds no paid inference calls, paid resources, RAG indexes or real customer data.

Applicable maintenance manuals, electrical diagrams, a complete expert-reviewed fault tree and live support staffing remain unavailable. Semantic embeddings, reranking, streaming replies and physical machine control are not implemented. Further evidence ingestion and maintenance are deferred to a separate update.
