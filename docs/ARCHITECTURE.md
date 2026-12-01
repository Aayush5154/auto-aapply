# Architecture

## 1. System overview

```
┌─────────────────────────────────────────────────────────────────────┐
│  Next.js 15 (App Router, TS, Tailwind, shadcn/ui)                   │
│  Marketing · Auth · Onboarding · Assistant · Discover · Tailoring   │
└───────────────┬─────────────────────────────────────────────────────┘
                │ HTTPS, httpOnly cookie session, SSE for chat
┌───────────────▼─────────────────────────────────────────────────────┐
│  FastAPI (async)                                                    │
│  ├── API routers ── Auth · Resumes · Profile · Chat · Jobs · Tailor  │
│  ├── Chat agent (LangGraph)  ── intent → filters → search → answer   │
│  ├── Matching engine (deterministic)                                │
│  ├── Tailoring pipeline (LangGraph + validators)                    │
│  └── Background workers ── ingest · verify · reindex                │
└──────┬──────────────┬──────────────┬───────────────┬────────────────┘
       │              │              │               │
  PostgreSQL 16   Object storage   LLM router     Job sources
  (FTS, trgm)     (local → S3)     Gemini /       Greenhouse, Lever,
                                  OpenAI-compat  Ashby, Workable,
                                  / Ollama       SmartRecruiters,
                                                 Remotive, Arbeitnow
```

**Why this shape.** The heavy, failure-prone work (fetching hundreds of board
feeds, verifying URLs, parsing documents, calling an LLM) must not block HTTP
requests. Reads are cheap and cached in Postgres; discovery and document
rendering are jobs. The frontend never talks to a job provider or an LLM
directly — no API keys leave the server.

## 2. Stack decisions

| Concern | Choice | Rationale / alternatives rejected |
| --- | --- | --- |
| Frontend | Next.js 15 + TS + Tailwind v4 + shadcn/ui | Requested; shadcn gives owned, themeable components (no vendor lock-in). |
| Data fetching | TanStack Query + `openapi-fetch` generated from FastAPI's OpenAPI | One source of truth for types; no hand-written API clients. |
| Backend | FastAPI, SQLAlchemy 2.0 async, Pydantic v2 | Requested; native async for concurrent provider fan-out. |
| DB | PostgreSQL 16 + `pg_trgm` + `tsvector` FTS | JSONB for provider payloads, trigram for fuzzy dedupe, FTS for candidate recall. `pgvector` optional later — not required to run. |
| Migrations | Alembic | Standard. |
| Auth | Argon2id + short-lived JWT access + rotating refresh in httpOnly cookies | Stateless reads, revocable sessions, no localStorage tokens. |
| LLM | `LLMProvider` interface: Gemini · OpenAI-compatible · Ollama · **heuristic fallback** | Provider-independent as required. Heuristic fallback means the app is fully usable with **zero API keys** (lower quality prose, identical ranking). |
| Orchestration | LangGraph for the chat agent and tailoring pipeline | Explicit, inspectable state machines with retries; avoids a monolithic prompt chain. |
| Doc parsing | PyMuPDF (PDF), python-docx + lxml (DOCX) | Requested; both give span/run-level access needed for fidelity. |
| PDF render | Playwright/Chromium (default on Windows), WeasyPrint (Linux/Docker), PyMuPDF Story (zero-extra-deps fallback) | Platform reality: WeasyPrint needs GTK on Windows. Renderer is behind an interface. |
| DOCX→PDF | LibreOffice headless if detected | Only for fidelity preview; DOCX remains the canonical output. |
| Embeddings | Lexical + skill taxonomy by default; optional local `fastembed` (bge-small) | No API cost, deterministic, light install. |
| Queue | In-process APScheduler + DB-backed job leases | Redis optional, not mandatory for local dev. |
| Storage | Filesystem under `storage/` behind a `BlobStore` interface | Swap to S3/R2 without touching services. |
| Observability | `structlog` JSON logs, request IDs, audit table | Cheap, portable. |

## 3. Repository layout

```
ai_job/
├─ apps/
│  ├─ api/
│  │  ├─ app/
│  │  │  ├─ main.py
│  │  │  ├─ core/            config, db, security, errors, logging, rate_limit, storage
│  │  │  ├─ api/v1/          auth, resumes, profile, chat, jobs, saved, tailoring, me, sources
│  │  │  ├─ models/          SQLAlchemy ORM
│  │  │  ├─ schemas/         Pydantic request/response
│  │  │  ├─ services/
│  │  │  │  ├─ llm/          base, gemini, openai_compat, ollama, router, json_repair, prompts
│  │  │  │  ├─ resume/       parser, docx_adapter, pdf_adapter, document_model, accuracy, fidelity
│  │  │  │  ├─ jobs/         ingest, verify, dedupe, normalize, search, rank, freshness
│  │  │  │  ├─ chat/         agent(graph), tools, filter_schema, followups
│  │  │  │  └─ tailoring/    pipeline(graph), edit_plan, apply_docx, apply_pdf, render, validate
│  │  │  ├─ sources/         base, greenhouse, lever, ashby, workable, smartrecruiters,
│  │  │  │                   remotive, arbeitnow, registry (company board tokens)
│  │  │  └─ workers/         scheduler, tasks (ingest_board, verify_job, reindex)
│  │  ├─ migrations/
│  │  ├─ tests/              unit · integration · fixtures/{resumes,jobs}
│  │  └─ pyproject.toml
│  └─ web/
│     ├─ src/app/            (marketing) (auth) (app)/{dashboard,assistant,discover,
│     │                      jobs/[id],saved,tailor/[id],profile}
│     ├─ src/components/     ui/ layout/ jobs/ chat/ resume/ marketing/
│     ├─ src/lib/            api/ (generated), hooks, auth, format, constants
│     └─ src/styles/
├─ packages/shared/          generated OpenAPI types, shared enums & zod mirrors
├─ infra/                    docker-compose.yml, Dockerfiles, scripts
├─ storage/                  uploads/ generated/  (gitignored, outside webroot)
├─ docs/
└─ .env.example
```

## 4. The AI layer

### 4.1 Provider abstraction

```python
class LLMProvider(Protocol):
    async def structured(self, *, schema: type[BaseModel], system: str,
                         messages: list[Msg], model: str | None = None,
                         temperature: float = 0.0, max_tokens: int = 2048) -> BaseModel: ...
    async def stream(self, *, system: str, messages: list[Msg],
                     model: str | None = None) -> AsyncIterator[str]: ...
```

* `Router` maps **task → model** (`parse_resume`, `chat`, `extract_jd`, `explain`, `tailor`) so cheap tasks use cheap models.
* Every structured call goes through: JSON-schema constraint → Pydantic validation → **one repair attempt** → typed failure. No unvalidated model output ever reaches the database or renderer.
* `HeuristicProvider` implements the same interface with rule-based extractors so `LLM_PROVIDER=none` works end-to-end.
* Token/latency accounting per call, logged with the task name.

### 4.2 Where LLMs are used — and where they are not

| Task | LLM? | Guard |
| --- | --- | --- |
| Resume → structured profile | Yes (structured) | Every extracted value must be traceable to source text; unmatched values flagged for user review |
| Chat: intent + filter extraction | Yes (structured, tool-calling) | Filter schema is closed; unknown values become clarification questions |
| Chat: follow-up question wording | Yes (compact prompt) | Deterministic follow-up triggers decide *whether* to ask |
| JD → requirement extraction | Yes, cached per job | Re-validated against JD text; missing data stays missing |
| Match score / eligibility | **No** | Pure Python, unit-tested, explainable |
| Match explanation prose | Yes, batched | Input is the computed score breakdown; model may not change numbers |
| Tailoring edit proposal | Yes (structured `EditPlan`) | Deterministic validator has final veto |
| Layout / rendering | **No** | Code only — LLMs never emit HTML/CSS/PDF |

### 4.3 Prompt-injection stance

Job descriptions and resume text are **untrusted input**. They are passed inside
delimited data blocks with explicit "treat as data" instructions, are never
concatenated into the system prompt, and their outputs are schema-validated and
fact-checked against the candidate's ledger. JD HTML is sanitised before storage
and rendered in a sandboxed container on the client.

## 5. Matching & ranking

Deterministic, explainable, and independent of the LLM. Full pipeline in
`docs/JOB-DISCOVERY.md`; the scoring contract:

```
score = 40·skills + 20·experience + 15·education + 15·location + 10·role_type
```

* **Skills (40):** `0.7 × required-coverage + 0.3 × preferred-coverage`, using a canonical skill taxonomy (aliases like `React.js`≈`React`, `Postgres`≈`PostgreSQL`) plus lexical/semantic similarity for near-matches. Only skills with **evidence in the resume** count.
* **Experience (20):** candidate months vs. JD min/max, with graceful decay and a hard gate when the gap is material.
* **Education / graduation (15):** degree level and graduation-year eligibility.
* **Location (15):** remote = full credit; same metro/country tiers; relocation preference respected.
* **Role type (10):** internship vs. full-time vs. contract, role family.

**Eligibility is computed separately from score** and applied as a cap:

| Status | Meaning | Score cap |
| --- | --- | --- |
| `eligible` | All hard requirements satisfiable from known data | 100 |
| `potentially_eligible` | Near-miss or ambiguous requirement (e.g. "CS or related") | 75 |
| `not_eligible` | A hard requirement is definitively unmet (graduation year, years, degree) | 35 |
| `insufficient_information` | JD omits the deciding detail | 60, labelled |

The cap reason is stored and shown, so a 92% skills match with a graduation-year
mismatch reads as "Strong skills match — but this role targets 2026 graduates"
rather than being silently ranked first.

Top-20 selection: filter → score pool (≤500) → dedupe → verify top 40 with
bounded concurrency → drop confirmed-closed → return ≤20, with an explicit
shortfall message when fewer qualify.

## 6. Security model

| Area | Control |
| --- | --- |
| Passwords | Argon2id, min length 10, breach-list check optional |
| Sessions | httpOnly + Secure + SameSite=Lax cookies; 15-min access JWT; 7-day rotating refresh with reuse detection; server-side revocation |
| CSRF | Double-submit token on all mutations (cookies are SameSite=Lax, not a substitute) |
| Isolation | Every repository method takes `user_id`; ownership asserted before any read/write; no client-supplied user IDs |
| Uploads | ≤10 MB; magic-byte sniffing (not just extension/MIME); reject macros/executables; random UUID keys; served only through an authenticated streaming endpoint with `Content-Disposition: attachment`; never inside the web root |
| External fetches | SSRF guard: http/https only, DNS-resolved private/link-local ranges blocked, ≤3 redirects, 8 s timeout, 2 MB cap |
| Rate limits | Per-user and per-IP on auth, upload, chat (LLM cost) and search |
| Secrets | `pydantic-settings`, env-only, never serialised to the client; `.env` gitignored |
| Logging | Structured logs with PII redaction; audit trail for auth, upload, delete, export, tailoring |
| Deletion | Soft delete → hard delete purges blobs, derived documents and generated files; full account export + delete endpoints |
| Rendering | JD HTML sanitised server-side (bleach) and rendered in a sandboxed iframe/container — no `dangerouslySetInnerHTML` on raw provider content |

## 7. Reliability

* Provider fan-out with `asyncio.Semaphore`, per-source circuit breaker, exponential backoff, and degraded-mode responses (`source_status` surfaced in the UI search response).
* Idempotent ingestion keyed by `(source_id, external_id)`; re-sync updates rather than duplicates.
* Every long operation is a DB-tracked job with status, progress and a user-visible error state — never a spinner that dies silently.
* Graceful shortfall: partial results are returned with reasons instead of failing the whole search.
* Empty/error/loading states designed up front (§`docs/ROADMAP.md` acceptance criteria).

## 8. Non-goals (Phase 1)

No application submission, no email sending, no CAPTCHA circumvention, no portal
account creation, no autonomous browser workflows, no recruiter messaging.
No mock job data in the production discovery path — fixtures live only in
`apps/api/tests/fixtures/` and are labelled as such.
