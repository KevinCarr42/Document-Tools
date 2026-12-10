# Building formatting workflows

*For the people who maintain the app. Turn on **Show advanced settings** at the
bottom of **Settings** first.*

Formatting workflows are built and changed in **Settings › Formatting
workflows**, with no programming.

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

Give it a name in English and in French, then select **Create workflow**. A new
workflow is not shown to anyone until it is published.

## Changing items

Choose the workflow, then a stage on the left and an item under **Items in
this stage**. The item's form opens on the right:

- **Title** and **Help text**, in English and French: what users see.
- **Settings**: what the item looks for. These depend on the kind of item.
- **If it doesn't hold, report**: **Problem**, or the softer **Check this**.
- **Only for these (empty means any)**: limits the item to some document types
  or languages.
- **Switched off**: keeps the item in the workflow without running it.

Select **Save item**. Search patterns (regular expressions) are kept under
**Advanced**; leave them alone unless you know them.

Use the arrow buttons to move an item up or down, the bin to delete it, and
**Move to another stage** to move it elsewhere.

## Adding items and stages

**Add an item** asks *What should this item do?* and offers starting points,
such as *Check some text is there, or isn't*, *Check against a list*, *Ask the
AI*, or *Fix something automatically*. You can also **Copy an item from another
workflow**. If the app can't do something yet, it says so; add it as an item
to tick by hand for now.

**Add a stage** adds a section. **Stage name and settings** renames a stage and
sets whether it is **Ticked by default**. A stage can only be deleted once it
is empty.

## Testing before you publish

**Test on a document** runs the workflow as it stands, unpublished changes
included, on a document you upload. Nothing is recorded and users are not
affected. Under an item, **Try this item on the test document** runs that one
item by itself.

## Publishing

Changes are saved as you make them, as *unpublished changes*. Users keep the
published version until you publish:

1. Write **What changed?** (it is kept in the history).
2. Select **Publish**. If something must be corrected first, the app lists it.

**Discard unpublished changes** throws away everything since the last publish.
**History** lists every version: **Compare with current** shows what differs,
and **Restore** brings an old version back as unpublished changes.

## Who sees a workflow, and in what order

- **Shown to**: **Staff** (the Format page), **Authors** (the author app), or
  both. This takes effect immediately, without publishing.
- **Order in lists** (above the workflow box) sets the order workflows are
  listed in on the Format page and in the author app. Use the arrows. This also
  takes effect immediately.

## Boxes to fill in and run options

Under **Boxes to fill in and run options**:

- **Second document**: not used, optional (for example, the translation), or
  required.
- Whether **Apply automatic fixes** starts ticked.
- Whether to read the publication's details from **DM Apps** when a DM Apps
  document ID is typed.
- **Suggest returning the document** when it has at least this many problems.
- Whether to offer to reduce the size of the images.
- **Boxes the user fills in**, such as a report number.

## Deleting and restoring

**Delete this workflow** sets it aside; it is not erased. **Restore a deleted
workflow** brings it back, history included. A workflow can't be deleted while
another workflow includes it.

## Lists, templates, layouts, and the rest

The other tabs along the top of the Formatting settings. **Lists**,
**Templates**, and **Author app settings** also have their own cards on the
Settings page:

- **Lists**: reference tables that items check against, such as each CSAS
  series' name, ISSN, and catalogue prefix. Edit them like a spreadsheet, then
  **Save changes**. Lists have the same publish and history steps as workflows.
- **Templates**: upload the Word template for a kind of document and a
  language.
- **Document layout** *(advanced)*: where the parts of a kind of document are,
  and how values are read from it. Every workflow for that kind of document
  depends on it, so test a change before publishing, and ask a developer when
  unsure.
- **AI prompts**: the general instructions behind the AI items.
- **Export and import**: save a workflow, with the lists and layout it needs,
  as one file, as a backup or to move it to another copy of the app. An import
  arrives as unpublished changes.
- **General**: settings for the author app; see
  [Advanced settings](help?topic=advanced_settings).
