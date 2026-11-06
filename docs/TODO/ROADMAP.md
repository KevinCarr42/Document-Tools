# Roadmap

**Goal.** An extensible, no-code document tool that translates, edits,
proofreads, and formats. Each feature below should do two things at once: add
capability, and make the app simpler for the people using it. The long-term aim
is for the database, not the code, to define workflows: code supplies the
building blocks, and admins assemble and tune them in Settings.

Each section has the same shape: **Plan**, **Pros**, **Cons**, **Benefits**,
**Cost**, and **Recommendation**. The implementation order is at the end,
including what we should *not* build.

---

## Cost basis

Every running-cost figure below is built from the measured numbers in
`docs/eval_reports/07_final_report.md` (CAD, our discounted Azure price,
about 100 documents a year). A "document" is the average of the three Tier 2
test reports, about 6,000 words of body text. Costs scale linearly with both
volume and length: at 300 documents a year, triple them; a 10,000-word
document costs about 1.7 times the per-document figures (about \$0.44 with
Terra, about \$1.05 with Sol (low)).

| Unit | Measured / derived cost |
|---|---|
| Full-document proofread, Terra (default) | about \$0.26 per document (\$26 a year) |
| Full-document proofread, Sol (low) | about \$0.61 per document (\$61 a year) |
| Full-document proofread, Astra | **estimated** \$1.50 to \$3 per document (eval: "up to 5 times the cost" of Sol (low) for no measurable gain) |
| Plain-language summary, Astra / Sol (low) | under \$0.20 / \$0.02 to \$0.04 per summary |
| Re-running the model evaluation | under \$25 per run |

Developer effort is given in working days or weeks for one developer and is a
rough estimate. "Running cost" means Azure model spend only; hosting is
unchanged by any item here.

### Summary

| Feature | User benefit | Dev effort | Running cost (100 docs/yr) | Recommendation |
|---|---|---|---|---|
| Cost visibility (cross-cutting) | Medium | 2 to 4 days | \$0 | Do first |
| Permissions and privilege levels | Low for now | 3 to 5 days, plus IT involvement | \$0 | Future item; anonymous usage IDs in the meantime |
| Progressive proofreading | High | 1 to 2 weeks | \$2 to \$20 targeted; up to ~\$600 if misused | Do second |
| No-code extensibility | High (long term) | 2 to 4 weeks, incremental | \$0 itself; each added LLM step about +\$26 | Do, driven by the formatting pipeline |
| Formatting pipeline | Highest | 3 to 5 weeks core; 8 to 12 weeks full | \$0 to \$5 | Do; deterministic core first |
| Chatbot: workflow-builder assistant | Medium | 1 to 2 weeks | \$1 to \$5 | Optional, later |
| Chatbot: document-editing agent | Uncertain | 4 to 8 weeks | \$25 to \$300+, hard to cap | Do not build |

---

## Cost visibility (cross-cutting)

Small, but it makes every other section's cost claims checkable, so it goes
first.

**Plan.**
1. Add a per-model price (per 1,000 input and output tokens) to each `MODELS`
   entry in `src/helpers.py`.
2. Log the token usage the Azure response already returns, per run, to a small
   `runs` table (task, model, tokens, estimated cost, user once permissions
   exist).
3. Before an LLM run, show an estimate from the word count ("about \$0.26 with
   Terra, about \$0.61 with Sol"). Show a warning before anything over a
   configurable threshold (for example \$1).
4. A Settings view listing spend by month and by task.
5. Record the anonymous usage ID (see Permissions) on each run, so the same
   table also counts distinct users.

**Pros.** No new dependencies; the usage data is already in every response; a
single table.

**Cons.** Prices must be updated by hand when Azure changes them; the estimate
before a run is approximate (output length varies).

**Benefits.** Users see the cost of choosing the high-quality mode before they
click it. Management gets real numbers instead of projections. Runaway
workflows (see No-Code Extensibility) are caught early.

**Cost.** Dev: 2 to 4 days. Running: \$0. Testing: unit tests only.

**Recommendation.** Do first. It is the cheapest item here and the guardrail
for the expensive ones.

---

## No-Code Extensibility

**Where it stands.** Already partly built: versioned prompts, workflows of
ordered steps (`prompt` and `lexical` step kinds), per-task model assignments,
and the five glossary tables are all editable in Settings. But workflows only
drive the proofreader, and a step can't choose its own model or options.

**Plan.** The rule: *code provides step kinds; the database composes them.*
No-code users can combine, order, configure, and prompt steps. They cannot
create new deterministic logic. A genuinely new kind of step still needs a
developer, and we should say so plainly in the UI and the docs.
1. **Workflows for every task.** Add a `task` column to `workflows` so the
   Format, Summary, Translate, and (later) Review pages each list their own
   workflows. Register each page's existing passes (format, spec, localize,
   finalize, shrink, summary, and later each format-review check) as step kinds
   in a registry like `STEP_HANDLERS`.
2. **Per-step settings.** A model mode (fast or high) and a small JSON
   `options` column per step, rather than a new column for every setting.
3. **Draft, test, publish.** A workflow starts as a draft, can be test-run on a
   sample document (with the cost estimate shown), and only appears to regular
   users once published. Shared validation rules (for example "lexical runs
   last", "this check needs EN and FR") apply to every step kind.
   Published shared workflows stay locked, so nobody changes what others run
   by accident.
4. **Export and import** workflows, prompts, and glossaries as JSON, for backup
   and for moving between deployments.
5. **Two faces.** Regular users see one "Workflow" dropdown per page with plain
   descriptions. Building and editing lives in Settings, away from the
   everyday pages. This is what keeps "more extensible" from becoming "more
   complicated". Restricting Settings to admins is a future item (see
   Permissions).

**Pros.** Builds on tables and Settings views that already exist. Every later
feature (format workflows per publication type, progressive proofreading,
the builder assistant) becomes rows instead of releases. Versioning and audit
come for free from the prompt model.

**Cons.** A generic engine is harder to test than page-specific code. Users can
build workflows that are broken or expensive (mitigated by test runs, cost
estimates, and validation). Schema migrations in `_migrate()` get more
involved. Settings grows. Without the user/admin split, the app would get
harder to use, not easier.

**Benefits.** Management's upcoming workflows (CSAS publications compared with
Secondary Publications) can be added without a code release. Subject-matter
staff own the prompts and glossaries, as they own the style guide today.

**Cost.** Dev: 2 to 4 weeks, spread across the features that need it. Running:
\$0 for the engine; every LLM step an admin adds to a workflow adds roughly one
full-document pass (about \$0.26 per document with Terra, about \$26 a year).
Testing: unit tests; no model evaluation needed for the engine itself.

**Recommendation.** Do it, but incrementally, with the formatting pipeline as
its first real consumer. Do not build a general engine ahead of a concrete
need; generalize one page at a time.

---

## Formatting Pipeline

**Plan.** Follow `docs/TODO/FORMAT_REVIEW_PLAN.md`: deterministic first, with
the LLM as a narrow, advisory second tier.
1. **Categories.** Every checklist item goes into one category, and the
   category decides how the app handles it:

   | Category | Handled by | User sees |
   |---|---|---|
   | Automated fix | Existing pipeline `Step`s | "Fixed: N items" |
   | Automated check | Deterministic scanner | Pass / problem, with locations |
   | LLM-assisted check (optional) | Small prompts over a snapshot (titles, headings, captions) | "Check this", with quoted evidence |
   | Manual checklist item | Nothing; help text only | A checkbox to tick |

   Order-dependent items (for example "mark TOC dirty after heading fixes")
   use the same `locked_order` mechanism as the lexical step.
2. **Workflows as data.** Each publication type (CSAS, Secondary, and others
   management provides) is a workflow row listing its checks and which are
   optional. Adding a publication type is a Settings change, not a release.
3. **Tracking the checklist.** Options:

   | Option | Pros | Cons |
   |---|---|---|
   | **In-app checklist (recommended)** | State saved per document (`review_runs` table); resumable; pre-translation findings visible during post-translation; auditable | Without sign-in, *who* ticked an item is only an anonymous ID or a typed name (see Permissions); more UI work |
   | Excel export | Familiar; sortable; easy to attach in SharePoint | State lives outside the app and drifts; no link back to findings |
   | Text file | Trivial to build | No structure, no state, no tracking. Not recommended |

   Recommended: in-app as the record of truth, with a downloadable Word or
   Excel report for the SharePoint task comment.

**Pros.** Most checklist items (about 40 of 58) can be checked deterministically:
reliable, repeatable, and free to run. It reuses the existing format passes.
LLM output is advisory, so a wrong judgment costs a reviewer a glance, not a
damaged document.

**Cons.** Blocked on outside inputs: management's workflows, the DM Apps
endpoint (for metadata checks), and a set of known-good and known-bad test
documents. The surface is large. Word page numbers aren't in the XML, so
locations are approximate. Checks must be maintained when templates change.

**Benefits.** The largest time saving in this roadmap for the Web &
Publications team, and consistent review results across reviewers.

**Cost.** Dev: 3 to 5 weeks for the deterministic core (plan steps 1 to 3);
8 to 12 weeks for the full plan. Running: \$0 for the deterministic checks;
the LLM tier on small snapshots is **estimated** at \$0.01 to \$0.05 per
document with Terra, under \$5 a year. Testing: the main cost is staff time to
assemble fixture documents; tuning the LLM prompts is roughly \$25 to \$50.

**Recommendation.** Do it. Start the deterministic core now against the one
checklist we already have, and keep the publication-type split as data so
management's workflows slot in when they arrive. Build the LLM tier last and
keep it optional. Do not fold whole-document agentic formatting (root
`ROADMAP.md` §c) into this: it costs more and is riskier than checking.

---

## Chatbot

"Chatbot" covers two very different products, with very different costs and
risks. Evaluate them separately.

### A. Workflow-builder assistant

**Plan.** In admin Settings, an admin describes what they want ("a pass that
checks every table caption is in sentence case"). The assistant drafts the
prompt and workflow rows using the registered step kinds. The admin previews
the draft, test-runs it on a sample document, and saves it as a draft
workflow. The assistant never edits a document and never publishes.

**Pros.** Lowers the barrier to the no-code tools. Its output is reviewable
data with a test run, not invisible edits. Small context (step kinds, existing
prompts), so it is cheap.

**Cons.** Depends on the no-code step registry and test runs existing first.
It can write prompts that sound plausible and work badly; only the test run
catches that. Another surface to maintain.

**Benefits.** Admins who aren't prompt writers can still extend the app.

**Cost.** Dev: 1 to 2 weeks after No-Code Extensibility. Running: \$0.01 to
\$0.05 per conversation with Sol (low), about \$1 to \$5 a year.

**Recommendation.** Optional and later. Build it only if admins find the
plain Settings builder too hard to use.

### B. Document-editing agent ("make this tweak", for all tasks)

**Plan.** Root `ROADMAP.md` §d: a chat interface with tool access
(translate, proofread, format, shrink) and an execution loop.

**Pros.** The most flexible option on paper.

**Cons.** The largest build here. Each request that touches the document is
roughly a full-document pass, and an open-ended conversation multiplies that
with no natural cap. Changes are harder to trace and report than a workflow
run, which weakens the human-review guarantee the project rests on. Results
are less repeatable, there is no fixed test set to evaluate against, and
Azure's content filter already trips on scientific text. Most of what it would
do is covered more cheaply elsewhere: tweaks by progressive proofreading,
formatting by the format review, and actions like shrinking images by the
buttons that already exist.

**Benefits.** Uncertain; mostly convenience over existing buttons.

**Cost.** Dev: 4 to 8 weeks. Running: \$0.26 to \$3 per document-touching
request; **estimated** \$25 to \$300+ a year depending on use, and hard to cap.
Testing: the hardest of any item here.

**Recommendation.** Do not build. Cover "tweaks" with progressive
proofreading's custom instruction. Revisit only if users keep asking for things
that neither the workflows nor the refinements can do.

---

## Progressive Proofreading / Formatting

**Plan.**
1. After a proofread, the user can **Refine** with an extra instruction ("you
   keep missing this translation; always use X").
2. The refinement re-runs **only the affected paragraphs** (those matching the
   instruction's terms, or those the user selects from the changes report), not
   the whole document. It runs as a one-off `prompt` step with the user's text
   added to the workflow's prompt.
3. **Glossary shortcut.** When the instruction is really a term pair, offer
   "Add to glossary". A glossary entry is enforced deterministically on every future document,
   which is better than repeating the instruction each time.
4. **Escalation model.** A refinement uses the task's high mode (Sol (low)) by
   default. Astra is available as an explicit option for a targeted
   refinement. The evaluation found Astra no better than Sol (low) at
   proofreading for up to 5 times the cost, so it should not be the automatic
   escalation.
5. Log every refinement instruction (in `runs`), so recurring instructions can
   be turned into prompt revisions.
6. **Progressive formatting** is the same pattern applied to the format
   review's LLM-assisted checks; it comes almost free once that tier exists.

**Pros.** Reuses workflows, prompts, and model modes. Targeting keeps it
cheap and fast. The user stays in control. Each refinement is feedback we can
fold back into the glossary and prompts.

**Cons.** Picking "the affected paragraphs" is the hard part; a bad selection
misses the problem or wastes money. A refinement can undo earlier corrections
(the open question in root `ROADMAP.md` §a). One-off instructions are unaudited
unless logged.

**Benefits.** Fixes the last few problems without the user editing by hand,
and gives the team a steady supply of real-world fixes for the glossary.

**Cost.** Dev: 1 to 2 weeks. Running: a targeted refinement is **estimated**
at \$0.01 to \$0.10 with Sol (low). At two refinements per document that is
\$2 to \$20 a year. The risk to name explicitly: if every refinement re-ran the
whole document on Astra, the same use would cost up to about \$600 a year,
which is why targeting and the Sol default matter. Testing: one evaluation
re-run on refinement cases, under \$25.

**Recommendation.** Do it second, after cost visibility. Ship targeted
refinements and the glossary shortcut first; Astra as an explicit option only.

---

## Permissions and Privilege Levels — future item

**Status.** Deferred. Any Entra ID sign-in needs IT to register the app, and
that isn't worth pursuing yet. Until then every user keeps access to every
setting, including the default model preferences. If one setting becomes a
problem, hide that setting rather than build a permission system.

**In the meantime: anonymous usage IDs (no IT needed).**
1. On a user's first visit, generate a random ID and store it in a browser
   cookie (Streamlit reads cookies through `st.context.cookies`; setting one
   needs a small JavaScript snippet or component).
2. Log that ID with each run in the `runs` table (see Cost visibility). No
   name, email, or IP address is stored.
3. Optionally, let users type a display name in Settings, used only to label
   checklist ticks and prompt edits. It is self-reported and unverified.

This counts distinct users and links one person's runs together. It is not
identity: one person on two browsers counts twice, clearing cookies resets the
ID, and it can't be used to restrict anything. Dev: 1 to 2 days. Running: \$0.

**Plan when revisited.**
1. Sign-in with Entra ID through Streamlit's built-in `st.login` (OIDC;
   supported by the `streamlit>=1.46` we already require, plus Authlib).
2. Two roles to start: **User** and **Admin**, taken from Entra app roles or a
   small local `users` table (email, role).
3. Hide admin views from regular users **and** check the role on every write,
   because hiding a view is not security.
4. Record the signed-in user wherever the anonymous ID was recorded, and on
   prompt and workflow edits (the `author` column already exists).
5. A development bypass (environment variable) so local work doesn't need
   Entra.

**Pros.** No licensing cost; native Streamlit support; single sign-on; no
passwords to store.

**Cons.** Depends on IT: an app registration, a redirect URI, HTTPS hosting,
and a client secret to manage. The timeline is outside our control. Adds a
sign-in step to local development (mitigated by the bypass).

**Benefits.** Protects shared workflows and glossaries from accidental edits,
lets regular users see fewer options, and gives a named audit trail.

**Cost.** Dev: 3 to 5 days once IT delivers. Running: \$0 (Entra sign-in is
included with the existing tenant). The real cost is IT time.

**Recommendation.** Leave it as a future item. Revisit only if a shared
setting gets broken in practice, if a named audit trail becomes a
requirement, or if IT offers the app registration. Build the anonymous usage
IDs alongside cost visibility, since they share the `runs` table.

---

## Recommended implementation order

1. **Cost visibility, with anonymous usage IDs** — days of work, \$0, and it
   makes every later cost measurable.
2. **Progressive proofreading** — high benefit, small build, cheap when
   targeted; adds the glossary-feedback loop.
3. **No-code extensibility, phase 1** — `task` column, step registry for the
   Format page, per-step mode, draft/test/publish. Driven by step 4's needs.
4. **Formatting pipeline** — deterministic core, then publication-type
   workflows as data (as management delivers them), then the optional LLM
   tier and progressive formatting.
5. **Workflow-builder assistant** — only if admins find the Settings builder
   too hard.
6. **Permissions (Entra ID sign-in)** — future item; revisit only if needed
   or if IT offers.
7. **Document-editing agent** — do not build. Revisit only on repeated,
   specific user demand that items 2 and 4 don't meet.

With items 1 to 4 in place, at about 100 documents a year, the expected added
model spend is **under \$50 a year** above today's baseline of about \$36
(proofreading with Terra plus Astra summaries).
