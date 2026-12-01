"use client";

import { ArrowRight, FileText, Sparkles, Trash2, Wand2 } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { tailoringStatus, STRATEGY_LABEL } from "@/components/tailoring-status";
import { Badge, Button, EmptyState, ErrorState, InlineNotice, Skeleton } from "@/components/ui";
import { apiFetch, ApiError } from "@/lib/api";
import { formatDate, relativeTime } from "@/lib/format";
import type { Tailoring } from "@/lib/types";

export default function TailorListPage() {
  const [items, setItems] = useState<Tailoring[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [deleting, setDeleting] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setItems(await apiFetch<Tailoring[]>("/tailorings"));
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not load your tailorings.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function remove(id: string) {
    if (deleting) return;
    if (!window.confirm("Delete this tailoring and its generated files? Your original resume stays.")) {
      return;
    }
    setDeleting(id);
    try {
      await apiFetch(`/tailorings/${id}`, { method: "DELETE" });
      setItems((current) => (current ? current.filter((item) => item.id !== id) : current));
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not delete this tailoring.");
    } finally {
      setDeleting(null);
    }
  }

  return (
    <div className="container-page max-w-5xl py-6 md:py-8">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-serif text-3xl tracking-tight">Tailored resumes</h1>
          <p className="mt-1 text-sm text-muted">
            Every version keeps your original design and refuses claims your resume does not
            already support.
          </p>
        </div>
        <Link
          href="/discover"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-accent hover:underline"
        >
          Find a role to tailor for <ArrowRight size={13} />
        </Link>
      </div>

      {error && (
        <div className="mt-4">
          <InlineNotice tone="danger">{error}</InlineNotice>
        </div>
      )}

      {loading && !items ? (
        <div className="mt-6 space-y-3">
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-24 w-full" />
        </div>
      ) : !items || items.length === 0 ? (
        <div className="mt-6">
          <EmptyState
            icon={<Wand2 size={26} />}
            title="No tailored resumes yet"
            description="Open a job from Discover and choose “Tailor my resume”. You will review every proposed change before anything is generated."
            action={
              <Link
                href="/discover"
                className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-accent px-3.5 text-sm font-medium text-accent-fg hover:opacity-90"
              >
                <Sparkles size={14} /> Discover roles
              </Link>
            }
          />
        </div>
      ) : (
        <ul className="mt-6 space-y-3">
          {items.map((item) => {
            const meta = tailoringStatus(item.status);
            const applied = item.changes_summary?.applied ?? 0;
            const blocked = item.changes_summary?.blocked ?? 0;
            return (
              <li key={item.id} className="surface-card p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="truncate text-sm font-semibold">{item.job.title}</h2>
                      <Badge tone={meta.tone}>{meta.label}</Badge>
                      {item.dirty && <Badge tone="warning">Changes not regenerated</Badge>}
                    </div>
                    <p className="mt-1 text-xs text-muted">{item.job.company}</p>
                    <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted">
                      <span className="inline-flex items-center gap-1">
                        <FileText size={11} /> {item.resume.display_name}
                      </span>
                      <span>{STRATEGY_LABEL[item.strategy] ?? item.strategy}</span>
                      <span>Created {formatDate(item.created_at)}</span>
                      {item.generated_at && (
                        <span>Generated {relativeTime(item.generated_at) || "recently"}</span>
                      )}
                    </p>
                    {(applied > 0 || blocked > 0) && (
                      <p className="mt-1 text-[11px] text-muted">
                        {applied} change{applied === 1 ? "" : "s"} applied
                        {blocked > 0 ? ` · ${blocked} refused by the accuracy checks` : ""}
                      </p>
                    )}
                  </div>

                  <div className="flex shrink-0 items-center gap-1.5">
                    <Link
                      href={`/tailor/${item.id}`}
                      className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-border bg-surface px-3 text-xs font-medium transition-colors hover:bg-surface-2"
                    >
                      Open workspace
                    </Link>
                    <Button
                      variant="ghost"
                      size="sm"
                      loading={deleting === item.id}
                      onClick={() => void remove(item.id)}
                      aria-label="Delete tailoring"
                    >
                      <Trash2 size={14} />
                    </Button>
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
