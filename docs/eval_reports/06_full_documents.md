# Step 6: Full Documents

**Status:** Done (2026-11-04). The decision rule picks Terra; Sol (low) is the higher-quality option.

## Why this step

The main test used short passages. This step checks the two finalists, Terra and Sol (low), on three complete published reports, the way the tool is actually used. The reports were translated by Azure Translator and then proofread by each finalist. The same three reports were also summarized in plain language by all five models.

| Document | Subject | Direction | Length |
|---|---|---|---|
| Doc 1 | Northern shrimp, 2024 | English to French | ~4,900 words |
| Doc 2 | West Coast of Vancouver Island Chinook salmon | English to French | ~9,700 words |
| Doc 3 | Whelk in Quebec coastal waters, 2024 | French to English | ~2,800 words |

## What was done

Each document was proofread with no model (the baseline) and with each finalist, and summarized by every model: 24 runs and 219 model calls. Every call succeeded. The whole step cost \$3.98 at list prices, or about \$3.05 after our Azure discount.

An AI translation reviewer then checked a sample of each finalist's changes (2,281 words, the same passages for both), both finalists' changes reports, and all 15 summaries. It didn't know which model produced what. A second pass on part of the sample agreed closely with the first.

## Results

| | Terra | Sol (low) |
|---|---|---|
| Numbers, units, species names, and citations kept intact | 100% | 100% |
| Document structure kept intact | 100% | 100% |
| Glossary terms applied | 98.4% | 98.4% |
| Closer to the Translation Bureau's human translation than raw machine translation | Yes, on all 3 | Yes, on all 3, by more |
| Errors introduced in the reviewed sample | None of its own | None |
| Cost per 10,000-word document (list) | about \$0.60 | about \$1.50 |
| Time per 10,000-word document | about 5 minutes | about 20 minutes |

- **Both finalists pass every quality limit on full documents.** Neither changed a number, a species name, or a citation, and nearly all of their changes were rated as fixes or improvements.
- **Sol (low) is better, but slower and costlier.** Its edits bring the text closer to the human translation, and its changes reports are clearer: one change per line, with a specific reason, so a reviewer can accept or reject each at a glance. Terra's reports often group many changes under vague reasons such as "rewording".
- **Neither model flags its own doubtful choices.** The reports flag only what the tool's own checks find, such as glossary terms to verify.
- **The only error in the sample came from the glossary, not the model.** Both finalists changed *adult whelks* to *mature whelks* because a glossary entry was applied in the wrong direction on a French source. It has since been fixed in the same way as the *fishery* entry in Step 5.

## Summaries

| | Luna | Terra | Sol (low) | Sol (medium) | Astra |
|---|---|---|---|---|---|
| Statements not supported by the report (of 3 summaries) | 0 | 0 | 0 | 1 | 0 |
| Key findings covered (of 15) | 12 | 13 | 13 | 13 | 13 |
| Average rank (1 = best of 5) | 4.3 | 4.0 | 2.7 | 2.7 | 1.3 |
| Cost per summary (list) | under 1 cent | 1–2 cents | 2–4 cents | 2–4 cents | 10–18 cents |

- **Every model wrote faithful summaries.** Only one statement in 15 summaries went slightly beyond what the report says.
- **Astra writes the best summaries,** and costs 5 to 10 times more than Sol. At under 20 cents per summary, that may still be worth it for summaries.

## Other findings

- **The tool skips a few paragraphs** that contain special fields or images, and suggests a correction instead of applying it. This affects every model equally.
- **Some figure captions are not proofread,** so a few glossary terms in captions stay in English.
- **The source documents contain leftover citation markers** (such as `[[C1]]`), which come through to the final output. These come from the input files, not the models.

## Decision

The plan's rule picks the cheaper finalist unless it fails a limit, so it picks **Terra**. Sol (low) is ahead on every quality measure, and at about \$1.50 per long document the extra cost is small. The final report (Step 7) therefore recommends Terra as the default, with Sol (low) as an optional higher-quality setting.
