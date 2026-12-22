<div align="center">

# Document Tools

### AI-Powered Document Automation for Science Publications

[![Status](https://img.shields.io/badge/status-active_pilot-brightgreen)](#7-project-status--future-work)
[![AI](https://img.shields.io/badge/AI-agentic_proofreading-blueviolet)](#3-approach)
[![Bilingual](https://img.shields.io/badge/bilingual-EN%20%2F%20FR-blue)](#2-background)
[![Python](https://img.shields.io/badge/python-3.13-3776AB?logo=python&logoColor=white)](#requirements)
[![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B?logo=streamlit&logoColor=white)](#run-the-streamlit-app)
[![Docker](https://img.shields.io/badge/deploy-Docker_ready-2496ED?logo=docker&logoColor=white)](#run-in-docker)

**A modular, bilingual (EN/FR) document-automation pipeline that prepares complex
Word documents for publication — agentic AI proofreading, terminology enforcement,
deep formatting cleanup, plain-language summarization, and pluggable prebuilt
translation — with a human reviewer in control at every step.**

*Open Science, Science Publications · Lead Researcher: Kevin Carr*

</div>

---

## 1. Project Summary

Preparing a bilingual scientific document for publication is slow, repetitive,
expert work: enforcing preferred terminology across hundreds of pages, repairing
formatting debris, localizing numbers and punctuation between English and French
conventions, validating translations, and producing plain-language summaries.
**Document Tools** automates the mechanical parts of that work so that
specialists spend their time on judgment, not janitorial editing.

The application is a configurable, low-code **document-preparation assembly
line**. Each capability — proofread, format, summarize, shrink, translate — is an
independent, reorderable module. The AI centrepiece is **agentic proofreading**:
a deterministic scanner locates candidate terminology and quality issues, and a
large language model applies corrections *in context* — rewriting grammatical
agreement, skipping terms inside quotations and proper nouns, and producing a
full changes report for the human reviewer. A next phase, **agentic formatting**
(LLM-suggested structural cleanup), is designed and awaiting resources.

The project deliberately **builds on prebuilt AI services rather than training
custom models**. Translation is an optional, decoupled step with a pluggable
endpoint — Azure AI Translator today, swappable for any internal or external
service (including GCTranslate) as departmental requirements evolve. Every
prompt, workflow step, and glossary entry is editable directly in the user
interface, so tuning the system is a settings change, not a development project.

|                        |                                                                                                                       |
|------------------------|-----------------------------------------------------------------------------------------------------------------------|
| **What it is**         | A bilingual document-automation pilot for science publishing workflows                                                |
| **Core AI capability** | Agentic (LLM) proofreading with managed terminology enforcement                                                       |
| **Design principle**   | Orchestrate prebuilt services; train nothing; keep humans in the loop                                                 |
| **Configurability**    | Prompts, workflows, and glossaries fully editable in-app — no code changes                                            |
| **Translation**        | Optional pluggable step (Azure today; GCTranslate or others can slot in)                                              |
| **Status**             | Active pilot — proofreading, formatting, summarization, and translation shipped; agentic formatting pending resources |

## 2. Background

Canadian Science Advisory Secretariat (CSAS) documents carry legal, scientific, and
official-languages obligations. Producing them means moving large, heavily
formatted Word documents through terminology enforcement, quality assurance,
formatting standardization, and bilingual publication — largely by hand.

This pilot is the product of a sustained research program (2025–2026) that
systematically evaluated automation approaches against real published science
advisory documents, including blind human evaluation by subject-matter staff.
The research produced one central, measured finding:

> **Deterministic automation cannot make contextual judgment calls — agentic AI
> can.** A rules-based find-and-replace layer for preferred terminology failed
> on **92% of tracked cases** in a formal internal design review, even with nine
> retries per sentence. The same task, restructured as a *deterministic scanner
> plus an LLM that applies each correction in context*, reliably preserved
> meaning — and shipped as this application's proofreading engine.

That finding drove the project's architecture: **stop trying to build better
models; orchestrate the best prebuilt ones, and put the intelligence into an
agentic quality layer that can reason about context.** Fixing a mistranslated
term or a style rule is now a glossary or prompt edit made in the UI — not a
retraining run, not a code change.

```mermaid
timeline
    title From Research to Working Pilot
    2025: Research phase — data pipelines, model evaluation, blind human quality surveys
    Early 2026: Measured finding — deterministic term replacement fails 92% of tracked cases
            : Pivot to agentic AI — scanner finds issues, LLM applies fixes in context
    Mid 2026: Document Tools pilot — modular automation app built on prebuilt AI services
    Next: Agentic formatting + expanded workflows (pending resources)
```

## 3. Approach

### 3.1 A modular assembly line, not a monolith

Every capability is an independent step. Steps can be run alone, reordered, or
combined; the translation step is optional and its engine is pluggable.

```mermaid
flowchart LR
    A["Word document<br/>(.docx)"] --> B["Shrink<br/>auto image<br/>compression"]
    B --> C["Translate<br/><i>prebuilt engine —<br/>pluggable: Azure,<br/>GCTranslate, ...</i>"]
    C --> D["Agentic<br/>Proofread<br/><i>LLM + managed<br/>glossary</i>"]
    D --> E["Format<br/>deep cleanup +<br/>EN/FR localization"]
    E --> F["Summarize<br/>plain language"]
    F --> G["Human Review<br/><b>always</b>"]
    style D fill: #6b4fbb, color: #fff
    style G fill: #2c5f2d, color: #fff
```

*Every step is optional and independently useful — the proofreader works on any
translated document regardless of where it was translated, and the formatter
works on documents that were never translated at all.*

### 3.2 Agentic proofreading — the core innovation

The proofreader pairs deterministic precision with AI judgment. Mechanical
scanning finds every candidate issue; the LLM decides — with full sentence
context — how each correction should actually be applied.

```mermaid
flowchart TB
    subgraph DET["Deterministic — precise and auditable"]
        S1["Scan document against managed glossaries<br/>acronyms · technical terms · place names · species · table variables"]
        S2["Build a located checklist of candidate corrections"]
        S1 --> S2
    end
    subgraph LLM["Agentic — contextual judgment"]
        L1["LLM reviews grammar, phrasing,<br/>and translation accuracy"]
        L2["LLM applies each glossary correction <i>in context</i> —<br/>fixes grammatical agreement, skips quotations<br/>and proper nouns, flags uncertainty"]
        L1 --> L2
    end
    DET --> LLM
    LLM --> OUT["Corrected document<br/>+ full changes report for the reviewer"]
    style OUT fill: #2c5f2d, color: #fff
```

Why this matters: a find-and-replace rule can't know that *Lobster* inside
*Lobster Cove* is part of a place name, or that a term inside a direct quotation
must stay untouched. An agentic pass is handed the candidate substitution *and*
its surrounding sentence, and applies it only where it genuinely belongs.

### 3.3 Built on prebuilt services — nothing custom-trained

| Layer                                | What's used                                                            | Why                                                               |
|--------------------------------------|------------------------------------------------------------------------|-------------------------------------------------------------------|
| Translation                          | **Azure AI Translator** (pluggable — any engine can slot in)           | Proven, maintained, commodity capability; not worth rebuilding    |
| Agentic proofreading & summarization | **Azure OpenAI** (frontier LLMs via API)                               | Contextual judgment that deterministic code cannot replicate      |
| Terminology & linguistics            | **spaCy** open-source NLP (lemmas, named entities)                     | Precise, free, auditable scanning                                 |
| Configuration                        | SQLite-backed prompts, workflows, glossaries — **all editable in-app** | Non-developers tune the system like a style guide, not a codebase |

## 4. Capabilities Delivered

Six integrated tools, in production shape today, behind a fully bilingual
(EN/FR) interface:

- **Proofread** — the flagship. Configurable multi-pass agentic review:
  an LLM grammar / phrasing / mistranslation pass, followed by the
  scanner-plus-LLM glossary-enforcement pass described above. Outputs a
  corrected document **plus a changes report** so the reviewer sees exactly
  what was done and why. Works on any translated document, from any source.
- **Format** — deep, deterministic document cleanup: resolves fragmented
  text runs, resets manual font colours, removes formatting debris, localizes
  numbers and punctuation between English and French conventions
  (`1,234.5` ↔ `1 234,5`), pins the correct proofing language, and flags
  tables of contents and cross-references for refresh. Produces a summary of
  every change.
- **Summarize** — plain-language summaries of technical documents for a
  general audience. Reads the *whole* document (long documents are chunked and
  refined section by section); prompts are versioned and tunable in Settings.
- **Translate** — English ↔ French via the pluggable prebuilt engine, with
  oversized files automatically shrunk to fit the endpoint's limits.
- **Shrink** — standalone image re-compression for oversized documents
  (accessibility and file-size compliance).
- **Settings** — the governance surface: every AI prompt (versioned), every
  workflow step (reorderable), and every glossary entry across five managed
  categories (~thousands of curated terms, including 2,400+ official place
  names) is editable directly in the UI.

<div align="center">

|        6         |              5              |            2,400+            |                   100%                    |                               0                               |
|:----------------:|:---------------------------:|:----------------------------:|:-----------------------------------------:|:-------------------------------------------------------------:|
| integrated tools | managed glossary categories | curated official place names | prebuilt AI services — no custom training | code changes needed to tune prompts, workflows, or glossaries |

</div>

## 5. How This Complements Existing Tools

Document Tools occupies a distinct niche: **document preparation and quality
assurance**, not translation and not general chat. It is designed to *work
with* existing Government of Canada tools, not to duplicate them.

| Capability                                            | **Document Tools**                                              | **GCTranslate**             | **CanChat**               |
|-------------------------------------------------------|-----------------------------------------------------------------|-----------------------------|---------------------------|
| Primary purpose                                       | Configurable document-preparation pipeline                      | Document translation        | General AI chat assistant |
| Translation                                           | Optional pluggable step — **can use GCTranslate as its engine** | ✅ Core strength             | Prompt-only, limited      |
| Deep formatting cleanup                               | ✅ Yes                                                           | —                           | —                         |
| Managed glossary enforcement                          | ✅ Five curated categories, editable in-app                      | Built-in, not user-editable | Prompt-only               |
| Multi-pass proofreading with changes report           | ✅ Yes                                                           | —                           | Prompt-only, limited      |
| Whole-document plain-language summary                 | ✅ Yes                                                           | —                           | Limited by document size  |
| User customization (prompts / workflows / glossaries) | ✅ High — all in-app                                             | —                           | —                         |
| Modularity                                            | ✅ Every step independent & reorderable                          | —                           | —                         |

**The key relationship:** GCTranslate is a translation service; Document Tools
is everything that has to happen *around* translation for a scientific document
to be publishable. Because translation is a decoupled, pluggable step in this
pipeline, GCTranslate is a candidate engine *inside* Document Tools — the two
are complementary by construction. The full comparison provided to CDOS lives
at [`data/documents/tool_comparison.md`](data/documents/tool_comparison.md).

## 6. Governance, Cost & Human Oversight

- **Human-in-the-loop, by design.** Nothing this tool produces is a
  substitute for a qualified human reviewer. Science advisory documents carry
  legal, scientific, and official-languages obligations; every output is a
  draft plus a transparent changes report, built to *speed up and improve*
  human review — never to remove it.
- **Auditable.** Every proofreading pass produces a full report of what
  changed. Prompts and glossaries are versioned, so the behaviour of the
  system at any point in time can be reconstructed.
- **Lightweight footprint.** The system orchestrates pay-per-use prebuilt
  services rather than hosting or training models; at realistic science-
  publication volumes (a few hundred documents per year), annual compute
  costs are expected to remain extremely small.
- **Maintainable by the business, not just by developers.** Terminology
  and style rules are maintained the way a style guide is maintained today —
  through the Settings UI — keeping long-term ownership with the people who
  own the content.

## 7. Project Status & Future Work

**Deployed:**

- agentic multi-pass proofreading with glossary enforcement (awaiting resources)
- deep formatting cleanup and EN/FR localization
- plain-language summarization (awaiting resources)
- pluggable translation with auto-shrink
- versioned prompt / workflow / glossary database with full in-app editing
- bilingual UI
- Docker packaging

**Designed and awaiting resources:**

- **Agentic formatting** — extending the agentic pattern from proofreading
  to document structure: an LLM suggests formatting corrections (heading
  detection, list repair, structural cleanup) and applies them as tracked,
  reviewable changes. The pipeline seams for this are already built; it slots
  in as one additional step.
- **Guided document agent** — a conversational interface that lets a user
  direct the full toolchain ("translate this, enforce the glossary, and give
  me a plain-language summary") in one request.
- Platform items: async handling for very large files, additional formats
  (PDF, PPTX, XLSX), source-language auto-detection.

Detailed engineering planning lives in [`ROADMAP.md`](ROADMAP.md).

<br>

---

# Technical Documentation

A bilingual (English / French) Streamlit app that bundles `.docx` utilities
backed by Azure AI Translator and Azure OpenAI, with a vendored image-shrinker.
Oversized files are automatically shrunk to fit Azure's 10 MB
synchronous-translation limit by re-encoding embedded images.

## Features

- **Translate** — upload a `.docx`, pick **English → French** or **French → English**, download the translated file. Files over 10 MB are auto-shrunk before translation.
- **Proofread** — pick a workflow (translation review with a source document, or target-only), upload the `.docx`, and the proofreader runs the configured passes: a base LLM grammar / phrasing / mistranslation pass followed (on translation workflows) by a deterministic lexical pass that enforces the preferred glossary translations (e.g. `DFO → MPO`, `Lobster → Homard`) via spaCy lemma matching plus an LLM grammar-fitting step. Outputs the corrected `.docx` plus a changes report.
- **Shrink** — upload a `.docx` and re-encode embedded images to a target size (default 10 MB).
- **Format** — upload a `.docx`, optionally shrink its images, then clean up formatting: manual font colours are reset to automatic, fragmented (disjointed) text runs are merged, smart-tag wrappers are unwrapped, and stray proofing marks and orphaned field runs are removed. Optionally localize numbers and punctuation for English or French — thousands/decimal separators (`1,234.5` ↔ `1 234,5`), spacing around `%`, and spacing before `: ; ? !`. Finally the proofing language is auto-detected and pinned to English (Canada) or French (Canada), and all calculated fields (table of contents, table of figures, cross-references) are flagged so Word refreshes them on open. A downloadable summary reports what changed.
- **Summarize** — upload a `.docx` and pick a summary prompt; an LLM writes a plain-language summary for a general audience. The whole document is read — long documents are chunked and the draft is refined section by section, so they take longer — then the result is shown on screen and downloadable as a `.txt`. Summary prompts are versioned and editable in Settings, just like the proofreader's.
- **Settings** — edit the proofreader's and summarizer's versioned prompts, define or reorder workflow steps, and edit the five per-category glossary tables (acronyms, technical terms, place names, species names, table variables) directly in the UI.
- Full English / French UI via a toggle in the top nav.
- Library functions in `src/helpers.py` and `src/doc_shrinker.py` are also usable from notebooks / CLI scripts.

## Requirements

- **Python 3.13** (pinned via `requires-python = ">=3.13,<3.14"`)
- **[uv](https://docs.astral.sh/uv/)** for dependency management
- An **Azure Translator** resource (endpoint + key)
- *(Optional)* An **Azure OpenAI** or **Ollama** endpoint if you'll use the chat helpers in `src/helpers.py`

## Install

```bash
git clone <this repo>
cd Document-Tools
uv sync
```

Copy `.env.template` to `.env` and fill in your credentials:

```dotenv
# Translator
AZURE_TRANSLATOR_ENDPOINT=https://<your-resource>.cognitiveservices.azure.com/
AZURE_TRANSLATOR_API_KEY=<your-key>

# Proofreader 
AZURE_OPENAI_ENDPOINT=https://<your-resource>.openai.azure.com/openai/v1
AZURE_API_KEY=<your-key>

# Optional - chat helpers, substitute endpoints, etc
OLLAMA_ENDPOINT=http://localhost:11434/v1
OLLAMA_API_KEY=<any-string>
```

## Build the database

The proofreader's prompts + workflows and the bilingual glossary live in a SQLite file at `data/document_tools.db`. On a fresh checkout — or any new dev server — that file doesn't exist yet. Build it with two scripts:

```bash
# 1. Seed the three proofreader prompts (translation_default,
#    target_only_default, lexical_default) plus the summary prompt
#    (summary_plain_language) at version 1, and create the two locked
#    workflows (translation, target_only) with their step rows pointing
#    at those prompts. Idempotent — re-runs are no-ops apart from one-time
#    maintenance fixups (e.g. backfilling prompt_name on legacy lexical
#    step rows).
uv run python scripts/seed_prompts.py

# 2. Wipe and reload the five per-category glossary tables (acronyms,
#    technical_terms, place_names, species_names, table_variables) from
#    the source files in data/lexical_constraints/:
#      - Draft CSAS Translation Lexicon.xlsx         (4 sheets — canonical;
#        superseded versions live in older_versions/)
#      - vw_Place_Names_Noms_Lieux_APCA_V2_FGP.csv   (~2,400 place names)
#      - table_translations.json                     (deduped to most-common per EN term)
uv run python scripts/import_lexical_constraints.py
```

The schema (`schema.sql`) is created on first connection. Migrations are applied in-place by `_migrate()` on every connection, so older DB shapes are reshaped automatically — no manual migration tooling.

Both scripts are safe to re-run. `seed_prompts.py` is fully idempotent, and `import_lexical_constraints.py` wipes the per-category tables before reloading from source, so it's the right command whenever the in-repo source data has changed. With `--if-empty` it imports only into a database whose glossary tables are empty; the Docker image runs it that way at every start, so a new deployment gets the glossary and later edits are kept.

**Glossary entries removed after import.** Re-importing restores every row in the source files, including entries deleted from the database afterwards. After any re-import or new lexicon version, check that these are still absent (or have been replaced by the narrower form noted):

| Table | Entry | Why it was removed |
|---|---|---|
| `technical_terms` | *conservation* → *préservation* (avoid: *conservation*) | Removed 2026-11-04. As a single-word rule it flags correct text: *conservation* is the established French term in stock assessment (*ponte requise pour la conservation*, *objectifs de conservation*). Its own context limits it to wildlife protection; if that rule is kept, it should come back only as multi-word entries for those phrases. Clarification requested from the translation committee. |

Some entries are kept but applied in one direction only. They are listed in `_EN_TO_FR_ONLY_TECHNICAL_TERMS` in `src/lexical.py` (currently *fishery* → *pêche*, because *pêche* means fishing as often as fishery, and *mature* → *adulte*, because *adulte* means adult as often as mature). A new lexicon version may need that list updated.

Lemmas and part-of-speech tags are **not** persisted. The lexical proofreader step computes them inline at scan time via spaCy (`en_core_web_sm`, `fr_core_news_md`). Both models are declared as URL dependencies in `pyproject.toml` and install automatically with `uv sync` — no separate `python -m spacy download` step is needed, and spaCy upgrades never leave stale data behind.

## Run the Streamlit app

```bash
uv run streamlit run streamlit_app.py
```

Open <http://localhost:8501> in a browser. The app opens on **Home**, which lists the tools. Tabs across the top — **Translate**, **Proofread**, **Format**, **Summarize**, **Shrink**, **Settings**, **Help** — switch between them, with a language toggle on the right.

## Run the author app

A second, single-page app for authors, who check their own document against a formatting checklist before submitting it. It runs as its own process on the same database and has none of the staff tools or Settings.

```bash
uv run python scripts/seed_formatting.py
uv run streamlit run author_app.py --server.port 8502 --server.maxUploadSize 200
```

The seed script loads the formatting checklists from `data/format_seeds/` and is safe to run again. Open <http://localhost:8502>. The largest document authors may submit is set in the staff app under **Settings → Formatting** (admin mode). The staff app links to the author app from **Settings → References**; set `AUTHOR_APP_URL` in `.env` when it is not at <http://localhost:8502>.

## Run both apps

```bash
uv run python scripts/run_apps.py
```

Starts the staff app on <http://localhost:8501> and the author app on <http://localhost:8502>, as above, in one command. Ctrl+C stops both. Both use the same database, so settings saved in the staff app (low-data mode, models, and the formatting settings) apply to authors on their next run.

## Run from Python / a notebook

```python
from pathlib import Path
from src.helpers import translate_document, translate_document_bytes

# File on disk — writes <stem>_translated.docx next to the input
translate_document(Path("input.docx"), input_language="fr")

# Bytes in / bytes out — useful for web apps and batch jobs
data = Path("input.docx").read_bytes()
translated = translate_document_bytes(data, source_language="en")
Path("output_translated.docx").write_bytes(translated)
```

To shrink a `.docx` independently of translation:

```python
from src.doc_shrinker import compress_docx_images

compress_docx_images("big.docx", target_bytes=10 * 1024 * 1024)
# writes big_compressed.docx
```

To clean up formatting (reset manual colours, merge disjointed runs):

```python
from src.doc_formatter import format_document

format_document("messy.docx")
# writes messy_formatted.docx
```

## Develop in WSL (faster on managed Windows machines)

Security software scans every file Python opens on Windows, and each proofread or format run starts a new Python process. Inside WSL that scanning doesn't apply: loading the proofreading process takes about 0.4 s instead of 3.5 s, and the test suite runs about four times faster. There is nothing to rebuild after a code change.

Keep the repository in the Linux home folder. Under `/mnt/c` it is still on the Windows disk, and just as slow.

```bash
# once, in an Ubuntu terminal; stop the app on Windows first
curl -LsSf https://astral.sh/uv/install.sh | sh
git clone <this repo> ~/Document-Tools
cd ~/Document-Tools
WINDOWS_COPY=/mnt/c/Users/<you>/Documents/Repositories/Document-Tools
cp $WINDOWS_COPY/.env .
cp $WINDOWS_COPY/data/document_tools.db* data/
cp -r $WINDOWS_COPY/data/Templates2026 data/
uv sync

# every day
uv run python scripts/run_apps.py
```

Open <http://localhost:8501> in the Windows browser as usual. PyCharm and VS Code can both open a project that is in WSL.

## Run in Docker

```bash
docker build -t document-tools .
docker run --rm -p 8501:8501 --env-file .env document-tools
```

The image does **not** bake in `.env` — credentials must be injected at runtime (`--env-file`, `-e`, or your orchestrator's secret mechanism).

## Project layout

```
Document-Tools/
├── streamlit_app.py            # Web UI entry point + page router
├── pages/
│   ├── home.py                 # Landing page: a card for each tool
│   ├── translate.py            # Translate tab
│   ├── proofread.py            # Proofread tab (workflow picker + uploader)
│   ├── shrink.py               # Shrink tab
│   ├── format.py               # Format tab
│   ├── summary.py              # Summarize tab (prompt picker + uploader)
│   └── settings.py             # Settings tab (sub-page router via query_params)
├── schema.sql                  # SQLite schema: prompts, workflows + steps, 5 glossary tables
├── scripts/
│   ├── seed_prompts.py         # Seeds three prompts + two workflows; idempotent maintenance
│   └── import_lexical_constraints.py  # Loads XLSX + CSV + JSON into the per-category tables
├── src/
│   ├── helpers.py              # Azure Translator + Azure OpenAI/Ollama chat helpers
│   ├── nlp.py                  # spaCy lemmatizer + language detector (lazy load)
│   ├── lexical.py              # Glossary scanner (lemma + NER guard) + MANDATORY SUBSTITUTIONS prompt builder
│   ├── repositories.py         # PromptRepository, WorkflowRepository, five per-category glossary repos
│   ├── proofreader.py          # Workflow-driven proofreader (prompt + lexical step kinds)
│   ├── doc_formatter.py        # Resets manual colours + merges disjointed text runs
│   ├── doc_localizer.py        # Localizes numbers/punctuation between EN and FR
│   ├── doc_finalizer.py        # Sets en-CA/fr-CA proofing language + flags fields to refresh
│   ├── doc_shrinker.py         # Image re-encoder (vendored from KevinCarr42/Doc-Shrinker)
│   ├── summarizer.py           # Plain-language summarizer (chunk + section-by-section refine)
│   ├── proofread_cli.py        # CLI entry point for the proofread subprocess
│   ├── shrink_cli.py           # CLI entry point for the shrink subprocess
│   ├── summary_cli.py          # CLI entry point for the summarize subprocess
│   ├── subprocess_helpers.py   # Runs shrink/proofread/summarize in child processes to reclaim memory
│   ├── tab_guard.py            # Clears stale page state + nav-confirmation guard
│   ├── i18n.py                 # EN/FR string table + widget-text overrides
│   ├── styles.py               # Global CSS + JS text replacements for Streamlit chrome
│   ├── utils.py                # Small formatting helpers
│   └── views/                  # Settings sub-pages (prompts, workflows, glossary editor)
├── data/
│   ├── document_tools.db       # SQLite store (gitignored; built by the two scripts above)
│   └── lexical_constraints/    # Source files for the glossary import
├── tests/
│   ├── conftest.py             # Shared pytest fixtures (seeded_db, docx/image builders, fakes)
│   └── test_*.py               # Unit tests, one file per src/ module
├── .streamlit/config.toml      # Streamlit theme + server config
├── Dockerfile
├── pyproject.toml
└── .env.template
```

## Limits and caveats

- Azure's **SingleDocumentTranslationClient caps at 10 MB**. Files over 10 MB are auto-shrunk; if the result is *still* over 10 MB (mostly-text documents with no compressible images), translation is rejected. Async batch translation (up to 40 MB) is not yet implemented.
- v1 supports `.docx` only. PDF / PPTX / XLSX are on the Azure Translator capability list but aren't exposed here yet.
- Source language is user-selected. Auto-detection isn't wired up.

## Deploying to an internal server

The `Dockerfile` is the portable contract. Host-specific bits to add when the target is chosen:

- **Secrets injection** — k8s Secret, `docker --env-file`, Windows service env, etc.
- **TLS / reverse proxy** — Streamlit serves plain HTTP on `:8501`. Front it with nginx / IIS / your platform's ingress.
- **Subpath mounting** — pass `--server.baseUrlPath=/document-tools` (or similar) if not served from the root.

## Roadmap

Feature planning (agentic formatting, generic chat agent, additional
proofreader passes) lives in [`ROADMAP.md`](ROADMAP.md). The prompt /
workflow / glossary database is done and lexical-constraint enforcement
has shipped as the tail pass of the translation workflow.

Pending platform-level items not covered there:

- Async batch translation client for files >10 MB after shrinking.
- Custom Translator `category` support for domain-tuned models.
- Auto-detect source language on the Translate tab.
- Additional document formats (`.pdf`, `.pptx`, `.xlsx`).
