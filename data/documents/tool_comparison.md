# Document-Tools vs. GCTranslate and CanChat

## Document-Tools (EOS, COSI – NCR: Science Programs Directorate, Lead Researcher: Kevin Carr)

**Description:** A modular, bilingually-optimized (EN/FR) application that automates the formatting, quality assurance, and standardization of complex Word documents to meet publishing requirements. The tool orchestrates a highly configurable, low-code assembly line that handles deep document cleanup (resolving fragmented text, localizing punctuation/number conventions, and rebuilding tables of contents), applies localized terminology glossaries, and reduces file sizes for accessibility.

**Key Advantage:** Built with operational flexibility and data governance in mind, the system runs on self-hosted infrastructure. Every workflow step, AI prompt, and dictionary definition is directly customizable via the user interface without requiring code modifications. Translation remains a flexible, decoupled step in the pipeline, allowing seamless integration with internal or external services (such as Azure or GCTranslate) depending on security and departmental requirements.

**Status:** Ongoing

## Comparison

| Capability                         | **Document Tools**                                                                                                            | **GCTranslate**                                             | **CanChat**                                                          |
|------------------------------------|-------------------------------------------------------------------------------------------------------------------------------|-------------------------------------------------------------|----------------------------------------------------------------------|
| Primary purpose                    | Configurable document-preparation pipeline (proofread, format, summarize, translate)                                          | Document translation                                        | AI chat assistant (including proofread, summarize)                   |
| Translation                        | Optional step; pluggable endpoint (Azure today, swappable for any service incl. GCTranslate)                                  | Core feature; outperforms the base Azure endpoint           | via prompt only, limited by model performance / document size        |
| File size limit                    | No fixed cap; oversized files auto-shrunk to fit the chosen endpoint                                                          | 10 MB per document                                          | **Yes (unknown)** — not explicit, truncates large documents silently |
| Supports `.docx` format            | **Yes**                                                                                                                       | **Yes**                                                     | **Limited** — can read but not write                                 |
| Deep formatting clean-up           | **Yes** — colours, fragmented runs, smart-tags, EN/FR number & punctuation localization, proofing language, TOC/field refresh | No                                                          | **No**                                                               |
| Glossary / terminology enforcement | **Yes** — managed CSAS glossary (acronyms, technical terms, place names, species, table variables), editable in-app           | Built-in domain glossary (DFO→MPO, etc.); not user-editable | via prompt only, limited by model performance                        |
| Proofreading                       | **Yes** — multi-step, glossary-aware, includes translations validation, with a changes report                                 | No                                                          | **Limited** — via prompt only, limited by model performance          |
| Plain-language summarizing         | **Yes** — whole-document, audience-tunable                                                                                    | No                                                          | via prompt only, limited by model performance                        |
| Customization                      | **High** — prompts, workflow steps, and glossary all user-editable in the UI                                                  | **None**                                                    | **None**                                                             |
| Modularity                         | **High** — each step is an independent, reorderable component                                                                 | **None**                                                    | **None**                                                             |
