# Model Evaluation: Progress Reports

These reports follow the model evaluation for Document Tools, step by step. The evaluation decides which Azure OpenAI model Document Tools should use to proofread translated CSAS documents, based on measured quality and cost rather than vendor claims. The full technical plan is in [`docs/TODO/MODEL_EVALUATION_TEST_PLAN.md`](../TODO/MODEL_EVALUATION_TEST_PLAN.md).

## Where things stand (2026-10-29)

| Step | What it does | Status |
|---|---|---|
| [1. Prerequisites](01_prerequisites.md) | Build the tools to run, log, and cost the test | Done |
| [2. Test materials](02_test_materials.md) | Build 165 short test cases and pick 3 full documents | Done |
| [3. Prompt check](03_prompt_check.md) | Make sure the instructions given to the models are fair to every model | Done, no changes needed |
| [4. Pilot](04_pilot.md) | Small trial run to check reliability and measure real cost | Done |
| 5. Main test | Run all 150 test cases under every model and score them | Next |
| 6. Full documents | Confirm the two best models on whole documents | Not started |
| 7. Review time (optional) | Rough check of reviewer time saved | Not started |
| 8. Report | Final recommendation | Not started |

## Key points so far

- **The test is much cheaper than budgeted.** Measured costs are a third to a half of the estimates. The main test (Step 5) should cost about \$22 at list prices instead of \$65, and the whole evaluation about \$80, against a \$250 cap. The Azure bill confirms the measurements and shows we pay about 23% below list price, so actual spend is lower still: about \$2.10 so far, and about \$17 for the main test.
- **The models are reliable.** Across 322 API calls in Steps 3 and 4, there were no failures, no cut-off responses, and no content-filter blocks.
- **Machine translation needs checking.** Azure Translator made errors that change meaning, such as translating "NL" (Newfoundland and Labrador) as *Pays-Bas* (the Netherlands), and "RV survey" (research vessel) as a survey of recreational vehicles.
- **The models tested mostly agree with each other.** Terra, Sol, and Astra often made the same corrections, word for word. Luna, the cheapest model, made about twice as many unnecessary changes.
- **The trial runs caught problems with the test itself before the main test.** Two scoring rules would have made every model look worse than it is; both were fixed before any scored results were collected.

No model has been ranked yet. The early runs used 10 to 15 cases each, which is enough to check that the test works, but not enough to compare models.
