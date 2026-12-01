import type { Eligibility, Job, Salary } from "./types";

export function relativeTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "";
  const seconds = Math.round((Date.now() - then) / 1000);

  if (seconds < 45) return "just now";
  if (seconds < 90) return "1m ago";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  if (days < 30) return `${days}d ago`;
  const months = Math.round(days / 30);
  if (months < 12) return `${months}mo ago`;
  return `${Math.round(months / 12)}y ago`;
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function titleCase(value: string | null | undefined): string {
  if (!value) return "";
  return value
    .replace(/_/g, " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

export function employmentLabel(value: string): string {
  switch (value) {
    case "internship":
      return "Internship";
    case "full_time":
      return "Full-time";
    case "part_time":
      return "Part-time";
    case "contract":
      return "Contract";
    default:
      return "Type not stated";
  }
}

export function workplaceLabel(value: string): string {
  switch (value) {
    case "remote":
      return "Remote";
    case "hybrid":
      return "Hybrid";
    case "onsite":
      return "On-site";
    default:
      return "";
  }
}

export function salaryText(salary: Salary | null): string | null {
  if (!salary || (salary.min == null && salary.max == null)) return null;
  const currency = salary.currency ?? "";
  const period = salary.period ? ` / ${salary.period}` : "";
  const number = (value: number) =>
    value >= 1000 ? `${Math.round(value / 1000)}k` : `${value}`;
  if (salary.min != null && salary.max != null && salary.min !== salary.max) {
    return `${currency} ${number(salary.min)}–${number(salary.max)}${period}`.trim();
  }
  return `${currency} ${number((salary.min ?? salary.max) as number)}${period}`.trim();
}

export function eligibilityLabel(eligibility: Eligibility | string): string {
  switch (eligibility) {
    case "eligible":
      return "Eligible";
    case "potential":
      return "Potential";
    case "not_eligible":
      return "Not eligible";
    default:
      return "Insufficient data";
  }
}

export function eligibilityColor(eligibility: Eligibility | string): string {
  switch (eligibility) {
    case "eligible":
      return "var(--eligible)";
    case "potential":
      return "var(--potential)";
    case "not_eligible":
      return "var(--ineligible)";
    default:
      return "var(--unknown)";
  }
}

export function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
}

/** Strip HTML to plain text for previews; never used for rendering. */
export function plainText(html: string | null | undefined): string {
  if (!html) return "";
  return html
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/\s+/g, " ")
    .trim();
}

export function isSafeHttpUrl(url: string | null | undefined): url is string {
  if (!url) return false;
  try {
    const parsed = new URL(url);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

export function jobSourceName(job: Job): string {
  return job.source.display_name || job.source.name || titleCase(job.source.key);
}
