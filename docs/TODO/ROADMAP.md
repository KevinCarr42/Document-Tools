# Roadmap

*Updated 30 November 2026.*

**Goal.** An extensible, no-code document tool that translates, edits,
proofreads, and formats. Code supplies the building blocks; admins assemble
and tune them in Settings, and the database, not the code, defines workflows.

## Status

| Feature | Status |
|---|---|
| Cost visibility, with anonymous usage IDs | ✅ Done |
| Progressive proofreading | ✅ Done |
| Formatting pipeline | ✅ Built; testing on real documents and team decisions outstanding |
| No-code extensibility | 🟡 Done for formatting; proofreading workflows only partly |
| Template support | ⏸ Not started |
| Permissions | 🟡 Stopgap only; Entra ID sign-in deferred |
| Chatbot: workflow-builder assistant | ⏸ Not started; only if admins find Settings too hard |
| Chatbot: document-editing agent | ❌ Abandoned |

Running costs below are from `docs/eval_reports/07_final_report.md` (CAD,
about 100 documents a year, about 6,000 words each): a full proofread is about
\$0.26 a document with Terra and \$0.61 with Sol (low).

---

## Cost visibility — ✅ done

Built in `3bc874c` (6 November 2026):

- CAD prices per model in `src/helpers.py`, with every LLM call's tokens and
  cost logged to the `runs` table.
- A cost estimate before Proofread and Summary runs.
- Settings → Costs shows spend by month and by task, and counts distinct users.
- Anonymous usage IDs: a random ID in a browser cookie, logged with each run
  (`usage_ids`). It counts users; it is not identity.

Prices are updated by hand when Azure changes them.

---

## Progressive proofreading — ✅ done

Built in `0144405` (6 November 2026). After a proofread, the user can
**Refine** with an extra instruction:

- Only the affected paragraphs are re-run (matched on the instruction's
  terms, or picked by the user).
- The default is the high mode (Sol (low)); Astra is an explicit "max" option
  only, since the evaluation found it no better for up to 5 times the cost.
- A refinement that removes a glossary term is flagged.
- **Add to glossary** turns a term-pair instruction into a glossary entry.
- Refinements and their cost are logged.

Not built: progressive *formatting* (refining the format checker's AI checks).
It isn't needed so far; the AI checks are advisory and short.

---

## Formatting pipeline — ✅ built, in testing

Built from 6 to 30 November 2026, following `FORMAT_REVIEW_PLAN.md`. See
`FORMAT_NEW_FEATURES.md` for what's in it, `FORMAT_CHECKLISTS_PLAN.md` for
status, and `FORMAT_OPEN_QUESTIONS.md` for what's waiting on others.

- Checklists are workflows stored as data, built from about 25 rule types.
  Each rule is a fix, a check, an AI check ("check this"), or a manual tick
  box. Publication types, layouts, and reference lists are data too.
- The checklist is tracked in the app (`format_runs`), with downloadable
  Word reports and findings as Word comments.
- Seeded workflows for secondary publications and CSAS, a separate author
  app, and Translate page hooks.
- The AI tier is built and tuned on the real model.

**Still to do:** test on real secondary submissions and CSAS pairs, connect
DM Apps once its endpoint exists, and settle the team's open questions
(including whether to check the PDF itself).

---

## No-code extensibility — 🟡 partly done

The rule stands: *code provides step kinds; the database composes them.*
A new kind of step still needs a developer.

**Done:**
- Workflows have a `task` column (proofread or format), an audience (staff,
  author, or both), and a publication type.
- For formatting, everything in the plan: drafts, test runs on a document,
  publishing, versions and restore, validation, export and import, and
  delete and restore. Users pick a workflow from one dropdown; editing lives
  in Settings.
- Versioned prompts, per-task model assignments, and the glossary tables are
  editable in Settings.

**Not done, and only worth doing when a need appears:**
- Workflows for the Summary and Translate pages.
- Per-step model mode and options for proofreading steps.
- Draft, test, and publish, and export and import, for proofreading workflows,
  prompts, and glossaries.

---

## Template support — ⏸ not started

Help maintainers create, upload, and review the Word templates the format
checker compares against. A few templates change every year, so each part
should handle a new yearly version:

- **Check the template itself** for formatting issues before it is used.
- **Review what changed** from the previous version.
- **Derive the styles from the template.** Today the "Template styles" pass
  uses the hand-curated `data/format_specs/csas_publication.json`, so a new
  template version needs a developer. Moving it into `templates.derived`
  (`FORMAT_REVIEW_PLAN.md` §K.11) would remove that step. Keep the curated
  spec as the fallback, and compare derived against curated for all ten
  templates before switching.

Deferred on 1 December 2026.

---

## Permissions — 🟡 stopgap, sign-in deferred

**In place** (`1d6fb4c`): an "admin mode" switched on by a key sequence,
stored in a browser cookie, hides the Settings views that are easy to break by
accident. It is not security: anyone can turn it on.

**Deferred:** Entra ID sign-in through `st.login`, with User and Admin roles
checked on every write. It needs IT to register the app (redirect URI, HTTPS,
and a client secret). Dev: 3 to 5 days once IT delivers. Revisit only if a
shared setting gets broken in practice, a named audit trail is required, or IT
offers the registration.

---

## Chatbot

### Workflow-builder assistant — ⏸ not started

An assistant in Settings that drafts rules or prompts from a description,
for the admin to test and save as a draft. It never edits documents or
publishes. Dev: 1 to 2 weeks; running cost about \$1 to \$5 a year.

Build it only if admins find the Settings editors too hard. The formatting
editors now use plain forms throughout, which makes this less likely.

### Document-editing agent — ❌ abandoned

A chat agent that edits the document with tools. Not building it: it is the
largest build, its cost is hard to cap (\$25 to \$300+ a year), its changes are
harder to trace than a workflow run, and what it would do is already covered by
progressive proofreading, the format checker, and the existing buttons.
Revisit only on repeated, specific demand that those don't meet.

---

## What's next

1. **Format checker testing** on real documents, and the team's answers in
   `FORMAT_OPEN_QUESTIONS.md`.
2. **DM Apps connection**, when the endpoint exists.
3. **PDF checking**, if the team chooses it.
4. Everything else waits for a concrete need: proofreading workflow
   extensions, the builder assistant, and Entra ID sign-in.
