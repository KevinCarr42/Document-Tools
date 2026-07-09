# AI Document Tooling: Project History and Closeout Summary

**Purpose of this document:** This is the closeout record for the `AI/` folder. It summarizes roughly 16 months of prototyping on AI-assisted translation for CSAS scientific documents, explains why the project moved away from fine-tuned machine translation models toward an agentic (LLM-based) proofreading approach, and traces the line from that research to the current proof-of-concept application, `Document-Tools`. The intent is that `AI/` can now be archived — everything of lasting value from it either shipped into `Document-Tools` or is recorded here as a documented dead end.

**A note up front, because it matters more than any feature list below:** nothing in this body of work, including `Document-Tools`, is a substitute for a human translator or reviewer. Azure's machine translation is fast and generally competent, and the proofreading layer catches a meaningful share of terminology, grammar, and consistency problems automatically — but CSAS documents carry legal, scientific, and official-languages obligations that require a qualified human in the loop before publication. Every tool described here is built to speed up and improve that human review, not to remove it.

---

## 1. Simple Timeline

| When | What happened |
|---|---|
| Jan 2025 | **Phase 1 — Data Gathering** (`DataCleaning`). Scraped/parsed ~10,000 CSAS documents from the CSAS website, matched English/French text fragments to build a parallel training corpus. |
| Feb 2025 | `remote_create_training_data` — supporting scripts to generate and refine the training corpus remotely (GPU box). |
| Jul 2025 | **Phase 2 — Fine-Tuning** (`FineTuning`). Fine-tuned several open NMT models (M2M-100, mBART-50, Opus-MT) on the CSAS corpus. Uncovered and fixed data-quality issues (OCR errors, missing punctuation, non-words) not visible until fine-tuning exposed them. |
| Jul–Sep 2025 | **Phase 3 — Rule-Based Preferential Translations** (`RuleBasedTranslationMatching`). Built a find-and-replace token layer to force preferred translations for place names, species, acronyms, and technical terms. Went through several token-design iterations (`__TECHNICAL_001__` → special characters → simple word-tokens like `SITE0013`) because models kept mangling the tokens. |
| Aug–Sep 2025 | **Phase 4 — Translation Quality Survey App** (`TranslationQualitySurveyApp`). Built a standalone blind-evaluation GUI so reviewers could rank/compare translations (including the published Translation Bureau version) without knowing the source, to reduce bias in model selection. |
| Sep–Nov 2025 | **Phase 5 — Integration & Evaluation** (`CSASTranslator`). Combined the fine-tuned models with the rule-based layer into one pipeline; built a "best-of-ensemble" mode; ran analytical + survey-based quality evaluation; assessed (and dismissed as negligible) the energy/cost footprint of running an ensemble of models. |
| Dec 2025 – May 2026 | **Production-track rebuild** (`Pipeline`, 200+ commits). A much larger rewrite of the Phase 5 pipeline aimed at real deployment. This is where the project's core finding emerged (see Section 3). |
| Feb 2026 | Formal internal design review of the token-replacement approach found it was failing on **73 of 79 tracked cases (92%)** even after nine retry attempts per sentence — token corruption, broken grammatical agreement, and unrecoverable fallbacks to unconstrained translation. |
| Mar 2026 | **Pilot: agentic proofreading** (`PilotTesting`). A short, focused prototype tested using an LLM (via Claude Code) as a proofreading/lexical-constraint-enforcement pass instead of deterministic find-and-replace. Within three days the find-and-replace token module was explicitly removed from the pipeline plan ("remove that module from the pipeline until or unless fixed") in favour of the agentic approach. The `Pipeline` repo's proofreader was revamped along the same lines immediately after. |
| May 2026 | `Pipeline` explored Azure Translator custom-model fine-tuning (TMX-based) as a possible alternative to the home-grown NMT models — the last significant experiment before the project's direction was settled: **use Azure's off-the-shelf translation engine, and put all the quality/terminology work into an LLM proofreading layer instead of a custom-trained translation model.** |
| May 2026 | **`Document-Tools` started** (initial commit May 12, 2026 — six days after the last `Pipeline` commit). This is the proof-of-concept product built on everything learned above. |
| May–Jul 2026 | Rapid build-out of `Document-Tools` (80+ commits): translation via Azure, multi-pass agentic proofreading, lexical-constraint enforcement, plain-language summarization, `.docx` formatting/localization/shrinking, and a versioned prompt/workflow/glossary database with a settings UI. Still under active development. |
| (side track, ongoing) | `ai_agent_prompting` — an internal experiment in multi-agent "debate" prompting (used, for example, to produce the Feb 2026 ADR above) as a way of stress-testing engineering decisions. Not a translation technique itself, but part of how some of the harder calls on this project were made. |

---

## 2. What Phases 1–5 Found

### Data is the hard part, not the model
Roughly 10,000 published CSAS documents were available, but many older documents had no French translation at all, and many more had translations only for the abstract and title page. OCR text quality varied widely, and correlating French/English sentence fragments required a custom search/matching algorithm rather than a simple aligner. A large share of the actual engineering effort across Phases 1–2 went into cleaning this corpus, not into the model training itself.

### Fine-tuning worked, but exposed diminishing returns and new problems
Fine-tuned M2M-100/mBART/Opus-MT models did produce measurable quality gains over base models on CSAS-style scientific text. But fine-tuning also had a cost: it surfaced training-data defects invisible before fine-tuning (missing punctuation, incomplete sentences, OCR noise), each of which triggered another cleaning pass. It was also inflexible — once a model was trained, changing a single preferred term or fixing a style rule meant retraining or bolting on more machinery, not editing a config file.

### The rule-based layer was the recurring failure point
The find-and-replace token system for enforcing preferred terminology (species names, place names, acronyms) was the single most iterated-on and ultimately most fragile part of the whole pipeline. It required four rounds of token redesign to stop translation models from mangling the tokens themselves, needed retry/fallback logic to survive token corruption, and — per the Feb 2026 internal review — was still failing on the large majority of tracked cases even with nine retries per sentence. An extra fine-tuning layer aimed at teaching the model to respect the tokens was tried and **decreased** overall quality, so it was dropped.

### Human evaluation matters and was built for, not skipped
A dedicated blind-survey tool (Phase 4) was built specifically so that model comparisons weren't just automated similarity scores — CSAS staff and translation professionals could rank and compare outputs (including the actual published Translation Bureau translations) without knowing which was which. This reflects a consistent thread through the whole project: automated metrics inform decisions, but they don't replace human judgment on translation quality.

### Cost/energy concerns were investigated and ruled out
Running an ensemble of multiple fine-tuned models per document was flagged as a possible cost/energy concern. Analysis showed the realistic annual cost (~200 documents/year) was on the order of $1.56 and 16 kWh — judged negligible, though noted as something to revisit if volume scaled up by orders of magnitude.

---

## 3. Why the Project Moved to Agentic Proofreading Instead of Fine-Tuned NMT + Rule-Based Layers

This is the central pivot of the whole `AI/` body of work, and it wasn't a hunch — it was driven by two consistent, measured failure modes:

**1. Fine-tuning a translation model produces funny, hard-to-predict artifacts.** Teaching a neural translation model to prefer specific terms, respect placeholder tokens, or follow house style rules doesn't compose cleanly with the model's general translation behaviour. Every attempt to bake preferences into the model or its token handling (custom tokens, encoder-level integration, an extra fine-tuning pass for token compliance) either broke in new ways or measurably *reduced* translation quality. The system was fighting the model instead of using it.

**2. A frontier LLM can use context to know when a rule doesn't apply — a fine-tuned NMT model and a deterministic script can't.** The whole point of terms like "preferred translation" or "lexical constraint" is that they're preferences, not absolutes: a place name embedded in a larger proper noun, a term inside a direct quotation, a scientific name that must stay in Latin regardless of surrounding language — all of these are contextual judgment calls. A regex-based find-and-replace has no way to know it's about to break something; it either fires or it doesn't. A general-purpose LLM proofreading pass, by contrast, can be handed a candidate substitution *and* the surrounding sentence and asked to apply it only where it actually makes sense — rewriting grammatical agreement around it, skipping it inside a quotation or a multi-word place name, and flagging genuine uncertainty instead of guessing.

The internal ADR from February 2026 made this concrete: the deterministic token-replacement approach was failing on 92% of a tracked sample even after nine retries per sentence, while the design rationale that followed (and was proven out days later in the `PilotTesting` prototype) concluded that a **deterministic scanner + LLM application** pattern — find the candidate terms mechanically, then let the LLM decide how to apply them in context — was the only approach that reliably preserved meaning. That pattern is exactly what shipped in `Document-Tools`'s lexical-constraints pass.

The broader consequence of this finding was a full change of architecture, not just a bug fix: the project stopped trying to train a better translation model, and instead adopted **Azure's off-the-shelf translation engine plus an agentic (LLM) proofreading layer** on top. Translation quality and terminology control moved from "trained into the model" to "checked and corrected afterward, in context, by a system that can reason about the surrounding text." This is a strictly more maintainable design: fixing a mistranslated term or a style rule is now a prompt/glossary edit, not a retraining run.

---

## 4. Where This Landed: `Document-Tools`

`Document-Tools` is the resulting proof-of-concept application, and it is deliberately broader than "a translator." It bundles a Streamlit-based set of `.docx` utilities that the CSAS/DFO team asked for during this research, on top of the same agentic-proofreading foundation:

- **Translate** — English ↔ French `.docx` translation via Azure AI Translator, with automatic image-shrinking for files over Azure's 10 MB limit.
- **Proofread** — the direct successor to the research above. Runs a configurable, versioned sequence of passes (a base LLM grammar/mistranslation review, then a deterministic-scan-plus-LLM lexical-constraint pass that enforces the preferred glossary in context) and outputs both a corrected document and a changes report. Works standalone on any translated document, not just ones produced by this tool.
- **Summarize** — plain-language summaries of technical documents for a general audience, chunked and refined section-by-section for long documents.
- **Format** — cleans up `.docx` formatting debris (manual font colours, fragmented text runs, smart tags, orphaned proofing marks), localizes numbers/punctuation between English and French conventions, and sets the correct proofing language.
- **Shrink** — standalone image re-compression for oversized `.docx` files.
- **Settings** — every prompt, workflow (ordered list of proofreading steps), and glossary entry (acronyms, technical terms, place names, species names, table variables) is editable directly in the UI and versioned in a SQLite database. Nothing requires a code change or a retrain.

**Why this matters relative to the earlier work:** every one of the fragility points found in Phases 1–5 — token corruption, model retraining to fix a single term, no way to adjust behaviour without an ML pipeline run — is gone. `Document-Tools` is tunable by a non-engineer through the Settings tab, in the same way a style guide or glossary is maintained today, and it's flexible enough to be pointed at problems well beyond translation (summarization, formatting, standalone proofreading of documents this tool never translated). That flexibility, not raw translation accuracy, is the main advantage this approach has over a fine-tuned NMT model or a commercial translation-only product.

**What's still open:** `Document-Tools` is a proof of concept, not a finished product. Prompt tuning, broader testing against real CSAS documents, additional proofreading passes, agentic (LLM-driven) formatting, and a general-purpose chat/tool-calling agent are all tracked as in-progress or deferred work in the app's own `ROADMAP.md`. And again: **translation and proofreading output from this tool is a draft for human review, not a final product** — the tool is meant to reduce reviewer workload and improve consistency, not to remove the reviewer.

---

## 5. Archival Map — What's in `AI/` and Its Disposition

| Folder | Role | Status |
|---|---|---|
| `DataCleaning`, `remote_create_training_data` | Phase 1 corpus construction | Superseded — findings absorbed into project decisions; not needed going forward |
| `FineTuning` | Phase 2 NMT fine-tuning | Superseded — abandoned in favour of Azure Translator + agentic proofreading |
| `RuleBasedTranslationMatching` | Phase 3 token-based find/replace | Superseded — the specific failure mode that motivated the pivot (Section 3) |
| `TranslationQualitySurveyApp` | Phase 4 blind evaluation tool | Complete, one-off use; evaluation methodology informed later decisions |
| `CSASTranslator` | Phase 5 integration/evaluation | Superseded by `Pipeline` |
| `Pipeline` | Production-track rebuild; site of the pivot to agentic proofreading and Azure-based translation | Superseded by `Document-Tools`; historically the most important repo in this folder |
| `PilotTesting` | Small, fast prototype that proved out the agentic proofreading pattern | Complete — directly informed `Pipeline`'s proofreader revamp and `Document-Tools`'s design |
| `ai_agent_prompting` | Internal multi-agent "debate" prompting experiment used for engineering decision-making (e.g. the Feb 2026 ADR) | Side experiment, not translation-specific; kept for reference on how design decisions were reached |
| `Portage-SMT-TAS` | Vendored copy of NRC's open-source Portage statistical MT system, evaluated as a possible alternative engine | Reference/vendor code, not original work; not pursued further |
| `DFO guidance`, `AI Platform Requirement Statement Validation`, `POC PPT Presentation`, `Documentation` | Supporting governance docs, presentations, and phase write-ups | Reference material; source for much of this summary |
| `Data`, `ollama_models`, `outputs` | Working data, model caches, generated artifacts | Local working storage, not source code; safe to archive/clean up with the rest |

This folder can be archived as-is. The active codebase going forward is `Document-Tools`.
