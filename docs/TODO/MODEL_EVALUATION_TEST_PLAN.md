# Document Tools: Model Evaluation Test Plan

*Companion to `MODEL_SELECTION_OPTIONS.md` · October 27, 2026 · Kevin Carr*

## 1. Purpose

This plan tests candidate Azure OpenAI models on Document Tools' real workload, so that the model decision rests on measured evidence rather than vendor claims. It answers three questions:

1. **Time:** How much reviewer time does each model save compared with reviewing raw machine translation without the tool?
2. **Money:** What does each model actually cost per document, and what is the net value once staff time is counted?
3. **Quality:** How well does each model find and fix real problems without introducing new ones? This is judged on objective, pre-agreed criteria.

**Guiding principle:** a model passes only if it saves time **without lowering final quality**. Faster review of a worse document is a failure.

---

## 2. Models Under Test

Conditions are ordered from lowest to highest capability and cost.

| ID | Model | Reasoning effort | `MODELS` key (`src/helpers.py`) | Role in test |
|---|---|---|---|---|
| **M0** | *No LLM* (raw Azure Translator output) | n/a | n/a | Control for the time study |
| **M1** | GPT-6 Luna | `low` | `gpt-6-luna-low` | Low-cost tier |
| **M2** | GPT-6.1 Terra | `low` | `gpt-6.1-terra-low` | Mid tier (candidate for lexical, proofreading, and summary steps; budget single-model option) |
| **M3** | GPT-6.1 Sol | `low` | `gpt-6.1-sol-low` | Recommended tier, cheap setting |
| **M4** | GPT-6.1 Sol | `medium` | `gpt-6.1-sol-medium` | Recommended tier, default setting |
| **M5** | GPT-6 Astra | `medium` | `gpt-6-astra-medium` | Premium tier |

GPT-4.1, the current production model, is not tested. The prompts were tuned on it, but it is not a candidate going forward, and M0 (no LLM) is the control that matters for the time and quality questions.

GPT-6.1 Terra's Canada East price is not yet published. Cost results (Q14) for M2 use the estimate in `prices.js` until Microsoft publishes, then get recomputed from the logged token counts.

### 2.1 Deployments and reasoning effort

- **Four Azure deployments, five conditions.** Each model (Luna, Terra, Sol, and Astra) has one Global Standard deployment in the Canada East resource. Deployment names are set in `.env` (`AZURE_OPENAI_DEPLOYMENT_GPT6_LUNA`, `..._GPT61_TERRA`, `..._GPT61_SOL`, and `..._GPT6_ASTRA`).
- **Reasoning effort is a request parameter, not a deployment setting.** It is sent with each API call (`reasoning={"effort": ...}` on the Responses API). M3 and M4 therefore use the **same Sol deployment** and differ only in the parameter. Each condition is a separate entry in the `MODELS` registry, so selecting a condition selects both the deployment and the effort level.
- **All GPT-6 conditions use the Responses API**, the same path GPT-4.1 uses today.
- **Version pinning.** Each logged call records the model version string Azure returns (`response_model`). Deployment names and version strings are checked at the start of testing and **pinned for the whole test**. If Microsoft updates a model mid-test, the log shows exactly which runs are affected, and those runs are redone.

---

## 3. Test Materials

### 3.1 Corpus: 24 published CSAS documents

| Stratum | Count | Notes |
|---|---|---|
| Direction EN→FR | 16 | Matches real volume (most originals are English) |
| Direction FR→EN | 8 | |
| Document types | mixed | Research Documents, Science Advisory Reports, and Proceedings |
| Length | mixed | ~1/3 short (<20 pp.), ~1/3 medium (20–60 pp.), ~1/3 long (>60 pp.) |

Each document must have a **published Translation Bureau translation**, which serves as the human reference. Because these documents are already public, testing does not raise data-residency concerns.

**Split:**
- **4 documents** form the *development set*. They are used only for prompt adjustments (Step 3).
- **20 documents** form the *test set*. Nobody looks at these while prompts are being tuned.

### 3.2 Three versions of each test document

| Version | How it's made | What it measures |
|---|---|---|
| **A. Raw MT** | Source run through Azure Translator (the pipeline's real input) | Real-world performance, time study |
| **B. Seeded** | Translation Bureau reference with **~30 known errors injected** per document (Section 3.3) | Recall and precision against a known answer key |
| **C. Clean reference** | Translation Bureau text, untouched | Over-editing: every change a model makes here is unnecessary |

### 3.3 Seeded error mix (per document, ~30 errors)

| Category | # | Examples |
|---|---|---|
| Mistranslation (meaning change) | 5 | "increase" rendered as *diminution*; "may" rendered as *doit* |
| Omission / addition | 3 | A clause or qualifier dropped, or an unsupported phrase added |
| Glossary violation | 6 | Non-preferred term for an acronym, species, place name, or technical term |
| French agreement / grammar | 5 | Gender or number agreement, verb tense, *accord du participe passé* |
| False friends / register | 3 | *éventuellement* used to mean "eventually"; anglicisms such as *adresser un problème* |
| Locale conventions | 4 | `1,234.5` in French text, missing espace insécable before `:` or `%`, wrong quotation marks |
| Numbers / units / scientific names | 2 | Altered value, wrong unit, translated Latin binomial |
| **Traps (should NOT be changed)** | 2+ | Glossary term inside a direct quotation or a multi-word proper noun (e.g., *Lobster Cove*) |

Errors are injected by a translator who does not take part in rating. Each one is logged in an **answer key** with its location, category, severity, and correct form.

### 3.4 Experimental setup

**Design.** The test is fully paired. Every condition (M1–M5) processes the same documents, in the same three versions, through the same pipeline. The unit of analysis is the document, and every comparison is a difference between conditions on the same document. This removes document difficulty as a source of noise, which matters with only 20 test documents.

**What varies:** only the condition, meaning the model and its reasoning effort. Prompts may also differ, but only through the time-boxed adaptation in Step 3.

**What is held constant** (written to a run manifest before the first run):

| Item | Value |
|---|---|
| Code | One git commit for every run |
| Workflow | `translation`: the translation-critique prompt step, then the lexical checklist step |
| Glossary | A frozen copy of `data/document_tools.db` |
| Prompts | Each model's final Step 3 version, recorded by prompt version ID |
| Chunking | `CHUNK_CHAR_BUDGET` 4,000 characters; `SOURCE_CHAR_BUDGET` 60,000 characters |
| Iterations | `max_iterations` 3 per chunk |
| Output cap | `MAX_OUTPUT_TOKENS` 16,000 (proofread) and 4,000 (summary) |
| Deterministic passes | Citation repair, acronym enforcement, localization, and finalization run identically for every condition |
| Azure | Same resource, region (Canada East), deployment type (Global Standard), and API version |
| Input | Version A is produced **once** per document by Azure Translator. All conditions receive the identical file. |

For the GPT-6 models, the output cap covers **reasoning and visible output together**. During Step 3, check the log for `max_output_tokens` truncations, especially on summaries at `medium` effort. If a cap has to rise, raise it for every condition.

**What a run is.** One run is one document × one version × one condition × one repeat. Each run goes through the proofread CLI (`src/proofread_cli.py`), with `--model` set to the condition's `MODELS` key and `LLM_LOG_RUN` set to a label in the form `{condition}_{version}_{document}_r{repeat}`, for example `M4_B_doc07_r1`:

```
LLM_LOG_RUN=M4_B_doc07_r1 python -m src.proofread_cli doc07_B.docx --source doc07_source.docx \
    --workflow-slug translation --model gpt-6.1-sol-medium \
    --docx-out out/M4_B_doc07_r1.docx --changes-out out/M4_B_doc07_r1.txt
```

The no-LLM baseline uses `--model none`. Summary runs use `src/summary_cli.py` with the same `--model` option. Each run produces a corrected `.docx`, a changes report, and its lines in the usage log. The full test is 5 conditions × (60 + 10 repeat) = **350 proofread runs**, plus **50 summary runs**.

**Run order.** Shuffle runs across conditions rather than running all of M1, then all of M2, and so on. Azure load and any mid-test model update then fall evenly on every condition. Keep the number of runs in parallel fixed for the whole test, because concurrency affects latency (Q13).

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

No document text is logged. Content-filter blocks also save the full response to `logs/content_filter_*.json`, as they do today. The `run` label and `document` fingerprint join the log to the scoring results.

**Effect of the deterministic passes on scoring.** The pipeline fixes some errors without any LLM: unambiguous acronyms (DFO → MPO), French and English punctuation and number spacing, and citation punctuation. Three consequences follow:

- Seeded **locale-convention** errors, and most **acronym** glossary errors, will be fixed the same way under every condition. Report Q1–Q3 both for all categories and for **LLM-dependent categories only**. Model ranking (Section 7) uses the LLM-dependent figures.
- **Over-editing (Q5) and precision (Q2)** must count LLM edits only. Score each output against a **no-LLM baseline** of the same input (the deterministic passes alone), not against the raw input.
- **Locale conventions (Q10)** will be nearly identical across conditions because localization runs last. Treat Q10 as a pipeline check, not a way to tell models apart.

**Paragraph alignment (Versions B and C).** The lexical checklist matches source paragraph N to target paragraph N. If the paragraph counts differ, it sends every glossary item to manual review instead of to the LLM. Azure Translator keeps the source's paragraph structure (Version A), but Translation Bureau translations often split or merge paragraphs. If B and C are not aligned, glossary recall on B measures only the prompt step. Step 2 checks for this.

---

## 4. Step-by-Step Procedure

### Step 1: Prerequisites and instrumentation (week 1)
1. ~~Add per-call usage logging to `src/helpers.py`.~~ **Done.** Logging and the GPT-6 registry entries are in place (Sections 2.1 and 3.4). Set `LLM_USAGE_LOG` in `.env` to turn logging on.
2. ~~Add a run-level model setting.~~ **Done.** The proofread and summary CLIs take `--model <MODELS key>`. The default is still `gpt-4.1`, so the app is unchanged. In this test, every step in a run uses the same condition, and per-step results come from the `step` field in the log and the step labels in the changes report. A per-step model column on `workflow_steps` is needed only later, for tiered routing (Section 7, item 4).
3. ~~Add a no-LLM baseline mode.~~ **Done.** `--model none` skips every LLM step and keeps the deterministic passes, for scoring Q2 and Q5 (Section 3.4).
4. Freeze and record versions of the prompts, glossary tables, and code commit in the run manifest.
5. Confirm reviewer availability, and agree on the **pass thresholds** in Section 6 with management *before* any results are seen.

### Step 2: Build the test materials (week 1–2)
1. Select 24 documents per Section 3.1 and assign them to the dev and test sets.
2. Produce Version A once for each document with Azure Translator only (the Translate step, without the proofread pass).
3. Produce Versions B and C, and the answer key.
4. **Check paragraph alignment.** Compare the paragraph counts of each source and its Translation Bureau reference. Prefer documents where they match. Otherwise, split or merge the reference's paragraphs to match the source when building B and C, without changing any wording.
5. Build a **numerics and entities inventory** for each document: all numbers, units, Latin names, citations, and hyperlinks. These are used for the integrity checks.

### Step 3: Prompt adaptation (week 2)
The current prompts were tuned on GPT-4.1, so they could favour that model. Give each model **at most half a day** of prompt adjustment on the **dev set only**. M3 and M4 share one Sol prompt, so the reasoning-effort comparison is not confounded by prompt differences. Record each final prompt version. No changes are allowed after this step.

### Step 4: Automated runs (week 2–3)
1. Run every condition (M1–M5) on Versions A, B, and C of all 20 test documents with the `translation` workflow (translation critique, then the lexical checklist).
2. **Repeatability:** run 5 Version-A documents ×3 per condition to measure run-to-run variation.
3. Run the Summarize step on 10 Version-A documents per condition.
4. Run the no-LLM baseline once on every input file.
5. Collect corrected documents, changes reports, and the usage log. Check the log daily for truncations, parse failures, and unexpected `response_model` values.

*Expected spend: roughly \$3,500–4,500 CAD. At the per-document estimates in `MODEL_SELECTION_OPTIONS.md`, 70 proofread runs per condition cost about \$2,450 for Astra, \$900 for Sol (both settings), \$250 for Terra, and \$25 for Luna. Prompt adaptation and summaries add the rest. Astra is about two-thirds of the total, so dropping its Version C and repeat runs is the main saving if the budget is tight. The usage log gives actual spend as the runs progress.*

### Step 5: Automated scoring (week 3)
Compute the objective metrics in Section 5.1 with scripts. Every metric in that section is automated.

### Step 6: Blind human rating (week 3–4)
1. **Calibration session (2 hours):** raters score the same 2 dev-set documents, discuss disagreements, and align on the rubric.
2. Using the blind-evaluation survey app (Phase 4 `TranslationQualitySurveyApp`, adapted as needed), raters score:
   - **Change-level:** a random sample of **≥ 60 edits per condition** from Version A runs, scored with the Section 5.2 rubric.
   - **Document-level:** final output quality on **≥ 3,000 words per condition**, scored with the MQM rubric in Section 5.3.
   - **Changes-report usefulness:** Section 5.4.
3. Model identity is hidden and presentation order is randomized.
4. **Two raters per item**, at least one of them a qualified translator. Report inter-rater agreement (Krippendorff's α). If α < 0.67, run a re-calibration and re-rate the disputed items.

### Step 7: Time study (week 4–5)
The time study only includes **M0 and the top 1–2 conditions** from Steps 5–6, to limit reviewer burden.

1. **Participants:** 4–6 reviewers (translators or editors who review CSAS translations today).
2. **Task:** bring a Version-A document to publishable quality. Each reviewer works under one of these conditions:
   - **M0:** raw MT only, the current manual process.
   - **Mx:** raw MT plus the selected condition's corrected document and changes report.
3. **Design:** a Latin square. Each reviewer sees each document **once** and works under every condition across different, length-matched documents. This removes "I've already read this" bias.
4. **Measure:**
   - **Active review time,** using start/stop logging with breaks excluded, normalized per 1,000 words.
   - **Post-edit effort (HTER):** the share of words the reviewer changed after the tool. Lower means the tool did more of the work.
   - **Reverts:** tool edits the reviewer undid. This is a direct measure of over-editing cost.
   - **Final quality:** the reviewer's finished document is MQM-scored by an independent rater (Section 5.3).
   - **Perceived workload:** a short post-task questionnaire (Section 5.5).
5. Use at least **10,000 words per condition** in total, spread across reviewers.

### Step 8: Analysis and report (week 5–6)
1. Compute every metric with **95% confidence intervals** (bootstrap over documents). Model comparisons are paired, because every model sees the same documents.
2. Apply the decision rule in Section 7.
3. Deliver a results report with the scorecard (Section 8), cost model (Section 9), and recommendation.

---

## 5. Evaluation Criteria and Rubrics

### 5.1 Objective, automated metrics

| # | Metric | Data | How it's computed | Better |
|---|---|---|---|---|
| Q1 | **Error recall** (overall and by category) | B | Seeded errors correctly fixed ÷ seeded errors | ↑ |
| Q2 | **Error precision** | B | Edits that fix a seeded error ÷ all LLM edits (output compared with the no-LLM baseline) | ↑ |
| Q3 | **F1** | B | Harmonic mean of Q1 and Q2 | ↑ |
| Q4 | **Trap violations** | B | Glossary terms wrongly changed inside quotes or proper nouns | ↓ (target 0) |
| Q5 | **Over-edit rate** | C | Words changed per 1,000 words on clean reference text, compared with the no-LLM baseline | ↓ |
| Q6 | **Glossary compliance** | A | Re-run the existing glossary scanner on the output: residual violations ÷ applicable occurrences | ↑ |
| Q7 | **Integrity: numerics and entities** | A | Share of inventoried numbers, units, Latin names, and citations preserved exactly | = 100% |
| Q8 | **Integrity: structure** | A | Paragraph count preserved, `[[C#]]` citation islands restored, no truncated chunks | = 100% |
| Q9 | **Closeness to human reference** | A | COMET and chrF between output and the Translation Bureau text, reported as **change from raw MT** | ↑ |
| Q10 | **Locale conventions** | A | Regex checks: FR number format, espaces insécables, guillemets « », EN/FR decimal separators (pipeline check; see Section 3.4) | ↑ |
| Q11 | **Repeatability** | A (×3) | Agreement of edits across the 3 repeat runs | ↑ |
| Q12 | **Reliability** | logs | Content-filter hits, parse failures, truncations, and API errors per 100 calls (`status` field) | ↓ |
| Q13 | **Turnaround** | logs | Wall-clock minutes per 10,000 words | ↓ |
| Q14 | **Cost** | logs | CAD per document and per 1,000 words, from actual token counts | ↓ |

### 5.2 Change-level rubric (each edit the model made)

| Score | Label | Definition |
|---|---|---|
| **+2** | Necessary fix | Corrected a genuine error: meaning, grammar, terminology, or convention |
| **+1** | Valid improvement | Not an error before, but clearly better (clarity, idiom, consistency) |
| **0** | Neutral | Preference only; neither better nor worse |
| **−1** | Unnecessary | Change the reviewer would revert; costs review time |
| **−5** | Introduced major error | New grammatical, terminology, or fluency error, or a distorted nuance |
| **−25** | Introduced critical error | Changed a scientific finding, number, unit, species, legal or advisory meaning, or deleted content |

**Reported:**
- the average score per edit,
- the share of edits in each band,
- the **critical errors introduced per 10,000 words**, which is the single most important safety measure.

### 5.3 Final output quality rubric (MQM-based)

Raters mark every error in the output, using the categories and severities below.

| Category | Covers |
|---|---|
| Accuracy | Mistranslation, omission, addition, untranslated text |
| Terminology | Glossary violations, inconsistent terms across the document |
| Linguistic correctness | Grammar, agreement, spelling, punctuation |
| Style and register | Canadian French or English norms, anglicisms or gallicisms, plain-language suitability, government style |
| Locale conventions | Numbers, dates, units, typography (espaces insécables, guillemets) |
| Integrity | Altered numbers, scientific names, citations, or structure |

| Severity | Penalty | Definition |
|---|---|---|
| Minor | 1 | Noticeable but meaning intact; a reader wouldn't be misled |
| Major | 5 | Meaning unclear or awkward; would embarrass the publication |
| Critical | 25 | Meaning wrong or misleading; unpublishable as is |

**Quality score** = 100 − (total penalty points ÷ word count × 1,000)

The score is calculated per 1,000 words. A score of **≥ 95** is roughly "publishable after a light review"; **< 85** means "needs substantial revision". Calibrate these bands in the Step 6 session.

### 5.4 Changes-report usefulness (1–5 per document)

| Criterion | 1 | 3 | 5 |
|---|---|---|---|
| **Accuracy** of explanations | Often wrong or mismatched to edits | Mostly right | Always matches the actual edit |
| **Actionability** | Can't tell what changed or why | Usable with effort | Reviewer can accept or reject at a glance |
| **Flagging uncertainty** | Never flags, or flags everything | Some useful flags | Flags exactly the passages that need a human decision |

### 5.5 Reviewer questionnaire (post-task, 1–7 scale)

- Mental effort required
- Confidence in the final document
- Trust in the tool's edits
- "I would use this on my next document"
- Free-text: the most useful and most harmful things the tool did

### 5.6 Summarization track (secondary)

| Metric | How |
|---|---|
| **Faithfulness** | Count claims not supported by the source (rater checks each sentence). Target: 0 |
| **Key-finding coverage** | Share of a pre-listed set of 5 key findings per document that the summary includes |
| **Readability** | Flesch-Kincaid grade (EN) or Kandel-Moles index (FR) against the plain-language target |
| **Length compliance** | Within the prompt's specified length range |
| **Rater preference** | Blind pairwise ranking of summaries |

---

## 6. Pass Thresholds (to be agreed before testing)

A model must meet **every must-pass criterion** to be eligible. These values are proposals for management to confirm or adjust in Step 1.

| Criterion | Proposed threshold |
|---|---|
| Critical errors introduced (5.2) | **≤ 0.5 per 10,000 words** |
| Numerics and entities integrity (Q7) | **100%** |
| Structural integrity (Q8) | **100%** |
| Trap violations (Q4) | **≤ 1 across the test set** |
| Seeded error recall (Q1) | **≥ 70%** overall; **≥ 85%** on mistranslation and glossary categories |
| Precision (Q2) | **≥ 75%** |
| Over-edit rate (Q5) | **≤ 15 words changed per 1,000** on clean text |
| Glossary compliance (Q6) | **≥ 98%** |
| Final quality, tool-assisted (5.3) | **Not lower** than the M0 manual condition (95% CI) |
| Time saved (Step 7) | **≥ 20%** less active review time than M0 |

---

## 7. Decision Rule

1. Drop every model that fails a must-pass criterion.
2. Rank the remaining models by **weighted quality score**:

   | Component | Weight |
   |---|---|
   | Final output quality (5.3) | 30% |
   | Change-level rubric average (5.2) | 20% |
   | F1 on seeded errors (Q3) | 20% |
   | Time saved (Step 7) | 20% |
   | Changes-report usefulness (5.4) | 5% |
   | Reliability and repeatability (Q11, Q12) | 5% |

3. **Choose the cheapest model whose score is within 3 points of the best.** If no cheap model qualifies but the top model does, check whether the tiered setup works: Luna, Terra, or Sol for most chunks, with escalation to Astra.
4. **Score each step separately as well.** A model can fail as an all-purpose choice but still pass for one step. For example, Terra may fall short on translation critique but pass on lexical constraints or summaries. Use the per-step results to set the routing for the tiered option.

---

## 8. Results Scorecard (template)

| Metric | M0 | M1 Luna | M2 Terra | M3 Sol-low | M4 Sol-med | M5 Astra |
|---|---|---|---|---|---|---|
| Recall (Q1) | n/a | | | | | |
| Precision (Q2) | n/a | | | | | |
| Trap violations (Q4) | n/a | | | | | |
| Over-edit /1k words (Q5) | n/a | | | | | |
| Glossary compliance (Q6) | | | | | | |
| Integrity (Q7, Q8) | n/a | | | | | |
| COMET Δ vs raw MT (Q9) | 0 | | | | | |
| Critical errors introduced /10k (5.2) | n/a | | | | | |
| Avg change score (5.2) | n/a | | | | | |
| Final MQM quality (5.3) | | | | | | |
| Review min / 1k words (Step 7) | | | | | | |
| Time saved vs M0 | 0% | | | | | |
| CAD per document (Q14) | \$0 | | | | | |
| Net annual value (Section 9) | \$0 | | | | | |
| **Passes all must-pass?** | n/a | | | | | |

---

## 9. Cost and Value Model

All inputs are measured in the test except staff rates and annual volume.

```
LLM cost per document   = Σ over calls ((input − cached) × in_price + cached × cached_price
                                         + output × out_price) ÷ 1,000,000
                          (cached is a subset of input; output already includes reasoning)
Minutes saved per 1k wd = M0 review time − tool review time          (Step 7, per 1k words)
Annual hours saved      = minutes saved per 1k wd × annual words ÷ 1,000 ÷ 60
Annual staff value      = annual hours saved × loaded hourly rate
Net annual value        = annual staff value − annual LLM cost − annual hosting/support cost
```

**Inputs to supply:**
- annual document and word volume (CSAS records),
- the loaded hourly rate for reviewers (Finance or HR standard rate),
- hosting and support cost.

Report the results as **net annual value**, **cost per hour saved**, and **payback period**. Also run a sensitivity check at ±50% volume and with the lower and upper bounds of the time-saved confidence interval.

---

## 10. Roles and Timeline

| Role | Responsibility | Effort |
|---|---|---|
| Project lead (developer) | Instrumentation, runs, automated scoring, analysis, report | ~15 days |
| Error-seeding translator | Build Versions B and C and answer keys (not a rater) | ~4 days |
| Raters (2–3, ≥1 translator) | Calibration, change-level and MQM rating | ~3 days each |
| Time-study reviewers (4–6) | Review assigned documents, complete questionnaire | ~2 days each |
| Management | Approve thresholds (Step 1), review results (Step 8) | 2 meetings |

| Week | Activity |
|---|---|
| 1 | Prerequisites, instrumentation, threshold sign-off |
| 1–2 | Build test materials |
| 2 | Prompt adaptation (dev set) |
| 2–3 | Automated runs and scoring |
| 3–4 | Blind human rating |
| 4–5 | Time study |
| 5–6 | Analysis and results report |

---

## 11. Risks and Controls

| Risk | Control |
|---|---|
| Prompts favour GPT-4.1, the model they were tuned on | Equal, time-boxed prompt adaptation on the dev set only |
| Reasoning tokens exhaust the output cap, truncating responses | Check truncations in the log during Step 3; raise caps for every condition together |
| A malformed response aborts a whole document (prompt-step parse failures are not skipped, unlike lexical-step ones) | Logged as `parse_failure`; the run is redone and the failure counts toward Q12 |
| Glossary step silently skipped on misaligned B/C documents | Paragraph-alignment check in Step 2 |
| Rater bias toward a known model | Blind, randomized presentation; two raters per item; agreement reported |
| Reviewers remember documents | Latin-square design; no reviewer sees the same document twice |
| Model silently updated mid-test | Version pinning; version logged per call; redo affected runs |
| Run-to-run randomness | Repeat runs (Q11); confidence intervals |
| Seeded errors unlike real ones | Seeded set (B) is paired with real MT output (A) and real-world human rating |
| Reviewer fatigue skews time data | Cap sessions at 2 hours; randomize condition order |
| Small sample | Paired design; bootstrap CIs; report uncertainty explicitly rather than single numbers |
