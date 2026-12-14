# UI Review: Document Tools (staff app and author app)

*Reviewed 2026-12-09 against `master` @ `e7b3734`. Screenshots are in `screenshots/`, taken with
Playwright (Edge, 1440 px wide) against a scratch copy of `data/document_tools.db`. That copy had
**low data mode on**, which is why the yellow banner shows on every page.*

**Goal of this review:** make the app as simple and intuitive as possible for no-code users
without losing functionality or flexibility, and shape it so the user guide can stay short.

---

## 0. Summary: the ten changes that matter most

| # | Change | Why | Effort |
|---|--------|-----|--------|
| 1 | **Use the same words everywhere** (workflow, stage, check, prompt, preferred term), and stop showing internal names (`summary_plain_language`, `lexical_default (v2)`, slugs, raw model IDs) | Every extra word is another glossary entry in the guide | S |
| 2 | **Organize Settings by tool** (Proofreading, Formatting, Summarizing, App) instead of "Database" and "References" | Users go to settings with a tool in mind, not a storage concept | S–M |
| 3 | **Move Settings › Workflows into a "Proofreading" settings page** next to its prompts and preferred terms. Replace order numbers with ↑/↓ buttons and generate slugs automatically | The page does little on its own and duplicates the name of the formatting "Workflows" | M |
| 4 | **Give every tool page the same layout:** title → what it does → ① choose → ② upload → ③ options → ④ run → ⑤ results | One pattern to explain in the guide, not six | M |
| 5 | **Format page: replace the dropdown with a grouped picker**, sorted by a sort order admins control, and let users run several workflows in one go (see §3.2) | This is what you asked for, and it fixes how disjointed formatting feels | M–L |
| 6 | **Separate "what to check" from "how to run it"** on the Format page. Stage tick boxes and option tick boxes currently look identical | Users can't tell scope from settings | S |
| 7 | **Restructure the formatting workflow editor around a "Draft / Published" header** and tabs (Checks · Details · Boxes & options · Test · History), with Delete moved to the bottom | Today the actual editor starts below five expanders | M |
| 8 | **Show results in one consistent "Results" card** with a primary download button | Downloads are currently small blue links that are easy to miss | S |
| 9 | **Put all prompts in one place** (Proofreader, Summary, and Formatting AI prompts are three separate screens today) | One concept, one screen | M |
| 10 | **Add an in-app Help page you can search**, with "?" links from every page to its section (see §6) | Covers your user guide request with no new tooling | M |

S = under half a day, M = 1–3 days, L = more than 3 days.

---

## 1. Problems that affect every page

### 1.1 Navigation and page structure

![Translate](screenshots/translate.png)

- **The tab order doesn't follow the document's journey.** Tabs are *Translate · Summarize · Format ·
  Proofread · Shrink · Settings*, but the README describes *Shrink → Translate → Proofread → Format →
  Summarize*. Suggested order: **Translate · Proofread · Format · Summarize · Shrink**, then Settings
  (and Help, see §6). Shrink comes last because Translate and Format already shrink when they need to,
  so on its own it is a utility.
- **Tool pages have no title.** Each page opens with a small grey caption. A no-code user landing on
  `/` sees a pair of radio buttons and an uploader. Add a visible heading ("Translate a document"), a
  one-line purpose, and a small "How this works" link to the Help section.
- **`/translate` shows "Page not found".** Translate is the default page, so its address is `/`, and
  a bookmark or shared link to `/translate` opens a dialog before falling back. Either drop
  `default=True` in favour of a redirect, or make sure no docs or links use `/translate`.
- **Admin mode can't be found** (Konami code). That's fine as a guard against accidental changes, but
  the guide then has to explain a hidden key sequence. Consider a plain **"Show advanced settings"**
  switch at the bottom of Settings, with a warning. It is no less secure than the cookie.

### 1.2 Consistent page anatomy

Right now each tool page orders its controls differently:

| Page | Order today |
|------|-------------|
| Translate | caption → direction → **upload** → shrink option → optional format check → button |
| Summarize | caption → prompt → model → **upload** → cost → button |
| Format | workflow → description → stages → options → inputs → **upload** → button |
| Proofread | caption → workflow → **upload** → *(source upload)* → model → passes → cost → button |
| Shrink | caption → target size → **upload** → button + "maintain quality" beside it |

Proposed common anatomy (one section in the guide covers every tool):

1. **Choose** what to do (workflow, prompt, or direction)
2. **Upload** the document(s)
3. **Options**, with only the ones most people change visible and the rest under "More options"
4. **Run**: one primary button with the cost estimate right next to it
5. **Results**: a bordered card with a success message, a **primary** download button for the
   document, secondary links for reports, and "Start over"

Also:

- **Upload labels are inconsistent.** Some uploaders show a label ("Upload Document to Summarize",
  "Translated document (required)") and some hide it. Always show it.
- **"2GB per file" stays.** Real submitted DOCX files are this large, and users can't be expected to
  shrink images themselves, so the app must accept them and shrink them itself. The only issue is
  that the uploader doesn't say what happens to a large file. Where a smaller size is needed, add a
  caption under the uploader, for example "Large files are fine. Anything over 10 MB is shrunk
  automatically before translating." Do **not** lower `server.maxUploadSize`.
- **Results use `type="tertiary"` download buttons** (blue text links). On a long Format result,
  the download links sit below the full report (see `format_result.png`). Use a primary button for
  the main output and move the download block **above** the long report, or repeat it there.

### 1.3 Model choice and internal names

![Proofread](screenshots/proofread_uploaded.png)

- The radio reads **"Fast (gpt-6-luna-low) · High quality (gpt-6-luna-low)"**. Model IDs mean
  nothing to most users, and in low data mode both options show the same model. Show
  **"Fast · High quality"** only and put the model name in the help tooltip. In low data mode, hide
  the radio and keep the banner.
- **Internal names shown to users:**
  - Summarize › "Summary prompt" shows `summary_plain_language`
  - Settings › Proofreader Prompts lists `lexical_default (v2)`, `target_only_default (v1)`, and
    `translation_default (v1)`
  - Settings › Workflows asks for a "Slug (stable identifier, e.g. 'style_csas')"
  - Export downloads `csas_regional_copyedit.json` (fine for a file, but don't make users type it)

  Give prompts a **display name and description** (bilingual, like formatting workflows already
  have) and generate slugs from the name.

### 1.4 Low data mode banner

- It shows on every page, for every user, but only admins can turn it off. It needs a "why" link
  for everyone else.
- On settings sub-pages the banner is drawn with a toggle beside it, in a narrower box than on the
  tool pages (see `admin_settings_models.png`), so the layout jumps. Draw it the same way everywhere,
  and keep the toggle on the Settings home page only.

### 1.5 Layout widths

Tool pages use a centred `[1, 8, 1]` column. Settings sub-views use the full width, which makes
forms very wide (a 1,300 px "Slug" text box, for example). Use the centred width for forms and keep
full width only for the data tables (preferred terms and lists).

### 1.6 Terminology (biggest lever for a short user guide)

The same idea goes by several names:

| Concept | Names in the UI today | Proposal |
|---------|-----------------------|----------|
| Bilingual term pairs | "Preferential Translations" (Settings button), "Glossary" (refine shortcut, Models › "Glossary checklist"), "Settings > Glossary" in a message that points to a page with no such name, "lexical" (prompt and step kind) | **Preferred terms** everywhere. Fix the `proofread.refine.glossary_exists` message, which tells the user to look for "Settings > Glossary" |
| Instructions to the LLM | "Proofreader Prompts", "Summary Prompts", "AI prompts", "Formatting AI Prompts", French "Suggestions" | **Prompts** (one page, filtered by tool). Note that "suggestions" is a weak French translation of prompt; consider « invites » or « consignes » |
| Ordered things to do | proofreading "Workflows" made of "steps" of "Kind" prompt/lexical; formatting "Workflows" made of "Stages" made of "rules"/"items" | **Workflow → stage → check** for formatting. For proofreading, **workflow → step**. Pick "check" or "item", not both ("Add a rule" vs "What should this item do?") |
| The format checker for authors | "Checklist" (author app), "Workflow" (staff app) | Fine, but say once in Format that "a workflow shown to authors is called a checklist there" |
| Spelling | "Finalise" next to "Localize", "Summarize", and "behaviour" | Choose Canadian spelling consistently (Finalize, Localize) |

---

## 2. Tool pages

### 2.1 Translate

![Translate with upload](screenshots/translate_uploaded.png)

Good: a short flow, an optional format check in an expander, and proofreading offered after the
translation.

- The caption says the file "will be shrunk to ≤10 MB if needed". Good, but it sits above the
  direction radio, away from the uploader. Move it under the uploader as the reassurance line from
  §1.2. Once a file is chosen and it is over 10 MB, the existing `translate.shrink_info` message
  already covers it.
- **"Maximum image size reduction"** is ambiguous: is it a limit or the strongest setting? Rename it
  "Shrink images as much as possible (lower quality)".
- After translating, the proofreading block repeats the Proofread page's controls (model, passes)
  with less explanation. Keep it, but reuse the same component so the two can't drift apart.
- The direction radio has no label. A screen reader hears an unlabeled group. Add the label
  "Direction" (visible or not).

### 2.2 Summarize

![Summarize](screenshots/summary.png)

- The prompt picker shows `summary_plain_language`. Show a display name plus a one-line description
  ("Plain-language summary, about 300 words, for the public").
- The result is a text area **and** a .txt download. Consider a "Copy" button and a .docx download,
  which is what users will actually paste into.

### 2.3 Proofread

- **"Translated document (required)"** is the label even for the *Target-only review* workflow, where
  the document isn't necessarily a translation. Use "Document to proofread".
- **"Maximum proofreading passes"** is jargon. Try "How many times to re-check (1–10)" with help text,
  or put it under "More options" with a sensible default.
- The workflow, model, and passes controls all come before the run button, and none of them changes
  often. Show the workflow and upload, and put the rest under "More options".
- The **refine** section ("Fix something specific") is powerful but dense: instruction, paragraph
  numbers, model, glossary shortcut, and undo. Number the steps ("1. Describe the fix · 2. (Optional)
  limit to paragraphs · 3. Run"). The add-to-glossary expander is a good touch.
- The Proofread workflow dropdown defaults to "Target-only review", while the Translate page
  proofreads with "translation". Default to the workflow most people use.

### 2.4 Format (see §3 for the bigger redesign)

![Format: cleanup](screenshots/format.png)
![Format: result](screenshots/format_result.png)

Good: the result summary line ("15 passed · 2 to check · 0 problems · 6 to confirm by hand"),
"passed" items collapsed into expanders, and confirming the document type and language with "Check
again".

Issues:

- **Stage tick boxes and option tick boxes look identical** and sit in one column (General, Title,
  ..., References, Apply automatic fixes, Use AI...). Put stages in a bordered box titled **"What to
  check"** (collapsed to "All 9 sections" by default, like the author app's "Choose sections"), and
  options under **"Options"**.
- **The "Clean up and apply a template" workflow mixes two models.** It has stage tick boxes *and*
  the old template and localization radios. "Template styles" and "Numbers and punctuation" are
  ticked as stages, but their radios default to "Do not change" and "Leave as-is", so ticking the
  stage does nothing until you change the radio too. Fold each choice into its stage (a stage with no
  choice is off), or drop the stage tick box for stages driven by a choice.
- **Document type is confirmed only after the check.** "Title (RES only)", "Authors (RES only)", and
  "Addresses (RES only)" are ticked by default even for a Science Advisory Report. Detect the type
  and language as soon as the file is uploaded (that should be fast) and pre-tick only the stages
  that apply.
- **"Found: *Name*"** under the table findings is unclear. It is presumably the first cell of the
  table. Write "Table starting 'Name…'" or give the table number ("Table 3").
- **"Check this" vs "problem" vs "to confirm by hand"**: three severities plus a "passed" state is
  fine, but the guide needs a legend. Add a small legend under the summary line.
- **"Earlier checks (1)"** is at the very bottom, below the downloads. Fine for now, but the guide
  should mention it since it's the only way back to a previous report.
- **The download for the corrected document appears only when something was fixed.** If nothing was
  fixed, say "No automatic fixes were needed; your original file is unchanged" so users don't go
  looking for it.

### 2.5 Shrink

A simple page. Make "Maintain image quality" (currently a tick box squeezed beside the button) a
normal option above the button, and say in the success message what changed (for example, "12 images
recompressed").

### 2.6 Author app

![Author app](screenshots/author_app.png)

This is the cleanest page in the project: a clear title, intro, checklist, and upload, with the
language toggle beside the title. **Use it as the model for the staff pages.** Small items:

- Large uploads are already handled well: over the "max document size" setting, the author is
  offered a one-click shrink. Mention that up front under the uploader ("Large files are fine; we'll
  offer to make them smaller") so authors don't shrink images themselves or give up.
- Once the "language" button is pressed, its label should read "English" (it does), but put it in
  the top-right corner, where GC sites put it.

---

## 3. Formatting: making it less disjointed

### 3.1 What's disjointed today

1. **Six workflows in one flat dropdown**, with "Clean up and apply a template" pinned first and the
   rest grouped by `publication_type`, then `sort_order`. **Nothing in the UI sets `sort_order`**:
   new workflows get `max + 10`, so the order is effectively the order they were created.
2. **The workflow names carry the categories** ("CSAS: …", "Secondary publications: …") because the
   picker can't show groups.
3. **Workflows are tied to a stage of the publishing process** (pre-translation, post-translation,
   author check), but nothing on the page tells the user which one to use when.
4. **Templates exist in two places.** The Clean-up workflow offers *CSAS Advisory / Response Report*
   and *CSAS Research Document* (from `data/format_specs`), while Settings › Formatting › Templates
   says "No template has been uploaded for this kind of document" (`admin_settings_formatting_templates.png`).
   **To confirm:** are these the same concept? If the upload screen will replace `format_specs`, say
   so in the UI, or hide the empty screen until it is used.

### 3.2 Options for the workflow picker

**Option A: grouped, sorted picker (small change, recommended first)**

- Use `st.segmented_control` or `st.pills` for the **publication type** (CSAS · Secondary
  publications · Any document), then a second picker for the workflows in that type.
  - Or keep a single selectbox but sort by (type, sort_order) and prefix each option with the type,
    which is what the names do by hand today.
- Add a **sort order** to the workflow editor ("Order in lists": ↑/↓ in an overview table). Prefer
  this to strict alphabetical order: the CSAS workflows have a natural process order (copyedit →
  pre-translation → post-translation), and alphabetical order would put "post-translation" before
  "pre-translation". If you still want alphabetical, make it the default for new workflows and let
  admins override it.
- Show each workflow's description **inside** the picker, as a help line under each option, or as a
  table of cards ("When to use this: before sending to Translation").

**Option B: run several workflows in one go (multi-select)**

You asked for this. The engine already supports it in part: the `include` rule type lets one
workflow include another, and `workflows_including()` tracks the dependency. Two ways to expose it:

| | B1: ad-hoc multi-select on the Format page | B2: "Combined workflows" built by admins with `include` |
|---|---|---|
| UX | Pills or tick boxes; run in the order shown | Appears as one workflow in the picker |
| Report | Grouped by workflow, then stage | Already grouped by stage |
| Fixes | Each workflow's fixes feed the next document | Same engine as today |
| Inputs | Union of the inputs; duplicates (for example, the DM Apps ID) asked once | Defined once by the admin |
| Second document | Must reconcile "required" vs "none" across the selection | Admin decides |
| Duplicated checks | Possible if two workflows check the same thing; needs de-duplication by rule key or just shows twice | Admin avoids them |
| Run record (`format_runs`) | Needs a list of workflow slugs and versions per run, a schema change | No change |
| Guide cost | One paragraph ("tick more than one to run them together") | One paragraph for admins |

**Recommendation:** do **Option A now**, and **B2** for the common combinations (for example, "CSAS:
full check = copyedit + pre-translation"), since it is mostly UI on top of `include`. Do B1 only if
users really mix workflows ad hoc. It touches the run record, inputs, de-duplication, and the
comments document, so it deserves its own design discussion first.

### 3.3 Should proofreading workflows move?

You suggested that Settings › Workflows could move into the proofreader page, or take over some of
the formatting work. What it does today:

![Settings › Workflows](screenshots/admin_settings_workflows.png)

- It opens with **"+ Add new workflow"** selected, so the first thing an admin sees is a creation
  form asking for a slug.
- It edits **two** workflows (*Translation review*, *Target-only review*). Each is a short list of
  steps with an **order number** (collisions give errors), a **kind** (`prompt` / `lexical`), and a
  prompt name.
- Its name collides with **Formatting › Workflows**, which is a much richer editor.

Three paths, from smallest to largest:

1. **Rename and relocate (S):** "Proofreading workflows", placed on a new **Settings › Proofreading**
   page with tabs *Workflows · Prompts · Preferred terms*. Replace order numbers with ↑/↓ buttons
   (as the formatting editor has), show the existing workflow first instead of "Add new", and
   generate the slug from the name. *Recommended now.*
2. **Make it visible from the Proofread page (S):** a small "Edit this workflow" link under the
   workflow description (admins only) that opens the settings page on that workflow.
3. **One workflow concept for both tools (L, discuss first):** a proofreading workflow is a sequence
   of "ask the AI with prompt X" and "enforce preferred terms" steps, while a formatting workflow is
   stages of checks and fixes, including "ask the AI". They could share one editor and one model
   (a proofreading step becomes a stage with one AI or terms check). The user guide would then
   explain **one** editor. It is a big refactor (proofreader pipeline, versioning, the run record),
   so it's worth a pros and cons discussion before any work. I wouldn't do it before the pilot ends.

### 3.4 The formatting workflow editor

![Editor, expanded](screenshots/admin_settings_formatting_workflows_expanded.png)

The editor is capable (versioning, testing, trying a single rule, copying from other workflows,
"What should this item do?" starters, and a "needs a developer" fallback). The issue is **layout and
order**, not missing features.

- **Section navigation looks like a choice.** "Workflows · Lists · Templates · Document layout · AI
  prompts · Export and import · General" is a radio group, so it reads as a setting, not navigation.
  Use `st.tabs`, or a segmented control styled as tabs. Also mark **Document layout** (already warned
  as "Advanced") and **Export and import** as admin-only advanced tabs, placed last.
- **Five expanders come before the editor:** New workflow, History, Name and description, Boxes and
  options, Test, and Delete. The stages and rules start about 1,000 px down. Proposed structure:

  ```
  [Workflow ▾ CSAS: regional…]                 [+ New workflow]
  ┌───────────────────────────────────────────────────────────┐
  │ Published v1 · Shown to: ☑ Staff ☑ Authors                │
  │ ⚠ You have unpublished changes   [Test] [Publish…] [Discard]│
  └───────────────────────────────────────────────────────────┘
  Tabs:  Checks | Details | Boxes & options | Test | History
         └ Checks = stage list (left) + selected check form (right)
  …
  Danger zone: Delete this workflow  (bottom of Details tab)
  ```

- **"Shown to (takes effect immediately)"** is the only setting that skips the draft and publish step.
  That is a special case users must learn. Either make it part of the draft, or keep it immediate but
  put it in the header with the status, as above, so it is obviously different.
- **The up, down, and delete icon buttons have no text.** Their help tooltips exist, but a no-code
  user needs labels ("Move up", "Move down", "Delete") or at least a delete confirmation. Deleting a
  rule right now is one click, though a draft can be discarded.
- **Two radio lists (stages, then rules)** work for 9 stages and ~35 rules. Consider one tree:
  stage headings with their rules indented, and the count on the heading (already present).
- **Every name and help text needs EN and FR before saving** ("Add a rule" fails without both
  titles). This is a real barrier to quick edits. Allow saving with one language and mark the
  missing translation ("FR missing") in the rule list and on publish. Publishing could warn without
  blocking.
- **"Essential for the DFO Library"** sits among generic options and is specific to one workflow
  family. Check whether it should only appear for CSAS and secondary workflows.
- **Rule forms use "Only for these (empty means any): Document type"**. Rephrase as "Run this check
  only for: [any document type ▾]", with "Any" as an explicit option rather than "empty".
- **Regular expression fields** are correctly hidden under Advanced with a warning. Keep it that way.

### 3.5 Lists, Templates, Document layout, AI prompts, General

- **Lists** work well (an editable grid, "Used by", and history). Add a short line explaining *why*
  a list exists ("Workflows read the ISSN, series name, … from here").
- **Document layout** shows "There are none yet" for "Any Word document". That's correct but alarming.
  Explain that "Any Word document" needs no layout.
- **AI prompts**: move them to the shared Prompts page (§0 #9).
- **General** holds the max document size, keeping author findings, and author AI checks. These are
  all **Author app** settings, so rename the tab "Author app" (or move them to a Settings › Author app
  card next to the existing Author App link).

---

## 4. Settings home page

![Settings (admin)](screenshots/admin_settings.png)

Today: *Language · Low data mode · **Database** (Models, Preferential Translations, Proofreader
Prompts, Summary Prompts, Workflows, Formatting, Spending) · **References** (Author App)*.

- "Database" and "References" are implementation words. A no-code user thinks "I want to change
  how proofreading works".
- Each row is a button plus a paragraph, with uneven vertical spacing because the paragraphs differ
  in length. Cards in a grid scan faster.
- The language toggle lives here **and** would be expected in the header. On the author app it's
  beside the title. Put it in the same place on both apps (top-right).

Proposed layout (cards; admin-only items marked ★):

```
Preferences          Language [Français]     Low data mode ★ [on/off]

Proofreading         Preferred terms   ·  Prompts  ·  Proofreading workflows ★
Formatting           Formatting workflows ★ · Lists ★ · Templates ★ · Author app settings ★
Summarizing          Summary prompts
App                  Models ★ · Spending ★ · Author app link
```

With this structure, the guide's Settings chapter is "find the tool you want to change; each card
says what it controls".

Specific pages:

- **Preferred terms** (`settings_glossary.png`): good (tabs, search, and an editable grid). Grey
  out "Save changes" until there are changes (it already looks disabled; make that state obvious),
  and add "Import from spreadsheet" if staff keep these lists in Excel.
- **Prompts** (`settings_proofreader_prompts.png`): an expander per prompt plus a free "Add a new
  prompt" form. Show a description and which workflows use each prompt ("Used by: Translation
  review"), as Lists already does. Warn before editing a prompt that a workflow uses.
- **Models** (`admin_settings_models.png`): clear for admins. The task names ("Glossary checklist")
  need the terminology fix in §1.6.
- **Spending**: no issues found.

---

## 5. Smaller fixes (quick wins)

- [x] `/translate` → "Page not found" dialog (§1.1)
- [x] `proofread.refine.glossary_exists` points to "Settings > Glossary", which doesn't exist (§1.6)
- [x] "Finalise" vs "Localize" spelling (§1.6)
- [x] Hide model IDs in the Fast / High quality radios; hide the radio in low data mode (§1.3)
- [x] "Translated document (required)" label on Target-only review (§2.3)
- [x] Settings › Workflows opens on "+ Add new workflow" instead of an existing workflow (§3.3)
- [x] Format: stage tick boxes visually separate from the option tick boxes (§2.4)
- [ ] Format: "Found: *Name*" wording for tables (§2.4)
  *(Not done: Word comments are placed by matching the excerpt text, so the table number can't be
  added to the excerpt. It needs to go into the finding's message parameters instead, which is a
  bigger change.)*
- [x] Unlabeled direction radio on Translate (§2.1)
- [x] Add a line under the uploaders saying large files are shrunk automatically (keep the 2 GB limit) (§1.2)
- [x] Settings › Formatting sections: tabs instead of a radio group (§3.4)
- [x] Settings home: "Language" heading wraps to "Languag / e" at narrow widths
  (column ratio `[1, 4]`; seen during the first screenshot pass)

---

## 6. User guide

### 6.1 Where it should live

| Option | Search | Bilingual | New tooling | Opens from the app | Notes |
|--------|--------|-----------|-------------|--------------------|-------|
| **A. In-app Help page** (Markdown files in `docs/user_guide/{en,fr}/`, rendered by a `pages/help.py` with a search box) | Simple full-text search over section titles and text, with matches highlighted | Yes, using the app's language toggle | None | `?` links straight to a section (`/help?topic=format-results`) | **Recommended.** Works offline and in Docker, and updates with the app |
| B. MkDocs Material site | Excellent built-in search | Yes (i18n plugin) | New dependency and build step | External link | Best for long manuals; you'd need to host it |
| C. Word or PDF manual | Ctrl+F only | Two files | None | Download link | Goes out of date fastest |

Contextual help is worth more than the manual itself. Each page's "?" should open **its own**
section, and the ~40 existing `help=` tooltips can link to the guide for the long version.

### 6.2 Proposed outline

1. **Start here**: what the app does, the six pages, the document journey (a diagram), and how
   language and low data mode work
2. **Translate a document**
3. **Proofread a document**: workflows, Fast vs High quality, the changes report, and fixing
   something specific (refine), including adding a preferred term from there
4. **Check and fix formatting**: choosing a workflow, what to check, options, reading the report
   (legend: passed / problem / check this / confirm by hand), the commented copy, earlier checks,
   and running several workflows (if built)
5. **Summarize a document**
6. **Shrink a document**
7. **The author app**: what authors see and how to share the link
8. **Settings for everyone**: preferred terms and prompts
9. **Building and changing formatting workflows** *(admin)*
   1. Concepts: workflow → stage → check, with the kinds of check (by hand, text, match, list,
      numbering, parts, tables/figures/links, AI, automatic fix, include)
   2. Create a workflow (copy, from a Word checklist, or blank)
   3. Add and edit checks; "only for" conditions; severity; switching off
   4. Boxes to fill in and run options
   5. Test on a document and try a single check
   6. Draft → publish → history → restore
   7. Who sees it (staff and authors) and the order in lists
   8. Lists, templates, and document layouts (advanced)
   9. Export and import
10. **Changing proofreading workflows and prompts** *(admin)*
11. **Models, spending, and low data mode** *(admin)*
12. **Glossary of terms**: kept short by §1.6
13. **Troubleshooting**: file too large, translation errors, "nothing was fixed", stale test results

### 6.3 App changes that shorten the guide

Each change below removes a section or a "but" from the guide:

| App change | Guide text it removes |
|------------|-----------------------|
| One word per concept (§1.6) | The glossary shrinks from ~25 entries to ~10. No more "Preferential translations, also called the glossary, also called lexical constraints…" |
| Same page anatomy (§1.2) | One "How every tool page works" section instead of a walkthrough per page |
| Settings grouped by tool (§4) | "Where do I change X?" becomes obvious |
| Proofreading workflows next to their prompts, with ↑/↓ instead of order numbers and auto slugs (§3.3) | Explanations of slugs, order collisions, locked orders, and step kinds |
| One Prompts page (§0 #9) | Three near-identical sections become one |
| Editor header with Draft / Published state and Publish (§3.4) | The draft vs publish vs "takes effect immediately" caveats |
| Saving with one language allowed (§3.4) | "Why won't my rule save?" in Troubleshooting |
| Type detection on upload (§2.4) | "Untick the RES-only stages for SAR documents" |
| Visible "Show advanced settings" (§1.1) | Explaining a secret key sequence |
| Clean-up workflow without the stage-plus-radio overlap (§2.4) | "Ticking Template styles does nothing unless you also choose a template" |

---

## 7. Suggested order of work

1. **Quick wins** (§5): about a day; no design decisions needed.
2. **Terminology pass** (§1.6): decide the words once, then update `src/i18n.py` (EN + FR).
   **Done 2026-12-10:** "Preferred terms" / « termes privilégiés » everywhere; formatting workflows
   are workflow → stage → **item** (« élément »), never "rule"; prompts are « invites » in French
   (« consigne » stays the word for a Refine instruction); proofreading step kinds show as
   "AI prompt" and "Preferred terms"; "Localize". Merging the prompt pages is left to step 3.
3. **Settings home by tool, and Settings › Proofreading** with workflows, prompts, and preferred
   terms (§3.3 option 1, §4).
   **Done 2026-12-10:** the home page is cards grouped by tool (Preferences · Proofreading ·
   Formatting · Summarizing · The app · Advanced) instead of a separate Proofreading page with tabs.
   Each card opens its page directly, and the Formatting cards open the matching tab. "Workflows" is
   now "Proofreading workflows": steps move with ↑/↓ (the preferred terms step stays last), new
   steps go above it, and a new workflow's identifier comes from its name. Later: each proofreader
   prompt says which workflows use it (summary prompts say they're offered on Summarize), with a
   warning when several share it, and the delete confirmation names them. The language button is now
   pinned top-right in the header on both apps, and Settings no longer has one.
4. **Format page:** "What to check" vs "Options", the grouped picker with sort order, and type
   detection on upload (§2.4, §3.2 A).
   **Partly done 2026-12-10:** "What to check" is a collapsed box titled with the count ("9 of 9
   sections"); a stage driven by one choice (Clean-up's template and number format) shows the
   choice instead of a tick box and runs only when something is chosen; a legend sits under the
   report's summary line (staff and author apps); "No automatic fixes were needed" replaces the
   missing download. The grouped picker was dropped: admins set one order (decision 2). **Open:**
   type detection on upload. The "(RES only)" stages already skip themselves on other types
   (`applies_when`), so the gain is only a correct default tick, and detecting means reading the
   document in a subprocess before the check (memory, for 2 GB files).
5. **Workflow editor layout** (§3.4).
   **Partly done 2026-12-10:** the picker has New workflow, Order in lists, and Restore beside it
   (popovers); status, publishing, and "Shown to" share one box; the rest is in tabs (Stages and
   items · Name and description · Boxes and options · Test on a document), with Delete at the
   bottom of Name and description; the move and delete buttons have text labels; "Only for these
   (empty means any)" is "Run only for: [Any]". From §3.5: General is renamed "Author app", Document
   layout and Export and import come last, and a kind of document with no layout says that's
   expected. Also: the "← Settings" back button no longer wraps. **Open:** one tree instead of two
   radio lists; saving with one language and marking the missing translation (touches validation
   and publish); whether "Essential for the DFO Library" should show only for CSAS and secondary
   workflows (a content decision); AI prompts on the shared Prompts page.
6. **Help page and guide** (§6), written *after* steps 2–5 so it describes the simpler app.
   **Done 2026-12-10:** the English guide was checked against the app after steps 2–5, and the
   French guide (`docs/user_guide/fr/`, same 12 chapters) uses the French app's labels. **Open:**
   the French app says "SCCS" in the Clean-up template strings (`format.template_*`,
   `format.report_spec_title`) but "SCAS" in the workflow names and link checks; pick one.
7. **Page anatomy pass** (§1.1, §1.2, §2.3, §2.5). **Done 2026-12-10:** tabs in journey order
   (Translate · Proofread · Format · Summarize · Shrink); every tool page has a title, caption, and
   Help link (`page_header`); every uploader shows its label; results sit in a bordered box with a
   primary download button; Proofread defaults to *Translation review* and puts model and passes
   under "More options"; Shrink's "Maintain image quality" is a normal option above the uploader.
   Later the same day: Refine's fields are numbered (1. Instruction, 2. Paragraphs), and Summarize
   offers a Word download (the .txt stays as a second link). "Translated document (required)" is
   kept, since that label only shows for *Translation review*; *Target-only review* already says
   "Document to proofread". **Open:** a "Start over" button, a Copy button for the summary, and
   Shrink's "N images recompressed" message (done: the page compares image fingerprints before and after,
   so `run_shrink` is unchanged).
8. **Discuss next:** combined workflows (§3.2 B2 vs B1) and the shared workflow model (§3.3 option 3).

## 8. Decisions (answered 2026-12-09)

1. **Templates (§3.1 #4):** Settings › Formatting › Templates is for **building and checking template
   files** and for creating new specs (JSON) for current templates. It does not replace the Clean-up
   workflow's built-in templates. The task isn't well defined yet, so split it into two stages:
   **upload a new template**, then **check the new template**. Two needs drive it: giving authors
   the DOCX templates, and updating the app when Science Publications updates a template.
2. **Workflow order (§3.2):** **set by admins**, not alphabetical. **Done:** Settings › Formatting ›
   Workflows has an "Order in lists" panel with ↑/↓ buttons. The order is one sequence across all
   workflows (no longer grouped by publication type), applies to the Format page and the author app,
   and takes effect immediately. A published Clean-up workflow follows the order too; the built-in
   clean-up options stay first only when there is no Clean-up workflow.
3. **Multi-select (§3.2 B):** **on hold for team discussion.** The current leaning is to allow any
   combination and to save combinations in the database so the whole team can use groups others
   defined. Added as question 13 in `docs/TODO/FORMAT_OPEN_QUESTIONS.md`.
4. **User guide (§6.1):** an **in-app Help page** in the staff app.
5. **Admin mode (§1.1):** **done.** A visible "Show advanced settings" switch at the bottom of the
   Settings home page replaces the hidden key sequence, and the balloons are gone. The switch writes
   the same session cookie, so the choice lasts until the browser closes.


## 9. Decisions (answered 2026-12-11)

1. **Type detection on upload (§2.4):** **no.** The user chooses the document type and language
   before the check, instead of correcting the app's guess afterwards. **Done:** the Format page,
   the author app, and the Translate page's format checks ask for every fact marked "confirm" in the
   document layout before the check, and the check waits until all are chosen. There's no pre-fill:
   the guess is made inside the check subprocess (kept out of the app's memory for large files),
   and the guess "doesn't matter much".
2. **Tree view in the formatting workflow editor (§3.4):** **yes.** One tree of stages and items
   replaces the stage list and the item list.
   **Done:** one radio list holds every stage (bold, with its count) and its items (indented by
   CSS). Up/Down/Delete act on what is chosen. A chosen stage shows its name and settings on the
   right; a chosen item shows its form, then "Move to another stage"; "Add an item" follows both.
   A long workflow scrolls inside the list so the buttons stay in view.
3. **Saving with one language (§3.4):** **yes.** Allow saving an item, stage, or workflow with only
   English or only French, and highlight the missing fields so they get filled in later.
   **Done:** a workflow, stage, or item needs a name in at least one language, to save and to
   publish. A missing translation shows as an orange "French missing" mark in the stage and item
   lists (and the workflow picker), an orange label on the empty field, and a "Not translated
   yet" list above Publish that doesn't block it. `pick` now falls back to whichever language is
   filled in. Lists and document layouts still need both languages.
4. **One Prompts page (§0 #9, §4):** **yes.** Proofreader, summary, and formatting AI prompts on
   one page.
   **Done:** Settings › AI prompts has a section per tool (Proofreading · Summaries · Formatting,
   the last with advanced settings only). The Proofreader prompts and Summary prompts cards stay
   under their tool and open their section; Formatting gained an "AI prompts for formatting" card,
   and the AI prompts tab left the Formatting settings. Formatting prompts also say which
   formatting workflows use them.
5. **Templates (§8 #1):** **yes,** split into "upload a new template" and "check the new template".
   **Done:** an upload is saved as new (`templates.used_at` empty) and changes nothing until
   "Start using this template". Step 2 shows, per new upload, what changed from the template in
   use for the same series and language (text per part, parts lost or gained, styles, images),
   with Delete for never-used uploads. The seed script puts its first templates into use directly.
   **Done 2026-12-14:** the author app lists the templates in use for the chosen checklist's kind of
   document under "Word templates", each as a download (the file is read only when clicked).
6. **French acronym:** **SCAS.** **Done:** the Clean-up template strings and the Clean-up seed now
   say SCAS. Word style names in `csas_publication.json` and the publication-number pattern in
   `elements.py` keep SCCS, since they match text inside real documents. Databases that already
   have the Clean-up workflow get the new wording as a stored original, not on the live version.
7. **Multi-select (§3.2 B, question 13 in `FORMAT_OPEN_QUESTIONS.md`):** **yes, option B.** Users
   can run several formatting workflows at once, and combinations are saved in the database so the
   whole team can reuse them.
   **Done:** "Also run" under the workflow box, limited to workflows with the same document layout.
   The chosen workflows are joined into one definition (`combine_workflows`: stage and item keys
   prefixed with the workflow slug, each stage carrying its workflow's name for headings) and run
   in one pass as a bundle, so there is one report and one corrected document. Shared boxes are
   asked once; the second document takes the strictest setting; shared items run twice.
   `format_runs.parts` records each workflow and version, so Earlier checks can reopen the run.
   "Save this combination" is open to all staff (`format_combinations` table); Settings ›
   Formatting › Combinations (advanced settings) renames and deletes. Not offered in the author
   app or the Translate page's checks.
8. **Settings cards:** the whole card reacts to the mouse and opens on a click anywhere. **Done.**

---

### Screenshot index

| File | Shows |
|------|-------|
| `translate.png`, `translate_uploaded.png` | Translate, empty and with a file |
| `summary.png` | Summarize |
| `proofread.png`, `proofread_uploaded.png` | Proofread, empty and with a file plus cost estimate |
| `shrink.png` | Shrink |
| `format.png`, `format_dropdown_open.png` | Format (Clean-up workflow) and the workflow list |
| `format_workflow_00..05.png` | Format with each workflow selected |
| `format_uploaded.png`, `format_result.png` | A CSAS copyedit check before and after running (AI off) |
| `settings.png`, `admin_settings.png` | Settings home, user and admin |
| `settings_glossary.png` | Preferred terms |
| `settings_proofreader_prompts.png`, `settings_summary_prompts.png` | Prompt pages |
| `admin_settings_models.png`, `admin_settings_costs.png` | Models, Spending |
| `admin_settings_workflows.png` | Proofreading workflows |
| `admin_settings_formatting_*.png` | Each Formatting settings section; `_workflows_expanded` has every expander open |
| `admin_format.png` | Format page as admin |
| `author_app.png` | Author app |
