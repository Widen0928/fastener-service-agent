# Historical README snapshot

Archived on November 29, 2026. The complete README below preserves the development notes and limitations recorded before the current rewrite. It is historical material, not the current operational status. See the root [English README](../../README.en.md) for current access, features and setup.

---

# Fastener Equipment After-sales Assistant

[简体中文](README.md) | English

## Live demo and current status November 29 2026

[Open the customer demo](https://fastener-mobile-gateway.onrender.com). New visitors receive a three-minute trial without a code. A countdown is displayed, and visitors may enter the code early. After expiry, a code supplied privately by the author is required to continue. The code is not published in this repository. Real answers and image recognition use the author's DeepSeek account and may incur API charges.

The Free Render entry is now live, and the project owner has opened the consultation page on a phone over 5G. The request path is **Render Free gateway → Vercel Hobby backend → Neon Free PostgreSQL**; the Mac does not need to remain online. This confirms page access on the tested network, not continuous reachability across all regions or repair-answer accuracy. The original [Vercel address](https://fastener-service-agent.vercel.app) remains the backend and an alternative where reachable. That hostname timed out on the tested phone, and the experimental Sites entry received a platform HTTP403, so neither is the recommended mobile entry. See [gateway deployment notes](deploy/mobile-gateway/README.md).

This deployment uses free plans, and no credit card was added during setup. The project owner's constraint is to add no payment method or paid resource. Render sleeps after 15 idle minutes and may take about one minute to wake. Each workspace shares 750 free instance hours per month. Without a payment method, exceeding bandwidth suspends free services, while exhausting build minutes stops new builds for the month. Provider limits still apply; permanent free availability or uninterrupted service is not promised. See [Render's official free-plan limits](https://render.com/docs/free). Free hosting does not make DeepSeek API inference free.

New cloud conversations, feedback, visitor sessions and trial deadlines persist in Neon PostgreSQL. Existing Mac SQLite data and local runtime records remain intact; future local records are not automatically synchronized. Different domains do not share visitor cookies, so the Render entry does not automatically inherit a Vercel visitor's identity or old history. Backend releases currently use the Vercel CLI; Render auto-deploy is off, and GitHub pushes do not automatically publish a new release.

The current customer interface focuses on Laifu presses: TF-IDF retrieval, source citations, DeepSeek generation, persistent dialogue state, device-switch isolation, purchase follow-ups, resolution/reopening feedback and human-contact guidance. User observations are not manufacturer-confirmed facts. There is no live web search; 17 official service articles remain title/link indexes only. Earlier update notes below may describe local or temporary-tunnel operation; this section takes precedence.

With the project owner's authorization, 87 local conversation turns and their related data (227 raw records in total) have been archived in the cloud database, while the local originals remain intact. A private one-time recovery link can bind them as 33 separate histories to the claiming visitor's current session. The link is not public, and the shared demo code alone does not grant access to the archive. Future local records are not automatically synchronized. See [LOCAL_HISTORY_MIGRATION.md](LOCAL_HISTORY_MIGRATION.md) for recovery behavior and visitor identity limits.

Validation: the latest offline suite ran 137 tests, with four PostgreSQL integration tests skipped because no database connection was supplied; the remaining tests passed. A separate run against real PostgreSQL passed all four integration tests, and 32 multi-turn offline scenarios across both interfaces passed. Migration also passed 12 isolated PostgreSQL checks covering repeat imports, private claims, feedback links and preservation of existing cloud records. A further 49 checks against the live deployment passed, covering pages and security headers, administrator-route isolation, trial expiry and code unlocking, visitor isolation, and PostgreSQL persistence of history and feedback, with zero model calls. The Render gateway also passed 15 offline tests, plus live checks for login, visitor isolation, feedback ownership and deterministic catalogue queries, with no model calls. These checks validate behavior, persistence and mocked model inputs, not real inference quality or repair accuracy. No real-model inference quality acceptance was performed for this deployment. Run `.venv/bin/python tools/validate_dialogue_offline.py` to repeat isolated validation with external networking blocked.

Cloud defaults allow 100 consultation requests and 20 image-recognition requests per UTC calendar day, with per-visitor limits and a database-coordinated model-request slot. Cloud images are limited to 3 MB. These are request-count limits, not hard token or monetary caps. Set `PILOT_TRIAL_ACCESS=1` and `PILOT_PUBLIC_ACCESS=0` for the trial. Refreshing does not reset its deadline; unlocking preserves the current visitor's history. Clearing cookies or changing browsers can start a new trial. The public app does not expose administrator routes, document imports, original PDFs or administrative exports. The contact number is an explicitly non-dialable placeholder. See [VERCEL_DEPLOYMENT.md](VERCEL_DEPLOYMENT.md) for deployment configuration and limits.

An educational RAG and tool-calling project for cold heading, flat-die thread rolling, nut tapping, CNC lathes and presses. Built with Python, FastAPI, SQLite and scikit-learn. The application is independently implemented; upstream patterns and licenses are documented in [GITHUB_REFERENCE.md](GITHUB_REFERENCE.md).

## Features

- Chat interface with clickable sample questions, conversation history, source citations and per-answer feedback.
- Category-filtered lexical retrieval, document import and page-level PDF references.
- Guided troubleshooting with follow-up questions, persistent progress and handover summaries.
- Six allowlisted tools: manual search, equipment lookup, ticket draft, diagnostic topics, diagnostic guide and current-equipment ticket status. Creating a ticket requires separate confirmation.
- Local retrieval mode, model-assisted RAG and tool-calling Agent mode.
- Optional free local inference through Ollama; optional compatible cloud API configuration.

## Knowledge coverage

Five industrial categories and 46 troubleshooting topics: 19 public-source summaries and 27 general, unverified knowledge entries. The development question bank contains 138 paraphrases, not an independent benchmark. Twenty synthetic equipment assets are demonstration data.

The supplied Laifu catalogue has 29 scanned pages, 51,149 OCR characters and 14 manually checked series names. Original pages, OCR confidence and provenance are retained. Product tables have not been fully verified and are not maintenance instructions. Seven official-site summaries and fifteen editorial terminology records supplement the catalogue. This is not an exhaustive fault database.

## Quick start

Use Python 3.12 for Vercel, as pinned in `.python-version` and `pyproject.toml`. The existing macOS development environment uses Python 3.14 with `requirements.txt`; other local Python versions must satisfy the selected dependency versions and should be verified separately.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn server:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. API documentation is at `/docs`. SQLite state is stored in `runtime/`.

### Free local model

Install [Ollama](https://ollama.com), copy `.env.free.example` to `.env`, then run:

```bash
python start_free.py
```

This launcher selects local Ollama, disables cloud use and downloads `qwen3:4b` if missing (approximately 2.5 GB). On macOS you can use `start-free.command` after installing Python dependencies. Model weights are not included in this repository. Local inference has no model API fee; hardware, electricity and connectivity still have costs. The launcher creates `fastener-qwen3:4b`, a template-only variant sharing the original weights. Final local replies use a JSON schema and are rendered as first check, evidence and missing information. This is not fine-tuning. Local RAG and Agent smoke tests have run; mocked protocol tests and a few real examples do not establish answer quality.

For optional cloud APIs, see `.env.deepseek.example` and [MODEL_DEPLOYMENT.md](MODEL_DEPLOYMENT.md). Cloud providers may charge. Never commit `.env` or API keys.

## Validation

```bash
python -m unittest discover -s tests -q
python evaluate_knowledge.py
```

Seventy-two automated tests passed during development. They cover application behavior and mocked model interactions, not real equipment repairs. Retrieval evaluation uses a development set and must not be presented as a maintenance success rate. Docker configurations and Windows launch scripts are provided but have not been tested on those platforms.

## Scope and deployment

The administrator server remains bound to loopback on port 8000. A separate invite-only customer app on port 8001 can be shared through a temporary Cloudflare HTTPS tunnel. It implements an access code, owned sessions and feedback, request limits and a single customer-model request slot. This is a small pilot, not a production multi-user account system or stable hosted service. The Mac must remain running and connected.

Uploaded TXT/MD must be UTF-8. Text PDFs are supported up to 5 MB and 100 pages; generic upload OCR is not implemented. The bundled scanned catalogue was processed separately. Retrieval uses character n-gram TF-IDF, not semantic embeddings or reranking. Guided diagnostics use authored rules, not learned repair decisions.

General advice must not be treated as a verified machine-specific diagnosis. There are no verified model-specific Laifu maintenance manuals or physical machine control integrations. Never fabricate operating pressures, clearances, strokes, speeds or alarm mappings.

## Documentation

- [Agent workflow and learning guide](AGENT_GUIDE.md)
- [Sources and provenance](SOURCES.md)
- [Catalogue import](LAIFU_IMPORT.md)
- [Official-site and terminology additions](OFFICIAL_UPDATE.md)
- [Question bank](QUESTION_BANK.md)
- [Upstream references and licenses](GITHUB_REFERENCE.md)

`app.py` and `evaluate.py` retain an earlier, separate command-line teaching baseline. Runtime records, secrets, model weights and obsolete demo screenshots are excluded from Git.

Third-party excerpts retain their upstream licenses under `references/`. The manufacturer catalogue and source material are not relicensed as original project code.

## Latest improvements
- Restore structured replies, citations, feedback identity, tool traces and pending ticket drafts after refresh. Legacy records fall back to text.
- Inspect category-filtered retrieval through `/api/retrieval/test` or the sidebar without model calls or ticket writes.
- Reuse up to twelve content-fingerprinted lexical indexes; document replacement invalidates reuse, including replacement through another Store instance.
- Retain citations when Agent reads a diagnostic guide directly. Bound Agent history and expand short industrial follow-up queries.
- Local smoke-test results: [local_model_validation.json](local_model_validation.json). Reproduce with `python tools/validate_local_model.py` after configuring local Ollama. Real-model generation and tool loops remain slower than retrieval.
- Design references: [AnythingLLM and RAGFlow source links](GITHUB_REFERENCE.md). See [OPTIMIZATION.md](OPTIMIZATION.md) for validation and limitations.

The latest three local smoke tests recorded about 2.53s for RAG and 35.24s for the Agent diagnostic-tool path; an unknown E99 query returned insufficient evidence without generation. These are individual local timings. When an Agent tries to finish a fault answer without evidence, the program explicitly retrieves scoped evidence as a fallback, recorded in the trace.

## Invite-only customer pilot
After starting local Ollama, run `python start_pilot.py --share` or `start-test.command`. Install official `cloudflared` separately. The temporary URL and generated code are written to untracked `runtime/test-access.txt`; use `stop-test.command` to stop sharing while preserving the administrator app and model. Neither code nor live customer records belong in Git.

The customer app does not mount administrator routes or expose uploads, ticket lists, exports, raw catalogue PDF or API docs. Cookie sessions scope histories and feedback ownership; only local free inference is permitted. Limits: six questions per session per minute and one customer inference request at a time. The local administrator can export all pilot queries and feedback, including unreviewed replies.

[HTTPS integration results](pilot_validation.json) cover real local RAG, reference restoration, feedback, login/logout and cross-session isolation. These are synthetic checks, not customer validation. Browser visual QA was unavailable due to tool timeouts; actual phone/carrier access still requires the testers to verify. See [pilot operating guide](PILOT_TEST_GUIDE.md).

## Optional official DeepSeek API
Use `configure-deepseek.command` to enter the key privately in a local terminal. It verifies `/models`, saves ignored local settings and explicitly enables official paid DeepSeek use for the customer pilot. Requests send questions and retrieved excerpts to DeepSeek; the owner pays. The user entered the key locally; real official API calls and the HTTPS pilot switch are now verified. The key is excluded from the repository. See [setup instructions](DEEPSEEK_SETUP.md).

The latest answer-quality work removes the fixed three-line reply and fixes LFU configuration retrieval with a page-checked section. Four local-model experiments still exposed factual errors; `answer_quality_validation.json` is a failed-quality observation, not an accuracy claim. Repeat with DeepSeek before claiming improved answer quality. [Knowledge expansion workflow](KNOWLEDGE_EXPANSION.md) separates source extraction, expert verification and ingestion. Automated web search is not implemented.

## Official service references and conversational validation
Seventeen official WeChat album entries are indexed with direct tutorial links. Body requests returned a verification wall; videos have not been transcribed, and titles are never treated as repair instructions. Three scoped summaries from other manufacturers supplement maintenance/tool identification. See [import status](OFFICIAL_SERVICE_IMPORT.md).

The pilot now uses official DeepSeek inference with full answers and contextual follow-ups. Structured catalogue data supplies deterministic counts. Seventy-two automated tests pass; real HTTPS checks are recorded in `deepseek_live_validation.json`. These checks do not establish physical repair correctness.

## Laifu-only conversational and image pilot
The customer category dropdown is removed. Routing is tentative and asks for missing device details; unsupported equipment is excluded from the pilot. Fault questions lacking documentary evidence automatically receive explicitly unverified general DeepSeek analysis, without a separate tool-selection button.

JPEG/PNG/WebP nameplate and alarm uploads are supported up to 5 MB. Images are validated, resized and re-encoded without EXIF before official DeepSeek Flash inference. Extracted text must be confirmed or edited by the customer before retrieval. Only observations are stored locally, not raw photos. A real synthetic vision test is recorded in `vision_validation.json`; it does not establish real-site accuracy. Seventy-two program tests pass. See [feature guide](LAIFU_PILOT_FEATURES.md).

### Consultation-only entry (2026-11-28)
The local homepage no longer presents equipment selectors, synthetic assets or ticket actions. Customers describe the model (optional), symptoms, timing and prior checks; conversation routing selects the internal retrieval scope. Uploads default to a shared retrieval layer with source/page provenance. Existing developer APIs remain for compatibility.

Warranty guidance is a generic preparation checklist, not a manufacturer warranty commitment. Set a verified `SERVICE_PHONE` locally. Repair feedback is saved first; optional SMTP SSL notification uses `FEEDBACK_*` variables in `.env.example`. The UI distinguishes saved-only, sent and delivery failure. Recipient and sender credentials still require local configuration. No automatic email retry queue or knowledge ingestion of feedback is implemented.

Added conversation history, explicit unknown-model state and 30 provenance-tagged press reference summaries from 10 sources. See RESEARCH_2026_11_28.md for access limitations. This is application-level context management, not model distillation. Cross-brand material is background only, not Laifu-specific repair authority.

See LAIFU_LIBRARY_UPDATE.md for four newly indexed Laifu product pages, two visually verified catalogue sections, unresolved edition differences and unavailable book downloads. No new complete book was obtained in this update; no paid model/customer conversation tests were run.

Ordinary chat calls the configured model directly. Equipment queries retrieve first, then fall back to model knowledge when evidence is absent, title-only, or catalogue-only for a fault. Fallback does not perform live web search or automatically ingest generated answers.

Conversation generation receives persisted equipment identity and the pending request, including model-only and new/used purchase follow-ups. Missing quotations are not replaced with invented prices.
