# Step 3: Prompt Check

**Status:** Done (2026-10-29), with no changes to the prompts

## Why this step

The prompts (the instructions Document Tools gives the model) were written and tested with one model. A prompt that suits one model can quietly disadvantage another. This step gave each model a chance to show such a problem on 15 practice cases, before the test is locked. The practice cases are kept separate from the 150 test cases, so the test itself stays unseen.

## What was done

All 15 practice cases were run once under every setting: 90 runs and 197 model calls, for about \$1.60.

## Results

**No mechanical problems.** Every call succeeded. No response was cut off, no output was unreadable, and nothing was blocked by the content filter. The longest response used about 6% of the allowed length.

**The models behave consistently.** Terra, Sol, and Astra often made the same corrections, word for word. Luna made about 2.5 times as many unrequested changes as the others, and some of them garbled the text. That is a difference in the models themselves, not a sign of an unfair prompt.

| | Luna | Terra | Sol (low) | Sol (medium) | Astra |
|---|---|---|---|---|---|
| Known errors fixed (of 11) | 10 | 9 | 10 | 10 | 10 |
| Protected term changed | No | No | No | No | No |
| Cost per case (CAD) | \$0.0013 | \$0.0065 | \$0.013 | \$0.016 | \$0.070 |

*Fix counts use the improved scoring described below. Eleven cases are far too few to rank the models; Step 5 does that.*

**Decision:** keep the prompts as they are for every model. That is the cleanest outcome for the test, because the model is then the only thing that varies.

## Problems found with the test itself

The practice run also showed two ways the scoring was unfair to every model. Both were fixed before any real test results were collected.

1. **The answer key was too strict.** On one case, four of the five models correctly restored a missing word (*initialement*, "initially"), but put it in a different, equally correct position from the answer key. They were scored as failing. The scoring now flags these near misses for a translator to judge, and Step 4 made it more forgiving still.
2. **"Clean" text is not perfectly clean.** Every model edited the same two of the three supposedly clean paragraphs, mostly with real improvements to the published Translation Bureau text. Counting any change to clean text as a false alarm would have penalized good corrections. A false alarm now means a change that a translator rates as unnecessary or harmful.

The second change redefines one of the pass criteria set in Step 1. It was made and recorded before any test-case results existed, and the threshold itself is unchanged.
