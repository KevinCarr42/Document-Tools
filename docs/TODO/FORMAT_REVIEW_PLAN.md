# Format Review Workflow — Implementation Plan

A plan for bringing the Web & Publications team's *"How To Conduct Format Review
of Documents"* checklist into this app. The source is
`data/Templates2026/How To Conduct Format Review of Documents.docx`; it defines a
pre-translation checklist (Appendix 1), a post-translation checklist (Appendix 2),
and tips/troubleshooting (Appendix 3).

This document follows the house style of `ROADMAP.md`: what to build, the design
choice, a recommendation, and small sketches keyed to existing seams. Read the
named modules for current behaviour.

---

## 0. Status & prerequisites

**Status:** Planned, not started (drafted 2026-06). **Blocked** on external
resources below — do not begin implementation until the "must-have before
coding" items are resolved. The build order in §10 is otherwise sequenced so the
deterministic core (steps 1–3) can proceed *independently* of the DM Apps work,
if you want to start there once the non-DM-Apps prerequisites clear.

### Must-have before coding starts
- [ ] **DM Apps endpoint live (or a stable stub).** Field set confirmed against
  §3.1, auth mechanism decided, and a **non-prod URL** available for development.
  Until this exists, the metadata insert/verify checks (a large slice of
  Appendix 2) can't be built or tested. *Owner: Kevin (DM Apps lead dev).*
- [ ] **IT resources** — *record the specifics here once known.* Capture exactly
  what's being requested and from whom so this isn't lost: e.g. service account /
  API token for the DM Apps call, outbound network access from the app host to
  the DM Apps API (and to the internet if live hyperlink testing is chosen),
  hosting/compute for the spaCy models if the LLM-adjacent species checks run
  server-side. **Fill in the real list when IT confirms.**
- [ ] **Testing on real documents** — a sample set of *known-good* and
  *known-bad* CSAS docs (per template family, EN + FR) to validate checks
  against. The deterministic checks (§4) need fixtures derived from these; the
  LLM checks (§7) need them to tune prompts and measure false-positive rate.

### Decisions to lock before the relevant step (cross-refs to §11)
- [ ] DM Apps endpoint shape + whether it returns region mailing-address/email
  (decides if the local `regions` table is needed — §6, §8).
- [ ] Insert-vs-verify default for DM Apps values (§3.1, §11).
- [ ] Hyperlink resolution: live URL testing vs. deterministic-only (§9, §11).
- [ ] In-document Word comments now or phase 2 (§5, §11).

### Re-grounding note for whoever implements this
The "existing seams" referenced throughout (`Step`/`run_pipeline`,
`chat_with`/`MODELS`, the repository pattern, `iter_story_roots`,
`csas_publication.json`) were verified against the codebase as of this draft. If
significant time has passed, re-read `pages/format.py`, `src/pipeline.py`,
`src/doc_formatter.py`, `src/doc_styler.py`, and `schema.sql` before starting —
the plan assumes those shapes.

---

## 1. The core insight — three kinds of checklist item

The single most important design decision is **not** "how do we automate the
checklist" but **"which items can be automated, and to what degree."** Every
item in Appendices 1 and 2 falls into exactly one of three buckets, and the whole
architecture follows from sorting them.

| Bucket | Definition | Mechanism | Output to user |
|---|---|---|---|
| **A — Auto-fix (deterministic)** | A correct fix is unambiguous and can be applied by manipulating OOXML. | A `Step` in the existing pipeline (like `format_document_bytes`). | "Fixed: N items" + downloadable doc |
| **B — Auto-check (deterministic verify)** | We can *detect* a violation deterministically but the *fix* needs human judgment, or the fix is risky. | A read-only scanner returning located findings. | Pass / fail / N findings with locations |
| **C — LLM-assisted check** | Requires semantic judgment (title case vs. sentence case, "meaningful hypertext", caption matches template). | A read-only LLM pass over an extracted snapshot, returning a structured verdict + evidence. | Pass / fail / flagged with quoted evidence |
| **D — Manual-only** | Depends on information the app doesn't hold (SharePoint task state, "anticipated posting date"), or requires opening Word (Accessibility Checker, Sensitivity dropdown). | Guided checklist card with instructions. | A checkbox the reviewer ticks, with help text |

The robustness answer the user asked about — *"what's the most robust way to
check these items are completed correctly?"* — is this triage. **Do not ask an
LLM to do what a deterministic scanner can do.** Reserve the LLM for genuine
semantic judgment, and even then make it *check and cite*, never *silently fix*.
Anything in bucket A/B that the deterministic code is unsure about should
**downgrade to a bucket-C/D finding** rather than guess.

### 1.1 Full triage of Appendix 1 (pre-translation)

Legend: **A** auto-fix · **B** auto-check · **C** LLM check · **D** manual.

**Cover page**
- DFO logo header in proper language — **C** (needs image/lang inference) / **D** fallback
- DFO logo has no alt text — **A** (we can strip alt text on the known logo image) / **B**
- Region name in header matches lead Region — **B** (DM Apps supplies the lead Region for the Process ID → compare to header)
- Report series accurate in header — **B** (compare against template family) 
- English title in title case (Research Doc) — **C**
- French title in sentence case (Research Doc) — **C**
- Scientific species names italicized + in parens/commas — **C** (cross-check against `species_names` table; partly **B**)
- Canada logo footer has no alt text — **A**

**Correct citations**
- Citation title matches cover title exactly — **B** (string compare once both located)
- English title title case / French sentence case — **C**
- Species names italicized — **B/C**
- Publication year matches copyright year — **B**
- Source abbreviations match template — **B** (lookup table per language)
- Authors listed as on cover, `Surname, I.` format, `and`/`et` before last — **C** (format judgment) 
- Pagination correct (Research Doc) — **D**

**Colophon page**
- Mailing address = Region's mailing address — **B** (needs a Region→address reference table) / **D**
- Generic Region email — **B** (same reference table) / **D**
- Recycling logo alt text (`Please recycle` / `S'il vous plaît recycler`) — **A** (set it) / **B**
- ISSN matches template — **B**
- Copyright year is current — **B** (compare to current year)
- "Forward" text matches template (Research Doc) — **B** (template text diff)

**Bookmarks / navigation**
- Verify document structure — **C/D**
- All H1–H3 present in TOC (Research Doc) — **B** (compare heading tree to TOC field)
- Capitalisation of headings matches heading style — **C**
- No empty bookmarks (empty paragraphs styled as headings) — **B** (and **A** could remove)
- No periods at end of titles — **B** (and **A** could strip)

**Throughout the document**
- Remove Security/Sensitivity watermark → "Unclassified" — **A** (custom XML part / watermark removal) — *but the Sensitivity dropdown itself is **D***
- Refresh TOC (Research Doc) — **A** (mark TOC dirty so Word rebuilds on open) 
- SAR/SRR/FSAR/FSRR running header from page 2 consistent — **B/C**
- Region left-aligned / title right-aligned in header — **B**
- Page numbering accurate, esp. after section breaks — **B/D**
- Template styles for lists, proper order; avoid inline `(i)…(ii)…` enumerations — **C** (detect long inline enumerations) + **B** (list style usage)
- Remove repeated blank characters (spaces/tabs/paragraph breaks) — **A** (*already partpossible — extend `doc_formatter`*)
- No underline unless hyperlink — **A/B** (`doc_formatter` already tracks underline on blank runs; extend to text runs → **B**, fix → **A** with care)
- Mandatory sections/headings match template — **B** (presence check against template heading list)

**Hyperlinks**
- Test hyperlinks (resolve) — **B** (HTTP check, optional/slow — see risks)
- Intext links use meaningful hypertext not raw URL — **B** (detect link text that *is* a URL)

**Tables**
- Tables are real tables not images — **B** (detect images that look like tables → hard; at least flag image-only pages) — realistically **C/D**
- Font ≥ size 7 in tables — **B**
- Header rows set to "repeat header rows" — **B** (`tblHeader` property) / **A**
- No blank cells (use `-`/`n/a`) — **B**
- Captions use template style — **B** (`Caption-Table` style applied)
- Captions located above table — **B** (position check)
- All tables except List of Participants have a caption — **B**
- Sequential table numbering — **B**
- Consistent caption punctuation (`Table 1.` vs `Table 1:`) — **B**

**Figures**
- Alt text corresponds to figure number (`Figure 1`) — **B** (read alt text; compare to caption) / **C**
- Figure is one image (no floating objects) — **B** (count drawing anchors per figure)
- Captions use template style — **B**
- Captions located below figures — **B**
- All figures have a caption — **B**
- Sequential figure numbering — **B**
- Consistent caption punctuation — **B**

**Citations / references**
- References listed alphabetically — **B** (sort check on the references list)
- Hyperlinks use DOI handles / gov / academic sites — **B** (domain allow-list) / **C**
- CSAS links point to HTML page not archived PDF/Publications — **B** (URL pattern)

### 1.2 Appendix 2 (post-translation) — what's new

Appendix 2 is *"everything in Appendix 1, plus"*. Crucially, the external
publication metadata it needs is **available from a DM Apps endpoint keyed by
Process ID** (see §3.1) — so these items become **A/B (auto-insert/verify)**
instead of manual:
- Insert publication number in header / correct citation / catalog placeholder — **A** (fetched from DM Apps by Process ID, inserted into the placeholders)
- Release date in footer = anticipated posting date — **A/B** (DM Apps supplies the date; insert or verify against footer)
- Confirm EN/FR correct citations match each other — **B** (needs both files; cross-doc compare)
- Insert ISBN — **A** (from DM Apps)
- "Forward" text matches template in both languages — **B**
- ISSN / copyright / open-license / catalog placeholder / citation order match template — **B**

The post-translation pass is therefore a **two-file** operation (EN + FR) that,
once the reviewer supplies a **Process ID**, can *fill in* the publication
metadata rather than ask the reviewer to transcribe it from dmApps. The only
remaining bucket-**D** residue is the Word-only actions (Sensitivity dropdown,
Accessibility Checker) and genuinely human judgments — not data entry.

### 1.3 Score: how much is automatable?

Roughly: **~10 items are clean auto-fix (A)**, **~30 are deterministic
auto-checks (B)**, **~10 need an LLM (C)**, and **~8 are irreducibly manual (D)**.
The headline: the *majority* of the checklist is deterministically checkable, a
small minority needs the LLM, and the truly manual residue is small and mostly
about external metadata or the Word-only Accessibility Checker. This is the
strongest possible argument for a **deterministic-first** architecture with the
LLM as a narrow second tier.

---

## 2. Where it lives in the UI

The user asked: part of the Format page? optional? a workflow dropdown?

### Design choice — surface

| Option | What it means | Trade-off |
|---|---|---|
| **S1 — New "Format Review" mode on the Format page** *(recommended)* | A radio/segmented control at the top of `pages/format.py`: *"Clean up formatting"* (today's behaviour) vs *"Format review"* (the checklist). | Reuses the page's uploader, page-state, and download plumbing. The two modes share a document but differ in output: mode 1 returns a fixed doc; mode 2 returns a doc + a **checklist report**. One page, clear mental model. |
| **S2 — Separate "Review" page** | A new `pages/review.py`. | Cleanest separation, but duplicates uploader/state/download wiring and adds a nav item for what is conceptually "format, but verify". |
| **S3 — Workflow dropdown inside Format** | Mirror the proofread page's `workflow` selectbox: "pre-translation review", "post-translation review". | Good once there are several review variants; but the proofread workflow model is about *ordered LLM passes*, and most review items are deterministic, so the abstraction doesn't fit cleanly yet. |

**Recommendation: S1 now, with the pre/post distinction as a sub-selector**, and
keep S3 in mind. Concretely, the Format page gains a mode selector:

```
Mode:  ( ) Clean up formatting    (•) Format review
          └ when "Format review":
            Review stage:  (•) Pre-translation   ( ) Post-translation (needs EN + FR)
            Template:      [ Advisory/Response | Research Document ]   (already exists)
```

The existing auto-fix passes (`format`, `spec`, `localize`, `finalize`) stay
exactly as they are and are *reused* by the review mode — review **runs the
auto-fixers, then runs the checkers, and reports both**. The auto-fix items in
bucket A are literally the existing pipeline; review just adds buckets B/C and a
report renderer.

### Why not bury it as "optional in format"?

Because the *output shape* differs. Today the Format page produces a fixed
document and a small change report. Review produces a **checklist with
pass/fail/manual states and located findings** — that needs its own renderer
(§5). Treating it as a distinct mode (not a hidden toggle) makes the different
output legible to a non-technical user.

---

## 3. Pre/post-translation slots on the Translate page (and after the proofreader)

The user asked whether the pre-translation checklist can be an optional item on
the **Translate** page, and the post-translation item *after the proofreader*.

**Yes — and this should be cross-links, not a re-implementation.** Build the
review engine once (§4) and call it from multiple surfaces:

- **Translate page, before translation** — after upload, before the Translate
  button, offer an optional *"Run pre-translation format review first"*
  expander. It runs the same engine and shows the report. Rationale: the team's
  own process runs the format review *before* sending to translation, so
  catching issues here prevents formatting errors from being carried (and
  multiplied) through translation. This mirrors how `translate.py` already
  optionally runs shrink before translating.
- **Translate page, after the proofreader** — `translate.py` already chains
  Translate → optional Proofread (lines 111–195). Add a *third* optional step
  in the same column: after `translate_proofread_result` is set, offer *"Run
  post-translation format review"*. This is the natural home because the
  post-translation review is a **two-file (EN+FR)** check and at this point we
  have both the source and the translated/proofread output in session state
  (`translate_source_bytes` + the proofread docx).

These are **UI wiring changes plus calls into the shared engine** — they do not
need new engine logic beyond what §4 builds. The post-translation review needs
the EN+FR cross-file comparison, which is part of the engine's post stage.

### 3.1 DM Apps integration — Process ID → publication metadata

The lead dev on **CSAS DM Apps** can stand up an endpoint that returns the
relevant publication metadata given a **Process ID**. This is the single biggest
unlock for Appendix 2: it converts the "external metadata" items from manual
transcription (bucket D) into auto-insert/verify (buckets A/B).

**Proposed contract** (the app is the consumer; the exact field set is the DM Apps
dev's call). A minimal, review-driven shape:

```
GET /api/processes/{process_id}/publication-metadata   ->  200
{
  "process_id": 12345,
  "publication_number": "2024/045",
  "isbn_en": "978-0-660-XXXXX-X",
  "isbn_fr": "978-0-660-YYYYY-Y",
  "catalog_number_en": "Fs70-6/2024-045E-PDF",
  "catalog_number_fr": "Fs70-6/2024-045F-PDF",
  "issn": "1919-5044",
  "publication_year": 2024,
  "anticipated_posting_date": "2024-11-30",
  "lead_region_en": "Gulf",
  "lead_region_fr": "Golfe",
  "report_series": "Science Advisory Report",
  "document_type": "SAR",
  "title_en": "...",
  "title_fr": "..."
}
```

**How the review engine uses it:**
- The user enters a **Process ID** in the review UI (one field). The app calls
  the endpoint and stores the result in `ReviewContext.inputs` (§4).
- **Verify (B):** wherever the document *already* contains a value (region in
  header, publication year, ISSN, report series, titles), compare it to the DM
  Apps value and flag mismatches with both values shown.
- **Insert (A):** wherever the template has a *placeholder* (publication number
  in header/citation, ISBN/catalog in colophon, posting date in footer), fill it
  from the DM Apps value. This is exactly the "insert the publication number"
  language of Appendix 2.
- Cross-checks get stronger: the EN/FR correct-citation parity check (B) can
  anchor on the DM Apps `title_en`/`title_fr` as ground truth rather than just
  comparing the two documents to each other.

**Design choices for the integration:**

| Concern | Recommendation |
|---|---|
| **Auth** | Service-to-service token (env var, like the Azure keys in `helpers.py`), or whatever DM Apps already uses. Keep the secret in `.env`, never in the DB. |
| **Coupling** | Wrap the call in one module, `src/dmapps.py`, returning a `namedtuple` (same boundary discipline as the repositories). The rest of the engine depends on the namedtuple, not on HTTP — so it's trivially fakeable in tests. |
| **Availability** | The endpoint is an *enhancement*, not a hard dependency. If the Process ID is blank or the call fails, the metadata checks degrade gracefully to bucket **D** ("enter manually / verify in Word") rather than failing the review. The review must run fully offline. |
| **Source of truth** | DM Apps is authoritative for *publication metadata*; the JSON spec / `regions` table stay authoritative for *template/style/org reference data*. Don't duplicate. |
| **Caching** | Cache the response per Process ID for the session (it doesn't change mid-review). |

This also subsumes part of §6: if DM Apps already knows the **lead Region**, the
Region→mailing-address/email lookup can either come from DM Apps too (preferred,
one source) or stay a small local `regions` table keyed by the region name DM
Apps returns. Confirm with the DM Apps dev whether the endpoint can include the
region's mailing address + generic email; if so, the local `regions` table
becomes unnecessary.

### Workflow prompts vs. code changes

The user asked: *"can we just add those as workflow prompts, or do we need to
modify the code?"*

**Both, but mostly code.** The honest answer:

- The **deterministic checks (buckets A/B)** — the majority — are **code**.
  They cannot be a prompt; they are OOXML scanners. They live in new modules
  (§4) alongside `doc_formatter.py`.
- The **LLM checks (bucket C)** are **prompts**, stored in the existing
  `prompts` table and editable in Settings — but they need **code to extract the
  right snapshot, call the model, and parse the structured verdict.** A prompt
  alone can't read a .docx.
- The proofreader's `workflow`/`step` machinery is **not** the right vehicle for
  the review, because that machinery is built to *rewrite chunks of prose*
  (translation/lexical), whereas review is *inspect and report*. Reusing it
  would mean fighting its "return corrected paragraphs" contract. The review
  engine should be its own thing (a list of **checks**, analogous to but
  separate from the list of pipeline **Steps**).

So: a handful of new prompts (§7), and a meaningful amount of new deterministic
code. This is not a prompt-only feature.

---

## 4. The engine — proposed architecture

Mirror the existing `Step`/`run_pipeline` seam, but for *checks* rather than
*transforms*. A check inspects and reports; it does not mutate the document.

```python
# src/review/checks.py
from collections import namedtuple

# id        — stable slug, e.g. "tables.sequential_numbering"
# title_key — i18n key for the human label
# kind      — "auto_fix" | "auto_check" | "llm_check" | "manual"
# run       — callable(context) -> CheckResult ; None for pure-manual items
# stage     — "pre" | "post" | "both"
Check = namedtuple("Check", ["id", "title_key", "kind", "run", "stage"])

# status   — "pass" | "fail" | "warn" | "fixed" | "manual" | "skipped"
# findings — list[Finding] (located evidence; empty on a clean pass)
# detail   — optional short human string
CheckResult = namedtuple("CheckResult", ["status", "findings", "detail"])

# A located piece of evidence the UI points the reviewer at.
Finding = namedtuple("Finding", ["location", "excerpt", "message"])
```

The `context` passed to each check is a small object holding what checks need
without re-parsing the file per check:

```python
# src/review/context.py
ReviewContext = namedtuple("ReviewContext", [
    "doc",            # python-docx Document (target / EN)
    "doc_fr",         # second Document for post-translation (or None)
    "template_id",    # "advisory_response_report" | "research_document"
    "template",       # the loaded spec dict + template metadata
    "snapshot",       # cached text/heading/table/figure extraction (built once)
    "inputs",         # user-supplied values: lead region, pub number, ISBN, ...
])
```

### Runner

```python
# src/review/runner.py
def run_review(docx_bytes, template_id, stage, inputs, docx_fr_bytes=None,
               llm_enabled=True):
    context = build_context(docx_bytes, template_id, stage, inputs, docx_fr_bytes)
    results = []
    for check in CHECKS:
        if check.stage not in (stage, "both"):
            continue
        if check.kind == "manual":
            results.append((check, CheckResult("manual", [], None)))
            continue
        if check.kind == "llm_check" and not llm_enabled:
            results.append((check, CheckResult("skipped", [], "LLM disabled")))
            continue
        result = check.run(context)          # never raises past here — see §6
        results.append((check, result))
    return results
```

Notes:
- **The auto-fix items (bucket A) stay in the existing pipeline.** Review mode
  runs `run_pipeline` first (producing the cleaned doc) and *then* `run_review`
  on the cleaned bytes, so the report reflects the post-fix state. The Check
  objects for bucket A are thin: they report "fixed N" by reading the pipeline
  summary, not by re-doing the work.
- **One snapshot, many checks.** Build the heading tree, table list, figure
  list, caption list, hyperlink list, references list *once* in
  `build_context`, so the ~30 deterministic checks are cheap. This is the same
  "scan once" discipline as `translation_qa.scan_document_bytes`.
- **The check registry is a list**, same idiom as `MODELS` / `_PARAGRAPH_PASSES`.
  New check = one entry + one function. No ABCs, no per-check classes.

### Reusing what already exists

- `src/ooxml.py:iter_story_roots` / `iter_header_footer_roots` — header/footer
  checks (running header, alt text, page numbering) walk the same roots.
- `src/doc_formatter.py` — the repeated-blank-character and underline logic is
  *already partly here*; extend it (carefully) rather than re-implement.
- `src/doc_styler.py` + `csas_publication.json` — the authority on what each
  style *should* be. Style-conformance checks (captions use `Caption-Table`,
  heading sizes) compare the document against this spec — **the spec already
  encodes most "matches the template" answers.**
- `src/repositories.py` (`species_names`, etc.) — species-italic and
  source-abbreviation checks read the glossary tables.
- `src/helpers.py:chat_with` — the LLM checks call this with a seeded prompt.

---

## 5. Presenting the checklist to a non-technical user

This is the crux of the UX. A non-technical reviewer needs to know, per item:
**did it pass, and if not, where and what do I fix.**

### Proposed report UI (in the Streamlit page)

Render results grouped by the checklist's own sections (Cover page, Correct
citations, Colophon, …) so it maps 1:1 onto the doc the team already knows. For
each item, a status chip and an expander:

```
Cover page
  ✅  DFO logo alt text removed
  ✅  Report series matches Advisory/Response template
  ⚠️  English title is in title case
       └ Found: "Assessment of the gulf of st. lawrence northern shrimp stock"
         This looks like sentence case. Research Document English titles use
         Title Case. → Fix in the cover page title.
  ☐  Region name matches the lead Region of the meeting   (manual)
       └ We can't verify this automatically. Confirm the header Region matches
         the lead Region from the meeting this document originated from.
       [ I've checked this ✓ ]
  ❌  2 tables are missing a caption
       └ Table on page 4  ·  Table on page 7
         Every table except the List of Participants needs a caption styled
         "Caption-Table", placed above the table.
```

Status vocabulary, deliberately small and non-technical:
- ✅ **Pass / Fixed** — green, collapsed by default.
- ⚠️ **Check this** — amber; a likely issue or an LLM judgment that wants human
  confirmation. Expanded.
- ❌ **Problem found** — red; a deterministic violation with locations. Expanded.
- ☐ **Manual** — a checkbox the reviewer ticks; persists in session state.

### Design choices for the presentation

| Concern | Recommendation |
|---|---|
| **Locating a finding** | Give the most precise pointer we can: page number (best-effort — Word page numbers aren't in the XML, so approximate via section/paragraph index or "the Nth table"), the style name, and a **short text excerpt** to search for. Don't promise exact page numbers we can't compute. |
| **Downloadable report** | Same as Format today: a `.txt`/`.docx` report (re-use `_render_report` pattern). A Word report the reviewer can keep next to the doc is valuable for the SharePoint task comment the process asks for. |
| **In-document comments** | *Higher-effort, high-value option.* The process says "leave a comment in the document and highlight the area of concern." We could inject real Word comments at finding locations (the `docx` skill / OOXML comment parts support this). This makes findings land exactly where the reviewer works. **Recommend as a phase-2 enhancement**, behind a toggle, because comment-anchoring is fiddly. |
| **Progress feel** | A summary header: "28 passed · 4 to check · 3 problems · 6 manual." Gives a non-technical user an at-a-glance completion sense. |
| **Don't overwhelm** | Collapse passes by default; expand only ⚠️/❌/☐. Group by section. |

### The manual items (bucket D)

Render as checkboxes with crisp help text drawn straight from the source doc
(and Appendix 3 tips). The reviewer ticks them; the downloadable report records
which were confirmed. For Word-only actions (Sensitivity dropdown → Unclassified,
run Accessibility Checker, refresh TOC by hand if we didn't), include the exact
click-path from Appendix 3.

---

## 6. Templates — storage

The user asked: *do we have all the templates in the DB or a folder? Is there a
better way?*

**Current state:**
- The ten annual templates (5 types × EN/FR) are a **folder**:
  `data/Templates2026/*.docx`.
- A derived, machine-readable spec is **`data/format_specs/csas_publication.json`**
  (two families: `advisory_response_report`, `research_document`) plus
  `csas_theme.xml`. `doc_styler.py` reads the JSON, not the .docx files.

**Recommendation: keep this split; do not move templates into the database.**

- **The `.docx` templates stay a folder.** They're binary, version-controlled,
  and re-derived annually ("re-derive the spec from them rather than
  hand-editing" — `format_specs/README.md`). A DB blob buys nothing and loses
  git diffability.
- **The JSON spec already answers most "matches the template" checks.** Style
  sizes, fonts, page setup, alignment — all there. Review checks compare the
  document to the spec, exactly as the styler applies it.
- **What's *missing* for review** is the non-style template content the
  checklist references: the exact **"Forward" boilerplate text**, **ISSN per
  series**, **source-abbreviation strings (EN/FR)**, **recycling-logo alt text**,
  the **colophon boilerplate** (copyright/open-license/catalog-placeholder), and
  the **Region → mailing address / generic email** table. These are *reference
  data*, not styles.

**Proposal — extend the spec, add a small reference table:**

1. **Extract the per-template reference text into the JSON spec** (a new
   `review_reference` block per template, or a sibling `format_specs/
   review_reference.json`): forward text EN/FR, ISSN, source abbreviations,
   recycling alt text, mandatory section list, copyright/license boilerplate.
   Derive it from the same ten templates with a one-off script
   (`scripts/derive_review_reference.py`), same discipline as the existing spec.
2. **Region → address/email** is organizational data that changes independently
   of templates. **First check whether the DM Apps endpoint (§3.1) can return the
   lead region's mailing address + generic email** — if so, there's one source of
   truth and no local table needed. If not, fall back to a small **DB table**
   (`regions`) editable in Settings via the existing glossary-style
   `st.data_editor` UI, OR a checked-in JSON if it's stable.

So: templates = folder (unchanged); style spec = JSON (extended with reference
text); volatile org data = DB. No template binaries in the DB.

---

## 7. New prompts — how many?

The user asked: *only 2, or more?* **More than 2 — but not a lot.** Group the
LLM (bucket C) work into a *small* number of focused prompts rather than one per
checklist line (too many) or one giant prompt (unreliable, un-tunable). Estimate
**5–7 seeded prompts**, all stored in the `prompts` table (category
`format_review`) and editable in Settings:

1. **`format_review/title_case`** — given the EN title (cover + citation) and doc
   type, judge English title-case vs. French sentence-case correctness. Returns
   verdict + corrected suggestion. (Covers several Appendix-1/2 title items.)
2. **`format_review/heading_capitalisation`** — given the heading list + their
   styles, flag headings whose capitalisation doesn't match the heading-style
   convention.
3. **`format_review/author_format`** — judge the author list against the
   `Surname, I.`, comma-separated, `and`/`et`-before-last format.
4. **`format_review/hyperlink_quality`** — given link (text, URL) pairs, flag
   non-meaningful hypertext (raw URLs as link text) and non-DOI/gov/academic
   targets that the deterministic domain check couldn't classify confidently.
5. **`format_review/caption_consistency`** — judge caption-label punctuation
   consistency and caption/figure-number correspondence where the deterministic
   check is ambiguous.
6. **`format_review/species_italics`** — confirm scientific names are italicised
   and correctly parenthesised, cross-referencing the `species_names` table
   (the deterministic scanner finds candidates; the LLM judges borderline cases).
7. *(post-translation)* **`format_review/cross_language_parity`** — given EN+FR
   correct-citation and forward text, confirm they correspond and that
   translation introduced no structural drift.

Each prompt shares a **common output contract** (reuse the proofreader's
`CHANGED`/`CHANGES` two-section convention, or a tiny JSON verdict
`{status, findings:[{excerpt, message}]}`) so one parser serves them all. Keep
prompts narrow and evidence-demanding ("quote the exact text you're judging") to
reduce hallucination.

**Why not 2?** Two prompts would force unrelated judgments into one call,
hurting accuracy and making Settings-level tuning blunt. Why not 15? Per-line
prompts multiply LLM calls and cost without accuracy benefit; related judgments
share context. 5–7 is the balance.

---

## 8. Database changes

The user asked about structural DB changes. **Minimal, and additive only.**

1. **Prompts** — *no schema change.* The 5–7 review prompts are just rows in the
   existing `prompts` table with `category='format_review'`, seeded via
   `scripts/seed_prompts.py` (extend it).
2. **`regions` reference table** (new, *only if DM Apps doesn't supply
   address/email*) — for the Region → mailing-address / generic-email checks (§6).
   If §3.1's endpoint includes these fields, skip this table entirely.
   ```sql
   CREATE TABLE IF NOT EXISTS regions (
       id INTEGER PRIMARY KEY AUTOINCREMENT,
       name_en TEXT NOT NULL,
       name_fr TEXT NOT NULL,
       mailing_address TEXT,
       generic_email TEXT,
       created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
   );
   ```
   Editable via a new Settings sub-view (`settings_regions.py`) in the same
   `st.data_editor` style as the glossary editors.

   **No table is needed for the DM Apps publication metadata** — it's fetched
   live per Process ID (§3.1) and held only in session state, not persisted
   (it's authoritative upstream; caching a stale copy would be a liability).
3. **`review_runs` audit table** (new, *optional but recommended*) — persist each
   review's outcome so the team has a record (and so a reviewer can reopen the
   last run). Mirrors the spirit of the roadmap's "agent-step logs":
   ```sql
   CREATE TABLE IF NOT EXISTS review_runs (
       id INTEGER PRIMARY KEY AUTOINCREMENT,
       document_name TEXT NOT NULL,
       stage TEXT NOT NULL,              -- 'pre' | 'post'
       template_id TEXT,
       results_json TEXT NOT NULL,       -- serialized [(check_id, status, findings)]
       reviewer TEXT,
       created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
   );
   ```
   This also lets the *post-translation* run show "here's what the
   *pre-translation* run flagged" if both ran on the same document.

No changes to existing tables. The repository pattern (`src/repositories.py`)
gets a `RegionRepository` and optionally a `ReviewRunRepository`, returning
`namedtuple`s like the rest. `schema.sql`'s `_migrate()` mechanism (mentioned in
ROADMAP §b) applies the new tables on next connection — no Alembic.

---

## 9. Risks and limitations

The user asked specifically about LLM and procedural limitations. Be honest
about these in the UI, not just here.

### LLM limitations
- **Hallucinated findings.** An LLM asked "is this title case correct?" may
  invent a problem or miss one. **Mitigation:** force evidence quoting; render
  LLM results as ⚠️ "check this" (human-confirmable), never as silent fixes.
- **Title-case vs. sentence-case is genuinely hard** at the edges (proper nouns,
  species names, acronyms inside titles). Treat as advisory.
- **Content filter false positives.** `helpers.py` already documents that Azure's
  filter trips on scientific/clinical text. A review LLM call over a fisheries
  doc can be blocked. **Mitigation:** catch `LLMTruncatedError`, mark the item
  `skipped` with a clear reason, never fail the whole run.
- **Cost / latency.** ~6 LLM calls per review × document length. Keep snapshots
  small (titles, headings, captions — not the whole body); make the LLM tier
  optional (`llm_enabled` toggle) so a reviewer can run the fast deterministic
  pass alone.
- **Non-determinism.** Two runs may disagree on a borderline LLM item.
  Acceptable for ⚠️ advisory items; unacceptable for anything we'd auto-fix —
  which is why bucket A/B never use the LLM.

### Procedural (deterministic) limitations
- **Word page numbers don't exist in the XML.** "Page 4" pointers are
  *approximations* (section/paragraph position). Don't over-promise; locate by
  "the Nth table/figure" + text excerpt, which is reliable.
- **TOC / field state.** A live TOC field's *displayed* text isn't in the XML
  until Word recalculates. We can mark the TOC dirty (forces refresh on open)
  and compare the heading tree to the TOC's stored entries, but we can't render
  the final TOC ourselves. "Refresh TOC" is best handled as **A (mark dirty)**
  plus a **D (confirm in Word)** note.
- **Sensitivity / watermark.** The Sensitivity label lives in custom XML /
  document properties tied to the org's MIP labelling; flipping it to
  "Unclassified" programmatically may not match what Word's dropdown does and
  could leave a mismatched label. **Safer as D** (instruct the click-path) with
  an optional best-effort A to remove a literal watermark shape.
- **"Is this an image of a table?"** Distinguishing a real table from a pasted
  screenshot of a table is not reliably deterministic. Flag images located where
  a table is expected → **C/D**, don't claim certainty.
- **Hyperlink testing** (resolving URLs) is slow, network-dependent, and can
  false-positive on sites that block bots. Make it **opt-in**, time-boxed, and
  clearly "best effort."
- **Alt-text auto-fix is asymmetric.** *Removing* alt text from the known DFO /
  Canada logos is safe (we can match them); *adding* correct figure alt text is
  not — that's author judgment. Don't auto-write figure alt text.
- **"Matches the template" depends on the right template being chosen.** If the
  reviewer picks the wrong family (advisory vs research), every conformance
  check is wrong. Make template selection explicit and prominent; consider
  auto-detecting the family from the report-series header and warning on
  mismatch.
- **External metadata via DM Apps (§3.1).** Publication number, ISBN, catalog
  number, posting date, lead Region come from the DM Apps endpoint keyed by
  Process ID — so they're insert/verify (A/B), not fabricated. Watch for: a
  **wrong Process ID** silently inserting the wrong publication's numbers (mitigate
  by echoing the fetched title/series back to the reviewer for confirmation before
  inserting); **endpoint downtime** (degrade to manual D, never block the review);
  and **field drift** between the document's placeholder format and the endpoint's
  string format (normalise before comparing). Never insert without showing the
  reviewer what's being inserted and where.

### Process / scope risks
- **The app can't touch SharePoint task state.** All the "update task status"
  steps are out of scope; the review report should *help the reviewer* write
  their SharePoint comment, not pretend to manage the task.
- **False sense of completeness.** A green review is *not* a guarantee — the
  Accessibility Checker and human judgment still matter. The UI should say so
  (echo Appendix 3's "run the Accessibility Checker after").
- **Auto-fix regressions.** Aggressive fixes (stripping underlines, removing
  "empty" heading paragraphs) can damage intentional content. Keep auto-fix
  conservative; when unsure, downgrade to a B/C finding rather than mutate.

---

## 10. Suggested build order

Small PRs, tests-first where logic is non-trivial — the rhythm of the existing
roadmap work.

1. **Engine skeleton** — `src/review/{checks,context,runner}.py` with the
   `Check`/`CheckResult`/`Finding` types and `build_context` (the one-time
   snapshot). No checks yet; a runner that returns an empty report. Tests for
   the runner's stage-filtering and error-isolation.
2. **Bucket B deterministic checks, in checklist-section order** — captions,
   figure/table numbering, heading-in-TOC, references alphabetical, colophon
   year/ISSN, list styles. Each is a function + a registry entry + a unit test
   with a crafted fixture docx. This is the bulk of the value and carries the
   lowest risk.
3. **Report renderer + Format-page "Format review" mode** (§2, §5) — wire the
   engine into `pages/format.py`, grouped status UI, downloadable report. Now
   it's usable end-to-end with deterministic checks only.
4. **Reference data** — extend the spec with `review_reference` (forward text,
   ISSN, abbreviations, alt-text strings), add the `regions` table +
   `settings_regions.py`. Unlocks the colophon/forward/region checks.
5. **Bucket A extensions** — fold the new safe auto-fixes (repeated blanks
   already partly done, logo alt-text removal, `tblHeader`/repeat-header,
   mark-TOC-dirty) into the existing pipeline; have review report them as
   "fixed".
6. **LLM tier (bucket C)** — seed the 5–7 prompts, add the snapshot extractors +
   verdict parser, gate behind `llm_enabled`. Render as ⚠️ advisory.
7. **DM Apps integration** (§3.1) — `src/dmapps.py` (one fetch fn returning a
   namedtuple, fakeable in tests) + a Process ID input in the review UI. Wire the
   metadata insert (A) and verify (B) checks to consume it, with graceful
   degradation to manual when absent. Can land in parallel with step 6 — it's
   independent of the LLM tier.
8. **Translate-page wiring** (§3) — optional pre-translation review before the
   Translate button; optional post-translation (EN+FR) review after the
   proofreader.
9. **`review_runs` audit table** + showing the pre-run's flags during the
   post-run.
10. *(phase 2)* **In-document Word comments** at finding locations, behind a
   toggle.

Items 1–3 deliver a genuinely useful deterministic reviewer with no LLM and no
schema churn; everything after is incremental.

---

## 11. Open questions for the team

- **DM Apps endpoint shape (§3.1)** — confirm the exact field set the endpoint
  will return for a Process ID, and whether it can include the lead region's
  **mailing address + generic email** (which would remove the need for a local
  `regions` table). Confirm auth mechanism and a non-prod URL for development.
- **Insert vs. verify default** — when DM Apps supplies a value and the document
  has a placeholder, do we auto-insert, or only flag "insert this" for the
  reviewer to apply? (Recommend: insert, but always show what/where, given the
  wrong-Process-ID risk.)
- **In-document comments** — is a report + located findings enough, or is
  anchoring real Word comments worth the phase-2 effort?
- **Hyperlink resolution** — do they want live URL testing (slow, flaky) or just
  the meaningful-hypertext / domain-pattern checks (fast, deterministic)?
- **Region reference data** — is the Region → address/email list stable enough
  to check in as JSON, or should it be a Settings-editable table from day one?
