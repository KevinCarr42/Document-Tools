# Proofread a document

The **Proofread** page has an AI read your document and correct it. It applies
the team's preferred terms, fixes grammar and phrasing, and lists every change
so you can review them.

## Choosing a workflow

A proofreading *workflow* is the set of steps the proofreader runs.

- **Translation review** compares a translation with its original. Upload both:
  the translated document and the source document.
- **Target-only review** proofreads a document on its own, with no original.

The page starts on **Translation review**. The text under the workflow box says
what the chosen workflow does.

## Running it

1. Choose the workflow and upload the document (and the source document, if
   asked).
2. Choose the **Model**, if you need to:
   - **Fast** is quicker and cheaper, and right for most documents.
   - **High quality** is slower and makes more careful edits.
3. **Maximum proofreading passes**: the proofreader reads the document again
   until it finds nothing more to change, up to this many times. The default
   suits most documents. In low data mode this is locked at one pass.
4. **Language of the notes**: the language used to explain the changes, in the
   change log and in the comments. It starts on the language of the source
   document (or of the document itself, when there is no source), and doesn't
   change the language of the corrections. Choose before you start: the notes are
   written during the proofread.
5. Check the **Estimated cost**, then select **Proofread**.

The progress bar shows how far it has got, and the timer beside it shows how
long it has been running. The bar can take a minute to move at first. Long
documents take several minutes.

## The results

- **Download the corrected document**: your document with the corrections made.
- **Include comments about the changes in the document**: turn this on before
  downloading to get a Word comment on each paragraph that was changed, saying
  what was changed and why. The file name then ends in `_with_comments.docx`.
  Delete the comments once you have read them.
- **Download change log**: every change made, pass by pass, with the
  paragraph it is in. Review it before using the document. *No changes.*
  means the proofreader found nothing to correct.

If the page says some parts were skipped, the change log's *Warnings* section
says which and why.

## Fixing something specific (Refine)

If a problem remains, use **Refine** below the results instead of proofreading
the whole document again:

1. Write one **Instruction**, for example: *Always translate "stock
   assessment" as "évaluation des stocks"*.
2. Say which paragraphs to look at, in one of two ways:
   - Put the terms in "double quotes" in the instruction. The paragraphs that
     contain them are chosen for you.
   - Or type paragraph numbers from the change log under **Paragraphs
     (optional)**, such as `12, 40-45`.
3. Select **Refine**. Only those paragraphs are proofread again, and the
   downloads are updated.

**Undo last refinement** puts back the previous version.

When an instruction pairs an English and a French term, the page offers **Add
this term pair to the preferred terms**. The term is then applied to every future
document, so you won't need the same instruction again. See
[Preferred terms and prompts](help?topic=terms_and_prompts).
