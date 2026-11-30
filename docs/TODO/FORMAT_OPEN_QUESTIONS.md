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

## Documents needed for testing

- A few real secondary submissions (technical reports and manuscript reports), some accepted and some returned. None have been tested yet.
- The other six secondary series templates. Only the Technical Report templates are in hand.
- Two or three finished RES and SAR pairs that went through format review.
- Three to five finished PDFs of each type, if PDF support goes ahead.

## For DM Apps

- The metadata endpoint's address, field names, and sign-in method. The app is built against a proposed contract and does nothing until it is set.

## Internal decisions (Kevin)

- **Size prompt:** must an author shrink an oversized document to continue? *Now: they may continue.*
- **Fixes for authors:** on (corrected copy offered) or report only? *Now: on.*
- **Regional checklist** inside pre-translation: on by default, or a separate run? *Now: on.*
- **Author app for regional offices:** offer the regional copyedit checklist there?
- **Author-run records:** keep short excerpts with findings, or results only? *Now: results only (a setting).*
- **Hosting:** the author app as a second container on the same host?
- **CSAS style spec:** move it into the stored templates? *Proposed only.*
