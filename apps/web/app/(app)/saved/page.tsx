"use client";

import { Bookmark, FileText, Trash2 } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { JobCard } from "@/components/job-card";
import {
  Button,
  EmptyState,
  ErrorState,
  InlineNotice,
  Skeleton,
  Textarea,
} from "@/components/ui";
import { apiFetch, ApiError } from "@/lib/api";
import { relativeTime } from "@/lib/format";
import type { SavedJob } from "@/lib/types";

export default function SavedPage() {
  const [saved, setSaved] = useState<SavedJob[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const rows = await apiFetch<SavedJob[]>("/saved");
      setSaved(rows);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not load your saved roles.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function remove(jobId: string) {
    const previous = saved;
    setSaved((current) => current.filter((entry) => entry.job.id !== jobId));
    try {
      await apiFetch(`/jobs/${jobId}/save`, { method: "DELETE" });
    } catch (cause) {
      setSaved(previous);
      setError(cause instanceof ApiError ? cause.message : "Could not remove that role.");
    }
  }

  async function saveNote(jobId: string, note: string) {
    const rows = await apiFetch<SavedJob>(`/saved/${jobId}`, {
      method: "PATCH",
      body: { note: note.trim() || null },
    });
    setSaved((current) => current.map((entry) => (entry.job.id === jobId ? rows : entry)));
  }

  if (loading) {
    return (
      <div className="container-page max-w-5xl space-y-4 py-8">
        <Skeleton className="h-8 w-40" />
        <div className="grid gap-3 md:grid-cols-2">
          {Array.from({ length: 4 }).map((_, index) => (
            <Skeleton key={index} className="h-52 w-full" />
          ))}
        </div>
      </div>
    );
  }

  if (error && saved.length === 0) {
    return (
      <div className="container-page max-w-3xl py-10">
        <ErrorState message={error} onRetry={load} />
      </div>
    );
  }

  return (
    <div className="container-page max-w-5xl py-6 md:py-8">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-serif text-3xl tracking-tight">Saved</h1>
          <p className="mt-1 text-sm text-muted">
            Roles you set aside. Saving never contacts the employer or submits anything.
          </p>
        </div>
        <span className="text-xs text-muted">
          {saved.length} saved role{saved.length === 1 ? "" : "s"}
        </span>
      </div>

      {error && (
        <div className="mt-4">
          <InlineNotice tone="danger">{error}</InlineNotice>
        </div>
      )}

      {saved.length === 0 ? (
        <div className="mt-6">
          <EmptyState
            icon={<Bookmark size={24} />}
            title="Nothing saved yet"
            description="Save a role from a search result or a job page and it will appear here with your notes."
            action={
              <Link href="/discover">
                <Button variant="secondary" size="sm">
                  Browse roles
                </Button>
              </Link>
            }
          />
        </div>
      ) : (
        <div className="mt-6 grid gap-4 md:grid-cols-2">
          {saved.map((entry) => (
            <SavedCard
              key={entry.id}
              entry={entry}
              onRemove={() => remove(entry.job.id)}
              onSaveNote={(note) => saveNote(entry.job.id, note)}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function SavedCard({
  entry,
  onRemove,
  onSaveNote,
}: {
  entry: SavedJob;
  onRemove: () => Promise<void>;
  onSaveNote: (note: string) => Promise<void>;
}) {
  const [note, setNote] = useState(entry.note ?? "");
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [removing, setRemoving] = useState(false);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await onSaveNote(note);
      setEditing(false);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not save that note.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2">
      <JobCard job={{ ...entry.job, saved: true }} match={entry.job.match} showSave={false} />

      <div className="surface-card space-y-2 p-3">
        <div className="flex items-center justify-between gap-2">
          <p className="inline-flex items-center gap-1.5 text-[11px] text-muted">
            <Bookmark size={11} /> Saved {relativeTime(entry.created_at) || "recently"}
          </p>
          <button
            type="button"
            onClick={async () => {
              setRemoving(true);
              try {
                await onRemove();
              } finally {
                setRemoving(false);
              }
            }}
            disabled={removing}
            className="inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-[11px] text-muted transition-colors hover:bg-surface-2 hover:text-[var(--ineligible)] disabled:opacity-50"
          >
            <Trash2 size={12} /> Remove
          </button>
        </div>

        {error && <InlineNotice tone="danger">{error}</InlineNotice>}

        {editing ? (
          <>
            <Textarea
              value={note}
              onChange={(event) => setNote(event.target.value)}
              rows={3}
              maxLength={2000}
              placeholder="Why does this role interest you? What do you need to check before applying?"
              className="text-xs"
            />
            <div className="flex justify-end gap-2">
              <Button variant="ghost" size="sm" onClick={() => setEditing(false)}>
                Cancel
              </Button>
              <Button size="sm" loading={busy} onClick={save}>
                Save note
              </Button>
            </div>
          </>
        ) : (
          <button
            type="button"
            onClick={() => setEditing(true)}
            className="flex w-full items-start gap-2 rounded-md px-1 py-1 text-left text-xs leading-relaxed text-muted transition-colors hover:text-text"
          >
            <FileText size={13} className="mt-0.5 shrink-0" />
            <span className={entry.note ? "text-text" : "italic"}>
              {entry.note || "Add a private note"}
            </span>
          </button>
        )}
      </div>
    </div>
  );
}
