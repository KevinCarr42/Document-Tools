# Step 1: Prerequisites

**Status:** Done (2026-10-28)

## Why this step

The evaluation compares five model settings on the same material:

| ID | Model | Tier |
|---|---|---|
| M1 | GPT-6 Luna | Low-cost |
| M2 | GPT-6.1 Terra | Mid |
| M3 | GPT-6.1 Sol, low effort | Recommended, cheap setting |
| M4 | GPT-6.1 Sol, medium effort | Recommended, default setting |
| M5 | GPT-6 Astra | Premium |

A sixth setting, **M0**, uses no AI at all. It shows what Document Tools' built-in rules (acronyms, number formats, and citations) already fix, so that every model is judged only on what it adds.

Before any testing, the tool needed a way to run the same material under each setting, record what each run cost, and make sure nothing changed partway through.

## What was built

- **Cost tracking.** Every call to a model is logged with its token counts, time taken, and outcome. No document text is logged. This gives an exact cost per test case and per model.
- **A model switch.** Each run can be pointed at any of the six settings, including the no-AI baseline.
- **A test runner.** A script runs the test cases under each setting in random order, scores each result automatically, and can resume if interrupted.
- **A freeze.** Before scored runs, the exact code version, glossary database, and instructions given to the models are recorded and locked. The runner refuses to start if anything has changed since, so every model is tested under identical conditions.

## Decisions made

- **Pass thresholds were set before any results were seen.** A model must, for example, introduce no critical errors, fix at least 70% of known errors, and change at most 1 of the 15 protected terms. These were adopted as proposed on 2026-10-28.
- **The test budget is capped at \$250.** At about 100 documents a year, the yearly cost difference between the cheapest and most expensive models is roughly \$600, so the test must cost well under that.
