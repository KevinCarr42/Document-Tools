# Building formatting workflows

*For the people who maintain the app. Turn on **Show advanced settings** at the
bottom of **Settings** first.*

Formatting workflows are built and changed in **Settings › Formatting
workflows**, with no programming.

## Finding your way around

- At the top: the **Workflow** box, with **New workflow**, **Order in lists**,
  and (when there are any) **Restore a deleted workflow** beside it.
- Below it, a box with the workflow's **status** (published version,
  unpublished changes, **Publish**, **History**) and **Shown to**.
- Then four tabs: **Stages and items** (where most of the work is), **Name and
  description**, **Boxes and options**, and **Test on a document**.

## How a workflow is organized

- A **workflow** is one checklist, such as *CSAS: pre-translation formatting*.
- It is divided into **stages** (sections), such as *Title*, *Tables*, or
  *References*. Users can untick a stage to skip it.
- Each stage holds **items**. An item is one of:
  - **an item to tick by hand**: the app can't check it, so the user confirms it;
  - **a check**: the app looks at the document and reports;
  - **a fix**: the app corrects the document;
  - **an AI check**: the app asks an AI about a short part of the document.

## Making a new workflow

Open **New workflow** and choose where to start:

- **A copy of an existing workflow**: the quickest way to make a variant.
- **A checklist in a Word document**: headings become stages, and each
  tick-box, numbered, or bulleted line becomes an item to tick by hand. The
  workflow can be used as a checklist straight away, and items can be made
  automatic one at a time.
- **Nothing (blank)**.

Give it a name in English, in French, or in both, then select **Create
workflow**. A new workflow is not shown to anyone until it is published.

## Changing items

The **Stages and items** tab lists every stage in bold, with its items indented
under it. Choose an item, and its form opens on the right:

- **Title** and **Help text**, in English and French: what users see.
- **Settings**: what the item looks for. These depend on the kind of item.
- **If it doesn't hold, report**: **Problem**, or the softer **Check this**.
- **Run only for**: limits the item to some document types or languages.
  Leave it on *Any* to run it for every document.
- **Switched off**: keeps the item in the workflow without running it.

Select **Save item**. Search patterns (regular expressions) are kept under
**Advanced**; leave them alone unless you know them.

Use **Up** and **Down** under the list to move whatever is chosen, an item or a
stage, and **Delete** to remove it. **Move to another stage**, under an item's
form, moves it elsewhere. A
deleted item can be brought back with **Discard unpublished changes**, which
undoes everything since the last publish.

## Adding items and stages

**Add an item** asks *What should this item do?* and offers starting points,
such as *Check some text is there, or isn't*, *Check against a list*, *Ask the
AI*, or *Fix something automatically*. You can also **Copy an item from another
workflow**. If the app can't do something yet, it says so; add it as an item
to tick by hand for now.

**Add a stage** adds a section. Choose a stage in the list to rename it and set
whether it is **Ticked by default**. A stage can only be deleted once it is
empty.

## Testing before you publish

The **Test on a document** tab runs the workflow as it stands, unpublished
changes included, on a document you upload. Nothing is recorded and users are
not affected. Once a test document is uploaded, **Try this item on the test
document** under an item runs that one item by itself.

## Publishing

Changes are saved as you make them, as *unpublished changes*. Users keep the
published version until you publish:

1. Write **What changed?** (it is kept in the history).
2. Select **Publish**. If something must be corrected first, the app lists it.

## One language at a time

A workflow, a stage, or an item can be saved with its name in only one language,
and translated later. Until then:

- the stage or item is marked in orange in its list, for example *French
  missing*, and the empty box's label is orange;
- **Not translated yet**, above **Publish**, lists every gap. Publishing still
  works, and people using the other language see the text that is there.

**Discard unpublished changes** throws away everything since the last publish.
**History** lists every version: **Compare with current** shows what differs,
and **Restore** brings an old version back as unpublished changes.

## Who sees a workflow, and in what order

- **Shown to**: **Staff** (the Format page), **Authors** (the author app), or
  both. This takes effect immediately, without publishing.
- **Order in lists** (beside the workflow box) sets the order workflows are
  listed in on the Format page and in the author app. Use the arrows. This also
  takes effect immediately.

## Boxes to fill in and run options

In the **Boxes and options** tab:

- **Second document**: not used, optional (for example, the translation), or
  required.
- Whether **Apply automatic fixes** starts ticked.
- Whether to read the publication's details from **DM Apps** when a DM Apps
  document ID is typed.
- **Suggest returning the document** when it has at least this many problems.
- Whether to offer to reduce the size of the images.
- **Boxes the user fills in**, such as a report number.

## Deleting and restoring

**Delete this workflow**, at the bottom of the **Name and description** tab,
sets it aside; it is not erased. **Restore a deleted
workflow** brings it back, history included. A workflow can't be deleted while
another workflow includes it.

## Lists, templates, layouts, and the rest

The other sections along the top of the Formatting settings. **Lists**,
**Templates**, and **Author app** also have their own cards on the Settings
page. The general instructions behind the AI items are on the **AI prompts for
formatting** card (see [Preferred terms and prompts](help?topic=terms_and_prompts)).

- **Lists**: reference tables that items check against, such as each CSAS
  series' name, ISSN, and catalogue prefix. Edit them like a spreadsheet, then
  **Save changes**. Lists have the same publish and history steps as workflows.
- **Templates**: the Word template for each series and language, which some
  items compare documents with. See *Updating a template* below.
- **Combinations**: workflows that staff saved on the Format page to run
  together. Rename one, or delete it. One whose workflows are no longer offered
  on the Format page, or no longer check the same kind of document, is marked
  as unable to run.
- **Document layout** *(advanced)*: where the parts of a kind of document are,
  and how values are read from it. *Any Word document* has none, which is
  expected. Every workflow for that kind of document
  depends on it, so test a change before publishing, and ask a developer when
  unsure.
- **Export and import**: save a workflow, with the lists and layout it needs,
  as one file, as a backup or to move it to another copy of the app. An import
  arrives as unpublished changes.
- **Author app**: settings for the author app; see
  [Advanced settings](help?topic=advanced_settings).

## Updating a template

A new template, for example when Science Publications updates one, goes
through two steps before any check uses it:

1. **Upload a new template**: choose the kind of document, what it's for, and
   the language, then upload the file. It is saved as new, and checks keep using
   the current template.
2. **Check new templates**: each new upload shows what changed from the
   template in use for the same series and language. That covers parts whose
   text changed (the old and new text side by side), styles added or removed,
   and images. A part the current template has and the new one doesn't is
   flagged, because the items that compare with it would have nothing to
   compare with. Then select **Start using this template**, or **Delete** it.

Earlier templates are kept under **Templates in use and earlier ones**, where
**Use again** brings one back. The templates in use are also offered to
authors as downloads in the author app.
