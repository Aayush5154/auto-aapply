# Job discovery engine

## 1. Verified source facts (probed 2026-11-18)

These were checked against live endpoints, not assumed. The adapter design below
follows what the APIs actually return.

| Source | Endpoint | Auth | Verified behaviour relevant to us |
| --- | --- | --- | --- |
| **Greenhouse** | `https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true` | none | Returns `jobs[]` with `id`, `title`, `absolute_url`, `company_name`, `location.name`, `updated_at`, `first_published`. `content=true` adds HTML `content` (escaped). |
| **Greenhouse (single)** | `.../boards/{token}/jobs/{id}` | none | **200** with `content` for a live job; **404 `{"status":404,"error":"Job not found"}`** for a removed job → authoritative closure signal. |
| **Lever** | `https://api.lever.co/v0/postings/{company}?mode=json` | none | JSON array; `id`, `text`, `categories.{location,commitment,team,department,allLocations}`, `createdAt` (epoch ms), `descriptionPlain`, `description`, `hostedUrl`, `applyUrl`. Removed postings disappear from the array. |
| **Ashby** | `https://api.ashbyhq.com/posting-api/job-board/{org}?includeCompensation=true` | none | `jobs[]` with `id`, `title`, `location`, `secondaryLocations[]`, `employmentType`, `publishedAt`, **`isListed`**, `isRemote`, `workplaceType`, `jobUrl`, `applyUrl`, `descriptionHtml`, `descriptionPlain`. Filter `isListed === false`. |
| **SmartRecruiters** | `https://api.smartrecruiters.com/v1/companies/{company}/postings?limit=100` | none | `content[]` with `id`, `name`, `releasedDate`, `location.{city,region,country,remote,hybrid,fullLocation}`, `department`, `refNumber`. |
| **Workable** | `https://apply.workable.com/api/v1/widget/accounts/{sub}?details=true` | none | `jobs[]`; some accounts legitimately return an empty list. |
| **Remotive** | `https://remotive.com/api/remote-jobs` | none | Aggregator; attribution + link-back required by their terms. |
| **Arbeitnow** | `https://www.arbeitnow.com/api/job-board-api` | none | Paginated `data[]` (three pages walked); heavy on EU/German roles. |
| **Himalayas** | `https://himalayas.app/jobs/api?limit=20&offset=` | none | Remote-only; 20 per page (newest 400 walked in parallel); `guid`, `applicationLink`, epoch `pubDate`, optional salary + currency + period. |
| **Remote OK** | `https://remoteok.com/api` | none | JSON array with a legal object first; `id`, `epoch`, `position`, `company`, `location`, `salary_min/max` (0 = unstated), no currency field. Attribution required. |
| **Jobicy** | `https://jobicy.com/api/v2/remote-jobs?count=&geo=` | none | `apac` + `anywhere` feeds merged; `jobGeo`, `jobType[]`, `pubDate`, optional annual salary. No India-only slug. |
| **Working Nomads** | `https://www.workingnomads.com/api/exposed_jobs/` | none | Remote-only JSON list; `url`, `title`, `company_name`, `category_name`, `tags` (comma string), `location` (region), ISO `pub_date`. About 40 listings. |
| **We Work Remotely** | `https://weworkremotely.com/categories/{category}.rss` | none | Ten category RSS feeds merged and deduped by link; title is `Company: Role`; `region`, `category`, RFC-822 `pubDate`; items older than 60 days are dropped. ~850 fresh listings. |
| **Adzuna** (optional) | `https://api.adzuna.com/v1/api/jobs/{country}/search/{page}` | `ADZUNA_APP_ID` + `ADZUNA_APP_KEY` | Registered only when both credentials are set; three pages of 50; local-currency salaries. |
| **Jooble** (optional) | `https://jooble.org/api/{key}` (POST) | `JOOBLE_API_KEY` | Registered only when the key is set; ten role queries against `JOOBLE_LOCATION` (default `India`); snippet text, `updated` timestamp, aggregator links. |
| **JSearch** (optional) | `https://jsearch.p.rapidapi.com/search` | `JSEARCH_API_KEY` | Registered only when the key is set; licensed LinkedIn/Indeed/Glassdoor feed via RapidAPI (no scraping); eight role queries, `JSEARCH_COUNTRY` (default `in`), past week. |

Optional keys live in `apps/api/.env` / the project `.env`. A key-gated
adapter is never registered without its key, so the UI status panel shows only
sources that can actually return listings.

The seeded ATS registry also includes India-focused boards (Groww, InMobi,
Slice, Glance, HighRadius, HackerRank, Druva, Databricks, Stripe, MongoDB,
Toast, Fivetran on Greenhouse; Meesho, CRED, Zeta, Mindtickle, Paytm, Porter,
Newton on Lever), so Indian startup roles are covered alongside global
employers. Global boards such as ClickHouse run on the same adapters.

> **Terms compliance:** every provider keeps its attribution text in
> `job_sources.attribution_text`; the UI renders it on results and detail pages.
> We link out to the original posting and never re-host full descriptions as a
> substitute for the source. A source can be disabled with one flag if a
> provider's terms change.

### Why a company registry is required

Greenhouse, Lever and Ashby are *per-company* APIs with no global search. There
is no legitimate "give me every Greenhouse job" endpoint. Therefore:

* `source_companies` holds board tokens (e.g. `stripe`, `figma`, `postman`).
* Seeded from public community lists of company board slugs, then grown by a
  "suggest a company" affordance and by resolving pasted careers URLs.
* The UI states coverage honestly: *"Searching 412 companies on Greenhouse,
  Lever and Ashby, plus 3 aggregators — updated 6 minutes ago."*
* A nightly worker syncs each board (bounded concurrency, ~4 req/s per host,
  ETag/`If-None-Match` where supported), persisting only changed jobs.

This avoids both fabrication and the lie of "we search the whole internet".

## 2. Adapter interface

```python
class JobSource(Protocol):
    key: str
    kind: Literal["ats_board", "aggregator", "company_page"]

    async def list_companies(self) -> list[CompanyRef]: ...      # optional discovery
    async def fetch_board(self, ref: CompanyRef,
                          cursor: str | None = None) -> BoardPage: ...
    async def fetch_job(self, ref: CompanyRef, external_id: str) -> RawJob | None: ...
    async def verify(self, job: StoredJob) -> VerificationResult: ...
```

`BoardPage` = `{jobs: list[RawJob], next_cursor, etag, fetched_at}`.
`RawJob` is a normalised DTO with **nullable** freshness/salary fields — the
adapter must never invent a missing value. Each adapter is a thin,
fixture-tested translator; all shared logic lives in `services/jobs/`.

Adding a provider = one file + one registry entry + fixtures. No changes to
search, ranking, verification or the UI.

## 3. Ingestion pipeline

```
scheduler ─► load enabled source_companies (priority order)
          ─► fetch_board (concurrency 8, timeout 15s, retry ≤3 w/ backoff)
          ─► normalise → sanitise HTML → upsert by (source_id, external_id)
          ─► dedupe_key → detect duplicates across boards
          ─► enqueue JD requirement extraction for new/changed jobs only
          ─► update source_company.last_synced_at, health, jobs_seen
```

* **Upsert semantics:** new → insert with `first_seen_at`, `status=unverified`.
  Existing → refresh mutable fields, `last_seen_at=now()`.
* **Disappearance rule:** a job missing from a board feed for **two consecutive
  syncs** is marked `closed` (`status_method=board_api_absent`). One miss may be
  a transient pagination hiccup; two is signal.
* Freshness is recomputed on every sync: `freshness = posted_at` if provided,
  else `first_seen_at` is shown **as "first seen by us"**, never as a posting date.

## 4. Verification state machine

```
                 ┌──────────────┐
   ingest ──────►│  unverified  │◄──── fetch error / 403 / 429 / timeout
                 └──────┬───────┘
        authoritative   │   authoritative
        presence/200    │   404/410 or absent ×2
                 ┌──────▼───────┐        ┌──────────┐
                 │     open     │        │  closed  │──► excluded from results
                 └──────┬───────┘        └──────────┘
                        │ > 30 days unseen & unverifiable
                 ┌──────▼───────┐
                 │    stale     │──► excluded, retained in DB
                 └──────────────┘
```

**Rules**

1. Only an authoritative provider signal sets `open`: the job is present in the
   board feed *and* (for sources that support it) its detail endpoint returns 200.
2. Only an authoritative signal sets `closed`: detail endpoint 404/410, or
   absence from two consecutive full feeds.
3. An HTTP 200 on a generic careers page proves **nothing** — many ATS pages
   return 200 for expired requisitions. It is recorded as a weak signal and the
   job stays `unverified`.
4. 403/429/timeouts/JS-only pages → `unverified`, never `closed`. Anti-bot
   protection is not evidence of closure.
5. Every job in the UI shows `status`, `status_method`, and `status_verified_at`
   ("Verified open · 12 minutes ago · Greenhouse API", or
   "Not verified · source blocked automated checks 2 h ago").

Unknown is a first-class state. `docs/ARCHITECTURE.md` §5 caps eligibility, and
`unverified` jobs are shown below verified ones with a visible badge (users can
hide them in settings, which is the default for the "verified only" toggle).

## 5. Deduplication

Two levels:

1. **Exact:** `unique(source_id, external_id)` on ingest.
2. **Cross-source:** `dedupe_key = sha256(company_normalized | title_normalized |
   primary_location_normalized)` plus trigram similarity ≥ 0.72 on
   `title_normalized` within the same company. Winner (canonical) is chosen by:
   official ATS source > aggregator, then earliest `posted_at`, then richest
   description. Losers are retained with `canonical_job_id` set and hidden from
   results, so a later re-sync doesn't resurrect duplicates.

Company normalisation strips legal suffixes (`Inc`, `Ltd`, `GmbH`), title
normalisation strips seniority noise only when it doesn't change eligibility
(`(Remote)`, `- 2026`, location suffixes) — never "Senior" vs "Junior".

## 6. Freshness policy

| Situation | Display |
| --- | --- |
| Source gives `posted_at` | "Posted 4 days ago · Greenhouse" |
| Source gives only `updated_at` | "Updated 2 days ago by source · posted date not provided" |
| No date at all | "Posting date not provided by source" |
| We first saw it recently but no date | "First seen by AutoApply 3 days ago" — explicitly labelled as *our* observation |

Ranking uses `posted_at` when present; otherwise a small recency bonus based on
`first_seen_at` only if the source is known to publish fresh jobs daily. Missing
dates are **never** imputed with a fabricated value, and are never displayed as
"recently posted".

## 7. Search → ranking pipeline

```
filters (from chat) ──► SQL recall (FTS + structured predicates, LIMIT 500)
                    ──► per-job scoring (deterministic, no LLM)
                    ──► dedupe collapse
                    ──► verify top 24 (bounded concurrency 24, 4s timeout)
                    ──► drop closed → re-rank
                    ──► take 20 → batched explanation generation
                    ──► persist search_run + matches → return
```

* Recall uses hard filters only where the user's intent is hard (`remote only`,
  `internships only`, `graduation year`). Soft preferences (skills, keywords)
  affect score, not recall — so a strong candidate is never filtered out by an
  over-strict keyword match.
* If verified results < 20, the response carries
  `shortfall_reason` and the UI says: *"Only 9 roles matched all criteria and
  passed verification. 7 more are unverified — show them?"* No padding.
* Verification results are cached: open jobs are skipped for 6 h, and
  aggregator links (which can never become "open") are re-checked at most once
  per hour, so repeated searches stay fast.

### Scoring detail

```
skills     40  = 100 * (0.7*required_cov + 0.3*preferred_cov)
                  required_cov = matched_required / total_required
                  (aliases & taxonomy collapse; embedding only if enabled)
experience 20  = full if within [min,max]; linear decay below min;
                  hard gate if candidate < 0.5*min
education  15  = degree-level fit; graduation year in set → full
location   15  = remote→1.0; same metro→1.0; same country→0.7;
                  relocation-willing→0.6; else 0
role_type  10  = employment type match + role-family similarity
```

`eligibility` is computed from hard predicates first and applied as a cap
(100/75/35/60 for insufficient info). `score_cap_applied` and `cap_reason` are
stored so the UI can explain: *"Skills fit is excellent; this role requires a
2026 graduate and you graduate in 2027."*

Every card shows matching skills, missing skills, relevant experience, concerns
and a one-paragraph explanation grounded in the breakdown — the LLM is given the
numbers and told not to change them.

## 8. Failure behaviour

| Failure | User-visible result |
| --- | --- |
| One source down | Results from others + non-blocking banner naming the source |
| All sources down, cache warm | Cached results with "last updated" timestamp, clearly marked |
| All sources down, cache cold | Explicit error with retry, never an empty "no jobs" lie |
| Verification budget exceeded | Remaining jobs returned as `unverified`, labelled |
| LLM unavailable | Explanations fall back to template-generated text; ranking unaffected |

## 9. Testing

* Adapter contract tests against **recorded** fixtures (`tests/fixtures/jobs/{source}/*.json`) — including 404-for-removed-job and `isListed:false` cases.
* Unit tests for normalisation, dedupe keys, freshness labels and the scoring matrix (table-driven: every eligibility combination).
* Live smoke test (`-m live`, opt-in, not in CI) hitting one board per provider.
* A clearly labelled `fixtures` source is available **only** in test/dev for UI work and is disabled by an env guard in production.
