# Laifu Equipment Care Assistant

[简体中文](README.md) · English

An equipment consultation and after-sales assistance project for fastener factories. It combines document retrieval (RAG), persistent dialogue state and DeepSeek to help users describe faults, find supporting references and prepare information for a technician. The customer demo currently focuses on **Laifu presses**.

**[Live demo](https://fastener-mobile-gateway.onrender.com)** · [Business workflow](docs/engineering/BUSINESS_WORKFLOW.md#english) · [Run locally](#run-locally) · [Validation](#validation) · [Documentation](#documentation)

> [!NOTE]
> New visitors receive a three-minute trial. Continuing requires a code supplied privately by the author; the code is not published here. The free entry may take about one minute to wake after inactivity. Answers and image recognition use the author's DeepSeek quota.

## The problem

After-sales information is often scattered across catalogues, tutorials and chat records. As users add a model, report a completed check or switch equipment, the assistant must retain relevant context and distinguish documented facts from analysis that still needs verification.

The project implements:

| Capability | Implementation |
| --- | --- |
| Retrieval and citations | TF-IDF remains the hosted default, with sources, pages and knowledge types; local experiments compare TF-IDF, EmbeddingGemma vectors and RRF hybrid retrieval. |
| Multi-turn dialogue | Persistent model, current request and resolution state; the latest 12 user observations and corrections in order; short follow-ups and device-switch isolation. |
| Simulated business tools | Model-selected parts stock, device history and ticket-draft tools; only a user confirmation saves a simulated ticket, with missing-parameter, timeout, duplicate-submit and device-switch handling. |
| Image assistance | Extract nameplate or alarm text, then require user confirmation before retrieval; cloud images are limited to 3 MB. |
| History and feedback | Restore conversations and citations; record helpful, incorrect or insufficient-evidence feedback per answer. |
| Human contact | Keep one chat box. Wiring requests without verified equipment diagrams stop before generating connections; insufficient evidence or an explicit support request opens a dismissible contact dialog with a handover summary. The current number is a non-dialable demo placeholder; no live agent is connected. |
| Visitor isolation | Separate history and feedback through visitor cookies, with trial deadlines, rate limits and shared request quotas. |

A separate [rule-guided business entry](https://fastener-mobile-gateway.onrender.com/?business_demo=1) lets visitors try the simulated workflow that has passed browser acceptance. The specified business queries make no model calls, so this mode does not demonstrate model tool selection. Ordinary consultation and image recognition may still call a model. In three real local-model trials, stock and history selected the right tools, while the ticket-draft request selected none. A passing rule-guided flow does not establish reliable model selection. See the [workflow, results and acceptance notes](docs/engineering/BUSINESS_WORKFLOW.md#english).

## Architecture

```mermaid
flowchart LR
    U[Customer browser] --> G[Render · Node.js gateway]
    G --> A[Vercel · FastAPI customer app]
    A --> R[TF-IDF retrieval]
    R --> K[Catalogue / source summaries / document chunks]
    A --> L[DeepSeek · generation and image recognition]
    A --> B[Simulated stock / device history / ticket draft]
    B --> D
    U -->|Confirmation button| C[Simulated ticket confirmation API]
    C --> D
    A <--> D[("Neon PostgreSQL<br/>Conversations / feedback / business records")]
```

- **Retrieval:** hosted requests continue to use scikit-learn character n-gram TF-IDF. Local experiments optionally use Ollama EmbeddingGemma 768-dimensional vectors and RRF hybrid ranking. The vector model is not deployed to Vercel; no live web search is implemented.
- **Business tools:** the model selects allowlisted tools, while the application validates arguments and queries simulated records. Ticket creation is a separate user action; no confirmation tool is available to the model.
- **Dialogue:** application-managed structured state plus bounded model context; stored history does not give the model unlimited memory.
- **Storage:** Neon PostgreSQL in the cloud and SQLite locally. The Render gateway stores no conversations or copied model credentials.
- **Separate applications:** `pilot_server.py` serves customers; `server.py` is the local document-management and development app. Cloud customers cannot access administrator routes, original PDFs or administrative exports.

## Knowledge and boundaries

Available material includes a 29-page Laifu catalogue, 14 checked series names, official-site summaries and scoped cross-brand references. Seventeen official WeChat service entries currently contain titles and links only. Product specifications, other manufacturers' practices and general knowledge are not model-specific repair conclusions.

> [!IMPORTANT]
> This is a document-consultation and after-sales demo, without field validation of repair correctness. Missing manuals, wiring diagrams or verified cases cannot establish a specific wiring arrangement, adjustment value or definitive diagnosis. Image text also requires human review. The system does not control equipment, automatically contact a merchant or automatically ingest model answers as verified knowledge.

The local development app also retains teaching and diagnostic flows for cold heading, thread rolling, tapping and CNC lathes; its scope differs from the customer demo. See [SOURCES.md](SOURCES.md) and the [library update](LAIFU_LIBRARY_UPDATE.md) for provenance and applicability.

Stepwise troubleshooting currently uses scoped evidence, reported observations and model instructions; it is not a complete fault tree validated by repair experts. Manufacturer catalogues and other third-party material retain their original ownership and are not claimed as original work or relicensed by this project.

## Run locally

**To try the application, open the [online demo](https://fastener-mobile-gateway.onrender.com).** The steps below run the project on your own computer; viewing this repository on GitHub does not start a local server.

Use Python 3.12 to match the cloud runtime. From the project directory:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn server:app --host 127.0.0.1 --port 8000
```

Run the commands in your terminal. After `Uvicorn running on http://127.0.0.1:8000` appears, open `http://127.0.0.1:8000` in a browser on the **same computer**. This local development address requires the server to be running; it is not a public or phone access link.

Offline document retrieval works without a configured model. Local data defaults to `runtime/service.db`. Preserve any existing `.env`, virtual environment and runtime data.

Configure model access locally when needed; never commit credentials:

- **DeepSeek:** follow [setup instructions](DEEPSEEK_SETUP.md) and `.env.deepseek.example`. The customer application requires an explicit paid-model opt-in.
- **Ollama:** follow the [local model guide](MODEL_DEPLOYMENT.md) and use `start_free.py`. Ollama and a model download are required; model weights are not included.
- **Customer interface:** after model setup, run `python start_pilot.py` and open `http://127.0.0.1:8001`. Without `--share`, it creates no public tunnel. Configure the access code and mode locally; see the [pilot guide](PILOT_TEST_GUIDE.md).

## Validation

```bash
.venv/bin/python tools/validate_dialogue_offline.py
```

This script uses a temporary copy with isolated runtime data and blocked external networking to check unit tests, multi-turn scenarios and interface-script assertions. Test the gateway separately with:

```bash
cd deploy/mobile-gateway
npm test
```

Checks cover dialogue continuity, device switches, history and feedback ownership, idempotent migration, gateway cookie and Origin handling, plus business-tool missing parameters, timeouts, confirmation, repeat submissions and visitor/thread isolation. Deployment acceptance is recorded separately; source code or a test URL does not establish a completed release.

The retrieval development set contains 150 questions: 120 with supporting material and 30 with missing evidence. Questions and source labels were authored and checked by the project developer. Over the same corpus and labels, **source-page Recall@5** on the 120 answerable questions is:

| Retrieval strategy | Source-page Recall@5 |
| --- | ---: |
| TF-IDF | 81.7% |
| Local EmbeddingGemma vectors | 91.7% |
| RRF hybrid | 90.8% |

These are source-retrieval results, not answer or repair accuracy, and not an independent expert benchmark. A local Qwen run also produced 60 answers (20 questions × 3 strategies), checked only for structure and citations, without semantic-correctness grading. See the [comparison evidence](docs/testing/artifacts/2026-12-04/rag-comparison.md) for scope, failures and reproduction.

Engineering decisions, test directions and public evidence are documented in:

- [Engineering implementation](docs/engineering/IMPLEMENTATION.en.md): knowledge provenance, retrieval, state, persistence, isolation and software tools.
- [Test design and reproduction](docs/testing/TEST_PLAN.en.md): scenarios, assertions, source files and commands.
- [Test logs and evidence](docs/testing/EVIDENCE.en.md): console logs, failed baselines, model experiments and deployment observations.

## Hosted operation

The owner has opened the customer page on a phone over 5G. Hosting does not require the author's Mac to remain online. Render, Vercel and Neon currently use free plans; no credit card was added during deployment.

Render sleeps after 15 idle minutes and may take about one minute to wake. Free resources have monthly quotas and are not promised forever or without interruption. Without a payment method, Render bandwidth overage suspends free services and exhausted build minutes stop new builds. See [Render's official limits](https://render.com/docs/free). Free hosting does not make DeepSeek inference free; server-side request quotas are not hard token or monetary caps.

Changing domains or browsers, or clearing cookies, does not automatically inherit another visitor's history. Different visitors on the same Wi-Fi do not share histories. Legacy migration uses a separate private recovery flow. The documents below describe deployment, cost controls and identity expiry.

## Documentation

| Topic | Details |
| --- | --- |
| [Agent guide](AGENT_GUIDE.md) · [Business workflow](docs/engineering/BUSINESS_WORKFLOW.md#english) | Model tool selection, user confirmation, simulated records and isolation |
| [Sources](SOURCES.md) · [Catalogue import](LAIFU_IMPORT.md) | Knowledge types, page references, OCR and applicability |
| [Knowledge expansion](KNOWLEDGE_EXPANSION.md) | Source extraction, expert review and verified ingestion |
| [Vercel and Neon](VERCEL_DEPLOYMENT.md) · [Render gateway](deploy/mobile-gateway/README.md) | Cloud architecture, configuration and free-plan limits |
| [History migration](LOCAL_HISTORY_MIGRATION.md) | Private one-time recovery and identity scope |
| [Design references](GITHUB_REFERENCE.md) | Upstream projects, specific files and licenses |
| [Chinese archive](docs/archive/README.history.zh.md) · [English archive](docs/archive/README.history.en.md) | Earlier development notes, not current operational instructions |
