"use client";

import {
  AlertTriangle,
  ArrowLeft,
  Bookmark,
  BookmarkCheck,
  Briefcase,
  CalendarDays,
  CheckCircle2,
  ExternalLink,
  MapPin,
  ShieldQuestion,
  Sparkles,
  Wand2,
} from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import { ScoreArc } from "@/components/score-arc";
import {
  Badge,
  Button,
  ErrorState,
  InlineNotice,
  Skeleton,
  cn,
} from "@/components/ui";
import { apiFetch, ApiError } from "@/lib/api";
import {
  eligibilityColor,
  eligibilityLabel,
  employmentLabel,
  formatDate,
  jobSourceName,
  relativeTime,
  salaryText,
  workplaceLabel,
} from "@/lib/format";
import { sanitizeJobHtml } from "@/lib/sanitize";
import type { Job, Match, Resume, Tailoring } from "@/lib/types";

const SUBSCORE_LABELS: Record<string, { label: string; max: number }> = {
  skills: { label: "Skills", max: 40 },
  experience: { label: "Experience", max: 20 },
  education: { label: "Education", max: 15 },
  location: { label: "Location", max: 15 },
  role_type: { label: "Role fit", max: 10 },
};

export default function JobDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const jobId = params?.id;

  const [job, setJob] = useState<Job | null>(null);
  const [match, setMatch] = useState<Match | null>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [savingBusy, setSavingBusy] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [resumes, setResumes] = useState<Resume[]>([]);
  const [resumeId, setResumeId] = useState("");
  const [tailorBusy, setTailorBusy] = useState(false);

  useEffect(() => {
    const search = new URLSearchParams(window.location.search);
    setRunId(search.get("run_id"));
  }, []);

  const load = useCallback(
    async (withRunId: string | null) => {
      if (!jobId) return;
      setLoading(true);
      setError(null);
      try {
        const detail = await apiFetch<Job>(`/jobs/${jobId}`);
        setJob(detail);
        setSaved(detail.saved);

        if (withRunId) {
          const runMatch = await apiFetch<Match>(
            `/jobs/${jobId}/match?run_id=${encodeURIComponent(withRunId)}`,
          ).catch(() => null);
          setMatch(runMatch ?? detail.match ?? null);
        } else {
          setMatch(detail.match ?? null);
        }
      } catch (cause) {
        setError(cause instanceof ApiError ? cause.message : "Could not load this role.");
      } finally {
        setLoading(false);
      }
    },
    [jobId],
  );

  useEffect(() => {
    if (!jobId) return;
    // runId is resolved by the effect above on the first tick; read it directly
    // from the URL so the first fetch already asks for the right match.
    const initialRun = new URLSearchParams(window.location.search).get("run_id");
    void load(initialRun);
  }, [jobId, load]);

  useEffect(() => {
    void apiFetch<Resume[]>("/resumes")
      .then((list) => {
        setResumes(list);
        setResumeId((current) => {
          if (current) return current;
          return (list.find((resume) => resume.is_primary) ?? list[0])?.id ?? "";
        });
      })
      .catch(() => setResumes([]));
  }, []);

  async function toggleSave() {
    if (!job || savingBusy) return;
    setSavingBusy(true);
    const next = !saved;
    setSaved(next);
    try {
      await apiFetch(`/jobs/${job.id}/save`, { method: next ? "POST" : "DELETE" });
    } catch (cause) {
      setSaved(!next);
      setError(cause instanceof ApiError ? cause.message : "Could not update saved jobs.");
    } finally {
      setSavingBusy(false);
    }
  }

  async function verifyNow() {
    if (!job || verifying) return;
    setVerifying(true);
    setError(null);
    try {
      const updated = await apiFetch<Job>(`/jobs/${job.id}/verify`, { method: "POST" });
      setJob((current) => (current ? { ...current, ...updated } : updated));
      setSaved(updated.saved);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not re-check this listing.");
    } finally {
      setVerifying(false);
    }
  }

  async function startTailoring() {
    if (!job || !resumeId || tailorBusy) return;
    setTailorBusy(true);
    setError(null);
    try {
      const created = await apiFetch<Tailoring>("/tailorings", {
        method: "POST",
        body: { resume_id: resumeId, job_id: job.id },
      });
      router.push(`/tailor/${created.id}`);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not start a tailoring.");
      setTailorBusy(false);
    }
  }

  const description = useMemo(
    () => sanitizeJobHtml(job?.description_html ?? null),
    [job?.description_html],
  );

  if (loading) {
    return (
      <div className="container-page max-w-5xl space-y-4 py-8">
        <Skeleton className="h-6 w-32" />
        <Skeleton className="h-10 w-3/4" />
        <Skeleton className="h-4 w-1/2" />
        <div className="grid gap-4 md:grid-cols-[1.6fr_1fr]">
          <Skeleton className="h-96 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      </div>
    );
  }

  if (error && !job) {
    return (
      <div className="container-page max-w-3xl py-10">
        <ErrorState
          title="This role could not be loaded"
          message={error}
          onRetry={() => void load(runId)}
        />
      </div>
    );
  }

  if (!job) return null;

  const isVerified = job.status === "open";
  const workplace = workplaceLabel(job.workplace_type);
  const salary = salaryText(job.salary);

  return (
    <div className="container-page max-w-5xl py-6 md:py-8">
      <button
        type="button"
        onClick={() => router.back()}
        className="inline-flex items-center gap-1.5 text-xs text-muted transition-colors hover:text-text"
      >
        <ArrowLeft size={14} /> Back
      </button>

      <header className="mt-4 border-b border-border pb-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-balance text-2xl font-semibold tracking-tight md:text-3xl">
                {job.title}
              </h1>
              {isVerified ? (
                <Badge tone="success">
                  <CheckCircle2 size={11} /> Verified open
                </Badge>
              ) : (
                <Badge tone="warning">
                  <ShieldQuestion size={11} /> Unverified
                </Badge>
              )}
            </div>
            <p className="mt-1.5 text-sm text-muted">{job.company.name}</p>

            <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-muted">
              {job.location && (
                <span className="inline-flex items-center gap-1">
                  <MapPin size={13} strokeWidth={1.6} /> {job.location}
                </span>
              )}
              <span className="inline-flex items-center gap-1">
                <Briefcase size={13} strokeWidth={1.6} /> {employmentLabel(job.employment_type)}
                {workplace ? ` · ${workplace}` : ""}
              </span>
              {job.posted_at && (
                <span className="inline-flex items-center gap-1">
                  <CalendarDays size={13} strokeWidth={1.6} /> Posted {formatDate(job.posted_at)}
                </span>
              )}
              {salary && <span className="tabular-nums">{salary}</span>}
            </div>
          </div>

          {match && <ScoreArc score={match.score} size={72} />}
        </div>

        <div className="mt-5 flex flex-wrap items-center gap-2">
          <a
            href={job.apply_url}
            target="_blank"
            rel="noreferrer noopener"
            className="inline-flex h-10 items-center gap-2 rounded-lg bg-accent px-4 text-sm font-medium text-accent-fg transition-opacity hover:opacity-90"
          >
            View original posting <ExternalLink size={15} />
          </a>
          <Button variant="secondary" onClick={toggleSave} loading={savingBusy}>
            {saved ? <BookmarkCheck size={15} className="text-accent" /> : <Bookmark size={15} />}
            {saved ? "Saved" : "Save"}
          </Button>
          <Button variant="ghost" onClick={verifyNow} loading={verifying}>
            Re-check status
          </Button>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted">
          <span>Source: {jobSourceName(job)}</span>
          {job.last_verified_at && (
            <span>Last checked {relativeTime(job.last_verified_at) || "recently"}</span>
          )}
          {job.verification_method && <span>Method: {job.verification_method}</span>}
          {job.source_url && (
            <a
              href={job.source_url}
              target="_blank"
              rel="noreferrer noopener"
              className="underline decoration-dotted hover:text-text"
            >
              Provider listing
            </a>
          )}
        </div>
      </header>

      {error && (
        <div className="mt-4">
          <InlineNotice tone="danger">{error}</InlineNotice>
        </div>
      )}

      {!isVerified && (
        <div className="mt-4">
          <InlineNotice tone="warning">
            We could not confirm this listing is still open — the provider blocked us, timed
            out, or served a page we cannot parse. It is shown for completeness, never counted
            as verified, and may already be closed.
          </InlineNotice>
        </div>
      )}

      <div className="mt-6 grid gap-6 md:grid-cols-[1.6fr_1fr]">
        <section className="min-w-0">
          <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-muted">
            The role
          </h2>
          {description ? (
            <div
              className="job-description text-[14px] leading-relaxed text-text"
              // Sanitised above with an allow-list before it reaches the DOM.
              dangerouslySetInnerHTML={{ __html: description }}
            />
          ) : job.description_text ? (
            <p className="whitespace-pre-wrap text-[14px] leading-relaxed text-text">
              {job.description_text}
            </p>
          ) : (
            <p className="text-sm text-muted">
              The provider did not include a description. Open the original posting for the
              full details.
            </p>
          )}

          {job.requirements && hasRequirements(job) && (
            <div className="mt-6 space-y-3">
              <h2 className="text-sm font-semibold uppercase tracking-wide text-muted">
                Extracted requirements
              </h2>
              <div className="surface-card space-y-3 p-4">
                {job.requirements.skills_required.length > 0 && (
                  <SkillRow label="Required" skills={job.requirements.skills_required} tone="text" />
                )}
                {job.requirements.skills_preferred.length > 0 && (
                  <SkillRow
                    label="Preferred"
                    skills={job.requirements.skills_preferred}
                    tone="muted"
                  />
                )}
                <div className="flex flex-wrap gap-x-5 gap-y-1 text-[11px] text-muted">
                  {job.requirements.min_years != null && (
                    <span>Min experience: {job.requirements.min_years} yrs</span>
                  )}
                  {job.requirements.degree_level && job.requirements.degree_level !== "unknown" && (
                    <span>Degree: {job.requirements.degree_level}</span>
                  )}
                  {job.requirements.graduation_years.length > 0 && (
                    <span>Graduation: {job.requirements.graduation_years.join(", ")}</span>
                  )}
                  {job.requirements.seniority && <span>Seniority: {job.requirements.seniority}</span>}
                </div>
                <p className="text-[10px] leading-relaxed text-muted/80">
                  Extracted automatically from the posting text and used for scoring. It can be
                  incomplete — always read the original description.
                </p>
              </div>
            </div>
          )}
        </section>

        <aside className="space-y-4">
          {match ? (
            <MatchPanel match={match} />
          ) : (
            <div className="surface-card p-4">
              <h2 className="text-sm font-semibold">No match score yet</h2>
              <p className="mt-1.5 text-xs leading-relaxed text-muted">
                Scores are produced when a search includes this role. Run a search from the
                assistant and open the result to see the breakdown.
              </p>
              <Link
                href="/chat"
                className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
              >
                Ask the assistant <Sparkles size={12} />
              </Link>
            </div>
          )}

          <div className="surface-card p-4">
            <div className="flex items-center gap-2">
              <Wand2 size={15} className="text-muted" />
              <h2 className="text-sm font-semibold">Tailor your resume</h2>
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-muted">
              We propose wording that matches this posting while keeping your original layout.
              Nothing is generated until you review and approve the changes, and unsupported
              claims are refused.
            </p>
            {resumes.length === 0 ? (
              <>
                <p className="mt-2 text-[11px] text-[var(--potential)]">
                  Upload a resume first — tailoring works from the document you already have.
                </p>
                <Link
                  href="/profile"
                  className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
                >
                  Go to your documents <ArrowLeft size={11} className="rotate-180" />
                </Link>
              </>
            ) : (
              <>
                {resumes.length > 1 && (
                  <select
                    value={resumeId}
                    onChange={(event) => setResumeId(event.target.value)}
                    disabled={tailorBusy}
                    className="mt-2 h-9 w-full rounded-lg border border-border bg-surface px-2 text-xs text-text focus:border-accent focus:outline-none"
                  >
                    {resumes.map((resume) => (
                      <option key={resume.id} value={resume.id}>
                        {resume.display_name} ({resume.source_format.toUpperCase()})
                      </option>
                    ))}
                  </select>
                )}
                <Button
                  variant="secondary"
                  size="sm"
                  className="mt-2 w-full"
                  loading={tailorBusy}
                  disabled={!resumeId}
                  onClick={() => void startTailoring()}
                >
                  <Wand2 size={14} /> Review tailoring plan
                </Button>
                <p className="mt-1.5 text-[10px] leading-relaxed text-muted">
                  Opens a workspace with every proposed line change. Your original file is never
                  modified.
                </p>
              </>
            )}
          </div>

          <div className="surface-card p-4">
            <h2 className="text-sm font-semibold">Where this came from</h2>
            <dl className="mt-2 space-y-1.5 text-xs text-muted">
              <Row label="Source" value={jobSourceName(job)} />
              <Row label="First seen" value={formatDate(job.first_seen_at) || "—"} />
              <Row label="Last checked" value={formatDate(job.last_verified_at) || "—"} />
              <Row label="Status" value={job.status} />
            </dl>
          </div>
        </aside>
      </div>
    </div>
  );
}

function hasRequirements(job: Job): boolean {
  const requirements = job.requirements;
  if (!requirements) return false;
  return (
    requirements.skills_required.length > 0 ||
    requirements.skills_preferred.length > 0 ||
    requirements.min_years != null ||
    requirements.graduation_years.length > 0 ||
    (requirements.degree_level != null && requirements.degree_level !== "unknown") ||
    requirements.seniority != null
  );
}

function SkillRow({
  label,
  skills,
  tone,
}: {
  label: string;
  skills: string[];
  tone: "text" | "muted";
}) {
  return (
    <div>
      <p className="mb-1 text-[10px] font-medium uppercase tracking-wide text-muted/80">
        {label}
      </p>
      <div className="flex flex-wrap gap-1.5">
        {skills.map((skill) => (
          <span
            key={skill}
            className={cn(
              "rounded-full border border-border px-2 py-0.5 text-[11px]",
              tone === "muted" ? "text-muted" : "text-text",
            )}
          >
            {skill}
          </span>
        ))}
      </div>
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt>{label}</dt>
      <dd className="truncate text-right text-text">{value}</dd>
    </div>
  );
}

function MatchPanel({ match }: { match: Match }) {
  const entries = Object.entries(SUBSCORE_LABELS);
  const color = eligibilityColor(match.eligibility);

  return (
    <div className="surface-card p-4">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold">Why this ranks here</h2>
        <span
          className="inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium"
          style={{ color, borderColor: `${color}55` }}
        >
          <span className="h-1.5 w-1.5 rounded-full" style={{ background: color }} />
          {eligibilityLabel(match.eligibility)}
        </span>
      </div>

      <div className="mt-4 space-y-2.5">
        {entries.map(([key, { label, max }]) => {
          const value = match.subscores?.[key] ?? 0;
          const percent = max > 0 ? Math.min(100, Math.round((value / max) * 100)) : 0;
          return (
            <div key={key}>
              <div className="mb-1 flex items-baseline justify-between text-[11px]">
                <span className="text-muted">{label}</span>
                <span className="tabular-nums text-text">
                  {formatScore(value)} / {max}
                </span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-surface-2">
                <div
                  className="h-full rounded-full bg-accent transition-all duration-500"
                  style={{ width: `${percent}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>

      {match.cap_reason && (
        <div className="mt-4">
          <InlineNotice tone="warning">
            Score capped at {match.score_cap_applied}: {match.cap_reason}
          </InlineNotice>
        </div>
      )}

      {match.explanation && (
        <p className="mt-4 text-xs leading-relaxed text-muted">{match.explanation}</p>
      )}

      {match.matching_skills.length > 0 && (
        <div className="mt-4">
          <p className="mb-1 text-[10px] font-medium uppercase tracking-wide text-muted/80">
            You have
          </p>
          <div className="flex flex-wrap gap-1.5">
            {match.matching_skills.map((skill) => (
              <Badge key={skill} tone="accent">
                {skill}
              </Badge>
            ))}
          </div>
        </div>
      )}

      {match.missing_skills.length > 0 && (
        <div className="mt-3">
          <p className="mb-1 text-[10px] font-medium uppercase tracking-wide text-muted/80">
            Mentioned but not on your resume
          </p>
          <div className="flex flex-wrap gap-1.5">
            {match.missing_skills.map((skill) => (
              <span
                key={skill}
                className="rounded-full border border-dashed border-border px-2 py-0.5 text-[11px] text-muted"
              >
                {skill}
              </span>
            ))}
          </div>
        </div>
      )}

      {match.concerns.length > 0 && (
        <div className="mt-4">
          <p className="mb-1 flex items-center gap-1 text-[10px] font-medium uppercase tracking-wide text-[var(--potential)]">
            <AlertTriangle size={11} /> Worth checking
          </p>
          <ul className="space-y-1 text-[11px] leading-relaxed text-muted">
            {match.concerns.map((concern) => (
              <li key={concern}>· {concern}</li>
            ))}
          </ul>
        </div>
      )}

      {match.relevant_experience.length > 0 && (
        <div className="mt-4">
          <p className="mb-1 text-[10px] font-medium uppercase tracking-wide text-muted/80">
            Relevant experience
          </p>
          <ul className="space-y-1 text-[11px] leading-relaxed text-muted">
            {match.relevant_experience.map((entry) => (
              <li key={entry}>· {entry}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function formatScore(value: number): string {
  return Number.isInteger(value) ? `${value}` : value.toFixed(1);
}
