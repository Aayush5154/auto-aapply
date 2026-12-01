"use client";

import { Compass, Filter, RefreshCw, Search, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";

import { JobCard } from "@/components/job-card";
import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  InlineNotice,
  Input,
  Skeleton,
  cn,
} from "@/components/ui";
import { apiFetch, ApiError } from "@/lib/api";
import type {
  BrowseResponse,
  Job,
  LocationOptions,
  SearchResponse,
  SourceCoverage,
  SourceOut,
} from "@/lib/types";

const ROLE_FAMILIES = [
  { value: "", label: "All role types" },
  { value: "software_engineering", label: "Software engineering" },
  { value: "data_ml", label: "Data & ML" },
  { value: "devops_security", label: "DevOps & security" },
  { value: "product", label: "Product" },
  { value: "design", label: "Design" },
  { value: "qa", label: "QA & testing" },
  { value: "finance_accounting", label: "Finance & accounting" },
  { value: "sales_marketing", label: "Sales & marketing" },
  { value: "operations", label: "Operations" },
  { value: "people_hr", label: "People & HR" },
  { value: "customer_support", label: "Customer support" },
  { value: "legal", label: "Legal & compliance" },
];

const WORKPLACE_OPTIONS = [
  { value: "", label: "Any workplace" },
  { value: "remote", label: "Remote" },
  { value: "hybrid", label: "Hybrid" },
  { value: "onsite", label: "On-site" },
];

const EMPLOYMENT_OPTIONS = [
  { value: "", label: "Any job type" },
  { value: "internship", label: "Internship" },
  { value: "full_time", label: "Full-time" },
  { value: "part_time", label: "Part-time" },
  { value: "contract", label: "Contract" },
];

const POSTED_OPTIONS = [
  { value: "", label: "Any posting date" },
  { value: "3", label: "Last 3 days" },
  { value: "7", label: "Last 7 days" },
  { value: "14", label: "Last 14 days" },
  { value: "30", label: "Last 30 days" },
];

const CURRENCY_OPTIONS = ["INR", "USD", "EUR", "GBP"] as const;
const FAMILY_LABELS = Object.fromEntries(
  ROLE_FAMILIES.filter((family) => family.value).map((family) => [family.value, family.label]),
);

type BrowseForm = {
  q: string;
  country: string;
  state: string;
  city: string;
  roleFamily: string;
  salaryMin: string;
  salaryCurrency: string;
  workplace: string;
  employment: string;
  source: string;
  postedDays: string;
};

const BLANK_FORM: BrowseForm = {
  q: "",
  country: "",
  state: "",
  city: "",
  roleFamily: "",
  salaryMin: "",
  salaryCurrency: "INR",
  workplace: "",
  employment: "",
  source: "",
  postedDays: "",
};

function salaryLabel(amount: number, currency: string): string {
  const symbols: Record<string, string> = { INR: "₹", USD: "$", EUR: "€", GBP: "£" };
  const symbol = symbols[currency] ?? "";
  if (currency === "INR" && amount >= 100_000) {
    return `${symbol}${Number((amount / 100_000).toFixed(1))} LPA+`;
  }
  if (amount >= 1000) return `${symbol}${Number((amount / 1000).toFixed(0))}k+`;
  return `${symbol}${amount}+`;
}

export default function DiscoverPage() {
  const [runId, setRunId] = useState<string | null>(null);
  const [run, setRun] = useState<SearchResponse | null>(null);
  const [browse, setBrowse] = useState<BrowseResponse | null>(null);
  const [locations, setLocations] = useState<LocationOptions | null>(null);
  const [sources, setSources] = useState<SourceOut[]>([]);
  const [coverage, setCoverage] = useState<SourceCoverage | null>(null);
  const [form, setForm] = useState<BrowseForm>(BLANK_FORM);
  const [applied, setApplied] = useState<BrowseForm>(BLANK_FORM);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    setRunId(params.get("run_id"));
    setReady(true);
  }, []);

  useEffect(() => {
    apiFetch<LocationOptions>("/jobs/locations")
      .then(setLocations)
      .catch(() => undefined);
    apiFetch<SourceOut[]>("/sources")
      .then(setSources)
      .catch(() => undefined);
    apiFetch<SourceCoverage>("/sources/coverage")
      .then(setCoverage)
      .catch(() => undefined);
  }, []);

  const loadBrowse = useCallback(async (values: BrowseForm, pageNumber: number) => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({
        page: String(pageNumber),
        page_size: "24",
      });
      if (values.q.trim()) params.set("q", values.q.trim());
      if (values.country) params.set("country", values.country);
      if (values.state) params.set("state", values.state);
      if (values.city) params.set("city", values.city);
      if (values.roleFamily) params.set("role_family", values.roleFamily);
      if (values.salaryMin) {
        params.set("salary_min", values.salaryMin);
        if (values.salaryCurrency) params.set("salary_currency", values.salaryCurrency);
      }
      if (values.workplace) params.set("workplace", values.workplace);
      if (values.employment) params.set("employment", values.employment);
      if (values.source) params.set("source", values.source);
      if (values.postedDays) params.set("posted_within_days", values.postedDays);
      const data = await apiFetch<BrowseResponse>(`/jobs?${params.toString()}`);
      setBrowse(data);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not load jobs.");
    } finally {
      setLoading(false);
    }
  }, []);

  const loadRun = useCallback(async (id: string) => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiFetch<SearchResponse>(`/jobs/search/${id}`);
      setRun(data);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not load this search.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!ready) return;
    if (runId) void loadRun(runId);
    else void loadBrowse(applied, page);
  }, [ready, runId, applied, page, loadBrowse, loadRun]);

  const selectedCountry = locations?.countries.find((country) => country.code === form.country);
  const selectedState = selectedCountry?.states.find((state) => state.name === form.state);
  const cityOptions = selectedState?.cities ?? selectedCountry?.cities ?? [];

  function applyFilters() {
    if (runId) {
      setRunId(null);
      setRun(null);
      window.history.replaceState(null, "", "/discover");
    }
    setApplied({ ...form });
    setPage(1);
  }

  function applyPatch(patch: Partial<BrowseForm>) {
    setForm((current) => ({ ...current, ...patch }));
    setApplied((current) => ({ ...current, ...patch }));
    setPage(1);
  }

  function clearAll() {
    setForm({ ...BLANK_FORM });
    setApplied({ ...BLANK_FORM });
    setPage(1);
  }

  function goToPage(target: number) {
    setPage(target);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  const chips = useMemo(() => {
    const result: { key: string; label: string; clear: Partial<BrowseForm> }[] = [];
    if (applied.q.trim()) {
      result.push({ key: "q", label: `“${applied.q.trim()}”`, clear: { q: "" } });
    }
    if (applied.roleFamily) {
      result.push({
        key: "role",
        label: FAMILY_LABELS[applied.roleFamily] ?? applied.roleFamily,
        clear: { roleFamily: "" },
      });
    }
    if (applied.city || applied.state || applied.country) {
      const country = locations?.countries.find((item) => item.code === applied.country);
      const label = [applied.city || applied.state, country?.name].filter(Boolean).join(", ");
      result.push({
        key: "location",
        label: label || applied.country,
        clear: { country: "", state: "", city: "" },
      });
    }
    if (applied.salaryMin) {
      result.push({
        key: "salary",
        label: salaryLabel(Number(applied.salaryMin), applied.salaryCurrency),
        clear: { salaryMin: "" },
      });
    }
    if (applied.workplace) {
      result.push({
        key: "workplace",
        label: WORKPLACE_OPTIONS.find((item) => item.value === applied.workplace)?.label ?? applied.workplace,
        clear: { workplace: "" },
      });
    }
    if (applied.employment) {
      result.push({
        key: "employment",
        label: EMPLOYMENT_OPTIONS.find((item) => item.value === applied.employment)?.label ?? applied.employment,
        clear: { employment: "" },
      });
    }
    if (applied.source) {
      const source = sources.find((item) => item.key === applied.source);
      result.push({
        key: "source",
        label: source?.display_name ?? applied.source,
        clear: { source: "" },
      });
    }
    if (applied.postedDays) {
      result.push({
        key: "posted",
        label: `Last ${applied.postedDays} days`,
        clear: { postedDays: "" },
      });
    }
    return result;
  }, [applied, locations, sources]);

  const items = run?.items ?? [];
  const verified = items.filter((item) => item.job.status === "open");
  const unverified = items.filter((item) => item.job.status !== "open");
  const browseJobs = browse?.items ?? [];
  const browseVerified = browseJobs.filter((job) => job.status === "open");
  const browseUnverified = browseJobs.filter((job) => job.status !== "open");

  return (
    <div className="container-page py-6 md:py-8">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-serif text-3xl tracking-tight">Discover</h1>
          <p className="mt-1 text-sm text-muted">
            Real listings from employer boards and public job feeds. Verified roles first;
            unverified always separated and labelled.
          </p>
        </div>
        {runId && (
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              setRunId(null);
              setRun(null);
              window.history.replaceState(null, "", "/discover");
            }}
          >
            <RefreshCw size={14} /> Back to browsing
          </Button>
        )}
      </div>

      {!runId && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            applyFilters();
          }}
          className="surface-card mt-4 space-y-3 p-4"
        >
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-[14rem] flex-1">
              <Search
                size={15}
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
              />
              <Input
                value={form.q}
                onChange={(event) => setForm((current) => ({ ...current, q: event.target.value }))}
                placeholder="Search titles and descriptions, e.g. backend engineer"
                className="pl-9"
              />
            </div>
            <select
              value={form.roleFamily}
              onChange={(event) =>
                setForm((current) => ({ ...current, roleFamily: event.target.value }))
              }
              aria-label="Role type"
              className="h-10 rounded-lg border border-border bg-surface px-3 text-sm"
            >
              {ROLE_FAMILIES.map((family) => (
                <option key={family.value} value={family.value}>
                  {family.label}
                </option>
              ))}
            </select>
            <select
              value={form.workplace}
              onChange={(event) =>
                setForm((current) => ({ ...current, workplace: event.target.value }))
              }
              aria-label="Workplace"
              className="h-10 rounded-lg border border-border bg-surface px-3 text-sm"
            >
              {WORKPLACE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <select
              value={form.employment}
              onChange={(event) =>
                setForm((current) => ({ ...current, employment: event.target.value }))
              }
              aria-label="Employment type"
              className="h-10 rounded-lg border border-border bg-surface px-3 text-sm"
            >
              {EMPLOYMENT_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>

          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
            <select
              value={form.country}
              onChange={(event) =>
                setForm((current) => ({
                  ...current,
                  country: event.target.value,
                  state: "",
                  city: "",
                }))
              }
              aria-label="Country"
              className="h-10 rounded-lg border border-border bg-surface px-3 text-sm"
            >
              <option value="">Any country</option>
              {(locations?.countries ?? []).map((country) => (
                <option key={country.code} value={country.code}>
                  {country.name}
                  {country.count > 0 ? ` · ${country.count}` : ""}
                </option>
              ))}
            </select>
            <select
              value={form.state}
              onChange={(event) =>
                setForm((current) => ({ ...current, state: event.target.value, city: "" }))
              }
              aria-label="State or region"
              disabled={!selectedCountry || selectedCountry.states.length === 0}
              className="h-10 rounded-lg border border-border bg-surface px-3 text-sm disabled:opacity-50"
            >
              <option value="">Any state / region</option>
              {(selectedCountry?.states ?? []).map((state) => (
                <option key={state.name} value={state.name}>
                  {state.name}
                  {state.count > 0 ? ` · ${state.count}` : ""}
                </option>
              ))}
            </select>
            <select
              value={form.city}
              onChange={(event) =>
                setForm((current) => ({ ...current, city: event.target.value }))
              }
              aria-label="City"
              disabled={!selectedCountry || cityOptions.length === 0}
              className="h-10 rounded-lg border border-border bg-surface px-3 text-sm disabled:opacity-50"
            >
              <option value="">Any city</option>
              {cityOptions.map((city) => (
                <option key={city.name} value={city.name}>
                  {city.name}
                  {city.count > 0 ? ` · ${city.count}` : ""}
                </option>
              ))}
            </select>
            <div className="flex gap-2">
              <Input
                value={form.salaryMin}
                onChange={(event) =>
                  setForm((current) => ({ ...current, salaryMin: event.target.value }))
                }
                inputMode="numeric"
                placeholder={form.salaryCurrency === "INR" ? "Min salary, e.g. 1200000" : "Min salary"}
                aria-label="Minimum annual salary"
                className="min-w-0 flex-1"
              />
              <select
                value={form.salaryCurrency}
                onChange={(event) =>
                  setForm((current) => ({ ...current, salaryCurrency: event.target.value }))
                }
                aria-label="Salary currency"
                className="h-10 rounded-lg border border-border bg-surface px-2 text-sm"
              >
                {CURRENCY_OPTIONS.map((currency) => (
                  <option key={currency} value={currency}>
                    {currency}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex gap-2">
              <select
                value={form.source}
                onChange={(event) =>
                  setForm((current) => ({ ...current, source: event.target.value }))
                }
                aria-label="Source"
                className="h-10 min-w-0 flex-1 rounded-lg border border-border bg-surface px-3 text-sm"
              >
                <option value="">Any source</option>
                {sources.map((source) => (
                  <option key={source.key} value={source.key}>
                    {source.display_name}
                    {source.jobs > 0 ? ` · ${source.jobs}` : ""}
                  </option>
                ))}
              </select>
              <select
                value={form.postedDays}
                onChange={(event) =>
                  setForm((current) => ({ ...current, postedDays: event.target.value }))
                }
                aria-label="Posting freshness"
                className="h-10 rounded-lg border border-border bg-surface px-3 text-sm"
              >
                {POSTED_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-[11px] text-muted">
              {locations
                ? `${locations.total.toLocaleString()} indexed listings · ${locations.remote_count.toLocaleString()} remote`
                : "Loading location coverage…"}
            </p>
            <div className="flex items-center gap-2">
              <Button type="button" variant="ghost" size="sm" onClick={clearAll}>
                Clear
              </Button>
              <Button type="submit" variant="secondary" loading={loading && !runId}>
                <Filter size={14} /> Apply filters
              </Button>
            </div>
          </div>

          {chips.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              {chips.map((chip) => (
                <button
                  key={chip.key}
                  type="button"
                  onClick={() => applyPatch(chip.clear)}
                  className="inline-flex items-center gap-1 rounded-full border border-border bg-surface px-2.5 py-1 text-[11px] text-muted transition hover:text-text"
                >
                  {chip.label}
                  <X size={11} />
                </button>
              ))}
            </div>
          )}
        </form>
      )}

      {coverage && (
        <div className="mt-3">
          <InlineNotice>
            {coverage.indexed_jobs.toLocaleString()} listings from{" "}
            {coverage.tracked_companies.toLocaleString()} tracked employer boards plus public
            remote feeds · {coverage.verified_open.toLocaleString()} confirmed open. Not a global
            index.
          </InlineNotice>
        </div>
      )}

      {error && (
        <div className="mt-4">
          <ErrorState
            message={error}
            onRetry={() => (runId ? loadRun(runId) : loadBrowse(applied, page))}
          />
        </div>
      )}

      {loading ? (
        <div className="mt-5 grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }).map((_, index) => (
            <Skeleton key={index} className="h-44 w-full" />
          ))}
        </div>
      ) : run ? (
        <div className="mt-5 space-y-4">
          <RunSummary run={run} />
          {verified.length === 0 && unverified.length === 0 ? (
            <EmptyState
              icon={<Compass size={24} />}
              title="No matches for this search"
              description={
                run.shortfall_reason ??
                "Coverage is a curated set of employer boards plus remote feeds, so a narrow search can legitimately return nothing."
              }
            />
          ) : (
            <>
              <JobGrid items={verified} runId={run.run_id} />
              {unverified.length > 0 && (
                <div className="space-y-3">
                  <SectionLabel
                    title="Unverified"
                    caption="We could not confirm these are still open. Never counted as verified."
                    tone="warning"
                  />
                  <JobGrid items={unverified} runId={run.run_id} />
                </div>
              )}
            </>
          )}
        </div>
      ) : browseJobs.length === 0 ? (
        <div className="mt-5">
          <EmptyState
            icon={<Compass size={24} />}
            title="Nothing matched those filters"
            description="Try a broader role type, clear the location or salary filters, or ask the assistant in plain English."
          />
        </div>
      ) : (
        <div className="mt-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <SectionLabel
              title="Verified open"
              caption="Confirmed present on the employer's own board."
              tone="success"
            />
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge tone="neutral">
                {browse?.total.toLocaleString()} matching roles
              </Badge>
              <Badge tone="neutral">
                Page {browse?.page ?? 1} of {browse?.pages || 1}
              </Badge>
            </div>
          </div>
          <JobGrid items={browseVerified.map((job) => ({ job }))} />
          {browseUnverified.length > 0 && (
            <div className="space-y-3">
              <SectionLabel
                title="Unverified"
                caption="We could not confirm these are still open."
                tone="warning"
              />
              <JobGrid items={browseUnverified.map((job) => ({ job }))} />
            </div>
          )}
          {(browse?.pages ?? 0) > 1 && (
            <Pagination
              page={browse?.page ?? 1}
              pages={browse?.pages ?? 1}
              disabled={loading}
              onPage={goToPage}
            />
          )}
        </div>
      )}
    </div>
  );
}

function Pagination({
  page,
  pages,
  disabled,
  onPage,
}: {
  page: number;
  pages: number;
  disabled: boolean;
  onPage: (page: number) => void;
}) {
  const windowStart = Math.max(1, Math.min(page - 2, pages - 4));
  const numbers: number[] = [];
  for (let value = windowStart; value <= Math.min(pages, windowStart + 4); value += 1) {
    numbers.push(value);
  }
  const base = "h-9 min-w-9 rounded-lg border border-border px-2.5 text-xs transition disabled:opacity-40";
  return (
    <nav className="flex flex-wrap items-center justify-center gap-1.5" aria-label="Pagination">
      <button
        type="button"
        className={cn(base, "bg-surface text-muted hover:text-text")}
        disabled={disabled || page <= 1}
        onClick={() => onPage(page - 1)}
      >
        Previous
      </button>
      {windowStart > 1 && (
        <>
          <button
            type="button"
            className={cn(base, "bg-surface text-muted hover:text-text")}
            disabled={disabled}
            onClick={() => onPage(1)}
          >
            1
          </button>
          <span className="px-1 text-xs text-muted">…</span>
        </>
      )}
      {numbers.map((number) => (
        <button
          key={number}
          type="button"
          aria-current={number === page ? "page" : undefined}
          className={cn(
            base,
            number === page
              ? "border-accent bg-accent text-accent-fg"
              : "bg-surface text-muted hover:text-text",
          )}
          disabled={disabled}
          onClick={() => onPage(number)}
        >
          {number}
        </button>
      ))}
      {windowStart + 4 < pages && (
        <>
          <span className="px-1 text-xs text-muted">…</span>
          <button
            type="button"
            className={cn(base, "bg-surface text-muted hover:text-text")}
            disabled={disabled}
            onClick={() => onPage(pages)}
          >
            {pages}
          </button>
        </>
      )}
      <button
        type="button"
        className={cn(base, "bg-surface text-muted hover:text-text")}
        disabled={disabled || page >= pages}
        onClick={() => onPage(page + 1)}
      >
        Next
      </button>
    </nav>
  );
}

function RunSummary({ run }: { run: SearchResponse }) {
  return (
    <div className="surface-card p-3.5">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
        <span className="font-medium text-text">{run.returned} results</span>
        <span>{run.verified} confirmed open</span>
        <span>{run.unverified_available} unverified</span>
        {run.duration_ms > 0 && <span>{(run.duration_ms / 1000).toFixed(1)}s</span>}
      </div>
      {run.relaxed.length > 0 && (
        <p className="mt-2 text-[11px] text-[var(--potential)]">
          Widened: {run.relaxed.map((value) => value.replace(/_/g, " ")).join(", ")}.
        </p>
      )}
      {run.shortfall_reason && (
        <p className="mt-2 text-[11px] leading-relaxed text-muted">{run.shortfall_reason}</p>
      )}
    </div>
  );
}

function SectionLabel({
  title,
  caption,
  tone,
}: {
  title: string;
  caption: string;
  tone: "success" | "warning";
}) {
  return (
    <div className="flex flex-wrap items-baseline gap-2">
      <h2
        className={cn(
          "text-xs font-semibold uppercase tracking-wide",
          tone === "success" ? "text-[var(--eligible)]" : "text-[var(--potential)]",
        )}
      >
        {title}
      </h2>
      <p className="text-[11px] text-muted">{caption}</p>
    </div>
  );
}

function JobGrid({
  items,
  runId,
}: {
  items: { job: Job; match?: SearchResponse["items"][number]["match"] }[];
  runId?: string;
}) {
  return (
    <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
      {items.map((item) => (
        <JobCard key={item.job.id} job={item.job} match={item.match} runId={runId} />
      ))}
    </div>
  );
}
