"use client";

import { AlertTriangle, ArrowLeft, Download, FileText, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Badge, Button, ErrorState, InlineNotice, Skeleton, Spinner, cn } from "@/components/ui";
import { apiFetch, ApiError } from "@/lib/api";
import { formatBytes, formatDate, titleCase } from "@/lib/format";
import type { ResumeDetail } from "@/lib/types";

export default function ResumePreviewPage() {
  const params = useParams<{ id: string }>();
  const resumeId = params?.id;
  const [resume, setResume] = useState<ResumeDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);

  const load = useCallback(async () => {
    if (!resumeId) return;
    setLoading(true);
    setError(null);
    try {
      setResume(await apiFetch<ResumeDetail>(`/resumes/${resumeId}`));
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not load this resume.");
    } finally {
      setLoading(false);
    }
  }, [resumeId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function download() {
    if (!resume || downloading) return;
    setDownloading(true);
    try {
      const response = await apiFetch<Response>(`/resumes/${resume.id}/download`, { raw: true });
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = resume.original_filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not download the original.");
    } finally {
      setDownloading(false);
    }
  }

  if (loading && !resume) {
    return (
      <div className="container-page max-w-4xl space-y-4 py-8">
        <Skeleton className="h-6 w-40" />
        <Skeleton className="h-12 w-2/3" />
        <Skeleton className="h-96 w-full" />
      </div>
    );
  }

  if (error && !resume) {
    return (
      <div className="container-page max-w-3xl py-10">
        <ErrorState title="This resume could not be loaded" message={error} onRetry={() => void load()} />
      </div>
    );
  }

  if (!resume) return null;

  const reason = String(resume.fidelity_report?.reason ?? "");

  return (
    <div className="container-page max-w-4xl py-6 md:py-8">
      <Link
        href="/profile"
        className="inline-flex items-center gap-1.5 text-xs text-muted transition-colors hover:text-text"
      >
        <ArrowLeft size={14} /> Back to profile
      </Link>

      <header className="mt-3 flex flex-wrap items-start justify-between gap-3 border-b border-border pb-5">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-balance text-2xl font-semibold tracking-tight">
              {resume.display_name}
            </h1>
            <Badge tone={resume.parse_status === "parsed" ? "success" : "warning"}>
              {resume.parse_status}
            </Badge>
            <Badge tone={resume.fidelity_class === "high" ? "success" : "neutral"}>
              {resume.fidelity_class} fidelity
            </Badge>
          </div>
          <p className="mt-1.5 text-xs text-muted">
            {resume.original_filename} · {resume.source_format.toUpperCase()} ·{" "}
            {resume.page_count} page{resume.page_count === 1 ? "" : "s"} ·{" "}
            {formatBytes(resume.size_bytes)} · uploaded {formatDate(resume.created_at)}
          </p>
        </div>
        <Button variant="secondary" size="sm" loading={downloading} onClick={() => void download()}>
          <Download size={14} /> Download original
        </Button>
      </header>

      {error && (
        <div className="mt-4">
          <InlineNotice tone="danger">{error}</InlineNotice>
        </div>
      )}

      {resume.preview_urls.length === 0 ? (
        <div className="mt-5">
          <InlineNotice tone="warning">
            No image preview is available for this document. DOCX files are previewed after
            tailoring when a PDF renderer is available on the server; the file itself is intact
            and can be downloaded above.
          </InlineNotice>
        </div>
      ) : (
        <div className="mt-5 space-y-4">
          {resume.preview_urls.map((url, index) => (
            <PreviewImage key={url} url={url} page={index + 1} />
          ))}
        </div>
      )}

      <div className="mt-6 grid gap-4 sm:grid-cols-2">
        <section className="surface-card p-4">
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            <FileText size={14} className="text-muted" /> Document model
          </h2>
          <dl className="mt-2 space-y-1.5 text-xs text-muted">
            <Row label="Blocks parsed" value={String(resume.block_count)} />
            <Row label="Source format" value={resume.source_format.toUpperCase()} />
            <Row label="Fidelity" value={titleCase(resume.fidelity_class)} />
            <Row label="Primary" value={resume.is_primary ? "Yes" : "No"} />
          </dl>
          {reason && <p className="mt-3 text-[11px] leading-relaxed text-muted">{reason}</p>}
        </section>

        <section className="surface-card p-4">
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            <ShieldCheck size={14} className="text-muted" /> Preservation notes
          </h2>
          {resume.warnings.length === 0 ? (
            <p className="mt-2 text-xs leading-relaxed text-muted">
              Nothing was approximated while reading this document. Tailoring changes wording
              only; fonts, spacing and structure stay as uploaded.
            </p>
          ) : (
            <ul className="mt-2 space-y-1.5 text-[11px] leading-relaxed text-muted">
              {resume.warnings.map((warning) => (
                <li key={warning}>· {warning}</li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt>{label}</dt>
      <dd className="text-right text-text">{value}</dd>
    </div>
  );
}

function PreviewImage({ url, page }: { url: string; page: number }) {
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);

  return (
    <figure className="overflow-hidden rounded-xl border border-border bg-surface-2">
      {!loaded && !failed && (
        <div className="flex h-64 items-center justify-center">
          <Spinner />
        </div>
      )}
      {failed ? (
        <div className="flex h-64 flex-col items-center justify-center gap-1.5 px-4 text-center">
          <AlertTriangle size={18} className="text-[var(--potential)]" />
          <p className="text-xs text-muted">Page {page} could not be rendered.</p>
        </div>
      ) : (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={url}
          alt={`Resume page ${page}`}
          onLoad={() => setLoaded(true)}
          onError={() => setFailed(true)}
          className={cn("w-full", !loaded && "hidden")}
        />
      )}
      <figcaption className="border-t border-border px-3 py-1.5 text-[10px] text-muted">
        Page {page}
      </figcaption>
    </figure>
  );
}
