"use client";

import { Bookmark, BookmarkCheck, ExternalLink, MapPin } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { apiFetch } from "@/lib/api";
import {
  eligibilityColor,
  eligibilityLabel,
  employmentLabel,
  initials,
  jobSourceName,
  relativeTime,
  salaryText,
  workplaceLabel,
} from "@/lib/format";
import type { Job, Match } from "@/lib/types";

import { ScoreArc } from "./score-arc";
import { Badge, cn } from "./ui";

export function JobCard({
  job,
  match,
  runId,
  className,
  showSave = true,
}: {
  job: Job;
  match?: Match | null;
  runId?: string;
  className?: string;
  showSave?: boolean;
}) {
  const [saved, setSaved] = useState(job.saved);
  const [pending, setPending] = useState(false);
  const href = `/jobs/${job.id}${runId ? `?run_id=${runId}` : ""}`;
  const workplace = workplaceLabel(job.workplace_type);
  const salary = salaryText(job.salary);

  async function toggleSave() {
    if (pending) return;
    setPending(true);
    const next = !saved;
    setSaved(next);
    try {
      await apiFetch(`/jobs/${job.id}/save`, { method: next ? "POST" : "DELETE" });
    } catch {
      setSaved(!next);
    } finally {
      setPending(false);
    }
  }

  return (
    <article
      className={cn(
        "surface-card group relative flex flex-col gap-3 p-4 transition-colors hover:border-accent/40",
        job.status !== "open" && "border-dashed",
        className,
      )}
    >
      <div className="flex items-start gap-3">
        <div
          className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-surface-2 text-xs font-semibold text-muted"
          aria-hidden
        >
          {initials(job.company.name)}
        </div>

        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <Link
                href={href}
                className="line-clamp-2 text-[15px] font-semibold leading-snug text-text hover:text-accent"
              >
                {job.title}
              </Link>
              <p className="mt-0.5 truncate text-sm text-muted">{job.company.name}</p>
            </div>
            {match && <ScoreArc score={match.score} size={48} />}
          </div>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-muted">
        {job.location && (
          <span className="inline-flex items-center gap-1">
            <MapPin size={13} strokeWidth={1.6} />
            <span className="max-w-[18rem] truncate">{job.location}</span>
          </span>
        )}
        {workplace && <span>{workplace}</span>}
        <span>{employmentLabel(job.employment_type)}</span>
        {salary && <span className="tabular-nums">{salary}</span>}
      </div>

      {match && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span
            className="inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium"
            style={{
              color: eligibilityColor(match.eligibility),
              borderColor: `${eligibilityColor(match.eligibility)}55`,
            }}
          >
            <span
              className="h-1.5 w-1.5 rounded-full"
              style={{ background: eligibilityColor(match.eligibility) }}
            />
            {eligibilityLabel(match.eligibility)}
          </span>
          {match.matching_skills.slice(0, 3).map((skill) => (
            <Badge key={skill} tone="accent">
              {skill}
            </Badge>
          ))}
          {match.missing_skills.length > 0 && (
            <span className="text-[11px] text-muted">
              {match.missing_skills.length} missing
            </span>
          )}
        </div>
      )}

      {job.description_excerpt && (
        <p className="line-clamp-2 text-[13px] leading-relaxed text-muted">
          {job.description_excerpt}
        </p>
      )}

      <div className="mt-auto flex items-center justify-between gap-2 border-t border-border pt-2.5 text-[11px] text-muted">
        <div className="flex items-center gap-2">
          <span>{jobSourceName(job)}</span>
          {job.status === "open" ? (
            <span className="inline-flex items-center gap-1 text-[var(--eligible)]">
              <span className="h-1.5 w-1.5 rounded-full bg-[var(--eligible)]" />
              verified {relativeTime(job.last_verified_at) || "recently"}
            </span>
          ) : (
            <span className="text-[var(--potential)]">unverified</span>
          )}
        </div>

        <div className="flex items-center gap-1">
          <a
            href={job.apply_url}
            target="_blank"
            rel="noreferrer noopener"
            className="inline-flex items-center gap-1 rounded-md px-1.5 py-1 hover:bg-surface-2 hover:text-text"
            title="Open the original posting"
          >
            <ExternalLink size={13} /> Apply
          </a>
          {showSave && (
            <button
              type="button"
              onClick={toggleSave}
              disabled={pending}
              aria-pressed={saved}
              aria-label={saved ? "Remove from saved" : "Save job"}
              className="rounded-md p-1.5 hover:bg-surface-2 hover:text-text disabled:opacity-50"
            >
              {saved ? (
                <BookmarkCheck size={15} className="text-accent" />
              ) : (
                <Bookmark size={15} />
              )}
            </button>
          )}
        </div>
      </div>
    </article>
  );
}
