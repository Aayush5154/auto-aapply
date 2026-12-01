# Resume fidelity & the tailoring pipeline

This is the hardest part of the product and the easiest to fake. The rule is
simple: **we edit the user's document; we do not regenerate it.** The original
file is never modified, never discarded, and never replaced by a generic
template.

## 1. The core idea: minimal-diff editing

Every strategy below follows the same principle:

> Extract a **layout-aware document model**, compute a **word-level diff**
> between current and proposed content, and apply only the changed words to the
> original file, in place.

Because untouched regions are never rewritten, they remain **byte/pixel
identical**. Design preservation is a property of the algorithm, not a hope.

```
original file ──► DocumentModel ──► AI EditPlan ──► validator ──► patcher ──► new file
                   (layout+text)     (proposed)      (facts)      (in place)     │
                                                                                 ▼
                                                          fidelity report + diff + preview
```

## 2. DocumentModel (shared intermediate representation)

`resume_documents.blocks` holds an ordered list of blocks. A block is the
smallest region we allow ourselves to rewrite.

```ts
Block = {
  id: string
  kind: "contact" | "summary" | "section_heading" | "entry" | "bullet" |
        "skill_list" | "paragraph" | "table_cell"
  section?: string            // "experience", "projects", ...
  geometry: { page: number, rect: [x0,y0,x1,y1],
              column: number, reading_order: number }
  // DOCX-only
  paragraph_ref?: { part: "document"|"header1"|"footer1", index: number }
  // PDF-only
  spans?: { text, font, size, color, bbox, flags }[]
  typography: { font: string, sizePt: number, weight: number,
                color: string, lineHeight?: number, align?: string }
  text: string
  char_budget: [min: number, max: number]   // derived from original extent
  editable: boolean                          // false for logos, rules, icons
  source_ref: { page?, paragraphIndex?, charStart, charEnd }
}
```

`char_budget` is the quiet workhorse: a block that occupied 2 lines in a
two-column layout may only grow ~10% before it breaks the grid. The renderer and
the AI both respect it, which keeps page count and layout stable.

Column detection (PDF): histogram span `x0` values → cluster → find the gutter →
assign `column` and `reading_order` (column-major, top-to-bottom). Section
headings are detected by font-size/weight/colour outliers plus a lexicon
(`EXPERIENCE`, `EDUCATION`, `PROJECTS`, `SKILLS`, `CERTIFICATIONS`…). Section
order is recorded and **preserved**, whatever it is.

## 3. Strategy selection

`resumes.fidelity_class` is computed at parse time and drives everything.

| Class | Detection | Strategy | Outcome |
| --- | --- | --- | --- |
| **high** | DOCX; or PDF with clean text layer, standard/embedded fonts, ≤2 columns | `docx_surgical` / `pdf_patch` | Near-perfect; design preserved by construction |
| **medium** | PDF with non-embedded custom fonts, tables, sidebars, or tight gutters | `pdf_patch` + font substitution, else `pdf_rebuild` | High; substitutions and any overflow explicitly reported |
| **low** | Scanned/image PDF, text coverage < 50%, graphics over text | `pdf_rebuild` / `html_rebuild` | Rebuilt from extracted design tokens; **user is told** and offered a DOCX/editable alternative |

The strategy is surfaced in the UI *before* generation: "Your PDF can be edited
in place — fonts and layout will be preserved" vs. "This PDF is image-based.
We'll rebuild it from your layout settings; the design will be close but not
identical. Upload the DOCX for perfect fidelity."

No silent downgrade. Ever.

## 4. DOCX strategy — `docx_surgical`

DOCX is flow-based and stores styling separately, so fidelity can be near-exact.

**Read** (`python-docx` + `lxml`): parts (`document.xml`, headers, footers),
paragraph/run tree, `rPr` (bold, italic, size, colour, highlight, font), `pPr`
(numbering, spacing, alignment), tables, images, `styles.xml`, `theme1.xml`,
`sectPr` (`w:cols` → real two-column layouts), `numbering.xml`.

**Edit**

1. `difflib.SequenceMatcher` at **word level** between original and proposed text
   → opcodes.
2. Map words to run/char ranges. For an `equal` run, leave the XML untouched.
   For `replace`/`insert`, write into the first affected run and trim the
   replaced text from subsequent runs. Each surviving run keeps its own `w:rPr`,
   so inline bold on "**React**" survives a sentence rewrite around it.
3. Never touch `styles.xml`, `numbering.xml`, `sectPr`, headers, footers, images
   or theme. Structural elements are copied verbatim from the original package.
4. Skills reordering: reorder **only within an existing skill list/paragraph**
   (text substitution in place). Project reordering: swap complete `<w:p>`
   elements *including their `<w:pPr>`* — never re-style them.
5. Save into a **copy** of the original `.docx` package. The ZIP structure,
   media and relationships are preserved.

**Guarantee test:** after patching, re-open the output and assert
`sha256(styles.xml)`, `numbering.xml`, `sectPr` and all media are unchanged, and
that the text diff equals exactly the accepted edits. If a check fails, the
generation fails loudly instead of shipping a damaged resume.

**PDF preview** of the DOCX: LibreOffice headless if present; otherwise the
workspace shows a browser-rendered preview and DOCX download only, labelled
"PDF preview unavailable in this environment".

## 5. PDF strategy — `pdf_patch` (in-place surgical patching)

PDFs are fixed-geometry, but they can still be edited in place when they have a
text layer. PyMuPDF gives us exactly the primitives needed.

1. **Extract** `page.get_text("dict")` → blocks → lines → spans (font, size,
   colour, bbox, flags). Cluster spans into editable content blocks (§2).
2. **Reuse the original fonts.** `doc.extract_font(xref)` on the font resources
   returns the embedded font bytes; `page.insert_textbox`/
   `insert_htmlbox(..., fontfile=...)` reuses it. If the font is not embedded
   (e.g. base-14 Helvetica or a subset without outlines), substitute a
   metric-compatible face and **record it in the fidelity report**:

   | Original | Substitute |
   | --- | --- |
   | Calibri / Carlito | Carlito (metric-identical) |
   | Cambria | Caladea |
   | Times / Times New Roman | Liberation Serif / Tinos |
   | Helvetica / Arial | Liberation Sans / Arimo |
   | Garamond | EB Garamond |

3. **Patch** each changed block: `page.add_redact_annot(rect, fill=<sampled page
   background>)` → `page.apply_redactions()` → re-insert the new text in the same
   rect with the original font file, size, colour and alignment.
   `insert_htmlbox(rect, html, css=..., scale_low=0)` supports auto-shrink so a
   slightly longer sentence still fits its line box.
4. **Overflow policy**, in order:
   a. auto-shrink to a floor of 92% of original size;
   b. expand into immediately adjacent free space (only in single-column flow,
      only if the gap is empty — never overlap another block);
   c. constrain the edit: regenerate that block shorter (the validator enforces
      `char_budget`);
   d. if all fail, reject the edit and report it as "could not fit without
      changing layout".
5. **Unchanged blocks are never touched** → the rest of the page is
   pixel-identical. Cross-block moves (e.g. moving a project above another) are
   only performed when line boxes are geometrically identical (same y/height);
   otherwise they are refused rather than risk mangling a two-column grid.

Because only the edited rects change, this preserves typography, colours,
rules, icons, margins, columns, headers and footers **by construction** — not by
reconstruction.

**Known limits (told to the user, not hidden):** reflow inside an edited
paragraph can change line breaks within that block; ligature/kerning may differ
by a fraction; scanned PDFs have no text layer and use `pdf_rebuild`.

## 6. Low-fidelity path — `pdf_rebuild`

Only when in-place patching is impossible:

1. Build a design spec from `style_tokens` + `page_geometry` (fonts, sizes,
   colours, margins, column widths, section order, rules).
2. Render a matching HTML/CSS template → PDF (Chromium/Playwright, or WeasyPrint
   on Linux, or PyMuPDF `Story` as a zero-dependency fallback).
3. Show a side-by-side "original vs. rebuilt" comparison and a plain-language
   fidelity note before the user downloads. Also offer the editable DOCX/HTML
   alternative.

This is deliberately the *last* resort. The product promise is "your resume, not
our template" — and the UI must be honest when it cannot fully keep that promise.

## 7. Accuracy guardrails

### 7.1 The fact ledger

Before any generation, we build an immutable ledger:

* every employer, title, date range, degree, institution, certification, award;
* every skill (with its evidence location);
* every number that appears anywhere in the resume (metrics, GPA, percentages).

Anything not in the ledger is **not writable**. The JD is *input to prioritise*,
never a source of claims.

### 7.2 Validator rules

Deterministic, runs on every proposed edit before rendering. LLM judgement is
advisory; this validator has the final veto.

**Hard blocks (edit rejected, shown in "Not changed for accuracy"):**

| Rule | Example |
| --- | --- |
| New numeric token not in the original block/ledger | "improved latency by 40%" → blocked |
| New employer, institution, certification, or award | blocked |
| Any date or date-range change | blocked |
| Degree, title, GPA or graduation-year change | blocked |
| New skill/technology not in the ledger — **even if the JD demands it** | JD wants Kubernetes, resume doesn't have it → blocked |
| Claim-strength escalation | "familiar with Docker" → "expert in Docker" → blocked |
| New bullet items or deleted bullets (without explicit user action) | blocked |
| Length outside `char_budget` | rejected and regenerated shorter |

**Allowed (auto-applied, reversible):**

* rephrasing with identical facts ("Built REST APIs" → "Designed and shipped REST APIs");
* reordering skills/projects within their existing block;
* emphasising existing experience by moving a true, relevant bullet earlier;
* alias normalisation through the skill taxonomy (`React.js` → `React`, `Postgres` → `PostgreSQL`) — the same technology, spelled the way the JD spells it;
* removing filler ("Responsible for", "Worked on") and passive voice;
* ATS cleanup that does not alter content (consistent punctuation, no tables in rebuilt outputs, real text instead of text-in-images).

### 7.3 Transparency

The workspace shows three columns: **what changed** (per-edit accept/reject),
**why** (JD requirement + resume evidence), and **what we refused** (with the
reason). A candidate who is told "we could not add Kubernetes because it isn't in
your resume" trusts the tool far more than one who finds a fabricated skill.

## 8. Tailoring pipeline (LangGraph)

```
load_context ─► extract_jd (cached) ─► map_evidence (deterministic)
   ─► propose_edits (LLM, structured, per section)
   ─► validate (hard rules) ─► fit_check (char_budget / overflow)
   ─► build_edit_plan ─► [user approves] ─► patch original ─► render
   ─► fidelity report + diff + preview ─► download PDF/DOCX
```

* Generation only happens after an explicit approval modal that states exactly
  what will be attempted (content only, no new facts, layout preserved).
* Regeneration creates a new `tailored_resumes` row linked by `parent_id` — the
  user can always go back.
* Failure at any node returns a typed, user-readable error (`document_too_complex`,
  `font_unavailable`, `overflow_unresolved`, `llm_unavailable`) and leaves the
  original untouched.

## 9. Preview, edit, export

| Step | Behaviour |
| --- | --- |
| Preview | Page images rendered server-side; DOCX also offers a live HTML mirror with the accepted edits applied |
| Edit | Per-edit toggle, plus free-text editing of an individual block; edits are revalidated; layout re-rendered |
| Download PDF | The patched original (or rebuilt doc) — text layer intact, selectable |
| Download DOCX | Only for DOCX originals and `pdf_rebuild`; never pretend a PDF → DOCX conversion is lossless |
| Compare | Original vs. tailored side-by-side + word-level diff |
| Delete | Removes generated files immediately; original is untouched unless the user deletes the resume itself |

## 10. Test matrix (acceptance)

| Fixture | Assertion |
| --- | --- |
| `single-column.docx` | `styles.xml`/`sectPr`/media byte-identical; only accepted runs changed; opens in Word |
| `two-column.docx` with header/footer | Columns, header, footer and images untouched; content edited |
| `two-column.pdf`, embedded fonts | Pixel diff outside edit rects = 0; fonts reused (no substitution recorded) |
| `custom-font.pdf`, font not embedded | Substitution recorded in fidelity report; no glyph errors |
| `dense-one-page.pdf` | Page count unchanged or reported; `char_budget` enforced |
| `scanned.pdf` | `fidelity_class=low`, strategy `pdf_rebuild`, warning present |
| `fabrication-attempt` edit plan | Every hard-block rule fires; blocked edits persisted with reasons |
| DOCX round-trip | Re-parse output → text diff equals accepted edits exactly |

These are automated in `apps/api/tests/` and run in CI; the PDF pixel-diff test
uses a rendered-image comparison restricted to non-edited regions.
