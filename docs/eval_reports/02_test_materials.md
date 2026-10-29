# Step 2: Test Materials

**Status:** Done (2026-10-29)

## Why this step

Running whole documents through every model is slow, costly, and hard to score, because most paragraphs contain nothing to fix. Instead, most of the test uses **short test cases**: one to three paragraphs each, with a known answer. Whole documents are used later, only to confirm the two best models.

All material comes from published CSAS documents with Translation Bureau translations, so it is public and raises no data-residency concerns.

## The test cases

There are 150 test cases, plus 15 development cases used only to check the setup.

| Type | Count | What it is | What it measures |
|---|---|---|---|
| Seeded error | 85 | A Translation Bureau paragraph with one error added on purpose | How often a model fixes each kind of error |
| Real machine-translation error | 20 | Azure Translator output with a real error | How models handle errors that actually occur |
| Clean | 30 | A Translation Bureau paragraph, untouched | Whether a model changes text that is already fine |
| Trap | 15 | A term that must not be changed, such as a place name or a quotation | Whether a model makes changes it must not make |

About two-thirds of the cases are English to French and one-third French to English, matching real volume. Every case was checked under the no-AI setting: none is fixed by the built-in rules alone, so every case tests the model.

## What Azure Translator gets wrong

To find the real machine-translation errors, 73 paragraphs were run through Azure Translator and compared with the Translation Bureau translations. Most were good, but some errors would change the meaning of a scientific advisory document:

| Source text | Azure Translator | What it should be |
|---|---|---|
| ocean climate in the **NL** bioregion | *biorégion des **Pays-Bas*** (the Netherlands) | *Terre-Neuve-et-Labrador* |
| the DFO Summer **RV** Survey | *enquête … sur les **véhicules de tourisme*** (recreational vehicles) | *relevé par navire de recherche* (research vessel) |
| they would not be **spawners** | *ils ne seraient pas **frais*** (fresh) | *reproducteurs* |
| a conservative approach **should** be maintained | is **expected to** be maintained | *should* (advice, not a prediction) |
| evaluated as a function of **lead time** | *en fonction du **délai d'attente*** (waiting time) | *échéance de la prévision* |

These errors are why a proofreading step matters, and why the test includes real errors and not only planted ones.

## The full documents

Three Science Advisory Reports were chosen for the whole-document check. Science Advisory Reports follow a standard template, which makes them consistent to compare. Reports already used for test cases were left out.

| | Report | Direction | Length |
|---|---|---|---|
| Doc 1 | Northern shrimp, 2024 | English to French | 16 pages |
| Doc 2 | West Coast Vancouver Island Chinook salmon | English to French | 33 pages |
| Doc 3 | Whelk, Quebec coastal waters, 2024 | French to English | 12 pages |

Each was translated once by Azure Translator, and every model will proofread that same translation. An inventory of every number, unit, Latin name, citation, and link in each document lets the test check automatically that no model changes or drops any of them.

## Found along the way

- **A glossary entry to review.** The acronym table maps "TAC" (total allowable catch) to *TAP* in French, but the Translation Bureau writes *TAC*. The built-in rules therefore change correct text. This affects every model equally, so it does not bias the comparison, but it should be checked.
