# Step 5: Main Test

**Status:** Runs done and scored automatically (2026-11-03). Translator review in progress.

## Why this step

This is the main comparison. Every model proofreads the same 150 short test cases, and the results are scored against an answer key. Most cases contain one known error. Some are clean paragraphs, which show whether a model changes text that was already fine. Others are "traps", which contain a term that must not be changed. A translator then rates the changes the answer key cannot judge on its own.

## What was done

All 150 cases were run under every setting, and 49 of them a second time to check consistency: 1,145 runs and 2,601 model calls. The run stopped once, when the workstation ran low on memory, and resumed where it left off with the same locked setup.

**Cost:** \$20.17 at list prices, or about \$15.50 after our Azure discount, close to the \$22 projected from the pilot.

**Reliability: no problems.** Every call succeeded, with no cut-off responses, unreadable output, or content-filter blocks.

## Early results

These figures are automated. The translator's review can still raise fix rates (where a model used a valid wording the answer key didn't list) and will measure how many changes were wrong.

| | Luna | Terra | Sol (low) | Sol (medium) | Astra |
|---|---|---|---|---|---|
| Known errors fixed (95 cases) | 79% | 83% | **87%** | 85% | 86% |
| Clean paragraphs changed (of 30) | 29 | 19 | 20 | 20 | 19 |
| Words changed per 1,000 on clean paragraphs | 175 | 64 | 60 | 69 | 50 |
| Protected terms changed (of 15) | 3 | 3 | 3 | 2 | 2 |
| Same result on second run | 98% | 88% | 96% | 94% | 96% |
| Cost per case (list) | \$0.0012 | \$0.0063 | \$0.0128 | \$0.0141 | \$0.0670 |

- **Terra, Sol, and Astra fix errors equally well.** They are within 4 points of each other, which is within the margin of error for 95 cases. Astra costs 5 to 10 times more than Sol or Terra for no measurable gain.
- **Luna changes far too much.** It edited 29 of 30 clean paragraphs and changed about three times as many words as the others. The translator's ratings will show how many of those changes were wrong, but Luna is unlikely to pass.
- **Most models fixed 80% or more of the errors in every category except false friends** (such as *éventuellement* used to mean "eventually"), where every model fixed only 65% to 76%. Terra is just under the 80% bar for glossary errors (78%), but has two possible fixes still with the translator.

## Three findings that changed how the test is scored

These were found after the results came in, so they are reported as deviations from the plan.

**1. The models were told not to change numbers, and most obeyed.** Ten test cases contained a wrong number. The instructions given to every model say not to change numbers, units, or values. Terra, Sol, and Astra followed that rule and left the wrong numbers alone; Luna fixed 7 of them by ignoring it. This tests obedience rather than proofreading, so these 10 cases are now reported separately. Leaving numbers to a human reviewer is the safer behaviour.

**2. Every model changed protected terms in the same places.** For example, *Fishing Area 2* became *Fishery Area 2*, and an established French term in quotation marks was changed. In each case, the model applied a glossary rule that shouldn't apply there. Because all models fail on the same cases, the problem is in how the glossary rules are presented to the models, not in any one model. It will be fixed in the tool itself and doesn't count against any model.

**3. Models make more side changes than expected.** Besides fixing the known error, models usually changed 3 to 5 other things in the same paragraph. That added up to about 1,600 distinct changes, too many for one translator to rate. The translator rates every change that affects the main results, and a random sample of 20 cases for the rest:

| Review list | Rows |
|---|---|
| Possible fixes in wording the answer key didn't list | 61 |
| Every change to a clean paragraph | 298 |
| Side changes in 20 sampled cases, across all models | 209 |

Identical changes from different models are rated once, and the translator doesn't see which model made a change.

## Next

When the translator's ratings are in, the scores are updated and the decision rule picks two finalists. Sol (low) leads on fixes, and Terra is the cheapest model close behind, so they are the likely pair. The finalists then proofread three full documents (Step 6).
