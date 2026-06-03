import base64
import copy
import io
import json
import logging
import re
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from lxml import etree

from src.ooxml import iter_story_roots
from src.translation_qa import (
    _CITATION_TAG_PREFIX,
    _HYPERLINK,
    _LEADING_PUNCT,
    _P,
    _R,
    _T,
    _TAG,
    _TRAILING_PUNCT,
    _VAL,
    _WHITESPACE,
    _append_to_preceding_run,
    _citation_acronyms,
    _citation_key,
    _citation_sdts,
    _localize_citation,
    _make_text_run,
    _prepend_to_following_run,
    _sdt_text,
    _set_sdt_text,
)

_SPACE = qn("xml:space")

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


# --- Rehydration -------------------------------------------------------------
#
# After translation, each [[N]] token is replaced by the original citation SDT
# (rebuilt verbatim from the backup, so the live Mendeley field is preserved)
# with its displayed text re-generated from the authoritative source and
# localized. Because the text is regenerated rather than read back from the
# translated document, author-name mistranslation cannot occur. A token that did
# not survive translation is reported for manual review, never guessed.


def _token_re(n):
    # Tolerant of the bracket loss / inserted spaces NMT sometimes introduces:
    # matches [[N]], [[N], [N], [ N ]. The bracket pair keeps the integer from
    # colliding with prose; the lookarounds keep [[1]] from matching inside [[12]].
    return re.compile(rf"\[\s*\[?\s*(?<!\d){n}(?!\d)\s*\]?\s*\]")


def _direct_runs(paragraph):
    return [child for child in paragraph if child.tag == _R]


def _run_text(run):
    return "".join(t.text or "" for t in run.findall(_T))


def _paragraph_text(paragraph):
    return "".join(_run_text(run) for run in _direct_runs(paragraph))


def _set_run_text(run, text):
    nodes = run.findall(_T)
    if nodes:
        nodes[0].text = text
        nodes[0].set(_SPACE, "preserve")
        for node in nodes[1:]:
            node.text = ""
    elif text:
        node = OxmlElement("w:t")
        node.set(_SPACE, "preserve")
        node.text = text
        run.append(node)


def _strip_edges(text):
    lead = _LEADING_PUNCT.match(text)
    trail = _TRAILING_PUNCT.search(text)
    lead_len = len(lead.group(0)) if lead else 0
    trail_len = len(trail.group(0)) if trail else 0
    if lead_len + trail_len >= len(text):
        return text
    return text[lead_len: len(text) - trail_len]


def _build_localized_sdt(record, acronyms):
    sdt = parse_xml(record["sdt_xml"])
    # The flatten step moved the citation's outer brackets into the prose, so the
    # SDT must hold only the core; the brackets are already balanced around the
    # token in the translated text.
    base = record.get("rendered_text") or record.get("override_text") or record.get("citeproc_text") or ""
    _set_sdt_text(sdt, _localize_citation(_strip_edges(base), acronyms))
    return sdt


def _place_token(paragraph, pattern, sdt):
    # Replace the single token span matched by `pattern` with `sdt`, splitting the
    # run(s) that hold the token so surrounding text and formatting are preserved.
    runs = _direct_runs(paragraph)
    segments = []
    position = 0
    for run in runs:
        text = _run_text(run)
        segments.append((run, text, position, position + len(text)))
        position += len(text)
    match = pattern.search("".join(seg[1] for seg in segments))
    if match is None:
        return False
    start, end = match.start(), match.end()
    
    run_start = next(seg for seg in segments if seg[2] <= start < seg[3])
    run_end = next(seg for seg in segments if seg[2] < end <= seg[3])
    before = run_start[1][: start - run_start[2]]
    after = run_end[1][end - run_end[2]:]
    
    _set_run_text(run_start[0], before)
    start_index = runs.index(run_start[0])
    end_index = runs.index(run_end[0])
    for middle in runs[start_index + 1:end_index]:
        _set_run_text(middle, "")
    
    if run_end[0] is run_start[0]:
        run_start[0].addnext(sdt)
        if after:
            after_run = copy.deepcopy(run_start[0])
            _set_run_text(after_run, after)
            sdt.addnext(after_run)
    else:
        _set_run_text(run_end[0], after)
        run_start[0].addnext(sdt)
    return True


def rehydrate_citations(translated_bytes, backup, db_path=None):
    doc = Document(io.BytesIO(translated_bytes))
    acronyms = _citation_acronyms(db_path)
    paragraphs = [p for root in iter_story_roots(doc) for p in root.iter(_P)]
    
    # Locate each token globally first: a citation is only restored if its token
    # survived exactly once. Zero matches = dropped; more than one = ambiguous.
    # Count matches (not paragraphs) so a duplicate within one paragraph is caught.
    located = {}
    for record in backup:
        n = record["n"]
        pattern = _token_re(n)
        hits = []
        for p in paragraphs:
            hits.extend(p for _ in pattern.finditer(_paragraph_text(p)))
        located[n] = hits
    
    by_n = {record["n"]: record for record in backup}
    summary = {"recovered": 0, "lost_ids": [], "ambiguous_ids": []}
    for n, hits in sorted(located.items()):
        if not hits:
            summary["lost_ids"].append(n)
            continue
        if len(hits) > 1:
            summary["ambiguous_ids"].append(n)
            continue
        sdt = _build_localized_sdt(by_n[n], acronyms)
        # Re-find the token in the paragraph's current state (an earlier token in
        # the same paragraph may already have been replaced).
        _place_token(hits[0], _token_re(n), sdt)
        summary["recovered"] += 1
    
    summary["total"] = len(backup)
    logger.info(
        f"[citation_tokens] rehydrated {summary['recovered']}/{summary['total']} | "
        f"lost {len(summary['lost_ids'])} | ambiguous {len(summary['ambiguous_ids'])}"
    )
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue(), summary


def rehydrate_document(translated_path, backup_path, db_path=None):
    translated = Path(translated_path)
    backup = json.loads(Path(backup_path).read_text(encoding="utf-8"))
    rehydrated, summary = rehydrate_citations(translated.read_bytes(), backup, db_path=db_path)
    output_path = translated.with_stem(f"{translated.stem}_rehydrated")
    output_path.write_bytes(rehydrated)
    return output_path, summary


def main():
    import argparse
    from src.utils import configure_logging
    configure_logging()
    parser = argparse.ArgumentParser(description="Mendeley citation flatten/rehydrate.")
    sub = parser.add_subparsers(dest="command", required=True)
    
    flatten_parser = sub.add_parser(
        "flatten", help="pre-translation: replace citations with [[N]] tokens + write backup",
    )
    flatten_parser.add_argument("source")
    
    rehydrate_parser = sub.add_parser(
        "rehydrate", help="post-translation: restore citations from the backup",
    )
    rehydrate_parser.add_argument("translated")
    rehydrate_parser.add_argument("backup")
    rehydrate_parser.add_argument("--db-path", default=None)
    
    args = parser.parse_args()
    if args.command == "flatten":
        output_path, backup_path = flatten_document(args.source)
        print(f"Flattened: {output_path}")
        print(f"Backup:    {backup_path}")
    else:
        output_path, summary = rehydrate_document(args.translated, args.backup, db_path=args.db_path)
        print(f"Rehydrated: {output_path}")
        print(f"Recovered:  {summary['recovered']}/{summary['total']}  "
              f"lost={summary['lost_ids']}  ambiguous={summary['ambiguous_ids']}")


if __name__ == "__main__":
    main()
