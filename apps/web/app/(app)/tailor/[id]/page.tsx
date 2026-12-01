"use client";

import {
  AlertTriangle,
  ArrowLeft,
  Check,
  CheckCircle2,
  Download,
  ExternalLink,
  FileText,
  Lock,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Trash2,
  Undo2,
  Wand2,
  X,
} from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import {
  EDIT_TYPE_LABEL,
  STRATEGY_LABEL,
  tailoringStatus,
} from "@/components/tailoring-status";
import {
  Badge,
  Button,
  ErrorState,
  InlineNotice,
  Skeleton,
  Spinner,
  cn,
} from "@/components/ui";
import { apiFetch, ApiError } from "@/lib/api";
import { formatDate, relativeTime } from "@/lib/format";
import type { Tailoring, TailoringEdit } from "@/lib/types";

function fileStem(value: string): string {
  return (
    value
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "") || "resume"
  );
}

async function saveBlob(path: string, filename: string) {
  const response = await apiFetch<Response>(path, { raw: true });
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export default function TailoringWorkspacePage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const tailoringId = params?.id;

  const [tailoring, setTailoring] = useState<Tailoring | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busyEdit, setBusyEdit] = useState<{ id: string; status: "accepted" | "rejected" } | null>(
    null,
  );
  const [approving, setApproving] = useState(false);
  const [approvedReview, setApprovedReview] = useState(false);
  const [regenerating, setRegenerating] = useState(false);
  const [downloading, setDownloading] = useState<string | null>(null);
  const [creatingVersion, setCreatingVersion] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const load = useCallback(
    async (quiet = false) => {
      if (!tailoringId) return;
      if (!quiet) setLoading(true);
      setError(null);
      try {
        setTailoring(await apiFetch<Tailoring>(`/tailorings/${tailoringId}`));
      } catch (cause) {
        setError(cause instanceof ApiError ? cause.message : "Could not load this tailoring.");
      } finally {
        if (!quiet) setLoading(false);
      }
    },
    [tailoringId],
  );

  useEffect(() => {
    void load();
  }, [load]);

  async function setEditStatus(edit: TailoringEdit, status: "accepted" | "rejected") {
    if (!tailoring || busyEdit) return;
    setBusyEdit({ id: edit.id, status });
    setActionError(null);
    try {
      await apiFetch(`/tailorings/${tailoring.id}/edits/${edit.id}`, {
        method: "PATCH",
        body: { status },
      });
      await load(true);
    } catch (cause) {
      setActionError(cause instanceof ApiError ? cause.message : "Could not update that edit.");
    } finally {
      setBusyEdit(null);
    }
  }

  async function approveAndGenerate() {
    if (!tailoring || approving || !approvedReview) return;
    setApproving(true);
    setActionError(null);
    setTailoring((current) => (current ? { ...current, status: "generating" } : current));
    try {
      const next = await apiFetch<Tailoring>(`/tailorings/${tailoring.id}/generate`, {
        method: "POST",
        body: { approved: true },
      });
      setTailoring(next);
    } catch (cause) {
      setActionError(
        cause instanceof ApiError
          ? cause.message
          : "The tailored file could not be generated. Your original is unchanged.",
      );
      await load(true);
    } finally {
      setApproving(false);
    }
  }

  async function regenerate() {
    if (!tailoring || regenerating) return;
    setRegenerating(true);
    setActionError(null);
    try {
      const next = await apiFetch<Tailoring>(`/tailorings/${tailoring.id}/regenerate`, {
        method: "POST",
      });
      setTailoring(next);
    } catch (cause) {
      setActionError(cause instanceof ApiError ? cause.message : "Could not regenerate the file.");
      await load(true);
    } finally {
      setRegenerating(false);
    }
  }

  async function download(format: "pdf" | "docx") {
    if (!tailoring || downloading) return;
    setDownloading(format);
    setActionError(null);
    try {
      const name = `${fileStem(tailoring.resume.display_name)}-tailored-${tailoring.id.slice(0, 8)}.${format}`;
      await saveBlob(`/tailorings/${tailoring.id}/download?format=${format}`, name);
    } catch (cause) {
      setActionError(cause instanceof ApiError ? cause.message : "Could not download the file.");
    } finally {
      setDownloading(null);
    }
  }

  async function startNewVersion() {
    if (!tailoring || creatingVersion) return;
    setCreatingVersion(true);
    setActionError(null);
    try {
      const next = await apiFetch<Tailoring>("/tailorings", {
        method: "POST",
        body: {
          resume_id: tailoring.resume.id,
          job_id: tailoring.job.id,
          force: true,
        },
      });
      router.push(`/tailor/${next.id}`);
    } catch (cause) {
      setActionError(cause instanceof ApiError ? cause.message : "Could not start a new version.");
    } finally {
      setCreatingVersion(false);
    }
  }

  async function remove() {
    if (!tailoring || deleting) return;
    if (!window.confirm("Delete this tailoring and its generated files? Your original resume stays.")) {
      return;
    }
    setDeleting(true);
    setActionError(null);
    try {
      await apiFetch(`/tailorings/${tailoring.id}`, { method: "DELETE" });
      router.replace("/tailor");
    } catch (cause) {
      setActionError(cause instanceof ApiError ? cause.message : "Could not delete this tailoring.");
      setDeleting(false);
    }
  }

  if (loading && !tailoring) {
    return (
      <div className="container-page max-w-6xl space-y-4 py-8">
        <Skeleton className="h-6 w-40" />
        <Skeleton className="h-24 w-full" />
        <div className="grid gap-4 lg:grid-cols-[1.6fr_1fr]">
          <Skeleton className="h-96 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      </div>
    );
  }

  if (error && !tailoring) {
    return (
      <div className="container-page max-w-3xl py-10">
        <ErrorState
          title="This tailoring could not be loaded"
          message={error}
          onRetry={() => void load()}
        />
      </div>
    );
  }

  if (!tailoring) return null;

  const meta = tailoringStatus(tailoring.status);
  const accepted = tailoring.edits.filter((edit) => edit.status === "accepted");
  const blocked = tailoring.edits.filter((edit) => edit.status === "blocked");
  const rejected = tailoring.edits.filter((edit) => edit.status === "rejected");
  const waiting = tailoring.status === "pending_approval";
  const generating = tailoring.status === "generating" || approving || regenerating;
  const ready = tailoring.status === "ready";
  const editable = !generating;

  return (
    <div className="container-page max-w-6xl py-6 md:py-8">
      <Link
        href="/tailor"
        className="inline-flex items-center gap-1.5 text-xs text-muted transition-colors hover:text-text"
      >
        <ArrowLeft size={14} /> All tailored resumes
      </Link>

      <header className="mt-3 border-b border-border pb-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-balance text-2xl font-semibold tracking-tight">
                {tailoring.job.title}
              </h1>
              <Badge tone={meta.tone}>{meta.label}</Badge>
              {tailoring.dirty && <Badge tone="warning">Needs regeneration</Badge>}
            </div>
            <p className="mt-1 text-sm text-muted">
              {tailoring.job.company} · for “{tailoring.resume.display_name}”
            </p>
            <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted">
              <span className="inline-flex items-center gap-1">
                <FileText size={11} /> {STRATEGY_LABEL[tailoring.strategy] ?? tailoring.strategy}
              </span>
              <span>
                {tailoring.resume.source_format.toUpperCase()} ·{" "}
                {tailoring.resume.fidelity_class} fidelity
              </span>
              <span>Created {formatDate(tailoring.created_at)}</span>
              {tailoring.generated_at && (
                <span>Generated {relativeTime(tailoring.generated_at) || "recently"}</span>
              )}
              {tailoring.job.apply_url && (
                <a
                  href={tailoring.job.apply_url}
                  target="_blank"
                  rel="noreferrer noopener"
                  className="inline-flex items-center gap-1 underline decoration-dotted hover:text-text"
                >
                  Original posting <ExternalLink size={10} />
                </a>
              )}
            </div>
          </div>
          <Button
            variant="ghost"
            size="sm"
            loading={deleting}
            onClick={() => void remove()}
            className="text-muted hover:text-[var(--ineligible)]"
          >
            <Trash2 size={14} /> Delete
          </Button>
        </div>
      </header>

      {actionError && (
        <div className="mt-4">
          <InlineNotice tone="danger">{actionError}</InlineNotice>
        </div>
      )}

      {(generating || tailoring.status === "generating") && (
        <div className="mt-4 flex items-center gap-2 rounded-lg border border-border bg-surface-2 px-3 py-2.5 text-xs text-muted">
          <Spinner />
          Generating your tailored file and previews. Your original is never modified.
        </div>
      )}

      {tailoring.status === "failed" && (
        <div className="mt-4">
          <InlineNotice tone="danger">
            {String(tailoring.model_meta?.error ?? "Generation failed.")} No file was replaced.
          </InlineNotice>
        </div>
      )}

      {tailoring.dirty && ready && (
        <div className="mt-4">
          <InlineNotice tone="warning">
            You changed the plan after the file was generated. The previews and downloads below
            still reflect the previous version — regenerate to apply the current edits.
          </InlineNotice>
        </div>
      )}

      <div className="mt-6 grid gap-6 lg:grid-cols-[1.65fr_1fr]">
        <div className="min-w-0 space-y-5">
          {waiting && (
            <section className="surface-card border-[var(--potential)]/40 p-4">
              <div className="flex items-center gap-2">
                <CheckCircle2 size={16} className="text-[var(--potential)]" />
                <h2 className="text-sm font-semibold">Your approval is required</h2>
              </div>
              <p className="mt-1.5 text-xs leading-relaxed text-muted">
                Nothing has been written yet. Review every change below, then confirm. Generation
                works on a copy of your file; the original stays exactly as uploaded.
              </p>
              <label className="mt-3 flex cursor-pointer items-start gap-2 text-xs text-text">
                <input
                  type="checkbox"
                  checked={approvedReview}
                  disabled={generating}
                  onChange={(event) => setApprovedReview(event.target.checked)}
                  className="mt-0.5 h-4 w-4 accent-[var(--accent)]"
                />
                I reviewed every accepted change and confirm they are accurate.
              </label>
              <Button
                className="mt-3 w-full sm:w-auto"
                loading={approving}
                disabled={!approvedReview || generating}
                onClick={() => void approveAndGenerate()}
              >
                <Wand2 size={15} /> Approve &amp; generate file
              </Button>
              <p className="mt-2 text-[10px] leading-relaxed text-muted">
                {accepted.length} accepted · {blocked.length} refused by the accuracy checks ·{" "}
                {rejected.length} skipped
              </p>
            </section>
          )}

          {ready && tailoring.dirty && (
            <Button
              loading={regenerating}
              onClick={() => void regenerate()}
              className="w-full sm:w-auto"
            >
              <RefreshCw size={15} /> Regenerate with current edits
            </Button>
          )}

          <section>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold uppercase tracking-wide text-muted">
                Proposed changes
              </h2>
              <span className="text-[11px] text-muted">
                {accepted.length} accepted · {rejected.length} skipped
              </span>
            </div>

            {tailoring.edits.length === 0 ? (
              <div className="surface-card p-4">
                <p className="text-sm text-muted">
                  No safe wording changes were available. This usually means the resume already
                  matches the posting’s terminology, or the relevant lines are contact or heading
                  text that is never rewritten.
                </p>
              </div>
            ) : (
              <ul className="space-y-2.5">
                {tailoring.edits
                  .filter((edit) => edit.status !== "blocked")
                  .map((edit) => (
                    <EditCard
                      key={edit.id}
                      edit={edit}
                      busy={busyEdit?.id === edit.id ? busyEdit.status : null}
                      disabled={!editable || busyEdit !== null}
                      onAccept={() => void setEditStatus(edit, "accepted")}
                      onReject={() => void setEditStatus(edit, "rejected")}
                    />
                  ))}
              </ul>
            )}

            {blocked.length > 0 && (
              <div className="mt-5">
                <h3 className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted">
                  <ShieldCheck size={13} /> Refused for accuracy
                </h3>
                <p className="mb-2 text-[11px] leading-relaxed text-muted">
                  These suggestions were discarded by deterministic checks before they could reach
                  your document. They cannot be accepted.
                </p>
                <ul className="space-y-2">
                  {blocked.map((edit) => (
                    <BlockedCard key={edit.id} edit={edit} />
                  ))}
                </ul>
              </div>
            )}
          </section>

          {ready && (
            <section className="surface-card p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold">Preview</h2>
                <span className="text-[11px] text-muted">
                  {tailoring.preview_urls.length} page
                  {tailoring.preview_urls.length === 1 ? "" : "s"} rendered
                </span>
              </div>
              <TailoredPreview tailoring={tailoring} />
            </section>
          )}
        </div>

        <aside className="space-y-4">
          <section className="surface-card p-4">
            <h2 className="flex items-center gap-2 text-sm font-semibold">
              <Lock size={14} className="text-muted" /> What is preserved
            </h2>
            <ul className="mt-2 space-y-1.5 text-[11px] leading-relaxed text-muted">
              {(tailoring.edit_plan.limits ?? []).map((limit) => (
                <li key={limit}>· {limit}</li>
              ))}
            </ul>
          </section>

          {(tailoring.edit_plan.notes ?? []).length > 0 && (
            <section className="surface-card p-4">
              <h2 className="text-sm font-semibold">Notes about this plan</h2>
              <ul className="mt-2 space-y-1.5 text-[11px] leading-relaxed text-muted">
                {(tailoring.edit_plan.notes ?? []).map((note) => (
                  <li key={note}>· {note}</li>
                ))}
              </ul>
              <p className="mt-2 text-[10px] text-muted/80">
                Source: {tailoring.edit_plan.source === "deterministic+llm"
                  ? "deterministic checks + language model"
                  : "deterministic checks only"}
              </p>
            </section>
          )}

          {(tailoring.edit_plan.gaps ?? []).length > 0 && (
            <section className="surface-card border-[var(--potential)]/30 p-4">
              <h2 className="flex items-center gap-2 text-sm font-semibold">
                <AlertTriangle size={14} className="text-[var(--potential)]" /> Skills we did not add
              </h2>
              <p className="mt-1 text-[11px] leading-relaxed text-muted">
                The posting mentions these, but your resume does not claim them. Adding them
                automatically would be dishonest, so they are never inserted.
              </p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {(tailoring.edit_plan.gaps ?? []).map((gap) => (
                  <span
                    key={gap}
                    className="rounded-full border border-dashed border-border px-2 py-0.5 text-[11px] text-muted"
                  >
                    {gap}
                  </span>
                ))}
              </div>
            </section>
          )}

          <section className="surface-card p-4">
            <h2 className="text-sm font-semibold">Accuracy checks</h2>
            <dl className="mt-2 grid grid-cols-2 gap-2 text-xs">
              <Fact label="Accepted" value={accepted.length} />
              <Fact label="Applied" value={tailoring.changes_summary?.applied ?? 0} />
              <Fact label="Refused" value={blocked.length} tone="warning" />
              <Fact label="Skipped" value={rejected.length} />
            </dl>
            <p className="mt-3 text-[10px] leading-relaxed text-muted/80">
              Numbers, dates, employers, institutions, contact details and skill claims are
              compared with the original text before any edit is written.
            </p>
          </section>

          {ready && (
            <section className="surface-card p-4">
              <h2 className="text-sm font-semibold">Download</h2>
              <div className="mt-2 grid gap-2">
                <Button
                  variant="secondary"
                  size="sm"
                  loading={downloading === "docx"}
                  disabled={!tailoring.downloads.docx || downloading !== null}
                  onClick={() => void download("docx")}
                >
                  <Download size={14} /> Tailored DOCX
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  loading={downloading === "pdf"}
                  disabled={!tailoring.downloads.pdf || downloading !== null}
                  onClick={() => void download("pdf")}
                >
                  <Download size={14} /> Tailored PDF
                </Button>
              </div>
              {!tailoring.downloads.pdf && (
                <p className="mt-2 text-[10px] leading-relaxed text-muted">
                  PDF export needs LibreOffice on the server and is not available right now. The
                  DOCX opens in Word, Google Docs or LibreOffice with the original design intact.
                </p>
              )}
            </section>
          )}

          <section className="surface-card p-4">
            <h2 className="text-sm font-semibold">Versions</h2>
            <div className="mt-2 space-y-2">
              {tailoring.parent_id && (
                <Link
                  href={`/tailor/${tailoring.parent_id}`}
                  className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
                >
                  <Undo2 size={12} /> Open previous version
                </Link>
              )}
              <Button
                variant="secondary"
                size="sm"
                className="w-full"
                loading={creatingVersion}
                onClick={() => void startNewVersion()}
              >
                <Sparkles size={14} /> Start a new plan
              </Button>
              <p className="text-[10px] leading-relaxed text-muted">
                A new plan re-runs the checks against the same resume and job. Existing files are
                kept until you delete them.
              </p>
            </div>
          </section>
        </aside>
      </div>
    </div>
  );
}

function Fact({
  label,
  value,
  tone,
}: {
  label: string;
  value: number;
  tone?: "warning";
}) {
  return (
    <div className="rounded-lg border border-border bg-surface-2/50 px-2 py-1.5">
      <dt className="text-[10px] uppercase tracking-wide text-muted">{label}</dt>
      <dd
        className={cn(
          "text-base font-semibold tabular-nums",
          tone === "warning" && value > 0 && "text-[var(--potential)]",
        )}
      >
        {value}
      </dd>
    </div>
  );
}

function EditCard({
  edit,
  busy,
  disabled,
  onAccept,
  onReject,
}: {
  edit: TailoringEdit;
  busy: "accepted" | "rejected" | null;
  disabled: boolean;
  onAccept: () => void;
  onReject: () => void;
}) {
  const accepted = edit.status === "accepted";
  const rejected = edit.status === "rejected";
  return (
    <li
      className={cn(
        "surface-card p-3",
        rejected && "opacity-60",
        accepted && "border-[var(--eligible)]/30",
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge tone="neutral">{EDIT_TYPE_LABEL[edit.edit_type] ?? edit.edit_type}</Badge>
          <Badge tone={edit.source === "llm" ? "accent" : "neutral"}>
            {edit.source === "llm" ? "AI wording" : "Rule-based"}
          </Badge>
          {edit.job_keyword && <Badge tone="neutral">{edit.job_keyword}</Badge>}
          {edit.applied && (
            <Badge tone="success">
              <Check size={10} /> Applied
            </Badge>
          )}
        </div>
        <div className="flex items-center gap-1">
          <Button
            variant={accepted ? "primary" : "ghost"}
            size="sm"
            loading={busy === "accepted"}
            disabled={disabled || busy !== null || accepted}
            onClick={onAccept}
          >
            Keep
          </Button>
          <Button
            variant="ghost"
            size="sm"
            loading={busy === "rejected"}
            disabled={disabled || busy !== null}
            onClick={onReject}
          >
            <X size={13} /> Skip
          </Button>
        </div>
      </div>

      <div className="mt-2 space-y-1.5 text-[12px] leading-relaxed">
        <p className="rounded-md bg-[var(--ineligible)]/5 px-2 py-1.5 text-muted line-through decoration-[var(--ineligible)]/40">
          {edit.before_text}
        </p>
        <p className="rounded-md bg-[var(--eligible)]/5 px-2 py-1.5 text-text">
          {edit.after_text}
        </p>
      </div>
      {edit.rationale && <p className="mt-1.5 text-[11px] text-muted">{edit.rationale}</p>}
    </li>
  );
}

function BlockedCard({ edit }: { edit: TailoringEdit }) {
  return (
    <li className="rounded-lg border border-dashed border-border bg-surface-2/40 p-3">
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone="danger">
          <Lock size={10} /> Refused
        </Badge>
        <Badge tone="neutral">{EDIT_TYPE_LABEL[edit.edit_type] ?? edit.edit_type}</Badge>
      </div>
      <p className="mt-2 text-[12px] leading-relaxed text-muted">{edit.before_text}</p>
      {edit.blocked_reason && (
        <p className="mt-1.5 text-[11px] leading-relaxed text-[var(--ineligible)]">
          {edit.blocked_reason}
        </p>
      )}
    </li>
  );
}

function TailoredPreview({ tailoring }: { tailoring: Tailoring }) {
  const patch = (tailoring.fidelity_report.patch ?? {}) as Record<string, unknown>;
  const substitutions = (patch.font_substitutions ?? {}) as Record<string, string>;
  const failed = Array.isArray(patch.failed) ? patch.failed.length : 0;
  const warnings = tailoring.fidelity_report.warnings ?? [];

  const pages = useMemo(
    () => tailoring.preview_urls.map((url, index) => ({ url, page: index + 1 })),
    [tailoring.preview_urls],
  );

  return (
    <div className="mt-3 space-y-3">
      {pages.length === 0 ? (
        <InlineNotice tone="warning">
          No rendered preview is available. That happens when the server has no PDF renderer for
          this format, or every edit was refused. The download keeps the original layout.
        </InlineNotice>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {pages.map(({ url, page }) => (
            <PreviewImage key={url} url={url} label={`Page ${page}`} />
          ))}
        </div>
      )}

      {Object.keys(substitutions).length > 0 && (
        <p className="text-[10px] leading-relaxed text-muted">
          Fonts inside edited boxes:{" "}
          {Object.entries(substitutions)
            .map(([source, target]) => `${source} → ${target}`)
            .join(", ")}
          .
        </p>
      )}
      {failed > 0 && (
        <InlineNotice tone="warning">
          {failed} edit{failed === 1 ? "" : "s"} could not be placed without moving other content
          and {failed === 1 ? "was" : "were"} refused. The affected lines are unchanged.
        </InlineNotice>
      )}
      {warnings.map((warning) => (
        <InlineNotice key={warning} tone="warning">
          {warning}
        </InlineNotice>
      ))}
      {typeof patch.note === "string" && patch.note && (
        <p className="text-[10px] leading-relaxed text-muted">{patch.note}</p>
      )}
    </div>
  );
}

function PreviewImage({ url, label }: { url: string; label: string }) {
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);

  return (
    <figure className="overflow-hidden rounded-lg border border-border bg-surface-2">
      {!loaded && !failed && (
        <div className="flex h-40 items-center justify-center">
          <Spinner />
        </div>
      )}
      {failed ? (
        <div className="flex h-40 flex-col items-center justify-center gap-1 px-3 text-center">
          <AlertTriangle size={16} className="text-[var(--potential)]" />
          <p className="text-[11px] text-muted">This preview could not be rendered.</p>
        </div>
      ) : (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={url}
          alt={label}
          onLoad={() => setLoaded(true)}
          onError={() => setFailed(true)}
          className={cn("w-full", !loaded && "hidden")}
        />
      )}
      <figcaption className="border-t border-border px-2 py-1 text-[10px] text-muted">
        {label}
      </figcaption>
    </figure>
  );
}
