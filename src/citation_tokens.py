import base64
import io
import json
import logging
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from lxml import etree

from src.ooxml import iter_story_roots
from src.translation_qa import (
    _CITATION_TAG_PREFIX,
    _HYPERLINK,
    _LEADING_PUNCT,
    _P,
    _T,
    _TAG,
    _TRAILING_PUNCT,
    _VAL,
    _WHITESPACE,
    _append_to_preceding_run,
    _citation_key,
    _citation_sdts,
    _make_text_run,
    _prepend_to_following_run,
    _sdt_text,
)

logger = logging.getLogger("doc_tools.citation_tokens")


# A Mendeley citation SDT is replaced, before translation, with this token. The
# NMT relocates field-like SDTs but leaves a bracketed integer in place, and a
# bracketed integer cannot be confused with prose, so recovery failures are
# detectable rather than silent. See CITATION_FLATTEN_PLAN.md.
def _token(n):
    return f"[[{n}]]"


def _decode_blob(sdt):
    tag = sdt.find(".//" + _TAG)
    if tag is None:
        return {}
    value = tag.get(_VAL) or ""
    if _CITATION_TAG_PREFIX not in value:
        return {}
    encoded = value.split(_CITATION_TAG_PREFIX, 1)[1]
    decoded = base64.b64decode(encoded).decode("utf-8", "replace")
    if not decoded.strip():
        return {}
    return json.loads(decoded)


def _context(sdt):
    # The prose immediately around the SDT, for the manual-review report when a
    # token does not survive translation.
    parent = sdt.getparent()
    before = []
    after = []
    seen = False
    for child in parent:
        if child is sdt:
            seen = True
            continue
        text = "".join(t.text or "" for t in child.iter(_T))
        (after if seen else before).append(text)
    return "".join(before)[-60:], "".join(after)[:60]


def _backup_record(n, sdt):
    blob = _decode_blob(sdt)
    override = blob.get("manualOverride", {}) or {}
    before, after = _context(sdt)
    return {
        "n": n,
        "citation_id": _citation_key(sdt),
        "rendered_text": _sdt_text(sdt),
        "citeproc_text": override.get("citeprocText"),
        "override_text": override.get("manualOverrideText"),
        "is_overridden": override.get("isManuallyOverridden", False),
        "context_before": before,
        "context_after": after,
        "sdt_xml": etree.tostring(sdt).decode("utf-8"),
    }


def _flatten_sdt(sdt, token):
    parent = sdt.getparent()
    if parent is not None and parent.tag in (_P, _HYPERLINK):
        # Inline citation: move its own edge brackets into the surrounding prose
        # (so the parenthetical stays balanced for the translator) and leave the
        # token where the citation was.
        text = _sdt_text(sdt)
        lead_match = _LEADING_PUNCT.match(text)
        trail_match = _TRAILING_PUNCT.search(text)
        lead = lead_match.group(0) if lead_match else ""
        trail = trail_match.group(0) if trail_match else ""
        lead_punct = _WHITESPACE.sub("", lead)
        trail_punct = _WHITESPACE.sub("", trail)
        if lead_punct:
            _append_to_preceding_run(sdt, lead_punct)
        if trail_punct:
            _prepend_to_following_run(sdt, trail_punct)
        sdt.addprevious(_make_text_run(token))
        parent.remove(sdt)
        return
    
    # Block- or cell-level citation (parent is e.g. <w:tc>): a run is not valid
    # there, so replace the whole SDT with a paragraph holding the token.
    paragraph = OxmlElement("w:p")
    paragraph.append(_make_text_run(token))
    sdt.addprevious(paragraph)
    parent.remove(sdt)


def flatten_citations(docx_bytes):
    doc = Document(io.BytesIO(docx_bytes))
    
    # Record every citation first (in document order), then flatten — recording
    # reads the SDTs, flattening removes them.
    sdts = _citation_sdts(doc)
    backup = [_backup_record(n, sdt) for n, sdt in enumerate(sdts, start=1)]
    for n, sdt in enumerate(sdts, start=1):
        _flatten_sdt(sdt, _token(n))
    
    logger.info(f"[citation_tokens] flattened {len(sdts)} citations")
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue(), backup


def flatten_document(file_path):
    path = Path(file_path)
    flattened, backup = flatten_citations(path.read_bytes())
    output_path = path.with_stem(f"{path.stem}_flattened")
    output_path.write_bytes(flattened)
    backup_path = path.with_name(f"{path.stem}.citations.json")
    backup_path.write_text(json.dumps(backup, ensure_ascii=False, indent=2), encoding="utf-8")
    return output_path, backup_path
