# Formatting Pipelines — Implementation Plan

*Part I rewritten 2026-11-13, after the four real checklists arrived in
`docs/TODO/formatting_checklists/`.*

**How to read this file.** Part I (§A to §P) is the current plan and is
self-contained. Part II is the earlier draft (old §0 to §12), written against
the superseded *"How To Conduct Format Review of Documents"* checklist before
the real process documents existed. Part II is kept because its analysis of
risks, the DM Apps contract, and the report layout still holds, and Part I
points into it rather than repeating it. **Where the two disagree, Part I
wins.** §P lists what changed.

---

# Part I — Current plan

## A. Summary

Four things are being built:

1. **Formatting workflows as data.** Each checklist becomes a workflow stored
   in the database: an ordered list of **stages**, each an ordered list of
   **rules**. The whole workflow runs by default; any stage can be run alone.
2. **A small library of generic rule types in code.** A rule in the database
   says *where to look*, *what to expect*, and *what to tell the user*. Code
   only supplies the general-purpose helpers ("this region contains this
   text", "these two values match", "this page is numbered in roman
   numerals"). Most new rules, and whole new workflows, need no code.
3. **A Settings area for non-technical maintainers** to edit, test, publish,
   restore, duplicate, export, and create workflows, lookup lists, and
   templates. Every save is a version; any version, including the original
   shipped one, can be restored with one click.
4. **A separate, stripped-down author app** at its own URL, with one job: run
   an author-facing workflow on an uploaded document. It ships with the EOS
   Secondary Publications formatting checklist as its only workflow.

**Decisions made in this plan** (each is argued in its section):

| Decision | Choice | Section |
|---|---|---|
| Unit the user picks | Workflow, with stage checkboxes all ticked by default | §C, §I |
| Where CSAS splits | Three workflows, split where the document leaves the app or the inputs change | §B |
| Storage of a workflow | One versioned JSON definition per save (append-only, like `prompts`), not rows in `workflow_steps` | §E |
| Values that change (ISSN, boilerplate, addresses) | Generic reference lists in the database, never typed into rules | §C, §E |
| Word templates | Uploaded and stored in the database (reverses Part II §6) | §E |
| User-defined deterministic rules | Allowed through parameterised rule types (reverses Part II §12.12) | §D |
| Author app | Second Streamlit entry point in the same repo, same database | §J |
| What ships first | Secondary Publications and the author app; CSAS second | §N |

---

## B. The four source documents and the workflows they become

| Source document | Written for | Becomes |
|---|---|---|
| *Formatting Checklist for EOS Secondary Scientific and Technical Publications* | Authors (they sign and submit it) | `secondary_author` |
| *How-To Guide for Processing EOS Secondary Scientific and Technical Publications* | Science Publications | `secondary_processing` |
| *Regional CSAS Office Proofreading and Copyediting Checklist* | Regional CSAS offices | `csas_regional_copyedit` |
| *Science Publications New Delivery Model Roles and Responsibilities* | Science Publications | `csas_pre_translation` and `csas_final` |

The two publication types never share a workflow. Within each, the split into
workflows and stages follows one rule: **a workflow is one sitting with the
document; a stage is one task within that sitting.** A new workflow starts
only where the document leaves the app (translation, DataCite, the author) or
where the required inputs change (a second-language file appears).

### B.1 Secondary Publications

**`secondary_author`** (audience: authors and staff). Stages mirror the
checklist's own headings, so the report reads as the checklist the author
already has to sign:

1. Cover page
2. Explanatory material page
3. Title page
4. Colophon page
5. Table of contents *(skipped automatically when the document has none)*
6. List of tables and list of figures *(same)*
7. Abstract and résumé
8. Report content

**`secondary_processing`** (audience: staff). Stages follow the How-To guide:

1. **Receiving the submission.** Mostly manual items (package complete,
   Outlook flags, SharePoint tasking). The app helps with a *copy sheet*: the
   title, first author, region, series, report number, and suggested folder
   name (`Doe 2026 - 1234`) pulled from the document, ready to paste into the
   SharePoint form.
2. **Format review.** Runs `secondary_author` by reference (an `include`
   rule, §D), so the team reviews against exactly what authors were asked to
   do. Adds the guide's outcome rule: 3 or more formatting errors means
   return to the author with the *"Formatting or Metadata Corrections
   Required"* email template. The seven essential metadata items (title,
   authors, series title, citation, publication numbers, publication year,
   copyright year) are marked `essential`, and any failure among them is
   called out at the top of the report.
3. **DOI.** Required for two series (a column in the series list). Creating
   the DOI in DataCite Fabrica stays manual. The app checks the DOI's shape
   and inserts it in the four required places.
4. **Submitting to the DFO Library.** Manual items (Foxit PDF, blank-page
   check, email, SharePoint status).

### B.2 CSAS publications

**`csas_regional_copyedit`** (audience: staff for now; a candidate for the
author app later). Stages: General, Title, Authors, Addresses, Citation, Body,
Tables, Figures, References.

**`csas_pre_translation`** (audience: staff). Stages:

1. Regional checklist *(includes `csas_regional_copyedit`; optional)*
2. General (security watermark)
3. Cover page (header and footer)
4. Running headers and footers
5. Address and colophon
6. Table of contents and navigation
7. Pagination
8. Body clean-up

**`csas_final`** (audience: staff). Run after translation. Stages:

1. **Post-translation formatting.** Needs both language files; the stage is
   disabled with an explanation when only one is uploaded.
2. **Metadata.** Needs the publication numbers (typed in, or from DM Apps
   when that exists).
3. **Accessibility in Word.** Document properties and alt text.
4. **Accessibility in the PDF.** Manual items (Acrobat initial view, tags,
   reading order).

Why three and not five: the Roles and Responsibilities document names four
processes, but post-translation formatting, metadata, and accessibility are
done on the same files in the same sitting, so they are stages of one
workflow that can each be run alone. Splitting them into separate workflows
would make the default ("run everything") impossible to offer.

### B.3 Items from the superseded checklist

Part II §1.1 triaged the older *How To Conduct Format Review* checklist. About
a dozen of its items are in none of the four new documents (table font size
of at least 7, every table and figure has a caption, sequential numbering,
consistent caption punctuation, caption styles, CSAS links to HTML pages,
species names in italics, underline only on hyperlinks, mandatory sections).
The rule types in §D cover them. They are seeded as a final **"Additional
checks"** stage in `csas_pre_translation`, switched off by default, until the
team says whether the new documents replace the old checklist (§O).

---

## C. Concepts

Seven nouns. The Settings screens use the same words.

| Concept | What it is | Example |
|---|---|---|
| **Publication type** | A family of documents with a shared layout. Owns the definitions of regions and facts, and its templates and lookup lists. | `secondary`, `csas` |
| **Workflow** | What the user picks from the dropdown. Belongs to one publication type, has an audience (staff, author, or both), and lists its stages. | `secondary_author` |
| **Stage** | A named group of rules that can be run alone. | "Colophon page" |
| **Rule** | One checklist item: a rule type, its settings, and bilingual wording. | "The ISSN matches the series" |
| **Region** | A named part of a document that rules can point at. Defined per publication type. | cover page, colophon page, abstract, running header |
| **Fact** | A named value read from the document, typed in by the user, or fetched from a metadata source. | `series`, `report_number`, `title_cover`, `issn` |
| **Reference list** | An editable lookup table. Rules point at lists; they never contain the values. | the seven series with ISSN, catalogue number, and abbreviation |

Two more supporting things: **templates** (the Word files, stored so "matches
the template" has something to compare against) and **prompts** (the existing
`prompts` table, category `format`, for AI checks).

**Each rule has a mode**, which decides how the result is shown. These
replace buckets A to D of Part II §1 with words a reviewer would use:

| Mode | Meaning | Shown as |
|---|---|---|
| **Fix** | The app changes the document, and says what it changed. | Fixed: N items |
| **Check** | The app verifies deterministically and points at what it found. | Pass, or Problem found with locations |
| **AI check** | A model gives an opinion with quoted evidence. Never changes the document. | Check this |
| **Manual** | The app can't know. The user ticks a box. | Checkbox with help text |

The principle from Part II §1 is unchanged: **never use a model for what a
deterministic check can do, and when a deterministic rule is unsure, it
reports "Check this" instead of guessing.**

**Values live in reference lists, not in rules.** When the copyright
statement or an ISSN changes, a maintainer edits one row in a list; every
rule and workflow that points at it follows. This is also what keeps the
author checklist and the team's format review from drifting.

---

## D. The split between code and database

### D.1 What each side holds

| In the database (editable in Settings) | In code (needs a developer) |
|---|---|
| Workflows: stages, rules, order, wording, severity, which are optional | Rule types (§D.2) |
| Rule settings: which region, which fact, which list, expected text, tolerances | Region-finding methods (§D.3) |
| Publication types: region and fact definitions | Fact-extraction methods (§D.3) |
| Reference lists and their columns | The snapshot builder and the runner |
| Templates (Word files) and the text derived from them | The existing passes (`doc_formatter`, `doc_styler`, `doc_localizer`, `doc_finalizer`, `doc_shrinker`) |
| AI-check prompts | Metadata adapters (DM Apps) |
| App settings (maximum document size) | The Settings screens themselves |
| Every past version of all of the above | |

The test for "is this generic enough": a rule type must be usable by a
workflow that doesn't exist yet. `issn_matches_secondary_series` fails that
test; `lookup_match` passes it.

### D.2 Rule types

Each rule type is one function plus a description of its settings, registered
in a dict (the idiom of `MODELS` and `_PARAGRAPH_PASSES`):

```python
# src/formatting/rule_types.py
# key      — stable id stored in workflow definitions
# modes    — which of "fix" | "check" | "ai" | "manual" this type can run as
# settings — list of Setting(key, widget, required, default); drives the
#            Settings form, so a new rule type needs no new UI code
# needs    — subset of {"second_document", "template", "metadata", "network"}
# run      — callable(context, settings) -> RuleResult
RuleType = namedtuple("RuleType", ["key", "modes", "settings", "needs", "run"])

RULE_TYPES = {
    "lookup_match": RuleType(
        "lookup_match", ("check",),
        [
            Setting("value", "fact", True, None),
            Setting("list", "reference_list", True, None),
            Setting("where", "column_matches", True, None),
            Setting("column", "list_column", True, None),
        ],
        set(), check_lookup_match,
    ),
    # ...
}
```

The starting library. Twenty-five types cover all four checklists:

| Rule type | What it does | Checklist examples |
|---|---|---|
| **Text and values** | | |
| `text_present` | A region contains given text (typed in, or from a reference list; may contain facts such as `{report_number}`) | Copyright and Open Government Licence statements; report number beside the series title |
| `text_absent` | A region or fact does not contain given text or pattern | No "&" in the title; no initials in author names; "resume" without accents |
| `matches_reference` | A region's text matches a template region or a reference text, ignoring named variable parts | Explanatory material page; cover page; RES foreword |
| `values_equal` | Two or more facts are equal after tidying (spacing, case, punctuation options) | Title on cover, title page, and citation; citation repeated under the abstract |
| `value_is` | A fact equals an expected value, matches a format, or falls in a range | Copyright year is the current year; DOI shape; ISBN check digit |
| `lookup_match` | A fact equals a column of the matching reference-list row | ISSN, catalogue number, and abbreviation match the series |
| **Structure** | | |
| `region_present` | A region exists, optionally on its own page | Colophon is its own page; mandatory pages |
| `order` | Regions or facts appear in a given order | Title page order; abstract before résumé in English reports |
| `page_numbering` | A region's page numbers are hidden, roman, or arabic, start at a value, or continue from the previous region | No number on the cover; "ii" on the colophon; content starts at 1 |
| `word_count` | A region's word count is within a range | Abstract of about 200 words |
| `heading_structure` | Headings skip no levels, have no closing punctuation, are not empty, and are uppercase at given levels | Regional checklist Body; "no empty bookmarks" |
| `list_structure` | Lists skip no levels and don't mix bullets and numbers | Regional checklist Body |
| `toc` | Headings at given levels appear in the table of contents, and entries are links | "No headings missing"; "headings link to the text" |
| **Tables, figures, images, links** | | |
| `element_property` | Every element of a kind (table, figure, image, caption, hyperlink) has a property from a fixed vocabulary | Header rows repeat; wrapping "None"; figure is inline and a single image; caption above or below; no blank cells; link text is not a bare URL; alt text is "Figure N." |
| `image_matches` | An image in a region is the same as a stored template image, in a given order | Cover page graphics; flag signature; Canada wordmark |
| `document_property` | A document-level property holds | No comments or tracked changes; title, author, and keywords set; no watermark |
| **Two documents** | | |
| `cross_document` | A fact, region, or count is the same in the English and French files | Citations match; colophon unchanged by translation; different ISBN, same issue number |
| **Other** | | |
| `ai_check` | Sends chosen regions or facts and a prompt to the model; shows the verdict as "Check this" | Title case and sentence case; author name format; one address on the cover |
| `manual` | A checkbox with wording and help text | SharePoint and Outlook steps; anything not yet automated |
| `show_facts` | Displays chosen facts for copying | The SharePoint copy sheet |
| `include` | Runs another workflow's rules at this point (one level deep only) | Team format review runs the author checklist |
| **Fixes** | | |
| `run_pass` | Runs an existing whole-document pass | Clean-up, template styles, number localisation, finalise (which already flags fields for update) |
| `set_property` | Sets a property from the `element_property` vocabulary | Repeat header rows; set or clear alt text; keep caption with its figure |
| `replace_text` | Finds and replaces text within a region | "Resume" to "Résumé"; strip closing punctuation from headings |
| `insert_value` | Writes a fact at an anchor | DOI in four places; report number; ISBN; publication month and year |

Notes:
- `element_property` and `set_property` share one vocabulary of properties
  per element kind. Adding a property is a small code change; using one is a
  dropdown choice.
- Pattern matching (regular expressions) is available in the text rule types
  but sits behind an **Advanced** expander. The default choices are "contains",
  "is exactly", "starts with", and "ends with".
- `include` is the only form of sharing between workflows. It is explicit,
  visible as one line in the editor, and can't be nested. Part II §12.7's
  rejection of workflow inheritance stands.
- `manual` is the universal fallback. Any checklist item can be entered as
  manual today and upgraded to an automatic rule later without changing its
  place in the workflow. This is what makes a brand-new workflow possible
  with no developer.

### D.3 Regions and facts are data too

Rules say *"in the colophon page"* and *"the report number"*. What those mean
for a given publication type is defined in the database, using a handful of
methods supplied by code.

**Region methods** (built in step 2, in `src/formatting/methods.py`):
`first_page`, `page_containing` (text), `page_after` (another region),
`between_headings` (heading text, to the next thing that looks like a
heading), `after` (everything after the named regions),
`paragraphs_with_style`, `whole_document`. Still to come with the CSAS
layout: `header` and `footer` (first page or running).

**Fact methods** (built in step 2): `pattern` (first match in a region),
`line_after` and `line_before` (the lines next to a label such as "by"),
`table_row` (a row of the region's first table; the secondary cover page is a
table), `heading_text`, `paragraph_with_style`, `list_scan` (which row of a
reference list appears in a region; this is how the series is recognised),
`detected_language` (already in `doc_finalizer.detect_language`),
`user_input`, `metadata` (from an adapter), and `today`. Added in step 6:
`lookup` (the row of a reference list that matches facts defined earlier,
such as the series and language, and one column of it; unlike `list_scan` it
follows a series the user has corrected), and an optional `extract` pattern
on any fact that keeps part of what the method found (the first author from
the line of authors).

The secondary templates use no heading styles at all: every heading is a
centred, upper-case Normal paragraph. So a "heading" is recognised by a
heading style *or* by being a short upper-case line, and regions are matched
on heading text with accents and case ignored.

```json
{
  "regions": [
    {"key": "cover_page", "label": {"en": "Cover page", "fr": "Page couverture"},
     "method": "first_page"},
    {"key": "colophon_page", "label": {"en": "Colophon page", "fr": "Page colophon"},
     "method": "page_containing", "text": ["© His Majesty", "© Sa Majesté"]},
    {"key": "abstract", "label": {"en": "Abstract", "fr": "Abstract"},
     "method": "between_headings", "heading": ["ABSTRACT"]}
  ],
  "facts": [
    {"key": "series", "method": "list_scan", "region": "cover_page",
     "list": "secondary_series", "column": "series_name", "confirm": true},
    {"key": "issn", "method": "pattern", "region": "colophon_page",
     "pattern": "ISSN\\s+(\\d{4}-\\d{3}[\\dX])"},
    {"key": "current_year", "method": "today", "part": "year"}
  ]
}
```

A fact marked `confirm` is shown to the user before the run ("This looks like
a *Canadian Technical Report of Fisheries and Aquatic Sciences*, in English.
Is that right?"), because every later rule depends on it. A fact that can't
be found makes the rules that use it report "Check this: could not find the
report number on the cover page", never a pass and never a crash.

**"Pages" are an approximation.** Word files don't record where pages fall.
Front-matter pages are recognised by explicit page and section breaks, which
is reliable for cover, title, and colophon pages built from a template, and
unreliable past the front matter. Rules about the body use headings, not
pages. Anything that truly needs a rendered page count (the page count in the
citation, "the abstract and résumé fit on one page") stays manual. See §M.

---

## E. Database

Additive, applied by `_migrate()` as v6 to v7, following the existing
self-healing pattern in `src/repositories.py`.

```sql
-- Existing table, new columns. Proofreading workflows keep using
-- workflow_steps unchanged; formatting workflows keep their steps in
-- format_definitions.
ALTER TABLE workflows ADD COLUMN task TEXT NOT NULL DEFAULT 'proofread';  -- 'proofread' | 'format'
ALTER TABLE workflows ADD COLUMN audience TEXT NOT NULL DEFAULT 'staff';  -- 'staff' | 'author' | 'both'
ALTER TABLE workflows ADD COLUMN publication_type TEXT;
ALTER TABLE workflows ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 100;

CREATE TABLE IF NOT EXISTS publication_types (
    slug TEXT PRIMARY KEY,
    name_en TEXT NOT NULL,
    name_fr TEXT NOT NULL,
    deleted_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS reference_lists (
    slug TEXT PRIMARY KEY,
    name_en TEXT NOT NULL,
    name_fr TEXT NOT NULL,
    description TEXT,
    publication_type TEXT,            -- NULL = shared by all
    deleted_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- One append-only version history for everything a maintainer can edit:
-- a workflow's stages and rules, a publication type's regions and facts,
-- and a reference list's columns and rows. Same idea as prompts.
CREATE TABLE IF NOT EXISTS format_definitions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,               -- 'workflow' | 'publication_type' | 'reference_list'
    slug TEXT NOT NULL,
    version INTEGER NOT NULL,
    status TEXT NOT NULL,             -- 'draft' | 'published' | 'original' (a newer
                                      -- shipped version, stored but not yet published)
    is_original INTEGER NOT NULL DEFAULT 0,   -- the shipped version; never deleted
    body TEXT NOT NULL,               -- JSON, see §F
    author TEXT,
    note TEXT,                        -- "what changed", typed at publish time
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (kind, slug, version)
);

CREATE TABLE IF NOT EXISTS templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    publication_type TEXT NOT NULL,
    template_key TEXT NOT NULL,       -- series or document type, e.g. 'tech_fish', 'RES'
    language TEXT NOT NULL,           -- 'en' | 'fr'
    filename TEXT NOT NULL,
    docx BLOB NOT NULL,
    derived TEXT,                     -- JSON: region texts, image fingerprints, style spec
    active INTEGER NOT NULL DEFAULT 1,
    uploaded_by TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS format_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workflow_slug TEXT NOT NULL,
    workflow_version INTEGER NOT NULL,
    app TEXT NOT NULL,                -- 'staff' | 'author'
    stages TEXT NOT NULL,             -- comma-separated stage keys that ran
    document_name TEXT,
    results TEXT NOT NULL,            -- JSON: [{rule, status, findings, ticked}]
    usage_id TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
```

**Why one JSON definition per version instead of extending `workflow_steps`**
(the approach in Part II §12.5):

| | Versioned JSON definition (chosen) | Rows in `workflow_steps` |
|---|---|---|
| Restore an earlier version | Copy one row | Needs a parallel history table for every table involved |
| Restore the shipped original | Copy the `is_original` row; works with no access to the code | Re-run a seed script |
| Draft, test, publish | A `draft` row beside the `published` one; users keep running the published one | In-place edits are live immediately |
| Export, import, duplicate | Read or write one JSON document | Custom serialiser |
| "Which workflows use this list?" | Scan the published definitions (a few dozen rows) | A join |
| Consistency with the proofreader | Two storage shapes for workflows | One |

Restore and safe editing are the stated requirements, and the definitions are
small, so the JSON form wins. The cost is the last row: proofreading and
formatting workflows are stored differently. That is acceptable for now, and
if the proofreader ever needs history it can move onto `format_definitions`
with a new `kind`.

**Version rules.**
- The live version of anything is its highest `published` version.
- There is at most one `draft` per item. Saving overwrites the draft;
  publishing turns it into the next published version and asks for a note.
- Restoring version N creates a new draft that is a copy of N. Nothing is
  ever deleted, so a restore can itself be undone.
- `format_runs` records the workflow version, so an old report stays
  explainable after the workflow changes.

**`app_settings`** starts with one key, `max_document_mb` (code default 10
when the row is absent, the same fallback pattern as `TASK_DEFAULTS`).

**Templates in the database.** Part II §6 kept templates in a folder because
only a developer updated them. After hand-off, a maintainer must be able to
upload next year's templates, so they move into the `templates` table. On
upload the app derives and stores what the rules compare against: the text of
each region, a fingerprint of each image (for `image_matches`), and the list
of styles. The curated style spec in `data/format_specs/csas_publication.json`
stays a file for now, since it was hand-checked after derivation; moving it
into `templates.derived` is the last step of §N and depends on the automatic
derivation proving trustworthy.

**Two processes, one SQLite file.** The author app (§J) is a second process on
the same database. `_connect` should turn on write-ahead logging and a busy
timeout (`PRAGMA journal_mode = WAL`, `PRAGMA busy_timeout = 5000`). Writes
are rare (a run record, a Settings save), so this is enough.

---

## F. What a workflow definition looks like

The `body` of a `format_definitions` row of kind `workflow`. Maintainers never
see this JSON; the Settings editor reads and writes it (§K). It is shown here
because it is the contract between the editor, the seed files, and the runner.

```json
{
  "name": {"en": "Secondary publications: author formatting checklist",
           "fr": "Publications secondaires : liste de vérification de la mise en forme"},
  "description": {"en": "...", "fr": "..."},
  "second_document": "none",
  "inputs": [],
  "options": {"apply_fixes_default": true},
  "stages": [
    {
      "key": "colophon_page",
      "name": {"en": "Colophon page", "fr": "Page colophon"},
      "on_by_default": true,
      "skip_when_missing": null,
      "rules": [
        {
          "key": "issn_matches_series",
          "type": "lookup_match",
          "mode": "check",
          "title": {"en": "The ISSN matches the series", "fr": "L'ISSN correspond à la collection"},
          "help": {"en": "Each series has its own ISSN, and it differs between English and French.",
                   "fr": "..."},
          "severity": "problem",
          "essential": true,
          "applies_when": {},
          "settings": {
            "value": "issn",
            "list": "secondary_series",
            "where": {"series_name": "series", "language": "language"},
            "column": "issn"
          }
        },
        {
          "key": "isbn_unique",
          "type": "manual",
          "mode": "manual",
          "title": {"en": "The ISBN does not already exist in the DFO Library Catalogue", "fr": "..."},
          "help": {"en": "Search the ISBN in the DFO Library Catalogue.", "fr": "..."},
          "settings": {}
        }
      ]
    }
  ]
}
```

- `second_document` is `none`, `optional`, or `required`.
- `inputs` lists what to ask the user before the run (a DOI, a report number,
  a Process ID), each with a label, a widget type, and the fact it fills.
  As built: `{"key", "label", "help", "widget", "stages"}`. The input is
  shown only while one of its `stages` is ticked, and a layout fact with the
  method `user_input` and `"input": <key>` reads what was typed.
- `skip_without` on a rule names a fact, or several; the rule is left out of
  the report until all of them have a value. The rules that write the DOI
  use it, so they don't appear until a DOI is typed in. `skip_with` is the
  reverse: the rule is left out once any of its facts has a value. The tick
  box for the lead region uses it, so it goes when DM Apps supplies one.
- `applies_when` is a plain list of fact conditions, all of which must hold:
  `{"document_type": ["RES"]}`, `{"language": "en"}`. This covers the
  checklists' "for RES only", "for SAR/SR", and "in English reports". There is
  no nesting and no "or" between different facts. A rule that doesn't apply is
  left out of the report.
- `severity` is `problem` or `check_this`. `essential` marks the items the
  DFO Library needs to be exact.
- `skip_when_missing` names a region, or several; the stage is skipped with a
  note when the document has none of them (the optional table of contents,
  the lists of tables and figures). A rule can carry the same setting, in
  which case that one rule is left out of the report.
- Rule and stage `key`s are stable. They are what `format_runs` and the
  "3 or more errors" count refer to.

A reference list's `body`:

```json
{
  "columns": [
    {"key": "language", "label": {"en": "Language", "fr": "Langue"}, "type": "choice", "choices": ["en", "fr"]},
    {"key": "series_name", "label": {"en": "Series", "fr": "Collection"}, "type": "text"},
    {"key": "abbreviation", "label": {"en": "Abbreviation", "fr": "Abréviation"}, "type": "text"},
    {"key": "issn", "label": {"en": "ISSN", "fr": "ISSN"}, "type": "text"},
    {"key": "catalogue_number", "label": {"en": "Cat. No.", "fr": "No de cat."}, "type": "text"},
    {"key": "doi_required", "label": {"en": "DOI required", "fr": "DOI requis"}, "type": "yes_no"}
  ],
  "rows": [
    {"language": "en",
     "series_name": "Canadian Technical Reports of Fisheries and Aquatic Sciences",
     "abbreviation": "Can. Tech. Rep. Fish. Aquat. Sci.",
     "issn": "1488-5379",
     "catalogue_number": "Fs 97-6/{report_number}E",
     "doi_required": true}
  ]
}
```

**Seeded reference lists:** `secondary_series` (14 rows: 7 series in each
language), `secondary_statements` (copyright and licence text per language,
with `{year}`), `csas_series` (document types, ISSN, source abbreviations),
`csas_statements` (copyright, licence, foreword), `logo_alt_text`
(recycling logo wording; which logos must have none), `link_language_patterns`
(how English and French government URLs differ), and `regions` (name,
mailing address, generic email; replaces the table in Part II §8).

---

## G. The engine

```
src/formatting/
    definitions.py   load, validate, version, publish, restore (the repository)
    snapshot.py      parse the document once: regions, facts, headings, tables,
                     figures, captions, hyperlinks, sections, page numbering
    rule_types.py    RULE_TYPES and the rule functions
    methods.py       region and fact methods (§D.3)
    runner.py        run_workflow
    report.py        on-screen grouping and the downloadable report
```

```python
# status   — "pass" | "problem" | "check_this" | "fixed" | "manual" | "skipped"
# findings — list of Finding(location, excerpt, message)
RuleResult = namedtuple("RuleResult", ["status", "findings", "detail"])


def run_workflow(definition, publication_type, documents, inputs, stage_keys, apply_fixes):
    selected = [stage for stage in definition["stages"] if stage["key"] in stage_keys]
    document_bytes = documents["main"]
    results = []

    if apply_fixes:
        for stage, rule in rules_in(selected, mode="fix"):
            document_bytes, result = run_fix(rule, document_bytes, publication_type, inputs)
            results.append((stage, rule, result))

    context = build_context(document_bytes, documents.get("second"), publication_type, inputs)
    for stage, rule in rules_in(selected, mode=("check", "ai", "manual")):
        results.append((stage, rule, run_rule(rule, context)))

    return document_bytes, results
```

- **Fixes first, across all selected stages, then one snapshot, then
  everything else.** Checks always see the fixed document, and the document is
  parsed once for all the read-only rules (the "scan once" discipline of
  `translation_qa.scan_document_bytes`).
- **A rule never stops the run.** `run_rule` catches a failing rule and turns
  it into `skipped` with a plain reason. An unknown rule type, a missing list,
  a fact that wasn't found, or a need that can't be met (no second document,
  no network) are all `skipped` or `check_this`, never an error page.
- **Existing passes are reused, not rewritten.** `run_pass` wraps
  `format_document_bytes`, `apply_format_spec_bytes`, `localize_document_bytes`,
  and `finalize_document_bytes`, the same functions `pages/format.py` chains
  through `run_pipeline` today.
- **Header and footer rules** walk `ooxml.iter_header_footer_roots`.
- **AI checks** go through `helpers.chat_with` under a new `format` entry in
  `MODEL_TASKS`, record cost in `runs` like every other model call, and are
  skipped (not failed) when the content filter blocks them. Part II §7 lists
  the prompts; Part II §9 lists the limits.
- **Runs in a subprocess** for the same memory reasons as shrink and
  proofread (`subprocess_helpers`), with a `format_cli.py` beside the others.

The report layout, status wording, and "collapse passes, expand problems"
behaviour are as designed in Part II §5, grouped by stage.

---

## H. Triage of the four checklists

How each item is handled when first seeded. Similar items are grouped. Modes:
**Fix**, **Check**, **AI**, **Manual**. An item marked "Check, else Manual"
is automatic when its fact is found and falls back to a tick box.

### H.1 Formatting Checklist for EOS Secondary Publications (`secondary_author`)

| Stage | Item | Rule type | Mode |
|---|---|---|---|
| Cover | Matches the series' cover template | `matches_reference` (title, authors, address, year, and number are the variable parts) | Check |
| Cover | Both graphics match, primary language first | `image_matches` | Check |
| Cover | Full name of every author spelled out | `text_absent` (initials in `authors_cover`) | Check |
| Cover | Only one address, the issuing establishment | `ai_check` | AI |
| Cover | Year is the year of publication | `value_is` (`cover_year` is `current_year`), severity check_this | Check |
| Cover | Report number to the right of the series title | `text_present` | Check |
| Cover | No page number, not counted | `page_numbering` | Check |
| Explanatory | Correct template for the series; matches exactly | `matches_reference` (no variable parts) | Check |
| Explanatory | No page number, not counted | `page_numbering` | Check |
| Title page | Information in the required order | `order` | Check |
| Title page | Report number and title match the cover | `values_equal` | Check |
| Title page | No symbols in the title | `text_absent` | Check |
| Title page | Every author's full name | `text_absent` | Check |
| Title page | An address for each author; issuing establishment first | `ai_check` | AI |
| Title page | Page number optional, "i" if shown; all later pages numbered | `page_numbering` | Check |
| Colophon | Is its own page | `region_present` | Check |
| Colophon | Copyright, licence, and number lines exactly as given | `text_present` (from `secondary_statements`) | Check |
| Colophon | Copyright year is the current year | `value_is` | Check |
| Colophon | ISSN matches the series | `lookup_match` | Check |
| Colophon | Catalogue number matches the series and report number | `lookup_match` | Check |
| Colophon | ISBN is unique in the DFO Library Catalogue | `manual`, plus `value_is` (valid ISBN check digit) | Manual + Check |
| Colophon | English and French: different ISBN, same issue number | `cross_document` | Check, else Manual |
| Colophon | Citation: surname and initial, periods between authors, no "and" | `value_is` (pattern), `text_absent` | Check |
| Colophon | Citation: year is current; title matches cover and title page | `value_is`, `values_equal` | Check |
| Colophon | Citation: series abbreviation correct | `lookup_match` | Check |
| Colophon | Citation: report number followed by a colon | `value_is` (pattern) | Check |
| Colophon | Citation: page count matches the report | `manual` | Manual |
| Colophon | Page number "ii" | `page_numbering` | Check |
| Contents | Roman numerals from "iii" | `page_numbering` | Check |
| Contents | Page numbers are correct | `run_pass` finalise (fields update when opened in Word), plus `manual` | Fix + Manual |
| Contents | No headings missing; entries link to headings | `toc` | Check |
| Lists | Follow the table of contents; roman numerals continue | `order`, `page_numbering` | Check |
| Abstract | Roman numerals continue | `page_numbering` | Check |
| Abstract | "Résumé" has its accents | `replace_text` | Fix |
| Abstract | Abstract first in English reports, résumé first in French | `order` with `applies_when` | Check |
| Abstract | Citation repeated exactly, and not translated | `values_equal` | Check |
| Abstract | About 200 words each | `word_count` (150 to 250, severity check_this) | Check |
| Abstract | On separate pages if they don't fit on one | `manual` | Manual |
| Content | Follows the abstract and résumé; first page is "1" | `order`, `page_numbering` | Check |

About 45 checklist items: roughly 36 automatic checks, 2 fixes, 3 AI checks,
and 4 manual. This is the most deterministic of the four documents, which is
one reason it goes first (§N).

**As seeded in step 4** (`data/format_seeds/secondary.json`): 63 rules, of
which 50 are automatic checks, 1 is a fix, and 12 are manual. Where the seed
differs from the table above:

- **Manual for now, until their rule type exists:** the two cover graphics
  items (`image_matches`, step 9), the three address items (`ai_check`,
  step 10), and the two both-languages ISBN items (`cross_document`, step 9).
- **Cover matches the template** is a manual item plus a check that the cover
  names one of the seven series. The cover is a layout, and nearly all of its
  text is the author's own.
- **Explanatory page** is compared with the template text held in a new list,
  `secondary_explanatory_pages` (one row per series and report language).
  Only the Technical Report rows exist; the other six series report "check
  this" until their template text is added (§O.2).
- **Table of contents page numbers** is a manual item only. The finalise pass
  also sets the proofing language on every run, which is more than an author
  checking a document has asked for.
- **Citation checks** read four new facts (`citation_year`, `citation_title`,
  `citation_series`, `citation_report_number`) instead of patterns over the
  whole citation.
- **`secondary_statements`** has one row per language with a `copyright` and a
  `licence` column. The year is left out of the copyright text because it has
  its own rule.
- In the series list, the catalogue number is written
  `Fs 97-6/{report_number_cover}E-PDF`: the placeholder is the name of the
  fact it is filled from.

### H.2 How-To Guide for Processing (`secondary_processing`)

| Stage | Item | Rule type | Mode |
|---|---|---|---|
| Receiving | Word version supplied | Implicit (the upload is a `.docx`) | Check |
| Receiving | Publication numbers present | `text_present` | Check |
| Receiving | Signed MRF and signed checklist received | `manual` | Manual |
| Receiving | Outlook flag and tag; "Confirmation of Receipt" reply | `manual` | Manual |
| Receiving | SharePoint tasking fields and folder name | `show_facts` (copy sheet), plus `manual` | Manual, assisted |
| Format review | Go through the formatting checklist | `include` `secondary_author` | as §H.1 |
| Format review | 3 or more errors: return to the author | Workflow option `return_threshold` | Outcome banner |
| Format review | Essential metadata is exact | `essential` flag on the §H.1 rules | Outcome banner |
| Format review | Set SharePoint status to "2. For Final Review" | `manual` | Manual |
| DOI | Series requires a DOI | `lookup_match` (`doi_required`) | Check |
| DOI | Create the DOI in DataCite Fabrica | `manual` | Manual |
| DOI | DOI is well formed, with no trailing characters | `value_is` | Check |
| DOI | Paste the DOI in four places | `insert_value` (four anchors) | Fix |
| Library | Create and check the PDF; email the library; status updates | `manual` | Manual |

The outcome banner is the one piece of workflow-level logic: when the count of
`problem` results from the included checklist reaches `return_threshold`, the
report opens with "Return to author" and a ready-to-paste list of the
problems for the email. Otherwise it opens with "Ready for final review".

**As seeded in step 6** (`secondary_processing` in
`data/format_seeds/secondary.json`): 22 rules of its own (3 checks, 4 fixes,
14 manual items, and the include), plus the 63 of the author checklist.
Where the seed differs from the table above:

- **Three outcomes, not two.** Below the threshold, a problem in an
  `essential` item opens the report with "Not ready", because the guide says
  that information must be completely accurate. Only problems found by the
  included checklist are counted; "check this" results are not.
- **Publication numbers present** is an `order` check on the catalogue
  number, ISBN, and ISSN, reported as "check this".
- **The copy sheet is two items:** the SharePoint tasking (title, alternative
  text, first author, cover address for the Region, series, report number)
  and the submission folder (suggested name, `Greenan 2026 - 3245`). The
  Region itself is not read; the cover address is shown instead.
- **"Series requires a DOI"** is a `value_is` check that applies only when
  the series list says a DOI is required, and passes when the colophon page
  has a well-formed one.
- **The four `insert_value` rules** replace the template's `DOI` placeholder
  when it is still there, add the DOI otherwise, and never touch a different
  DOI that is already in place (reported as "check this"). A DOI that is not
  well formed is reported and not written.
- **Side-by-side comparison with the template** and the DOI's "DOI Not Found"
  browser check are added as manual items.
- **No sign-in details.** The DataCite Fabrica steps are a single manual
  item; a test fails if a seed file ever contains a password or username.

### H.3 Regional CSAS Office Checklist (`csas_regional_copyedit`)

| Stage | Item | Rule type | Mode |
|---|---|---|---|
| General | Latest template and styles used | `run_pass` template styles; `matches_reference` on style list | Fix + Check |
| General | No comments or tracked changes | `document_property` | Check |
| Title (RES) | Title case in English, sentence case in French | `ai_check` | AI |
| Authors (RES) | Names spelled correctly; ordered correctly | `manual` | Manual |
| Authors (RES) | Commas between co-authors; "and" or "et" before the last | `value_is` (pattern) | Check |
| Addresses (RES) | Spelled and ordered correctly | `manual` | Manual |
| Addresses (RES) | Numbered markers for shared addresses | `ai_check` | AI |
| Citation | Title case or sentence case | `ai_check` | AI |
| Citation (RES) | "Surname, I." format | `value_is` (pattern) | Check |
| Citation (RES) | Author order matches the cover | `values_equal` (surname sequence) | Check |
| Body | No closing punctuation on headings | `heading_structure`; `replace_text` | Check + Fix |
| Body | Heading levels and list levels not skipped; lists not mixed | `heading_structure`, `list_structure` | Check |
| Body | Hyperlinks work | `element_property` (link resolves; needs network; optional stage item) | Check |
| Body | URLs replaced with meaningful link text | `element_property` | Check |
| Tables | No blank cells | `element_property` | Check |
| Tables | Header rows repeat | `set_property` | Fix |
| Tables | Portrait for long tables, landscape for wide ones | `element_property` (table wider than the text area), severity check_this | Check |
| Tables | No layout tables | `element_property` (table without a caption), severity check_this | Check |
| Tables | Caption above | `element_property` | Check |
| Tables | Footnotes below the table, not in a row | `element_property` (last row merged across the table), severity check_this | Check |
| Tables | Text wrapping "None" | `set_property` | Fix |
| Figures | One image, no floating objects; multi-part figures combined | `element_property` | Check |
| Figures | In line with text | `element_property` | Check |
| Figures | Orientation suits the figure | `manual` | Manual |
| Figures | Caption below | `element_property` | Check |
| References | Hyperlinks work | `element_property` (optional) | Check |
| References | Link text need not be meaningful | The Body rule's region excludes References | n/a |
| References | Reference manager uses the CJFAS style | `manual` | Manual |

### H.4 Roles and Responsibilities (`csas_pre_translation`, `csas_final`)

| Stage | Item | Rule type | Mode |
|---|---|---|---|
| **Pre-translation** | | | |
| General | Remove the security watermark | `document_property` (detect); `manual` (remove through Word's Sensitivity menu) | Check + Manual |
| Cover | Flag signature top left, document language first | `image_matches` | Check |
| Cover | Lead region matches the CSAS App | `value_is` (against metadata or a typed input) | Check, else Manual |
| Cover | Series line and report number placeholder, right-aligned | `text_present`, `element_property` (alignment) | Check |
| Cover | Canada wordmark left; month and year placeholder right | `image_matches`, `text_present` | Check |
| Cover | Cover (and RES explanatory page) not numbered | `page_numbering` | Check |
| Headers | Region, title, and year match the cover (SAR/SR) | `values_equal` (title may be shortened: "contained in") | Check |
| Headers | Border matches the template (RES) | `element_property` | Check |
| Footers | Numbered from 2 (SAR/SR); roman front matter, Introduction is 1 (RES) | `page_numbering` | Check |
| Address | Line breaks at the end of address lines (RES) | `element_property` | Check |
| Colophon | Foreword matches the template (RES) | `matches_reference` | Check |
| Colophon | Meeting title matches the CSAS schedule (SAR/SR) | `value_is` (against metadata) | Check, else Manual |
| Contents | Heading 1 to 3 present in the table of contents | `toc` | Check |
| Contents | No empty bookmarks | `heading_structure` | Check |
| Contents | Heading 1 and 2 uppercase | `heading_structure` | Check |
| Pagination | Page numbers correct after section breaks | `page_numbering` (no unexpected restarts) | Check |
| Body | Delete extra spaces, tabs, and paragraph breaks | `run_pass` clean-up (extended) | Fix |
| **Post-translation** | | | |
| Citations | Match across the two documents; translated title matches its cover | `cross_document`, `values_equal` | Check |
| Colophon | Unchanged by translation | `matches_reference` per language | Check |
| Contents | Update all fields in both documents | `run_pass` finalise, plus `manual` | Fix + Manual |
| Figures, tables | On the same page as their captions | `set_property` (keep with next) | Fix |
| Figures | Translated figures have no floating text | `element_property` | Check |
| Hyperlinks | CSAS and Government of Canada links point to the document's language | `element_property` (using `link_language_patterns`) | Check |
| References | Alphabetical, with DFO or MPO in the right place | `order` (sorted) | Check |
| **Metadata** | | | |
| Cover | Report number in the header; month and year in the footer | `insert_value` | Fix, else Manual |
| Colophon | Copyright and licence statements match; year current | `text_present`, `value_is` | Check |
| Colophon | ISSN matches (differs by language) | `lookup_match` | Check |
| Colophon | Insert ISBN and catalogue number | `insert_value` | Fix, else Manual |
| Citation | Report number placed correctly for the document type | `insert_value`, `value_is` | Fix + Check |
| Citation | Page count matches the document (RES) | `manual` | Manual |
| **Accessibility** | | | |
| Word | Title, author, and keywords set | `document_property` | Check |
| Word | Figure alt text is "Figure N." | `element_property`; `set_property` from the caption | Check + Fix |
| Word | Recycling logo alt text; no alt text on the flag signature and wordmark | `set_property` | Fix |
| PDF | Initial view, magnification, language, bookmarks, pages pane, tags | `manual` (about 10 items) | Manual |

The metadata rules use typed inputs until the DM Apps endpoint exists, then
the same facts are filled from it. The contract, the verify-before-insert
safeguard, and the fallback to manual are in Part II §3.1 and are unchanged.

---

## I. The staff Format page

`pages/format.py` gains a workflow dropdown and loses nothing.

```
Workflow   [ Secondary publications: processing                    ▾ ]
           Reviews a submitted secondary publication against the author
           checklist, then helps with the DOI and library submission.

Stages     [x] Receiving the submission
           [x] Format review
           [x] DOI
           [x] Submitting to the DFO Library            (Select all | none)

[x] Apply automatic fixes

DOI (optional)  [ https://doi.org/...           ]

[ Upload document ]        [ Upload other-language document ]   <- only if the workflow uses one
```

- The dropdown lists published `format` workflows with audience `staff` or
  `both`, grouped by publication type, ordered by `sort_order`.
- All stages are ticked by default, so the default is the full pipeline. The
  ticks are remembered for the session.
- Only the inputs the selected stages need are shown.
- After upload, confirmed facts are shown for correction (series, language,
  document type) before the run.
- Results: the outcome banner, a summary line ("31 passed, 4 to check, 3
  problems, 6 manual"), then the report grouped by stage. Downloads: the
  fixed document and the report.
- Manual ticks are kept in session state and written into `format_runs` and
  the downloaded report.

**Today's Format page becomes a workflow too.** The current options (clean
up, apply template, localise numbers, reduce images) are seeded as a
`cleanup` workflow whose stages are four `run_pass` rules, with the template
and locale as workflow inputs. This is the ROADMAP's "register each page's
existing passes" item. It is done *after* the new workflows work (§N step 7),
and the existing controls stay until then, so nothing regresses on the way.

The Translate-page hooks from Part II §3 (offer a workflow before
translating and after proofreading) still apply and come last.

**As built in step 6** (`pages/format.py`, `src/views/format_check.py`),
where it differs from the list above:

- **The first choice in the dropdown is "Clean up and apply a template"**,
  which is today's page, unchanged. It is the default, and with no workflow
  published the dropdown is not shown at all.
- **Series and language are confirmed after the run**, as on the author page
  (§J.2), and **Check again** re-runs with a correction.
- **No "Select all | none" links** and **no second-document upload** yet. The
  secondary workflows use neither a long stage list nor a second file; both
  come with CSAS in step 9.
- **Copy-sheet values are drawn in boxes with a copy button**, and the
  outcome banner has the problem list for the email folded beneath it.
- **A run is written to `format_runs` when it finishes**, and its ticked
  manual items are saved as they are ticked. Each **Check again** is a new
  row.
- `src/views/format_check.py` holds what the staff page and the author page
  share: which workflows a page offers, the stage tick boxes, the run, the
  run record, the confirm boxes, and the report.

**As built in step 7** (`data/format_seeds/cleanup.json`):

- **`cleanup` is a seeded workflow** of four stages (clean up, template
  styles, numbers and punctuation, finalise), each one `run_pass` rule. Once
  it is published it takes the place of the built-in first choice in the
  dropdown. The built-in options remain in `pages/format.py` as the fallback
  for a database that has not been seeded; they can be deleted once every
  deployment has run the seed script.
- **Template and locale are `choice` inputs** (`widget: "choice"`, with
  `choices` and an `empty_label`), drawn as radio buttons and shown only
  while their stage is ticked. The rules read them as `{template}` and
  `{locale}` through two `user_input` facts on a small `any_document`
  layout, and carry `skip_without`, so a pass with nothing chosen is left
  out, as before.
- **"Reduce size of images?" is a workflow option** (`options.
  offer_reduce_images`), not a rule, because it runs before the document is
  read. Only `cleanup` sets it.
- **The report is the standard one** (one line per pass, with the number of
  changes). The per-fix counts of the old text report are not carried over.

---

## J. The author app

### J.1 A separate URL

| Option | How | Trade-off |
|---|---|---|
| **Second entry point (recommended)** | `author_app.py` beside `streamlit_app.py`; its own process and port; same code, same database | Staff pages don't exist in that process, so there is nothing to stumble into or to guess the URL of. Sign-in can later be added to one app without touching the other. Costs a second process (memory) and a second container or service. |
| Hidden page in the staff app | An `/author` page left out of the top navigation | Fastest. But every staff page, including Settings, is one typed URL away, and the two audiences can never be authenticated separately. |
| Query parameter | `?mode=author` switches the page list | Same weakness, and easy to lose when a link is copied. |

`author_app.py` is small: page config, the shared styles, the usage cookie
(`track_usage`), and `st.navigation` over a single page in a new
`author_pages/` folder, with the navigation bar hidden. It imports nothing
from Settings. Locally: `streamlit run author_app.py --server.port 8502`. In
deployment it is a second service from the same image; `--server.baseUrlPath`
lets a reverse proxy serve it at `/authors` on the same host.

### J.2 The page

```
Fisheries and Oceans Canada                                   [ Français ]

Check your publication's formatting

Checklist   [ Secondary publications: author formatting checklist  ▾ ]

[ Upload your Word document (.docx) ]

[ Check my document ]
```

- **The dropdown** lists published `format` workflows with audience `author`
  or `both`. With one entry it is shown but needs no choice. Adding another
  author workflow later is ticking "Authors" on a workflow in Settings.
- **Language toggle** in the page header (the staff app keeps its toggle in
  Settings, which authors don't have). All rule titles and help text are
  stored in both languages, so the report follows the toggle.
- **No stage checkboxes by default.** Authors run the whole checklist. A
  small "Choose sections" expander lets a returning author re-run one stage.
- **Confirm the detected series and language** before running.
- **Results** use the same report component as the staff page: fixes
  applied, problems with locations, "check this" items, and tick boxes for
  manual items. Downloads: the corrected document and the completed checklist
  (see §O on whether it can stand in for the signed checklist).
- **No Settings link, no model choice, no cost display, no other tools.**

**As built in step 5** (`author_app.py`, `author_pages/check.py`), where it
differs from the list above:

- **Series and language are confirmed after the run, not before.** The report
  opens with "Your document was checked as…" and two boxes. Changing one and
  selecting **Check again** re-runs with the correction. This saves a step
  when detection is right, which is the usual case, and avoids reading the
  document twice. When either can't be recognised, the report says so and
  asks for it.
- **A "Correct what can be corrected automatically" tick box** is shown, on by
  default (the workflow's `apply_fixes_default`). The corrected document is
  offered for download only when something was corrected or shrunk.
- **The language starts from the browser's language**, with the toggle in the
  header.
- **Runs are recorded from step 6.** An author's run keeps the checklist, the
  file name, and the result of each item. What was found in the document
  (the short quotes) is kept only when **Settings → Formatting → General →
  Keep what was found in authors' documents** is on; it is off by default
  (§O.3).
- The report widget is `src/views/format_report.py`, shared with the staff
  page since step 6.

### J.3 The size prompt

1. On upload, compare the file size with `max_document_mb` from
   `app_settings`.
2. At or under the limit: nothing is shown. The author never learns there is
   a limit.
3. Over the limit: *"Your document is 23.4 MB. Publications must be 10 MB or
   smaller. We can reduce the size of the images for you."* with a **Shrink
   images** button. It calls the existing `run_shrink(uploaded, name,
   target_bytes=limit)`.
4. After shrinking: show the before and after sizes, carry the shrunk
   document into the formatting run, and include it in the download.
5. If it is still over the limit: say so plainly, offer the download anyway,
   and suggest contacting Science Publications. Don't expose the quality
   options from the Shrink page.

The limit is edited by staff in **Settings → Formatting → General** (an admin
view). The staff Format and Shrink pages should use the same setting as the
default of their size field in place of the hard-coded 10.

### J.4 Safeguards while there is no sign-in

- **No model calls unless a maintainer allows it.** Author workflows run
  deterministic and manual rules only, unless the workflow has
  `allow_ai_for_authors` set. `secondary_author` has 3 AI checks; on the
  author app they are shown as manual items until that switch is on. This
  keeps an open URL from spending money.
- **Nothing an author uploads is stored.** `format_runs` keeps the file name,
  the per-rule results, and short excerpts for findings. Whether even the
  excerpts should be kept for the author app is a question in §O.
- **Run records are labelled** `app = 'author'`, so Settings can show which
  rules authors fail most. That list is the best input for improving the
  templates and the author guidance.
- **Upload size.** `.streamlit/config.toml` allows 2 GB uploads. The author
  service should pass a lower `--server.maxUploadSize` (for example 200).

---

## K. Settings: maintaining workflows without code

This is the part that decides whether the app survives hand-off. Guiding
rules:

1. **Nothing is ever lost.** Every publish is a version. Every version can be
   restored. The shipped original can always be brought back.
2. **Nothing changes for users until Publish.** Edits go to a draft.
3. **Try before you publish.** A draft can be run on a sample document from
   inside the editor.
4. **Plain words.** No JSON, no "regex", no "slug" on screen. Rule settings
   read as a sentence.
5. **Say what needs a developer.** When something can't be done with the
   existing rule types, the screen says so and suggests entering it as a
   manual item meanwhile.

### K.1 Layout

A new admin view, **Settings → Formatting**, with five cards:

| Card | Purpose |
|---|---|
| **Workflows** | Create, edit, test, publish, restore, duplicate, export, import |
| **Lists** | Edit reference lists in a grid (the `st.data_editor` pattern of the glossary editors) |
| **Templates** | Upload a new Word template for a series and language; see what was derived from it |
| **Document layout** | Regions and facts per publication type. Marked *Advanced* |
| **General** | Maximum document size; whether authors' runs keep excerpts |

### K.2 The workflow editor

```
Secondary publications: author formatting checklist      Published v7 · Draft has changes
[ Save draft ]  [ Test on a document ]  [ Publish ]  [ History ]  [ Duplicate ]  [ Export ]

Shown to:  [x] Staff   [x] Authors

STAGES                              RULE
  Cover page (8)                    Title (English)  [ The ISSN matches the series      ]
  Explanatory material (3)          Title (French)   [ L'ISSN correspond à la collection ]
  Title page (9)                    Help (English)   [ ...                               ]
> Colophon page (14)                Help (French)    [ ...                               ]
    Is its own page
    Copyright statement             This is  ( ) a fix  (•) a check  ( ) an AI check  ( ) a manual item
  > ISSN matches the series
    Catalogue number                Check that  [ ISSN                  ▾ ]
    ...                             matches the [ ISSN                  ▾ ] column
  Table of contents (4)             of the list [ Secondary series      ▾ ]
  ...                               for the row where Series = [ Series ▾ ] and Language = [ Language ▾ ]
[ + Stage ]  [ + Rule ]
                                    If it doesn't:  (•) Problem   ( ) Check this
[ ↑ ] [ ↓ ] [ Switch off ] [ Delete ]   [x] Essential for the DFO Library
                                    Only for:  [ any series ▾ ]  [ any language ▾ ]

                                    [ Try this rule on the test document ]
                                      ✅ Pass. Found ISSN 1488-5379; expected 1488-5379.
```

- **The rule form is generated** from the rule type's `settings` list (§D.2):
  a `fact` setting renders as a dropdown of the publication type's facts, a
  `region` as a dropdown of its regions, a `reference_list` as a dropdown of
  lists, and so on. One form renderer serves every rule type.
- **Adding a rule** starts with a plain question: *What should this item
  do?* The choices are: *I'll tick it by hand*, *Check some text is there*,
  *Check two things match*, *Check against a list*, *Check page numbering*,
  *Check tables, figures, or links*, *Ask the AI*, *Fix something
  automatically*, or *Copy a rule from another workflow*. Each choice leads
  to one or two rule types, not to the full list of 25.
- **Switch off** keeps a rule in the workflow but doesn't run it. This is the
  safe way to try a workflow without an item.
- **Order** is changed with up and down buttons. Streamlit has no built-in
  drag and drop, and the buttons are dependable.
- **Test on a document** runs the draft on an uploaded sample and shows the
  normal report, with the draft's changes marked. A few sample documents can
  be saved per publication type so maintainers don't need to find one.
- **Validation in plain language** on save, and blocking on publish: *"The
  rule 'ISSN matches the series' points at a list that has been deleted"*,
  *"This workflow needs a French document but doesn't ask for one"*,
  *"Fixes that change text should come before checks"* (the runner already
  orders them; this is only a note).

### K.3 History and restore

**History** opens a list: version, date, who, and the note typed at publish.
Each row has **View**, **Compare with current** (a plain list: rules added,
removed, switched off, or changed), and **Restore**. At the bottom:
**Restore the original version**. A restore creates a draft, so it goes
through Test and Publish like any other change and can itself be undone.

The same History button appears on lists and on the document-layout screen,
since they share the `format_definitions` table.

### K.4 Creating a new workflow

Three starting points:

1. **Duplicate** an existing workflow and edit the copy.
2. **Import a checklist.** Upload a Word checklist. Headings become stages
   and each checkbox or bullet becomes a **manual** rule with its text as the
   title. The workflow is usable at once as an interactive checklist, and
   items are upgraded to automatic rules one at a time as someone has the
   time. All four of the source documents here would import cleanly this way.
3. **Blank.**

A new publication type (a kind of document with a different layout) is the
one case that usually needs more than the workflow editor: its regions and
facts must be defined in **Document layout**, and its templates uploaded. A
careful maintainer can do this; it is the most technical screen and is
labelled as such.

### K.5 Export and import

One button exports a workflow together with the lists and layout it depends
on, as a single JSON file. Import shows what will be added or replaced before
doing it, and everything lands as a draft. This is the backup, the way to
move between deployments, and the way a developer delivers an updated
workflow to a running app.

### K.6 As built in step 7

Settings → Formatting (`src/views/settings_formatting.py`) has four sections,
chosen at the top of the one screen instead of the five cards of §K.1:
**Workflows**, **Lists**, **Export and import**, and **General**. Templates
and Document layout came with step 8 (§K.7). Where the result differs from §K.2 to
§K.5:

- **Every save is a draft at once.** There is no separate "Save draft"
  button: saving a rule, a stage, a move, or a list writes the single draft,
  and saving something back to what is published drops the draft
  (`src/formatting/editing.py`, `save_working`). Publish asks for a note and
  is refused, with the reasons listed, while validation finds problems.
- **Stages and rules are picked from two lists on the left**; the selected
  rule's form is on the right. The form is generated from the rule type's
  `settings`, with one renderer per widget kind
  (`src/views/formatting_workflow_editor.py`). Search patterns sit under
  **Advanced**. A rule whose type the app does not have can have its wording
  changed and nothing else.
- **Only existing rules are edited.** The kind of rule and fix/check/manual
  are shown, not changed; a "for the row where" setting keeps its columns and
  lets the values be re-pointed; the items of a copy sheet can be reworded
  but not added to. Adding, deleting, and duplicating come with step 8.
- **"Shown to" takes effect immediately** and is not versioned, because it
  lives on the `workflows` row, not in the definition.
- **Test on a document** runs the workflow as it stands in the editor,
  unpublished changes included, through the same subprocess as a real run
  (`run_format(..., bundle=...)`), with the lists and layout as published.
  Nothing is written to `format_runs`. "Try this rule" is step 8.
- **History** (`src/views/formatting_versions.py`) is the same panel on
  workflows and lists: each version with its date, who, and note, **Compare
  with current** (a plain list of what differs, from `editing.compare`),
  **Restore**, and **Restore the original version**. An updated shipped
  original shows the §L notice above it.
- **Lists** are edited in a grid. Text too long for a grid cell (the
  explanatory material pages) is edited in a box of its own beneath it, one
  row at a time. The screen says which published workflows use the list.
  Columns are not editable yet.
- **Export and import** also lists everything **waiting to be published**,
  lists and layouts first, each with a Publish button.

### K.7 As built in step 8

Settings → Formatting now has six sections: Workflows, Lists, **Templates**,
**Document layout**, Export and import, and General. The logic behind the
new screens is in `src/formatting/creating.py` and
`src/formatting/templates.py`.

- **New workflow** (top of Workflows) offers the three starting points of
  §K.4. A new workflow is saved as unpublished changes and shown to staff
  only, so nobody is offered it until it is published. Its internal name is
  made from its English name and is never shown.
- **Import a checklist** reads a Word file: `Title` and `Heading` styles, and
  short all-bold lines, become stages; every tick-box, numbered, or bulleted
  line becomes a manual rule with the same words in both languages. Ordinary
  paragraphs and tables are left out. A line over 200 characters becomes a
  title (its first sentence) with the whole line as help text. All four
  source documents import and validate. **Any line that looks like sign-in
  details is left out** and the screen says how many were (§O.1); the How-To
  guide loses two lines this way.
- **Add a rule** asks *What should this item do?* The answers are those of
  §K.2 plus two the plan did not list, so every rule type can be reached:
  *Check the parts of the document, their order, or their length*
  (`region_present`, `order`, `word_count`, `toc`) and *Show values to copy,
  or include another workflow*. *Check tables, figures, or links* and *Ask
  the AI* have no rule types until steps 9 and 10, and say so, suggesting a
  manual item meanwhile. A new rule starts with a title and empty settings;
  Publish stays blocked, naming what is missing, until it is filled in.
- **Copy a rule from another workflow** copies it into the selected stage.
  It is not checked against the publication type, so a rule copied across
  types may point at parts the document layout does not have; it reports
  that when run.
- **Delete** removes a rule, or a stage that has no rules. Like every edit it
  only changes the draft.
- **A "for the row where" setting can gain or lose a column**, and a copy
  sheet can gain or lose a value, which a new rule needs.
- **Try this rule** runs the one rule, as last saved, on the document
  uploaded under Test on a document, and shows the usual report for it.
  Saved sample documents per publication type are not built; the maintainer
  uploads one.
- **Templates** are stored in a new `templates` table (as in §E, with
  `language` constrained to `en`/`fr`). An upload names what it is for (the
  series, taken from the layout's first confirmed value other than language)
  and its language. On upload the app keeps the text of each region the
  published layout finds, the paragraph styles in use, and a SHA-256
  fingerprint of each image. The newest upload per series and language is in
  use; earlier ones are kept and can be brought back. **No rule reads
  `templates.derived` yet**: `matches_reference` still compares against a
  list, so for now the derived text is shown in boxes with a copy button for
  pasting into that list. Wiring rules to the stored templates belongs with
  `image_matches` in step 9. The seed script does not load
  `data/Templates2026/` yet either (§L); that also waits for step 9, which
  defines the `csas` layout the derivation needs.
  *Since 2026-11-30:* `matches_reference` has a `template` setting, a value
  that names the template (`document_type` for CSAS, `series` for
  secondary). It compares the part with the same part of the template in
  use for the document's type and language, without its heading, and leaves
  the lines matched by `ignore` out of both sides. A text or list on the
  same rule stands in until a template is uploaded. The secondary
  explanatory page uses it, with its list as the stand-in. What is kept
  from a template depends on the layout, so each stored template records the
  layout version it was read under, and `load_templates` reads it again from
  its stored file once the published layout has changed.
- **Document layout** is marked Advanced. Regions and facts are added,
  ordered, renamed, and deleted (only when no rule and no other region or
  fact uses them). The method is a dropdown in plain words; **the rest of a
  region's or fact's settings are edited as structured text (JSON)**. This
  is the one place JSON appears on screen, against guiding rule 4, because
  the methods have no declared settings the way rule types do. Giving
  methods a `settings` list like §D.2 would let this form be generated too.
  **Try on a document** shows what the layout finds in an uploaded file:
  each region with its page and first words, and each value read. A new
  kind of document can be created here; it starts empty and unpublished.
- Still not built: creating a new list or changing a list's columns,
  deleting a workflow, moving a rule to another stage, and changing a
  workflow's inputs or options on screen. Each can be done today by
  exporting, editing the file, and importing.

---

### K.8 As built in step 9 (CSAS)

Seeded by `data/format_seeds/csas.json`: the `csas` publication type, two
lists, and three staff workflows. `scripts/seed_formatting.py` also loads the
SAR, SRR, and RES templates from `data/Templates2026/` when that folder is
present and the type and language has no template yet.

- **Layout.** New region methods `header` and `footer` (the first page's or
  the running one, of the first or last section) and `before` (everything
  ahead of another region). The document type and language are read from the
  series name in the cover header; `list_scan` gained `followed_by` so that
  "Avis scientifique" inside "Secrétariat canadien des avis scientifiques" is
  not taken for the series. Both are shown to the user for confirmation.
- **Lists.** `csas_document_types` (series name, ISSN, citation abbreviation,
  and catalogue prefix per type and language) and `csas_statements`
  (copyright and licence wording per language).
- **Rule types** (`src/formatting/rule_types.py`, with the reading and
  changing of Word's XML in `src/formatting/elements.py`):
  `heading_structure`, `list_structure`, `element_property` (fourteen checks
  on tables, figures, and links), `set_property` (five changes),
  `image_matches`, `document_property` (six checks), and `cross_document`.
  All are offered under "What should this item do?".
- **Second document.** A workflow whose `second_document` is `optional` or
  `required` shows a second upload on the Format page. It is read with the
  same layout and never changed. Rules that need it are reported as skipped,
  with the reason, when it is absent.
- **Templates in rules.** `image_matches` compares the pictures of a region,
  in order, with those of the template in use for the document's type and
  language. With no template it reports "check this" and never passes.
- **Workflows.** `csas_regional_copyedit` (32 items), `csas_pre_translation`
  (includes the regional checklist; 35 items of its own, with "Additional
  checks" switched off by default), and `csas_final` (post-translation,
  metadata, accessibility in Word, accessibility in the PDF; 45 items). The
  metadata stage asks for the report number, release date, ISBN, and
  catalogue number and writes each over its placeholder; an empty box leaves
  that item out. Items the app cannot judge are tick boxes.

Known gaps:

- The workflow editor has no control for `second_document`; it can only be
  set in a seed or an imported file.
- The fisheries templates (FSAR, FSRR) carry the same cover header as SAR and
  SRR, so they are treated as SAR and SRR and their templates are not loaded.
- "Header rows repeat" sets the first row only. "Keep with caption" keeps a
  caption with the start of its table; a long table still breaks.
- Word's "List Bullet 2" style indents without changing the list level, so a
  list nested by style alone is not seen as nested.
- A picture under three quarters of an inch is treated as a logo, not a
  figure.
- Link language is judged from the address (`-eng`, `/fr/`, and so on) of
  Government of Canada pages only; links are not opened.
- RES items on authors and addresses are tick boxes. (Roman numbering, the
  foreword, and the "Published by" address became checks on 2026-11-30, the
  last two against the stored template.)
- "The mandatory sections of the template are present" stays a tick box:
  the templates' headings mix alternatives ("INTRODUCTION (or
  BACKGROUND)"), optional sections, and style notes, and the FSARs use a
  different set, so the list of mandatory sections cannot be read from them.
- Cover and running headers and footers are not compared with the template
  as text: they hold the region, title, number, and date, which differ in
  every document. Their pictures are compared (`image_matches`).
- The second upload and the template screens are not covered by screen
  tests (AppTest cannot upload files); the engine paths are.
- `data/Templates2026/` is matched by the `temp*` line in `.gitignore`, so
  the templates are not in the repository and the tests that need them are
  skipped where the folder is missing.

### K.9 As built in step 10 (AI checks)

- **Rule type `ai_check`** (mode `ai`). An item names a prompt, a question in
  English ("what must be true"), and the values and parts of the document to
  send. One item is one model call. The message and the reading of the
  answer are in `src/formatting/ai.py`.
- **The answer** is a small JSON object: a verdict (`ok`, `issue`, or
  `unsure`) and findings, each with a quote and a note in English and in
  French. `ok` passes. Anything else is shown as **Check this**, never as a
  problem, whatever severity the item is given. An answer that can't be read
  and a failed call are reported on the item; neither stops the run.
- **Off means by hand.** When a run may not use the model, an AI item is a
  box to tick by hand and nothing is sent. The staff Format page shows "Use
  AI for the items that need it" (on by default) when a chosen stage has
  such an item. The author app uses AI only when Settings → Formatting →
  General → "Let the author app use AI" is on; it is off by default (§M).
- **Prompts** are in the `prompts` table with category `format` and are
  edited under Settings → Formatting → AI prompts. Three are seeded by
  `scripts/seed_prompts.py`: `format_title_case`, `format_author_format`,
  and `format_addresses`. This is fewer than the five to seven of Part II §7
  because each item carries its own question, so one prompt serves several
  items. Each prompt ends with the reply format, which must be kept.
- **Model and cost.** `format` is a model task under Settings → Models
  (default: the proofreading models, not evaluated for this use). A run
  that made model calls is written to `runs` as task `format`, with its
  tokens and cost, and appears under Settings → Costs.
- **Seeds.** Three address items in `secondary_author` and seven items in
  `csas_regional_copyedit` (title case on the cover and in the citation,
  author separators, "and"/"et", address markers, author format and order
  in the citation) changed from tick boxes to `ai_check`.

Known gaps:

- *Done 2026-11-30:* the prompts were run on the real model and tuned; see
  FORMAT_CHECKLISTS_PLAN.md.
- *Fixed 2026-11-18:* superscripts used to be lost when text was read. The
  "show formatting" setting now sends them as `<sup>` marks, and it is on for
  the four address items. The two prompts still describe markers as digits
  after a name; reword them when the prompts are tuned on the real model.
  *Reworded 2026-11-30.*
- CSAS advisory report titles are in capitals, which cannot be judged for
  case; the prompt answers "unsure" for those.
- The question is written in English only. No cost estimate is shown before
  a run; a run costs one short call per AI item.
- A part longer than 6,000 characters is cut. On a CSAS document whose
  cover page is not ended by a page break, "cover page" is much longer than
  the cover, and only its start is sent.

### K.10 As built in step 11 (DM Apps metadata)

The DM Apps endpoint does not exist yet. What is built is the consumer,
written against the contract proposed in Part II §3.1, and it does nothing
until the endpoint's address is put in `.env`.

- **`src/dmapps.py`** is the only module that knows the endpoint.
  `DMAPPS_METADATA_URL` is the address with `{document_id}` where the number
  goes (changed from `{process_id}` on 1 December 2026; see §3.1); `DMAPPS_API_TOKEN`, when set, is sent as `Authorization: Token …`
  and is never stored in the database, a seed, or an export. Only digits are
  accepted as an ID and only an http or https address is called. The
  call uses the standard library and times out after 10 seconds.
- **The document ID box** is an input of `csas_pre_translation` and
  `csas_final` marked `"needs": "dmapps"`. The Format page shows it only
  when the address is set, so nothing changes for users until then. A
  workflow looks details up when its option `metadata_source` is `dmapps`.
- **Filling.** The four typed values of the metadata stage (report number,
  release date, ISBN, catalogue number) fall back to DM Apps when their box
  is empty (`or_metadata` on a `user_input` fact). What is typed always
  wins. The ISBN, catalogue number, region, and title are taken for the
  document's own language (`isbn_{language}`), and the posting date is
  written the way the cover footer shows it ("June 2026", "Juin 2026").
- **Verifying.** Values are only ever written over a placeholder, never over
  a value already in the document. New checks compare what the document
  holds with DM Apps: report number, ISBN, catalogue number, lead region in
  the cover header, and title (the last as "Check this"). They are left out
  of the report when no document ID was given. The lead-region check is also
  in the pre-translation Cover stage, beside the tick box it can replace.
- **When the lookup fails** (no such process, DM Apps unreachable, not a
  number), the run carries on without the values and the page says what
  happened above the report.
- **`scripts/dmapps_stub.py`** serves the contract on `127.0.0.1:8765` for
  trying the box before the real endpoint exists.

To be settled with the endpoint (Part II §11):

- *Done 2026-12-01:* the input box is keyed `document_id` and labelled "DM
  Apps document ID", in the seeds, the Settings editor, the Format page
  messages, and the command-line tool.

- The address, the field names, and the authentication scheme. Field names
  appear only in the `csas` layout's facts, so a renamed field is a change
  in Settings → Formatting → Document layout, not in code. A different
  authorisation header is a one-line change in `src/dmapps.py`.
- Whether `lead_region_en` is "Pacific" or "Pacific Region". The check looks
  for the DM Apps value inside the cover header, so either works.
- `document_type` and `issn` are not compared: the codes DM Apps uses for
  each series are not known, and one ISSN field cannot hold both languages'
  numbers.
- *Done 2026-11-30:* the Format page keeps a successful answer for five
  minutes per document ID and hands it to the run, so "Check again" makes no
  new call. A failed lookup is not kept.
- *Done 2026-11-30:* the pre-translation tick box "matches the lead region
  in the CSAS App" is left out when DM Apps gave a lead region (`skip_with`).
- Secondary publications have no metadata source (Part II §12).

### K.11 As built in step 12 (later items)

Three of the four items are built. The fourth is proposed, not built.

- **Reopening a saved run.** The staff Format page ends with "Earlier
  checks": the runs made from this browser (its anonymous usage ID), newest
  first. Opening one shows its report against the version of the workflow it
  ran with, and its tick boxes, which can go on being ticked and are saved.
  The document is never kept, so there is no document to download again.
  A browser with no usage ID, or with no runs, sees nothing.
- **Findings as Word comments.** When a run has problems or items to check,
  the Format page offers a second download: a copy of the checked document
  with each finding as a comment on the paragraph it is about
  (`src/formatting/comments.py`). A finding carries the words it quoted, not
  a position, so its paragraph is found again by those words. What can't be
  placed (no quote, a quote under 8 characters, or words not found) is
  listed in one comment at the top. The copy is built when the button is
  clicked. A check for "no comments" run on that copy would report them, and
  the button's help text says to delete them before the document goes on.
- **Translate-page hooks** (`src/views/translate_format.py`). Before
  translating, "Check the formatting before translating" offers the
  workflows that need one document. After translating (and after
  proofreading, when that was run), "Compare the formatting of the two
  language versions" offers the workflows that take a second document and
  runs them on the newest translation with the original beside it. Both
  only report: no fixes, no AI, no typed values, default stages. Each run
  is recorded like one from the Format page.

Not built, and deferred on 1 December 2026 to the roadmap's Template support
item: **moving the curated CSAS style spec into `templates.derived`.** `data/format_specs/csas_publication.json`
drives the working "Template styles" pass (`src/doc_styler.py`). It was
derived from the templates and then curated by hand into two families, and
`derive()` reads no style properties today. Moving it means: reading fonts,
sizes, spacing, and page setup from an uploaded template; deciding what
happens to the hand-made choices (the two families, the neutralised
non-spec styles, the fixed theme); and pointing `doc_styler` at the active
template. The gain is that a new template version updates the styles with
no code change. The risk is a regression in a pass that works. It should be
its own step, with the current spec kept as the fallback and a comparison
of derived against curated for all ten templates before switching.

Known gaps:

- Earlier checks are tied to the browser, not to a person: clearing cookies
  or using another machine starts an empty list.
- A comment is placed on the first paragraph that contains the quote, which
  can be the wrong one when the same words appear twice.
- The Translate-page checks were tested through their view with the test
  harness, not by uploading on the real page.

## L. Seeding and the shipped originals

- Definitions ship as JSON files in the repository, in the export format:
  `data/format_seeds/secondary.json`, `data/format_seeds/csas.json`. They are
  reviewed like code.
- `scripts/seed_formatting.py` (beside `seed_prompts.py`, same idempotent
  style) loads each item that isn't in the database yet as version 1,
  `published`, `is_original`. It validates every file first and adds nothing
  if any definition has a problem. Run it with
  `uv run python scripts/seed_formatting.py`.
- When a later release ships a changed original, the seed adds it as a new
  `is_original` version but **does not publish it over a maintainer's
  edits**. Settings shows "An updated original is available" with the
  compare view, and the maintainer chooses.
- Secondary templates are uploaded through Settings once received (§O). The
  ten CSAS templates in `data/Templates2026/` are loaded by the seed script.
- **No credentials are ever seeded.** See §O.1.

---

## M. Risks

Part II §9 still applies in full (model limits, page numbers, table of
contents field state, sensitivity labels, hyperlink testing, wrong-template
risk, DM Apps risks). New or sharper with this design:

| Risk | Mitigation |
|---|---|
| **Region detection is the weak point.** Every rule about "the colophon page" depends on finding it. A document not built from the template may defeat the page-break logic. | Regions that can't be found produce one clear finding ("Could not find the colophon page") and the dependent rules become "Check this", not a wall of failures. The confirm step shows what was detected. Build and test the region methods first (§N step 2), on real submissions. |
| **"Matches the template exactly" is fuzzy in practice.** | `matches_reference` reports the differing lines side by side and lets the workflow choose strictness (exact, ignore spacing, ignore case). Start with severity `check_this` and tighten after testing on real documents. |
| **Generic rule types can be misconfigured.** A maintainer could point a rule at the wrong fact. | Try-this-rule and Test-on-a-document before publish; validation; draft and restore. A wrong rule costs a confusing report, never a damaged document, except for fix rules. |
| **Fix rules edited by maintainers can damage documents.** `replace_text` and `insert_value` are powerful. | Fixes are always reported with before and after text; the original upload is never modified; `replace_text` is limited to one region and whole-word matching by default; authors can switch fixes off. |
| **The editor is a large Streamlit screen.** Streamlit reruns the script on every interaction and has no drag and drop. | One rule edited at a time, in a form; the working draft held in session state and saved explicitly; reorder with buttons. If it proves too awkward, the JSON export is a stable contract for a different front end later. |
| **Two processes on one SQLite file.** | WAL and a busy timeout (§E). Writes are rare. |
| **An open author URL.** | No model calls by default, a lower upload limit, nothing stored, and deployment on the internal network only until sign-in exists. |
| **Templates stored as blobs can't be diffed in git.** | The seed keeps the shipped ones in the repository; uploaded ones have an upload history in the table. |
| **Two storage shapes for workflows** (proofread rows, format definitions). | Accepted; see §E. |
| **A green report reads as "finished".** | The report ends with what was not checked: the manual items left unticked and the things the app can't see (rendered pages, the PDF). |

---

## N. Build order

Secondary Publications go first: the checklist is the most deterministic of
the four, it has no dependency on DM Apps or on a second-language file, and
the author app needs it. CSAS follows on the same engine. Each step ends with
something that works. Effort is one developer, in working days, and rough.

| # | Step | Delivers | Days |
|---|---|---|---|
| 1 | **Foundations.** Schema v7; `definitions.py` with versioning, publish, restore, and validation; `app_settings`; WAL; export and import functions (no screen yet) | Definitions can be seeded, loaded, and versioned in tests | 4 to 5 |
| 2 | **Snapshot, regions, and facts** for the secondary layout: front-matter pages, sections and page numbering, headings, citation and number facts, series recognition | A script that prints the regions and facts of a real submission | 6 to 8 |
| 3 | **Rule types, first batch:** `manual`, `text_present`, `text_absent`, `values_equal`, `value_is`, `lookup_match`, `region_present`, `order`, `page_numbering`, `word_count`, `toc`, `matches_reference`, `replace_text`, `run_pass`. Runner, report data and plain-text report (the on-screen report widget comes with step 5, the first page that shows it), `format_cli.py` | A workflow runs end to end from the command line | 7 to 9 |
| 4 | **Seed Secondary:** `secondary_series` and `secondary_statements` lists, the `secondary` layout, `secondary_author` (anything not yet automatic entered as manual) | The whole author checklist is in the database | 3 |
| 5 | **Author app:** `author_app.py`, the page, the on-screen report, the size prompt, Settings → Formatting → General | **First release: authors can check a document** | 3 to 4 |
| 6 | **Staff Format page:** workflow dropdown, stage checkboxes, inputs, report, `format_runs`. `secondary_processing` with `include`, `show_facts`, `insert_value`, and the outcome banner | **Second release: the team's secondary process** | 5 to 6 |
| 7 | **Settings, part 1 (maintain):** workflow editor for existing rules (wording, settings, order, switch off), History, Restore, Restore original, Test on a document, list editor, export and import screens. Then move today's Format options into the `cleanup` workflow. *Built; see §K.6 and §I* | A maintainer can change and restore everything shipped | 8 to 10 |
| 8 | **Settings, part 2 (create):** add-a-rule flow, try-this-rule, duplicate, import a checklist, template upload with derivation, document-layout screen. *Built; see §K.7* | A maintainer can build a new workflow | 8 to 10 |
| 9 | **CSAS:** the `csas` layout (cover header and footer, running headers, RES front matter); second batch of rule types (`heading_structure`, `list_structure`, `element_property`, `set_property`, `image_matches`, `document_property`, `cross_document`); seed the three CSAS workflows and lists | **Third release: CSAS pre-translation and final** | 12 to 16 |
| 10 | **AI checks:** `ai_check`, the prompts from Part II §7 as category `format`, the `format` model task, cost recording. *Built; see §K.9* | Title case, author format, and address checks | 3 to 4 |
| 11 | **DM Apps metadata** (Part II §3.1) filling the metadata facts. *Consumer built against the proposed contract; see §K.10* | Metadata stage without typing | 3 to 5, plus the endpoint |
| 12 | **Later:** Translate-page hooks; reopening a saved run; findings as Word comments; the curated CSAS style spec moved into `templates.derived`. *First three built, the last proposed; see §K.11* | | as needed |

About 9 to 11 weeks through step 9, in line with the ROADMAP's estimate for
the full formatting pipeline. Steps 7 and 8 are the No-Code Extensibility
item from the ROADMAP, built here for its first real consumer.

**Tests.** Each rule type gets unit tests on small crafted fixtures, in the
style of `tests/test_doc_formatter.py`. Each seeded workflow gets one
end-to-end test on a known-good and a known-bad document. Definitions get a
validation test that loads every seed file, so a seed that references a
missing list or rule type fails in CI and not in Settings.

**Before step 2 can finish:** the secondary series templates and a handful
of real submissions (§O.2).

---

## O. Open questions and things found in the source documents

### O.1 Found while reading the checklists

- **The How-To guide contains a username and password** for DataCite Fabrica
  in plain text (the "Creating DOIs" section). They are not copied into this
  plan and must never be seeded into the database, shown in help text, or
  included in an exported workflow. The `.docx` files are covered by
  `.gitignore`, so they are not in the repository. It is worth telling the
  document's owner that the password is in a widely shared guide.
- **Recycling logo alt text** is given as *"S'il vous lait recycler"* in the
  Roles and Responsibilities document. The seed uses *"S'il vous plaît
  recycler"*.
- **RES report number position** is inconsistent in the Roles and
  Responsibilities document: the pre-translation section puts the placeholder
  in the right-aligned header block, and the metadata section says the number
  is added left-aligned. To be confirmed against the RES template.
- **Shared-address markers** are "numerical subscripts" in the regional
  checklist and "number superscripts" in the secondary checklist. Probably
  both mean superscripts.
- **The series tables differ slightly** between the secondary checklist and
  the How-To guide's appendix (a missing final period on one abbreviation;
  missing accents on three French series names). The seed follows the
  checklist.

- **Found in the Technical Report template (2026-11-13), all affecting the
  seeded series list:**
  - The catalogue number is `Fs 97-6/XXXXE-PDF` in the template and
    `Fs 97-6/0000E` in the checklist. The seed follows the template (with
    `-PDF`), which the library guide draft also asks for.
  - The French template labels it `N° cat.`; the checklist shows `Cat. No.`
    in the French statement. The catalogue-number fact accepts both.
  - Series names are singular on the template ("Canadian Technical Report
    of...") and plural in the checklist's ISSN table. The list holds both
    forms and either is recognised. The singular French names of the six
    series without a template are inferred, not confirmed.
  - The template's title page is numbered "ii" (hidden), not "i". Harmless
    while hidden; an author who shows the number would fail the checklist.
  - The template's cover footer contains a stray literal "1".

### O.2 Needed from the team

- **Templates: one series of seven in hand.** The downloaded SharePoint copy
  has the full English and French templates for the *Canadian Technical
  Report of Fisheries and Aquatic Sciences* (now `tests/fixtures/
  secondary_template_*.docx`), and nothing for the other six. Step 2 was built
  on these two. Still needed: the other six series' templates, mainly for
  their explanatory-page text. Everything else about them (ISSN, catalogue
  number, abbreviation) is already in the series list.
- **Sample submissions: none in hand.** The SharePoint copy has no secondary
  publications in Word. Region and fact detection is tested on the templates
  and on reports built by filling them in, so it is proven for documents that
  follow the template and unproven for ones that don't. A few accepted
  submissions and a few that were returned for formatting are needed before
  step 5 goes to authors. Published reports are PDF only and don't help.
- **CSAS documents: plenty in hand.** The same copy has about 20 real SAR and
  SRR documents (`CSAS Translation Centralization/Archive`), including
  English and French pairs, which covers step 9's test documents.
- Whether the **four new documents replace** *How To Conduct Format Review of
  Documents* (§B.3 keeps its extra items switched off until this is
  answered).
- Whether the app's **completed checklist can replace the signed Formatting
  Checklist** in a submission package. If so, the author report should be
  laid out to match it.
- Confirmation that **fixes for authors** should stay on (see O.3).
- Whether **`csas_regional_copyedit` should be offered on the author app** to
  regional offices. It is offered for now (audience `both`).

### O.3 Decisions for Kevin

*Decided 1 December 2026.*

- **Size prompt:** authors may continue anyway. The app offers **Shrink
  images** and still lets them proceed if the result is over the limit.
- **Fixes for authors:** on by default (the author downloads a corrected
  copy), with a visible list of what changed. The Science Publications team
  is asked to confirm (O.2).
- **Regional checklist inside `csas_pre_translation`:** on by default.
- **`csas_regional_copyedit` on the author app:** moved to the Science
  Publications team (O.2).
- **Author-run records:** results only, with no excerpts. This is the
  default of the setting built in step 6. The file name is still kept.
- **Hosting for the author app:** a second container on the same host. The
  `Dockerfile` was fixed on 30 November so one image runs either app.
- **CSAS style spec in `templates.derived`:** deferred (§K.11). It is on the
  roadmap under Template support.

The DM Apps questions in Part II §11 and the hyperlink-testing question are
still open and only matter from step 9 on.

---

## P. What changed from Part II

| Part II said | Part I says |
|---|---|
| One checklist, with CSAS pre and post stages; Secondary unknown (§12.1) | Four real documents; five workflows across two publication types (§B) |
| Buckets A, B, C, D (§1) | The same idea, named Fix, Check, AI check, Manual (§C) |
| A registry of specific checks such as `tables.caption_present` (§12.4) | About 25 generic, parameterised rule types; the specifics are settings in the database (§D) |
| No user-defined deterministic logic (§12.12) | Allowed, through rule-type settings; raw patterns kept under Advanced (§D.2) |
| No conditional steps (§12.12) | `applies_when` on facts, with no nesting (§F) |
| No sharing between workflows except by duplicating (§12.7) | Still no inheritance; one explicit `include` rule (§D.2) |
| New columns on `workflow_steps` (§12.5) | Versioned JSON definitions in `format_definitions` (§E) |
| Seeded workflows `locked`; duplicate to experiment (§12.6) | Editable, because every version and the original can be restored (§K.3) |
| Templates stay in a folder; reference text in a JSON file (§6) | Templates and reference lists in the database, editable in Settings (§E, §F) |
| `regions` table, `review_runs` table (§8) | The `regions` reference list; `format_runs` (§E) |
| Settings editor waits for a second workflow (§12.13) | It is a core deliverable (§K, §N steps 7 and 8) |
| No author-facing surface | A separate author app (§J) |
| CSAS first, blocked on DM Apps (§0) | Secondary first; CSAS metadata uses typed inputs until DM Apps exists (§N) |
| Code in `src/review/` | Code in `src/formatting/` |

Still current in Part II: §3.1 (DM Apps contract), §5 (report layout and
status wording), §7 (the AI-check prompts), §9 (risks), §11 (DM Apps and
hyperlink questions).

---

# Part II — Earlier draft, kept for reference

> **Superseded where it conflicts with Part I.** Written 2026-06 (§0 to §11)
> and early 2026-11 (§12) against the older *How To Conduct Format Review of
> Documents* checklist. The status and prerequisites in §0 and the build
> orders in §10 and §12.13 no longer apply; see §N.

## Format Review Workflow (original introduction)

A plan for bringing the Web & Publications team's *"How To Conduct Format Review
of Documents"* checklist into this app. The source is
`data/Templates2026/How To Conduct Format Review of Documents.docx`; it defines a
pre-translation checklist (Appendix 1), a post-translation checklist (Appendix 2),
and tips/troubleshooting (Appendix 3).

This document follows the house style of `ROADMAP.md`: what to build, the design
choice, a recommendation, and small sketches keyed to existing seams. Read the
named modules for current behaviour.

**Multiple processes.** §12 makes the engine modular so the CSAS process, the
Secondary Publications process, and any later one are workflow rows built from
a shared library of checks. Where §12 conflicts with an earlier section, §12
wins.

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
- [ ] Management's documented CSAS and Secondary Publications processes
  (§12.1, §12.14). **Not blocking** the CSAS core: build it against the
  existing checklist as data (§12.13), then onboard the processes (§12.8).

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
document ID** (see §3.1) — so these items become **A/B (auto-insert/verify)**
instead of manual:
- Insert publication number in header / correct citation / catalog placeholder — **A** (fetched from DM Apps by document ID, inserted into the placeholders)
- Release date in footer = anticipated posting date — **A/B** (DM Apps supplies the date; insert or verify against footer)
- Confirm EN/FR correct citations match each other — **B** (needs both files; cross-doc compare)
- Insert ISBN — **A** (from DM Apps)
- "Forward" text matches template in both languages — **B**
- ISSN / copyright / open-license / catalog placeholder / citation order match template — **B**

The post-translation pass is therefore a **two-file** operation (EN + FR) that,
once the reviewer supplies a **document ID**, can *fill in* the publication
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
keep S3 in mind. *(Revised by §12.11: the sub-selector becomes a workflow
dropdown, which is S3 for the review mode.)* Concretely, the Format page gains a mode selector:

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

### 3.1 DM Apps integration — document ID → publication metadata

The lead dev on **CSAS DM Apps** can stand up an endpoint that returns the
relevant publication metadata given a **document ID**. This is the single biggest
unlock for Appendix 2: it converts the "external metadata" items from manual
transcription (bucket D) into auto-insert/verify (buckets A/B).

*Changed 1 December 2026 from a Process ID.* One process can produce several
publications (an advisory report, research documents, proceedings), each with
its own number, ISBN, catalogue number, and title, so a Process ID can't say
which publication's values to return. Appendix 2 says these values are in
"the dmApps document record", so the endpoint is keyed on that record. The
lead region belongs to the process and is returned from the document's
process.

**Proposed contract** (the app is the consumer; the exact field set is the DM Apps
dev's call). A minimal, review-driven shape:

```
GET /api/documents/{document_id}/publication-metadata   ->  200
{
  "document_id": 6789,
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
- The user enters a **document ID** in the review UI (one field). The app calls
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
| **Caching** | Cache the response per document ID for the session (it doesn't change mid-review). |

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
*(Revised by §12.4: `stage` moves from the check to the workflow, and checks
declare `needs` and option `defaults` instead.)*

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
*(§12.5 adds columns to `workflows` and `workflow_steps` for workflows as data.)*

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
   live per document ID (§3.1) and held only in session state, not persisted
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
  document ID — so they're insert/verify (A/B), not fabricated. Watch for: a
  **wrong document ID** silently inserting the wrong publication's numbers (mitigate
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

*Superseded by §12.13, which keeps these steps and adds the workflow plumbing.*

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

Questions for management about the CSAS and Secondary processes are in §12.14.

- **DM Apps endpoint shape (§3.1)** — confirm the exact field set the endpoint
  will return for a document ID, and whether it can include the lead region's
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

---

## 12. Modular workflows: CSAS and Secondary Publications

*Added 2026-11.* Sections 1 to 11 plan one checklist (the Web & Publications
team's CSAS format review). Management is documenting two processes, **CSAS
publications** and **Secondary Publications**, and more may follow. This
section makes the review engine modular so each process is a **workflow row**
assembled from a shared library of checks, and a new or changed process is
mostly a Settings change rather than a release. It applies the ROADMAP's
No-Code Extensibility rule (*code provides step kinds; the database composes
them*) with format review as its first real consumer.

Where this section conflicts with an earlier one, this section wins; the
earlier sections carry a pointer.

### 12.1 What we know, and what we don't

| Known | Not yet known |
|---|---|
| The CSAS checklist (Appendices 1 to 3), triaged in §1. | Management's documented CSAS process: does it match the Web & Publications checklist exactly, or add or drop steps? |
| Secondary Publications need "the same general treatment". | Which checklist items apply to Secondary Publications, which differ in detail (series, ISSN, colophon, citation format), and which are unique to them. |
| Both processes likely share most checks. | Whether Secondary Publications have their own Word templates, and so their own style spec and reference data. |
| CSAS has a pre-translation and a post-translation stage. | Whether Secondary Publications have the same two stages, or one. |
| DM Apps holds CSAS publication metadata by Process ID (§3.1). | Whether DM Apps (or another system) holds Secondary Publication metadata, and under what key. |

**Design consequence.** Do not hard-code "pre" and "post", the two CSAS
template families, or CSAS reference data into the engine. Everything that
might differ between processes lives in workflow rows, check options, or
reference-data files keyed by publication family. The engine only knows how to
run a list of steps.

### 12.2 The split: library in code, workflows in the database

| Layer | Who changes it | Contents |
|---|---|---|
| **Code** | Developer | Fix library (`FIXES`: format, spec, localize, finalize, logo alt text, repeat header rows, ...); check library (`CHECKS`: `tables.caption_present`, ...); one generic LLM-check runner; snapshot builder; report renderer |
| **Database** | Admin, in Settings | `workflows` rows with `task = 'format_review'` (`csas_pre_translation`, `csas_post_translation`, later `secondary_*`); `workflow_steps` rows pointing at library entries by id, with options; `prompts` with category `format_review`; manual-item wording (in step options) |
| **Reference data** | Developer, re-derived annually | `data/format_specs/<family>.json`, `review_reference.json`, the `regions` table if needed |

What an admin can do without a developer:
- Create, duplicate, reorder, and retire workflows.
- Add or remove any library fix or check from a workflow, mark it optional,
  and set its options (for example the expected caption punctuation).
- Add an **LLM check** by writing a prompt (category `format_review`) and
  adding a step that names it.
- Add a **manual item** with its own wording and help text, in EN and FR.

What still needs a developer, and the UI should say so plainly:
- A new deterministic fix or check (new OOXML logic).
- A new publication family's style spec and reference data (a derive script
  run, §12.7).
- A new external data source (for example a Secondary Publications metadata
  endpoint).

### 12.3 Step kinds for the `format_review` task

| Step kind | Bucket | Points at | Options (JSON) examples | No-code? |
|---|---|---|---|---|
| `fix` | A | a key in `FIXES` | `{"template_from_workflow": true}` for `spec` | Compose only |
| `check` | B | a key in `CHECKS` | `{"caption_punctuation": "."}`, `{"min_table_font_pt": 7}` | Compose and configure |
| `llm_check` | C | a prompt name (category `format_review`) | `{"snapshot": "titles"}` (which extract to send), `{"model_mode": "fast"}` | Yes: write the prompt, add the step |
| `manual` | D | nothing | `{"title_en": "...", "title_fr": "...", "help_en": "...", "help_fr": "..."}` | Yes, fully |

`prompt` and `lexical` stay the proofreader's kinds. Validation becomes per
task (`VALID_STEP_KINDS` becomes a dict keyed by task), so a proofreading
workflow can't contain a `check`, and a format review can't contain `lexical`.

Every step also carries a **section** (Cover page, Colophon, Tables, ...). The
library supplies a default; the step's options may override it so a process
document that groups items differently can be mirrored in the report.

### 12.4 The check registry (revises §4)

§4's `Check` had a `stage` field. Stage now belongs to the **workflow**, not the
check, so the same check can sit in a pre-translation CSAS workflow, a
post-translation one, and a Secondary Publications one. Checks instead declare
what they **need**, so the engine and the Settings validator can tell when a
workflow can't satisfy them.

```python
# src/review/checks.py
# needs — subset of {"doc_other_language", "template", "reference", "dmapps"}
# defaults — option values used when the workflow step doesn't set them
Check = namedtuple("Check", [
    "id", "title_key", "help_key", "section", "needs", "defaults", "run",
])

CHECKS = {
    "tables.caption_present": Check(
        "tables.caption_present", "review.tables_caption_present",
        "review.tables_caption_present_help", "tables", set(),
        {"exempt_titles": ["List of Participants", "Liste des participants"]},
        check_table_captions_present,
    ),
    # ...
}

# run(context, options) -> CheckResult
```

- `options` is the library default merged with the workflow step's options, so
  a CSAS and a Secondary workflow can share one check with different settings.
- A check whose `needs` can't be met at run time (no template for this
  workflow, Process ID blank, no second document) returns `skipped` with the
  reason, or downgrades to `manual` where §3.1 says so. It never fails the run.
- `FIXES` is the same idea for bucket A: a dict of `Step` factories wrapping the
  existing pipeline passes plus the new safe fixes (§10 step 5).
- Check ids are **stable**: they are stored in workflow rows and in
  `review_runs`. Retiring a check means leaving a stub that reports `skipped:
  retired` until no workflow references it.

### 12.5 Schema changes (extends §8)

Additive, applied by `_migrate()` as v6 to v7, following the existing
self-healing pattern.

```sql
-- workflows: which page lists it, and workflow-level settings.
ALTER TABLE workflows ADD COLUMN task TEXT NOT NULL DEFAULT 'proofread';
ALTER TABLE workflows ADD COLUMN options TEXT;     -- JSON, see below
ALTER TABLE workflows ADD COLUMN status TEXT NOT NULL DEFAULT 'published';
                                                   -- 'draft' | 'published'

-- workflow_steps: what a step points at beyond a prompt, and its settings.
ALTER TABLE workflow_steps ADD COLUMN target TEXT;    -- FIXES / CHECKS key
ALTER TABLE workflow_steps ADD COLUMN options TEXT;   -- JSON
ALTER TABLE workflow_steps ADD COLUMN optional INTEGER NOT NULL DEFAULT 0;
```

Workflow-level `options` for a format review workflow:

```json
{
  "publication_type": "csas",
  "stage": "pre_translation",
  "template_families": ["advisory_response_report", "research_document"],
  "metadata_source": "dmapps",
  "show_on": ["format_page", "translate_before"]
}
```

- `requires_source` is reused for format review to mean *needs the
  other-language document* (the post-translation EN + FR case). Same column,
  same meaning: "this workflow compares against a second document".
- `stage` is a label for grouping and for the Translate page (§3) to filter
  on; the engine itself doesn't branch on it.
- `template_families` restricts the template dropdown to the families this
  publication type uses, and is empty for a process with no template.
- `optional` steps render with a per-run toggle (on by default) so a reviewer
  can skip, for example, live hyperlink testing.
- `status` gives the ROADMAP's draft, test, publish flow. Only `published`
  workflows appear on regular pages.

`review_runs` (§8) gains `workflow_slug` and stores a **snapshot of the step
list** inside `results_json`, since workflows are edited in place and not
versioned. A run from last spring stays readable after the workflow changes.

### 12.6 Seeded workflows

Seeded by extending `scripts/seed_prompts.py` (it already seeds workflows
idempotently), from the §1 triage:

| Slug | Stage | `requires_source` | Content |
|---|---|---|---|
| `csas_pre_translation` | pre | no | Appendix 1: fixes, checks, LLM checks, and manual items, in checklist-section order |
| `csas_post_translation` | post | yes | Appendix 2: the Appendix 1 steps plus the DM Apps insert/verify checks and the EN/FR parity checks |
| `secondary_pre_translation` | pre | no | **Not seeded.** Created when management's process arrives (§12.8) |
| `secondary_post_translation` | post | ? | **Not seeded.** As above; may not exist if Secondary Publications have one stage |

Seeded workflows are `locked` (the column exists), so the shipped CSAS
definitions can't be changed by accident; an admin duplicates one to
experiment.

### 12.7 Sharing between CSAS and Secondary Publications

**Share through the library, not through workflow inheritance.** Both
processes reference the same `CHECKS` entries; differences go in step options
or in reference data. No "Secondary extends CSAS" relationship.

| Approach | Pros | Cons |
|---|---|---|
| **Flat workflows + shared library + Duplicate (recommended)** | Each workflow reads top to bottom in Settings; changing one process can't silently change another; matches how the proofreader workflows already work | A fix to a shared *step setting* must be made in each workflow (a fix to the *check code* applies everywhere automatically) |
| Inheritance (base workflow + overrides) | Change once, applies to both | Hard to read in Settings; an edit to the base changes a process nobody meant to touch; needs override and removal semantics |
| One workflow with per-publication-type conditions | One list to maintain | Branching logic in data; the hardest to validate and test |

To soften the one con, the Settings view can show **"used in N workflows"** next
to each library check, and a small **compare** view (two workflows side by
side, step by step) makes drift visible. Build compare only if drift becomes a
real problem.

**Where the differences are expected to land:**

| Difference | Where it goes |
|---|---|
| Different checklist items | Different steps in the workflow |
| Same item, different expected value (series name, ISSN, caption punctuation, required sections) | Step options, or reference data keyed by family |
| Different Word templates | A new family in `data/format_specs/` (below) |
| Different metadata source | `metadata_source` in workflow options; a new adapter module beside `src/dmapps.py` |
| Genuinely new rule | A new library check (developer) |

**Templates and reference data per family.** Today `doc_styler.load_spec()`
reads one file, `csas_publication.json`, with two families. To add Secondary
Publications:
- Add `data/format_specs/secondary_publication.json` in the same shape (derived
  from its templates by the same script discipline), and have
  `available_templates()` read every `*.json` spec in the folder. Family ids
  must be unique across files.
- Key `review_reference.json` (§6) by family id, so ISSN, forward text, colophon
  boilerplate, and source abbreviations are per family.
- If Secondary Publications have **no** template, the workflow's
  `template_families` is empty and template-dependent checks report `skipped:
  no template for this workflow`. Nothing else changes.

### 12.8 Onboarding a new process document

The procedure for when management delivers the CSAS and Secondary processes,
and for any later process. Most of it is analysis, not code.

1. **Triage** every item into A, B, C, or D, as in §1.1. Record it in the
   comparison matrix (§12.9).
2. **Match against the library.** For each item: *reuse* (an existing check
   fits as is), *configure* (an existing check fits with different options),
   *new LLM check or manual item* (no code), or *new check* (developer).
3. **Reference data.** If the process uses new templates, derive the spec and
   `review_reference` entries. If it needs external metadata, confirm the
   source.
4. **Fixtures.** Add known-good and known-bad documents for the new publication
   type to the test set (§0). New checks get unit tests; the workflow gets one
   end-to-end test on a fixture.
5. **Assemble** the workflow in Settings as a `draft` (or duplicate the closest
   CSAS workflow and edit it), test-run it on the fixtures, then publish.
6. **Diff the CSAS process against today's checklist.** If management's CSAS
   document differs from the Web & Publications checklist, update the seeded
   CSAS workflows in the seed script, not by hand in Settings, so the shipped
   definition stays reproducible.

Expected outcome, to be confirmed: most Secondary Publications items land in
"reuse" or "configure", and the developer work is a handful of new checks plus
reference data.

### 12.9 Process comparison matrix (living)

Fill in as information arrives. One row per checklist section here; expand to
per-item rows in a sibling spreadsheet or table once the real process
documents exist. Legend: **✓** applies as in CSAS · **Δ** applies with
differences · **✗** doesn't apply · **?** unknown.

| Section | CSAS pre | CSAS post | Secondary pre | Secondary post | Notes |
|---|---|---|---|---|---|
| Cover page | ✓ | ✓ | ? | ? | Series and logos may differ |
| Correct citations | ✓ | ✓ | ? | ? | Citation format may differ |
| Colophon | ✓ | ✓ | ? | ? | ISSN and boilerplate per family |
| Bookmarks / navigation | ✓ | ✓ | ? | ? | |
| Throughout the document | ✓ | ✓ | ? | ? | |
| Hyperlinks | ✓ | ✓ | ? | ? | |
| Tables | ✓ | ✓ | ? | ? | |
| Figures | ✓ | ✓ | ? | ? | |
| Citations / references | ✓ | ✓ | ? | ? | |
| Publication metadata (DM Apps) | ✗ | ✓ | ? | ? | Source for Secondary unknown |
| EN/FR parity | ✗ | ✓ | ? | ? | |

### 12.10 Validation rules

Checked when an admin saves a workflow in Settings, and again at run time (a
row can go stale if the library changes underneath it):

- The step's `target` exists in `FIXES` or `CHECKS`, or the named prompt is
  active. A missing target shows as a warning in Settings and `skipped` at run
  time.
- A check that needs `doc_other_language` can only sit in a workflow with
  `requires_source`.
- A check that needs `template` warns if the workflow's `template_families` is
  empty.
- All `fix` steps come before any `check`, `llm_check`, or `manual` step, so
  checks see the fixed document (§4). Order-dependent fixes use `locked_order`,
  as the lexical step does.
- A target appears at most once per workflow.
- `manual` steps need `title_en` and `title_fr`.

Keep these in one function per task (beside today's `_validate_step`) so the
Settings view and the runner share them.

### 12.11 UI changes (revises §2 and §3)

- **Format page, review mode.** The "Review stage: pre / post" radio in §2
  becomes a **workflow dropdown** listing published `format_review` workflows
  with their descriptions. The page then shows only the inputs the chosen
  workflow needs: the second-language upload if `requires_source`, the Process
  ID field if `metadata_source` is set, the template radio limited to
  `template_families`, and a toggle per optional step.
- **Translate page (§3).** Before translation, offer workflows whose
  `show_on` includes `translate_before`; after the proofreader, those with
  `translate_after_proofread`. No CSAS slugs hard-coded in the page.
- **Settings, Workflows.** Filter by task. For `format_review`, the step editor
  offers a library picker (grouped by section, with each check's help text and
  "used in N workflows"), an options editor driven by the check's `defaults`,
  and a plain form for manual items. Draft, test-run on an uploaded sample,
  publish.
- **Report.** Grouped by the step's section, in workflow order, using the §5
  status vocabulary. The report header names the workflow, so a saved report
  says which process it followed.

### 12.12 Deliberately left out

- **Workflow inheritance** (§12.7).
- **Conditional steps** ("only if Research Document"). Use the template
  family: template-specific checks already skip when they don't apply. Revisit
  if a process needs real branching.
- **User-defined deterministic logic** (regex checks typed into Settings).
  Tempting, but brittle and hard to test; an LLM check or manual item covers
  the gap until a developer writes the real check.
- **Cross-workflow dependencies** ("post requires pre to have passed"). The
  `review_runs` link from §8 shows the pre-run's flags; it doesn't gate.

### 12.13 Revised build order (supersedes §10)

The plumbing goes in early, while there is only one consumer, so CSAS is built
as data from day one and Secondary Publications slot in without rework. The
Settings *editor* waits until a second workflow is real.

1. **Engine skeleton** (§10 step 1) with the §12.4 registry: `CHECKS`, `FIXES`,
   `needs`, merged options, and the runner reading its step list from a
   workflow row.
2. **Schema v7** (§12.5) and the per-task step-kind validation (§12.10). Seed
   `csas_pre_translation` with the steps that exist so far.
3. **Bucket B checks** (§10 step 2), each added to the seeded CSAS workflows as
   it lands.
4. **Report renderer and the Format-page review mode** with the workflow
   dropdown (§12.11). Usable end to end.
5. **Reference data** (§10 step 4), keyed by family; `available_templates()`
   reads every spec file in the folder.
6. **Bucket A extensions** (§10 step 5) as `FIXES` entries.
7. **LLM tier** (§10 step 6) as `llm_check` steps; **manual items** as
   `manual` steps with their text in options.
8. **DM Apps integration** (§10 step 7) and `csas_post_translation`.
9. **Settings editor for format review workflows**: library picker, options
   form, manual-item form, draft, test-run, publish, and duplicate.
   *Trigger: management's processes arrive, or a second workflow is needed.*
10. **Onboard management's CSAS and Secondary processes** (§12.8): update the
    CSAS seed if needed, build Secondary workflows and reference data, add the
    new checks they require.
11. **Translate-page wiring** (§10 step 8) via `show_on`.
12. **`review_runs`** (§10 step 9) with `workflow_slug` and the step snapshot.
13. *(phase 2)* In-document Word comments (§10 step 10); workflow compare view
    if drift becomes a problem.

**Added effort over §10:** about 4 to 6 days for steps 2 and 9 together (the
schema, validation, and editor), most of which the ROADMAP already counts under
No-Code Extensibility. Each further process is then roughly a week of analysis
and fixtures plus whatever new checks it needs, rather than a page rewrite.

### 12.14 Questions for management

- Do the documented CSAS and Secondary processes have the same two stages
  (before and after translation)? Who performs each?
- Do Secondary Publications have their own Word templates, series names, ISSNs,
  and colophon boilerplate? Where are the current versions?
- Where does Secondary Publication metadata live (DM Apps, or elsewhere), and
  what is it keyed by?
- Is the documented CSAS process the same as the Web & Publications checklist
  in `data/Templates2026/How To Conduct Format Review of Documents.docx`, or
  does it supersede it?
- Should the app's report follow the process documents' own section grouping
  and wording, so it maps 1:1 to what reviewers already use?
- Are there other publication types expected after these two?
