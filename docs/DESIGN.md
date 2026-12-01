# UI / UX direction

## Design language

**"Calm editorial utility."** Career tools are noisy and anxiety-inducing; this
one should feel like a well-set document and a precise instrument. Dense
information, generous whitespace, no gradients-for-gradients-sake, no confetti.

| Token | Light | Dark |
| --- | --- | --- |
| Background | `#FAFAF8` (warm paper) | `#0B0C0E` |
| Surface / card | `#FFFFFF` | `#121316` |
| Border | `#E7E5E0` (1px, never heavier) | `#22242A` |
| Text primary | `#14161A` | `#F2F3F5` |
| Text secondary | `#6B6F76` | `#9AA0A8` |
| Accent | `#3D5AFE` → used sparingly (primary actions, score arcs) | `#7C8CFF` |
| Eligibility | eligible `#0F9D58` · potential `#C77700` · not eligible `#C0392B` · insufficient `#6B6F76` | adjusted for contrast |
| Verified | `#0F9D58` dot + "verified 12m ago" | |

* **Type:** Inter (or Geist) for UI; a serif display face (Instrument Serif) for
  landing headlines only. Resume previews always render in the resume's own fonts.
* **Geometry:** 4px base grid, `rounded-xl` (12px) cards, 1px borders, shadows
  only on overlays. Max content width 1200px, 24–32px gutters.
* **Density:** job cards ~148px tall; 3-up on desktop, 1-up on mobile.
* **Motion:** 150–200 ms ease-out on mount and state change; nothing bounces.
  Respect `prefers-reduced-motion`.
* **Iconography:** Lucide, 16/18px, 1.5px stroke.

## Screens

**Landing** — headline ("Find the roles you actually qualify for"), a real
product screenshot above the fold, one honest claim per section
("verified open", "your resume, not our template"), no fake logos or counters.

**Auth** — split layout: form left, a quiet product vignette right. Social login
deferred; email + password with inline validation and clear error copy.

**Onboarding** — three steps: upload → review extracted profile → set preferences.
A persistent "we found" summary with per-field confidence and "edit" affordances;
anything uncertain is visually flagged rather than silently accepted.

**Assistant (chat)** — the signature screen. Centre column of messages with
streaming text; a **right-hand "Understanding" panel** that materialises filters
as editable chips in real time, grouped (Role · Location · Type · Eligibility ·
Skills) with provenance tooltips ("from: *only 2027 graduates*"). Follow-up
questions appear as inline chips, not modals. A "Search these filters" button
appears when confidence is sufficient — conversation and control coexist.

**Discover** — sticky filter bar (keyword, role family, workplace, employment,
country → state → city cascade with live counts, minimum salary + currency,
source, freshness; removable chips), and server-paginated results (24 per page,
"Page X of Y"). Counts come from the indexed corpus, never from a fabricated
global index. Card anatomy: company mark · title · location/type ·
**score arc** with eligibility pill · 3 matching skills + "+4" · first line of
description · `source · verified 12m ago` · save/compare. Unverified results are
separated by a labelled sub-header, never mixed in silently.

**Job detail** — two panes: full sanitised JD (readable typography, original link
prominent) and a right rail "Why this matches": score breakdown bars, eligibility
explanation, matching/missing skills, relevant experience from *your* resume,
concerns. A single primary CTA: **Tailor my resume**.

**Saved / Compare** — compact table view, column-wise comparison of score,
eligibility, location, salary, requirements.

**Tailoring workspace** — three panes:
1. Job requirements (what we're optimising for),
2. document preview with inline change marks (accept/reject per edit),
3. "Why" + "Not changed for accuracy" panel.
Top bar: fidelity note, page-count delta, regenerate, download.
Approval is a distinct modal before generation, listing exactly what will and
won't change.

**Profile/settings** — resumes, preferences, privacy (delete data, export),
appearance, API/provider status for self-hosters.

## Component inventory (shadcn-based)

`Button`, `Input`, `Textarea`, `Select`, `Combobox` (location), `Chip`,
`Badge` (eligibility/status), `ScoreArc`, `ScoreBreakdown`, `JobCard`,
`SkillTag` (matched/missing variants), `VerificationStamp`, `FilterBar`,
`FacetGroup`, `ChatMessage`, `StreamingCursor`, `FilterPanel`, `FollowupChips`,
`DiffBlock`, `EditToggle`, `ConfidenceBadge`, `FidelityBanner`, `EmptyState`,
`ErrorState`, `Skeleton`, `Toast`, `ThemeToggle`, `AppShell`, `SideRail`.

## States (designed, not an afterthought)

| State | Treatment |
| --- | --- |
| Loading | Skeletons matching final layout; chat shows typing dots, never a blocking spinner |
| Parsing resume | Step list with live status (extracting → structuring → done) |
| Searching | "Checking 412 company boards… 68 candidates → verifying top 40" progress |
| Partial sources | Amber inline banner naming the failed source; results still usable |
| Fewer than 20 results | Honest count + explanation + "show unverified" action |
| LLM unavailable | Explanations degrade to templates; a quiet notice, not an error wall |
| Upload rejected | Specific reason (password-protected, scanned, too large) + next step |
| Tailoring blocked edit | Visible in "Not changed for accuracy" with the rule that fired |

## Accessibility & responsiveness

* WCAG AA contrast in both themes; score is never conveyed by colour alone
  (number + label + arc).
* Full keyboard path: chips editable via keyboard, dialogs trap focus, escape closes.
* `prefers-reduced-motion` honoured; no autoplaying motion.
* Mobile: chat and discover collapse to single column, filter bar becomes a sheet,
  tailoring workspace becomes tabbed (Requirements · Preview · Why).
* Touch targets ≥ 44px; resume preview supports pinch-zoom.
