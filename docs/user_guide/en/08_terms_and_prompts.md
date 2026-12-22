# Preferred terms and prompts

Two settings shape what the AI does, and everyone can edit them from
**Settings**: the **preferred terms** (the English–French term pairs the
proofreader applies) and the **prompts** (the written instructions the AI
follows).

## Preferred terms

**Settings › Preferred terms** holds the team's preferred English and French
terms. Every proofread applies them, so terminology stays the same across documents.

The terms are in five tabs: **Acronyms**, **Technical Terms**, **Place
Names**, **Species Names**, and **Table Variables**.

## Adding, changing, or deleting a term

1. Open the tab and use **Search** to find a term.
2. Edit a cell directly in the table.
3. To add a term, type in the empty row at the bottom.
4. To delete terms, select their rows and press Delete on the keyboard.
5. Select **Save changes**. If rows are being deleted, you are asked to
   confirm, since a deletion can't be undone.

If you leave the page with unsaved changes, the app asks first.

Table variables hold mathematical notation (LaTeX), such as `x_{i}` for a
subscript. A preview beside the table shows how they will
look, and follows the row you are editing.

You can also add a term while proofreading: see *Fixing something specific*
in [Proofread a document](help?topic=proofread).

## Prompts

A prompt is the written instruction an AI step follows. Changing a prompt
changes how the proofreader or the summarizer behaves for everyone.

Every prompt is on one page, **AI prompts**, with a section per tool. The
**Proofreader prompts** and **Summary prompts** cards in **Settings** open it
on their section:

- **Proofreading**: the instructions for the proofreading steps.
- **Summaries**: each prompt is one style of summary, offered as a choice on
  the Summarize page.
- **Formatting** *(advanced settings)*: the general instructions behind the AI
  items in formatting workflows.

## Editing a prompt

1. Open the prompt. The line at the top says which workflows use it; when
   several do, a change affects all of them.
2. Change the text.
3. Select **Save as new version**. The app always uses the newest version, and
   the **Version history** keeps the earlier ones.

To add a prompt, fill in **Add a new prompt** at the bottom: a name and the
text. The name is how workflows refer to the prompt, so keep it short and
don't rename it later.

Deleting a prompt that a workflow uses makes that workflow fail until it's
updated. The confirmation names those workflows.

## Tips for writing prompts

- Change one thing at a time, then try it on a real document.
- An instruction that keeps coming back in **Refine** belongs in a prompt or
  in the preferred terms.
- Keep the last part of a prompt, which tells the AI how to answer, as it is.
