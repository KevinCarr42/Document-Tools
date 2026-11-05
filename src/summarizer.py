from pathlib import Path

from src.helpers import chat_with, document_fingerprint, llm_log_context, task_model
from src.proofreader import read_docx_paragraphs
from src.repositories import PromptRepository

SUMMARY_CHUNK_CHAR_BUDGET = 100_000
MAX_ABSOLUTE_CHARS = 5_000_000
MAX_OUTPUT_TOKENS = 4_000

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "document_tools.db"


def _chunk_paragraphs(paragraphs):
    chunks = []
    current = []
    current_chars = 0
    
    for para in paragraphs:
        para_len = len(para)
        if current and current_chars + para_len > SUMMARY_CHUNK_CHAR_BUDGET:
            chunks.append(current)
            current = []
            current_chars = 0
        current.append(para)
        current_chars += para_len
    
    if current:
        chunks.append(current)
    if not chunks:
        chunks.append([])
    return chunks


def _resolve_prompt(prompt_repo, prompt_name):
    prompt = prompt_repo.active(prompt_name)
    if prompt is None:
        raise ValueError(f"prompt {prompt_name!r} not found (deleted or never seeded)")
    return prompt


def _build_refine_message(draft, section_text):
    return (
        "CURRENT DRAFT SUMMARY:\n"
        f"{draft}\n\n"
        "NEXT SECTION OF THE DOCUMENT:\n"
        f"{section_text}\n\n"
        "Update the draft summary ONLY if this section changes the document's key "
        "points or conclusions. Long documents often end in appendices and "
        "references that do not change the summary — in that case leave the draft "
        "unchanged. Keep the same length and style. Respond with ONLY the full "
        "summary paragraph, whether you changed it or not."
    )


def summarize_bytes(target_bytes, prompt_name, db_path=None, progress_callback=None,
                    model_name=None, model_mode=None):
    db_path = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
    if model_name is None:
        model_name = task_model("summary", db_path, model_mode)
    prompt_repo = PromptRepository(str(db_path))
    prompt = _resolve_prompt(prompt_repo, prompt_name)
    
    paragraphs = read_docx_paragraphs(target_bytes)
    total_chars = sum(len(p) for p in paragraphs)
    if total_chars == 0:
        raise ValueError("Document has no text to summarise.")
    if total_chars > MAX_ABSOLUTE_CHARS:
        raise ValueError(
            f"Document too large to summarise ({total_chars:,} chars; "
            f"limit {MAX_ABSOLUTE_CHARS:,})."
        )
    
    chunks = _chunk_paragraphs(paragraphs)
    total_chunks = len(chunks)
    step_log_fields = {
        "document": document_fingerprint(target_bytes),
        "step": "summary", "prompt": prompt_name, "chunks": total_chunks,
    }

    with llm_log_context(chunk=1, **step_log_fields):
        summary = chat_with(
            model_name,
            "\n".join(chunks[0]),
            system=prompt.body,
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
    if progress_callback is not None:
        progress_callback(1, total_chunks)

    # Walk the rest of the document so nothing is missed, refining the draft only
    # where a later section actually changes the conclusions.
    for chunk_idx in range(1, total_chunks):
        section_text = "\n".join(chunks[chunk_idx])
        with llm_log_context(chunk=chunk_idx + 1, **step_log_fields):
            summary = chat_with(
                model_name,
                _build_refine_message(summary, section_text),
                system=prompt.body,
                max_output_tokens=MAX_OUTPUT_TOKENS,
            )
        if progress_callback is not None:
            progress_callback(chunk_idx + 1, total_chunks)
    
    return summary.strip()
