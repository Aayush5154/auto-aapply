# Roadmap, dependencies, risks

## 1. Delivery stages

Each stage ends with a **demoable, tested increment** and a checkpoint where you
review before I continue. No stage depends on unfinished work from a later one.

### Stage 1 — Foundation

**Goal:** a user can sign up, upload a resume, review an accurate structured
profile, and see their original document preserved.

| # | Deliverable | Acceptance test |
| --- | --- | --- |
| 1.1 | Monorepo scaffold, Docker Compose (Postgres), env config, CI | `docker compose up` + `make dev` boots API and web |
| 1.2 | Alembic schema (identity, resumes, profile) | `alembic upgrade head` clean from empty DB |
| 1.3 | Auth: signup/login/refresh/logout, cookies, CSRF, rate limits | Tests: rotation, reuse detection, CSRF rejection, cross-user 404 |
| 1.4 | Upload pipeline: magic-byte validation, storage, hashing, preview images | Rejects `.docm`/fake PDF; 12 MB file rejected; preview renders |
| 1.5 | DOCX extractor + `DocumentModel` + fidelity class | Two-column sample: columns, section order, fonts captured |
| 1.6 | PDF extractor + `DocumentModel` + fidelity class | Embedded-font sample: fonts extracted; scanned sample → `low` |
| 1.7 | Profile extraction (LLM structured + heuristic fallback) + evidence links | Fixture resume → name, 3 education entries, 4 experiences, 18 skills, zero unsupported values |
| 1.8 | Profile review/edit UI + onboarding flow | Every extracted field editable; warnings visible |
| 1.9 | Design system, app shell, light/dark, landing + auth pages | Lighthouse ≥ 90 a11y on auth pages; no layout shift |

**Exit criteria:** upload → parse → edit → save works end-to-end for both formats;
original file downloadable byte-identical; all tests green.

### Stage 2 — AI discovery

| # | Deliverable | Acceptance test |
| --- | --- | --- |
| 2.1 | `LLMProvider` abstraction + router + JSON repair + heuristic provider | Runs with `LLM_PROVIDER=none`; invalid JSON repaired or typed-failed |
| 2.2 | Greenhouse, Lever, Ashby adapters + company registry | Fixture contract tests pass; live smoke test returns >0 jobs |
| 2.3 | Ingestion worker, upsert, health, scheduler | Re-sync creates no duplicates; second-run cost near zero |
| 2.4 | Verification state machine + freshness labels | Removed Greenhouse job → `closed` via 404; 403 stays `unverified` |
| 2.5 | Dedupe (exact + cross-source) | Same job on two boards collapses to one canonical |
| 2.6 | Chat agent: intent → filters, follow-ups, streaming, provenance | "backend internships in Bangalore or remote, MERN/Python/AWS, 2027 grads" → exact filter object |
| 2.7 | Deterministic scoring + eligibility + explanations | Table-driven tests for all 4 eligibility states; LLM cannot alter score |
| 2.8 | Search pipeline (recall → score → verify top 40 → top 20 → shortfall) | <20 verified returns <20 with reason; no padding |
| 2.9 | Dashboard, job cards, filters/sort, detail page, saved jobs, compare | Filter/sort changes are reflected in URL state; empty/error states designed |
| 2.10 | Aggregator adapters (Remotive, Arbeitnow) + SmartRecruiters/Workable | Attribution rendered; source disable flag works |

**Exit criteria:** a real query returns real, verified jobs with honest counts and
working apply links; every card shows source + last verification.

### Stage 3 — Resume tailoring

| # | Deliverable | Acceptance test |
| --- | --- | --- |
| 3.1 | Tailoring dry-run plan endpoint + approval modal | Generation impossible without `approved:true`; plan states limits |
| 3.2 | Fact ledger + deterministic validator | All 8 hard-block rules fire on a fabrication fixture |
| 3.3 | DOCX surgical patcher | `styles.xml`, `sectPr`, media byte-identical; Word opens file |
| 3.4 | PDF in-place patcher (redact + reinsert, font reuse, auto-fit) | Pixel diff outside edit rects = 0; substitution logged |
| 3.5 | Low-fidelity rebuild path + limitation messaging | Scanned PDF → warning + editable alternative |
| 3.6 | Tailoring workspace (diff, accept/reject, blocked panel, live preview) | Rejecting an edit re-renders; blocked edits explained |
| 3.7 | Export PDF/DOCX + version history + delete | Round-trip re-parse equals accepted edits |
| 3.8 | Hardening: rate limits, audit, export/delete account, README, seed data | Security checklist complete; docs runnable from scratch |

**Exit criteria:** upload → chat → shortlist → approve → preview → edit → download,
with the tailored file recognisably the user's own document.

## 2. Dependency & cost matrix

| Dependency | Purpose | Cost |
| --- | --- | --- |
| FastAPI, SQLAlchemy, Alembic, Pydantic | API + ORM | Free |
| PyMuPDF, python-docx, lxml, bleach, rapidfuzz | Document work | Free (PyMuPDF AGPL — fine for a portfolio/OSS project; commercial use would need a licence, noted in README) |
| PostgreSQL 16 (Docker) | DB | Free |
| Greenhouse / Lever / Ashby / Workable / SmartRecruiters APIs | Jobs | Free, no key |
| Remotive / Arbeitnow | Extra coverage | Free, attribution required |
| Gemini API | LLM (free tier) | Free tier; optional |
| Ollama + `qwen2.5:7b` / `llama3.1:8b` | Local LLM | Free, local GPU/CPU |
| `fastembed` (bge-small) | Local embeddings (optional) | Free, ~130 MB |
| Playwright Chromium | HTML→PDF, previews | Free, ~130 MB download |
| LibreOffice (optional) | DOCX→PDF preview | Free |
| Redis (optional) | Shared rate-limit/queue | Free |
| Adzuna / JSearch (optional) | Extra sources | Free tier / paid |

**No mandatory paid service.** Default configuration runs entirely offline
except for the public job APIs.

## 3. Key risks and mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Board-token registry is inherently partial | "Why isn't company X here?" | Honest coverage copy; user-suggested companies; aggregators widen recall |
| Providers change/limit APIs | Discovery breaks | Adapter isolation, fixture tests, per-source circuit breaker, health panel |
| Anti-bot blocks verification | Status ambiguity | `unverified` is a first-class state; never inferred as open or closed |
| LLM fabricates in tailoring | Trust destroyed | Deterministic validator with hard veto + blocked-edit transparency + tests |
| PDF layout breaks on aggressive edits | Ugly output | `char_budget`, auto-fit floor, refuse-and-report rather than mangle |
| Custom fonts not embedded | Visual drift | Extraction + metric-compatible substitution + explicit fidelity report |
| LLM cost/latency | Slow, expensive | Deterministic scoring (no LLM), cached JD extraction, batched explanations, local/provider fallback |
| Legal/ToS of job data | Product risk | Public board APIs only, attribution, link-out, per-source kill switch |
| Scope creep into Phase 2 | Delay | Submission/email/browser automation explicitly out of scope and absent from the schema |

## 4. Definition of done (Phase 1)

1. A new user can complete the full journey without developer intervention.
2. Every job shown traces to a real provider payload with source + timestamps.
3. Closed jobs are excluded; unverifiable ones are labelled, never claimed open.
4. Scores are reproducible from stored subscores; explanations cannot contradict them.
5. Tailored resumes preserve the original's design for DOCX, and for text-layer PDFs preserve everything outside edited blocks.
6. No tailored resume contains a fact absent from the original — enforced by tests, not prompt wording.
7. `README` + `.env.example` + `docker compose up` reproduces the app from a clean clone.
8. Unit + integration tests cover auth isolation, adapters, verification, scoring, validator and the document round-trip.
