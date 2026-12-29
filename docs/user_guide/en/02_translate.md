# Translate a document

The **Translate** page translates a Word document between English and French
with a translation service (Azure AI Translator), keeping its formatting.

## Translating a document

1. Choose the **Direction**: *English → French* or *French → English*.
2. Upload the document.
3. Select **Translate**.
4. When *Translation complete.* appears, download the translated file. Its
   name ends in `_translated.docx`.

Once a document is uploaded, the page shows its size, its number of words, and
about how many pages it has. The page count is the one Word saved in the file,
so it is left out when the file has none or it is out of date. When the
translation is done, the page shows how long it took. The other pages do the
same.

The translation is produced by AI, and nobody has reviewed it. Read all of it
against the original, and correct it where needed, before you share or publish
it.

## Large documents

The translation service accepts files up to 10 MB. Larger files are fine: the
app shrinks their images automatically before translating, and tells you the
size before and after.

**Shrink images as much as possible (lower quality)** shrinks images as much as
possible, even when the file is already small enough. Use it only if you plan to replace the images
after translation, since heavily compressed images look worse.

## Checking the formatting first (optional)

**Check the formatting before translating** runs a formatting workflow on your
document and shows a report. Formatting problems are carried into the
translation, so they are cheaper to fix first. This only reports; to have fixes
made, use the **Format** page.

## Proofreading the translation

When the translation is ready, the page asks *Would you like to proofread this
translation against the source?* Choose the model (see
[Proofread a document](help?topic=proofread)) and the **Language of the notes**,
which starts on the language you translated from, then select **Proofread**. You
get the proofread document, with or without comments about the changes, and a
change log, just as on the Proofread page.

## Comparing the two versions (optional)

**Compare the formatting of the two language versions** checks the translation
with the original beside it, for example that both have the same number of
tables and figures. Like the first check, it only reports.
