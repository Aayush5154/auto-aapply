# Data model

PostgreSQL 16. Extensions: `pg_trgm` (fuzzy dedupe / search), `citext` (email),
`unaccent`. `pgvector` is optional and not required.

```
users ──┬── sessions
        ├── candidate_profiles
        ├── resumes ──┬── resume_documents      (layout model per file)
        │             ├── profile_items         (education/experience/projects/…)
        │             └── resume_skills
        ├── conversations ── messages
        ├── search_runs ── matches ── jobs
        ├── saved_jobs
        └── tailored_resumes ── tailoring_edits

job_sources ── source_companies ── jobs ── companies
                                    └── job_requirements
                    jobs ── job_aliases (dedupe groups)
```

Every user-owned table carries `user_id` (directly or via a parent FK) and is
accessed exclusively through repositories that filter on it.

## 1. Identity

### `users`
| column | type | notes |
| --- | --- | --- |
| id | uuid pk | |
| email | citext unique not null | normalised lowercase |
| password_hash | text not null | Argon2id |
| full_name | text | |
| is_active | bool default true | |
| email_verified_at | timestamptz | |
| settings | jsonb default `{}` | theme, locale, notification prefs, `allow_unverified_jobs` |
| created_at / updated_at / last_login_at | timestamptz | |

### `sessions`
| column | type | notes |
| --- | --- | --- |
| id | uuid pk | |
| user_id | uuid fk → users on delete cascade | |
| refresh_token_hash | text unique | SHA-256 of token; raw token never stored |
| family_id | uuid | rotation family for reuse detection |
| user_agent / ip_hash | text | |
| expires_at / revoked_at / replaced_by | | |

## 2. Candidate knowledge

### `candidate_profiles` (1:1 with user)
`user_id pk`, `headline`, `summary`, `total_experience_months int`,
`current_location`, `preferred_locations text[]`, `work_modes text[]`
(`remote|hybrid|onsite`), `graduation_year smallint`, `degree_level enum`,
`field_of_study`, `institution`, `links jsonb`, `availability_date`,
`expected_stipend_min numeric`, `job_types text[]`, `updated_at`.

Relational fields because they are **hard eligibility inputs** — they must be
queryable and typed, not buried in JSON.

### `resumes`
| column | type | notes |
| --- | --- | --- |
| id | uuid pk | |
| user_id | uuid fk | |
| display_name | text | e.g. "SDE resume v3" |
| original_filename | text | as uploaded, display only |
| storage_key | text | `storage/uploads/{user}/{uuid}.pdf` |
| mime_type / size_bytes / sha256 | | sha256 dedupes re-uploads per user |
| source_format | enum `pdf|docx` | |
| page_count int | | |
| parse_status | enum `pending|parsing|parsed|failed|needs_review` | |
| parse_error | text | user-safe message |
| fidelity_class | enum `high|medium|low` | drives tailoring strategy (§ RESUME-FIDELITY) |
| is_primary | bool | |
| deleted_at | timestamptz | soft delete; blobs purged by worker |

### `resume_documents`
The preserved layout model — **this is what makes tailoring possible**.
| column | type | notes |
| --- | --- | --- |
| resume_id | uuid fk unique | |
| blueprint_version | int | bump when extractor changes |
| page_geometry | jsonb | page size, margins, columns, gutters, per-page offsets |
| style_tokens | jsonb | fonts used, sizes, weights, colours, heading styles, embedded font refs |
| blocks | jsonb | ordered content blocks: `{id, kind, section, bbox|paragraph_ref, spans[], reading_order, editable}` |
| fidelity_report | jsonb | what was preserved vs. approximated at parse time |
| extracted_text | text | plain-text mirror for search/LLM |

### `profile_items` (ordered, document-derived content)
`id`, `resume_id`, `user_id`, `kind enum (education|experience|internship|project|certification|achievement|award|publication|volunteer)`,
`title`, `organization`, `location`, `start_date date`, `end_date date`,
`is_current bool`, `bullets jsonb[]` (`{id, text, source_ref}`),
`technologies text[]`, `url`, `sort_order int`, `source_ref jsonb`
(block/paragraph id + char span), `confidence numeric`, `is_user_edited bool`.

### `resume_skills`
`id`, `resume_id`, `user_id`, `raw_name`, `canonical_name`, `category`
(`language|framework|database|cloud|tool|soft|domain`), `evidence_ref jsonb`
(where in the resume it appears), `source enum (parsed|user)`, `sort_order`.
The **fact ledger** for tailoring is: this table + `profile_items` + contact
data. Anything not in the ledger cannot appear as a claim in a tailored resume.

## 3. Conversation & filters

### `conversations`
`id`, `user_id`, `title`, `created_at`, `last_message_at`, `archived_at`.

### `messages`
`id`, `conversation_id`, `user_id`, `role enum (user|assistant|system|tool)`,
`content text`, `tool_calls jsonb`, `citations jsonb` (job ids referenced),
`token_usage jsonb`, `created_at`.

### `search_filters` (versioned — enables "change the location to Pune")
`id`, `user_id`, `conversation_id`, `version int`, `filters jsonb`, `created_at`.
`filters` follows the closed schema in `docs/API.md` (`roles`, `locations`,
`work_modes`, `job_types`, `experience_max_months`, `graduation_years`,
`stipend_min`, `skills_required`, `skills_preferred`, `posted_within_days`,
`exclude_companies`, `include_keywords`, `exclude_keywords`). Every field
carries provenance: `{value, confidence, source_message_id}` in a parallel
`provenance jsonb` map so the UI can show *why* a filter exists.

## 4. Job graph

### `job_sources`
`id`, `key unique` (`greenhouse`), `display_name`, `kind enum
(ats_board|aggregator|company_page)`, `base_url`, `enabled bool`,
`config jsonb`, `attribution_text`, `last_sync_at`, `health jsonb`
(`{status, consecutive_failures, last_error}`).

### `source_companies` (board registry — the fan-out list)
`id`, `source_id`, `board_token` (e.g. `stripe`, `leverdemo`, an Ashby org slug),
`company_name`, `company_domain`, `logo_url`, `enabled`, `priority smallint`,
`last_synced_at`, `jobs_seen int`, unique `(source_id, board_token)`.

Greenhouse/Lever/Ashby have **no global search endpoint** — discovery is a
fan-out over a curated registry of company board tokens, seeded from public
lists and user-submitted companies. This is stated honestly in the UI as
"companies we index", not "all jobs on the internet".

### `companies`
`id`, `name`, `normalized_name`, `domain`, `logo_url`, unique `(normalized_name, domain)`.

### `jobs`
| column | type | notes |
| --- | --- | --- |
| id | uuid pk | |
| company_id | uuid fk | |
| source_id / source_company_id | uuid fk | provenance |
| external_id | text | provider's id |
| dedupe_key | text | hash(normalized company + title + location) |
| canonical_job_id | uuid null | points at the primary listing when duplicated |
| title / title_normalized | text | |
| description_html / description_text | text | sanitised HTML + plain text |
| location_raw | text | exactly as the source gave it |
| locations | jsonb | `[{city, region, country, is_remote}]` |
| workplace_type | enum `remote|hybrid|onsite|unknown` | |
| employment_type | enum `internship|full_time|part_time|contract|temporary|unknown` | |
| experience_min_months / experience_max_months | int null | from JD extraction |
| salary_min / salary_max / currency / period | numeric/text | **only if the source provides it** |
| stipend_is_estimated | bool default false | always false in Phase 1 — never infer |
| posted_at | timestamptz null | source-provided only |
| posted_at_field | text | which source field it came from |
| source_updated_at | timestamptz null | e.g. Greenhouse `updated_at` |
| first_seen_at / last_seen_at | timestamptz not null | our observations |
| application_url | text not null | official apply URL |
| source_url | text | board listing URL |
| status | enum `open|closed|unverified|stale` | see state machine |
| status_verified_at | timestamptz null | |
| status_method | text null | `board_api_present` / `board_api_404` / `http_head` / `none` |
| status_detail | text | e.g. "403 from Cloudflare — cannot confirm" |
| raw | jsonb | untouched provider payload (audit/debug) |
| is_indexed | bool | excluded when closed/stale |

Constraints: `unique (source_id, external_id)`, index on
`(status, is_indexed, posted_at desc)`, GIN on `to_tsvector(title || description)`,
GIN trigram on `title_normalized`, index on `dedupe_key`.

### `job_requirements` (cached JD extraction)
`job_id pk`, `skills_required text[]`, `skills_preferred text[]`,
`min_years numeric`, `max_years numeric`, `degree_level`,
`graduation_years smallint[]`, `sponsorship bool null`,
`extraction_method enum (llm|heuristic)`, `extracted_at`, `source_hash`.
Re-extracted only when `source_hash` changes — cost control.

## 5. Search, matching, saves

### `search_runs`
`id`, `user_id`, `conversation_id`, `filters_snapshot jsonb`,
`candidate_count int`, `verified_count int`, `returned_count int`,
`source_status jsonb`, `shortfall_reason text`, `duration_ms`, `created_at`.

### `matches`
`id`, `search_run_id`, `user_id`, `job_id`, `score smallint`,
`subscores jsonb` (`skills/experience/education/location/role_type`),
`eligibility enum`, `score_cap_applied smallint`, `cap_reason text`,
`matching_skills text[]`, `missing_skills text[]`, `relevant_experience jsonb`,
`concerns text[]`, `explanation text`, `rank int`, `created_at`.
Unique `(search_run_id, job_id)`; index `(user_id, created_at desc)`.

### `saved_jobs`
`user_id`, `job_id`, `note`, `created_at`, pk `(user_id, job_id)`.

## 6. Tailoring

### `tailored_resumes`
`id`, `user_id`, `resume_id`, `job_id`, `status enum
(draft|pending_approval|generating|ready|failed|rejected)`,
`strategy enum (docx_surgical|pdf_patch|pdf_rebuild|html_rebuild)`,
`edit_plan jsonb`, `accuracy_report jsonb`, `fidelity_report jsonb`,
`changes_summary jsonb`, `output_docx_key`, `output_pdf_key`,
`page_count_delta int`, `approved_at`, `generated_at`, `model_meta jsonb`,
`parent_id uuid null` (regenerations form a chain).

### `tailoring_edits`
`id`, `tailored_resume_id`, `block_ref jsonb`, `edit_type enum
(rephrase|reorder|emphasise|keyword_align|ats_cleanup|summary_rewrite)`,
`before_text`, `after_text`, `evidence jsonb` (source spans that justify it),
`status enum (proposed|accepted|rejected|blocked)`, `blocked_reason text`,
`applied bool`.

Blocked edits are **stored and shown**, not silently dropped — the UI's
"not changed for accuracy" panel is a trust feature.

## 7. Governance

### `audit_logs`
`id`, `user_id null`, `action`, `entity_type`, `entity_id`, `metadata jsonb`,
`ip_hash`, `request_id`, `created_at`. Index `(user_id, created_at desc)`.

### `background_jobs`
`id`, `kind`, `payload jsonb`, `status (queued|running|done|failed)`,
`attempts`, `run_after`, `locked_at`, `last_error`. Enables retries and a
visible "syncing boards" state without Redis.

## 8. Data isolation rules

1. No endpoint accepts a `user_id`; it is derived from the session.
2. Repository methods require a `user_id` argument (enforced by a base class signature, not convention).
3. Cross-user access returns `404`, never `403` — no existence leaks.
4. Generated files are addressed by opaque UUID and streamed through the API with ownership checks.
5. Deletion cascade: `users` → resumes → blobs + documents + generated files, logged in `audit_logs`.
