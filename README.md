# OpsLedger

A policy-grounded agentic AI customer support system for e-commerce. OpsLedger answers questions using cited operational policies, remembers multi-turn context, checks refund eligibility using verified database records, and requires explicit human approval before executing a simulated refund.

**Demo only:** All orders, accounts, shipments and refunds are synthetic. No real payments are processed.

## Features

- **Policy RAG:** Hybrid BM25 and semantic retrieval, reciprocal rank fusion, section-level citations, effective-date precedence and safe abstention when evidence is missing.
- **Agentic support:** Gemini 3.5 Flash-Lite identifies intent and proposes bounded actions; a typed backend dispatcher controls tool execution and conversation state.
- **Deterministic eligibility:** PostgreSQL order, account and shipment facts drive refund amounts, fees and eligibility. The language model cannot decide the amount or authorize payment.
- **Human-in-the-loop approvals:** Session-bound previews, explicit confirmation, idempotency and database constraints prevent duplicate refund records.
- **Resilient workflows:** Simulated shipment cancellation failures, bounded retries, reconciliation, compensation and durable operation traces.
- **Security:** Untrusted stored notes, input/output guardrails, strict model schemas, sanitized errors and restricted tool access.
- **Model runtime:** Validated process-local TTL/LRU proposal caching and aggregate observability; no cached eligibility or refund decisions.
- **Support console:** Responsive chat, scenario shortcuts, refund review dialog, order/refund ledgers and workflow status.

## Technology stack

| Layer | Technology |
| --- | --- |
| Backend | Python 3.10+, FastAPI, Pydantic |
| LLM | Google Gemini 3.5 Flash-Lite via Google Gen AI SDK |
| Retrieval | BM25, SentenceTransformers all-MiniLM-L6-v2 (384 dimensions), ChromaDB, reciprocal rank fusion |
| Database | PostgreSQL, SQLAlchemy, Psycopg |
| Frontend | HTML, CSS, JavaScript, Node.js 22 server-side API proxy |
| Testing | pytest, Node test runner, browser fixture smoke tests, 15-case evaluation runner |
| Deployment configuration | Render (backend), Vercel (frontend) |

## Architecture

```mermaid
flowchart TD
    UI["Support console"] --> API["FastAPI / same-origin proxy"]
    API --> Agent["Bounded agent and policy Q&A"]
    Agent --> Model["Gemini intent / evidence selection"]
    Agent --> RAG["Hybrid retrieval and policy rules"]
    RAG --> Policies["Markdown policy corpus / Chroma index"]
    Agent --> Tools["Typed lookup and eligibility"]
    Tools --> DB["PostgreSQL"]
    API --> Approval["Explicit approval and confirmation"]
    Approval --> Workflow["Idempotent refund workflow"]
    Workflow --> DB
```

Gemini proposes intent or evidence selections, while backend validation, policy rules and PostgreSQL control business decisions. The chat may create approval-preview metadata, but cannot execute a refund. Confirmation uses a separate approval route. The vector index is derived from policy files and does not replace the operational database.

## Repository structure

```text
OpsLedger/
  backend/
    app/           # API, agent, RAG, tools, guardrails and workflows
    knowledge/     # Ten fictional operational policy documents
    scripts/       # DB setup, index builder and read-only CLI tools
    evals/         # Formal 15-case evaluation runner
    tests/         # Backend regression and browser fixture tests
    requirements.txt
    .env.example
  frontend/
    public/        # Responsive support console
    api/proxy.mjs  # Restricted same-origin API bridge
    tests/
    package.json
    vercel.json
    .env.example
  docs/
    knowledge-base-guide.md
  render.yaml
  README.md
```

## Knowledge base

The ten policy documents cover refunds, shipping, fraud escalation, warranty, regional exceptions, account tiers, return inspection, payments, agent approvals and policy addenda. They preserve stable section IDs and effective dates and deliberately include scoped rule conflicts.

**[Knowledge Base Guide - 50 sample questions](docs/knowledge-base-guide.md)** contains five example questions per policy, expected answers, citations, read-only usage commands and negative controls. The guide is outside the canonical corpus, so sample answers cannot become retrieval evidence.

## Local setup (Windows PowerShell)

From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
Set-Location backend
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

If activation is blocked, use the interpreter directly (`..\.venv\Scripts\python.exe` from backend/). Configure the private backend/.env using the example file:

| Variable | Purpose |
| --- | --- |
| GEMINI_API_KEY | Private Google API key |
| GEMINI_MODEL | gemini-3.5-flash-lite |
| DATABASE_URL | Dedicated synthetic PostgreSQL database URL (postgresql+psycopg://...) |
| TEST_DATABASE_URL | Separate PostgreSQL database for isolated tests; never the demo database |
| RETRIEVAL_MODE | hybrid (default), or keyword for BM25-only evaluation |
| CHROMA_PATH | Derived index directory (default .chroma) |
| MODEL_CACHE_TTL_SECONDS | Proposal cache lifetime (default 300; 0 disables) |
| MODEL_CACHE_MAX_ENTRIES | Per-worker cache capacity (default 256; 0 disables) |
| MODEL_METRICS_ENDPOINT_ENABLED | Set false to hide aggregate model metrics |
| SERVE_LOCAL_FRONTEND | true locally; false for hosted API-only service |

Create the two PostgreSQL databases separately before running these commands from backend/:

```powershell
python -m scripts.init_db
python -m scripts.seed
python -m scripts.build_vector_index
python -m uvicorn app.main:app --reload --port 8000
```

Initialization and seeding insert missing synthetic records without dropping existing tables. For a fresh database, the seed includes 32 orders, 32 accounts, 32 shipments and three historical refunds. Existing pre-approval databases may require the retained scripts.migrate_phase5 migration; review it before applying. Rebuild the policy vector index after updating policy Markdown.

- Support console: http://localhost:8000
- Interactive API documentation: http://localhost:8000/docs
- Liveness check: http://localhost:8000/health (does not verify PostgreSQL or Gemini connectivity)

Useful read-only smoke checks, in a second terminal with the environment activated from backend/:

```powershell
python -m scripts.ask_policy "What is the Enterprise restocking fee?"
python -m scripts.ask_policy "What is the Remote shipping SLA?"
python -m scripts.check_agent_model
Invoke-RestMethod http://localhost:8000/api/orders
Invoke-RestMethod http://localhost:8000/api/refunds
```

## Main API routes

| Method | Route | Purpose |
| --- | --- | --- |
| GET | /health | Process liveness |
| POST | /api/policy/ask | Cited policy Q&A |
| POST | /api/chat | Multi-turn support |
| POST | /api/tools/order_lookup | Read verified order facts |
| POST | /api/tools/eligibility_engine | Read-only refund eligibility calculation |
| POST | /api/approvals/preview | Create session-bound approval preview |
| POST | /api/approvals/confirm | Explicit synthetic refund confirmation |
| GET | /api/orders | List synthetic orders |
| GET | /api/refunds | List synthetic refunds |
| GET | /api/observability/model | Optional process-local aggregate diagnostics |

Use Swagger for request schemas and approval session requirements.

## Testing and evaluation

From the repository root, with dependencies installed:

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m pytest -q -rs
..\.venv\Scripts\python.exe -m evals.run --json ../build/evals-baseline.json
node tests/browser_console.mjs
Set-Location ../frontend
npm test
```

The formal runner schedules 15 cases across policy conflicts, multi-turn memory and arithmetic, chaos recovery and duplicate prevention, unanswerable questions, and stored prompt injection. Each case uses a disposable schema in the separate test PostgreSQL database. The default mode controls model proposals deterministically; run from backend/ with `--mode live` to exercise the actual Gemini paths. A blocked case is not a passed evaluation. Browser fixture smoke uses isolated mock data and requires Node 22+ and Edge/Chromium.

### Last recorded application verification

| Check | Recorded result |
| --- | --- |
| Backend regression after monorepo split | 212 passed, 27 skipped, 1 warning |
| Frontend proxy tests | 4 passed |
| Browser fixture smoke | Passed |
| Curated guide retrieval coverage (earlier audit) | Hybrid 50/50, BM25 49/50 |
| Formal 15-case baseline | All 15 blocked by isolated PostgreSQL preflight; 0 executed |
| Live Gemini smoke | Blocked by provider connection |

These are previously recorded development results, not fresh deployment results. Retrieval coverage measures whether an expected evidence section was retrieved, not answer accuracy. No live baseline accuracy, cost savings or hosted availability is claimed. A fresh isolated dependency installation and live service verification remain necessary.

## Deployment

The monorepo is configured for independent backend and frontend deployments.

### Render - backend

Use the root render.yaml Blueprint or create a Web Service with:

| Setting | Value |
| --- | --- |
| Root Directory | backend |
| Runtime | Python (3.10+; local verification used 3.10.11) |
| Build Command | pip install -r requirements.txt && python -m scripts.build_vector_index |
| Start Command | python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT |
| Health Check | /health |

Set private DATABASE_URL and GEMINI_API_KEY in Render, plus GEMINI_MODEL=gemini-3.5-flash-lite, RETRIEVAL_MODE=hybrid, SERVE_LOCAL_FRONTEND=false and MODEL_METRICS_ENDPOINT_ENABLED=false. Initialize and seed the dedicated synthetic demo database deliberately; the build only constructs the policy index. The Blueprint begins on the free plan; hosted resource availability and model downloads have not been verified.

### Vercel - frontend

Import the same repository as a separate project:

| Setting | Value |
| --- | --- |
| Root Directory | frontend |
| Framework Preset | Other |
| Output Directory | public |
| Build Command | Unset |
| Node.js Version | 22.x |
| Server-side environment variable | BACKEND_URL = actual HTTPS Render origin (no path or credentials) |

The configured rewrites and proxy keep browser API requests same-origin, restrict forwarded routes, relay approval cookies and avoid automatic retries of refund confirmations. Do not place Gemini or database credentials in frontend code. Verify actual hosted routes, session continuity and the synthetic approval flow before presenting a live demo.

## Limitations

OpsLedger is an engineering demonstration, not a production payment platform. The local model cache and metrics are per worker; injection detection is heuristic; the public API proxy is not production authentication. Policy answers can abstain when evidence or Gemini is unavailable. Full database-backed and live model verification, hosted deployment and production access controls remain outstanding.
