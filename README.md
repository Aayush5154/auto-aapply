# AutoApply AI

**AI-powered job discovery & resume tailoring — Phase 1.**

AutoApply AI reads a candidate's resume, learns what they want through conversation, finds **genuine, currently-open** jobs from official employer job boards, ranks the best matches with a transparent score, and — only after explicit approval — produces a tailored version of the candidate's **own** resume without redesigning it.

> **Status: Phase 1 implemented.** Discovery, verification, ranking, chat, resume parsing and
> explicit-approval tailoring are working; see the quickstart below.

## What Phase 1 is (and is not)

| In scope | Out of scope (never implemented) |
| --- | --- |
| Resume upload (PDF/DOCX) + structured profile extraction | Automatic application submission |
| Conversational preference capture → structured filters | Email-based applications |
| Live job retrieval from Greenhouse / Lever / Ashby / other permitted feeds | CAPTCHA bypass, portal account creation |
| Verification of open/closed status, freshness, dedupe | Autonomous browser form-filling |
| Deterministic 0–100 match score + eligibility classification | Recruiter messaging / outreach automation |
| Explicit-approval resume tailoring with layout preservation | — |
| Preview, edit, export (PDF/DOCX) | — |

## Documentation

| Document | Contents |
| --- | --- |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | System design, stack decisions, repo layout, AI layer, scoring algorithm, security model |
| [`docs/DATA-MODEL.md`](docs/DATA-MODEL.md) | Database schema, enums, indexes, data-isolation rules |
| [`docs/API.md`](docs/API.md) | REST surface, payloads, streaming contract, error format |
| [`docs/JOB-DISCOVERY.md`](docs/JOB-DISCOVERY.md) | Source adapters (verified live), ingestion, freshness, verification state machine, dedupe, ranking pipeline |
| [`docs/RESUME-FIDELITY.md`](docs/RESUME-FIDELITY.md) | Format-preservation strategy for DOCX and PDF, edit plan, accuracy guardrails, fidelity reporting |
| [`docs/DESIGN.md`](docs/DESIGN.md) | Design language, screen-by-screen UX, component inventory, state and accessibility rules |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Stages, deliverables, acceptance tests, dependency/cost matrix, risks |

## Design principles

1. **No invented jobs.** Every listing is persisted from a real provider response, with its source and a timestamp. Nothing is synthesised by an LLM.
2. **No invented facts.** Tailoring may rephrase, reorder and emphasise — never add experience, skills, metrics, dates or credentials.
3. **Unverifiable ≠ active.** A URL returning HTTP 200 does not mean a job is open. Three states, always shown to the user.
4. **Fewer, better results.** If only 7 jobs match and verify, the UI says 7 — it does not pad to 20.
5. **Deterministic where it matters.** Scores, eligibility and fact-checks are computed by code and unit-tested. LLMs write prose and propose edits, not verdicts.
6. **Runs locally, free by default.** Docker Postgres, public job APIs, optional free-tier Gemini, optional local Ollama, local embeddings. No mandatory paid dependency.

## Quickstart

```bash
# 1. Database (Postgres 16 on port 55432)
docker compose up -d db

# 2. API
cd apps/api
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"       # macOS/Linux: .venv/bin/pip
.venv/Scripts/uvicorn app.main:app --reload # tables are created on startup
# → http://localhost:8000/api/v1/docs

# 3. Web
cd ../web
npm install
npm run dev
# → http://localhost:3000
```

Copy `.env.example` to `.env` at the repo root for configuration. The API works without an
LLM (`LLM_PROVIDER=none`) using deterministic tailoring; set `GEMINI_API_KEY` or point
`OLLAMA_BASE_URL` at a local Ollama to enable sentence-level rewriting. Optional LibreOffice
enables DOCX→PDF export and DOCX previews; without it the tailored DOCX still downloads.

Tailoring flow: Discover → open a job → **Review tailoring plan** → accept/skip edits →
tick the approval box → **Approve & generate** → preview and download.

Run the checks:

```bash
cd apps/api && .venv/Scripts/python -m pytest -q && .venv/Scripts/python -m ruff check app
cd apps/web && npm run typecheck && npm run build
```

The database-backed tests expect Postgres on `localhost:55432` (see `tests/conftest.py`).

## Licence

MIT (planned) — third-party job data remains subject to each provider's terms; see `docs/JOB-DISCOVERY.md`.
