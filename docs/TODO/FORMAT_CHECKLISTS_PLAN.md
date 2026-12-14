# Formatting Pipeline — Status and Next Steps

*Written 2026-11-17. Summarises the work since the `checkpoint_6` branch and
plans how to bring in two checklists received on 2026-11-16. The detailed
design is in `FORMAT_REVIEW_PLAN.md`; section numbers below (§B, §K.9, …)
point into it.*

---

## 1. What we've built since `checkpoint_6`

In plain terms: **a formatting checker in which checklists are stored as data
in the database, so they can be changed without writing code.** All twelve steps
of `FORMAT_REVIEW_PLAN.md` §N are built as a prototype. The 528 formatting
tests pass, but nothing has been tried on real submissions yet.

### The engine (`src/formatting/`)

- **Checklists are stored in the database as data.** A *workflow* (one checklist)
  is a list of *stages*. Each stage is a list of *rules*. Every save is a
  version, and any version, including the shipped original, can be restored.
- **About 25 generic rule types in code.** Examples are "this text is present",
  "these two values match", "this value matches a row in a list", "page
  numbering is roman", and "tables have header rows". A rule in the
  database picks a type and fills in where to look and what to expect.
- **Four kinds of rule:** *Fix* (the app changes the document), *Check* (pass
  or problem), *AI check* (shown as "Check this", never as a failure), and
  *Manual* (a tick box).
- **Document layout as data.** Regions (cover page, colophon, abstract,
  running header, …) and facts (series, report number, ISSN, …) are defined
  for each publication type, so rules can say "the ISSN on the colophon page".
- **Reference lists** hold the values that change, such as series, ISSNs,
  copyright wording, and catalogue prefixes. Rules point at these lists and
  never contain the values themselves.
- Runs in a subprocess (`src/format_cli.py`) and records every run in
  `format_runs`.

### Seeded workflows (`data/format_seeds/`)

| Workflow | From | Size |
|---|---|---|
| `secondary_author` | EOS Secondary formatting checklist | 63 rules |
| `secondary_processing` | Secondary How-To guide (includes the author checklist, the DOI, and the copy sheet) | 22 rules + included |
| `csas_regional_copyedit` | Regional CSAS proofreading checklist | 32 rules |
| `csas_pre_translation` | Roles and Responsibilities (includes the regional checklist) | 35 rules, plus 10 "Additional checks" switched off |
| `csas_final` | Roles and Responsibilities (post-translation, metadata, and accessibility) | 45 rules |
| `cleanup` | The old Format page options as a workflow | 4 passes |

### Screens

- **Staff Format page.** The user picks a workflow, ticks stages, fills in
  inputs, and uploads an optional second-language file. The page shows the
  report with an outcome banner. Downloads are the fixed document, the report,
  and a copy with findings as Word comments. Earlier runs can be reopened.
- **Author app** (`author_app.py`, its own URL). Authors upload a document,
  get the checklist report, and can download a corrected copy. Oversized
  documents can be shrunk. AI is off unless a setting allows it.
- **Settings → Formatting.** Covers workflows (edit, add rule, try rule, test on
  a document, history and restore, duplicate, and import a Word checklist),
  lists, templates, document layout, AI prompts, export and import, and general
  settings.
- **Translate page hooks.** These offer a format check before translating, and
  a two-language comparison after translating.

### Integrations

- **AI checks** use the `format` model task and three seeded prompts, and
  their cost is recorded.
- **DM Apps metadata** fills the report number, ISBN, catalogue number, and
  release date from a DM Apps document ID. It is written against a *proposed*
  contract and does nothing until `DMAPPS_METADATA_URL` is set.
  `scripts/dmapps_stub.py` stands in for the endpoint until it exists.

---

## 2. Still to do from the original plan

### Testing on real documents (most important)
- [ ] Run the secondary workflows on real submissions: some that were accepted and some that were returned. We have none yet (§O.2).
- [ ] Run the CSAS workflows on the ~20 real SAR/SRR pairs in the SharePoint archive.
- [x] Run the three AI prompts against the real model and tune them. *Done 2026-11-30 on the default `format` model, with 2 real RES documents, 7 copies of one with a planted fault each, the citation titles of 17 advisory reports, and 4 filled secondary templates. Every planted fault was found. On real documents it found a cover with no "and" before the last author (RES2024-049) and "Saumon Chinook" in a French citation title. Tuning: the author prompt now treats a symbol after a name (the joint-first-author asterisk) as a note, which removed a false alarm on every NCR copy; `title_page_issuing_first` now also reads the cover page, whose one address names the issuing establishment. `seed_prompts.py` now installs changed shipped wording as a new version when the live version is still the one the seed installed (author "seed"); a version saved by anyone else is left alone.*
- [ ] Get the other six secondary series templates (needed for the explanatory-page text).

### Known gaps in what's built
- [x] FSAR and FSRR are treated as SAR and SRR, and their templates aren't loaded. *Done 2026-11-30: they stay the SAR and SRR series (same cover header, ISSN, and citation), and a new `template` fact picks the FSAR or FSRR template when the document has a BASIS FOR ASSESSMENT heading (`csas_templates` list). The seed script loads all four templates, and the Templates screen offers them for upload. Facts gained two general options: `value` on a `pattern` fact, and `default` on any fact. No rule assumes the SAR or FSAR sections, so no checklist item changed. On the samples, every FSAR and FSRR (and SAR-AS2024-055, which uses the fisheries layout) picks the right template; four Translation Bureau files have a different cover header picture with either template.*
- [x] Some RES items are still manual tick boxes: authors and addresses. *Done 2026-11-30: roman numbering (`pt_roman`, `pt_roman_abstract`), and the foreword (`pt_foreword`) and "Published by" address, website, and email (new `pt_published_by`), compared with the stored template. Also 2026-11-30: `pt_address_breaks` is a check (`paragraph.address_breaks` on the cover page: a paragraph with a postal code must hold line breaks); it passes on both RES templates and both real RES documents. The rest stay tick boxes on purpose: `rc_author_spelling`, `rc_author_order`, and `rc_address_spelling` need someone who knows the authors, and `ad_region_address` needs the Region's address and email from DM Apps. The AI items cover the author format, commas, "and", address markers, and citation order.*
- [x] The running header's alignment (`ad_running_alignment`) and title (`pt_running_title`) are tick boxes. *Done 2026-11-30: a new `row` element (`row.left_then_right`) reads the header table's first and last cells, including alignment from the style. `pt_running_title` checks the header title is the cover title with words left out ("check this"; a new `shortened` setting on `values_equal`, and a `title_running` fact). A new item, `ad_running_same` (`running_headers_same`), compares the header of every section. On the real documents it found a typo, "Snow Crabe", in a translated header, and asks for a look at "WCVI Chinook".*
- [x] `ft_reference_order` in `csas_final` was a tick box. *Done 2026-11-30: it is the same "check this" order check as pre-translation, and two new items report a reference starting "MPO." in English or "DFO." in French.*
- [x] Superscripts were lost when text was read. *Done 2026-11-18 (step 4 below).*
- [x] Settings editor gaps: no control for `second_document`. You also can't create a list, change a list's columns, delete a workflow, move a rule to another stage, or edit a workflow's inputs and options on screen. For now these all go through export, edit, and import. *Workflow part done 2026-11-30: a "Boxes to fill in and run options" section sets the second document, the run options (fixes ticked, DM Apps, the return threshold, and image reduction), and the boxes the user fills in (add one for any value the layout reads from a box or for the DM Apps Process ID; label, help, stages, and text or choice). A rule can be moved to another stage. A workflow can be deleted (set aside, with its history and unpublished changes, and restored from "Restore a deleted workflow"), except while another workflow includes it. Lists part done 2026-11-30: a "New list" form creates a list with its first column, and a "Columns" section adds, renames, reorders, and deletes columns (text, choice, or yes/no). A column that a workflow or layout reads can't be deleted.*
- [x] The Document layout screen still edits method settings as JSON. *Done 2026-11-30: each method's settings are listed in `creating.LAYOUT_SETTINGS` and shown as boxes, like a rule's (parts and values to pick from, lists and their columns, texts one per line, page and section choices); patterns are under Advanced, with a structured-text box only for settings the form doesn't know. Every region and fact of the three seeded layouts draws in both languages and saves unchanged.*
- [x] Rules about headers, footers, and the explanatory page need wiring to the stored templates (`templates.derived`). *Done 2026-11-30: `matches_reference` takes a `template` setting (§K.7). The secondary explanatory page uses an uploaded series template before its list. Headers and footers are left out: their text differs in every document, and their pictures are already compared. "Mandatory sections" stays a tick box, because the templates' headings can't say which sections are mandatory.*
- [ ] Only the Technical Report templates are in hand for secondary, and the seed script does not load them. Upload each series' templates under Settings → Formatting → Templates once received; the explanatory page then compares against them.
- [ ] The curated CSAS style spec could move into `templates.derived` (§K.11). *Deferred 2026-12-01 to the roadmap's Template support item.*
- [x] The `Dockerfile` copies files that have moved and does not copy `schema.sql`. It needs fixing before either app is deployed. *Done 2026-11-30: one image runs either app (`APP=author_app.py` for the author app) and runs both seed scripts at start. The database is in `/app/db` (set by the new `DOCUMENT_TOOLS_DB`), so both apps can share one volume there.*
- [x] A new database has no glossary: `scripts/import_lexical_constraints.py` and its source files are not in the image. *Done 2026-11-30: both are in the image, and the script runs at every start with a new `--if-empty` flag, so it loads a new database only and never replaces glossary edits.*
- [x] The AI prompts still describe address markers as digits after a name, although the address items now send `<sup>` marks. Reword them when tuning on the real model. *Done 2026-11-30.*
- [ ] Remove the built-in Format page fallback once every deployment has run the seed script.

### DM Apps endpoint (Kevin)
- [ ] Build the endpoint in DM Apps and set its address and token in `.env`, as below.

The format checker's side is built against the proposed contract (`FORMAT_REVIEW_PLAN.md` Part II §3.1) and does nothing until the address is set. The lookup is by **document**, not process, because a process can hold several publications and the format review checklist says the numbers are in "the dmApps document record" (decided 1 December 2026). To do in DM Apps:

- Build `GET /api/documents/{document_id}/publication-metadata`, with a non-production address for testing. Return the document's own numbers, title, and posting date, and the lead region from its process.
- Make sure staff can see the document ID in DM Apps, since that is what they type into the Format page.
- Return the proposed fields, or update the `csas` layout's facts in Settings → Formatting → Document layout to match the names used.
- Use a service token (`Authorization: Token <token>`), or change the header in `src/dmapps.py`.
- If possible, add the lead region's mailing address and generic email in English and French. This would answer the regional addresses question in `FORMAT_OPEN_QUESTIONS.md`.
- If possible, add each series' `document_type` code and the ISSN for each language, so those can be checked too.

Then set `DMAPPS_METADATA_URL` and `DMAPPS_API_TOKEN` in `.env`.

### Waiting on others
- [x] Decisions in §O.3: the size prompt, fixes for authors, whether the regional checklist is on by default, a regional author app, author-run excerpts, and hosting. *Done 2026-12-01: every current default stays, and the author app is hosted as a second container. Fixes for authors and the regional author app went to the Science Publications team.*
- [ ] The Science Publications team to confirm fixes for authors, and say whether the regional copyedit checklist is offered on the author app.
- [ ] Whether the app's completed checklist can replace the signed Formatting Checklist.

---

## 3. The two new checklists

### 3.1 *How To Conduct Format Review of Documents* (revised)

**What it is.** This is a revised edition of the checklist that Part II of the
plan was first written against (the old copy is
`data/Templates2026/How To Conduct Format Review of Documents.docx`). It is
CSAS-only and has three parts. A short procedure covers the SharePoint task
list before and after translation. Appendix 1 is the pre-translation
checklist, Appendix 2 is the post-translation checklist, and Appendix 3 has
tips on importing styles and running Word's Accessibility Checker.

**What changed since the old version.** The changes are small:
- It stresses "compare to the appropriate template" throughout.
- "No comments or tracked changes" is now a pre-translation item.
- Blank table cells: "merge cells where appropriate".
- "No periods at end of *titles*" is now "*headings*".
- **New:** for SAR, FSAR, SRR, and FSRR, the meeting details in the mandatory
  Context paragraph must exactly match the posted meeting on the Science
  Advisory Schedule.
- It names FSAR and FSRR explicitly.

**What it means for us.** Because it was re-issued, it is **still current**. This
answers the open question in §B.3 and §O.2: the newer documents do *not*
replace it. So the "Additional checks" stage, seeded from it and switched off,
should come back on, and the items below should be added.

**How it maps onto what we have.** Most items are already in
`csas_pre_translation`, `csas_regional_copyedit`, or `csas_final`. The work is
to fill the gaps and switch the old items on.

| Format Review item | Today | To do |
|---|---|---|
| SharePoint task steps (pick task, set "In progress", comment, set "Ready for translation" or "PUB -3.1- Create ISAS Page") | Not in any workflow | Add as manual items in a "SharePoint task" stage at the start and end of each workflow |
| "Additional checks" stage (captions, numbering, punctuation, species italics, underline, font ≥ 7, mandatory sections, CSAS HTML links) | Switched off; 8 of 10 manual | Switch on and rename the stage. Automate where possible (see below) |
| DFO logo (cover) and Canada wordmark have no alt text | Manual, in `csas_final` accessibility only | `element_property` check, also run pre-translation |
| Recycling logo alt text | Manual | `element_property` check against `logo_alt_text` (list planned in §F, not seeded) |
| Species names italic, in the title and the citation | Manual (Additional) | AI check (needs a "which words are italic" fact; see note below) |
| Citation title matches the cover exactly | `csas_final` only | Also run in pre-translation |
| Publication year matches copyright year | Not covered | `values_equal` on `citation_year` and `copyright_year` |
| Source abbreviation matches the template (EN and FR) | Not covered as its own rule | `lookup_match` on `citation_series` (the column already exists) |
| RES citation pagination correct | Manual (`csas_final`) | Stays manual |
| Colophon: region mailing address and generic email | Not covered | Seed the planned `regions` list. Add a `lookup_match` against the lead region |
| ISSN matches, copyright year current | `csas_final` only | Also run in pre-translation |
| Heading capitalisation matches the heading style | Partly (H1 and H2 uppercase) | Extend `heading_structure` |
| Running header: region left-aligned, title right-aligned | Region matches; title is manual | Add an alignment property; automate "title matches or is a shortening of" (`values_equal` "contained in", §H.4) |
| Lists use template styles; no long inline enumerations | Not covered | `list_structure` style check; AI check for inline "(i) … (ii) …" lists |
| Underline only on hyperlinks | Manual (Additional) | New `element_property` on runs: underline outside a hyperlink |
| Tables are real tables, not images of tables | Not covered | Manual (or AI check on images with "Table N" captions) |
| Table font size ≥ 7 | Manual (Additional) | `element_property` on table text |
| Every table (except List of Participants) and figure has a caption | Check (Additional, off) | Switch on; add an exception for the List of Participants |
| Caption styles; sequential numbering; consistent "Table 1." / "Table 1:" punctuation | Manual (Additional) | `element_property` checks over captions (all deterministic) |
| Figure alt text is "Figure N" | `csas_final` only | Also run in pre-translation |
| References alphabetical | Manual (`csas_final`) | `order` (sorted) over the references region |
| Citation links use DOI handles or government or academic sites | Not covered | New `element_property` on links in References (domain list in a reference list) |
| CSAS links point to the HTML page, not the library PDF | Manual (Additional) | `element_property` using a pattern list |
| Meeting details match the Science Advisory Schedule (new) | Manual (pre-translation colophon stage) | Move to its own "Mandatory paragraph" item in both workflows. Later, check it against DM Apps or the schedule if a source exists |
| Appendix 3: import template styles | `run_pass` template styles | No change |
| Appendix 3: run Word's Accessibility Checker; fix all errors except the DFO logo and wordmark alt text | Not covered | Manual item at the end of each workflow |

**Note on italics.** The snapshot reads plain text today, so nothing can see
italics. Species-name checks need run formatting kept in the snapshot, and the
same change lets us check underlining and superscript address markers (§K.9).

**Decision needed:** should this checklist become **its own two workflows**
(`csas_format_review_pre`, `csas_format_review_post`) whose stages mirror its
appendices, so the report reads like the document the team uses? Or should its
items be **folded into** `csas_pre_translation` and `csas_final`?
*Recommendation: fold in.* It is the same sitting with the same files, so the
§B rule ("a workflow is one sitting") says one workflow. Two copies of the
same checks would also drift apart. Each folded-in rule could carry a small
"source" tag so the report can show which checklist an item comes from.

### 3.2 *How to Finalize PDFs*

**What it is.** A step-by-step Acrobat guide for CSAS publications (RES, SAR,
SR, and Proceedings). It covers converting from Word, a short "pre-finalizing"
check in Word, Acrobat's Accessibility Check, document properties, initial
view, bookmarks, page labels, and long sections on fixing the tag tree by hand
(tables, figures, captions, lists, footnotes as `<Reference>`, formulas,
fillable forms, and links). Most of it is how-to with screenshots, not
pass/fail items.

**What it means for us.** Today the app only reads Word files. This guide splits
into three parts.

**A. Things we can do in Word, before conversion (no new tooling).**
- [x] Add a "Before converting to PDF" stage to `csas_final`, using the
      guide's pre-finalizing list: track changes off and accepted, tables
      have header rows, figures on the same page as captions with no floating
      text, publication date, citations, and page numbers. These rules all
      exist already; copy them into the stage. *Done: the `before_pdf` stage.*
- [x] **Document properties by document type.** The guide states exactly what
      Title, Author, and Keywords must be. Author is the citation's authors for
      RES, and "Fisheries and Oceans Canada. Canadian Science Advisory
      Secretariat" (or the French) otherwise. Keywords are a fixed string per
      type and language. Add `pdf_author` and `keywords` columns to
      `csas_document_types`. Change the three "is set" checks to "matches",
      and add a **fix** that writes them into the Word properties, which
      Acrobat's PDFMaker carries into the PDF. This removes a copy-and-paste
      step from every publication. *Done in 9230f3a: `ac_title`, `ac_author`, and
      `ac_keywords`, each with a fix, in the "Accessibility in Word" stage.*
- [x] Add **Proceedings** (PRO / CR) to `csas_document_types`. It appears here
      but is not in the list, and it gets roman page labels like RES.
      *Done 2026-11-30 as key `pro`. The author and keywords come from the
      guide, and the citation series from the code. Only `pt_roman` was
      extended to Proceedings; every other RES-only rule still leaves them out.*
- [ ] **To confirm with the team:** Proceedings may be deprecated, or only
      no longer published or tracked by CSAS. The Proceedings series name in
      the cover header ("Proceedings Series" / "Série des comptes rendus"),
      the ISSNs (1701-1280 / 1701-1299), and the catalogue prefix (Fs70-4) are
      unverified. Check them against a real Proceedings document, and decide
      which other RES-only rules (foreword, "Published by", explanatory page)
      should apply.
- [x] Replace the 11 existing PDF tick boxes in `csas_final` with the
      guide's wording. Add the items they are missing: Accessibility Check
      settings and the known false alarms, Page Layout "Single Page
      Continuous", bookmarks expanded with any "Word Bookmarks" section
      deleted, page labels in roman numerals for RES and Proceedings, top tag
      `<Sect>` changed to `<Document>`, SAR first-page layout table retagged,
      footnote superscripts as `<Reference>`, link tags, and fillable forms.
      Put the long how-to text in help text, or link to the guide on SharePoint.
      *Done: the `accessibility_pdf` stage, with the how-to in help text.*
- [ ] **Conflict to resolve:** the seed says *Magnification 100%*, but this
      guide says *Fit Width*. Confirm with the team which is right.

**B. Optional: checking the PDF itself (needs a new dependency, so discuss first).**
With a PDF library such as `pikepdf` or `pypdf`, a "Check the PDF" stage could
read an uploaded PDF and **check**, or in some cases **fix**, the
mechanical settings: Title, Author, Keywords, language, initial view (pages
pane, page layout, magnification, show document title), bookmarks expanded,
no "Word Bookmarks", page labels, the top tag is `<Document>`, figures have
alt text, captions are nested under figures, no empty top-level `<P>` tags,
and table header cells have a scope. Fixing these would take most of the
clicking out of the guide's first half. Restructuring tags (layout tables,
footnotes, forms, and reading order) stays manual.

This means adding a PDF upload, a PDF snapshot, and PDF versions of
`document_property` and `set_property`. It is a step of its own, roughly the
size of the CSAS step. It is also useful for the secondary "Submitting to the
DFO Library" stage, where Foxit is used.

**C. Reference only.** The Tips section (Reading Order tool, Paths and Spans,
keyboard navigation, and finding tags) goes in help text, or in a link to the
guide. It does not become rules.

**Do not use "Import a checklist" on this guide as-is.** It would turn every
step into a manual item, about 150 of them. Pick the roughly 25 real
pass/fail items by hand, as above.

---

## 4. Suggested order

1. **Quick wins in the seed files (no code):** switch on "Additional checks",
   add the SharePoint task items, Word Accessibility Checker, mandatory
   paragraph, and "Before converting to PDF" items, update the PDF tick boxes
   from the Finalize guide, and add Proceedings to `csas_document_types`.
   Re-run the seed tests.
   *Done 2026-11-17, except Proceedings (see below).* In `csas.json`:
   - `csas_pre_translation` (35 → 55 items): new "SharePoint task" and
     "Before you finish" stages (Word Accessibility Checker, task status). The
     meeting-details item moved to its own "Mandatory paragraph" stage. The
     "Additional checks" stage is now "Format review checklist", on by
     default, with 16 more items. Four of them are automatic checks reusing
     existing rules (citation title, ISSN, copyright year, and figure alt
     text); the rest are manual.
   - `csas_final` (45 → 78 items): task start and finish, the pre-translation
     reminder, and the meeting details added to post-translation; expected
     posting date added to metadata; Word Accessibility Checker added. There is
     a new "Before converting to PDF" stage, off by default because the guide
     uses it before re-converting. The PDF stage has 25 items following the
     Finalize guide, and all 11 old item keys are kept.
   - **Not done: Proceedings.** Adding it needs its series line, ISSN (both
     languages), citation abbreviation, catalogue prefix, and a template. None
     of these are in hand, and guessing an ISSN would make the check wrong.
   - **Not changed: magnification.** It still says 100%, until the team
     confirms 100% or Fit Width.
2. **Small code additions to existing rule types:** caption numbering,
   punctuation, and style checks; the alignment property; the
   underline-outside-link and table-font-size checks; heading capitalisation;
   checks on reference links; and the sorted references check. Then seed the
   `regions` and `logo_alt_text` lists and automate the colophon address,
   email, and logo alt-text items.
   *Done 2026-11-17, except the alignment property and the `regions` list.*
   - **New `element_property` checks:** `table.font_at_least_7`,
     `caption.uses_style`, `caption.in_sequence`,
     `caption.punctuation_consistent`, `paragraph.underline_only_links`,
     `link.doi_or_institution`, `link.csas_html_page`, `picture.no_alt_text`,
     and `picture.alt_text_is` (which uses a new optional "Expected text"
     setting). `heading_structure` gained "typed capitals match the style",
     and `order` gained "paragraphs of a part are in alphabetical order".
     Tests are in `tests/test_formatting_review_checks.py`.
   - **Seed:** 11 Format Review items and 2 Word-accessibility items moved from
     tick boxes to checks. The logo and recycling items were each split into
     two rules (header and footer, or English and French). Reference order
     and reference links are reported as "check this".
   - **No `logo_alt_text` list.** The recycling text is two words per language
     and sits in the rule's setting instead.
   - **Not done: the `regions` list.** No source has the regional mailing
     addresses and generic emails. The colophon address item stays a tick
     box until the team supplies them.
   - **Not done: alignment and the running-header title.** The running header
     is a table, and judging cell alignment needs a new kind of element. This
     is left for later.
   - **Found on the templates:** the FSAR flag signatures carry
     AI-generated alt text. Some FSAR and FSRR reference links are wrapped
     by Outlook Safe Links. A few French templates have a stray ")" or "."
     styled as a hyperlink. And SRR's Heading 2 style is not in capitals,
     although the existing `pt_uppercase` check expects levels 1 and 2 in
     capitals.
3. **Document properties by type:** add the columns to the list, change the
   checks to "matches", and add a "set properties" fix.
   *Done 2026-11-18.*
   - **List:** `csas_document_types` has two new columns, `pdf_author` and
     `keywords`, filled in from the Finalize guide. For RES the author is
     `{citation_authors}`, a new fact that reads the authors from the
     citation.
   - **Code:** `document_property` gained "title / author / keywords
     matches", with the expected value taken from text or from a list row.
     A new fix, `set_document_property`, writes the value into the Word
     properties. "a;b" and "a; b" count as the same, so the templates' own
     keywords are not rewritten.
   - **Seed:** in `csas_final` → "Accessibility in Word", each of title,
     author, and keywords is now a fix followed by a "matches" check (the old
     keys are kept for the checks). The title comes from the citation. The
     PDF item now only asks to confirm the values came through.
   - **Tried on the FSAR samples:** all three are set correctly in English
     and French.
   - **Proceedings** still has no row, so a PRO/CR document gets "no entry
     in the list" until step 1's missing data arrives.
4. **Run formatting in the snapshot** (italics, underline, and superscript),
   then add the species-name and address-marker checks.
   *Done 2026-11-18.*
   - **Snapshot:** `snapshot.text_pieces` gives a paragraph's text with the
     run each piece comes from, so `elements.character_formatting` can say
     whether any character of `Block.text` is italic, underlined, or
     superscript (from the text, its character style, or its paragraph
     style). `elements.marked_text` writes the text with `<i>` and `<sup>`
     marks.
   - **Species names (`species.italic`):** the check learns the names the
     document puts in italics at least once (a whole italic stretch that is
     a genus and species), adds the genus alone and its short form
     ("C. finmarchicus"), and reports each place one of them is not in
     italics. A name that is never in italics is not found; that limit is in
     the item's help text. In `csas_pre_translation` it replaces the tick
     box and reports "check this". The "in parentheses or separated by
     commas" half stays a tick box (`ad_species_parentheses`).
   - **Address markers (`paragraph.markers_superscript`):** digits or an
     asterisk right after an author's name, or at the start of an address,
     must be superscript. Postal codes are left alone. A new region,
     `cover_authors` (the "Cover: Author" and "Cover: Address" paragraphs),
     holds them, and `csas_regional_copyedit` checks it for RES.
   - **AI items:** `ai_check` has a new "show formatting" setting that
     sends the text with `<i>` and `<sup>` marks. It is on for the four
     address items (CSAS regional and secondary author), so the model sees
     real superscripts instead of a digit after a name.
   - **Tried on real documents:** on the RES sample and the eight FSARs,
     most findings are species names that are not in italics in the
     citation or the translated citation, which is what the Format Review
     item is about. The others are genus names such as "Calanus spp." and
     "Sebastes species". The RES cover's markers are all superscript, and
     the check passes.
5. **Test everything on real CSAS pairs and real secondary submissions.**
   This should happen before any of the above goes to users, and in practice
   alongside steps 1 to 4.
   *First pass done 2026-11-18, on CSAS documents only.*
   - **What was run:** the three CSAS workflows, with and without fixes, on
     25 real documents: 11 FSAR/FSRR originals with their Translation
     Bureau translations (the pair given as the second document), one 2024
     SAR, and two RES. The AI items ran as tick boxes (no model).
   - **No errors:** no rule crashed or was left incomplete, and every fix
     ran. After the fixes, the title, author, keywords, and alt-text checks
     pass on all 25.
   - **Fixed (false alarms found on the real files):**
     - *Citation facts* picked up a reference when the colophon shared a page
       with the references (the translations lost their page breaks).
       `paragraph_with_style` facts now take an `after` label, and the
       citation facts read from "Correct citation for this publication:"
       on. This alone cleared about 30 wrong results across five rules.
     - *Caption numbering* misread appendix numbers such as "A2.1"; it now
       counts within "A2", and a sub-numbered appendix may start at ".0".
     - *Figure alt text* wanted "Figure 1." and rejected "Figure 1", which
       is what every sample uses (and what the new guide says). Both pass
       now (129 false alarms).
     - *Reference order* now follows the CSAS rule: same first author, then
       one author, two authors (by the second surname), three or more (by
       year). Captions and table cells after the references are skipped.
     - *Page numbering* of the colophon: with no page break before it, the
       page cannot be known. That is now "check this" with its own message,
       not "page number hidden".
     - `hdl.handle.net` counts as a trusted link, like `doi.org`.
   - **Real problems it found** (a sample, to show the team): a "DRAFT"
     watermark in 8 files; "Science Response *Report*" in a translated cover
     header, so the document type is not recognised; a translated title
     that differs from the original's ("Stock Status" vs "Stock
     Assessment"); "DFO Can. Sci. Resp." missing "Advis. Sec. Sci." in an
     English citation; the English DFO signature left in French
     translations; Table 4 followed by Table 6; species names not in
     italics in the citation or the translated citation in nearly every
     FSAR; a `file:///C:/Users/…` link in the references; a cover header
     region without "Region" ("Newfoundland and Labrador"); references
     out of order.
   - **Expected, not problems:** the copyright year fails on all of them
     because they were published before 2026; the old 2024 documents lack
     the Open Government Licence line.
   - **Still to do:**
     - Secondary submissions: none are in the repository. Ask the team for
       some.
     - The AI items, with the model on.
     - A look by the format reviewers at the "check this" findings (table
       width, tables without captions, and reference links).
   - **Lists (2026-11-30).** `ad_list_styles` is now a check: list items
     must use List Bullet or List Number (levels 1 to 3), and a bullet typed
     at the start of a paragraph is reported. A new item,
     `ad_inline_enumerations`, reports "(i) … (ii) … (iii)" (or a, b, c, or
     1, 2, 3) in running text as "check this"; captions are skipped, because
     they name figure panels that way. Both are new `list_structure`
     settings. They raised nothing on the templates or the 25 real documents.
6. **Decide on PDF support** (§3.2 B). If yes, build it as its own step.
   *Brief for the team written 2026-11-18. Nothing is built or installed.*

   **Where things stand.** Since step 3, the Word file carries the Title,
   Author, and Keywords that PDFMaker copies into the PDF, and the Word
   language carries through as the PDF language. Everything else in the
   Finalize guide is done in Acrobat and is a tick box in `csas_final`
   (25 items). No PDF library is installed, and the repository has no CSAS
   PDFs to try one on.

   **Three options.**

   | Option | What the user does | What it costs |
   |---|---|---|
   | **A. Stay Word-only** | As now: the PDF items stay tick boxes | Nothing |
   | **B. Check the PDF** | Uploads the finished PDF beside the Word file; about 10 PDF items become automatic checks | One new library; the file is only read, so there is no risk to it |
   | **C. Check and fix the PDF** | As B, and downloads a PDF with the settings below already made; the tag work is still done in Acrobat | As B, plus testing that Acrobat's Accessibility Check still passes on the saved file |

   **What a library can and cannot do, item by item.**

   | Finalize guide item | Check | Fix |
   |---|---|---|
   | Title, Author, and Keywords (document info and XMP) | Yes | Yes |
   | Document language | Yes | Yes |
   | Initial view: bookmarks panel and page, single page continuous, magnification, show document title | Yes | Yes |
   | Bookmarks expanded; no "Word Bookmarks" entry | Yes | Yes |
   | Page labels in roman numerals for RES and Proceedings front matter | Yes | Yes, if the number of roman pages is known (from the Word sections) |
   | Top tag is `<Document>`, not `<Sect>` | Yes | Yes |
   | Figures have alt text | Yes | No: leave to the person |
   | Captions nested under their figures; no empty top-level `<P>` | Yes | No |
   | Table header cells have their scope set to Column | Yes | Possible later, for the first row only |
   | SAR first-page layout table, footnote `<Reference>` tags, link tags, forms, and reading order | No | No: stays manual |

   **Library.** `pikepdf` is the recommendation. It is built on qpdf,
   installs as a ready-made wheel on Windows and Linux (so the Dockerfile
   needs no change beyond `uv`), and saves a PDF without disturbing its tag
   tree. Its licence is MPL-2.0. `pypdf` is pure Python and BSD-licensed,
   and it is enough for reading, but it is less safe for rewriting tagged
   PDFs. Either needs whatever software approval the department requires.

   **Size of the work.** About the size of steps 2 and 3 together:
   - a PDF upload beside the Word file (as the second document is now);
   - a PDF reader module, like `elements.py`;
   - a `pdf_property` check and a `set_pdf_property` fix;
   - the seed changes that turn the tick boxes into checks;
   - labels and tests.

   It would also serve "Submitting to the DFO Library" in the secondary
   workflow, where Foxit is used.

   **Recommendation.** Start with B, check only. It removes the most
   error-prone part of the guide (settings that are easy to miss and slow to
   verify) with no risk to the file. Add C for the document-level settings
   once a few fixed PDFs have passed Acrobat's checker. Keep the tag work
   manual.

   **What we need from the team:**
   - A, B, or C.
   - Approval for the new library, if needed.
   - Three to five finished PDFs of each type, ideally before and after the
     Acrobat work, to build and test against.
   - The magnification answer (100% or Fit Width), which the check needs.

## 5. Questions for the team

- Is the revised *Format Review* checklist used alongside *Roles and
  Responsibilities*, or does one replace the other for some steps? Are both
  owned by the same team?
- Fold the Format Review items into the existing CSAS workflows, or keep them
  as separate workflows? (The recommendation above is to fold them in.)
- PDF magnification: 100% or Fit Width?
- Should the app check or fix the PDF itself, or stay Word-only with PDF tick
  boxes?
- Is there a machine-readable source for the Science Advisory Schedule, for
  checking the mandatory paragraph?
- Should FSAR and FSRR get their own rows in the list and their own templates? *Answered 2026-11-30: their own templates, but not their own rows; they are the same series.*
- Figure alt text: "Figure 1" (the new Format Review guide, and every
  published sample) or "Figure 1." (the older checklist)? Both are accepted
  for now; the fix writes "Figure 1.".
- Can we have a few real secondary submissions (technical reports and
  manuscript reports), and a couple of finished RES and SAR pairs that went
  through format review, to test on?
