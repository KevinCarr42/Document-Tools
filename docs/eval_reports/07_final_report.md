# Step 7: Final Report

**Status:** Final (2026-11-05).

## The question

Which Azure OpenAI model should Document Tools use to proofread translated CSAS documents? Five settings of four GPT-6 models were tested on the same material, against a baseline that uses no model. The test measured quality and cost; it did not rely on vendor claims.

| Model | Setting | Price tier |
|---|---|---|
| Luna | low effort | Cheapest |
| Terra | low effort | Low |
| Sol | low effort | Middle |
| Sol | medium effort | Middle |
| Astra | medium effort | Premium |

## Recommendation

**Proofreading: use Terra by default, with Sol (low) as an optional higher-quality setting.** Terra is the model the plan's decision rule picks: the cheapest model that passed every quality limit and was not measurably worse than the best. Sol (low) was ahead on every quality measure, although no single difference was large enough to be statistically certain. It is about 2.5 times the cost and 3 to 4 times slower (about 20 minutes against 5 for a 10,000-word document). Because the two are close, offering Sol (low) as a setting a user can choose for an important document gives most of its benefit without making every document wait. If Sol (low) were used for every document, it would cost about \$35 more a year than Terra.

**Plain-language summaries: use Astra by default, with Sol (low) as an optional lower-cost setting.** Every model wrote faithful summaries. Astra wrote the best ones, at under 20 cents each. Sol (low) tied for second, at 2 to 4 cents each. Both take about 10 seconds per summary, so the option saves cost rather than time.

## Results

### Short test passages (150 cases)

| | Luna | Terra | Sol (low) | Sol (medium) | Astra |
|---|---|---|---|---|---|
| Known errors fixed (of 95) | 96% | 94% | **97%** | 96% | 96% |
| Correct paragraphs with an unwanted change (limit 20%) | 37% ✗ | 20% | 17% | 17% | 13% |
| Serious errors introduced, per 100 cases | 18 | 10 | 4 | 4 | 4 |
| Critical errors (changed meaning; limit 0) | 1 ✗ | 0 | 0 | 0 | 0 |
| Same result when run twice | 96% | 92% | 96% | 92% | 98% |
| Passes all limits | No | Yes | Yes | Yes | Yes |

- **Four of the five models fix errors about equally well.** The differences between them (at most 3 points) are within the margin of error for this many cases.
- **Luna changes too much.** It altered correct text far more often than the others, and made the only critical error: dropping a word reversed the meaning of a sentence.
- **The more expensive settings bought nothing measurable.** Sol (medium) and Astra did no better than Sol (low), at up to 5 times the cost.

### Full documents (the two finalists)

Three complete published reports (about 17,500 words) were translated by Azure Translator and then proofread.

| | Terra | Sol (low) |
|---|---|---|
| Numbers, species names, and citations kept intact | 100% | 100% |
| Glossary terms applied | 98% | 98% |
| Closer to the human translation than raw machine translation | Yes | Yes, by more |
| Errors introduced in the reviewed sample | 0 of its own | 0 |
| Changes report clear enough to accept or reject at a glance | Sometimes | Usually |
| Time per 10,000-word document | about 5 minutes | about 20 minutes |

## Cost

| Per year, at about 100 documents | Terra | Sol (low) |
|---|---|---|
| Proofreading (list price) | about \$34 | about \$80 |
| Proofreading (our discounted price) | about \$26 | about \$61 |
| Plus summaries with Astra (discounted) | about \$10 | about \$10 |
| Or summaries with Sol (low) (discounted) | under \$3 | under \$3 |

All figures are in Canadian dollars. The whole evaluation cost \$31.51 at list prices (about \$24 billed), against a budget of \$250.

## What the test found besides the model choice

- **Machine translation needs checking.** Azure Translator made errors that change meaning, such as translating "NL" (Newfoundland and Labrador) as *Pays-Bas* (the Netherlands). Every model fixed most of these.
- **The tool's glossary rules were fixed during the test.** Some glossary entries were applied where they shouldn't be. Examples: changing *Fishing Area 2* to *Fishery Area 2*, *conservation* to *préservation*, and *adult* to *mature*. These were tool problems, not model problems, and have been corrected. Any new version of the glossary should be checked for the same issue.
- **Some text is never proofread.** The tool skips paragraphs containing special fields or images, and figure captions, and suggests corrections only. Reviewers should check these by hand.
- **No model flags its own uncertain choices.** Changes reports list what changed, but not what a person should double-check. This would be a useful improvement to the tool.

## How confident we can be

- **The quality ratings come from an AI reviewer** acting as a translation expert. The reviewer was blind to which model made each change. A second independent pass agreed closely, and a person checked the 28 most important ratings and agreed with 23. A first round of AI ratings was discarded after it misjudged reworded sentences as deletions, and all of that round's affected ratings were redone.
- **Small differences can't be distinguished.** With about 100 test cases, differences under roughly 10 points can't be told apart from chance. That is why the rule treats close models as tied and picks the cheaper one.
- **Results apply to these model versions.** Each model's version was recorded. A future model update should be re-checked with the same test, which can now be re-run in a few hours for under \$25.

## Before rollout

1. Set Terra as the default proofreading model, with Sol (low) as the optional higher-quality setting.
2. Set Astra as the default summary model, with Sol (low) as the optional lower-cost setting.
3. Use pilot testing with human reviewers to confirm, on real documents, the quality ratings the AI reviewer gave.
4. Ask the translation committee about the narrower rule behind the removed *conservation* glossary entry.
