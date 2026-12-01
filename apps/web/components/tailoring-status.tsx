export type TailoringTone = "neutral" | "accent" | "success" | "warning" | "danger";

export const TAILORING_STATUS: Record<
  string,
  { label: string; tone: TailoringTone; description: string }
> = {
  draft: {
    label: "Draft",
    tone: "neutral",
    description: "A plan exists but has not been reviewed.",
  },
  pending_approval: {
    label: "Needs approval",
    tone: "warning",
    description: "Review the proposed changes, then explicitly approve generation.",
  },
  generating: {
    label: "Generating",
    tone: "accent",
    description: "Applying the approved changes to a copy of your file.",
  },
  ready: {
    label: "Ready",
    tone: "success",
    description: "The tailored file and previews are available.",
  },
  failed: {
    label: "Failed",
    tone: "danger",
    description: "Generation failed. Your original file was not modified.",
  },
  rejected: {
    label: "Discarded",
    tone: "neutral",
    description: "This plan was discarded.",
  },
};

export const STRATEGY_LABEL: Record<string, string> = {
  docx_surgical: "In-place DOCX edit",
  pdf_patch: "In-place PDF edit",
  pdf_rebuild: "PDF rebuilt from layout",
  html_rebuild: "Rebuilt document",
};

export const EDIT_TYPE_LABEL: Record<string, string> = {
  rephrase: "Rephrase",
  reorder: "Reorder",
  emphasise: "Emphasise",
  keyword_align: "Keyword alignment",
  ats_cleanup: "Cleanup",
  summary_rewrite: "Summary rewrite",
};

export function tailoringStatus(status: string) {
  return TAILORING_STATUS[status] ?? TAILORING_STATUS.draft;
}
