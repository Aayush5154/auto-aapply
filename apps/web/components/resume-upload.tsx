"use client";

import { CheckCircle2, FileText, UploadCloud } from "lucide-react";
import { useRef, useState } from "react";

import { apiFetch, ApiError } from "@/lib/api";
import type { ParsePreview } from "@/lib/types";

import { Button, InlineNotice, cn } from "./ui";

const ACCEPTED = [".pdf", ".docx"];
const MAX_BYTES = 10 * 1024 * 1024;

export function ResumeUpload({
  onUploaded,
  compact = false,
}: {
  onUploaded?: (preview: ParsePreview) => void;
  compact?: boolean;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<ParsePreview | null>(null);

  function validate(file: File): string | null {
    const lower = file.name.toLowerCase();
    if (!ACCEPTED.some((extension) => lower.endsWith(extension))) {
      return "Upload a PDF or DOCX file. Other formats cannot be read reliably.";
    }
    if (file.size > MAX_BYTES) {
      return "That file is over 10 MB. Export a smaller version and try again.";
    }
    return null;
  }

  async function upload(file: File) {
    const problem = validate(file);
    if (problem) {
      setError(problem);
      return;
    }
    setError(null);
    setUploading(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const result = await apiFetch<ParsePreview>("/resumes", { formData: form });
      setPreview(result);
      onUploaded?.(result);
    } catch (cause) {
      setError(
        cause instanceof ApiError
          ? cause.message
          : "We could not read that file. Try re-exporting it as a PDF.",
      );
    } finally {
      setUploading(false);
    }
  }

  return (
    <div className="space-y-3">
      {!compact && (
        <div
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault();
            setDragging(false);
            const file = event.dataTransfer.files?.[0];
            if (file) void upload(file);
          }}
          className={cn(
            "flex flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors",
            dragging ? "border-accent bg-accent-soft" : "border-border bg-surface",
          )}
        >
          <span className="flex h-11 w-11 items-center justify-center rounded-full bg-surface-2 text-muted">
            <UploadCloud size={20} />
          </span>
          <div>
            <p className="text-sm font-medium">Drop your resume here</p>
            <p className="mt-1 text-xs text-muted">PDF or DOCX, up to 10 MB.</p>
          </div>
          <Button
            variant="secondary"
            size="sm"
            type="button"
            loading={uploading}
            onClick={() => inputRef.current?.click()}
          >
            Choose a file
          </Button>
          <input
            ref={inputRef}
            type="file"
            accept=".pdf,.docx"
            className="hidden"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) void upload(file);
              event.target.value = "";
            }}
          />
        </div>
      )}

      {compact && (
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="secondary"
            size="sm"
            type="button"
            loading={uploading}
            onClick={() => inputRef.current?.click()}
          >
            <UploadCloud size={15} /> Upload resume
          </Button>
          <input
            ref={inputRef}
            type="file"
            accept=".pdf,.docx"
            className="hidden"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) void upload(file);
              event.target.value = "";
            }}
          />
          {preview && (
            <span className="inline-flex items-center gap-1.5 text-xs text-[var(--eligible)]">
              <CheckCircle2 size={14} /> {preview.resume.display_name}
            </span>
          )}
        </div>
      )}

      {uploading && (
        <InlineNotice>
          Reading your document — validating, extracting text, and structuring the profile.
        </InlineNotice>
      )}

      {error && <InlineNotice tone="danger">{error}</InlineNotice>}

      {preview && (
        <div className="surface-card space-y-2 p-4">
          <div className="flex items-center gap-2">
            <FileText size={16} className="text-muted" />
            <p className="text-sm font-medium">{preview.resume.original_filename}</p>
          </div>
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
            <span>{preview.items_extracted} profile entries</span>
            <span>{preview.skills_extracted} skills</span>
            <span>Fidelity: {preview.fidelity_class}</span>
            {preview.duplicate && <span>Already uploaded — reused your existing copy.</span>}
          </div>
          {preview.warnings.length > 0 && (
            <ul className="space-y-1 text-xs text-[var(--potential)]">
              {preview.warnings.map((warning) => (
                <li key={warning}>· {warning}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
