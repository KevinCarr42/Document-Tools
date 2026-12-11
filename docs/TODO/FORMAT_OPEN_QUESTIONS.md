# Format checker: open questions

*30 November 2026, question 13 added 9 December. Updates "Format checker - team decisions.docx" (18 November).
Answered since then: FSAR and FSRR (their own templates, same series), and
whether Proceedings are in scope (added, with values still to confirm).*

## For the Science Publications team

| # | Question | What the app does for now |
|---|---|---|
| 1 | **PDF support:** stay Word-only (A), check the finished PDF (B), or check and fix it (C)? B needs one new library (pikepdf). | Word-only; the PDF steps are tick boxes |
| 2 | **PDF magnification:** 100% or Fit Width? | Says 100% |
| 3 | **Figure alt text:** "Figure 1" or "Figure 1."? | Accepts both; the fix writes "Figure 1." |
| 4 | **Heading 2 in Science Responses:** the 2026 template's Heading 2 isn't in capitals, but the checklist asks for it. Which is right? | Expects capitals |
| 5 | **Format Review and Roles and Responsibilities:** used together, or does one replace the other for some steps? | Uses both, merged where they overlap |
| 6 | **One checklist or two:** keep the Format Review items folded into the CSAS workflows, or split them out? | Folded in |
| 7 | **Signed Formatting Checklist:** can the app's completed report replace it? | No change |
| 8 | **Science Advisory Schedule:** is there a source the app could read for the mandatory paragraph's meeting details? | Tick box |
| 9 | **Regional addresses:** each region's mailing address and generic email, in English and French. | Tick box |
| 10 | **Proceedings:** are they still published? Please confirm the cover header series name, the ISSNs (1701-1280 / 1701-1299), and the catalogue prefix (Fs70-4), and say which RES-only checks should apply. | Checked with these unconfirmed values |
| 11 | **Fixes for authors, please confirm:** the author app fixes what it can (template styles, alt text, document title, author, and keywords, and repeated table header rows) and offers a corrected copy. Every change is listed with its before and after text, the original upload is never changed, and authors can switch fixes off. *For:* fewer mechanical issues reach format review, and less tedious work for authors. *Against:* authors may not follow what changed, fixes are lost if they keep editing their old copy, and a faulty fix rule would reach authors directly. Is this right, or should authors get a report only? | Fixes on, with a corrected copy |
| 12 | **Author app for regional offices:** should the regional copyedit checklist be offered there? | Offered |
| 13 | **Running several workflows at once:** which combinations do staff actually run together (for example, copyedit + pre-translation)? Should any combination be allowed, and should combinations be saveable? If saved, are they **personal** (this browser only) or **shared** (stored in the database so the whole team sees groups others defined)? Options: (A) any combination, picked each time; (B) A plus saved combinations shared with the team; (C) only admin-built combined workflows using the existing "include another workflow" item. See `UI_review/UI_REVIEW.md` §3.2 for the trade-offs (merged report, repeated checks, inputs asked once, and run records). Kevin is leaning toward B. **Answered 2026-12-11: yes, allow several at once** with option B: combinations saved in the database and shared with the team. **Built 2026-12-11:** "Also run" on the Format page, limited to workflows for the same kind of document; anyone can save a combination, and advanced settings rename or delete them. | One workflow per run |

## Documents needed for testing

- A few real secondary submissions (technical reports and manuscript reports), some accepted and some returned. None have been tested yet.
- The other six secondary series templates. Only the Technical Report templates are in hand.
- Two or three finished RES and SAR pairs that went through format review.
- Three to five finished PDFs of each type, if PDF support goes ahead.

## DM Apps endpoint (Kevin)

The format checker's side is built against the proposed contract (`FORMAT_REVIEW_PLAN.md` Part II §3.1) and does nothing until the address is set. The lookup is by **document**, not process, because a process can hold several publications and the format review checklist says the numbers are in "the dmApps document record" (decided 1 December 2026). To do in DM Apps:

- Build `GET /api/documents/{document_id}/publication-metadata`, with a non-production address for testing. Return the document's own numbers, title, and posting date, and the lead region from its process.
- Make sure staff can see the document ID in DM Apps, since that is what they type into the Format page.
- Return the proposed fields, or update the `csas` layout's facts in Settings → Formatting → Document layout to match the names used.
- Use a service token (`Authorization: Token <token>`), or change the header in `src/dmapps.py`.
- If possible, add the lead region's mailing address and generic email in English and French. This would answer question 9.
- If possible, add each series' `document_type` code and the ISSN for each language, so those can be checked too.

Then set `DMAPPS_METADATA_URL` and `DMAPPS_API_TOKEN` in `.env`.

## Internal decisions (Kevin)

*Decided 1 December 2026.*

- **Size prompt:** authors may continue with an oversized document. *Kept as is.*
- **Fixes for authors:** on, with a corrected copy offered. *Kept as is, pending the team's confirmation (question 11).*
- **Regional checklist** inside pre-translation: on by default. *Kept as is.*
- **Author app for regional offices:** moved to the Science Publications team (question 12).
- **Author-run records:** results only, with no excerpts (a setting). *Kept as is.*
- **Hosting:** the author app runs as a second container on the same host.
- **CSAS style spec:** deferred. Moving it into the stored templates is on the roadmap under Template support.
