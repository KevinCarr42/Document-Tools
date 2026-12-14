# Format checker: what's new since `checkpoint_6`

*6 to 30 November 2026.*

## The checker

- **Checklists as data.** Each checklist is a workflow stored in the database, built from about 25 reusable rule types. Rules are fixes, checks, AI checks ("check this"), or manual tick boxes. Every save is a version that can be restored.
- **Seeded workflows** for secondary publications (author and processing) and CSAS (regional copyedit, pre-translation, and final), plus the old cleanup options.
- **Document layouts and reference lists** say where each part of a document is and hold the values that change (series, ISSNs, copyright text, and catalogue prefixes).
- **New checklists folded in:** *How To Conduct Format Review* and *How to Finalize PDFs*.
- **New automatic checks:** captions, links, underline, alt text, species-name italics, address markers, roman numbering, running headers, the RES foreword and "Published by" text, cover address line breaks, reference order, and document Title, Author, and Keywords (with a fix).
- **Template comparison:** FSAR and FSRR use their own templates. Proceedings are added as a document type.
- **AI checks** tuned on the real model; every planted fault was found.

## Screens

- **Format page:** pick a workflow, run it, and download the fixed document, the report, or a copy with findings as Word comments. Earlier runs can be reopened.
- **Author app:** authors check their own document and download a corrected copy.
- **Translate page:** offers a format check before translating, and a two-language comparison after.
- **Settings → Formatting:** maintainers edit everything without code:
  - workflows, including their options, input boxes, and moving rules between stages, and deleting or restoring workflows;
  - lists, including creating lists and editing their columns;
  - templates and AI prompts;
  - document layouts, now in a form instead of structured text;
  - export, import, and history.

## Behind the scenes

- **DM Apps metadata** can fill the report number, ISBN, catalogue number, and dates, once the endpoint exists.
- **Docker:** one image runs either app. The database lives on a volume, and a new database gets the glossary at start-up.

## Optional, under discussion

These are not built, or are built with a default that may change:

- **PDF checking (and possibly fixing)** of the finished PDF, instead of tick boxes.
- **Proceedings:** values to confirm, or remove if the series is deprecated.
- **Fixes for authors** (on now) and the **regional checklist on the author app** (offered now): waiting on the Science Publications team.
- **Splitting the Format Review items** into their own workflows.

Moving the CSAS style spec into the stored templates is deferred to Template support in `ROADMAP.md`. What's still to confirm with the Science Publications team is in `FORMAT_OPEN_QUESTIONS.md`.
