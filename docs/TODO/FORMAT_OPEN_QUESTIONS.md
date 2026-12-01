# Format checker: open questions

*30 November 2026. Updates "Format checker - team decisions.docx" (18 November).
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

## Documents needed for testing

- A few real secondary submissions (technical reports and manuscript reports), some accepted and some returned. None have been tested yet.
- The other six secondary series templates. Only the Technical Report templates are in hand.
- Two or three finished RES and SAR pairs that went through format review.
- Three to five finished PDFs of each type, if PDF support goes ahead.

## For DM Apps

- The metadata endpoint's address, field names, and sign-in method. The app is built against a proposed contract and does nothing until it is set.

## Internal decisions (Kevin)

*Decided 1 December 2026.*

- **Size prompt:** authors may continue with an oversized document. *Kept as is.*
- **Fixes for authors:** on, with a corrected copy offered. *Kept as is, pending the team's confirmation (question 11).*
- **Regional checklist** inside pre-translation: on by default. *Kept as is.*
- **Author app for regional offices:** moved to the Science Publications team (question 12).
- **Author-run records:** results only, with no excerpts (a setting). *Kept as is.*
- **Hosting:** the author app runs as a second container on the same host.
- **CSAS style spec:** deferred. Moving it into the stored templates is on the roadmap under Template support.
