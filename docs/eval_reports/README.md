# Model Evaluation: Reports

These reports follow the model evaluation for Document Tools, step by step. The evaluation decides which Azure OpenAI model Document Tools should use to proofread translated CSAS documents, based on measured quality and cost rather than vendor claims. The full technical plan is in [`docs/TODO/MODEL_EVALUATION_TEST_PLAN.md`](../TODO/MODEL_EVALUATION_TEST_PLAN.md).

## Status: complete (2026-11-05)

| Step | What it does | Status |
|---|---|---|
| [1. Prerequisites](01_prerequisites.md) | Build the tools to run, log, and cost the test | Done |
| [2. Test materials](02_test_materials.md) | Build 165 short test cases and pick 3 full documents | Done |
| [3. Prompt check](03_prompt_check.md) | Make sure the instructions given to the models are fair to every model | Done, no changes needed |
| [4. Pilot](04_pilot.md) | Small trial run to check reliability and measure real cost | Done |
| [5. Main test](05_main_test.md) | Run all 150 test cases under every model and score them | Done: finalists are Sol (low) and Terra |
| [6. Full documents](06_full_documents.md) | Confirm the two best models on whole documents | Done: both pass; the rule picks Terra, and Sol (low) is the quality option |
| [7. Final report](07_final_report.md) | Final recommendation | Done: Terra by default for proofreading, with Sol (low) as an option |

## Key findings

- **Terra, Sol, and Astra fix errors equally well.** In the main test they fixed 94% to 97% of known errors, counting fixes worded differently from the answer key, within the margin of error of each other. Astra costs 5 to 10 times more for no measurable gain. Luna changes about three times as much correct text as the others.
- **The test is much cheaper than budgeted.** The main test cost \$20.17 at list prices, against an original estimate of \$65, and the whole evaluation cost \$31.51, against a \$250 cap. The Azure bill shows we pay about 23% below list price, so actual spend is about \$24.
- **The models are reliable.** Across about 2,900 API calls in Steps 3 to 5, there were no failures, no cut-off responses, and no content-filter blocks.
- **The tool's glossary rules have been fixed.** Every model changed protected terms, such as *Fishing Area 2*, by applying a glossary rule where it shouldn't apply. The cause was in the tool. After the fix, Terra and Sol changed no protected terms, and the main test's results still stand.
- **Machine translation needs checking.** Azure Translator made errors that change meaning, such as translating "NL" (Newfoundland and Labrador) as *Pays-Bas* (the Netherlands), and "RV survey" (research vessel) as a survey of recreational vehicles.
- **The models tested mostly agree with each other.** Terra, Sol, and Astra often made the same corrections, word for word. Luna, the cheapest model, made about twice as many unnecessary changes.
- **The trial runs caught problems with the test itself before the main test.** Two scoring rules would have made every model look worse than it is; both were fixed before any scored results were collected.
- **Two finalists: Sol (low) and Terra.** After an AI translation reviewer rated the changes, every model except Luna met the quality limits. Sol (low) fixed the most errors, and Terra is close behind at half the price. Luna made too many unnecessary changes and one critical error.
- **Both finalists passed on full documents.** Neither changed a number, species name, or citation in three complete reports. Sol (low) edits better and writes clearer change reports. Terra costs about 40% as much (about \$0.60 against \$1.50 per long document) and runs about four times faster.
- **Astra writes the best plain-language summaries.** All five models wrote faithful summaries.

## Recommendation

- **Proofreading:** Terra by default, as the plan's decision rule picks, with Sol (low) as an optional higher-quality setting for documents that warrant the extra time and cost.
- **Summaries:** Astra by default, with Sol (low) as an optional lower-cost setting.

See the [final report](07_final_report.md).
