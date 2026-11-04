# Step 5: Main Test

**Status:** Runs done and scored automatically (2026-11-03). Glossary fix checked with a partial re-run (2026-11-04). AI review and spot-check done; finalists picked.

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

**2. Every model changed protected terms in the same places.** For example, *Fishing Area 2* became *Fishery Area 2*, and an established French term in quotation marks was changed. In each case, the model applied a glossary rule that shouldn't apply there. Because all models fail on the same cases, the problem is in how the glossary rules are presented to the models, not in any one model. It will be fixed in the tool itself and doesn't count against any model. (It has since been fixed; see below.)

**3. Models make more side changes than expected.** Besides fixing the known error, models usually changed 3 to 5 other things in the same paragraph. That added up to about 1,600 distinct changes, too many for one translator to rate. The translator rates every change that affects the main results, and a random sample of 20 cases for the rest:

| Review list | Rows |
|---|---|
| Possible fixes in wording the answer key didn't list | 61 |
| Every change to a clean paragraph | 298 |
| Side changes in 20 sampled cases, across all models | 209 |

Identical changes from different models are rated once, and the reviewer doesn't see which model made a change.

## Fixing the glossary step (2026-11-04)

The glossary step had three problems:

- The instructions didn't make clear that names and established terms (*Lobster Fishing Area 33*, a term in quotation marks) must be left alone.
- One glossary entry told the tool to replace *conservation* with *préservation* in every case. It was meant for a narrower use, so it was removed, and the translation committee has been asked about it.
- The entry *fishery* → *pêche* was also applied in reverse. That turned *pêche* (which usually means "fishing") into *fishery*.

All three were fixed in the tool. To check the fix without repeating the whole test, the 90 cases the glossary step touches were re-run under every model except Astra, left out on cost. This cost \$3.44 at list prices.

| Affected cases, before → after | Luna | Terra | Sol (low) | Sol (medium) |
|---|---|---|---|---|
| Known errors fixed (of 54) | 43 → 42 | 46 → 46 | 48 → 47 | 47 → 49 |
| Protected terms changed (of 15) | 3 → 2 | 3 → 0 | 3 → 0 | 2 → 0 |
| Clean paragraphs changed (of 17) | 17 → 16 | 12 → 11 | 13 → 11 | 13 → 12 |

- **The fix worked.** Terra and Sol no longer change any protected term. Luna's two remaining changes come from its own rewriting, not the glossary.
- **Fix rates didn't move beyond normal variation.** Running the same model twice changes the result on a few cases anyway. None of the few cases that changed was caused by the glossary step.
- **The main test results stand.** The ranking is unchanged, so the main test was not repeated. The full-document test (Step 6) uses the fixed tool.

## Review by an AI translation expert

No translator is available on a usable timeline. The changes listed above are therefore rated by a separate AI reviewer acting as a translation expert. To keep the review fair:

- It sees only the changes and the rating scale, never which model made them.
- It explains each rating in one line.
- A second independent pass re-rates a random 15% of the changes, which shows how consistent the ratings are.
- A person spot-checks the most serious ratings.

The results will be marked as AI-rated.

The first round of ratings was discarded. The review sheets showed each change as a small piece, without the finished paragraph. A sentence the model had reworded or reordered then looked like a deletion, so the reviewer rated many good edits as serious errors. Every affected change was rated again with the finished paragraph shown. Checks against the actual outputs confirmed the second round.

## Results after the AI review

A person checked the 28 ratings that matter most: every serious error, every rejected fix, and every rating that decides whether a model passes the limit on unnecessary changes. They agreed with the AI reviewer on 23 and adjusted 5. Only one adjustment changed a result: one Sol (low) edit was judged neutral, not unnecessary.

| | Luna | Terra | Sol (low) | Sol (medium) | Astra |
|---|---|---|---|---|---|
| Known errors fixed (95 cases) | 96% | 94% | **97%** | 96% | 96% |
| Clean paragraphs with a change the reviewer would undo (of 30; limit 20%) | 37% | 20% | 17% | 17% | 13% |
| Serious errors introduced, per 100 cases | 18 | 10 | 4 | 4 | 4 |
| Same, without the glossary entry since removed | 14 | 6 | 0 | 0 | 0 |
| Critical errors (changed meaning) | 1 | 0 | 0 | 0 | 0 |

The only serious errors Sol and Astra made in the sampled cases came from the glossary entry that turned *conservation* into *préservation*. That entry has since been removed.

- **Most "missed" fixes were real fixes in other words.** The reviewer accepted 55 of the 61 corrections the answer key didn't list. With those counted, every model fixes 94% to 97% of known errors.
- **Luna is out.** It fails the limit on unnecessary changes to clean paragraphs, and it made the only critical error: it dropped the word "decreasing", reversing the meaning of a sentence.
- **The finalists are Sol (low) and Terra.** Sol (low) fixes the most errors. Terra costs half as much and is only 3 points behind, which counts as a tie under the plan's rules. Terra sits exactly on the 20% limit for unnecessary changes; every rating that puts it there was confirmed by the person's check.
- **Sol (medium) and Astra are no better than Sol (low).** They cost more for the same results.

## Next

The finalists proofread three full documents (Step 6).
