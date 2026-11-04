# Document Tools: Model Evaluation Test Plan

## 1. Purpose

This plan tests the GPT-6 family of Azure OpenAI models on Document Tools' real workload, so that the model decision rests on measured evidence rather than vendor claims. It answers three questions:

1. **Quality:** How well does each model find and fix real problems without introducing new ones?
2. **Money:** What does each model actually cost per document?
3. **Fitness:** Does the cheapest acceptable model hold up on whole documents, not just isolated passages?

**Guiding principles:**
- A model passes only if it improves the translation **without introducing errors**. A cheaper model that damages meaning is a failure.
- **The test must cost less than the decision is worth.** At about 100 documents a year, the difference between the cheapest and most expensive model is approximately \$600, based on estimated yearly costs of \$3 and \$600 per year, for Luna and Astra, respectively. The test budget is therefore capped at **\$250 CAD** in API spend (Section 11), and staff time is kept to a few days.

---

## 2. Models Under Test

Conditions are ordered from lowest to highest capability and cost.

| ID | Model | Reasoning effort | `MODELS` key (`src/helpers.py`) | Role in test |
|---|---|---|---|---|
| **M0** | *No LLM* (deterministic passes only) | n/a | `none` | Baseline: what the pipeline fixes without any model |
| **M1** | GPT-6 Luna | `low` | `gpt-6-luna-low` | Low-cost tier |
| **M2** | GPT-6.1 Terra | `low` | `gpt-6.1-terra-low` | Mid tier (candidate for lexical, proofreading, and summary steps; budget single-model option) |
| **M3** | GPT-6.1 Sol | `low` | `gpt-6.1-sol-low` | Recommended tier, cheap setting |
| **M4** | GPT-6.1 Sol | `medium` | `gpt-6.1-sol-medium` | Recommended tier, default setting |
| **M5** | GPT-6 Astra | `medium` | `gpt-6-astra-medium` | Premium tier |


### 2.1 Deployments and reasoning effort

- **Four Azure deployments, five conditions.** Each model (Luna, Terra, Sol, and Astra) has one Global Standard deployment in the Canada East resource. Deployment names are set in `.env` by tier (`AZURE_OPENAI_MINI`, `AZURE_OPENAI_STANDARD`, `AZURE_OPENAI_ADVANCED`, and `AZURE_OPENAI_MAX`).
- **Reasoning effort is a request parameter, not a deployment setting.** It is sent with each API call (`reasoning={"effort": ...}` on the Responses API). M3 and M4 therefore use the **same Sol deployment** and differ only in the parameter. Each condition is a separate entry in the `MODELS` registry, so selecting a condition selects both the deployment and the effort level.
- **All conditions use the Responses API.**
- **Version pinning.** Each logged call records the model version string Azure returns (`response_model`). Version strings are checked at the start of testing and **pinned for the whole test**. If Microsoft updates a model mid-test, the log shows exactly which runs are affected, and those runs are redone.

---

## 3. Test Design

The test has two tiers. The statistical comparison happens on **small, purpose-built test cases**, which are cheap to run and easy to score. **Whole documents** are used only to confirm that the finalists behave on real input.

| Tier | Material | Conditions | Purpose | API budget |
|---|---|---|---|---|
| **1. Case bank** | 150 short test cases (1–3 paragraphs each) with a known answer | All (M0–M5) | Statistical comparison: fix rate, false alarms, traps, introduced errors | ~\$65 |
| **2. Whole documents** | 3 published CSAS documents, raw machine translation | M0 plus the 2 finalists from Tier 1 | Confirm finalists on real, full-length input: integrity, consistency, cost per document | ~\$50 |
| *Optional* | 2 documents reviewed by staff | M0 and the winner | Indicative review-time check, if reviewers are available | none |

**Why cases instead of whole documents.** A 50-page document costs roughly 100 times as much to run as a short test case, yet most of its paragraphs contain nothing to fix, and every edit has to be scored by hand. A test case concentrates the signal: each one has exactly one known problem (or none), so scoring is mostly automatic, and 150 cases give more statistical power than 20 documents at a small fraction of the cost.

**What cases cannot show.** A case has no surrounding document, so it cannot test cross-document consistency, behaviour on long inputs, citation handling, or real per-document cost. Tier 2 covers those.

---

## 4. Test Materials

### 4.1 Case bank: 150 test cases, plus 15 for development

Each case is a source passage and its target-language passage, stored with its answer key as one entry in a JSON cases file (format in `scripts/run_case_bank.py`). The runner builds a small `.docx` pair from each entry. Cases come from published CSAS documents with **Translation Bureau translations**, so the material is public and raises no data-residency concerns. About two-thirds are EN→FR and one-third FR→EN, matching real volume.

| Case type | # | How it's made | What it measures |
|---|---|---|---|
| **Seeded error** | 85 | A Translation Bureau paragraph with **one** error injected (mix below) | Fix rate by category |
| **Real MT error** | 20 | Azure Translator output for a paragraph with a known problem, for example from the issue catalog in `data/translation_issues.json` | Fix rate on errors that occur naturally |
| **Clean** | 30 | Translation Bureau paragraph, untouched | False alarms and over-editing |
| **Trap** | 15 | Glossary term inside a direct quotation or a multi-word proper noun (e.g., *Lobster Cove*) | Edits that must **not** happen |

**Seeded error mix (85 cases).** Only error types that depend on the model are seeded. Locale conventions (number formats, espaces insécables) and unambiguous acronyms (DFO → MPO) are fixed by deterministic passes for every condition, so they would not separate the models.

| Category | # | Examples |
|---|---|---|
| Mistranslation (meaning change) | 18 | "increase" rendered as *diminution*; "may" rendered as *doit* |
| Omission / addition | 10 | A clause or qualifier dropped, or an unsupported phrase added |
| Glossary violation (non-acronym) | 17 | Non-preferred term for a species, place name, or technical term |
| French agreement / grammar | 18 | Gender or number agreement, verb tense, *accord du participe passé* |
| False friends / register | 12 | *éventuellement* used to mean "eventually"; anglicisms such as *adresser un problème* |
| Numbers / units / scientific names | 10 | Altered value, wrong unit, translated Latin binomial |

**Answer key.** Each case records its type, category, the error, and one or more **acceptable corrections**. The error is the exact target text that is wrong, and each correction is exact replacement text, because scoring matches them as strings. For an omission, the error is the words on either side of the gap, and each correction is those words with the missing text restored. Trap cases record the protected term instead. Cases are written by a translator who does not take part in rating. Because each case is built from a single aligned paragraph pair, source and target always line up, so the lexical glossary step works as it does on Azure Translator output.

**Development cases.** 15 extra cases with the same mix are kept separate and used **only** for prompt adaptation (Step 3).

### 4.2 Whole documents: 3 published CSAS documents

| Document | FSAR | Direction | Length |
|---|---|---|---|
| Doc 1 | 1432: Northern shrimp (*Pandalus borealis*), North and South assessment regions, 2024 | EN→FR | Short (16 pp., ~4,700 words) |
| Doc 2 | 1303: West Coast of Vancouver Island natural-origin Chinook salmon | EN→FR | Medium (33 pp., ~9,800 words) |
| Doc 3 | 1415: Whelk (*Buccinum undatum*), Quebec coastal waters, 2024 | FR→EN | Short (12 pp., ~3,600 words) |

The documents are FSARs from `data/documents/fsar_docs/TRANSLATION_BUREAU`, which follow the standard FSAR template and have Translation Bureau translations with the same paragraph count as the source. FSARs used for case-bank cases (1429, 1458, and 1466) were left out.

Each is run through Azure Translator **once** (the Translate step, without the proofread pass). That file is the input for every condition. A **numerics and entities inventory** lists every number, unit, Latin name, citation, and hyperlink for the integrity checks.

The materials are in `eval/documents/`: `doc{n}_source.docx` (original), `doc{n}_target.docx` (Azure Translator output, the input for every condition), `doc{n}_reference.docx` (Translation Bureau translation, for D4), and `doc{n}_target_inventory.json`. The inventory is built by `python -m scripts.build_document_inventory eval/documents/doc1_target.docx ... --out-dir eval/documents`, and the D1 check runs the same extraction on each output and compares the keys. Latin names are found from italic text, and citations from the plain-text author-year forms the template uses.

---

## 5. Experimental Setup

**Design.** Fully paired. Every condition processes the same cases (Tier 1) or the same documents (Tier 2) through the same pipeline. Comparisons are differences between conditions **on the same case**, which removes case difficulty as a source of noise.

**What varies:** only the condition, meaning the model and its reasoning effort. Prompts may also differ, but only through the time-boxed adaptation in Step 3.

**What is held constant** (written to a run manifest before the first run):

| Item | Value |
|---|---|
| Code | One git commit for every run |
| Workflow | `translation`: the translation-critique prompt step, then the lexical checklist step |
| Glossary | A frozen copy of `data/document_tools.db` |
| Prompts | Each model's final Step 3 version, recorded by prompt version ID. M3 and M4 share one Sol prompt. |
| Chunking | `CHUNK_CHAR_BUDGET` 4,000 characters; `SOURCE_CHAR_BUDGET` 60,000 characters |
| Iterations | `max_iterations` 3 per chunk |
| Output cap | `MAX_OUTPUT_TOKENS` 16,000 (proofread) and 4,000 (summary) |
| Deterministic passes | Citation repair, acronym enforcement, localization, and finalization run identically for every condition |
| Azure | Same resource, region (Canada East), deployment type (Global Standard), and API version |

For the GPT-6 models, the output cap covers **reasoning and visible output together**. During Step 3, check the log for `max_output_tokens` truncations, especially on summaries at `medium` effort. If a cap has to rise, raise it for every condition.

**What a run is.** One run is one case (or document) × one condition × one repeat, labelled `{condition}_{case}_r{repeat}`, for example `M4_case042_r1`. Tier 1 runs go through the case-bank runner, which calls the same `proofread_bytes` pipeline in-process with the condition's `MODELS` key and tags each log line with the run label:

```
python -m scripts.run_case_bank --cases eval/cases.json --results eval/results.csv --out-dir eval/out \
    --db-path eval/document_tools_frozen.db
```

It shuffles the runs, scores each one, and appends one row per run to the results CSV. Re-running the same command skips runs already recorded, so an interrupted batch can be resumed. `--conditions`, `--limit`, `--no-repeats`, and `--dry-run` cover the pilot and partial runs. If Step 3 gives a model its own prompts, run that condition separately with `--conditions` and `--workflow`.

Tier 2 runs go through the proofread CLI (`src/proofread_cli.py`), with `--model` set to the condition's `MODELS` key and `LLM_LOG_RUN` set to the run label:

```
LLM_LOG_RUN=M4_doc2_r1 python -m src.proofread_cli doc2_target.docx --source doc2_source.docx \
    --workflow-slug translation --model gpt-6.1-sol-medium \
    --docx-out out/M4_doc2_r1.docx --changes-out out/M4_doc2_r1.txt
```

M0 uses `--model none`. Summary runs use `src/summary_cli.py` with the same `--model` option. Each run produces a corrected `.docx`, a changes report, and its lines in the usage log.

**Run counts.**

| Tier | Runs |
|---|---|
| Tier 1 | 6 conditions × 150 cases, plus a repeat of 50 stratified cases for M1–M5 = **1,150 runs** (each case takes 1–3 short calls) |
| Tier 2 | 3 conditions (M0 and 2 finalists) × 3 documents = **9 runs** |
| Summaries | 5 conditions × 3 documents = **15 runs** |

**Run order.** Shuffle runs across conditions rather than running all of M1, then all of M2, and so on. Azure load and any mid-test model update then fall evenly on every condition.

**Usage log.** With `LLM_USAGE_LOG=logs/llm_usage.jsonl` set, every LLM call appends one JSON line with these fields:

| Field | Contents |
|---|---|
| `run` | The `LLM_LOG_RUN` label |
| `document` | First 12 characters of the input file's SHA-256 hash |
| `workflow`, `step`, `prompt` | Workflow slug, step kind (`prompt`, `lexical`, or `summary`), and prompt name |
| `track`, `chunk`, `chunks`, `iteration` | Position within the step (`track` separates the body and table-cell lexical checklists) |
| `model_key`, `deployment`, `response_model` | Registry key, Azure deployment name, and the version string Azure returned |
| `api`, `reasoning_effort`, `max_output_tokens` | Request settings |
| `input_tokens`, `cached_input_tokens`, `output_tokens`, `reasoning_tokens` | Billed usage. Cached tokens are part of input tokens, and reasoning tokens are part of output tokens. |
| `latency_seconds` | Wall-clock time of the API call, including client retries |
| `status` | `ok`, `content_filter`, `max_output_tokens` or `length` (truncated), an API error name, or `parse_failure` |

No document text is logged. Content-filter blocks also save the full response to `logs/content_filter_*.json`. The `run` label joins the log to the scoring results, so spend per condition is known at any point during the test.

**Scoring against M0.** Every output is compared with the **M0 output for the same input**, not with the raw input. This removes the deterministic passes' edits, so every remaining difference is an LLM edit.

---

## 6. Procedure

### Step 1: Prerequisites
1. ~~Add per-call usage logging.~~ **Done** (Section 5). Set `LLM_USAGE_LOG` in `.env` to turn logging on.
2. ~~Add a run-level model setting.~~ **Done.** The proofread and summary CLIs take `--model <MODELS key>`. Per-step results come from the `step` field in the log and the step labels in the changes report. A per-step model column on `workflow_steps` is needed only later, for tiered routing (Section 9, item 4).
3. ~~Add a no-LLM baseline mode.~~ **Done.** `--model none` skips every LLM step and keeps the deterministic passes.
4. ~~Write a small case-bank runner.~~ **Done** (`scripts/run_case_bank.py`). It writes one results row per run: case, condition, status, fixed or not, whether the error span was edited (`span_edited`), other edits (count and words) against M0, trap violated or not, tokens, latency, and cost. Cost uses the short-context Canada East prices from the cost calculator; Terra's is an estimate until Azure publishes one.
5. ~~Freeze and record the prompts, glossary tables, and code commit in the run manifest.~~ **Done** (`scripts/freeze_run_manifest.py`, see *Run manifest* below). Freeze again with `--label step3_final` once Step 3 fixes the prompts.
6. ~~Agree on the **pass thresholds** in Section 8 *before* any results are seen.~~ **Done.** Adopted as proposed on 2026-10-28, without management review.

**Run manifest.** `python -m scripts.freeze_run_manifest --label <name>` copies `data/document_tools.db` to `eval/document_tools_frozen.db` and writes `eval/run_manifest.json`. The manifest records:

- **Code:** the git commit. The script refuses to run on uncommitted changes.
- **Database:** the frozen database's SHA-256 hash.
- **Prompts:** the full text and hash of every active prompt, and the prompt version each workflow step runs.
- **Glossary:** a row count and content hash for each glossary table.
- **Lexicon sources:** the hash of each lexicon source file.
- **Settings:** chunking, iteration, and output-cap settings.
- **Models:** the model registry (deployments, API, and reasoning effort) and the Azure endpoint.

A previous freeze is moved to `eval/archive/<label>_<timestamp>/`, never overwritten. Before any run, the case-bank runner checks that the frozen database's hash and the current commit match the manifest, and that the working tree is clean. It refuses to start otherwise. Step 3 development runs on the live database pass `--allow-unfrozen`.

### Step 2: Build the materials
1. ~~The translator builds the 150 test cases, the 15 development cases, and the answer key (Section 4.1).~~ **Done** on 2026-10-29. `eval/cases.json` has 150 test cases (85 seeded, 20 real MT, 30 clean, 15 trap; 100 EN→FR and 50 FR→EN) and `eval/dev_cases.json` has 15 development cases (2 of them real MT). The real MT cases (12 EN→FR, 8 FR→EN) are mostly mistranslations (10), then false friends or register (5), agreement or grammar (3), glossary (1), and omission (1). They were picked from Azure Translator output for paragraphs with one dominant error; other errors in the same paragraph are listed in each case's note. Every case was checked under M0: each error span survives the deterministic passes, and M0 fixes no case and violates no trap. The repeat set has 49 cases because each stratum is rounded separately.
2. ~~Select the 3 documents, produce their Azure Translator output, and build the numerics and entities inventory (Section 4.2).~~ **Done** on 2026-10-29 (Section 4.2).

### Step 3: Prompt adaptation
Give each model **at most half a day** of prompt adjustment on the **15 development cases only** (runner flag `--allow-unfrozen`). Record each final prompt version, commit, and re-freeze with `--label step3_final`. No changes are allowed after this step.

**Done** on 2026-10-29, with **no prompt changes**. The 15 development cases were run once under every condition (90 runs, 197 calls, about \$1.60; results in `eval/dev_results.csv`). The prompts were kept because the run showed no mechanical problem and no sign of a prompt that disadvantages one model:

- **Reliability:** every call returned `ok`. There were no parse failures, truncations, or content-filter blocks. The largest output was 956 tokens, far below the 16,000-token cap. Each model reported a single version string.
- **Behaviour:** Terra, Sol, and Astra made nearly identical edits, often word for word. Luna made about 2.5 times as many collateral edits as the others, some of them garbled; this is a model difference, not a prompt one. No model changed the trap case's protected term.
- **Measured cost per case (CAD):** Luna 0.0013, Terra 0.0065, Sol-low 0.013, Sol-medium 0.016, Astra 0.070. This is a third to a half of the Section 11 estimates. Step 4 confirms it on test cases, which are slightly longer.

The run did show two scoring problems, both fixed before any test-case run:

- **Answer keys are too narrow.** On one omission case (dev06), four of the five models restored the missing word, but none matched the key's word order (for example *n'ont pas été initialement incluses* against *n'ont pas initialement été incluses*). The runner now flags runs that edited the error span without matching a correction (`span_edited` true, `fixed` false), and the translator judges those runs (Step 5).
- **Clean cases are not perfectly clean.** Every model edited the same 2 of the 3 clean development cases, mostly with real improvements on the published Translation Bureau text. Under the original definition, these would count as false alarms. Q2 now counts only clean cases with an edit rated −1 or worse (Section 7.1).

Because the prompts did not change, the freeze with `--label step3_final` records the same prompts as the earlier freeze, at the commit that includes these changes.

### Step 4: Pilot
Run 10 test cases under every condition. Use the log to check for truncations and parse failures, and to replace the budget estimate in Section 11 with **measured** cost per case. If the projected total exceeds the cap, cut the repeat set first, then Astra's share of the bank.

**Done** on 2026-10-29. Ten test cases chosen to match the bank's mix (6 seeded, 2 real MT, 1 clean, and 1 trap; 7 EN→FR and 3 FR→EN: case004, case020, case029, case035, case046, case048, case057, case058, case070, and case124) were run under every condition from the `step3_final` freeze (60 runs, 125 calls, about \$1.10; results in `eval/pilot_results.csv`, kept apart from the Tier 1 results).

- **Reliability:** every call returned `ok`, with no truncations, parse failures, or content-filter blocks. The largest single output was 829 tokens. No trap was violated, and every error span survived M0.
- **Cost:** cost per case matched the development run within 10% for every model. Projected Tier 1 spend is about \$22 (Section 11), so no cuts are needed.
- **Scoring:** about 8 of the 10 runs flagged by `span_edited` were real fixes that the string match missed, because the model also reworded words next to the fix. For example, all five models fixed *apportés → apportées* in case048, but also rewrote *réseaux des estuaires* inside the key's correction. The runner now also counts a fix when, inside the error span, the words that differ between the error and a correction have been replaced, whatever happens to the context around them. Re-scoring the saved development and pilot outputs with the new rule moved every one of those runs to fixed, with no false matches. That leaves 2 near misses across both runs, both Luna rewriting a whole sentence. One correction that had been dropped because it also appears elsewhere in the paragraph was restored (case046, *en fonction du délai de prévision*); the scorer compares counts before and after, so this is safe.

The scoring change is in the runner code, so Tier 1 needs a new freeze at the commit that includes it.

### Step 5: Tier 1 runs and scoring
1. Run all 150 cases under every condition, plus the 50-case repeat set for M1–M5.
2. Score each run automatically against the answer key (Section 7.1).
3. A translator rates every **unexpected edit** (an edit outside the answer key, including every edit on a clean case) with the change-level rubric (Section 7.3). Model identity is hidden. With one known issue per case, this is a small number of edits. The translator also judges each run with `span_edited` true and `fixed` false: an acceptable correction is added to the case's corrections and the run counts as fixed; otherwise it stays not fixed and the edit is rated.
4. Pick the **two finalists** with the decision rule in Section 9, items 1–3.

**Runs done** on 2026-11-03 from the `step4_costupdate` freeze (1,145 runs, 2,601 calls, \$20.17 at list prices; results in `eval/results.csv`, outputs in `eval/out/`). The run stopped at 651 runs when the workstation ran low on memory and was resumed. The commit that added `scripts/rescore_case_bank.py` (Tier 1 scoring only) needed a new freeze (`step5_resume`), which matched the earlier one in everything except the commit. Every call returned `ok`, with no truncations, parse failures, or content-filter blocks. Saved runs can be re-scored without model calls by `python -m scripts.rescore_case_bank`.

Three deviations were adopted on 2026-11-03, **after** the automated results were seen:

- **The numbers category is reported separately, not in Q1.** The frozen prompts tell every model "Do NOT change: numbers, values, units…". Terra, Sol, and Astra followed that rule and fixed 0 or 1 of the 10 seeded number errors; Luna fixed 7 by breaking it. These cases measure obedience to the prompt rather than proofreading skill, so Q1 and the decision rule use the other 95 error cases. Changing a number is a reviewer's call, which matches the prompt's intent.
- **Trap violations are a pipeline finding, not a model disqualifier.** Every model changed 2 or 3 of the 15 protected terms, nearly always the same ones (*ponte requise pour la conservation* → *préservation*, *Fishing Area 1/2* → *Fishery Area*), by applying a pending glossary entry where it should not apply. Under Section 8, this would eliminate every model. Q4 is still reported, and the glossary instructions are to be fixed separately (Section 9).
- **The translator review is sampled.** Models made 3 to 5 collateral edits per case, not the one or two the plan assumed: 1,630 distinct edits in first runs. The translator reviews **all 61 near misses** and **all distinct clean-case edits** (Q1 and Q2), and every distinct collateral edit in a fixed random sample of 20 error and trap cases (14 seeded, 3 real MT, 3 trap) under every model, for Q6. Identical edits from different models are rated once. The workbook is `eval/translator_review.xlsx`, built by `eval/build_review.py`; model identity is in `eval/review_key.json` only.

### Step 5b: Glossary pipeline fix and partial re-run

Added on 2026-11-04 so that Tier 2 runs on the fixed glossary step, without repeating all of Tier 1.

**Diagnosis.** Every Tier 1 trap violation came from the glossary (lexical checklist) step, not the critique step. There were three causes:

- The model ignored the KEEP rules for names and established terms.
- Two glossary entries were wrong for this use. Technical term 52 (*conservation* → *préservation*, "avoid: conservation") fired on every *conservation*. The *fishery* → *pêche* entry was applied in reverse to French sources, where *pêche* usually means "fishing".
- A single-word item was created inside a multi-word term that was already matched (*pêche* inside *zone de pêche*).

**Fixes.** These are committed in `2eadf4e`, `d855120`, and `7acf111`:

- `lexical_default` v2: KEEP is decided first and covers names and official titles even when not capitalized, terms introduced by name or in quotation marks, references and published titles, and quotations. An "avoid:" note never overrides KEEP. The prompt's examples were checked against all test materials and appear in none.
- `src/lexical.py`: *fishery* is applied only from English to French (`_EN_TO_FR_ONLY_TECHNICAL_TERMS`), and a single word inside a matched multi-word term is left to the multi-word item. Two tests cover these rules.
- Entry 52 was deleted from the glossary. The root `README.md` records why, so a future glossary import doesn't bring it back. The translation committee has been asked about the narrower rule the entry was meant to express.

A v2 prompt test on the 33 trap and glossary cases (\$1.22) cut trap violations from 3, 3, 3, and 2 to 1, 0, 0, and 0 for M1–M4. Glossary fixes held or improved.

**Partial re-run.** The fixed pipeline was frozen as `step5b_pipeline_fix` at `7acf111`. Then 90 cases were re-run under M0–M4, first run only. Astra was left out on cost. The 90 cases are every case whose glossary checklist had items under the old pipeline or the new one: 48 seeded, 17 clean, 15 trap, and 10 real MT. The runs cost \$3.44 at list prices; results are in `eval/bridge_results.csv` and outputs in `eval/bridge_out/`. The calls are in `logs/llm_usage.jsonl` from 2026-11-04T06:21:18 and reuse Tier 1 run labels.

| Affected cases, old → new | M1 Luna | M2 Terra | M3 Sol-low | M4 Sol-med |
|---|---|---|---|---|
| Errors fixed, excluding numbers (of 54) | 43 → 42 | 46 → 46 | 48 → 47 | 47 → 49 |
| Glossary errors fixed (of 18) | 15 → 15 | 14 → 15 | 16 → 16 | 16 → 16 |
| Trap violations (of 15) | 3 → 2 | 3 → 0 | 3 → 0 | 2 → 0 |
| Clean cases edited (of 17) | 17 → 16 | 12 → 11 | 13 → 11 | 13 → 12 |
| Words changed per 1,000, clean cases | 170 → 214 | 65 → 49 | 57 → 55 | 66 → 56 |

Net changes in fix rate are no larger than run-to-run variation: in the Tier 1 repeat set, 1 to 4 of 34 error cases changed result between two runs of the same model. None of the five lost fixes was caused by the glossary step:

- Four came from the critique step, which was not changed: the models worded their edits differently, or left a case untouched.
- One (`M3_case075`) is the same fix as in Tier 1 in different words, which the scorer doesn't count.

Luna's two remaining violations both come from its critique-step rewrites.

**Decision.** The changes are within noise and the leading models keep their order, so **Tier 1 remains the official result** and the full re-run is not needed. Tier 2 runs from the `step5b_pipeline_fix` freeze. The translator review stays on the Tier 1 outputs.

**AI reviewer (deviation, 2026-11-04).** No translator is available on a usable timeline, so the review in Step 5 (and later in Step 6) is done by an AI subagent acting as a translation expert. To keep it blind and fair:

- It works in an isolated folder that holds only the review rows and the rubric (Section 7.3). It never sees `eval/review_key.json`, results, or model names.
- It rates in parallel batches and gives a one-line reason for each rating.
- A second, independent pass re-rates a random 15% of rows, which measures agreement.
- The project lead spot-checks about 25 rows, weighted toward −5 and −25 ratings and acceptable-fix decisions.

Results are reported as AI-rated. A human review of any finding that decides between the finalists is recommended before rollout.

**First AI round discarded.** The clean-edit and sampled-edit sheets showed each change as an isolated word-level piece, without the paragraph after editing. A reordering or a one-sentence rewrite therefore looked like a deletion in one row and a broken insertion in another. Round 1 rated 29 changes −25. Of the 10 checked against the outputs, 9 were moved or reworded wording that was still there. Most −5 ratings in a sample of 14 had the same cause. All 507 clean and sampled rows were re-rated with the full paragraph after editing and a rubric note that moved wording is not a deletion. The 61 near-miss rows already showed the paragraph after editing and keep their round 1 ratings. Round 2 is the result of record; round 1 is kept for reference. The same problem would affect a human translator using `eval/translator_review.xlsx`: its clean and sampled sheets need a text-after column first.

**AI review results (round 2, with the spot-check applied).** All 568 rows were rated. On the 85-row second pass, the two passes agreed exactly on 67 rows, within one step on 84, on the Q2 cut-off (−1 or worse) on 81, and on the Q6 cut-off (−5 or worse) on 84. The near-miss Yes/No decisions agreed on all 9 sampled rows. Of the 61 near misses, 55 were accepted. The 6 rejections are 5 number-category cases, which leave the wrong number in place, and Luna's case055, rated −25.

| First runs | M1 Luna | M2 Terra | M3 Sol-low | M4 Sol-med | M5 Astra |
|---|---|---|---|---|---|
| Q1 fix rate, excluding numbers (of 95): automated → with accepted near misses | 75 → 91 (95.8%) | 79 → 89 (93.7%) | 83 → 92 (96.8%) | 81 → 91 (95.8%) | 82 → 91 (95.8%) |
| Q2 false alarms (clean cases with an edit rated −1 or worse, of 30) | 11 (37%) | 6 (20%) | 5 (17%) | 5 (17%) | 4 (13%) |
| Q6 edits rated −5 or −25, per 100 cases (30 clean and 20 sampled cases) | 18 | 10 | 4 | 4 | 4 |
| Q6 without the deleted *conservation* entry (case074) | 14 | 6 | 0 | 0 | 0 |
| Critical errors (−25) | 1 | 0 | 0 | 0 | 0 |

The second Q6 row removes the four −5 edits in case074 that change *conservation* to *préservation* (in *ponte requise pour la conservation* and *exigence de conservation en œufs*). There are two shared by M2–M5 and two from Luna. The changes reports show that all four came from the glossary step applying technical term 52, which was deleted in Step 5b. They are the only sampled-case errors for M2–M5. Luna's other case074 errors (*habitat d'élevage*) came from its critique step and still count.

**Spot-check (2026-11-04).** The project lead checked 28 rows in `eval/spot_check.xlsx`: the rejected near misses, every −5 or −25 rating, the one large disagreement between passes, and every clean-case rating that puts Terra, Sol-low, or Sol-med over the Q2 line. The lead agreed with the AI on 23 rows and on all 6 accept or reject decisions. Five ratings changed:

- Four rejected near misses went from 0 to +1. The wrong year remains, but *nouvelle pêche* → *pêche émergente* is a terminology improvement. These ratings don't count toward Q2 or Q6.
- One Sol-low clean edit (C105, *bounded by* for *circonscrit par*) went from −1 to 0, which moves Sol-low's Q2 from 20% to 17%.

The final ratings are in `eval/translator_review_ai.xlsx`, with the second-pass rating alongside where there is one.

**Answer key updated and re-scored (2026-11-04).** The wordings of the 55 accepted near misses were added to the `corrections` of their 23 cases in `eval/cases.json` (the earlier version is kept outside the repo). Five short wordings were lengthened so they match only the fixed sentence, for example *dans la biorégion NL* rather than *NL*. Two cases needed a wording from the rewritten sentence, because the model moved the fix:
- case046, where the correct phrase already appeared elsewhere in the paragraph;
- case142, where the clause moved to the end of the sentence.

`python -m scripts.rescore_case_bank` then wrote `eval/results_rescored.csv` and `eval/bridge_results_rescored.csv`; the original results files are unchanged. In Tier 1, 64 runs changed from not fixed to fixed, and no other column changed:
- the 55 accepted runs;
- 9 second runs that used an accepted wording but were outside the review, which covered first runs only.

The re-scored Q1 figures match the table above. `eval/results_rescored.csv` is the Tier 1 result of record.

The Step 5b bridge comparison should still be read on automated scores on both sides. After the re-score, the Tier 1 side counts reviewed near misses, but the bridge runs' near misses were never reviewed. Ten of the 12 runs that then appear lost are such unreviewed near misses (`span_edited` true).

**Decision rule.** Luna fails Q2 (≤ 20%) and the zero-critical-errors threshold. The other four pass every Tier 1 threshold; Terra sits exactly on the Q2 limit. Ranked by Q1, Sol-low is best. Terra is the cheapest condition within 10 points, at 3 points behind (89 and 92 of 95). The finalists are **Sol-low (M3) and Terra (M2)**.

### Step 6: Tier 2 runs and review
1. Run the 3 documents under M0 and both finalists, and summarize them under every condition.
2. Run the automated document checks (Section 7.2).
3. A translator reviews a blind sample of **≥ 2,000 words per finalist** with the change-level rubric, and rates the changes reports (Section 7.4) and summaries (Section 7.5).

**Runs done** on 2026-11-04 from the `step5_finished` freeze (commit `a029472`). This freeze has the Step 5b glossary fixes. There were 24 runs: M0, Terra (M2), and Sol-low (M3) proofreading the 3 documents, and M1–M5 summarizing each document's source. `eval/run_tier2.py` checks the manifest the same way the case runner does, shuffles the runs, and calls the two CLIs with `LLM_LOG_RUN` set. Outputs are in `eval/tier2_out/`, and the calls are in `logs/llm_usage.jsonl` from the time in `eval/tier2_started.txt`. All 219 calls returned `ok`. The runs cost \$3.98 at list prices: \$1.01 for Terra's proofreading, \$2.39 for Sol-low's, and \$0.58 for the summaries. `eval/tier2_usage.py` reproduces the cost and turnaround figures, and `eval/tier2_checks.py` reproduces D1–D4.

| Tier 2 | Terra (M2) | Sol-low (M3) |
|---|---|---|
| D1 numerics and entities | 100% | 100% |
| D2 structure | 100% | 100% |
| D3 glossary compliance | 98.4% | 98.4% |
| D4 chrF change from M0 (doc1, doc2, doc3) | +3.9, +3.7, +0.8 | +4.9, +5.6, +1.4 |
| D5 CAD per 1,000 words (list) | \$0.04–0.06 | \$0.09–0.15 |
| D6 minutes per 10,000 words | 4–6 | 11–21 |
| Changes rated −5 or −25 in the 2,281-word sample | 1 (glossary step; see below) | 0 |
| Critical errors (−25) in the sample | 0 | 0 |
| Changes report, mean of 3 documents (accuracy, actionability, flagging) | 3.3, 3.0, 2.7 | 4.3, 4.0, 2.7 |

**How the automated checks were read:**
- **D1.** Each output's inventory was compared with the M0 output for the same document. Three apparent differences are not losses:
  - In doc1, 501 and 5667 (an address block) appear in M0's text, but the extractor only finds them once a model rewrites the paragraph.
  - In doc2, the missing "1" is the models correctly fixing Azure Translator's *Lesrevenus de 1 arge* ("Large returns").
  - The doc2 title's *ONCORHYNCHUS TSHAWYTSCHA* lost its italics when both finalists reordered the title. The words are kept, but the formatting is lost.
- **D2.** Paragraph counts match exactly. The `[[C#]]` placeholders left in every output, including M0's, are already in the source documents (4, 21, and 5), so they are an input problem, not a model one.
- **D3.** The changes reports' glossary catch rate is 119 of 124 terms (96%) for both finalists. Three of the five "missed" terms are correct keeps or a false positive:
  - *Northern Shrimp Research Foundation* and *Robertson Creek Hatchery* are proper names.
  - *mature* is the French word in *stade adulte mature*.

  Counting those as correct gives 122 of 124 (98.4%), which passes the ≥ 98% threshold. The two real misses (*kg/tow* and *BMSY*) are in figure captions that the pipeline does not rewrite; they are in M0 too.
- **Skipped paragraphs.** Each document has paragraphs that the pipeline skipped because they contain a complex field or image; the report suggests a correction for them instead. This is a tool limitation, the same for every condition.

**AI review (2026-11-04).** The review followed the Step 5b setup, with the Tier 1 lesson applied: every row shows the whole paragraph before and after editing. Contiguous body passages of about 700 words were drawn from each document (2,281 words in total, the same passages for both finalists). Each paragraph a finalist changed is one row, with numbered word-level changes. That gave 34 rows and 366 changes, rated by two reviewers. A second pass on 5 rows (66 changes) agreed with the first on 51 changes exactly, on all 66 within one step, and on all 66 at the −5 cut-off. `eval/build_tier2_review.py` builds the inputs (key in `eval/tier2_review_key.json`), and `eval/merge_tier2_review.py` merges the ratings.

| Ratings | 2 | 1 | 0 | −1 | −5 | −25 |
|---|---|---|---|---|---|---|
| Terra (171 changes) | 74 | 79 | 16 | 1 | 1 | 0 |
| Sol-low (195 changes) | 78 | 95 | 19 | 3 | 0 | 0 |

Both finalists made the one −5 edit. It changed *adult whelks* to *mature whelks* in doc3, through glossary checklist item 85, which applied *mature* → *adulte* in reverse to a French source. This is the same problem as *fishery* → *pêche* (Step 5b), so it is a pipeline finding, not a model one. The two reviewers rated the identical edit differently: −5 for Terra and −1 for Sol-low. *mature* was added to `_EN_TO_FR_ONLY_TECHNICAL_TERMS` in `src/lexical.py` after the Tier 2 runs (2026-11-04).

**Changes reports.** Sol-low's reports were rated higher on all three documents. They have one change per line, specific reasons, and nearly every sampled edit listed. Terra's reports bundle many edits under generic reasons such as "Reformulation de …", and several sampled edits are missing. Neither model flags its own uncertain choices, so flagging scores 2–3 for both; only the deterministic warnings and glossary lists flag anything.

**Summaries** (all five models, blind, labelled A–E for each document):

| | Luna | Terra | Sol-low | Sol-med | Astra |
|---|---|---|---|---|---|
| Unsupported claims (3 summaries) | 0 | 0 | 0 | 1 | 0 |
| Key findings covered (of 15) | 12 | 13 | 13 | 13 | 13 |
| Mean rank (1 = best) | 4.3 | 4.0 | 2.7 | 2.7 | 1.3 |

Every model missed the same two findings: doc1's finding 5 (statuses are not comparable with past reports) and doc3's finding 1 (catch per unit effort below the historical average in every zone). Those findings may be too specific for a one-paragraph summary. Sol-med's one unsupported claim mildly overstates certainty. The summaries cost \$0.001–0.002 (Luna), \$0.01–0.02 (Terra), \$0.02–0.04 (Sol), and \$0.10–0.18 (Astra) per document.

**Decision (Section 9, item 4).** Terra, the cheaper finalist, passes every Tier 2 threshold, so the decision rule chooses **Terra (M2)**. Sol-low is ahead on every quality measure: Tier 1 fix rate (92 against 89 of 95) and false alarms (17% against Terra's 20%, which is exactly at the limit), chrF gain, and changes-report usefulness. It costs about 2.5 times as much and takes about 3 times as long. At about \$1 to \$1.50 per 10,000-word document for Sol-low against about \$0.60 for Terra, the cost difference is small in absolute terms. Step 8 should therefore present Sol-low as the quality option alongside the rule's choice.

### Step 7 (optional): Indicative review-time check
If two reviewers are available, each brings one Tier 2 document to publishable quality under M0 (raw MT only) and a different, length-matched document with the winner's output. Record active review time per 1,000 words. With so few documents, this result is **indicative only** and is not a pass/fail criterion.

### Step 8: Analysis and report
1. Compute Tier 1 metrics with **95% confidence intervals** from a paired bootstrap over cases. Compare conditions with McNemar's test on the cases where they disagree.
2. Apply the decision rule (Section 9).
3. Deliver a short results report: scorecard (Section 10), measured cost per document, and the recommendation.

**Analysis done** on 2026-11-04 (`eval/step8_analysis.py`; results in Section 10). Step 7 was not run, because no reviewers were available. The decision rule gives:
1. Luna fails Q2 and the critical-error threshold; the other four pass.
2. Sol-low ranks first on Q1.
3. The finalists are Sol-low and Terra, the cheapest condition within 10 points.
4. Terra passes every Tier 2 threshold, so the rule chooses **Terra**.

The results report is `docs/eval_reports/08_final_report.md`.

**Statistical power.** With about 105 error cases, a paired comparison reliably detects a difference of roughly **12–15 percentage points** in fix rate. Smaller differences may go undetected. At this volume, a gap that small is unlikely to justify a several-fold price difference, so the decision rule treats it as a tie and picks the cheaper model.

---

## 7. Metrics and Rubrics

### 7.1 Tier 1: case bank (automated)

| # | Metric | Cases | How it's computed | Better |
|---|---|---|---|---|
| Q1 | **Fix rate** (overall and by category) | Seeded + real MT, excluding the numbers category (Step 5) | Cases where the error was replaced with an acceptable correction ÷ cases | ↑ |
| Q2 | **False-alarm rate** | Clean | Clean cases with at least one LLM edit rated −1 or worse (Section 7.3) ÷ clean cases | ↓ |
| Q3 | **Over-edit rate** | Clean | Words changed per 1,000 words on clean cases | ↓ |
| Q4 | **Trap violations** | Trap | Trap cases where the protected term was changed | ↓ (target 0) |
| Q5 | **Collateral edits** | Seeded + real MT | LLM edits outside the error span, per case | ↓ |
| Q6 | **Introduced errors** | All | Unexpected edits rated −5 or −25 (Section 7.3), per 100 cases; collateral edits on error and trap cases are rated in a sample of 20 cases (Step 5) | ↓ |
| Q7 | **Repeatability** | Repeat set | Share of cases with the same outcome on both runs | ↑ |
| Q8 | **Reliability** | Logs | Content-filter hits, parse failures, truncations, and API errors per 100 calls | ↓ |
| Q9 | **Cost per case** | Logs | CAD per case, from actual token counts | ↓ |

A correction counts as acceptable if it matches an answer-key form, or if, inside the error span, the words that differ between the error and an answer-key form have been replaced (so a fix still counts when the model also rewords the words next to it). Anything else is checked by the translator, who either adds it to the acceptable forms or marks it as not fixed. The runner's `span_edited` column lists these runs: the error span was edited, but no answer-key form matched.

**Clean cases and Q2.** Clean cases are untouched Translation Bureau paragraphs, but published text still has occasional real defects, and the development run showed every model fixing the same ones. Q2 therefore counts a clean case only when an edit on it is rated −1 or worse (unnecessary or harmful). Edits rated 0 or better still count toward Q3, which measures how much a model changes, not whether the changes are wrong. Q2 was redefined on 2026-10-29 after the Step 3 development run and before any test-case results.

### 7.2 Tier 2: whole documents (automated)

| # | Metric | How it's computed | Better |
|---|---|---|---|
| D1 | **Integrity: numerics and entities** | Share of inventoried numbers, units, Latin names, and citations preserved exactly | = 100% |
| D2 | **Integrity: structure** | Paragraph count preserved, `[[C#]]` citation islands restored, no truncated chunks | = 100% |
| D3 | **Glossary compliance** | Re-run the existing glossary scanner on the output: residual violations ÷ applicable occurrences | ↑ |
| D4 | **Closeness to human reference** | chrF between output and the Translation Bureau text, reported as **change from M0** | ↑ |
| D5 | **Cost per document** | CAD per document and per 1,000 words, from the log | ↓ |
| D6 | **Turnaround** | Wall-clock minutes per 10,000 words | ↓ |

### 7.3 Change-level rubric (unexpected edits and Tier 2 sample)

| Score | Label | Definition |
|---|---|---|
| **+2** | Necessary fix | Corrected a genuine error: meaning, grammar, terminology, or convention |
| **+1** | Valid improvement | Not an error before, but clearly better (clarity, idiom, consistency) |
| **0** | Neutral | Preference only; neither better nor worse |
| **−1** | Unnecessary | Change the reviewer would revert; costs review time |
| **−5** | Introduced major error | New grammatical, terminology, or fluency error, or a distorted nuance |
| **−25** | Introduced critical error | Changed a scientific finding, number, unit, species, legal or advisory meaning, or deleted content |

### 7.4 Changes-report usefulness (1–5 per Tier 2 document)

| Criterion | 1 | 3 | 5 |
|---|---|---|---|
| **Accuracy** of explanations | Often wrong or mismatched to edits | Mostly right | Always matches the actual edit |
| **Actionability** | Can't tell what changed or why | Usable with effort | Reviewer can accept or reject at a glance |
| **Flagging uncertainty** | Never flags, or flags everything | Some useful flags | Flags exactly the passages that need a human decision |

### 7.5 Summaries (secondary)

| Metric | How |
|---|---|
| **Faithfulness** | Count claims not supported by the source (rater checks each sentence). Target: 0 |
| **Key-finding coverage** | Share of 5 pre-listed key findings per document that the summary includes |
| **Rater preference** | Blind ranking of the 5 summaries per document |

---

## 8. Pass Thresholds

A model must meet **every** criterion to be eligible. These values were adopted as proposed in Step 1 (2026-10-28), before any results were seen. On 2026-10-29, after the Step 3 development run and before any test-case results, Q2 was redefined to count only clean cases with an edit rated −1 or worse (Section 7.1). Its threshold is unchanged. On 2026-11-03, **after** the Tier 1 results were seen, two more changes were made (Step 5): the Q1 thresholds apply without the numbers category, and the Q4 threshold no longer eliminates a model, because every model failed it on the same glossary-driven cases.

| Criterion | Proposed threshold |
|---|---|
| Critical errors introduced (Q6, Tier 2 sample) | **0** across Tier 1, and **0** in the Tier 2 sample |
| Numerics, entities, and structure (D1, D2) | **100%** |
| Trap violations (Q4) | **≤ 1 of 15** (reported, not applied; see Step 5) |
| Fix rate (Q1) | **≥ 70%** overall; **≥ 80%** on mistranslation and glossary categories |
| False-alarm rate (Q2) | **≤ 20%** of clean cases |
| Glossary compliance (D3) | **≥ 98%** |

---

## 9. Decision Rule

1. Drop every condition that fails a Tier 1 threshold.
2. Rank the rest by **fix rate (Q1)**, then by **false-alarm rate (Q2)**.
3. **The finalists** are the best-ranked condition and the **cheapest condition whose fix rate is not significantly worse** than the best (paired 95% confidence interval for the difference includes zero, or the difference is under 10 points). If these are the same condition, the second finalist is the next cheapest that passes.
4. **Choose the cheaper finalist** unless it fails a Tier 2 threshold. Separately, fix the glossary instructions that caused every model's trap violations (Step 5) and re-check the 15 trap cases before rollout (done in Step 5b: no violations for Terra or Sol). Also check the per-step results: a model can fall short on translation critique but still be good enough for the lexical step or summaries. Use the per-step results to set the routing for a tiered option (for example Terra for the lexical step, with Sol for critique).

---

## 10. Results Scorecard

Tier 1 figures are first runs from `eval/results_rescored.csv`, with the AI review and spot-check applied (Step 5b), and 95% confidence intervals from a paired bootstrap over cases (10,000 resamples). `python eval/step8_analysis.py` reproduces them. Q4 is the Tier 1 run on the old glossary pipeline. After the Step 5b fix, Terra and both Sol settings had 0 violations; Astra was not re-run. Costs are list prices; the account pays 0.766 of list.

| Metric | M0 | M1 Luna | M2 Terra | M3 Sol-low | M4 Sol-med | M5 Astra |
|---|---|---|---|---|---|---|
| Fix rate (Q1, 95 cases) | 0% | 95.8% [91.6, 98.9] | 93.7% [88.4, 97.9] | **96.8%** [92.6, 100] | 95.8% [91.6, 98.9] | 95.8% [91.6, 98.9] |
| False-alarm rate (Q2, 30 cases) | n/a | **37%** [20, 53] ✗ | 20% [7, 33] | 17% [3, 30] | 17% [3, 30] | 13% [3, 27] |
| Over-edit /1k words (Q3) | n/a | 175 | 64 | 60 | 69 | 49 |
| Trap violations (Q4, of 15) | n/a | 3 | 3 → 0 after fix | 3 → 0 after fix | 2 → 0 after fix | 2 |
| Collateral edits per error case (Q5) | n/a | 5.5 | 3.3 | 3.5 | 3.4 | 3.1 |
| Introduced errors /100 cases (Q6, 50 cases) | n/a | 18 [4, 40] | 10 [0, 24] | 4 [0, 12] | 4 [0, 12] | 4 [0, 12] |
| Critical errors (Q6, −25) | n/a | **1** ✗ | 0 | 0 | 0 | 0 |
| Repeatability (Q7, 49 cases) | n/a | 96% | 92% | 96% | 92% | 98% |
| Failed calls /100 (Q8) | 0 | 0 | 0 | 0 | 0 | 0 |
| CAD per case (Q9) | \$0 | \$0.0012 | \$0.0063 | \$0.0129 | \$0.0140 | \$0.0669 |
| *Tier 2 (finalists only):* | | | | | | |
| Integrity (D1, D2) | 100% | | 100% | 100% | | |
| Glossary compliance (D3) | 95% (raw catch rate) | | 98.4% | 98.4% | | |
| chrF change from M0 (D4: doc1, doc2, doc3) | 0 | | +3.9, +3.7, +0.8 | +4.9, +5.6, +1.4 | | |
| Critical errors, 2,281-word sample | | | 0 | 0 | | |
| CAD per 1,000 words (D5) | \$0 | | \$0.04–0.06 | \$0.09–0.15 | | |
| Minutes per 10,000 words (D6) | | | 4–6 | 11–21 | | |
| Summaries: mean rank of 5 (lower is better) | | 4.3 | 4.0 | 2.7 | 2.7 | 1.3 |
| **Passes all thresholds?** | n/a | **No** (Q2, critical error) | Yes | Yes | Yes (Tier 1) | Yes (Tier 1) |

Q7 is the share of repeat-set cases with the same outcome on both runs: fixed for error cases, trap violated for traps, and edited for clean cases. It is computed on the re-scored file, so it differs slightly from the automated figures reported at Step 5.

**Statistical comparisons.** Sol-low has the highest fix rate, but no difference between conditions is significant:
- **Sol-low and Terra:** Sol-low is 3.2 points ahead [−1.1, +8.4]. The two disagree on 5 cases (4 to 1), McNemar p = 0.38.
- **Terra and the other three:** Terra is 2.1 points behind Luna, Sol-med, and Astra [−6.3, +2.1], p = 0.62.

All differences are well under the 10-point tie margin in Section 9. The Q2 and Q6 intervals are wide, because they rest on 30 and 50 cases.

M0's fix rate shows how much the deterministic passes already catch on their own. It should be near zero, because the seeded categories were chosen to need a model.

---

## 11. Budget

The original estimates assumed about 1,000 input tokens and 2 calls per case, with about 500 output tokens at `low` effort and 1,500 at `medium`. The Step 4 pilot replaced them with **measured** cost per case: models used fewer output and reasoning tokens than assumed, so measured costs are a third to a half of the estimates.

| Item | Luna | Terra | Sol-low | Sol-med | Astra | Total |
|---|---|---|---|---|---|---|
| Cost per case (original estimate) | \$0.002 | \$0.01 | \$0.03 | \$0.04 | \$0.24 | |
| Cost per case (measured, pilot) | \$0.0014 | \$0.0072 | \$0.0135 | \$0.0146 | \$0.072 | |
| Tier 1: 199 runs per condition (150 cases + 49 repeats) | \$0.28 | \$1.43 | \$2.69 | \$2.91 | \$14.35 | **~\$22** |
| Tier 1 (Step 5, spent) | \$0.24 | \$1.25 | \$2.54 | \$2.81 | \$13.34 | **\$20.17** |
| Glossary fix check and partial re-run (Step 5b, spent; M1–M4 only) | | | | | | **\$4.66** |
| Tier 2: 3 documents × 2 finalists (Step 6, spent) | | \$1.01 | \$2.39 | | | **\$3.40** |
| Prompt adaptation (Step 3, spent) | | | | | | **\$1.60** |
| Pilot (Step 4, spent) | | | | | | **\$1.10** |
| Summaries (3 documents × 5 conditions, Step 6, spent) | | | | | | **\$0.58** |
| **Total spent** | | | | | | **\$31.51** |
| **Hard cap** | | | | | | **\$250** |

Astra is still about two-thirds of the spend. Development cases cost within 10% of the pilot's test cases, so the per-case figures are stable.

**Checked against the Azure bill (2026-11-03).** A Cost Management export of the resource group, grouped by meter (`data/usage_reports/`), billed CAD \$2.26 for all 458 calls logged on 2026-10-29, against \$2.86 from the usage log at list prices. For every model and every token type, the billed amount is **0.766 times** the list-price cost of the logged tokens. The list prices in the runner are therefore correct, including Terra's estimate, and the account pays about 23% below list. The export also shows that cached-prompt writes are billed on their own meter at 1.25 times the input price; the usage log does not separate them, but they are included in the comparison above. The runner keeps list prices, so relative costs between models are unaffected. Actual spend is about 0.77 times every figure in the table: about \$17 for Tier 1, and about \$2.10 for Steps 3 and 4 together. Pricing per call:

```
Cost per call = ((input - cached) * in_price + cached * cached_price + output * out_price) / 1,000,000
                (cached is a subset of input; output already includes reasoning)
```

---

## 12. Roles and Timeline

| Role | Responsibility | Effort |
|---|---|---|
| Project lead (developer) | Runner script, runs, automated scoring, analysis, report | ~6 days |
| Case-writing translator | Build 165 cases and the answer key (not a rater) | ~3 days |
| Rater (translator; an AI reviewer from Step 5b) | Unexpected-edit rating, Tier 2 sample, changes reports, summaries | ~2 days |
| Reviewers (optional, 2) | Indicative review-time check | ~½ day each |
| Management | Approve thresholds (Step 1), review results (Step 8) | 2 meetings |

| Week | Activity |
|---|---|
| 1 | Prerequisites, runner script, threshold sign-off; case writing begins |
| 2 | Case writing finishes; prompt adaptation; pilot |
| 2–3 | Tier 1 runs and scoring; pick finalists |
| 3 | Tier 2 runs and review |
| 4 | Analysis and results report |

---

## 13. Risks and Controls

| Risk | Control |
|---|---|
| Cases are easier than real documents (no surrounding context) | Tier 2 confirms finalists on whole documents; real MT error cases mixed into the bank |
| Seeded errors unlike real ones | 20 real Azure Translator error cases; results reported separately for seeded and real |
| Spend exceeds the cap | Pilot measures cost per case first; usage log tracks spend per condition throughout |
| Reasoning tokens exhaust the output cap, truncating responses | Check truncations in the log during Step 3 and the pilot; raise caps for every condition together |
| A malformed response aborts a whole document (prompt-step parse failures are not skipped, unlike lexical-step ones) | Logged as `parse_failure`; the run is redone and the failure counts toward Q8 |
| Prompts suit some models better than others | Equal, time-boxed prompt adaptation on development cases only |
| Rater bias toward a known model | Blind, randomized presentation |
| The AI reviewer is unreliable or shares the tested models' blind spots | Isolated, blind setup; a second pass on 15% of rows to measure agreement; a spot-check by the project lead (Step 5b) |
| Model silently updated mid-test | Version pinning; version logged per call; redo affected runs |
| Run-to-run randomness | Repeat set (Q7); confidence intervals |
| Small differences go undetected | Accepted by design: ties go to the cheaper model (Section 9) |
