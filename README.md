# Document Tools

A bilingual (English / French) Streamlit app that bundles a few `.docx` utilities backed by Azure AI Translator and a vendored image-shrinker. Oversized files are automatically shrunk to fit Azure's 10 MB synchronous-translation limit by re-encoding embedded images.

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
#      - CSAS Technical Terms Master doc.xlsx        (4 sheets — canonical)
#      - vw_Place_Names_Noms_Lieux_APCA_V2_FGP.csv   (~2,400 place names)
#      - table_translations.json                     (deduped to most-common per EN term)
uv run python scripts/import_lexical_constraints.py
```

The schema (`schema.sql`) is created on first connection. Migrations are applied in-place by `_migrate()` on every connection, so older DB shapes are reshaped automatically — no manual migration tooling.

Both scripts are safe to re-run. `seed_prompts.py` is fully idempotent, and `import_lexical_constraints.py` wipes the per-category tables before reloading from source, so it's the right command whenever the in-repo source data has changed.

Lemmas and part-of-speech tags are **not** persisted. The lexical proofreader step computes them inline at scan time via spaCy (`en_core_web_sm`, `fr_core_news_md`). Both models are declared as URL dependencies in `pyproject.toml` and install automatically with `uv sync` — no separate `python -m spacy download` step is needed, and spaCy upgrades never leave stale data behind.

## Run the Streamlit app

```bash
uv run streamlit run streamlit_app.py
```

Open <http://localhost:8501> in a browser. Tabs across the top — **Translate**, **Proofread**, **Shrink**, **Format**, **Summarize**, **Settings** — switch between tools, with a language toggle on the right.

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
