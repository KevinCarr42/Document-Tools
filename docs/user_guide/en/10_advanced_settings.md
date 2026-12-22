# Advanced settings

*For the people who maintain the app.*

At the bottom of **Settings**, turn on **Show advanced settings**. This adds
the **Low data mode** switch, **Proofreading workflows**, the **Formatting**
cards, **Models**, and **Spending**. Changes there affect everyone who uses
the app. The switch stays on until you close the browser.

This is a guard against accidental changes, not a security control.

## Models

**Settings › Models** sets which AI model runs each task (proofreading
translations, proofreading single-language documents, the preferred terms check,
summaries, and the formatting AI checks). Each task has a **Fast model** and a
**High-quality model**, and a **Default** that users start with. Select
**Save** when done.

## Low data mode

**Low data mode** runs every AI task on one small, inexpensive model (set at
the bottom of the Models page), with a single proofreading pass. Use it to keep
costs down. A banner tells every user when it is on.

## Spending

**Settings › Spending** shows what the AI runs have cost, by month and by
task, and the number of distinct users. It also lists the latest **Refinement
instructions**: an instruction that keeps coming back belongs in a prompt or in
the preferred terms.

## Proofreading workflows

**Settings › Proofreading workflows** holds the proofreading workflows (*Translation
review* and *Target-only review*). Each is a list of **steps**, run from top
to bottom; move a step with its arrows. A step's **Kind** is either:

- **AI prompt**: an AI pass that follows the chosen prompt; or
- **Preferred terms**: the pass that applies the preferred terms.

The **Preferred terms** step always stays last, because a prompt step after it
could undo the preferred terms. Its arrows are greyed out, and new steps are
added above it.

Tick **Requires a source document** for workflows that compare with the
original. Built-in workflows can't be deleted, and some of their fields are
read-only.

## Author app settings

**Settings › Author app settings**:

- **Maximum document size (MB)**: authors with a larger document are offered a
  button that reduces its images.
- **Keep what was found in authors' documents**: with this on, the record of
  each author check also keeps the words found in the document.
- **Let the author app use AI**: with this off, AI items are left for the
  author to confirm by hand, and nothing is sent to the model.
