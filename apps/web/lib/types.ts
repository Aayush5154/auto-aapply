export type JobStatus = "open" | "unverified" | "closed" | "stale";
export type Eligibility = "eligible" | "potential" | "not_eligible" | "insufficient_data";

export interface User {
  id: string;
  email: string;
  full_name: string | null;
  created_at: string | null;
}

export interface Session {
  user: User;
  csrf_token: string;
  access_expires_at: string;
  onboarding_complete: boolean;
}

export interface Company {
  id: string;
  name: string;
  domain: string | null;
  logo_url: string | null;
}

export interface SourceBrief {
  key: string;
  name?: string;
  display_name?: string;
  url?: string | null;
  attribution?: string | null;
}

export interface Match {
  score: number;
  subscores: Record<string, number>;
  eligibility: Eligibility;
  score_cap_applied: number;
  cap_reason: string | null;
  matching_skills: string[];
  missing_skills: string[];
  relevant_experience: string[];
  concerns: string[];
  explanation: string;
  rank: number;
}

export interface Job {
  id: string;
  title: string;
  company: Company;
  source: SourceBrief;
  location: string | null;
  workplace_type: string;
  employment_type: string;
  status: JobStatus;
  posted_at: string | null;
  first_seen_at: string | null;
  last_verified_at: string | null;
  verification_method: string | null;
  salary: Salary | null;
  apply_url: string;
  source_url: string | null;
  description_excerpt: string;
  description_html?: string | null;
  description_text?: string | null;
  requirements?: Requirements | null;
  match?: Match | null;
  saved: boolean;
}

export interface Salary {
  min: number | null;
  max: number | null;
  currency: string | null;
  period: string | null;
}

export interface Requirements {
  skills_required: string[];
  skills_preferred: string[];
  min_years: number | null;
  degree_level: string;
  graduation_years: number[];
  seniority: string | null;
}

export interface SearchItem {
  job: Job;
  match: Match;
}

export interface SearchResponse {
  run_id: string;
  requested: number;
  returned: number;
  verified: number;
  unverified_available: number;
  shortfall_reason: string | null;
  relaxed: string[];
  duration_ms: number;
  source_status: { key: string; status: string; jobs?: number }[];
  items: SearchItem[];
}

export interface Filters {
  roles?: string[];
  role_families?: string[];
  locations?: { city?: string; state?: string; country?: string }[];
  work_modes?: string[];
  job_types?: string[];
  experience_min_months?: number | null;
  experience_max_months?: number | null;
  graduation_years?: number[];
  requires_stipend?: boolean;
  stipend_min?: { amount: number; currency: string; period: string } | null;
  skills_required?: string[];
  skills_preferred?: string[];
  posted_within_days?: number | null;
  salary_min?: number | null;
  salary_currency?: string | null;
  include_keywords?: string[];
  exclude_keywords?: string[];
  exclude_companies?: string[];
}

export interface FilterChip {
  group: string;
  key: string;
  label: string;
  value?: string;
}

export interface FilterState {
  version: number;
  filters: Filters;
  provenance: Record<string, { source_message_id?: string; confidence?: number }>;
  chips: FilterChip[];
  summary: string;
  updated_at: string | null;
}

export interface Conversation {
  id: string;
  title: string;
  last_message_at: string | null;
  archived_at: string | null;
  created_at: string | null;
}

export interface Message {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  tool_calls: unknown[];
  citations: unknown[];
  token_usage: Record<string, unknown>;
  created_at: string;
}

export interface Resume {
  id: string;
  display_name: string;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  source_format: string;
  page_count: number;
  parse_status: string;
  parse_error: string | null;
  fidelity_class: string;
  is_primary: boolean;
  created_at: string | null;
}

export interface ResumeDetail extends Resume {
  fidelity_report: Record<string, unknown>;
  style_tokens: Record<string, unknown>;
  page_geometry: Record<string, unknown>;
  block_count: number;
  preview_urls: string[];
  warnings: string[];
}

export interface ParsePreview {
  resume: Resume;
  duplicate: boolean;
  items_extracted: number;
  skills_extracted: number;
  warnings: string[];
  fidelity_class: string;
}

export interface ProfileItem {
  id: string;
  resume_id: string;
  kind: string;
  title: string | null;
  organization: string | null;
  location: string | null;
  start_date: string | null;
  end_date: string | null;
  is_current: boolean;
  bullets: unknown[];
  technologies: string[];
  url: string | null;
  description: string | null;
  sort_order: number;
  confidence: number;
  is_user_edited: boolean;
}

export interface Skill {
  id: string | null;
  raw_name: string;
  canonical_name: string;
  category: string;
  source: string;
}

export interface CandidateProfile {
  user_id: string;
  headline: string | null;
  summary: string | null;
  current_location: string | null;
  preferred_locations: string[];
  work_modes: string[];
  job_types: string[];
  graduation_year: number | null;
  degree_level: string;
  field_of_study: string | null;
  institution: string | null;
  total_experience_months: number;
  links: Record<string, string>;
  phone: string | null;
  expected_stipend_min: number | null;
}

export interface ProfileOverview {
  profile: CandidateProfile;
  resume: {
    id: string;
    display_name: string;
    fidelity_class: string;
    source_format: string;
  } | null;
  items: ProfileItem[];
  skills: Skill[];
  warnings: string[];
  completeness: number;
}

export interface SavedJob {
  id: string;
  created_at: string;
  note: string | null;
  job: Job;
}

export interface FacetValue {
  value: string;
  count: number;
}

export interface LocationCity {
  name: string;
  count: number;
}

export interface LocationState {
  name: string;
  count: number;
  cities: LocationCity[];
}

export interface LocationCountry {
  code: string;
  name: string;
  count: number;
  states: LocationState[];
  cities: LocationCity[];
}

export interface LocationOptions {
  countries: LocationCountry[];
  remote_count: number;
  total: number;
}

export interface BrowseResponse {
  items: Job[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
  has_more: boolean;
  filters: Record<string, unknown>;
}

export interface Facets {
  role_family: FacetValue[];
  workplace_type: FacetValue[];
  employment_type: FacetValue[];
  location: FacetValue[];
  total: number;
}

export interface SourceOut {
  key: string;
  display_name: string;
  kind: string;
  base_url: string | null;
  attribution_text: string | null;
  enabled: boolean;
  last_sync_at: string | null;
  health: Record<string, unknown>;
  authoritative: boolean;
  companies: number;
  jobs: number;
}

export interface SourceCoverage {
  note: string;
  tracked_companies: number;
  indexed_jobs: number;
  verified_open: number;
  unverified: number;
  policy: string;
}

export interface Capabilities {
  product: string;
  phase: number;
  features: Record<string, boolean>;
  scope: Record<string, boolean>;
  job_states: string[];
  disclaimer: string;
}

export type TailoringStatus =
  | "draft"
  | "pending_approval"
  | "generating"
  | "ready"
  | "failed"
  | "rejected";

export type TailoringStrategy =
  | "docx_surgical"
  | "pdf_patch"
  | "pdf_rebuild"
  | "html_rebuild";

export type TailoringEditStatus = "proposed" | "accepted" | "rejected" | "blocked";

export interface TailoringEdit {
  id: string;
  block_id: string | null;
  kind: string | null;
  edit_type: string;
  before_text: string;
  after_text: string;
  rationale: string | null;
  job_keyword: string | null;
  source: string;
  status: TailoringEditStatus;
  blocked_reason: string | null;
  applied: boolean;
}

export interface TailoringPlan {
  source?: string;
  notes?: string[];
  gaps?: string[];
  limits?: string[];
}

export interface Tailoring {
  id: string;
  status: TailoringStatus;
  strategy: TailoringStrategy;
  created_at: string | null;
  updated_at: string | null;
  approved_at: string | null;
  generated_at: string | null;
  parent_id: string | null;
  resume: {
    id: string;
    display_name: string;
    source_format: string;
    fidelity_class: string;
    preview_urls: string[];
    document_url: string;
  };
  job: {
    id: string;
    title: string;
    company: string;
    apply_url: string | null;
    status: JobStatus | null;
  };
  edit_plan: TailoringPlan;
  accuracy_report: Record<string, unknown>;
  fidelity_report: {
    strategy?: TailoringStrategy;
    warnings?: string[];
    previews?: string[];
    patch?: Record<string, unknown>;
  };
  changes_summary: Record<string, number>;
  model_meta: Record<string, unknown>;
  dirty: boolean;
  preview_urls: string[];
  downloads: { docx: boolean; pdf: boolean };
  edits: TailoringEdit[];
}

export type StreamEvent =
  | { event: "delta"; data: { text: string } }
  | { event: "filters"; data: FilterState & { changed: string[]; summary: string } }
  | { event: "followup"; data: { question: string; options?: unknown[] } }
  | { event: "search"; data: { run_id: string | null; status: string } }
  | { event: "results"; data: SearchResponse }
  | { event: "done"; data: { message_id: string; run_id: string; usage: Record<string, unknown> } }
  | { event: "error"; data: { code: string; message: string } };
