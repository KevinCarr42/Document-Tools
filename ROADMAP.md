# Roadmap

Planning notes for the next batch of features. Each section: what to build, the
design choice (if any), recommendation, and a small code sketch keyed to the
existing seams. Keep this document short — it is a map, not a spec.

**Status legend:** ✅ shipped · ⏸ deferred · ⬜ not started. Sections (a), (b),
(e), (f), (g) and the lexical-constraints work have shipped; where the
implementation diverged from the original sketch a **Shipped as** note records
what actually landed. The code sketches below are kept as historical rationale —
read the named modules for current behaviour.

---

## 0. Seams already in place

Built during the 2026-05-22 review series; lean on these rather than inventing
parallel mechanisms.

- **Document pipeline** — `src/pipeline.py` exports `Step(key, run, render)` and
  `run_pipeline(docx_bytes, steps)`. Every new document-level stage plugs in as
  a `Step`. See `pages/format.py:_build_steps` for the consumer pattern.
- **Model registry** — `src/helpers.py` exports `MODELS` and
  `chat_with(name, msg, system=..., max_output_tokens=...)`. New models are one
  dict entry; the call site stays the same.
- **Page state** — `src/page_state.py` exports `PageState(page)` with
  `init()`, `reset()`, `reset_if_new_upload(uploaded, file_id_key)`. New pages
  add their result-key list to `PAGE_RESULT_KEYS` (and uploader keys to
  `PAGE_UPLOADER_KEYS`) and stop hand-rolling session-state bookkeeping.
- **Logging** — `src/utils.py:configure_logging` wires the `doc_tools` logger
  for every entry point (Streamlit, CLI subprocesses). New entry points call
  it once at startup.
- **OOXML helpers** — `src/ooxml.py:iter_story_roots` / `iter_header_footer_roots`
  for any new pass that needs to walk body + headers/footers.

---

## a. Extra proofreader passes — ✅ shipped

**Shipped as.** A workflow (in the SQLite store) names an ordered list of
*steps*, each with a `step_kind` dispatched by `STEP_HANDLERS` in
`proofreader.py` (`prompt` and `lexical` today). `proofread_bytes` loads the
workflow by slug, validates it, and runs each step in order. This is closer to
the document-level **A2** option than the recommended A1 — each step re-chunks
`state["paragraphs"]` rather than threading one chunk through every pass — but
chunking is cheap relative to the LLM calls, so the simpler shape won.

Two deliberate simplifications vs. the sketch:
- **Model is fixed at `gpt-4.1`** inside `_proofread_chunk`; there is no
  per-step model column. Add one to `workflow_steps` if/when a cheaper pass is
  wanted.
- **`max_iterations` is global** (a runtime arg threaded to every handler), not
  per-step.

**Original goal (for reference).** Run a *list* of passes per chunk — e.g.
translation pass → style-guide pass → final polish — each with its own prompt,
model, and iteration cap.

### Design choice — where do passes live?

| Option | What it means | Trade-off |
|---|---|---|
| **A1 — chunk-level loop (recommended)** | Pass list loops *inside* `_proofread_chunk`; a chunk is loaded once and threaded through every pass. | Linear-time in number of passes. Chunk bookkeeping (source-slicing, paragraph-mapping) runs once. Fits the existing function shape — `_proofread_chunk` already returns `(updated_chunk, changes_per_iteration)`; this just makes the second element 2-D. |
| **A2 — document-level `Step`s** | Each pass is a `Step` in `run_pipeline`; the doc is re-chunked per pass. | Reuses pipeline contract verbatim. But re-chunking a long doc once per pass is wasteful, and chunk boundaries can shift between passes, complicating cross-pass change tracking. |

Lexical-constraint enforcement is a special case — it stays in this pass list,
but with its own scanner-plus-LLM shape and an ordering invariant. See the
"Lexical constraints" subsection at the end of (a).

### Sketch

```python
ProofreadPass = namedtuple("ProofreadPass", ["name", "prompt_key", "model_name", "max_iterations"])

DEFAULT_PASSES_TRANSLATION = [
    ProofreadPass("translation", "translation/default", "gpt-4.1", 3),
]

DEFAULT_PASSES_TARGET_ONLY = [
    ProofreadPass("grammar", "target-only/default", "gpt-4.1", 3),
]

PASSES_TRANSLATION_PLUS_STYLE = [
    ProofreadPass("translation", "translation/default", "gpt-4.1",  3),
    ProofreadPass("style-guide", "style-guide/csas",   "gpt-mini",  2),
]


def _proofread_chunk(chunk_paragraphs, source_slice, passes, prompt_repo):
    current = list(chunk_paragraphs)
    blocks_per_pass = []
    for pass_ in passes:
        prompt_body = prompt_repo.active(pass_.prompt_key).body
        current, blocks = _run_single_pass(current, source_slice, pass_, prompt_body)
        blocks_per_pass.append((pass_.name, blocks))
    return current, blocks_per_pass


def _run_single_pass(current, source_slice, pass_, prompt_body):
    # Existing convergence/oscillation/max-iter loop, parameterised by pass_.
    # The five tests in TestProofreadChunk still apply unchanged.
    ...
    response = chat_with(pass_.model_name, user_msg, system=prompt_body, ...)
    ...
```

**Open question — "don't un-correct earlier work."** The changes accumulator
is currently report-only. To stop pass N+1 from reverting pass N's edits,
append a "previously corrected passages" section to the user message. Defer
the design until the second pass actually exists and we can see the failure
mode.

### Lexical constraints (glossary-enforced substitutions) — ✅ shipped

**Shipped as.** `src/lexical.py` (`find_hits` deterministic scanner +
`build_substitution_block`) and `src/nlp.py` (lazy spaCy lemmatiser + language
detector). The `lexical` step kind runs last; `proofread_bytes` rejects any
workflow with a non-lexical step after a lexical one. Scanner dispatch matches
the design: verbatim word-boundary match for acronyms, longest-match-first for
multi-token entries, lemma match + NER guard (`GPE`/`LOC`) for single-token
species/technical terms, plus a table-variable path that matches LaTeX terms
against stripped cell text. spaCy is optional at runtime (falls back to a
lowercased surface form when unavailable).

**Why this needs an LLM.** Deterministic find/replace, beam-forming, and
token-substitution approaches all mangle context — wrong grammatical form,
broken concord, substitutions made inside quotes that referenced something
else. The only approach that has reliably preserved meaning: a deterministic
scanner produces a *list* of (source-term, target-term) candidate hits for
each chunk; an LLM pass applies them in context, rewriting surrounding
grammar as needed.

**Sequencing rule — must run last.** Any pass that follows lexical
enforcement will happily re-translate the enforced terms back to its own
"better" wording. The lexical pass is therefore always the tail of the pass
list, and `proofread_bytes` should reject any configuration that violates
this.

**Shape.** Still a `ProofreadPass` — no new abstraction. Two pieces:

1. A scanner (deterministic) that finds glossary hits in the current chunk.
2. A user-message builder that appends the scanned hits as mandatory
   substitutions, with a system prompt instructing the model to apply them
   in context (rewriting surrounding grammar, preserving quoted matches that
   refer to other entities, leaving non-matches alone).

```python
# Sequence — note the position:
PASSES_TRANSLATION_WITH_LEXICAL = [
    ProofreadPass("translation", "translation/default", "gpt-4.1",  3),
    ProofreadPass("style-guide", "style-guide/csas",    "gpt-mini", 2),
    ProofreadPass("lexical",     "lexical/csas",        "gpt-4.1",  1),  # MUST be last
]


def _build_lexical_user_msg(current, source_slice, glossary):
    base = build_user_message(current, source_slice)
    hits = _find_glossary_hits(current, glossary)
    if not hits:
        return base
    return base + "\n\nMANDATORY SUBSTITUTIONS\n" + "\n".join(
        f"- '{src}' -> '{tgt}'" for src, tgt in hits
    )


# Runtime guardrail in proofread_bytes:
if any(p.name == "lexical" for p in passes[:-1]):
    raise ValueError("Lexical-constraints pass must be the last pass.")
```

`_find_glossary_hits` is the deterministic part — case-folded substring or
lemma match against the glossary keys, scoped to the current chunk. The LLM
owns the application. `max_iterations=1` reflects that lexical compliance is
a one-shot check, not a convergence loop.

The glossary itself lives in the database from (b) — e.g.
`GlossaryRepository.entries(scope)` — so adding or correcting a term is a
DB write, not a code change.

---

## b. Prompt / translation database — ✅ shipped

**Shipped as.** SQLite at `data/document_tools.db`, repository pattern in
`src/repositories.py` (connections never escape; rows come back as
`namedtuple`s). `PromptRepository` (versioned, soft-delete) and
`WorkflowRepository` (workflows + ordered steps with a locked-order cascade)
back the proofreader and the Settings UI. `schema.sql` is applied on first
connection; in-place `_migrate()` reshapes older DB shapes — no Alembic.

Diverged from the sketch in one big way: **the glossary is five per-category
tables** (`acronyms`, `technical_terms`, `place_names`, `species_names`,
`table_variables`), not one wide `glossary` table with a `category` column. Each
table carries only the fields that category uses, so there are no
"doesn't-apply" nulls. Consequently **lemmas are not persisted** — there is no
`glossary_lemmas` table; the lexical step computes lemmas inline at scan time.
The `recompute_lemmas()` maintenance method in the sketch is therefore moot.

**Original goal (for reference).** Versioned prompts (feature e), preferential
translations / glossary, agent-step logs.

### Design choices

- **Store: SQLite.** Single file, ships with Python, plenty for one
  Streamlit instance. No tooling cost. Reconsider if/when we go multi-process.
- **Boundary: repository pattern.** A `*Repository` returns plain
  `namedtuple`s; the `sqlite3.Connection` never escapes. Keeps proofreader and
  pages unit-testable with in-memory fake repos — preserves the codebase's
  testability story.
- **Migrations.** Start with one `schema.sql` checked in. Add Alembic (or a
  hand-rolled `migrations/NNN_*.sql` runner) when the second migration is
  needed. YAGNI for now.

### Sketch

```python
# src/repositories.py
import sqlite3
from collections import namedtuple

Prompt = namedtuple("Prompt", ["key", "version", "body", "author", "created_at"])


class PromptRepository:
    def __init__(self, db_path):
        self._conn = sqlite3.connect(db_path)

    def active(self, key):
        row = self._conn.execute(
            "SELECT key, version, body, author, created_at FROM prompts "
            "WHERE key = ? ORDER BY version DESC LIMIT 1",
            (key,),
        ).fetchone()
        return Prompt(*row) if row else None

    def save_version(self, key, body, author):
        ...

    def list_versions(self, key):
        ...
```

Wire it in by passing repository *instances*, never the connection:

```python
def proofread_bytes(target_bytes, source_bytes=None, passes=None, prompt_repo=None, ...):
    ...
```

Fakes for tests: instantiate `PromptRepository(":memory:")`, seed, hand it in.

### Glossary repository

The lexical-constraints pass from §a needs a glossary backed by the database.
The web and pub team already maintains preferred translations in a
multi-tab spreadsheet — that workflow is the authoritative source, so the
schema has to round-trip it without loss.

**Their existing columns** (typical row): `source`, `target`, `alternate`
(e.g. "less formal"), `french_to_avoid`, `context`, `comments`. Tabs by
type: technical terms, species names, place names, acronyms, abbreviations.

#### 1. Lemma extraction — never ask the user

The user supplies the surface term (`Lobster`, `Homard`); the scanner has
to match `Lobsters`, `Lobster's`, etc. Compute the lemma at insert time and
store it as a separate column. The scanner lemmatises the document text and
matches lemma to lemma.

| Library | What it gives | Trade-off |
|---|---|---|
| **spaCy** *(recommended)* | Lemma + POS + NER for EN and FR (`en_core_web_sm`, `fr_core_news_sm`). | ~50 MB per language model; standard tooling. |
| simplemma | Lemma only, multilingual, very small install. | No NER — would need a second library for the Lobster Cove case. |
| nltk + WordNet | English only; nothing for French. | Out. |

Recommendation: spaCy. NER is needed anyway for the next concern, so doing
lemma + NER through one library avoids a second model dependency. Load the
pipelines once per process via `functools.cache` so subprocess workers
don't pay 50 MB per spawn.

**Storage policy.** Lemma is stored per row (computed on insert). POS and
NER are computed at scan time against the document text, never stored
per-entry — they're a property of *where the word appears*, not of the
glossary entry itself.

#### 2. The "Lobster Cove" problem — NER guard + longest-match

> `Lobster → Homard`, but `Lobster Cove` is a place name that stays in
> English — unless the gazetteer has an official French rendering for that
> specific place.

Three rules compose cleanly without special casing:

1. **Multi-token entries win.** `Lobster Cove → Anse aux Homards` is just a
   glossary entry with `category='place'` and a two-token source. The
   scanner does longest-match first, single-token after, so a bilingual
   official name always trumps the component nouns.
2. **NER guard for what's left.** After multi-token matching, the scanner
   consults spaCy's NER and skips any single-token match whose token sits
   inside a recognised entity span (GPE, ORG, PERSON). So `Lobster` inside
   `Lobster Cove` is left alone when no multi-token override exists.
3. **Gazetteer is the same table.** Official place-name translations are
   just `place`-category entries; no separate store, no special migration.

#### 3. Optional fields — preserve all, use a subset

| Field | Schema | Used by the algorithm? |
|---|---|---|
| `alternate` | nullable text | **Yes** — fed into the lexical prompt as "acceptable variants" so the LLM can leave a variant alone if the surrounding context already uses it. |
| `french_to_avoid` | nullable text | **Yes** — fed in as "DO NOT use these renderings" guardrails. |
| `context` | nullable text | No — human-facing only; round-trips on import / export. |
| `comments` | nullable text | No — same. |

The unused fields stay in the schema so the spreadsheet can be imported and
re-exported without loss; the publication team keeps editing in their
existing tool.

#### 4. Categories — different rules per category

`category` is a text column (`'technical'`, `'species'`, `'place'`,
`'acronym'`, `'abbreviation'`, …) matching the spreadsheet's tabs. The
scanner dispatches by category:

- `acronym` / `abbreviation`: case-sensitive exact match, no lemmatisation.
- `place`: subject to the NER guard (rule 2 above).
- `species`, `technical`: lemma match, no NER guard.

New category? One entry in a `_CATEGORY_RULES` dict in the scanner module.

### Glossary sketch

```python
# src/repositories.py
GlossaryEntry = namedtuple("GlossaryEntry", [
    "id", "category", "source_lang", "source_term", "source_lemma",
    "target_term", "target_lang",
    "alternate", "french_to_avoid", "context", "comments",
])


class GlossaryRepository:
    def __init__(self, db_path):
        self._conn = sqlite3.connect(db_path)

    def add(self, category, source_lang, source_term, target_term, target_lang,
            alternate=None, french_to_avoid=None, context=None, comments=None):
        # Lemma is computed here — never asked of the user.
        source_lemma = _lemma(source_term, source_lang)
        self._conn.execute(
            "INSERT INTO glossary (category, source_lang, source_term, source_lemma, "
            "target_term, target_lang, alternate, french_to_avoid, context, comments) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (category, source_lang, source_term, source_lemma,
             target_term, target_lang, alternate, french_to_avoid, context, comments),
        )
        self._conn.commit()

    def entries(self, source_lang, categories=None):
        sql = "SELECT * FROM glossary WHERE source_lang = ?"
        params = [source_lang]
        if categories:
            sql += " AND category IN ({})".format(",".join("?" * len(categories)))
            params.extend(categories)
        return [GlossaryEntry(*row) for row in self._conn.execute(sql, params)]

    def import_spreadsheet(self, rows):
        # Bulk-load from the publication team's xlsx export. Preserves every
        # column verbatim; computes source_lemma for each row at insert.
        ...


# src/nlp.py — singletons, not per-repo fields
from functools import cache

@cache
def _nlp(lang):
    import spacy
    return spacy.load({"en": "en_core_web_sm", "fr": "fr_core_news_sm"}[lang])


def _lemma(term, lang):
    return " ".join(token.lemma_.lower() for token in _nlp(lang)(term))
```

```sql
-- schema.sql
CREATE TABLE glossary (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    category        TEXT NOT NULL,
    source_lang     TEXT NOT NULL,
    source_term     TEXT NOT NULL,
    source_lemma    TEXT NOT NULL,
    target_term     TEXT NOT NULL,
    target_lang     TEXT NOT NULL,
    alternate       TEXT,
    french_to_avoid TEXT,
    context         TEXT,
    comments        TEXT,
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_glossary_lookup
    ON glossary (source_lang, source_lemma, category);
```

The scanner from §a (`_find_glossary_hits`) is roughly:

```python
def _find_glossary_hits(chunk_paragraphs, glossary, source_lang):
    text = "\n".join(chunk_paragraphs)
    doc = _nlp(source_lang)(text)

    # 1. Longest-match multi-token entries (bilingual official names).
    hits = _match_multi_token(doc, glossary)
    matched_spans = {(s, e) for s, e, _ in hits}

    # 2. Single-token entries, skipping anything inside a multi-token match
    #    or inside a non-overridable NER span (place names without a bilingual
    #    override, person names, organisations, ...).
    for token in doc:
        if _inside_any_span(token, matched_spans):
            continue
        if token.ent_type_ in _NER_SKIP_TYPES:
            continue
        match = glossary.lookup_lemma(token.lemma_.lower(), source_lang)
        if match:
            hits.append((token.idx, token.idx + len(token), match))

    return [(span_text, entry.target_term) for span_text, entry in hits]
```

**Re-lemmatisation policy.** When the spaCy model version changes, stored
`source_lemma` values may drift. A one-shot `recompute_lemmas()` method on
the repository (called from a maintenance script, not on every load) keeps
the column in sync without surprises.

---

## c. Agentic formatting via LLM — ⏸ deferred

**Deferred** (2026-05-27) to a later date. Still unblocked by the pipeline +
registry seams when picked up — no new infrastructure needed; this is just one
more `Step`.

**Goal.** A pass that asks an LLM to suggest formatting edits (heading
detection, list flattening, etc.) and applies them as OOXML changes.

### Design notes

- **Stage shape:** standard `Step("llm_format", run, render)`. Slots into
  `_build_steps()` in `pages/format.py` wherever it makes sense in the order
  (likely before or after the deterministic `format` pass).
- **Model:** `chat_with("gpt-mini", ...)` to start (cost). Bump to `"gpt-4.1"`
  if accuracy is insufficient — one-character change in the registry call.
- **Response format:** reuse the `CHANGED` / `CHANGES` two-section convention
  from `parse_response` in `proofreader.py` so its parsing pattern (and tests)
  carry over.

### Sketch

```python
# src/doc_llm_formatter.py
def llm_format_bytes(docx_bytes):
    snapshot = _render_for_llm(docx_bytes)
    response = chat_with("gpt-mini", snapshot, system=LLM_FORMAT_PROMPT)
    edits = _parse_format_response(response)
    new_bytes, summary = _apply_format_edits(docx_bytes, edits)
    return new_bytes, summary


# pages/format.py: one new entry in _build_steps()
steps.append(Step("llm_format", llm_format_bytes, _render_llm_format_summary))
```

That is the whole orchestration change.

---

## d. Generic chat agent with tool access — ⏸ deferred

**Deferred** (2026-05-27) to a later date. **The biggest lift.** Needs three
things: a tool registry, tool-call support in `chat()`, and an execution loop.
Do this *last* — after every tool has been exercised through its individual
page.

### Design choices

- **Tool shape: uniform `tool(state, **params) -> (state, summary)`.** Every
  existing tool already centres on `docx_bytes -> (docx_bytes, summary)`, so
  the adapter layer is small.
- **Tool registry: dict.** Same idiom as `MODELS`. Each entry carries an
  OpenAI function schema and the callable. No ABCs.
- **`chat()` extension:** optional `tools=` kwarg, alongside the existing
  `codex=` flag. The responses API supports function calls natively;
  completions needs `tools=` + a tool-call decoding step. Same branching
  shape as today.
- **State is a handle, not bytes.** Threading multi-GB documents into a
  tool-call loop is a non-starter — keep `state` as the tmp-file path; tools
  read/write through the path. Otherwise every tool call round-trips the
  entire document through the model's context budget.

### Sketch

```python
# src/tools.py
TOOLS = {
    "translate": {
        "schema": {
            "name": "translate",
            "description": "Translate a .docx between English and French.",
            "parameters": {
                "type": "object",
                "properties": {"target_language": {"type": "string", "enum": ["en", "fr"]}},
                "required": ["target_language"],
            },
        },
        "fn": lambda path, target_language: (
            _translate_at_path(path, target_language),
            {"translated_to": target_language},
        ),
    },
    "proofread": {...},
    "format":    {...},
    "shrink":    {...},
}


# src/agent.py
def run_agent(user_msg, initial_path, tool_names, model_name="gpt-4.1"):
    state = initial_path
    history = [{"role": "user", "content": user_msg}]
    while True:
        response = chat(
            history, model=MODELS[model_name]["model"], codex=True,
            tools=[TOOLS[name]["schema"] for name in tool_names],
        )
        if not response.tool_calls:
            return state, response.text
        for call in response.tool_calls:
            state, summary = TOOLS[call.name]["fn"](state, **call.args)
            history.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(summary)})
```

---

## e. Prompt editing in Settings — ✅ shipped

**Shipped as.** `src/views/settings_prompts.py` — view/edit/version/soft-delete
prompts. Went beyond the original §e scope: there is also a workflow editor
(`settings_workflows.py` — add/reorder/lock steps) and a full glossary editor
(`settings_glossary.py` — the five per-category tables edited inline via
`st.data_editor`, with a LaTeX preview for table variables). The Settings page
routes to these sub-views via `query_params`.

**Original goal (for reference).** UI to view, edit, and version system prompts.

### Sketch

```python
# pages/settings.py
prompt_repo = PromptRepository(DB_PATH)
keys = ["translation/default", "target-only/default", "style-guide/csas"]

selected = st.selectbox("Prompt", keys)
current = prompt_repo.active(selected)
body = st.text_area("Body", value=(current.body if current else ""), height=400)
if st.button("Save new version"):
    prompt_repo.save_version(selected, body, author="settings-ui")
```

Page-state plumbing follows the same `PageState("settings")` pattern as every
other page.

---

## f. Plain-language summary — ✅ shipped

**Goal.** Generate a plain-language summary of a document (lay-reader rewrite of
a technical CSAS doc). Likely the simplest of the remaining features.

### Design choice — one-shot call vs. chat

| Option | What it means | Trade-off |
|---|---|---|
| **F1 — single agent call (recommended start)** | One `chat_with(...)` with a "plain-language summary" system prompt over the document text. Output is a summary artifact (downloadable .txt/.docx). | Trivial to build; reuses the prompt store (add a `plain_language_summary` prompt) and the chunk/读 helpers in `proofreader.py`. No new infrastructure. Long docs need the same chunk-then-stitch handling the proofreader already has. |
| **F2 — chat feature** | Interactive: user uploads, asks for a summary, then refines ("shorter", "grade-8 reading level", "focus on the methods"). | Better UX for iteration, but needs the chat/agent loop from §d — so it's gated on the deferred work. |

**Recommendation.** Ship F1 first as its own page (or a button on an existing
page), backed by a seeded prompt so the wording is tunable in Settings without a
code change. Promote to F2 only once §d's chat loop exists. Whether it belongs
as a proofreader *workflow* (a non-translation `prompt` step that emits a
summary rather than a corrected doc) or a standalone tool is the first thing to
decide — the workflow path reuses the most plumbing but assumes "rewrite the
doc" semantics, which summary output doesn't fit cleanly.

---

## g. Translation post-edit, glossary coverage & citation handling — ✅ shipped

Post-Azure cleanup for translated CSAS documents. Detailed design lives in
`CITATION_FLATTEN_PLAN.md` and `GLOSSARY_INSTANCE_CHECKLIST_PLAN.md`; this is the
map entry.

**Shipped as.**
- **Procedural QA** — `src/translation_qa.py`: citation-whitespace repair,
  double-space collapse, NBSP/number localization, a deterministic scanner
  (`scan_document_bytes`) the LLM can call to confirm residue, and a glossary
  catch-rate measure. Offline eval: `scripts/eval_procedural_cleanup.py`.
- **Glossary as located checklist** — deterministic safe-subset acronym
  enforcement (`enforce_acronyms` everywhere, incl. tables/headers) + an LLM
  located-checklist for inflecting terms (`_handle_lexical_step`), now covering
  **body paragraphs and table cells**.
- **Citation flatten→token→rehydrate** — `src/citation_tokens.py`: before
  translation, flatten Mendeley SDTs to `[[N]]` tokens + a backup sidecar; after
  translation, rehydrate verbatim with localized text, flagging any token that
  didn't survive. Wired into `proofread_bytes(citation_backup=...)`; CLIs
  `python -m src.citation_tokens flatten|rehydrate`.
- **Island generalization** — citations, **hyperlinks, and simple fields** are
  tokenized as opaque `[[C#]]` islands (`_ISLAND_TAGS`) so every LLM pass edits
  the prose around them and restores them verbatim, with a round-trip-or-skip
  fallback. Only drawings / complex (fldChar) fields still hard-skip.

### Optional follow-ups — your call (⬜ unless noted)

Low-priority; the system is correct and safe without them. Pros/cons in the two
plan docs.

1. **`--flatten-final` plain-text citation copy** ⬜ — emit citations as plain
   text (no live Mendeley field) for a delivery copy. *Rec: skip unless a
   field-free deliverable is explicitly required; fields can be unlinked in Word.*
2. **Sidecar↔document association default** ⬜ — auto-discover
   `<stem>.citations.json` next to the doc, with a hard error on id/count
   mismatch. *Rec: light touch, only if citation-flatten becomes routine;
   explicit path is already safe.*
3. **Visible "missing citation" marker** ⬜ — inline marker for an unrecovered
   token instead of report-only. *Rec: keep report-only — we don't know where a
   dropped citation belonged, so a marker is noise.*
4. **Retire `restore_citations_from_source`** ⬜ — drop the in-place SDT restore
   once flatten is the default ingest path. *Rec: keep as the no-backup fallback
   for now; revisit after a few real flatten runs.*
5. **Glossary checklist inside island / reference paragraphs** ⏸ — auto-apply
   inflecting terms inside hyperlink/field/bibliography paragraphs (today routed
   to manual review). *Rec: leave manual — bibliography is mostly keep-original,
   high false-positive risk, low value.*
6. **Master glossary `CO→OC` / `CSA→CAS` mis-fires** ⬜ *(data, not code)* — the
   safe-subset rule already excludes them (no production effect). *Rec: glossary
   owner removes/fixes those rows in the master XLSX.*

---

## Suggested order

Done: **b** (database) → **e** (prompt/workflow/glossary UI) → **a**
(multi-step proofreader) → lexical constraints → **g** (translation post-edit,
glossary coverage, citation handling). Remaining:

1. **f — plain-language summary** *(small; F1 is a single agent call + a seeded
   prompt)*. Good next pickup — low risk, user-visible, no dependency on the
   deferred agent loop.
2. **c — agentic formatting `Step`** ⏸ *(independent; deferred)*. Touches only
   `pages/format.py` and one new `src/doc_llm_formatter.py` when resumed.
3. **d — generic chat agent** ⏸ *(largest; deferred, do last)*. Unlocks the F2
   interactive version of the summary feature.

Each item is a small PR series in the rhythm of the review work: tests first
where logic is being extended, then the implementation, then the wire-up.
