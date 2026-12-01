# API surface

Base: `/api/v1`. JSON everywhere except file upload/download. Auth via
`access_token` cookie (httpOnly) + `X-CSRF-Token` header on mutations.
Generated TypeScript client lives in `packages/shared` (from `/openapi.json`).

## Conventions

* Errors: `{ "error": { "code": "resume_unreadable", "message": "...", "details": {...}, "request_id": "..." } }`. `code` is stable and user-mappable; `message` is safe to display.
* Lists: cursor pagination `?limit=&cursor=` → `{ items, next_cursor }`.
* Long operations return `202` with a resource whose `status` is polled, or stream progress over SSE (`/jobs/search/{run_id}/events`).
* No endpoint accepts `user_id`; identity comes from the session.
* Timestamps ISO-8601 UTC. Nullable source fields stay `null` — never defaulted.

## Auth

| Method | Path | Body / notes |
| --- | --- | --- |
| POST | `/auth/signup` | `{email, password, full_name}` → sets cookies, returns user |
| POST | `/auth/login` | `{email, password}` → cookies + user |
| POST | `/auth/refresh` | rotates refresh token (reuse detection revokes family) |
| POST | `/auth/logout` | revokes session |
| GET | `/auth/me` | current user + onboarding state |
| POST | `/auth/password/forgot` · `/auth/password/reset` | token-based, rate-limited |
| POST | `/auth/email/verify` | |

## Resumes

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/resumes` | multipart `file` (+`display_name`). Validates magic bytes, ≤10 MB, pdf/docx. Returns `{id, parse_status:"parsing"}` |
| GET | `/resumes` | list with `parse_status`, `fidelity_class`, `is_primary` |
| GET | `/resumes/{id}` | metadata + parse progress + fidelity report |
| GET | `/resumes/{id}/file` | authenticated stream of the **original** |
| GET | `/resumes/{id}/pages/{n}.png` | page preview image |
| POST | `/resumes/{id}/reparse` | re-run extraction |
| DELETE | `/resumes/{id}` | soft delete + purge derived artifacts |
| GET | `/resumes/{id}/profile` | structured candidate profile (see below) |
| PATCH | `/resumes/{id}/profile` | user corrections; `is_user_edited` set per field |
| GET | `/resumes/{id}/preview?format=html` | read-only normalised view |

`GET /resumes/{id}/profile` (shape):

```json
{
  "contact": { "name": "", "email": "", "phone": "", "location": "", "links": [] },
  "summary": "…",
  "education": [{ "institution": "", "degree": "", "field": "", "start_year": 2023,
                  "end_year": 2027, "gpa": null, "evidence": "block:12" }],
  "experience": [{ "company": "", "title": "", "type": "internship",
                   "start": "2025-06-01", "end": "2025-08-31",
                   "bullets": [{ "id": "b1", "text": "…", "source": "block:31" }],
                   "technologies": [] }],
  "projects": [], "certifications": [], "achievements": [],
  "skills": [{ "raw": "React.js", "canonical": "React", "category": "framework",
               "evidence": "block:44" }],
  "parse_warnings": [{ "field": "gpa", "message": "Not found in resume" }]
}
```

## Chat (natural language → filters)

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/conversations` | create thread |
| GET | `/conversations` | list |
| GET | `/conversations/{id}/messages` | history |
| POST | `/conversations/{id}/messages` | `{content}` → **SSE stream** |
| GET | `/conversations/{id}/filters` | current filters + provenance + version |
| PATCH | `/conversations/{id}/filters` | manual chip edits (UI parity with NL) |
| POST | `/conversations/{id}/reset-filters` | |

**SSE contract** (`text/event-stream`), events:

```
event: delta        data: {"text":"Looking for backend roles in "}
event: filters      data: {"version":3,"filters":{...},"changed":["locations"],
                          "provenance":{"locations":{"source_message_id":"m_8","confidence":0.94}}}
event: followup     data: {"question":"Which graduation year should I filter for?","options":[2026,2027]}
event: search       data: {"run_id":"sr_…","status":"running"}
event: results      data: {"run_id":"sr_…","returned":20,"verified":18,
                          "unverified_available":4,"relaxed":[],
                          "items":[{"job":{…},"match":{…}}]}
event: done         data: {"message_id":"m_9","usage":{"in":812,"out":143}}
event: error        data: {"code":"llm_unavailable","message":"…"}
```

The `results` payload reuses the `POST /jobs/search` item shape (`{job, match}`), so the
client renders one item type for both paths.

Filter schema (closed — the LLM may only populate these):

```json
{
  "roles": ["backend engineer", "software engineer intern"],
  "role_families": ["software_engineering", "data_ml"],
  "locations": [{ "city": "Bengaluru", "country": "IN", "radius_km": 40 }],
  "work_modes": ["remote", "hybrid", "onsite"],
  "job_types": ["internship"],
  "experience_max_months": 6,
  "graduation_years": [2027],
  "stipend_min": { "amount": 20000, "currency": "INR", "period": "month" },
  "skills_required": ["MERN", "Python"],
  "skills_preferred": ["AWS"],
  "posted_within_days": 30,
  "include_keywords": [], "exclude_keywords": [], "exclude_companies": []
}
```

## Jobs

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/jobs` | paginated browse. `q`, `country` (ISO-2), `state`, `city`, `role_family` (repeatable), `salary_min` + `salary_currency`, `workplace`, `employment`, `source`, `posted_within_days`, `page`, `page_size` (≤48) → `{items, total, page, pages, has_more, filters}` |
| GET | `/jobs/locations` | country → state → city coverage tree with per-bucket counts plus `remote_count`/`total` |
| POST | `/jobs/search` | `{filters?, filters_version?, verify_top?:40}` → `search_run` with results (or `202` + SSE) |
| GET | `/jobs/search/{run_id}` | full run incl. `source_status`, `shortfall_reason`, counts |
| GET | `/jobs/{id}` | full JD, provenance, verification history, match (if in a run) |
| GET | `/jobs/{id}/match?run_id=` | score breakdown + explanation |
| POST | `/jobs/{id}/verify` | on-demand re-verification (rate-limited) |
| GET | `/jobs/facets` | counts by role family / location / type for the current filter set |
| POST | `/jobs/{id}/save` · DELETE | |
| GET | `/saved-jobs` | |
| POST | `/jobs/compare` | `{job_ids: [...]}` → side-by-side comparison |

Result item (trimmed):

```json
{
  "job_id": "…", "title": "Backend Engineer Intern", "company": {"name":"Acme","logo_url":null},
  "location": "Bengaluru, IN", "workplace_type": "hybrid", "employment_type": "internship",
  "posted_at": "2026-11-02T00:00:00Z", "posted_at_source": "greenhouse.first_published",
  "source": {"key":"greenhouse","name":"Greenhouse","url":"https://boards.greenhouse.io/acme"},
  "status": "open", "status_method": "board_api_200", "status_verified_at": "2026-11-18T09:12:00Z",
  "match": { "score": 87, "eligibility": "eligible",
             "subscores": {"skills":38,"experience":17,"education":15,"location":15,"role_type":10},
             "matching_skills": ["Python","FastAPI","PostgreSQL"],
             "missing_skills": ["Kubernetes"],
             "concerns": ["Requires 1+ year; you have 8 months of internships"],
             "explanation": "…" },
  "apply_url": "https://boards.greenhouse.io/acme/jobs/123"
}
```

Search-run envelope:

```json
{ "run_id":"sr_1", "requested":20, "returned":9, "verified":9, "unverified_available":7,
  "shortfall_reason":"Only 9 roles matched all criteria and passed verification.",
  "source_status":[{"key":"greenhouse","status":"ok","companies":402,"jobs":18422}],
  "filters_version":3, "duration_ms":4180, "items":[] }
```

## Tailoring

Plan creation is a dry run: it stores proposed and blocked edits and generates **nothing**.
Generation requires an explicit `{"approved": true}` body. The original file is never modified.

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/tailorings` | `{resume_id, job_id, approved?:false, force?:false}` → plan. Reuses an existing pending/ready plan for the same pair unless `force`. `approved:true` plans and generates in one call |
| GET | `/tailorings` | history for the signed-in user |
| GET | `/tailorings/{id}` | status, edits (accepted/rejected/blocked), limitations, accuracy report, preview URLs |
| POST | `/tailorings/{id}/generate` | `{approved:true}` (schema rejects `false`) → applies accepted edits, stores outputs, renders previews |
| PATCH | `/tailorings/{id}/edits/{edit_id}` | `{status:"accepted"\|"rejected"}`. Blocked edits cannot be accepted; editing a ready plan marks it `pending_approval` with `dirty:true` |
| POST | `/tailorings/{id}/regenerate` | re-applies the current accepted set (requires prior approval) |
| GET | `/tailorings/{id}/preview/{page}` | PNG preview of the tailored output |
| GET | `/tailorings/{id}/download?format=pdf\|docx` | streamed file; `404` when that format was not produced |
| DELETE | `/tailorings/{id}` | deletes the tailoring and its generated artifacts |

Strategies: `docx_surgical` (words changed in place; styles, numbering, headers/footers,
media and `sectPr` are hash-checked), `pdf_patch` (redact + re-insert inside the original
box, shrinking at most 8%; non-fitting edits are refused), `pdf_rebuild` (no usable text
layer; documented low-fidelity rebuild, editable DOCX is the primary output).

Plan response excerpt:

```json
{
  "status": "pending_approval",
  "strategy": "docx_surgical",
  "resume": { "display_name": "Jane - backend", "fidelity_class": "high" },
  "job": { "title": "Backend Intern", "company": "Acme" },
  "edit_plan": {
    "limits": ["Only sections that already exist are rewritten …"],
    "notes": ["Deterministic improvements only: …"],
    "gaps": ["Kubernetes"]
  },
  "accuracy_report": { "checked": 8, "proposed": 6, "blocked": 2 },
  "changes_summary": { "accepted": 6, "blocked": 2, "applied": 0 },
  "edits": [
    { "id": "…", "edit_type": "reorder", "source": "deterministic",
      "before_text": "React, TypeScript, Python, FastAPI",
      "after_text": "Python, FastAPI, React, TypeScript",
      "status": "accepted", "applied": false },
    { "id": "…", "status": "blocked",
      "blocked_reason": "Skill(s) not present anywhere in your resume were not added: Kubernetes." }
  ],
  "downloads": { "docx": false, "pdf": false },
  "preview_urls": []
}
```

`edit_plan.gaps` are skills the posting mentions that the resume does not claim. They are
surfaced to the user and never inserted. PDF previews and PDF export of DOCX require
LibreOffice on the server; without it the DOCX download is still produced and the
workspace explains why previews are missing.

## Profile & settings

| Method | Path | Notes |
| --- | --- | --- |
| PATCH | `/me` | name, headline |
| GET/PUT | `/me/settings` | theme, `hide_unverified`, default filters |
| GET | `/me/export` | full data export (JSON + files) |
| DELETE | `/me` | account deletion with confirmation phrase |

## Admin / ops (role-gated, disabled in public deployments)

`GET /sources` · `POST /sources/{key}/sync` · `GET /sources/{key}/companies` ·
`POST /sources/{key}/companies` (add board token) · `GET /health` · `GET /metrics`.

## Rate limits (defaults, per user unless noted)

| Scope | Limit |
| --- | --- |
| `/auth/*` (per IP) | 10 / 10 min |
| `POST /resumes` | 6 / hour |
| `POST /conversations/{id}/messages` | 30 / hour, 200 / day |
| `POST /jobs/search` | 20 / hour |
| `POST /tailoring` | 10 / hour |
| `GET /jobs/{id}/verify` | 30 / hour |
