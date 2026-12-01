"use client";

import {
  ArrowRight,
  Briefcase,
  CheckCircle2,
  FolderGit2,
  GraduationCap,
  Pencil,
  Plus,
  Sparkles,
  Trash2,
  Trophy,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import { useAuth } from "@/components/auth-provider";
import { ResumeUpload } from "@/components/resume-upload";
import {
  Badge,
  Button,
  Chip,
  ErrorState,
  Field,
  InlineNotice,
  Input,
  Label,
  Skeleton,
  cn,
} from "@/components/ui";
import { apiFetch, ApiError } from "@/lib/api";
import type { ProfileItem, ProfileOverview, Skill } from "@/lib/types";

const WORK_MODES = [
  { value: "remote", label: "Remote" },
  { value: "hybrid", label: "Hybrid" },
  { value: "onsite", label: "On-site" },
];

const JOB_TYPES = [
  { value: "internship", label: "Internship" },
  { value: "full_time", label: "Full-time" },
  { value: "part_time", label: "Part-time" },
  { value: "contract", label: "Contract" },
];

const DEGREE_LEVELS = [
  { value: "unknown", label: "Not specified" },
  { value: "high_school", label: "High school" },
  { value: "bachelor", label: "Bachelor's" },
  { value: "master", label: "Master's" },
  { value: "phd", label: "PhD" },
];

const KIND_META: Record<string, { label: string; icon: typeof Briefcase }> = {
  experience: { label: "Experience", icon: Briefcase },
  education: { label: "Education", icon: GraduationCap },
  project: { label: "Projects", icon: FolderGit2 },
  certification: { label: "Certifications", icon: CheckCircle2 },
  achievement: { label: "Achievements", icon: Trophy },
};

function toggle(list: string[], value: string): string[] {
  return list.includes(value) ? list.filter((item) => item !== value) : [...list, value];
}

export default function OnboardingPage() {
  const router = useRouter();
  const { session } = useAuth();
  const [overview, setOverview] = useState<ProfileOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [savedAt, setSavedAt] = useState<number | null>(null);

  const [headline, setHeadline] = useState("");
  const [location, setLocation] = useState("");
  const [graduationYear, setGraduationYear] = useState("");
  const [degreeLevel, setDegreeLevel] = useState("unknown");
  const [workModes, setWorkModes] = useState<string[]>([]);
  const [jobTypes, setJobTypes] = useState<string[]>([]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiFetch<ProfileOverview>("/profile/overview");
      setOverview(data);
      setHeadline(data.profile.headline ?? "");
      setLocation(data.profile.current_location ?? "");
      setGraduationYear(data.profile.graduation_year?.toString() ?? "");
      setDegreeLevel(data.profile.degree_level || "unknown");
      setWorkModes(data.profile.work_modes ?? []);
      setJobTypes(data.profile.job_types ?? []);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not load your profile.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function saveProfile() {
    setSaving(true);
    setError(null);
    try {
      await apiFetch("/profile", {
        method: "PATCH",
        body: {
          headline: headline.trim() || null,
          current_location: location.trim() || null,
          graduation_year: graduationYear ? Number(graduationYear) : null,
          degree_level: degreeLevel,
          work_modes: workModes,
          job_types: jobTypes,
        },
      });
      setSavedAt(Date.now());
      await load();
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not save your profile.");
    } finally {
      setSaving(false);
    }
  }

  const itemsByKind = useMemo(() => {
    const groups: Record<string, ProfileItem[]> = {};
    for (const item of overview?.items ?? []) {
      (groups[item.kind] ??= []).push(item);
    }
    return groups;
  }, [overview]);

  if (loading) {
    return (
      <div className="container-page max-w-4xl space-y-4 py-10">
        <Skeleton className="h-9 w-64" />
        <Skeleton className="h-2 w-full" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-40 w-full" />
      </div>
    );
  }

  if (error && !overview) {
    return (
      <div className="container-page max-w-4xl py-10">
        <ErrorState message={error} onRetry={load} />
      </div>
    );
  }

  if (!overview) return null;

  const hasResume = Boolean(overview.resume);

  return (
    <div className="container-page max-w-4xl py-8 md:py-10">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-serif text-3xl tracking-tight">Set up your profile</h1>
          <p className="mt-1.5 max-w-xl text-sm leading-relaxed text-muted">
            We read your resume and show what we found. Correct anything that is wrong —
            ranking is only as good as this profile.
          </p>
        </div>
        <div className="text-right">
          <p className="text-xs text-muted">Profile completeness</p>
          <p className="text-2xl font-semibold tabular-nums">{overview.completeness}%</p>
        </div>
      </div>

      <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-surface-2">
        <div
          className="h-full rounded-full bg-accent transition-all duration-500"
          style={{ width: `${Math.max(4, overview.completeness)}%` }}
        />
      </div>

      {error && (
        <div className="mt-4">
          <InlineNotice tone="danger">{error}</InlineNotice>
        </div>
      )}
      {savedAt && !error && (
        <div className="mt-4">
          <InlineNotice>Saved. Your changes are reflected in the next search.</InlineNotice>
        </div>
      )}

      <section className="mt-8 space-y-3">
        <SectionHeading index="01" title="Your resume" />
        {hasResume ? (
          <div className="surface-card flex flex-wrap items-center justify-between gap-3 p-4">
            <div>
              <p className="text-sm font-medium">{overview.resume?.display_name}</p>
              <p className="mt-0.5 text-xs text-muted">
                {overview.resume?.source_format?.toUpperCase()} · fidelity{" "}
                {overview.resume?.fidelity_class} · {overview.items.length} entries ·{" "}
                {overview.skills.length} skills
              </p>
            </div>
            <ResumeUpload compact onUploaded={() => void load()} />
          </div>
        ) : (
          <ResumeUpload onUploaded={() => void load()} />
        )}
        {overview.warnings.length > 0 && (
          <InlineNotice tone="warning">{overview.warnings.join(" · ")}</InlineNotice>
        )}
      </section>

      <section className="mt-8 space-y-3">
        <SectionHeading index="02" title="What we found" />
        <div className="surface-card grid gap-4 p-4 sm:grid-cols-2">
          <Field label="Headline" htmlFor="headline">
            <Input
              id="headline"
              value={headline}
              maxLength={200}
              onChange={(event) => setHeadline(event.target.value)}
              placeholder="Final-year CS student · backend"
            />
          </Field>
          <Field label="Current location" htmlFor="location">
            <Input
              id="location"
              value={location}
              maxLength={200}
              onChange={(event) => setLocation(event.target.value)}
              placeholder="Bengaluru, India"
            />
          </Field>
          <Field label="Graduation year" htmlFor="grad-year">
            <Input
              id="grad-year"
              inputMode="numeric"
              value={graduationYear}
              onChange={(event) => setGraduationYear(event.target.value.replace(/\D/g, "").slice(0, 4))}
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
        </div>

        {Object.entries(itemsByKind).map(([kind, items]) => (
          <ItemGroup key={kind} kind={kind} items={items} onChanged={load} />
        ))}

        <SkillsEditor
          resumeId={overview.resume?.id ?? null}
          skills={overview.skills}
          onChanged={load}
        />
      </section>

      <section className="mt-8 space-y-3">
        <SectionHeading index="03" title="What you want next" />
        <div className="surface-card space-y-5 p-4">
          <div>
            <Label>Work mode</Label>
            <div className="flex flex-wrap gap-2">
              {WORK_MODES.map((option) => (
                <ToggleChip
                  key={option.value}
                  active={workModes.includes(option.value)}
                  onClick={() => setWorkModes((current) => toggle(current, option.value))}
                >
                  {option.label}
                </ToggleChip>
              ))}
            </div>
            <p className="mt-1.5 text-xs text-muted">
              Leave empty for no strong preference. Remote is treated as a hard filter
              when you select it in the assistant.
            </p>
          </div>
          <div>
            <Label>Roles you are open to</Label>
            <div className="flex flex-wrap gap-2">
              {JOB_TYPES.map((option) => (
                <ToggleChip
                  key={option.value}
                  active={jobTypes.includes(option.value)}
                  onClick={() => setJobTypes((current) => toggle(current, option.value))}
                >
                  {option.label}
                </ToggleChip>
              ))}
            </div>
          </div>
        </div>
      </section>

      <div className="sticky bottom-4 mt-8 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-surface/95 p-3 shadow-sm backdrop-blur">
        <p className="px-1 text-xs text-muted">
          Signed in as {session?.user.email ?? "you"}.
        </p>
        <div className="flex items-center gap-2">
          <Button variant="secondary" onClick={saveProfile} loading={saving}>
            Save changes
          </Button>
          <Button
            onClick={async () => {
              if (!saving) await saveProfile();
              router.push("/chat");
            }}
          >
            Start searching <ArrowRight size={16} />
          </Button>
        </div>
      </div>
    </div>
  );
}

function SectionHeading({ index, title }: { index: string; title: string }) {
  return (
    <div className="flex items-center gap-2">
      <span className="font-serif text-lg text-muted/60">{index}</span>
      <h2 className="text-sm font-semibold uppercase tracking-wide text-muted">{title}</h2>
    </div>
  );
}

function ToggleChip({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={cn(
        "rounded-full border px-3 py-1.5 text-xs font-medium transition-colors",
        active
          ? "border-accent bg-accent-soft text-accent"
          : "border-border bg-surface text-muted hover:text-text",
      )}
    >
      {children}
    </button>
  );
}

function ItemGroup({
  kind,
  items,
  onChanged,
}: {
  kind: string;
  items: ProfileItem[];
  onChanged: () => void;
}) {
  const meta = KIND_META[kind] ?? { label: kind, icon: Sparkles };
  const Icon = meta.icon;

  return (
    <div className="surface-card p-4">
      <div className="mb-3 flex items-center gap-2">
        <Icon size={16} className="text-muted" />
        <h3 className="text-sm font-semibold">{meta.label}</h3>
        <span className="text-xs text-muted">({items.length})</span>
      </div>
      <div className="divide-y divide-border">
        {items.map((item) => (
          <ItemRow key={item.id} item={item} onChanged={onChanged} />
        ))}
      </div>
    </div>
  );
}

function ItemRow({ item, onChanged }: { item: ProfileItem; onChanged: () => void }) {
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(item.title ?? "");
  const [organization, setOrganization] = useState(item.organization ?? "");
  const [bullets, setBullets] = useState(
    item.bullets
      .map((bullet) => (typeof bullet === "string" ? bullet : ((bullet as { text?: string }).text ?? "")))
      .join("\n"),
  );
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      await apiFetch(`/resumes/${item.resume_id}/items/${item.id}`, {
        method: "PATCH",
        body: {
          title: title.trim() || null,
          organization: organization.trim() || null,
          bullets: bullets
            .split("\n")
            .map((line) => line.trim())
            .filter(Boolean),
        },
      });
      setEditing(false);
      onChanged();
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not save this entry.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="py-2.5 first:pt-0 last:pb-0">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-medium">{item.title || "Untitled entry"}</p>
          <p className="text-xs text-muted">
            {[item.organization, item.location, item.start_date, item.end_date]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {item.confidence < 0.7 && <Badge tone="warning">low confidence</Badge>}
          {item.is_user_edited && <Badge tone="accent">edited</Badge>}
          <button
            type="button"
            onClick={() => setEditing((value) => !value)}
            aria-label={editing ? "Stop editing" : "Edit entry"}
            className="rounded-md p-1.5 text-muted hover:bg-surface-2 hover:text-text"
          >
            <Pencil size={14} />
          </button>
        </div>
      </div>

      {!editing && item.bullets.length > 0 && (
        <ul className="mt-1.5 space-y-1 pl-4 text-xs text-muted">
          {item.bullets.slice(0, 3).map((bullet, index) => (
            <li key={index} className="list-disc">
              {typeof bullet === "string"
                ? bullet
                : ((bullet as { text?: string }).text ?? "")}
            </li>
          ))}
          {item.bullets.length > 3 && (
            <li className="list-none text-muted/70">+{item.bullets.length - 3} more</li>
          )}
        </ul>
      )}

      {editing && (
        <div className="mt-2 space-y-2 rounded-lg border border-border bg-surface-2/50 p-3">
          {error && <InlineNotice tone="danger">{error}</InlineNotice>}
          <div className="grid gap-2 sm:grid-cols-2">
            <Input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Title" />
            <Input
              value={organization}
              onChange={(event) => setOrganization(event.target.value)}
              placeholder="Organisation"
            />
          </div>
          <textarea
            value={bullets}
            onChange={(event) => setBullets(event.target.value)}
            rows={4}
            placeholder="One bullet per line"
            className="w-full resize-y rounded-lg border border-border bg-surface px-3 py-2 text-xs"
          />
          <div className="flex justify-end gap-2">
            <Button variant="ghost" size="sm" onClick={() => setEditing(false)}>
              Cancel
            </Button>
            <Button size="sm" loading={saving} onClick={save}>
              Save entry
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

function SkillsEditor({
  resumeId,
  skills,
  onChanged,
}: {
  resumeId: string | null;
  skills: Skill[];
  onChanged: () => void;
}) {
  const [adding, setAdding] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function add(event: React.FormEvent) {
    event.preventDefault();
    const name = adding.trim();
    if (!resumeId || !name) return;
    setBusy(true);
    setError(null);
    try {
      await apiFetch(`/resumes/${resumeId}/skills`, { body: { name } });
      setAdding("");
      onChanged();
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not add that skill.");
    } finally {
      setBusy(false);
    }
  }

  async function remove(skill: Skill) {
    if (!resumeId || !skill.id) return;
    setBusy(true);
    try {
      await apiFetch(`/resumes/${resumeId}/skills/${skill.id}`, { method: "DELETE" });
      onChanged();
    } catch {
      setError("Could not remove that skill.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="surface-card p-4">
      <div className="mb-3 flex items-center justify-between">
        <h3 className="text-sm font-semibold">Skills</h3>
        <span className="text-xs text-muted">{skills.length} extracted</span>
      </div>
      {error && <InlineNotice tone="danger">{error}</InlineNotice>}
      <div className="flex flex-wrap gap-1.5">
        {skills.map((skill) => (
          <Chip key={`${skill.canonical_name}-${skill.id}`} onRemove={skill.id ? () => remove(skill) : undefined}>
            {skill.canonical_name}
            {skill.source === "manual" && <span className="text-[10px] text-muted">· added</span>}
          </Chip>
        ))}
        {skills.length === 0 && <p className="text-xs text-muted">No skills extracted yet.</p>}
      </div>
      {resumeId && (
        <form onSubmit={add} className="mt-3 flex max-w-xs items-center gap-2">
          <Input
            value={adding}
            onChange={(event) => setAdding(event.target.value)}
            placeholder="Add a skill"
            maxLength={120}
          />
          <Button type="submit" size="sm" variant="secondary" loading={busy} disabled={!adding.trim()}>
            <Plus size={14} />
          </Button>
        </form>
      )}
    </div>
  );
}
