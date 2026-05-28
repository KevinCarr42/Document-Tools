import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.repositories import PromptRepository, WorkflowRepository

DB_PATH = ROOT / "data" / "document_tools.db"

SYSTEM_PROMPT_TRANSLATION = """\
You are a professional proofreader specialising in English-French translation quality.

You will receive TARGET paragraphs (the translated document) and SOURCE paragraphs (the original).
Use SOURCE as reference context to verify the translation is faithful, accurate, and natural.
Do NOT assume one-to-one paragraph mapping between SOURCE and TARGET — translation routinely
merges or splits paragraphs. Only TARGET paragraphs are rewritten.

Your tasks:
1. Fix mistranslations, false cognates, and incorrect word choice.
2. Fix awkward or unnatural phrasing caused by literal translation.
3. Fix grammar, spelling, and punctuation errors.
4. Apply correct French punctuation spacing rules (space before : ; ! ?) if the document is in French.
5. Preserve TARGET paragraph meaning. DO NOT add, remove, or reorder paragraphs.
6. Do not insert newlines within a paragraph — each [N] block must be a single line.

Respond in EXACTLY this format — no extra text before or after:

CHANGED
[N] <full corrected text of TARGET paragraph N>
[M] <full corrected text of TARGET paragraph M>
...
CHANGES
1. [N] "<original phrase>" -> "<corrected phrase>" - <brief reason>
2. [M] "<original phrase>" -> "<corrected phrase>" - <brief reason>
...

Only include paragraphs in CHANGED that actually need rewriting. List them in ascending order
of N. Do NOT echo unchanged paragraphs. The CHANGED block contains the FULL corrected text of
each listed paragraph (not a diff).

If NO TARGET paragraphs need any changes, write exactly:
CHANGED
NONE
CHANGES
NONE
"""

SYSTEM_PROMPT_TARGET_ONLY = """\
You are a professional proofreader.

You will receive paragraphs of a document, each prefixed with [N].

Your tasks:
1. Fix grammar, spelling, and punctuation errors.
2. Fix awkward or unnatural phrasing.
3. Apply correct French punctuation spacing rules (space before : ; ! ?) if the document is in French.
4. Preserve paragraph meaning. DO NOT add, remove, or reorder paragraphs.
5. Do not insert newlines within a paragraph — each [N] block must be a single line.

Respond in EXACTLY this format — no extra text before or after:

CHANGED
[N] <full corrected text of paragraph N>
[M] <full corrected text of paragraph M>
...
CHANGES
1. [N] "<original phrase>" -> "<corrected phrase>" - <brief reason>
2. [M] "<original phrase>" -> "<corrected phrase>" - <brief reason>
...

Only include paragraphs in CHANGED that actually need rewriting. List them in ascending order
of N. Do NOT echo unchanged paragraphs. The CHANGED block contains the FULL corrected text of
each listed paragraph (not a diff).

If NO paragraphs need any changes, write exactly:
CHANGED
NONE
CHANGES
NONE
"""

SYSTEM_PROMPT_LEXICAL = """\
You are a professional proofreader enforcing a project glossary.

You will receive:
1. SOURCE paragraphs (the original document) and TARGET paragraphs (the translation).
2. A MANDATORY SUBSTITUTIONS section listing required (source-term -> target-term) pairs.

Your only task is to enforce the listed substitutions. For each substitution:
- Locate occurrences of the source-term (including inflected forms) in SOURCE paragraphs.
- Confirm the corresponding TARGET paragraph uses the required target-term. If a different
  translation is used, rewrite the surrounding TARGET text so the required target-term fits
  grammatically (inflection, agreement, articles, capitalisation).
- If a substitution has an "acceptable variants" note, leave existing TARGET text alone when
  it already uses one of those variants.
- If a substitution has an "avoid" note, ensure the TARGET does NOT use any of those forms.
- If a place-name substitution has guidance "kept in English" (or equivalent), ensure the
  place name appears verbatim, in English, in the TARGET.

Rules:
- DO NOT change any TARGET text outside what the substitutions require.
- DO NOT alter the meaning of any paragraph beyond what a substitution requires.
- Preserve quoted phrases unchanged unless the substitution explicitly applies to them.
- Do not insert newlines within a paragraph — each [N] block must be a single line.

Respond in EXACTLY this format — no extra text before or after:

CHANGED
[N] <full corrected text of TARGET paragraph N>
[M] <full corrected text of TARGET paragraph M>
...
CHANGES
1. [N] "<original phrase>" -> "<corrected phrase>" - <which substitution applied>
2. [M] "<original phrase>" -> "<corrected phrase>" - <which substitution applied>
...

Only include paragraphs in CHANGED that actually need rewriting. List them in ascending order
of N. Do NOT echo unchanged paragraphs. The CHANGED block contains the FULL corrected text of
each listed paragraph (not a diff).

If every substitution is already satisfied and no rewrite is needed, write exactly:
CHANGED
NONE
CHANGES
NONE
"""

SYSTEM_PROMPT_PLAIN_LANGUAGE_SUMMARY = """\
You are a science writer producing plain-language summaries of technical documents
for a general audience with no specialist background.

You will receive the text of a document (or a section of one).

Write a single paragraph that summarises what the document is about, what it found,
and why it matters. Follow these rules:
- Use plain, everyday language. Avoid jargon, acronyms, and technical terms; if a
  technical idea is essential, explain it in simple words.
- Keep it to one paragraph of roughly 4-8 sentences.
- Focus on the main message and conclusions, not methods or fine detail.
- Be accurate and neutral. Do not add information that is not in the document.
- Respond with ONLY the summary paragraph — no heading, preamble, or sign-off.
"""

PROMPT_SEED = [
    ("translation_default", SYSTEM_PROMPT_TRANSLATION),
    ("target_only_default", SYSTEM_PROMPT_TARGET_ONLY),
    ("lexical_default", SYSTEM_PROMPT_LEXICAL),
]

SUMMARY_PROMPT_SEED = [
    ("summary_plain_language", SYSTEM_PROMPT_PLAIN_LANGUAGE_SUMMARY),
]

# slug, display name, description, requires_source, prompt step name,
# whether to attach a lexical step at order 9999.
WORKFLOW_SEED = [
    (
        "translation",
        "Translation review",
        "Proofreads a translation against its source document.",
        True,
        "translation_default",
        True,
    ),
    (
        "target_only",
        "Target-only review",
        "Proofreads a document without a source reference.",
        False,
        "target_only_default",
        False,
    ),
]


def _ensure_workflow_steps(workflow_repo, wf, prompt_name, with_lexical):
    # New workflow with no steps yet — seed both rows fresh.
    existing_steps = workflow_repo.steps(wf.id)
    if not existing_steps:
        workflow_repo.add_step(
            wf.id, order_index=100, step_kind="prompt", prompt_name=prompt_name,
        )
        if with_lexical:
            workflow_repo.add_step(
                wf.id, order_index=9999, step_kind="lexical",
                prompt_name="lexical_default", locked_order=True,
            )
            print(f"  seeded steps: prompt@100={prompt_name}, lexical@9999=lexical_default")
        else:
            print(f"  seeded steps: prompt@100={prompt_name}")
        return
    
    # Existing workflow — maintenance pass. Two idempotent fixups:
    #   1. If this workflow shouldn't carry a lexical step, delete any it has.
    #   2. If it should and the existing lexical step has no prompt_name yet
    #      (pre-refactor data), backfill it to 'lexical_default'.
    for step in existing_steps:
        if step.step_kind != "lexical":
            continue
        if not with_lexical:
            workflow_repo.delete_step(step.id)
            print(f"  removed stale lexical step from workflow {wf.slug!r}")
        elif step.prompt_name is None:
            workflow_repo.update_step(step.id, prompt_name="lexical_default")
            print(f"  set prompt_name='lexical_default' on {wf.slug!r} lexical step")


def main():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    prompt_repo = PromptRepository(str(DB_PATH))
    workflow_repo = WorkflowRepository(str(DB_PATH))
    
    for name, body in PROMPT_SEED:
        existing = prompt_repo.active(name)
        if existing is not None:
            print(f"skip prompt {name} (version {existing.version} already present)")
            continue
        version = prompt_repo.save_version(name, body, author="seed")
        print(f"seeded prompt {name} v{version}")
    
    for name, body in SUMMARY_PROMPT_SEED:
        existing = prompt_repo.active(name)
        if existing is not None:
            print(f"skip prompt {name} (version {existing.version} already present)")
            continue
        version = prompt_repo.save_version(name, body, author="seed", category="summary")
        print(f"seeded prompt {name} v{version}")
    
    for slug, name, description, requires_source, prompt_name, with_lexical in WORKFLOW_SEED:
        wf = workflow_repo.get(slug)
        if wf is None:
            wf = workflow_repo.create(
                slug, name, description=description,
                requires_source=requires_source, locked=True,
            )
            print(f"seeded workflow {slug}")
        else:
            print(f"workflow {slug} present")
        _ensure_workflow_steps(workflow_repo, wf, prompt_name, with_lexical)


if __name__ == "__main__":
    main()
