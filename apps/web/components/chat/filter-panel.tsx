"use client";

import { RotateCcw, Search, Sparkles } from "lucide-react";

import { Badge, Button, Chip, InlineNotice, Skeleton } from "@/components/ui";
import type { FilterChip, FilterState } from "@/lib/types";

const GROUP_ORDER = ["Role", "Location", "Type", "Eligibility", "Skills", "Freshness"];

export function FilterPanel({
  state,
  followup,
  searching,
  onRemoveChip,
  onReset,
  onSearch,
  onFollowup,
  busy,
}: {
  state: FilterState | null;
  followup: { question: string; options?: unknown[] } | null;
  searching: boolean;
  onRemoveChip: (chip: FilterChip) => void;
  onReset: () => void;
  onSearch: () => void;
  onFollowup: (value: string) => void;
  busy: boolean;
}) {
  if (!state) {
    return (
      <div className="space-y-2 p-4">
        <Skeleton className="h-5 w-32" />
        <Skeleton className="h-4 w-full" />
        <Skeleton className="h-4 w-2/3" />
      </div>
    );
  }

  const groups = new Map<string, FilterChip[]>();
  for (const chip of state.chips) {
    const list = groups.get(chip.group) ?? [];
    list.push(chip);
    groups.set(chip.group, list);
  }
  const ordered = [...groups.entries()].sort(
    ([a], [b]) => indexOfGroup(a) - indexOfGroup(b),
  );
  const isEmpty = state.chips.length === 0;

  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-border px-4 py-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold">Understanding</h2>
          <span className="text-[11px] text-muted">v{state.version}</span>
        </div>
        <p className="mt-1 text-xs leading-relaxed text-muted">
          {isEmpty ? "Nothing yet — describe the role you want." : state.summary}
        </p>
      </div>

      <div className="thin-scroll flex-1 space-y-4 overflow-y-auto px-4 py-4">
        {isEmpty ? (
          <div className="rounded-lg border border-dashed border-border px-3 py-6 text-center text-xs leading-relaxed text-muted">
            <Sparkles size={16} className="mx-auto mb-2 text-accent" />
            Try: “backend internships in Bengaluru, remote okay, 2027 graduate”.
          </div>
        ) : (
          ordered.map(([group, chips]) => (
            <div key={group}>
              <p className="mb-1.5 text-[10px] font-medium uppercase tracking-wider text-muted/80">
                {group}
              </p>
              <div className="flex flex-wrap gap-1.5">
                {chips.map((chip, index) => (
                  <Chip
                    key={`${chip.key}-${chip.label}-${index}`}
                    title={provenanceHint(state, chip)}
                    onRemove={busy ? undefined : () => onRemoveChip(chip)}
                  >
                    {chip.label}
                  </Chip>
                ))}
              </div>
            </div>
          ))
        )}

        {followup && (
          <div className="rounded-lg border border-border bg-surface-2/60 p-3">
            <p className="text-xs leading-relaxed text-text">{followup.question}</p>
            {Array.isArray(followup.options) && followup.options.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1.5">
                {followup.options.map((option) => (
                  <button
                    key={String(option)}
                    type="button"
                    disabled={busy}
                    onClick={() => onFollowup(String(option))}
                    className="rounded-full border border-border bg-surface px-2.5 py-1 text-[11px] text-text transition-colors hover:border-accent hover:text-accent disabled:opacity-50"
                  >
                    {String(option)}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        <div className="rounded-lg border border-dashed border-border px-3 py-2.5">
          <p className="text-[10px] leading-relaxed text-muted">
            Coverage is a curated set of employer job boards, not a global index. A narrow
            search can legitimately return nothing.
          </p>
        </div>
      </div>

      <div className="space-y-2 border-t border-border px-4 py-3">
        <Button className="w-full" onClick={onSearch} loading={searching} disabled={isEmpty || busy}>
          <Search size={15} /> Search these filters
        </Button>
        <button
          type="button"
          onClick={onReset}
          disabled={isEmpty || busy}
          className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg px-2 py-1.5 text-xs text-muted transition-colors hover:text-text disabled:opacity-40"
        >
          <RotateCcw size={12} /> Reset filters
        </button>
        {state.chips.length > 0 && (
          <div className="flex justify-center">
            <Badge tone="neutral">{state.chips.length} active</Badge>
          </div>
        )}
      </div>
    </div>
  );
}

function indexOfGroup(group: string): number {
  const index = GROUP_ORDER.indexOf(group);
  return index === -1 ? GROUP_ORDER.length : index;
}

function provenanceHint(state: FilterState, chip: FilterChip): string {
  const entry = state.provenance?.[chip.key];
  if (!entry) return `From your conversation`;
  const confidence = entry.confidence;
  if (typeof confidence === "number") {
    return `From your message · confidence ${Math.round(confidence * 100)}%`;
  }
  return "From your conversation";
}

export function FilterPanelNotice({ children }: { children: React.ReactNode }) {
  return <InlineNotice>{children}</InlineNotice>;
}
