# Check and fix formatting

The **Format** page checks a Word document against a formatting checklist,
called a *workflow*. It fixes what can be fixed automatically, and gives you a
report of what passed, what to look at, and what to confirm by hand.

## Choosing a workflow

Pick the workflow that matches the document and the stage it's at, for
example *CSAS: pre-translation formatting*. The text under the box describes
the chosen workflow. The people who maintain the app decide which workflows
are listed and in what order.

**Clean up and apply a template** is a general clean-up for any Word
document. It resets manual colours, merges fragmented text, and can apply a
CSAS template and English or French number formatting.

It can also **Remove fonts and sizes set by hand**, which is off until you tick
it. The text goes back to the font and size of its style, so it works best
together with a template. Bold, italics, and symbols stay, and text in tables
keeps its size. Notes made smaller by hand go back to full size, so look at
those. Alignment and spacing set by hand are not changed.

**Blank paragraphs, extra spaces, and typed bullets**, also off until you tick
it, removes two or more blank paragraphs in a row and empty headings, turns
typed bullets into list items, and takes out extra spaces and the punctuation
after headings. Pages before the first heading keep their blank paragraphs.

**Apply the template's formatting**, under the other workflows, runs this clean-up
first with a template. It appears when corrections are on. For CSAS publications
it starts on, and the template follows from the document type and language; for
secondary publications it starts off, and you choose the template. It isn't shown
when the clean-up is already part of the check.

## Running several workflows at once

**Also run** under the workflow box adds more workflows to the same check, for
example *CSAS: final formatting* after *CSAS: pre-translation formatting*. Workflows
for the same kind of document are offered, and so are those for any document:
*Clean up and apply a template* can run with any other workflow, and runs before
it. They run in the order of
the list, with one report and one corrected document: **What to check** and the
report show each workflow's name over its sections.

A box that two workflows ask for, such as the DM Apps document ID, is asked
once. An item that two workflows share is checked twice and shown under both.
For example, *CSAS: pre-translation formatting* already includes the regional
checklist, so adding that checklist runs it twice.

**Save this combination** gives the choice a name and adds it to the workflow
box for everyone, marked *(combination)*. People with advanced settings can
rename or delete combinations under Settings › Formatting › **Combinations**.

## The kind of document

Most workflows then ask what kind of document this is, such as the **Series**
and the **Report language**. Some items are checked differently for each, so
**Check document** stays greyed out until both are chosen.

## What to check

**What to check** lists the workflow's sections (stages). It is closed to
save space, and its title says how many are chosen, for example *9 of 9
sections*. Open it to untick any you don't need this time.

Some sections only do something once you make a choice, such as which template
to apply or which language's number format to use. These show the choice
instead of a tick box, and run only when you choose something other than *Do
not change* or *Leave as-is*.

## Options

- **Apply automatic fixes**: fixes are made in a copy that you can download.
  Your uploaded file is never changed.
- **Use AI for the items that need it**: some items (a title, the authors, a
  cover page) are checked by asking an AI about short parts of the document.
  What it finds is always shown as something to check. With this off, those
  items are listed in the report to confirm by hand.
- Some workflows ask for more, such as a **DM Apps document ID** or a second
  document (the other language version).

## Running the check

Upload the document and select **Check document**. To check it again, for
example as another series, change the choice and select **Check again**.

## Reading the report

The summary line counts each kind of result, for example *15 passed · 2 to
check · 0 problems · 6 to confirm by hand*. A short legend under it explains
the kinds:

- **Problem**: says what is wrong, for example *The cover page does not name any of
  the seven report series*. Fix it.
- **Check this**: says what to look at, for example *Check that the cover page
  names one of the seven report series*. Something may be wrong; look and decide.
- **Corrected**: fixed automatically in the downloadable copy.
- **To confirm by hand**: the app can't check this item. These are listed, each
  with an empty `[ ]`, in the report you download. Only the ones with a value to
  copy are also shown on the page.
- **Passed** items are collapsed under each section.

*Found:* shows the words in the document where the item applies, to help you
find the spot.

The report covers what the app can see in the Word file. It can't see how pages
fall or what the final PDF looks like.

## Does it match its template?

The CSAS checklists have a section, **Formatting matches its template**, that
compares the document with the template in use for its document type and
language, from Settings › Formatting › Templates. It looks at:

- the page size and margins;
- what each style looks like: font, size, colour, alignment, indents, and spacing;
- text in a style the template doesn't have, or in *Normal*;
- fonts, sizes, and colours set by hand on the text;
- alignment, indents, and spacing set by hand on paragraphs.

These are always shown as **Check this**, because a published report often has
small differences on purpose. The report lists the same difference once, with
the number of paragraphs that have it; in the copy with comments, each of those
paragraphs has its own. Headers, footers, and the size of text in tables are not
compared.

**Leftover formatting** looks for blank paragraphs used as spacing, empty
headings, extra spaces, typed bullets, bold text used as a heading, underlining,
paragraphs all in italics, and highlighting.

## Downloads

- **Download the corrected document**: appears when something was fixed. When
  nothing was, the page says so.
- **Include comments about the changes in the document**: turn this on to
  download the document with Word comments. Each paragraph that was corrected
  says what was changed and for which item, and each problem or thing to check
  is on its paragraph. This also works when nothing was fixed. Delete the
  comments before the document goes any further.
- **Download the report**: the full checklist as a text file: what was found, and
  the items to confirm by hand.

## Earlier checks

**Earlier checks** at the bottom of the page lists the checks made from this
browser. Documents are never kept, so an earlier check is its report
only.
