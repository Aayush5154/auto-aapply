"use client";

import {
  ArrowRight,
  Building2,
  CheckCircle2,
  Download,
  FileText,
  Globe2,
  GraduationCap,
  Link2,
  RefreshCw,
  ShieldCheck,
  Star,
  Trash2,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { useAuth } from "@/components/auth-provider";
import { ResumeUpload } from "@/components/resume-upload";
import {
  Badge,
  Button,
  ErrorState,
  Field,
  InlineNotice,
  Input,
  Label,
  Skeleton,
  Textarea,
  cn,
} from "@/components/ui";
import { apiFetch, ApiError } from "@/lib/api";
import { formatBytes, formatDate, relativeTime, titleCase } from "@/lib/format";
import type {
  CandidateProfile,
  Capabilities,
  ProfileOverview,
  Resume,
  SourceCoverage,
  SourceOut,
} from "@/lib/types";

const DEGREE_LEVELS = [
  { value: "unknown", label: "Not specified" },
  { value: "high_school", label: "High school" },
  { value: "bachelor", label: "Bachelor's" },
  { value: "master", label: "Master's" },
  { value: "phd", label: "PhD" },
];

const SCOPE_LABELS: Record<string, string> = {
  automatic_applications: "Applications submitted for you",
  email_sending: "Emails sent on your behalf",
  form_submission: "Forms filled and submitted",
  portal_account_creation: "Accounts created on job portals",
  captcha_bypass: "CAPTCHA bypass",
};

export default function ProfilePage() {
  const { session } = useAuth();
  const [overview, setOverview] = useState<ProfileOverview | null>(null);
  const [resumes, setResumes] = useState<Resume[]>([]);
  const [sources, setSources] = useState<SourceOut[]>([]);
  const [coverage, setCoverage] = useState<SourceCoverage | null>(null);
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [overviewData, resumeData, sourceData, coverageData, capabilityData] =
        await Promise.all([
          apiFetch<ProfileOverview>("/profile/overview"),
          apiFetch<Resume[]>("/resumes").catch(() => []),
          apiFetch<SourceOut[]>("/sources").catch(() => []),
          apiFetch<SourceCoverage>("/sources/coverage").catch(() => null),
          apiFetch<Capabilities>("/meta/capabilities").catch(() => null),
        ]);
      setOverview(overviewData);
      setResumes(resumeData);
      setSources(sourceData);
      setCoverage(coverageData);
      setCapabilities(capabilityData);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not load your profile.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) {
    return (
      <div className="container-page max-w-5xl space-y-4 py-8">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-64 w-full" />
        <Skeleton className="h-40 w-full" />
      </div>
    );
  }

  if (error && !overview) {
    return (
      <div className="container-page max-w-3xl py-10">
        <ErrorState message={error} onRetry={load} />
      </div>
    );
  }

  if (!overview) return null;

  return (
    <div className="container-page max-w-5xl py-6 md:py-8">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-serif text-3xl tracking-tight">Profile</h1>
          <p className="mt-1 text-sm text-muted">
            {session?.user.full_name || session?.user.email} · everything ranking uses comes
            from here.
          </p>
        </div>
        <Link
          href="/onboarding"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-accent hover:underline"
        >
          Edit entries & skills <ArrowRight size={13} />
        </Link>
      </div>

      {error && (
        <div className="mt-4">
          <InlineNotice tone="danger">{error}</InlineNotice>
        </div>
      )}

      <div className="mt-6 grid gap-5 lg:grid-cols-[1.5fr_1fr]">
        <div className="space-y-5">
          <ProfileForm
            profile={overview.profile}
            completeness={overview.completeness}
            onSaved={load}
          />

          <section className="surface-card p-4">
            <SectionHeading icon={FileText} title="Documents" caption="Your originals, untouched" />
            <div className="mt-3 space-y-2">
              {resumes.length === 0 ? (
                <p className="text-xs text-muted">No resume uploaded yet.</p>
              ) : (
                resumes.map((resume) => (
                  <ResumeRow key={resume.id} resume={resume} onChanged={load} />
                ))
              )}
            </div>
            <div className="mt-3 border-t border-border pt-3">
              <ResumeUpload compact onUploaded={() => void load()} />
              <p className="mt-2 text-[11px] leading-relaxed text-muted">
                Uploading a new file does not modify any existing document. Your original is
                stored byte-for-byte and can always be downloaded.
              </p>
            </div>
          </section>

          {overview.warnings.length > 0 && (
            <InlineNotice tone="warning">{overview.warnings.join(" · ")}</InlineNotice>
          )}
        </div>

        <div className="space-y-5">
          <section className="surface-card p-4">
            <SectionHeading
              icon={ShieldCheck}
              title="Coverage"
              caption="What we actually read"
            />
            {coverage ? (
              <div className="mt-3 space-y-3">
                <div className="grid grid-cols-3 gap-2 text-center">
                  <Stat label="Indexed" value={coverage.indexed_jobs} />
                  <Stat label="Open" value={coverage.verified_open} tone="eligible" />
                  <Stat label="Unverified" value={coverage.unverified} tone="potential" />
                </div>
                <p className="text-[11px] leading-relaxed text-muted">{coverage.note}</p>
                <p className="text-[11px] leading-relaxed text-muted">{coverage.policy}</p>
              </div>
            ) : (
              <p className="mt-3 text-xs text-muted">Coverage unavailable right now.</p>
            )}
          </section>

          <section className="surface-card p-4">
            <SectionHeading icon={Building2} title="Sources" caption="Provider health" />
            <div className="mt-3 space-y-2">
              {sources.length === 0 ? (
                <p className="text-xs text-muted">No sources configured.</p>
              ) : (
                sources.map((source) => <SourceRow key={source.key} source={source} />)
              )}
            </div>
          </section>

          {capabilities && (
            <section className="surface-card p-4">
              <SectionHeading
                icon={Globe2}
                title="What this does — and does not"
                caption={`Phase ${capabilities.phase}`}
              />
              <ul className="mt-3 space-y-1.5 text-xs">
                {Object.entries(capabilities.scope).map(([key, allowed]) => (
                  <li key={key} className="flex items-start gap-2">
                    {allowed ? (
                      <CheckCircle2 size={13} className="mt-0.5 shrink-0 text-[var(--eligible)]" />
                    ) : (
                      <XCircle size={13} className="mt-0.5 shrink-0 text-[var(--ineligible)]" />
                    )}
                    <span className="text-muted">
                      {SCOPE_LABELS[key] ?? titleCase(key)}:{" "}
                      <span className={allowed ? "text-text" : "text-text"}>
                        {allowed ? "yes" : "never"}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {Object.entries(capabilities.features).map(([key, enabled]) => (
                  <Badge key={key} tone={enabled ? "success" : "neutral"}>
                    {titleCase(key)}
                  </Badge>
                ))}
              </div>
              <p className="mt-3 text-[11px] leading-relaxed text-muted">
                {capabilities.disclaimer}
              </p>
            </section>
          )}

          <AccountCard email={session?.user.email ?? ""} />
        </div>
      </div>
    </div>
  );
}

function SectionHeading({
  icon: Icon,
  title,
  caption,
}: {
  icon: typeof FileText;
  title: string;
  caption?: string;
}) {
  return (
    <div className="flex items-start justify-between gap-3">
      <div className="flex items-center gap-2">
        <Icon size={15} className="text-muted" />
        <h2 className="text-sm font-semibold">{title}</h2>
      </div>
      {caption && <span className="text-[10px] text-muted">{caption}</span>}
    </div>
  );
}

function Stat({
  label,
  value,
  tone,
}: {
  label: string;
  value: number;
  tone?: "eligible" | "potential";
}) {
  const color =
    tone === "eligible"
      ? "var(--eligible)"
      : tone === "potential"
        ? "var(--potential)"
        : "var(--text)";
  return (
    <div className="rounded-lg border border-border bg-surface-2/50 px-2 py-2">
      <p className="text-lg font-semibold tabular-nums" style={{ color }}>
        {value.toLocaleString()}
      </p>
      <p className="text-[10px] uppercase tracking-wide text-muted">{label}</p>
    </div>
  );
}

function SourceRow({ source }: { source: SourceOut }) {
  const healthStatus = String(source.health?.status ?? "unknown");
  const ok = healthStatus === "ok";
  const error = source.health?.last_error;

  return (
    <div className="rounded-lg border border-border px-2.5 py-2">
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0">
          <p className="flex items-center gap-1.5 text-xs font-medium">
            {source.display_name}
            {source.authoritative ? (
              <Badge tone="success">authoritative</Badge>
            ) : (
              <Badge tone="neutral">aggregator</Badge>
            )}
          </p>
          <p className="mt-0.5 text-[10px] text-muted">
            {source.jobs.toLocaleString()} listings · {source.companies} boards ·{" "}
            {source.last_sync_at ? `synced ${relativeTime(source.last_sync_at)}` : "never synced"}
          </p>
        </div>
        <span
          className={cn(
            "shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium",
            ok
              ? "bg-[var(--eligible)]/10 text-[var(--eligible)]"
              : "bg-[var(--potential)]/10 text-[var(--potential)]",
          )}
        >
          {healthStatus}
        </span>
      </div>
      {!ok && typeof error === "string" && error && (
        <p className="mt-1 text-[10px] leading-relaxed text-[var(--potential)]">{error}</p>
      )}
    </div>
  );
}

function ResumeRow({ resume, onChanged }: { resume: Resume; onChanged: () => void }) {
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(resume.display_name);
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    try {
      await action();
      await onChanged();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rounded-lg border border-border px-3 py-2.5">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="flex items-center gap-1.5 truncate text-sm font-medium">
            {resume.display_name}
            {resume.is_primary && (
              <Star size={11} className="shrink-0 fill-[var(--potential)] text-[var(--potential)]" />
            )}
          </p>
          <p className="mt-0.5 text-[10px] text-muted">
            {resume.original_filename} · {formatBytes(resume.size_bytes)} ·{" "}
            {resume.source_format.toUpperCase()} · {resume.page_count} page
            {resume.page_count === 1 ? "" : "s"} · uploaded {formatDate(resume.created_at)}
          </p>
        </div>
        <Badge tone={resume.parse_status === "parsed" ? "success" : "warning"}>
          {resume.parse_status}
        </Badge>
      </div>

      {editing && (
        <div className="mt-2 flex items-center gap-2">
          <Input
            value={name}
            maxLength={200}
            onChange={(event) => setName(event.target.value)}
            className="h-8 text-xs"
          />
          <Button
            size="sm"
            loading={busy}
            onClick={() =>
              void run(async () => {
                await apiFetch(`/resumes/${resume.id}`, {
                  method: "PATCH",
                  body: { display_name: name.trim() || resume.original_filename },
                });
                setEditing(false);
              })
            }
          >
            Save
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setEditing(false)}>
            Cancel
          </Button>
        </div>
      )}

      <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px]">
        <button
          type="button"
          onClick={() => setEditing((value) => !value)}
          className="rounded-md px-1.5 py-1 text-muted transition-colors hover:bg-surface-2 hover:text-text"
        >
          Rename
        </button>
        {!resume.is_primary && (
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              void run(() => apiFetch(`/resumes/${resume.id}/primary`, { method: "POST" }))
            }
            className="rounded-md px-1.5 py-1 text-muted transition-colors hover:bg-surface-2 hover:text-text disabled:opacity-50"
          >
            Make primary
          </button>
        )}
        <a
          href={`/api/v1/resumes/${resume.id}/download`}
          className="inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-muted transition-colors hover:bg-surface-2 hover:text-text"
        >
          <Download size={11} /> Download original
        </a>
        <Link
          href={`/resumes/${resume.id}`}
          className="inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-muted transition-colors hover:bg-surface-2 hover:text-text"
        >
          <FileText size={11} /> Preview
        </Link>
        <button
          type="button"
          disabled={busy}
          onClick={() => {
            if (
              !window.confirm(
                "Delete this resume and everything extracted from it? Your conversations and saved jobs stay.",
              )
            ) {
              return;
            }
            void run(() => apiFetch(`/resumes/${resume.id}`, { method: "DELETE" }));
          }}
          className="inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-muted transition-colors hover:bg-surface-2 hover:text-[var(--ineligible)] disabled:opacity-50"
        >
          <Trash2 size={11} /> Delete
        </button>
      </div>

      {resume.parse_error && (
        <p className="mt-1.5 text-[10px] text-[var(--potential)]">{resume.parse_error}</p>
      )}
    </div>
  );
}

function AccountCard({ email }: { email: string }) {
  const [exporting, setExporting] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function exportData() {
    setExporting(true);
    setError(null);
    try {
      const payload = await apiFetch<Record<string, unknown>>("/me/export");
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `autoapply-export-${new Date().toISOString().slice(0, 10)}.json`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not export your data.");
    } finally {
      setExporting(false);
    }
  }

  async function deleteAccount() {
    if (deleting) return;
    if (
      !window.confirm(
        "Delete your account? Sign-in is disabled everywhere, all sessions are revoked, and this cannot be undone from the app. Export your data first.",
      )
    ) {
      return;
    }
    setDeleting(true);
    setError(null);
    try {
      await apiFetch("/auth/account", { method: "DELETE" });
      window.location.assign("/login");
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not delete the account.");
      setDeleting(false);
    }
  }

  return (
    <section className="surface-card p-4">
      <SectionHeading icon={ShieldCheck} title="Account" caption={email} />
      <p className="mt-2 text-[11px] leading-relaxed text-muted">
        Download everything AutoApply stores about you as JSON. Deleting the account disables
        sign-in and revokes every session; generated tailoring files stay private to this
        account until then.
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button variant="secondary" size="sm" loading={exporting} onClick={() => void exportData()}>
          <Download size={13} /> Export my data
        </Button>
        <Button variant="danger" size="sm" loading={deleting} onClick={() => void deleteAccount()}>
          <Trash2 size={13} /> Delete account
        </Button>
      </div>
      {error && (
        <div className="mt-2">
          <InlineNotice tone="danger">{error}</InlineNotice>
        </div>
      )}
    </section>
  );
}

function ProfileForm({
  profile,
  completeness,
  onSaved,
}: {
  profile: CandidateProfile;
  completeness: number;
  onSaved: () => void;
}) {
  const [headline, setHeadline] = useState(profile.headline ?? "");
  const [summary, setSummary] = useState(profile.summary ?? "");
  const [location, setLocation] = useState(profile.current_location ?? "");
  const [preferred, setPreferred] = useState((profile.preferred_locations ?? []).join(", "));
  const [graduationYear, setGraduationYear] = useState(
    profile.graduation_year?.toString() ?? "",
  );
  const [degreeLevel, setDegreeLevel] = useState(profile.degree_level || "unknown");
  const [fieldOfStudy, setFieldOfStudy] = useState(profile.field_of_study ?? "");
  const [institution, setInstitution] = useState(profile.institution ?? "");
  const [experienceMonths, setExperienceMonths] = useState(
    profile.total_experience_months ? String(profile.total_experience_months) : "",
  );
  const [phone, setPhone] = useState(profile.phone ?? "");
  const [expectedStipend, setExpectedStipend] = useState(
    profile.expected_stipend_min?.toString() ?? "",
  );
  const [github, setGithub] = useState(profile.links?.github ?? "");
  const [linkedin, setLinkedin] = useState(profile.links?.linkedin ?? "");
  const [website, setWebsite] = useState(profile.links?.website ?? "");
  const [saving, setSaving] = useState(false);
  const [savedAt, setSavedAt] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const links: Record<string, string> = {};
      if (github.trim()) links.github = github.trim();
      if (linkedin.trim()) links.linkedin = linkedin.trim();
      if (website.trim()) links.website = website.trim();
      await apiFetch("/profile", {
        method: "PATCH",
        body: {
          headline: headline.trim() || null,
          summary: summary.trim() || null,
          current_location: location.trim() || null,
          preferred_locations: preferred
            .split(",")
            .map((entry) => entry.trim())
            .filter(Boolean),
          graduation_year: graduationYear ? Number(graduationYear) : null,
          degree_level: degreeLevel,
          field_of_study: fieldOfStudy.trim() || null,
          institution: institution.trim() || null,
          total_experience_months: experienceMonths ? Number(experienceMonths) : null,
          phone: phone.trim() || null,
          expected_stipend_min: expectedStipend ? Number(expectedStipend) : null,
          links,
        },
      });
      setSavedAt(Date.now());
      onSaved();
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not save your profile.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="surface-card p-4">
      <div className="flex items-start justify-between gap-3">
        <SectionHeading icon={GraduationCap} title="About you" caption="Used by every score" />
        <div className="text-right">
          <p className="text-[10px] uppercase tracking-wide text-muted">Complete</p>
          <p className="text-lg font-semibold tabular-nums">{completeness}%</p>
        </div>
      </div>

      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <Field label="Headline" htmlFor="headline">
            <Input
              id="headline"
              value={headline}
              maxLength={200}
              onChange={(event) => setHeadline(event.target.value)}
              placeholder="Final-year CS student · backend"
            />
          </Field>
        </div>
        <div className="sm:col-span-2">
          <Field label="Summary" htmlFor="summary" hint="A short, factual summary. No embellishment needed.">
            <Textarea
              id="summary"
              value={summary}
              rows={3}
              onChange={(event) => setSummary(event.target.value)}
              placeholder="What you study or work on, and what you are looking for."
            />
          </Field>
        </div>
        <Field label="Current location" htmlFor="location">
          <Input
            id="location"
            value={location}
            maxLength={200}
            onChange={(event) => setLocation(event.target.value)}
            placeholder="Bengaluru, India"
          />
        </Field>
        <Field label="Preferred locations" htmlFor="preferred" hint="Comma separated.">
          <Input
            id="preferred"
            value={preferred}
            onChange={(event) => setPreferred(event.target.value)}
            placeholder="Bengaluru, Remote"
          />
        </Field>
        <Field label="Graduation year" htmlFor="grad-year">
          <Input
            id="grad-year"
            inputMode="numeric"
            value={graduationYear}
            onChange={(event) =>
              setGraduationYear(event.target.value.replace(/\D/g, "").slice(0, 4))
            }
            placeholder="2027"
          />
        </Field>
        <Field label="Degree level" htmlFor="degree">
          <select
            id="degree"
            value={degreeLevel}
            onChange={(event) => setDegreeLevel(event.target.value)}
            className="h-10 w-full rounded-lg border border-border bg-surface px-3 text-sm"
          >
            {DEGREE_LEVELS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Field of study" htmlFor="field">
          <Input
            id="field"
            value={fieldOfStudy}
            maxLength={200}
            onChange={(event) => setFieldOfStudy(event.target.value)}
            placeholder="Computer Science"
          />
        </Field>
        <Field label="Institution" htmlFor="institution">
          <Input
            id="institution"
            value={institution}
            maxLength={240}
            onChange={(event) => setInstitution(event.target.value)}
            placeholder="Your university"
          />
        </Field>
        <Field label="Experience (months)" htmlFor="experience">
          <Input
            id="experience"
            inputMode="numeric"
            value={experienceMonths}
            onChange={(event) =>
              setExperienceMonths(event.target.value.replace(/\D/g, "").slice(0, 3))
            }
            placeholder="0"
          />
        </Field>
        <Field label="Phone" htmlFor="phone" hint="Optional.">
          <Input
            id="phone"
            value={phone}
            maxLength={40}
            onChange={(event) => setPhone(event.target.value)}
            placeholder="+91 …"
          />
        </Field>
        <Field label="Minimum stipend" htmlFor="stipend" hint="Optional monthly floor.">
          <Input
            id="stipend"
            inputMode="numeric"
            value={expectedStipend}
            onChange={(event) =>
              setExpectedStipend(event.target.value.replace(/\D/g, "").slice(0, 8))
            }
            placeholder="25000"
          />
        </Field>
      </div>

      <div className="mt-4">
        <Label>Links</Label>
        <div className="grid gap-2 sm:grid-cols-3">
          <div className="relative">
            <Link2
              size={13}
              className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted"
            />
            <Input
              value={github}
              onChange={(event) => setGithub(event.target.value)}
              className="pl-8 text-xs"
              placeholder="GitHub URL"
            />
          </div>
          <div className="relative">
            <Link2
              size={13}
              className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted"
            />
            <Input
              value={linkedin}
              onChange={(event) => setLinkedin(event.target.value)}
              className="pl-8 text-xs"
              placeholder="LinkedIn URL"
            />
          </div>
          <div className="relative">
            <Link2
              size={13}
              className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted"
            />
            <Input
              value={website}
              onChange={(event) => setWebsite(event.target.value)}
              className="pl-8 text-xs"
              placeholder="Portfolio URL"
            />
          </div>
        </div>
      </div>

      {error && (
        <div className="mt-3">
          <InlineNotice tone="danger">{error}</InlineNotice>
        </div>
      )}
      {savedAt && !error && (
        <div className="mt-3">
          <InlineNotice>Saved. The next search uses these details.</InlineNotice>
        </div>
      )}

      <div className="mt-4 flex items-center justify-between gap-2 border-t border-border pt-3">
        <p className="text-[11px] text-muted">
          Nothing here is sent anywhere until you apply yourself.
        </p>
        <Button onClick={save} loading={saving}>
          <RefreshCw size={14} /> Save changes
        </Button>
      </div>
    </section>
  );
}
