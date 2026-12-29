"""LLM-driven proofreader for translated .docx documents.

Compares a target .docx against an optional source .docx and rewrites the target
to be a better translation. The pipeline is data-driven: a workflow (from the
SQLite store) names an ordered list of steps, each dispatched by `step_kind`.
"""

import argparse
import difflib
import io
import math
import os
import re
import sys
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from src.citation_tokens import rehydrate_citations
from src.doc_finalizer import finalize_document_bytes
from src.doc_localizer import localize_document_bytes
from src.formatting.report import translator
from src.helpers import (
    DEFAULT_MODEL,
    MODELS,
    NO_LLM,
    LLMTruncatedError,
    chat_with,
    document_fingerprint,
    llm_log_context,
    log_llm_event,
    task_model,
)
from src.lexical import (
    eliminate_satisfied,
    find_located_instances,
    target_satisfied,
)
from src.nlp import detect_language
from src.repositories import PromptRepository, WorkflowRepository
from src.translation_qa import (
    enforce_acronyms,
    format_catch_rate_report,
    measure_glossary_catch_rate,
    normalize_citation_punctuation,
    repair_document_bytes,
    restore_citations_from_source,
    unambiguous_acronym_map,
)

# Small chunks (~a page) so a content-filter false positive costs only that page
# rather than half the document, at the price of more LLM calls.
CHUNK_CHAR_BUDGET = 4_000
SOURCE_CHAR_BUDGET = 60_000
SOURCE_PAD_PARAGRAPHS = 5
MAX_ABSOLUTE_CHARS = 5_000_000
DEFAULT_MAX_ITERATIONS = 3
MAX_OUTPUT_TOKENS = 16_000

# DOCUMENT_TOOLS_DB moves the database, for example onto a Docker volume.
DEFAULT_DB_PATH = Path(os.getenv("DOCUMENT_TOOLS_DB") or Path(__file__).resolve().parent.parent / "data" / "document_tools.db")

_HYPERLINK = qn("w:hyperlink")
_FLD_SIMPLE = qn("w:fldSimple")
_FLD_CHAR = qn("w:fldChar")
_DRAWING = qn("w:drawing")
_RUN = qn("w:r")
_SDT = qn("w:sdt")
_T = qn("w:t")

# Tokenizable "islands": single child elements of a paragraph that we hand the
# model as opaque [[C#]] placeholders and restore verbatim — citations (Mendeley
# content controls), hyperlinks, and simple fields. The model edits the prose
# around them without ever seeing or altering the island itself (so a hyperlink's
# target and visible text are never touched — that stays a manual edit).
_ISLAND_TAGS = (_SDT, _HYPERLINK, _FLD_SIMPLE)

# Tells the model the [[C#]] placeholders are fixed objects it must reproduce
# verbatim. Appended to the prompt-step passes (the only passes whose text can
# contain placeholders — checklist passes only ever see simple paragraphs).
_PLACEHOLDER = re.compile(r"\[\[C(\d+)\]\]")
PLACEHOLDER_INSTRUCTION = (
    "Some lines contain placeholders like [[C1]] or [[C2]] that stand in for fixed "
    "objects (citations, hyperlinks, fields). Keep every placeholder exactly as "
    "written and in its original position; never translate, add, remove, renumber, "
    "or reorder them."
)

# Tells the model which language to explain its changes in, which is often not
# the language of the document it is correcting.
NOTES_LANGUAGES = {"en": "English", "fr": "Canadian French"}
NOTES_LANGUAGE_INSTRUCTION = (
    "Write every reason in the CHANGES list in {language}, whatever the language of the "
    "document. This applies to the reasons only: the corrected text stays in the language "
    "of the TARGET, the quoted phrases are copied exactly as they appear in the document, "
    "and the CHANGED and CHANGES headings and the format stay as specified."
)


def _message_suffix(notes_language):
    if notes_language is None:
        return PLACEHOLDER_INSTRUCTION
    language = NOTES_LANGUAGES[notes_language]
    return f"{PLACEHOLDER_INSTRUCTION}\n\n{NOTES_LANGUAGE_INSTRUCTION.format(language=language)}"


def _load_document(source):
    if isinstance(source, (bytes, bytearray)):
        source = io.BytesIO(source)
    return Document(source)


def read_docx_paragraphs(source):
    """Return paragraph text from a .docx, preserving order and empty paragraphs.

    Paragraphs that carry a citation content control (and nothing else complex)
    are returned with each citation rendered as a [[C#]] placeholder, so the
    model sees the citation's position. `source` may be a path, a file-like
    object, or bytes.
    """
    doc = _load_document(source)
    return [_render_paragraph(paragraph) for paragraph in doc.paragraphs]


def read_docx_paragraph_modes(source):
    """Return the rewrite mode ('simple' / 'complex' / 'sdt') of each body
    paragraph, index-aligned with read_docx_paragraphs. Used to decide which
    located glossary items have an LLM write-back path. `source` may be a path,
    a file-like object, or bytes."""
    doc = _load_document(source)
    return [_paragraph_mode(paragraph) for paragraph in doc.paragraphs]


def read_docx_table_cell_texts(source):
    """Return the rendered text of every paragraph inside every table cell.

    Table variables are stored as LaTeX but Word renders them as plain runs, so
    matching happens against this stripped cell text rather than the body.
    `source` may be a path, a file-like object, or bytes.
    """
    doc = _load_document(source)
    texts = []
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    if paragraph.text.strip():
                        texts.append(paragraph.text)
    return texts


def build_user_message(target_paragraphs, source_paragraphs=None):
    """Build the single-string user message for chat_with."""
    
    def render_block(label, paragraphs, prefix):
        lines = [label]
        for i, text in enumerate(paragraphs, start=1):
            single_line = text.replace("\n", " ").replace("\r", " ")
            lines.append(f"[{prefix}{i}] {single_line}")
        return "\n".join(lines)
    
    parts = []
    if source_paragraphs is not None:
        parts.append(render_block("SOURCE", source_paragraphs, "s"))
        parts.append("")
    parts.append(render_block("TARGET", target_paragraphs, ""))
    return "\n".join(parts)


def _one_line(text):
    return text.replace("\n", " ").replace("\r", " ")


def build_checklist_message(batch_indices, items_by_para, source_paragraphs,
                            target_paragraphs, source_lang):
    """Build the user message for one checklist batch.

    `batch_indices` is the list of global paragraph indices in the batch; the
    model sees them relabelled [1..n]. SOURCE and TARGET are index-aligned (the
    translation preserves structure), so each slot shows the same position in
    both documents. The CHECKLIST lists every located item in the batch with its
    local target label.
    """
    from src.lexical import format_checklist_item
    source_lines = ["SOURCE"]
    target_lines = ["TARGET"]
    checklist_lines = ["CHECKLIST"]
    for local_label, global_index in enumerate(batch_indices, start=1):
        source_lines.append(f"[s{local_label}] {_one_line(source_paragraphs[global_index])}")
        target_lines.append(f"[{local_label}] {_one_line(target_paragraphs[global_index])}")
        for instance in items_by_para[global_index]:
            checklist_lines.append(format_checklist_item(instance, local_label, source_lang))
    return (
            "\n".join(source_lines) + "\n\n"
            + "\n".join(target_lines) + "\n\n"
            + "\n".join(checklist_lines)
    )


_PARA_LINE_RE = re.compile(r"^\[(\d+)\]\s?(.*)$")


def parse_response(response, expected_paragraph_count):
    """Parse the model's CHANGED / CHANGES diff response.

    Returns:
        (changed_by_index: dict[int, str], changes: list[str])

    Indices in changed_by_index are 1-based. Raises ValueError on malformed
    output or out-of-range paragraph indices.
    """
    text = response.strip()
    if "CHANGED" not in text or "CHANGES" not in text:
        raise ValueError(
            "Response missing CHANGED or CHANGES section.\n--- raw response ---\n" + response
        )
    
    changed_part, _, changes_part = text.partition("CHANGES")
    changed_part = changed_part.split("CHANGED", 1)[1].strip()
    changes_part = changes_part.strip()
    
    changed_by_index = {}
    if not changed_part.upper().startswith("NONE"):
        for line in changed_part.splitlines():
            line = line.rstrip()
            if not line:
                continue
            match = _PARA_LINE_RE.match(line)
            if not match:
                continue
            idx = int(match.group(1))
            if idx < 1 or idx > expected_paragraph_count:
                raise ValueError(
                    f"CHANGED block references paragraph [{idx}] outside valid range "
                    f"1..{expected_paragraph_count}."
                )
            changed_by_index[idx] = match.group(2)
    
    if changes_part.upper().startswith("NONE"):
        changes = []
    else:
        changes = [line.strip() for line in changes_part.splitlines() if line.strip()]
    
    return changed_by_index, changes


_CHECKLIST_LINE_RE = re.compile(r"^\s*(?:[-*]\s*)?item\s+(\d+)\s*[:\-]\s*([A-Za-z]+)", re.IGNORECASE)


def parse_checklist_response(response, expected_paragraph_count):
    """Parse a checklist pass: a CHECKLIST section of per-item dispositions
    followed by the usual CHANGED / CHANGES sections.

    Returns (dispositions: dict[int, str], changed_by_index: dict[int, str],
    changes: list[str]). An item disposition means the model addressed that
    checklist item (fixed / confirmed / keep); the value is the raw word.
    """
    text = response.strip()
    dispositions = {}
    if "CHECKLIST" in text and "CHANGED" in text:
        checklist_part = text.split("CHECKLIST", 1)[1].split("CHANGED", 1)[0]
        for line in checklist_part.splitlines():
            match = _CHECKLIST_LINE_RE.match(line)
            if match:
                dispositions[int(match.group(1))] = match.group(2).lower()
    
    # The CHANGED/CHANGES grammar is shared with the prompt steps.
    diff_part = "CHANGED" + text.split("CHANGED", 1)[1] if "CHANGED" in text else text
    changed_by_index, changes = parse_response(diff_part, expected_paragraph_count)
    return dispositions, changed_by_index, changes


def _paragraph_is_complex(paragraph):
    """True if the paragraph has an embedded drawing or a complex (fldChar) field
    — content that cannot be tokenized as an island and rewritten around safely.
    Hyperlinks and simple fields are islands (see _ISLAND_TAGS), not complex."""
    p_elem = paragraph._p
    for child in p_elem:
        if child.tag == _RUN and child.find(f".//{_DRAWING}") is not None:
            return True
        if child.tag == _RUN and child.find(f".//{_FLD_CHAR}") is not None:
            return True
    return False


def _paragraph_mode(paragraph):
    """Classify a paragraph for rewriting: 'complex' (skip — drawing or complex
    field), 'sdt' (has tokenizable islands — citations, hyperlinks, simple fields
    — rewrite the prose around them), or 'simple' (plain rewrite)."""
    if _paragraph_is_complex(paragraph):
        return "complex"
    if any(child.tag in _ISLAND_TAGS for child in paragraph._p):
        return "sdt"
    return "simple"


def _paragraph_placeholder_text(p_elem):
    """Concatenate a paragraph's direct-run text in order, with each island
    (citation, hyperlink, or simple field) rendered as a [[C#]] placeholder so the
    model edits the surrounding prose without seeing or altering the island."""
    parts = []
    island_index = 0
    for child in p_elem:
        if child.tag == _RUN:
            parts.append("".join(t.text or "" for t in child.findall(_T)))
        elif child.tag in _ISLAND_TAGS:
            island_index += 1
            parts.append(f"[[C{island_index}]]")
    return "".join(parts)


def _render_paragraph(paragraph):
    # The text the LLM sees: a paragraph with islands (citations/hyperlinks/fields)
    # is rendered with [[C#]] placeholders, everything else as plain text. Shared
    # by the body and table-cell readers.
    if _paragraph_mode(paragraph) == "sdt":
        return _paragraph_placeholder_text(paragraph._p)
    return paragraph.text


def _iter_table_cell_paragraphs(doc):
    # Deterministic traversal of every paragraph in every table cell. Merged
    # cells yield the same paragraph more than once; the read sees the term at
    # several indices, all mapping to one cell, which keeps source/target
    # index-aligned. Write-back is last-writer-wins for the duplicated indices —
    # harmless when they resolve to the same text (the usual case, since they
    # carry identical source text).
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    yield paragraph


def read_docx_table_cell_paragraphs(source):
    """Ordered text of every table-cell paragraph (empties kept, so the index is
    stable for write-back), citations rendered as [[C#]] placeholders. The
    table-side analogue of read_docx_paragraphs. `source` may be a path, a
    file-like object, or bytes."""
    doc = _load_document(source)
    return [_render_paragraph(paragraph) for paragraph in _iter_table_cell_paragraphs(doc)]


def read_docx_table_cell_paragraph_modes(source):
    doc = _load_document(source)
    return [_paragraph_mode(paragraph) for paragraph in _iter_table_cell_paragraphs(doc)]


# Corrections are written back as a word-level diff against the existing text
# nodes, so every word the model left alone stays in its original run and keeps
# its italic/bold/sub/superscript formatting. Replaced or inserted words take
# the formatting of the run they land in. A replacement whose old text spanned
# differently formatted runs (e.g. "S" + subscript "MSY" rewritten as one word)
# cannot be split back faithfully, so it is reported for manual review.
_DIFF_TOKEN = re.compile(r"\w+|\s+|[^\w\s]")


def _run_format_key(run):
    properties = run.find(qn("w:rPr"))
    if properties is None:
        return b""
    return etree.tostring(properties)


def _diff_into_text_nodes(text_nodes, new_text):
    old_text = "".join(node.text or "" for node in text_nodes)
    owner = []
    for index, node in enumerate(text_nodes):
        owner.extend([index] * len(node.text or ""))
    format_keys = [_run_format_key(node.getparent()) for node in text_nodes]

    old_tokens = _DIFF_TOKEN.findall(old_text)
    new_tokens = _DIFF_TOKEN.findall(new_text)
    old_starts = [0]
    for token in old_tokens:
        old_starts.append(old_starts[-1] + len(token))

    pieces = [[] for _ in text_nodes]
    crossed = []
    matcher = difflib.SequenceMatcher(None, old_tokens, new_tokens, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        start, end = old_starts[i1], old_starts[i2]
        if tag == "equal":
            for position in range(start, end):
                pieces[owner[position]].append(old_text[position])
            continue
        inserted = "".join(new_tokens[j1:j2])
        if not inserted:
            continue
        if start < end:
            target = owner[start]
            spanned_formats = {format_keys[owner[position]] for position in range(start, end)}
            if len(spanned_formats) > 1:
                crossed.append((old_text[start:end], inserted))
        elif start > 0:
            target = owner[start - 1]
        elif old_text:
            target = owner[0]
        else:
            target = 0
        pieces[target].append(inserted)

    for node, parts in zip(text_nodes, pieces):
        node.text = "".join(parts)
        node.set(qn("xml:space"), "preserve")
    return crossed


def _rewrite_simple_paragraph(paragraph, new_text):
    """Replace the text of a simple paragraph, keeping unchanged words in their
    original runs so inline formatting survives. Returns the (old, new) edits that
    spanned differently formatted runs."""
    runs = paragraph.runs
    if not runs:
        paragraph.add_run(new_text)
        return []
    text_nodes = [node for run in runs for node in run._r.findall(_T)]
    if not text_nodes or "".join(node.text or "" for node in text_nodes) != paragraph.text:
        # Tabs and breaks live outside <w:t>, so the diff cannot line up; put the
        # text in the first run (whose setter renders them) and clear the rest.
        runs[0].text = new_text
        for run in runs[1:]:
            run.text = ""
        return []
    return _diff_into_text_nodes(text_nodes, new_text)


def _set_run_group_text(run_group, text):
    # Diff the text into the group's existing text nodes (see
    # _diff_into_text_nodes). A group with no <w:t> gets one in its first run.
    text_nodes = [node for run in run_group for node in run.findall(_T)]
    if text_nodes:
        return _diff_into_text_nodes(text_nodes, text)
    node = OxmlElement("w:t")
    node.set(qn("xml:space"), "preserve")
    node.text = text
    run_group[0].append(node)
    return []


def _rewrite_paragraph_with_sdts(p_elem, new_text):
    """Rewrite the manual text around fixed islands (citations, hyperlinks, simple
    fields), keeping each island in place. Returns None (caller skips, leaving the
    original paragraph untouched) if the placeholders did not round-trip, else the
    (old, new) edits that spanned differently formatted runs."""
    island_count = sum(1 for child in p_elem if child.tag in _ISLAND_TAGS)
    parts = _PLACEHOLDER.split(new_text)
    segments = parts[0::2]
    numbers = parts[1::2]
    if numbers != [str(i + 1) for i in range(island_count)]:
        return None
    
    # Manual runs grouped by the island boundaries: group[0] precedes the first
    # island, group[1] sits between the first and second, and so on.
    groups = [[]]
    for child in p_elem:
        if child.tag in _ISLAND_TAGS:
            groups.append([])
        elif child.tag == _RUN:
            groups[-1].append(child)
    if len(groups) != len(segments):
        return None
    # No run to hold non-empty text (model added text where there was none) —
    # refuse rather than guess a position. Checked up front so a refusal leaves
    # the paragraph untouched.
    for run_group, segment in zip(groups, segments):
        if not run_group and segment.strip():
            return None

    crossed = []
    for run_group, segment in zip(groups, segments):
        if run_group:
            crossed += _set_run_group_text(run_group, segment)
    return crossed


def _apply_paragraph_corrections(paragraphs, corrected_paragraphs, warnings, location, translate):
    # Shared rewrite loop for an index-aligned list of paragraphs (body or table
    # cells). `location` is the text key of the place named in skip warnings.
    for i, (paragraph, new_text) in enumerate(zip(paragraphs, corrected_paragraphs), start=1):
        mode = _paragraph_mode(paragraph)
        place = f"{translate(location)} {i}"
        if mode == "complex":
            if new_text != paragraph.text:
                warnings.append(translate("proofread.log.skipped_complex", place=place, text=new_text))
            continue
        if mode == "sdt":
            if new_text == _paragraph_placeholder_text(paragraph._p):
                continue
            crossed = _rewrite_paragraph_with_sdts(paragraph._p, new_text)
            if crossed is None:
                warnings.append(translate("proofread.log.skipped_placeholders", place=place, text=new_text))
                continue
        else:
            if new_text == paragraph.text:
                continue
            crossed = _rewrite_simple_paragraph(paragraph, new_text)
        for old_text, replacement in crossed:
            warnings.append(translate("proofread.log.crossed_formatting", place=place, old=old_text, new=replacement))


def apply_corrections(source, corrected_paragraphs, output, translate=translator("en")):
    """Open the source docx, apply corrections, write to output.

    `source` and `output` may be a path or file-like object. Returns a list of
    warning strings for paragraphs we refused to rewrite.
    """
    doc = _load_document(source)
    warnings = []
    
    paragraphs = doc.paragraphs
    if len(paragraphs) != len(corrected_paragraphs):
        raise ValueError(
            f"Corrected paragraph count {len(corrected_paragraphs)} does not match "
            f"document paragraph count {len(paragraphs)}."
        )
    
    _apply_paragraph_corrections(paragraphs, corrected_paragraphs, warnings, "proofread.log.paragraph", translate)
    doc.save(output)
    return warnings


def apply_table_cell_corrections(source, corrected_cell_paragraphs, translate=translator("en")):
    """Write corrected text back into table-cell paragraphs, index-aligned with
    read_docx_table_cell_paragraphs. Returns (docx_bytes, warnings)."""
    doc = _load_document(source)
    warnings = []
    
    paragraphs = list(_iter_table_cell_paragraphs(doc))
    if len(paragraphs) != len(corrected_cell_paragraphs):
        raise ValueError(
            f"Corrected table-cell paragraph count {len(corrected_cell_paragraphs)} does not "
            f"match document table-cell paragraph count {len(paragraphs)}."
        )
    
    _apply_paragraph_corrections(
        paragraphs, corrected_cell_paragraphs, warnings, "proofread.log.table_paragraph", translate,
    )
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue(), warnings


def _render_changes_text(iteration_blocks, warnings, translate=translator("en")):
    lines = []
    any_changes = False
    for header, changes in iteration_blocks:
        lines.append(f"=== {header} ===")
        if not changes:
            lines.append("NONE")
        else:
            any_changes = True
            for j, change in enumerate(changes, start=1):
                lines.append(f"{j}. {change}")
        lines.append("")
    
    if warnings:
        lines.append(f"=== {translate('proofread.log.warnings')} ===")
        for warning in warnings:
            lines.append(f"- {warning}")
        lines.append("")
    
    if not any_changes and not warnings:
        return translate("proofread.log.no_changes") + "\n"
    
    return "\n".join(lines).rstrip() + "\n"


def _total_chars(target_paragraphs, source_paragraphs):
    total = sum(len(p) for p in target_paragraphs)
    if source_paragraphs is not None:
        total += sum(len(p) for p in source_paragraphs)
    return total


def _chunk_target_paragraphs(target_paragraphs):
    chunks = []
    current = []
    current_chars = 0
    start_idx = 0
    
    for i, para in enumerate(target_paragraphs):
        para_len = len(para)
        if current and current_chars + para_len > CHUNK_CHAR_BUDGET:
            chunks.append((start_idx, current))
            current = []
            current_chars = 0
            start_idx = i
        current.append(para)
        current_chars += para_len
    
    if current:
        chunks.append((start_idx, current))
    
    if not chunks:
        chunks.append((0, list(target_paragraphs)))
    
    return chunks


def _slice_source_for_chunk(source_paragraphs, target_start, target_end, target_total):
    if source_paragraphs is None:
        return None
    m = len(source_paragraphs)
    if m == 0 or target_total == 0:
        return list(source_paragraphs)
    
    anchor_start = target_start * m / target_total
    anchor_end = target_end * m / target_total
    s_start = max(0, math.floor(anchor_start) - SOURCE_PAD_PARAGRAPHS)
    s_end = min(m, math.ceil(anchor_end) + SOURCE_PAD_PARAGRAPHS)
    
    while (s_end - s_start) > 1 and sum(len(p) for p in source_paragraphs[s_start:s_end]) > SOURCE_CHAR_BUDGET:
        left_pad = anchor_start - s_start
        right_pad = s_end - anchor_end
        if right_pad >= left_pad:
            s_end -= 1
        else:
            s_start += 1
    
    return source_paragraphs[s_start:s_end]


def _rewrite_change_lines_global(changes, global_offset):
    if global_offset == 0:
        return list(changes)
    
    rewritten = []
    for line in changes:
        match = re.search(r"\[(\d+)\]", line)
        if not match:
            rewritten.append(line)
            continue
        local_idx = int(match.group(1))
        global_idx = local_idx + global_offset
        rewritten.append(line.replace(f"[{local_idx}]", f"[{global_idx}]", 1))
    return rewritten


def _safe_chat(user_msg, system_prompt, model_name=DEFAULT_MODEL):
    # Returns None when Azure's content filter blocks the call so the caller can
    # skip just this segment; other truncation (e.g. output too long) propagates.
    try:
        return chat_with(model_name, user_msg, system=system_prompt, max_output_tokens=MAX_OUTPUT_TOKENS)
    except LLMTruncatedError as error:
        if error.reason == "content_filter":
            return None
        raise


def _proofread_chunk(chunk_paragraphs, source_slice, system_prompt, max_iterations,
                     user_msg_suffix=None, model_name=DEFAULT_MODEL, on_pass=None):
    current = list(chunk_paragraphs)
    changes_per_iteration = []
    previous_changes = None
    filtered = False
    
    for iteration in range(1, max_iterations + 1):
        user_msg = build_user_message(current, source_slice)
        if user_msg_suffix:
            user_msg = user_msg + "\n\n" + user_msg_suffix
        with llm_log_context(iteration=iteration):
            response = _safe_chat(user_msg, system_prompt, model_name)
        if response is None:
            # Content-filtered: keep any earlier iterations' edits and stop,
            # rather than aborting the whole document.
            filtered = True
            break
        try:
            changed, changes = parse_response(response, expected_paragraph_count=len(current))
        except ValueError:
            log_llm_event("parse_failure", iteration=iteration)
            raise
        
        if not changed:
            break
        
        oscillating = previous_changes is not None and changes == previous_changes
        for idx, new_text in changed.items():
            current[idx - 1] = new_text
        changes_per_iteration.append(changes)
        previous_changes = changes
        if oscillating:
            break
        if on_pass is not None and iteration < max_iterations:
            on_pass(iteration)
    
    return current, changes_per_iteration, filtered


def _resolve_prompt(prompt_repo, prompt_name):
    prompt = prompt_repo.active(prompt_name)
    if prompt is None:
        raise ValueError(
            f"prompt {prompt_name!r} not found (deleted or never seeded)"
        )
    return prompt


def _run_chunked_pass(state, prompt_body, label, max_iterations,
                      progress_callback, user_msg_suffix=None):
    chunks = _chunk_target_paragraphs(state["paragraphs"])
    total_chunks = len(chunks)
    # Counted in passes, so a short document's bar moves too. A chunk that needs
    # fewer passes jumps ahead when it is done.
    total_passes = total_chunks * max_iterations
    if progress_callback is not None:
        progress_callback(0, total_passes)
    
    for chunk_idx, (global_start, chunk_paragraphs) in enumerate(chunks):
        chunk_end = global_start + len(chunk_paragraphs)
        source_slice = _slice_source_for_chunk(
            state["source_paragraphs"], global_start, chunk_end,
            len(state["paragraphs"]),
        )
        on_pass = None
        if progress_callback is not None:
            on_pass = lambda done, earlier=chunk_idx * max_iterations: progress_callback(earlier + done, total_passes)
        with llm_log_context(chunk=chunk_idx + 1, chunks=total_chunks):
            updated_chunk, chunk_changes_per_iter, filtered = _proofread_chunk(
                chunk_paragraphs, source_slice, prompt_body, max_iterations,
                user_msg_suffix=user_msg_suffix, model_name=state["models"]["prompt"],
                on_pass=on_pass,
            )
        for k, new_text in enumerate(updated_chunk):
            state["paragraphs"][global_start + k] = new_text
        
        if filtered:
            state["warnings"].append(state["translate"](
                "proofread.log.filtered", first=global_start + 1, last=chunk_end, step=label,
            ))
        
        for iter_idx, changes in enumerate(chunk_changes_per_iter, start=1):
            global_changes = _rewrite_change_lines_global(changes, global_start)
            if total_chunks == 1:
                header = state["translate"]("proofread.log.pass", step=label, number=iter_idx)
            else:
                header = state["translate"](
                    "proofread.log.pass_in_part", step=label, part=chunk_idx + 1, parts=total_chunks, number=iter_idx,
                )
            state["iteration_blocks"].append((header, global_changes))
        
        if progress_callback is not None:
            progress_callback((chunk_idx + 1) * max_iterations, total_passes)


def _handle_prompt_step(state, step, prompt_repo, max_iterations, progress_callback):
    prompt = _resolve_prompt(prompt_repo, step.prompt_name)
    _run_chunked_pass(
        state, prompt.body, step.prompt_name, max_iterations, progress_callback,
        user_msg_suffix=_message_suffix(state["notes_language"]),
    )


def _batch_checklist_paragraphs(paragraph_indices, paragraphs):
    # Group the (sparse, sorted) paragraph indices that carry checklist items
    # into batches under the chunk budget, so the model only ever reads the
    # paragraphs it has work in — never the whole document.
    batches = []
    current = []
    current_chars = 0
    for index in paragraph_indices:
        para_len = len(paragraphs[index])
        if current and current_chars + para_len > CHUNK_CHAR_BUDGET:
            batches.append(current)
            current = []
            current_chars = 0
        current.append(index)
        current_chars += para_len
    if current:
        batches.append(current)
    return batches


# The glossary checklist's two tracks: their name in the usage log -> its text key.
CHECKLIST_TRACKS = {
    "lexical checklist": "proofread.log.checklist",
    "table checklist": "proofread.log.table_checklist",
}


def _run_checklist_pass(state, prompt_body, items, source_lang, iteration_number,
                        source_texts, target_texts, label, on_batch=None):
    # One sweep over the pending checklist items: batch them by paragraph, ask
    # the model to fix/confirm/keep each, apply edits to target_texts, and report
    # which items it addressed. `source_texts`/`target_texts` are the index-aligned
    # arrays (body paragraphs or table-cell paragraphs); `label` names the track
    # in warnings/change headers. Returns the set of item_ids dispositioned.
    items_by_para = {}
    for instance in items:
        items_by_para.setdefault(instance.paragraph_index, []).append(instance)
    batches = _batch_checklist_paragraphs(sorted(items_by_para), target_texts)
    
    dispositioned = set()
    for batch_number, batch in enumerate(batches, start=1):
        if on_batch is not None:
            on_batch(batch_number - 1, len(batches))
        user_msg = build_checklist_message(
            batch, items_by_para, source_texts, target_texts, source_lang,
        )
        batch_log_fields = {
            "track": label, "iteration": iteration_number,
            "chunk": batch_number, "chunks": len(batches),
        }
        with llm_log_context(**batch_log_fields):
            response = _safe_chat(user_msg, prompt_body, state["models"]["lexical"])
        if response is None:
            first, last = batch[0] + 1, batch[-1] + 1
            state["warnings"].append(state["translate"](
                "proofread.log.checklist_filtered", step=state["translate"](CHECKLIST_TRACKS[label]), first=first, last=last,
            ))
            continue
        if not _record_checklist_batch(state, batch, items_by_para, response,
                                       iteration_number, dispositioned,
                                       target_texts, label):
            log_llm_event("parse_failure", **batch_log_fields)
            first, last = batch[0] + 1, batch[-1] + 1
            state["warnings"].append(state["translate"](
                "proofread.log.checklist_unread", step=state["translate"](CHECKLIST_TRACKS[label]), first=first, last=last,
            ))
    return dispositioned


def _record_checklist_batch(state, batch, items_by_para, response,
                            iteration_number, dispositioned, target_texts, label):
    # A malformed diff makes this a skippable batch rather than a whole-run
    # abort (the document is token-expensive to reproduce).
    if "CHANGED" not in response or "CHANGES" not in response:
        return False
    local_to_global = {local: global_index for local, global_index in enumerate(batch, start=1)}
    dispositions, changed, changes = parse_checklist_response(
        response, expected_paragraph_count=len(batch),
    )
    for local_index, new_text in changed.items():
        target_texts[local_to_global[local_index]] = new_text
    valid_ids = {instance.item_id for index in batch for instance in items_by_para[index]}
    dispositioned |= {item_id for item_id in dispositions if item_id in valid_ids}
    global_changes = _remap_checklist_change_lines(changes, local_to_global)
    if global_changes:
        step = state["translate"](CHECKLIST_TRACKS[label])
        state["iteration_blocks"].append(
            (state["translate"]("proofread.log.pass", step=step, number=iteration_number), global_changes)
        )
    return True


def _remap_checklist_change_lines(changes, local_to_global):
    remapped = []
    for line in changes:
        match = re.search(r"\[(\d+)\]", line)
        if not match:
            remapped.append(line)
            continue
        local_index = int(match.group(1))
        global_index = local_to_global.get(local_index, local_index)
        remapped.append(line.replace(f"[{local_index}]", f"[{global_index + 1}]", 1))
    return remapped


def _lexical_track(state, prompt_body, located, source_texts, target_texts,
                   modes, source_lang, max_iterations, progress_callback, label):
    # Run the located-instance checklist over one index-aligned track (body or
    # table cells). Edits target_texts in place; returns the unresolved instances.
    # Only simple paragraphs have an LLM write-back path; sdt/complex (and any
    # index past the modes list) go straight to manual review.
    pending, _checked = eliminate_satisfied(located, target_texts)
    editable = []
    manual = []
    for instance in pending:
        index = instance.paragraph_index
        mode = modes[index] if index < len(modes) else "complex"
        (editable if mode == "simple" else manual).append(instance)
    
    resolved = set()
    for iteration in range(1, max_iterations + 1):
        editable = [
            instance for instance in editable
            if instance.item_id not in resolved
               and not target_satisfied(instance.hit, target_texts[instance.paragraph_index])
        ]
        if not editable:
            break
        before = {instance.item_id for instance in editable}
        on_batch = None
        if progress_callback is not None:
            on_batch = lambda done, total, earlier=iteration - 1: progress_callback(
                earlier * total + done, max_iterations * total,
            )
        resolved |= _run_checklist_pass(
            state, prompt_body, editable, source_lang, iteration,
            source_texts, target_texts, label, on_batch=on_batch,
        )
        if progress_callback is not None:
            progress_callback(iteration, max_iterations)
        still_open = {
            instance.item_id for instance in editable
            if instance.item_id not in resolved
               and not target_satisfied(instance.hit, target_texts[instance.paragraph_index])
        }
        if still_open == before:
            # No progress this round — stop rather than spin on legitimate keeps.
            break
    
    return manual + [
        instance for instance in editable
        if instance.item_id not in resolved
           and not target_satisfied(instance.hit, target_texts[instance.paragraph_index])
    ]


def _handle_lexical_step(state, step, prompt_repo, max_iterations, progress_callback):
    # Glossary-as-checklist: every instance of a glossary term is located in the
    # source by paragraph index; the same index in the target is checked
    # procedurally, and only the survivors are routed to the LLM, which fixes,
    # confirms, or keeps each one. Items still open at the end go to manual
    # review. Acronyms ride along here too (most are already deterministically
    # enforced, so they fall out in elimination; only run-split survivors remain).
    # Two tracks share the machinery: the body paragraphs and the table cells.
    if state["source_paragraphs"] is None:
        return
    source_lang = detect_language("\n".join(state["source_paragraphs"]))
    if source_lang is None:
        return
    prompt = _resolve_prompt(prompt_repo, step.prompt_name)
    unresolved = []
    
    body_located = find_located_instances(
        state["source_paragraphs"], source_lang, state["db_path"],
    )
    if body_located:
        # The whole scheme rests on source/target sharing structure: item N's
        # source position maps to target position N. If the counts diverge
        # (different engine, manual edits), that index map is untrustworthy, so
        # every located item goes to manual review with its source location.
        if len(state["source_paragraphs"]) != len(state["paragraphs"]):
            state["warnings"].append(state["translate"]("proofread.log.counts_differ"))
            unresolved += list(body_located)
        else:
            unresolved += _lexical_track(
                state, prompt.body, body_located, state["source_paragraphs"],
                state["paragraphs"], state["target_modes"], source_lang,
                max_iterations, progress_callback, "lexical checklist",
            )
    
    # Table-cell track: glossary terms inside table cells (a region the body pass
    # never reaches). Acronyms there are already enforced deterministically; this
    # routes the surviving context-sensitive terms to the LLM and writes them back.
    source_cells = read_docx_table_cell_paragraphs(state["source_bytes"]) if state.get("source_bytes") else []
    table_located = find_located_instances(source_cells, source_lang, state["db_path"]) if source_cells else []
    if table_located:
        target_cells = read_docx_table_cell_paragraphs(state["target_bytes"])
        if len(source_cells) != len(target_cells):
            state["warnings"].append(state["translate"]("proofread.log.table_counts_differ"))
            unresolved += list(table_located)
        else:
            cell_modes = read_docx_table_cell_paragraph_modes(state["target_bytes"])
            unresolved += _lexical_track(
                state, prompt.body, table_located, source_cells, target_cells,
                cell_modes, source_lang, max_iterations, None, "table checklist",
            )
            state["table_cell_corrections"] = target_cells
    
    state["checklist_unresolved"] = unresolved


def _step_models(model_name, workflow, db_path, model_mode=None):
    # An explicit model_name (CLI --model, case-bank runs) drives every step;
    # otherwise each step uses its task's model from Settings > Models, in
    # model_mode ("fast" or "high") or each task's default mode. Prompt
    # passes are split by whether the workflow compares against a source.
    if model_name is not None:
        return {"prompt": model_name, "lexical": model_name}
    return {
        "prompt": task_model(prompt_task_for(workflow), db_path, model_mode),
        "lexical": task_model("lexical_checklist", db_path, model_mode),
    }


def prompt_task_for(workflow):
    if workflow.requires_source:
        return "proofread_translation"
    return "proofread_target_only"


# Each step reports its own progress; this places it within the whole run, so
# the bar doesn't start over at every step.
def _step_progress(progress_callback, step_index, step_count):
    if progress_callback is None:
        return None
    return lambda done, total: progress_callback(step_index * total + done, step_count * total)


STEP_HANDLERS = {
    "prompt": _handle_prompt_step,
    "lexical": _handle_lexical_step,
}


def proofread_bytes(
        target_bytes,
        workflow_slug,
        source_bytes=None,
        max_iterations=DEFAULT_MAX_ITERATIONS,
        progress_callback=None,
        db_path=None,
        citation_backup=None,
        model_name=None,
        model_mode=None,
        notes_language=None,
):
    """Proofread target_bytes through the named workflow.

    `citation_backup` is the sidecar produced when the source was flattened to
    [[N]] tokens before translation; when given, citations are rehydrated from it
    (relocation-proof) instead of restored in place from `source_bytes`.

    `notes_language` ("en" or "fr") is the language of the change log and of the
    model's reasons in it. When omitted, the log is in English and the model is
    not told which language to use.

    Returns (corrected_docx_bytes, changes_text).
    """
    db_path = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
    workflow_repo = WorkflowRepository(str(db_path))
    prompt_repo = PromptRepository(str(db_path))
    document_id = document_fingerprint(target_bytes)
    if model_name is not None and model_name != NO_LLM and model_name not in MODELS:
        raise ValueError(f"unknown model {model_name!r}")
    translate = translator(notes_language or "en")

    workflow = workflow_repo.get(workflow_slug)
    if workflow is None or workflow.deleted_at is not None:
        raise ValueError(f"workflow {workflow_slug!r} not found")
    if workflow.requires_source and source_bytes is None:
        raise ValueError(
            f"workflow {workflow_slug!r} requires a source document"
        )
    
    # Azure's translation step injects whitespace into Mendeley citation runs
    # (a leading newline + indent, a trailing newline) and leaves stray double
    # spaces. Repair that procedurally before reading and rewriting, so the final
    # document is clean regardless of which engine produced the translation.
    target_bytes, _ = repair_document_bytes(target_bytes)
    
    # Restore each citation. Preferred path: the source was flattened to [[N]]
    # tokens before translation, so rehydrate from the backup — the NMT cannot
    # relocate a bracketed integer, and the citation text is regenerated from the
    # authoritative source rather than read back from the (mistranslated) target.
    # Fallback (no backup): restore in place from the source SDTs, matched by id.
    citation_recovery = None
    if citation_backup is not None:
        target_bytes, citation_recovery = rehydrate_citations(
            target_bytes, citation_backup, db_path=db_path
        )
    elif source_bytes is not None:
        target_bytes, _ = restore_citations_from_source(target_bytes, source_bytes, db_path=db_path)
    
    # Translation engines absorb wrapping brackets/punctuation into the citation
    # SDT, which the LLM passes below cannot see (the citation is an opaque
    # placeholder). Move that edge punctuation back into the surrounding prose so
    # what the model sees is balanced and it has no unbalanced bracket to "fix".
    target_bytes, _ = normalize_citation_punctuation(target_bytes)
    
    source_paragraphs = read_docx_paragraphs(source_bytes) if source_bytes else None
    
    # Deterministic enforcement of unambiguous glossary acronyms (DFO -> MPO, ...)
    # across body, tables, references and headers/footers — the regions the LLM
    # passes below never touch. Acronyms split across formatting runs cannot be
    # reached node-by-node; those survivors fall out of the lexical checklist's
    # deterministic elimination and get routed to the LLM there. The direction
    # follows the source language (the term searched for in the target); without
    # a source we infer it by inverting the detected target language.
    if source_paragraphs is not None:
        acronym_lang = detect_language("\n".join(source_paragraphs))
    else:
        target_lang = detect_language("\n".join(read_docx_paragraphs(target_bytes)))
        acronym_lang = {"fr": "en", "en": "fr"}.get(target_lang)
    acronym_map = unambiguous_acronym_map(str(db_path), acronym_lang)
    if acronym_map:
        target_bytes, _ = enforce_acronyms(target_bytes, acronym_map)
    
    target_paragraphs = read_docx_paragraphs(target_bytes)
    target_modes = read_docx_paragraph_modes(target_bytes)
    
    total = _total_chars(target_paragraphs, source_paragraphs)
    if total > MAX_ABSOLUTE_CHARS:
        raise ValueError(
            f"Document too large to proofread ({total:,} chars; "
            f"limit {MAX_ABSOLUTE_CHARS:,})."
        )
    
    steps = workflow_repo.steps(workflow.id)
    if not steps:
        raise ValueError(f"workflow {workflow_slug!r} has no steps")
    
    # Lexical enforcement must be the terminal pass — any later prompt step
    # will happily un-correct the glossary-enforced terms.
    seen_lexical = False
    for s in steps:
        if s.step_kind == "lexical":
            seen_lexical = True
        elif seen_lexical:
            raise ValueError(
                f"workflow {workflow_slug!r}: step_kind={s.step_kind!r} at "
                f"order_index={s.order_index} appears after a lexical step; "
                "lexical must be last"
            )
    
    state = {
        "paragraphs": list(target_paragraphs),
        "source_paragraphs": source_paragraphs,
        "target_modes": target_modes,
        "iteration_blocks": [],
        "warnings": [],
        "db_path": str(db_path),
        "checklist_unresolved": [],
        # The lexical step's table-cell track needs the docx bytes to locate
        # cell terms (source) and write corrections back (target).
        "source_bytes": source_bytes,
        "target_bytes": target_bytes,
        "table_cell_corrections": None,
        "models": _step_models(model_name, workflow, db_path, model_mode),
        "notes_language": notes_language,
        "translate": translate,
    }

    for step_index, step in enumerate(steps):
        handler = STEP_HANDLERS.get(step.step_kind)
        if handler is None:
            raise ValueError(f"unknown step_kind {step.step_kind!r}")
        # Every step handler is LLM-driven, so the no-LLM baseline skips them all
        # and the output reflects only the deterministic passes around them.
        if model_name == NO_LLM:
            continue
        step_log_fields = {
            "document": document_id, "workflow": workflow_slug,
            "step": step.step_kind, "prompt": step.prompt_name,
        }
        with llm_log_context(**step_log_fields):
            handler(
                state, step, prompt_repo, max_iterations,
                _step_progress(progress_callback, step_index, len(steps)),
            )
    
    output_buffer = io.BytesIO()
    warnings = state["warnings"] + apply_corrections(
        target_bytes, state["paragraphs"], output_buffer, translate,
    )
    result_bytes = output_buffer.getvalue()
    
    # Write back any table-cell corrections the lexical step produced (the body
    # apply above only touches doc.paragraphs).
    if state["table_cell_corrections"] is not None:
        result_bytes, table_warnings = apply_table_cell_corrections(
            result_bytes, state["table_cell_corrections"], translate,
        )
        warnings += table_warnings
    
    # Re-run the deterministic acronym enforcement on the final document so any
    # acronym an LLM pass reintroduced (or that it just fixed across runs, now
    # collapsed into one) is corrected — this keeps the "applied every time"
    # guarantee as the terminal word.
    if acronym_map:
        result_bytes, _ = enforce_acronyms(result_bytes, acronym_map)
    
    # Deterministic finishing passes the LLM does not handle: French/English
    # punctuation + number localization (NBSP before ; : ? !, % spacing), then
    # pin the proofing language and flag fields (TOC, cross-refs) to refresh.
    target_lang = detect_language("\n".join(state["paragraphs"]))
    if target_lang in ("en", "fr"):
        result_bytes, _ = localize_document_bytes(result_bytes, target_lang)
    result_bytes, _ = finalize_document_bytes(result_bytes)
    
    changes_text = _render_changes_text(state["iteration_blocks"], warnings, translate)
    if citation_recovery is not None:
        changes_text += _citation_recovery_section(citation_recovery, citation_backup, translate)
    if source_bytes is not None:
        changes_text += _manual_review_section(
            source_bytes, result_bytes, db_path, state["checklist_unresolved"], translate,
        )
    return result_bytes, changes_text


def _citation_recovery_section(summary, backup, translate):
    # Tokens that did not survive translation cleanly are listed for manual
    # placement — never guessed. The citation text + surrounding context is given
    # so the reviewer can find where each belongs.
    lost = summary.get("lost_ids", [])
    ambiguous = summary.get("ambiguous_ids", [])
    if not lost and not ambiguous:
        return ""
    by_n = {record["n"]: record for record in (backup or [])}
    lines = [
        f"\n\n=== {translate('proofread.log.citations')} ===\n",
        translate("proofread.log.citations_intro", recovered=summary["recovered"], total=summary["total"]),
        "",
    ]
    dropped_label = translate("proofread.log.citation_dropped")
    ambiguous_label = translate("proofread.log.citation_ambiguous")
    for n, reason in [(i, dropped_label) for i in lost] + [(i, ambiguous_label) for i in ambiguous]:
        record = by_n.get(n, {})
        text = record.get("rendered_text") or record.get("citeproc_text") or "?"
        context = (record.get("context_before", "") + " […] " + record.get("context_after", "")).strip()
        lines.append("  " + translate("proofread.log.citation_near", reason=reason, text=text, context=context))
    return "\n".join(lines) + "\n"


def _format_checklist_unresolved(unresolved, translate=translator("en")):
    if not unresolved:
        return ""
    lines = [
        translate("proofread.log.unverified"),
        "",
    ]
    for instance in sorted(unresolved, key=lambda i: i.paragraph_index):
        hit = instance.hit
        lines.append(
            f"  ¶{instance.paragraph_index + 1} [{hit.category}] "
            f'"{hit.source_term}" -> "{hit.target_term}"  {instance.source_snippet}'
        )
    return "\n".join(lines) + "\n\n"


def _manual_review_section(source_bytes, result_bytes, db_path, checklist_unresolved, translate):
    heading = f"\n\n=== {translate('proofread.log.manual_review')} ===\n\n"
    # Best-effort glossary catch-rate appended to the changes report. Never let a
    # reporting failure discard the (already-produced, token-expensive) document.
    try:
        result = measure_glossary_catch_rate(source_bytes, result_bytes, db_path=str(db_path))
    except Exception as error:
        return heading + translate("proofread.log.catch_rate_unavailable", error=error) + "\n"
    return (
            heading
            + _format_checklist_unresolved(checklist_unresolved, translate)
            + translate("proofread.log.review_list") + "\n\n"
            + format_catch_rate_report(result, translate)
    )


# ---- Refinement ----

# A refinement re-runs one reviewer instruction over only the paragraphs it
# concerns: those containing a "quoted" term from the instruction, or those the
# reviewer names by their [N] number from the change log.
REFINE_MAX_ITERATIONS = 2

_QUOTED_TERM = re.compile(r'"([^"]+)"|“([^”]+)”|«([^»]+)»')
_PARAGRAPH_RANGE = re.compile(r"^¶?\s*(\d+)(?:\s*[-–]\s*¶?\s*(\d+))?$")

REFINE_INSTRUCTION_HEADER = (
    "ADDITIONAL INSTRUCTION FROM THE REVIEWER. These paragraphs have already been "
    "proofread; apply the instruction below and change nothing else unless it is "
    "clearly wrong. Where the instruction conflicts with the guidance above, the "
    "instruction wins."
)


def instruction_terms(instruction):
    terms = []
    for match in _QUOTED_TERM.finditer(instruction):
        term = next(group for group in match.groups() if group is not None).strip()
        if term and term not in terms:
            terms.append(term)
    return terms


def parse_paragraph_numbers(text, paragraph_count):
    # "12, 40-45" -> sorted 0-based indices. Raises ValueError on anything that
    # is not a number or range, or that falls outside the document.
    indices = set()
    for part in re.split(r"[,;]", text):
        part = part.strip()
        if not part:
            continue
        match = _PARAGRAPH_RANGE.match(part)
        if match is None:
            raise ValueError(f"not a paragraph number or range: {part!r}")
        first = int(match.group(1))
        last = int(match.group(2) or first)
        if first > last:
            first, last = last, first
        if first < 1 or last > paragraph_count:
            raise ValueError(f"paragraph {part} is outside 1..{paragraph_count}")
        indices.update(range(first - 1, last))
    return sorted(indices)


def format_paragraph_numbers(indices):
    # Sorted 0-based indices -> "3, 7, 12-15" (1-based, consecutive runs joined).
    runs = []
    for index in sorted(set(indices)):
        if runs and index == runs[-1][1] + 1:
            runs[-1][1] = index
        else:
            runs.append([index, index])
    return ", ".join(
        str(first + 1) if first == last else f"{first + 1}-{last + 1}"
        for first, last in runs
    )


def select_refinement_paragraphs(target_paragraphs, source_paragraphs, terms):
    # A paragraph concerns the instruction when a quoted term appears in it, or in
    # the source paragraph at the same position (the translation keeps the
    # source's structure, but only when the paragraph counts agree).
    lowered_terms = [term.lower() for term in terms]
    aligned = source_paragraphs is not None and len(source_paragraphs) == len(target_paragraphs)
    selected = []
    for index, text in enumerate(target_paragraphs):
        if aligned:
            text = text + "\n" + source_paragraphs[index]
        lowered_text = text.lower()
        if any(term in lowered_text for term in lowered_terms):
            selected.append(index)
    return selected


def _glossary_regressions(source_paragraphs, before, after, db_path, translate):
    # A refinement can undo an earlier glossary correction. Flag each glossary
    # term that was in place in a refined paragraph before and is gone after.
    changed = {index for index, text in enumerate(after) if text != before[index]}
    if not changed:
        return []
    source_lang = detect_language("\n".join(source_paragraphs))
    if source_lang is None:
        return []
    changed_sources = [text if index in changed else "" for index, text in enumerate(source_paragraphs)]
    warnings = []
    for instance in find_located_instances(changed_sources, source_lang, str(db_path)):
        index = instance.paragraph_index
        hit = instance.hit
        if target_satisfied(hit, before[index]) and not target_satisfied(hit, after[index]):
            place = f"{translate('proofread.log.paragraph')} {index + 1}"
            warnings.append(translate(
                "proofread.log.term_removed", place=place, target=hit.target_term, source=hit.source_term,
            ))
    return warnings


def _refinement_header(instruction, paragraph_indices, model_name, translate):
    return (
        f"=== {translate('proofread.log.refinement')} ===\n"
        + translate(
            "proofread.log.refinement_details", instruction=_one_line(instruction.strip()),
            paragraphs=format_paragraph_numbers(paragraph_indices), model=model_name,
        )
        + "\n\n"
    )


def refine_bytes(
        target_bytes,
        workflow_slug,
        instruction,
        paragraph_indices,
        source_bytes=None,
        max_iterations=REFINE_MAX_ITERATIONS,
        progress_callback=None,
        db_path=None,
        model_name=None,
        model_mode=None,
        notes_language=None,
):
    # Re-runs the workflow's main prompt, with the instruction added, over the
    # given 0-based paragraphs of an already proofread document. Returns
    # (refined_docx_bytes, changes_text).
    db_path = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
    translate = translator(notes_language or "en")
    if not instruction.strip():
        raise ValueError("the refinement instruction is empty")
    if model_name is not None and model_name not in MODELS:
        raise ValueError(f"unknown model {model_name!r}")
    workflow_repo = WorkflowRepository(str(db_path))
    workflow = workflow_repo.get(workflow_slug)
    if workflow is None or workflow.deleted_at is not None:
        raise ValueError(f"workflow {workflow_slug!r} not found")

    # The first prompt step is the workflow's main proofreading pass.
    prompt_steps = [step for step in workflow_repo.steps(workflow.id) if step.step_kind == "prompt"]
    if not prompt_steps:
        raise ValueError(f"workflow {workflow_slug!r} has no prompt step to refine with")
    prompt = _resolve_prompt(PromptRepository(str(db_path)), prompt_steps[0].prompt_name)
    system_prompt = f"{prompt.body}\n\n{REFINE_INSTRUCTION_HEADER}\n{instruction.strip()}"
    if model_name is None:
        model_name = task_model(prompt_task_for(workflow), db_path, model_mode)

    target_paragraphs = read_docx_paragraphs(target_bytes)
    source_paragraphs = read_docx_paragraphs(source_bytes) if source_bytes else None
    for index in paragraph_indices:
        if not 0 <= index < len(target_paragraphs):
            raise ValueError(f"paragraph {index + 1} is outside 1..{len(target_paragraphs)}")
    selected = sorted(index for index in set(paragraph_indices) if target_paragraphs[index].strip())
    if not selected:
        raise ValueError("no paragraphs with text were selected for the refinement")

    paragraphs = list(target_paragraphs)
    aligned = source_paragraphs is not None and len(source_paragraphs) == len(paragraphs)
    iteration_blocks = []
    warnings = []
    batches = _batch_checklist_paragraphs(selected, paragraphs)
    for batch_number, batch in enumerate(batches, start=1):
        if aligned:
            source_slice = [source_paragraphs[index] for index in batch]
        else:
            source_slice = _slice_source_for_chunk(source_paragraphs, batch[0], batch[-1] + 1, len(paragraphs))
        batch_log_fields = {
            "document": document_fingerprint(target_bytes), "workflow": workflow_slug,
            "step": "refine", "chunk": batch_number, "chunks": len(batches),
        }
        with llm_log_context(**batch_log_fields):
            updated, changes_per_iteration, filtered = _proofread_chunk(
                [paragraphs[index] for index in batch], source_slice, system_prompt,
                max_iterations, user_msg_suffix=_message_suffix(notes_language), model_name=model_name,
            )
        for global_index, new_text in zip(batch, updated):
            paragraphs[global_index] = new_text
        if filtered:
            warnings.append(translate("proofread.log.refinement_filtered", paragraphs=format_paragraph_numbers(batch)))
        local_to_global = {local: global_index for local, global_index in enumerate(batch, start=1)}
        for iteration, changes in enumerate(changes_per_iteration, start=1):
            if len(batches) == 1:
                header = translate("proofread.log.pass", step=translate("proofread.log.refinement"), number=iteration)
            else:
                header = translate(
                    "proofread.log.pass_in_batch", step=translate("proofread.log.refinement"),
                    part=batch_number, parts=len(batches), number=iteration,
                )
            iteration_blocks.append((header, _remap_checklist_change_lines(changes, local_to_global)))
        if progress_callback is not None:
            progress_callback(batch_number, len(batches))

    header = _refinement_header(instruction, selected, model_name, translate)
    if paragraphs == target_paragraphs:
        return target_bytes, header + _render_changes_text(iteration_blocks, warnings, translate)

    if aligned:
        warnings += _glossary_regressions(source_paragraphs, target_paragraphs, paragraphs, db_path, translate)
    output_buffer = io.BytesIO()
    warnings += apply_corrections(target_bytes, paragraphs, output_buffer, translate)
    result_bytes = output_buffer.getvalue()

    # The same deterministic finishing passes as proofread_bytes, so a refinement
    # cannot leave behind an acronym or spacing that the proofread had fixed.
    if source_paragraphs is not None:
        acronym_lang = detect_language("\n".join(source_paragraphs))
    else:
        acronym_lang = {"fr": "en", "en": "fr"}.get(detect_language("\n".join(paragraphs)))
    acronym_map = unambiguous_acronym_map(str(db_path), acronym_lang)
    if acronym_map:
        result_bytes, _ = enforce_acronyms(result_bytes, acronym_map)
    target_lang = detect_language("\n".join(paragraphs))
    if target_lang in ("en", "fr"):
        result_bytes, _ = localize_document_bytes(result_bytes, target_lang)
    result_bytes, _ = finalize_document_bytes(result_bytes)

    return result_bytes, header + _render_changes_text(iteration_blocks, warnings, translate)


def proofread(target_path, workflow_slug, source_path=None,
              max_iterations=DEFAULT_MAX_ITERATIONS, output_dir=None,
              db_path=None, citation_backup_path=None):
    """File-based entrypoint. Writes <stem>_proofread.docx and <stem>_changes.txt."""
    target_path = Path(target_path)
    if not target_path.exists():
        raise FileNotFoundError(f"Target document not found: {target_path}")
    if target_path.suffix.lower() != ".docx":
        raise ValueError(f"Target must be a .docx file: {target_path}")
    
    target_bytes = target_path.read_bytes()
    
    source_bytes = None
    if source_path is not None:
        source_path = Path(source_path)
        if not source_path.exists():
            raise FileNotFoundError(f"Source document not found: {source_path}")
        if source_path.suffix.lower() != ".docx":
            raise ValueError(f"Source must be a .docx file: {source_path}")
        source_bytes = source_path.read_bytes()
    
    citation_backup = None
    if citation_backup_path is not None:
        import json
        citation_backup = json.loads(Path(citation_backup_path).read_text(encoding="utf-8"))
    
    out_docx_bytes, changes_text = proofread_bytes(
        target_bytes=target_bytes,
        workflow_slug=workflow_slug,
        source_bytes=source_bytes,
        max_iterations=max_iterations,
        db_path=db_path,
        citation_backup=citation_backup,
    )
    
    output_dir = Path(output_dir) if output_dir is not None else target_path.parent
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = target_path.stem
    out_docx_path = output_dir / f"{stem}_proofread.docx"
    out_changes_path = output_dir / f"{stem}_changes.txt"
    
    out_docx_path.write_bytes(out_docx_bytes)
    out_changes_path.write_text(changes_text, encoding="utf-8")
    
    print(f"Proofread:  {out_docx_path}")
    print(f"Changes:    {out_changes_path}")


def main():
    parser = argparse.ArgumentParser(description="Proofread a .docx through a workflow.")
    parser.add_argument("target", help="Path to the .docx to proofread.")
    parser.add_argument(
        "--workflow", default=None,
        help="Workflow slug (e.g. translation, target_only). "
             "If omitted, picks based on whether --source was provided.",
    )
    parser.add_argument("--source", default=None, help="Path to the original .docx (optional).")
    parser.add_argument(
        "--max-iterations",
        type=int,
        default=DEFAULT_MAX_ITERATIONS,
        help=f"Maximum LLM passes before stopping (default: {DEFAULT_MAX_ITERATIONS}).",
    )
    parser.add_argument("--output-dir", default=None, help="Where to write outputs (defaults to target's directory).")
    parser.add_argument("--db-path", default=None, help="Override path to document_tools.db.")
    args = parser.parse_args()
    
    workflow_slug = args.workflow
    if workflow_slug is None:
        workflow_slug = "translation" if args.source else "target_only"
    
    try:
        proofread(
            target_path=args.target,
            workflow_slug=workflow_slug,
            source_path=args.source,
            max_iterations=args.max_iterations,
            output_dir=args.output_dir,
            db_path=args.db_path,
        )
    except (FileNotFoundError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
