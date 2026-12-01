"use client";

import {
  ArrowRight,
  Loader2,
  MessageSquarePlus,
  Plus,
  Send,
  Sparkles,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { useAuth } from "@/components/auth-provider";
import { FilterPanel } from "@/components/chat/filter-panel";
import { JobCard } from "@/components/job-card";
import {
  Badge,
  Button,
  InlineNotice,
  Spinner,
  cn,
} from "@/components/ui";
import { ApiError, apiFetch, streamChat } from "@/lib/api";
import { removeChip } from "@/lib/filters";
import type {
  Conversation,
  FilterChip,
  FilterState,
  Message,
  SearchItem,
  SearchResponse,
} from "@/lib/types";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
}

export default function ChatPage() {
  const { session } = useAuth();
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [filters, setFilters] = useState<FilterState | null>(null);
  const [followup, setFollowup] = useState<{ question: string; options?: unknown[] } | null>(null);
  const [results, setResults] = useState<SearchResponse | null>(null);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [searching, setSearching] = useState(false);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [hasResume, setHasResume] = useState(true);
  const [showPanel, setShowPanel] = useState(false);

  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const scrollToBottom = useCallback(() => {
    requestAnimationFrame(() => {
      const node = scrollRef.current;
      if (node) node.scrollTop = node.scrollHeight;
    });
  }, []);

  useEffect(() => {
    scrollToBottom();
  }, [messages, results, scrollToBottom]);

  // Bootstrap: pick the most recent conversation, or start one.
  useEffect(() => {
    let cancelled = false;
    async function bootstrap() {
      try {
        const [list, resumes] = await Promise.all([
          apiFetch<Conversation[]>("/conversations"),
          apiFetch<unknown[]>("/resumes").catch(() => []),
        ]);
        if (cancelled) return;
        setHasResume(Array.isArray(resumes) && resumes.length > 0);
        if (list.length > 0) {
          setConversations(list);
          setActiveId(list[0].id);
        } else {
          const created = await apiFetch<Conversation>("/conversations", { body: {} });
          if (cancelled) return;
          setConversations([created]);
          setActiveId(created.id);
        }
      } catch (cause) {
        if (!cancelled) {
          setError(cause instanceof ApiError ? cause.message : "Could not load your conversations.");
          setLoadingHistory(false);
        }
      }
    }
    void bootstrap();
    return () => {
      cancelled = true;
    };
  }, []);

  // Load history + filters whenever the active conversation changes.
  useEffect(() => {
    if (!activeId) return;
    let cancelled = false;
    setLoadingHistory(true);
    setError(null);
    setMessages([]);
    setResults(null);
    setFollowup(null);

    async function load() {
      try {
        const [history, state] = await Promise.all([
          apiFetch<Message[]>(`/conversations/${activeId}/messages`),
          apiFetch<FilterState>(`/conversations/${activeId}/filters`),
        ]);
        if (cancelled) return;
        setMessages(
          history
            .filter((message) => message.role === "user" || message.role === "assistant")
            .map((message) => ({
              id: message.id,
              role: message.role as "user" | "assistant",
              content: message.content,
            })),
        );
        setFilters(state);
      } catch (cause) {
        if (!cancelled) {
          setError(cause instanceof ApiError ? cause.message : "Could not load this conversation.");
        }
      } finally {
        if (!cancelled) setLoadingHistory(false);
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, [activeId]);

  async function newConversation() {
    if (streaming) return;
    try {
      const created = await apiFetch<Conversation>("/conversations", { body: {} });
      setConversations((current) => [created, ...current]);
      setActiveId(created.id);
      setShowPanel(false);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not start a conversation.");
    }
  }

  async function send(text: string) {
    const content = text.trim();
    if (!content || !activeId || streaming) return;

    const userId = `local-user-${Date.now()}`;
    const assistantId = `local-assistant-${Date.now()}`;
    setMessages((current) => [
      ...current,
      { id: userId, role: "user", content },
      { id: assistantId, role: "assistant", content: "" },
    ]);
    setInput("");
    setStreaming(true);
    setSearching(false);
    setError(null);
    setFollowup(null);
    scrollToBottom();

    try {
      await streamChat(activeId, content, (event) => {
        switch (event.event) {
          case "delta":
            setMessages((current) =>
              current.map((message) =>
                message.id === assistantId
                  ? { ...message, content: message.content + event.data.text }
                  : message,
              ),
            );
            break;
          case "filters":
            setFilters({
              version: event.data.version,
              filters: event.data.filters,
              provenance: event.data.provenance ?? {},
              chips: event.data.chips ?? [],
              summary: event.data.summary ?? "",
              updated_at: null,
            });
            setFollowup(null);
            break;
          case "followup":
            setFollowup(event.data);
            break;
          case "search":
            setSearching(true);
            break;
          case "results":
            setResults(event.data);
            setSearching(false);
            break;
          case "error":
            setError(event.data.message || "The assistant hit a problem.");
            setSearching(false);
            break;
          case "done":
            setSearching(false);
            break;
          default:
            break;
        }
      });
    } catch (cause) {
      setError(
        cause instanceof ApiError
          ? cause.message
          : "The assistant connection dropped. Your message is saved; try again.",
      );
    } finally {
      setStreaming(false);
      setSearching(false);
      // Refresh the canonical conversation list ordering/title.
      apiFetch<Conversation[]>("/conversations")
        .then(setConversations)
        .catch(() => undefined);
    }
  }

  async function patchFilters(filtersPatch: Record<string, unknown>, replaceKeys: string[]) {
    if (!activeId) return;
    try {
      const state = await apiFetch<FilterState>(`/conversations/${activeId}/filters`, {
        method: "PATCH",
        body: { filters: filtersPatch, replace_keys: replaceKeys },
      });
      setFilters(state);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not update that filter.");
    }
  }

  function onRemoveChip(chip: FilterChip) {
    if (!filters) return;
    const { filters: patch, replaceKeys } = removeChip(filters.filters, chip);
    if (replaceKeys.length === 0) return;
    void patchFilters(patch as Record<string, unknown>, replaceKeys);
  }

  async function resetFilters() {
    if (!activeId) return;
    try {
      const state = await apiFetch<FilterState>(
        `/conversations/${activeId}/reset-filters`,
        { method: "POST" },
      );
      setFilters(state);
      setFollowup(null);
      setResults(null);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Could not reset filters.");
    }
  }

  async function runSearch() {
    if (!filters || searching) return;
    setSearching(true);
    setError(null);
    try {
      const response = await apiFetch<SearchResponse>("/jobs/search", {
        body: {
          filters: filters.filters,
          conversation_id: activeId,
          limit: 20,
        },
      });
      setResults(response);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Search failed.");
    } finally {
      setSearching(false);
    }
  }

  const verified = results?.items.filter((item) => item.job.status === "open") ?? [];
  const unverified = results?.items.filter((item) => item.job.status !== "open") ?? [];

  return (
    <div className="flex h-[calc(100dvh-3.7rem)] md:h-dvh">
      <section className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between gap-3 border-b border-border px-4 py-3">
          <div className="min-w-0">
            <h1 className="truncate text-sm font-semibold">Assistant</h1>
            <p className="truncate text-xs text-muted">
              {conversations.find((conversation) => conversation.id === activeId)?.title ||
                "New conversation"}
            </p>
          </div>
          <div className="flex items-center gap-2">
            {conversations.length > 1 && (
              <select
                value={activeId ?? ""}
                onChange={(event) => setActiveId(event.target.value)}
                disabled={streaming}
                aria-label="Switch conversation"
                className="hidden h-8 max-w-[12rem] rounded-lg border border-border bg-surface px-2 text-xs sm:block"
              >
                {conversations.map((conversation) => (
                  <option key={conversation.id} value={conversation.id}>
                    {conversation.title}
                  </option>
                ))}
              </select>
            )}
            <Button variant="secondary" size="sm" onClick={newConversation} disabled={streaming}>
              <Plus size={14} /> New
            </Button>
            <button
              type="button"
              onClick={() => setShowPanel((value) => !value)}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-border px-2.5 text-xs text-muted lg:hidden"
            >
              <Sparkles size={13} /> Filters
              {filters && filters.chips.length > 0 && (
                <Badge tone="accent">{filters.chips.length}</Badge>
              )}
            </button>
          </div>
        </header>

        {!hasResume && (
          <div className="border-b border-border px-4 py-2">
            <InlineNotice tone="warning">
              No resume on file yet, so matches are not personalised.{" "}
              <Link href="/onboarding" className="font-medium underline">
                Upload one
              </Link>{" "}
              to rank against your real experience.
            </InlineNotice>
          </div>
        )}

        {error && (
          <div className="border-b border-border px-4 py-2">
            <InlineNotice tone="danger">{error}</InlineNotice>
          </div>
        )}

        <div ref={scrollRef} className="thin-scroll flex-1 overflow-y-auto px-4 py-6">
          <div className="mx-auto flex max-w-2xl flex-col gap-4">
            {loadingHistory ? (
              <div className="flex items-center gap-2 py-8 text-sm text-muted">
                <Spinner /> Loading conversation…
              </div>
            ) : messages.length === 0 ? (
              <EmptyChat onPrompt={send} email={session?.user.email} />
            ) : (
              messages.map((message) => (
                <MessageBubble
                  key={message.id}
                  message={message}
                  streaming={streaming && message.id.startsWith("local-assistant")}
                />
              ))
            )}

            {searching && !streaming && (
              <div className="flex items-center gap-2 text-xs text-muted">
                <Loader2 size={13} className="animate-spin" /> Running a search with your
                current filters…
              </div>
            )}

            {results && (
              <ResultsBlock
                results={results}
                verified={verified}
                unverified={unverified}
                runId={results.run_id}
              />
            )}
          </div>
        </div>

        <div className="border-t border-border px-4 py-3">
          <form
            onSubmit={(event) => {
              event.preventDefault();
              void send(input);
            }}
            className="mx-auto flex max-w-2xl items-end gap-2"
          >
            <textarea
              ref={inputRef}
              value={input}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void send(input);
                }
              }}
              rows={1}
              placeholder="Describe the job you want…"
              className="max-h-32 min-h-10 flex-1 resize-none rounded-xl border border-border bg-surface px-3 py-2.5 text-sm placeholder:text-muted/70 focus:border-accent focus:outline-none focus:ring-2 focus:ring-[var(--ring)]"
            />
            <Button
              type="submit"
              className="h-10 w-10 shrink-0 p-0"
              disabled={!input.trim() || streaming}
              aria-label="Send message"
            >
              {streaming ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} />}
            </Button>
          </form>
          <p className="mx-auto mt-1.5 max-w-2xl text-[10px] text-muted">
            Enter to send · Shift+Enter for a new line. Nothing is submitted anywhere.
          </p>
        </div>
      </section>

      <aside
        className={cn(
          "w-80 shrink-0 border-l border-border bg-surface",
          showPanel ? "fixed inset-y-0 right-0 z-40 flex lg:static lg:z-auto" : "hidden lg:flex",
        )}
      >
        <FilterPanel
          state={filters}
          followup={followup}
          searching={searching}
          busy={streaming}
          onRemoveChip={onRemoveChip}
          onReset={resetFilters}
          onSearch={runSearch}
          onFollowup={(value) => {
            setShowPanel(false);
            void send(value);
          }}
        />
      </aside>
    </div>
  );
}

function MessageBubble({ message, streaming }: { message: ChatMessage; streaming: boolean }) {
  if (message.role === "user") {
    return (
      <div className="animate-rise flex justify-end">
        <div className="max-w-[85%] rounded-2xl rounded-br-sm bg-accent px-3.5 py-2.5 text-sm leading-relaxed text-accent-fg">
          {message.content}
        </div>
      </div>
    );
  }

  const empty = message.content.length === 0;

  return (
    <div className="animate-rise flex gap-2.5">
      <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-accent-soft text-accent">
        <Sparkles size={14} />
      </span>
      <div className="min-w-0 rounded-2xl rounded-bl-sm bg-surface-2 px-3.5 py-2.5 text-sm leading-relaxed text-text">
        {empty && streaming ? (
          <span className="inline-flex gap-1 py-1" aria-label="Assistant is typing">
            <Dot /> <Dot delay="150ms" /> <Dot delay="300ms" />
          </span>
        ) : (
          <p className="whitespace-pre-wrap">{message.content}</p>
        )}
        {streaming && !empty && <span className="ml-0.5 inline-block animate-blink">▍</span>}
      </div>
    </div>
  );
}

function Dot({ delay = "0ms" }: { delay?: string }) {
  return (
    <span
      className="h-1.5 w-1.5 animate-blink rounded-full bg-muted"
      style={{ animationDelay: delay }}
    />
  );
}

function ResultsBlock({
  results,
  verified,
  unverified,
  runId,
}: {
  results: SearchResponse;
  verified: SearchItem[];
  unverified: SearchItem[];
  runId: string;
}) {
  if (results.items.length === 0) {
    return (
      <div className="surface-card border-dashed p-4 text-sm text-muted">
        <p className="font-medium text-text">No matches for those filters.</p>
        <p className="mt-1 text-xs leading-relaxed">
          {results.shortfall_reason ||
            "Coverage is a curated set of employer boards, so a narrow search can legitimately come back empty."}
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-muted">
          {results.returned} result{results.returned === 1 ? "" : "s"} ·{" "}
          {results.verified} confirmed open
          {results.unverified_available > 0 && ` · ${results.unverified_available} unverified`}
          {results.duration_ms > 0 && ` · ${(results.duration_ms / 1000).toFixed(1)}s`}
        </p>
        <Link
          href={`/discover?run_id=${runId}`}
          className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
        >
          Open in Discover <ArrowRight size={12} />
        </Link>
      </div>

      {results.relaxed.length > 0 && (
        <InlineNotice tone="warning">
          Widened {results.relaxed.map(relaxationLabel).join(" and ")} to avoid an empty
          page. Other filters are unchanged.
        </InlineNotice>
      )}

      <div className="grid gap-2.5">
        {verified.slice(0, 4).map((item) => (
          <JobCard key={item.job.id} job={item.job} match={item.match} runId={runId} />
        ))}
      </div>

      {unverified.length > 0 && (
        <div className="space-y-2.5">
          <div className="flex items-center gap-2 pt-1">
            <span className="text-[11px] font-medium uppercase tracking-wide text-[var(--potential)]">
              Unverified
            </span>
            <span className="text-[11px] text-muted">
              we could not confirm these are still open
            </span>
          </div>
          <div className="grid gap-2.5">
            {unverified.slice(0, 3).map((item) => (
              <JobCard key={item.job.id} job={item.job} match={item.match} runId={runId} />
            ))}
          </div>
        </div>
      )}

      {results.shortfall_reason && (
        <p className="text-[11px] leading-relaxed text-muted">{results.shortfall_reason}</p>
      )}
    </div>
  );
}

function relaxationLabel(value: string): string {
  switch (value) {
    case "city":
      return "the city to its country";
    case "role_keywords":
      return "the keyword filters";
    default:
      return value.replace(/_/g, " ");
  }
}

function EmptyChat({
  onPrompt,
  email,
}: {
  onPrompt: (prompt: string) => void;
  email?: string | null;
}) {
  const prompts = [
    "Backend internships in Bengaluru, remote okay",
    "Full-time data roles in India for 2027 graduates",
    "Remote frontend roles with React and TypeScript",
  ];

  return (
    <div className="py-10">
      <div className="mx-auto max-w-md text-center">
        <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-accent-soft text-accent">
          <MessageSquarePlus size={22} />
        </span>
        <h2 className="mt-4 font-serif text-2xl tracking-tight">
          What are you looking for{email ? `, ${email.split("@")[0]}` : ""}?
        </h2>
        <p className="mt-2 text-sm leading-relaxed text-muted">
          Describe the role in your own words. I&apos;ll turn it into explicit filters you
          can see and edit before anything is searched.
        </p>
      </div>
      <div className="mx-auto mt-6 flex max-w-md flex-col gap-2">
        {prompts.map((prompt) => (
          <button
            key={prompt}
            type="button"
            onClick={() => onPrompt(prompt)}
            className="surface-card flex items-center justify-between gap-2 px-3.5 py-2.5 text-left text-sm text-muted transition-colors hover:border-accent/40 hover:text-text"
          >
            {prompt}
            <ArrowRight size={14} className="shrink-0" />
          </button>
        ))}
      </div>
    </div>
  );
}
