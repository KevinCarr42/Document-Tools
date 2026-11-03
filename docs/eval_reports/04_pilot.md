# Step 4: Pilot

**Status:** Done (2026-10-29)

## Why this step

Before running all 150 test cases under every model, a small trial run checks two things on real test cases: that nothing breaks, and what the full test will actually cost.

## What was done

Ten test cases, chosen to match the mix of the full set, were run under every setting, using the locked test setup from Step 3: 60 runs and 125 model calls, for about \$1.10.

## Results

**Reliability: no problems.** Every call succeeded, with no cut-off responses, unreadable output, or content-filter blocks. No model changed a protected term.

**Cost: well under budget.** Cost per case matched the Step 3 practice run within 10%, so the figures are stable.

| | Luna | Terra | Sol (low) | Sol (medium) | Astra | Total |
|---|---|---|---|---|---|---|
| Cost per case (CAD) | \$0.0014 | \$0.0072 | \$0.0135 | \$0.0146 | \$0.072 | |
| Original estimate | \$0.002 | \$0.01 | \$0.03 | \$0.04 | \$0.24 | |
| Projected main test (Step 5) | \$0.28 | \$1.43 | \$2.69 | \$2.91 | \$14.35 | **about \$22** |

The original estimate for the main test was \$65. With a generous allowance for the full-document step, the whole evaluation should now cost about \$80, against a \$250 cap. Astra is still about two-thirds of the spend. The main test will take about 3.5 hours to run.

**Checked against the Azure bill.** The figures above use published list prices. The Azure cost report for the test day billed \$2.26 for calls that cost \$2.86 at list prices. The gap is the same 23% for every model and every kind of token, which points to a discount on our Azure agreement rather than a pricing error. Actual spend is therefore about three-quarters of the figures above: about \$17 for the main test, and about \$2.10 so far for Steps 3 and 4. The comparison between models is unaffected, because the discount applies equally to all of them.

**Scoring: one more fix to the test.** Models often fix an error and also reword the words right next to it. For example, all five models corrected a grammar error (*apportés* to *apportées*) and, in the same sentence, replaced *réseaux des estuaires* with *systèmes estuariens*. The original scoring looked for the answer key's exact wording, so it marked these fixes as failures. The scoring now checks whether the specific wrong words were replaced, whatever happens around them.

| Pilot cases with a known error (8) | Luna | Terra | Sol (low) | Sol (medium) | Astra |
|---|---|---|---|---|---|
| Fixed, original scoring | 4 | 6 | 7 | 7 | 7 |
| Fixed, improved scoring | 7 | 8 | 8 | 8 | 8 |

Every run that changed was checked by hand; none was a false match. Across Steps 3 and 4, only two runs are left for a translator to judge, both where Luna rewrote a whole sentence.

*As in Step 3, eight cases are too few to rank the models. The main test uses 150.*

## Next

The improved scoring is a code change, so the test setup is locked again at the new version before the main test (Step 5) runs all 150 cases under every model.
