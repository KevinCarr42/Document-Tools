import argparse
import base64
import io
import json
import logging
import re
import sys
from collections import namedtuple
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from src.formatting.report import translator
from src.ooxml import iter_story_roots

logger = logging.getLogger("doc_tools.translation_qa")

_T = qn("w:t")
_R = qn("w:r")
_P = qn("w:p")
_HYPERLINK = qn("w:hyperlink")
_DEL = qn("w:del")
_SDT = qn("w:sdt")
_SDT_CONTENT = qn("w:sdtContent")
_TAG = qn("w:tag")
_VAL = qn("w:val")
_SPACE = qn("xml:space")

# Both U+00A0 and U+202F count as a correct non-breaking space before French
# punctuation, so neither is flagged by the scanner.
NBSP_CHARS = (" ", " ")

DEFAULT_ISSUES_PATH = (
        Path(__file__).resolve().parent.parent / "data" / "translation_issues.json"
)

# Azure's docx serializer wraps every citation-fragment run it rewrites with a
# leading newline + 2-space indent and a trailing newline, then sets
# xml:space=preserve so Word shows the indentation as literal spaces. The indent
# is a fixed 2 spaces; a third leading space (when present) is original content,
# so we strip the newline plus AT MOST two spaces and never more.
_INJECTED_LEAD = re.compile(r"^\n {0,2}")
_INJECTED_TRAIL = re.compile(r"\n *$")

_MULTISPACE = re.compile(r" {2,}")


def _in_deletion(node):
    # Text inside a tracked-change <w:del> is struck out; leave it alone.
    for _ in node.iterancestors(_DEL):
        return True
    return False


def _fix_citation_whitespace(root):
    count = 0
    for text_node in root.iter(_T):
        original = text_node.text or ""
        # The injection signature: a run text that both starts and ends with a
        # newline. Legitimate Word text never starts with a literal newline.
        if not original.startswith("\n") or not original.endswith("\n"):
            continue
        if _in_deletion(text_node):
            continue
        cleaned = _INJECTED_TRAIL.sub("", _INJECTED_LEAD.sub("", original))
        if cleaned != original:
            text_node.text = cleaned
            count += 1
    return count


def _collapse_double_spaces(root):
    count = 0
    for text_node in root.iter(_T):
        original = text_node.text or ""
        if "  " not in original or _in_deletion(text_node):
            continue
        cleaned = _MULTISPACE.sub(" ", original)
        if cleaned != original:
            text_node.text = cleaned
            count += 1
    return count


def repair_document_bytes(docx_bytes):
    doc = Document(io.BytesIO(docx_bytes))
    
    summary = {
        "citation_runs_trimmed": 0,
        "double_space_nodes_collapsed": 0,
    }
    
    for root in iter_story_roots(doc):
        # Citation whitespace first so the trailing newlines are gone before the
        # double-space pass runs.
        summary["citation_runs_trimmed"] += _fix_citation_whitespace(root)
        summary["double_space_nodes_collapsed"] += _collapse_double_spaces(root)
    
    logger.info(
        f"[translation_qa] citation runs trimmed {summary['citation_runs_trimmed']} | "
        f"double-space nodes collapsed {summary['double_space_nodes_collapsed']}"
    )
    
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue(), summary


def repair_document(file_path):
    path = Path(file_path)
    repaired, summary = repair_document_bytes(path.read_bytes())
    output_path = path.with_stem(f"{path.stem}_qarepaired")
    output_path.write_bytes(repaired)
    report_path = output_path.with_name(f"{output_path.stem}_report.txt")
    report_path.write_text(_render_summary(summary), encoding="utf-8")
    return output_path


# --- Citation restoration ----------------------------------------------------
#
# The NMT mistranslates author surnames that happen to be dictionary words
# (Arbeider -> Travaillant, Duplisea -> Double) and fragments "et al.". The
# citation text is author-year, which is language-neutral, so the source
# document is authoritative: we copy each citation's source text back into the
# translated SDT, applying only French citation conventions. Citations are
# matched by their Mendeley citationID (unique and stable across translation),
# with document order as a fallback.

_CITATION_TAG_PREFIX = "MENDELEY_CITATION_v3_"
_CITATION_ID = re.compile(r'"citationID":"([^"]+)"')

# Fallback used only when no glossary database is supplied (tests, ad-hoc runs);
# limited to mappings that exist in the curated master glossary. In production
# the DB drives this, so an acronym absent from the glossary is left untouched.
_DEFAULT_CITATION_ACRONYMS = {"DFO": "MPO", "COSEWIC": "COSEPAC"}

_ET_AL = re.compile(r"\bet[\s ]*al\.?")
_AND = re.compile(r"\band\b")

# Prose that appears inside a minority of citations and would otherwise survive
# in English after a verbatim source-restore. Small, closed CSAS vocabulary.
_CITATION_PROSE = [
    (re.compile(r"for details", re.I), "pour plus de détails"),
    (re.compile(r"\bsee\b", re.I), "voir"),
    (re.compile(r"\bTable\b"), "tableau"),
    (re.compile(r"\bFigure\b"), "figure"),
    (re.compile(r"\bin\b", re.I), "dans"),
]


def _citation_acronyms(db_path):
    if db_path is None:
        return dict(_DEFAULT_CITATION_ACRONYMS)
    from src.repositories import TERM_REPOS
    repo_cls = TERM_REPOS.get("acronym")
    if repo_cls is None:
        return dict(_DEFAULT_CITATION_ACRONYMS)
    mapping = {
        entry.en_term: entry.fr_term
        for entry in repo_cls(str(db_path)).entries()
        if entry.en_term and entry.fr_term and entry.en_term != entry.fr_term
    }
    return mapping or dict(_DEFAULT_CITATION_ACRONYMS)


def _localize_citation(text, acronyms):
    text = _ET_AL.sub("et coll.", text)
    for english, french in acronyms.items():
        text = re.sub(rf"\b{re.escape(english)}\b", french, text)
    text = _AND.sub("et", text)
    for pattern, replacement in _CITATION_PROSE:
        text = pattern.sub(replacement, text)
    return text


def _citation_sdts(doc):
    sdts = []
    for root in iter_story_roots(doc):
        for sdt in root.iter(_SDT):
            tag = sdt.find(".//" + _TAG)
            if tag is not None and _CITATION_TAG_PREFIX in (tag.get(_VAL) or ""):
                sdts.append(sdt)
    return sdts


def _citation_key(sdt):
    tag = sdt.find(".//" + _TAG)
    if tag is None:
        return None
    value = tag.get(_VAL) or ""
    if _CITATION_TAG_PREFIX not in value:
        return None
    encoded = value.split(_CITATION_TAG_PREFIX, 1)[1]
    decoded = base64.b64decode(encoded).decode("utf-8", "replace")
    match = _CITATION_ID.search(decoded)
    return match.group(1) if match else None


def _sdt_text(sdt):
    content = sdt.find(_SDT_CONTENT)
    if content is None:
        return ""
    return "".join(t.text or "" for t in content.iter(_T))


def _set_sdt_text(sdt, text):
    # Collapse the (often fragmented) citation runs into the first text node,
    # clearing the rest, so the citation renders as one clean string.
    content = sdt.find(_SDT_CONTENT)
    if content is None:
        return False
    text_nodes = list(content.iter(_T))
    if not text_nodes:
        return False
    text_nodes[0].text = text
    text_nodes[0].set(_SPACE, "preserve")
    for node in text_nodes[1:]:
        node.text = ""
    return True


def restore_citations_from_source(target_bytes, source_bytes, db_path=None):
    acronyms = _citation_acronyms(db_path)
    
    source_doc = Document(io.BytesIO(source_bytes))
    source_in_order = []
    source_by_key = {}
    for sdt in _citation_sdts(source_doc):
        text = _sdt_text(sdt)
        source_in_order.append(text)
        key = _citation_key(sdt)
        if key is not None:
            source_by_key[key] = text
    
    target_doc = Document(io.BytesIO(target_bytes))
    summary = {"citations_restored": 0, "citations_unmatched": 0}
    for index, sdt in enumerate(_citation_sdts(target_doc)):
        key = _citation_key(sdt)
        source_text = source_by_key.get(key)
        if source_text is None and index < len(source_in_order):
            source_text = source_in_order[index]
        if source_text is None:
            summary["citations_unmatched"] += 1
            continue
        if _set_sdt_text(sdt, _localize_citation(source_text, acronyms)):
            summary["citations_restored"] += 1
    
    logger.info(
        f"[translation_qa] citations restored {summary['citations_restored']} | "
        f"unmatched {summary['citations_unmatched']}"
    )
    output = io.BytesIO()
    target_doc.save(output)
    return output.getvalue(), summary


# --- Citation punctuation normalization --------------------------------------
#
# A Mendeley citation SDT should hold only the citation core (e.g. "DFO 2015a"
# or, for a grouped citation, "Holt 2009 ; DFO 2013, 2024a"). Brackets and
# sentence punctuation that wrap it are document text, not citation text, but
# translation engines frequently absorb them into the SDT (e.g. "DFO 2015a)"
# with the opening "(" left in the surrounding prose). That asymmetry is what
# breaks downstream editing: the proofreader shows each citation to the model as
# an opaque [[C#]] placeholder, so a bracket hidden inside the SDT reads as
# unbalanced and the model "corrects" it by adding a duplicate. Moving edge
# punctuation out of the SDT and into the adjacent runs leaves the citation a
# clean core and the visible prose balanced. Punctuation interior to a grouped
# citation (the separating ";" / ",") is left untouched.

_LEADING_PUNCT = re.compile(r"^[\s(\[{]+")
_TRAILING_PUNCT = re.compile(r"[\s)\]}.,;:]+$")
_WHITESPACE = re.compile(r"\s+")


def _make_text_run(text):
    run = OxmlElement("w:r")
    node = OxmlElement("w:t")
    node.set(_SPACE, "preserve")
    node.text = text
    run.append(node)
    return run


def _append_to_preceding_run(sdt, punct):
    prev = sdt.getprevious()
    if prev is not None and prev.tag == _R:
        nodes = prev.findall(_T)
        if nodes:
            nodes[-1].text = (nodes[-1].text or "") + punct
            nodes[-1].set(_SPACE, "preserve")
            return
        node = OxmlElement("w:t")
        node.set(_SPACE, "preserve")
        node.text = punct
        prev.append(node)
        return
    sdt.addprevious(_make_text_run(punct))


def _prepend_to_following_run(sdt, punct):
    nxt = sdt.getnext()
    if nxt is not None and nxt.tag == _R:
        nodes = nxt.findall(_T)
        if nodes:
            nodes[0].text = punct + (nodes[0].text or "")
            nodes[0].set(_SPACE, "preserve")
            return
        node = OxmlElement("w:t")
        node.set(_SPACE, "preserve")
        node.text = punct
        nxt.append(node)
        return
    sdt.addnext(_make_text_run(punct))


def _move_punct_out_of_sdt(sdt):
    # Only inline citations (those sitting among runs in a paragraph or
    # hyperlink) get normalized. A block- or cell-level SDT — e.g. a reference
    # cell whose parent is <w:tc> — cannot host a sibling run, so relocating
    # punctuation there would produce invalid OOXML that Word refuses to open;
    # and such SDTs are not part of the placeholder path the LLM sees anyway.
    parent = sdt.getparent()
    if parent is None or parent.tag not in (_P, _HYPERLINK):
        return False
    text = _sdt_text(sdt)
    if not text:
        return False
    lead_match = _LEADING_PUNCT.match(text)
    trail_match = _TRAILING_PUNCT.search(text)
    lead = lead_match.group(0) if lead_match else ""
    trail = trail_match.group(0) if trail_match else ""
    # When the whole string is punctuation the spans overlap; leave it alone.
    if len(lead) + len(trail) >= len(text):
        return False
    core = text[len(lead): len(text) - len(trail)]
    if core == text:
        return False
    _set_sdt_text(sdt, core)
    lead_punct = _WHITESPACE.sub("", lead)
    trail_punct = _WHITESPACE.sub("", trail)
    if lead_punct:
        _append_to_preceding_run(sdt, lead_punct)
    if trail_punct:
        _prepend_to_following_run(sdt, trail_punct)
    return True


def normalize_citation_punctuation(docx_bytes):
    doc = Document(io.BytesIO(docx_bytes))
    summary = {"citations_normalized": 0}
    for sdt in _citation_sdts(doc):
        if _move_punct_out_of_sdt(sdt):
            summary["citations_normalized"] += 1
    logger.info(
        f"[translation_qa] citation punctuation normalized {summary['citations_normalized']}"
    )
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue(), summary


def load_issues(path=None):
    path = Path(path) if path is not None else DEFAULT_ISSUES_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["issues"]


def llm_issues(issues):
    return [
        issue for issue in issues
        if issue.get("fix_owner") == "llm_proofreader" and issue.get("llm_instruction")
    ]


def build_postedit_prompt_block(issues):
    # Mirrors lexical.build_substitution_block: turn the catalog into a plain
    # instruction list the proofreader can append to its user message. Only the
    # LLM-owned issues are emitted; procedural ones are handled by the tools in
    # this module and by doc_localizer / doc_formatter.
    selected = llm_issues(issues)
    if not selected:
        return ""
    lines = ["POST-EDIT INSTRUCTIONS (apply to the French target)"]
    for issue in selected:
        line = f"- {issue['title']}: {issue['llm_instruction']}"
        example = issue.get("example") or {}
        source = example.get("source")
        expected = example.get("expected")
        if source and expected:
            line += f' [e.g. "{source}" -> "{expected}"]'
        lines.append(line)
    return "\n".join(lines)


def _render_summary(summary):
    lines = [
        "Translation QA repair summary",
        "",
        f"Citation runs trimmed: {summary['citation_runs_trimmed']}",
        f"Double-space nodes collapsed: {summary['double_space_nodes_collapsed']}",
    ]
    if not any(summary.values()):
        lines.append("")
        lines.append("No procedural repairs were needed.")
    return "\n".join(lines) + "\n"


# --- Scanner -----------------------------------------------------------------
#
# A deterministic scan for the issues that can be detected without an LLM. It
# serves two purposes: an offline before/after check that the procedural passes
# worked, and a tool the LLM proofreader can call to confirm it cleared the
# detectable lexical residue (untranslated acronyms, suspect mistranslations)
# that the procedural tools do not touch. Issues that need judgement (word
# order, register, reordered citations) have no detector and are reported as
# manual-review items so nothing is silently dropped.
#
# The token lists are seeded from this one document; extend them (ideally from
# the glossary tables) as more documents are processed.
_UNTRANSLATED_ACRONYMS = ("DFO", "WSP", "COSEWIC", "SMU", "LRP", "USR", "TRP")
_STATUS_COLOURS = ("Amber",)
_SUSPECT_TERMS = ("frayères", "frayère", "frais", "fraîcheur", "fraîcheurs")

_LOW_CONFIDENCE_IDS = {
    "B4_number_grouping_bare_integers",
    "C3_domain_term_mistranslation",
}

_DOUBLE_SPACE = re.compile(r" {2,}")
_BARE_THOUSAND = re.compile(r"(?<![\d.,  ])\d{4,}(?![\d.,])")

ScanContext = namedtuple("ScanContext", ["paragraphs", "wt_texts", "source_paragraphs"])


def _extract(docx_bytes):
    doc = Document(io.BytesIO(docx_bytes))
    paragraphs = []
    wt_texts = []
    for root in iter_story_roots(doc):
        for paragraph in root.iter(_P):
            paragraphs.append("".join(t.text or "" for t in paragraph.iter(_T)))
        for text_node in root.iter(_T):
            wt_texts.append(text_node.text or "")
    return paragraphs, wt_texts


def _snippet(text, start, end):
    return "…" + text[max(0, start - 22):min(len(text), end + 12)].strip() + "…"


def _scan_citation_whitespace(ctx):
    nodes = [x for x in ctx.wt_texts if x.startswith("\n") and x.endswith("\n")]
    return len(nodes), [repr(x) for x in nodes[:3]]


def _scan_double_spaces(ctx):
    count = 0
    examples = []
    for text in ctx.paragraphs:
        for match in _DOUBLE_SPACE.finditer(text):
            count += 1
            if len(examples) < 3:
                examples.append(_snippet(text, match.start(), match.end()))
    return count, examples


def _punct_missing_nbsp(paragraphs, mark, skip=None):
    count = 0
    examples = []
    for text in paragraphs:
        for index, char in enumerate(text):
            if char != mark:
                continue
            previous = text[index - 1] if index > 0 else ""
            if previous in NBSP_CHARS:
                continue
            if skip is not None and skip(text, index):
                continue
            count += 1
            if len(examples) < 3:
                examples.append(_snippet(text, index, index + 1))
    return count, examples


def _colon_skip(text, index):
    nxt = text[index + 1] if index + 1 < len(text) else ""
    previous = text[index - 1] if index > 0 else ""
    # Skip URLs (://) and clock times (10:30).
    if nxt == "/":
        return True
    if previous.isdigit() and nxt.isdigit():
        return True
    return False


def _percent_skip(text, index):
    previous = text[index - 1] if index > 0 else ""
    # Only flag a percent sign that follows a number or a plain space; a '%'
    # used some other way is not a French-spacing problem.
    return not (previous == " " or previous.isdigit())


def _scan_bare_thousands(ctx):
    count = 0
    examples = []
    for text in ctx.paragraphs:
        for match in _BARE_THOUSAND.finditer(text):
            value = match.group(0)
            # A 4-digit value in the year range is almost certainly a year, not
            # a count, so it is not flagged for grouping.
            if len(value) == 4 and 1900 <= int(value) <= 2099:
                continue
            count += 1
            if len(examples) < 3:
                examples.append(_snippet(text, match.start(), match.end()))
    return count, examples


def _token_scanner(tokens):
    patterns = [re.compile(r"(?<![A-Za-zÀ-ÿ])" + re.escape(t) + r"(?![A-Za-zÀ-ÿ])") for t in tokens]
    
    def scan(ctx):
        count = 0
        examples = []
        for text in ctx.paragraphs:
            for pattern in patterns:
                for match in pattern.finditer(text):
                    count += 1
                    if len(examples) < 3:
                        examples.append(_snippet(text, match.start(), match.end()))
        return count, examples
    
    return scan


# (issue_id, detector). Issue metadata (title/severity/fix_owner) comes from the
# catalog so there is one source of truth.
_DETECTORS = [
    ("A1_citation_whitespace_injection", _scan_citation_whitespace),
    ("A2_double_spaces", _scan_double_spaces),
    ("B1_nbsp_before_semicolon", lambda ctx: _punct_missing_nbsp(ctx.paragraphs, ";")),
    ("B2_nbsp_before_colon", lambda ctx: _punct_missing_nbsp(ctx.paragraphs, ":", _colon_skip)),
    ("B3_nbsp_before_percent", lambda ctx: _punct_missing_nbsp(ctx.paragraphs, "%", _percent_skip)),
    ("B4_number_grouping_bare_integers", _scan_bare_thousands),
    ("C1_acronym_not_localized", _token_scanner(_UNTRANSLATED_ACRONYMS)),
    ("C2_status_colour_not_translated", _token_scanner(_STATUS_COLOURS)),
    ("C3_domain_term_mistranslation", _token_scanner(_SUSPECT_TERMS)),
]


def scan_document_bytes(docx_bytes, source_bytes=None, issues_path=None):
    issues_by_id = {issue["id"]: issue for issue in load_issues(issues_path)}
    paragraphs, wt_texts = _extract(docx_bytes)
    source_paragraphs = _extract(source_bytes)[0] if source_bytes else None
    ctx = ScanContext(paragraphs, wt_texts, source_paragraphs)
    
    detected_ids = {issue_id for issue_id, _ in _DETECTORS}
    findings = []
    high_confidence_total = 0
    for issue_id, detector in _DETECTORS:
        issue = issues_by_id.get(issue_id, {})
        count, examples = detector(ctx)
        low_confidence = issue_id in _LOW_CONFIDENCE_IDS
        if count and not low_confidence:
            high_confidence_total += count
        findings.append({
            "id": issue_id,
            "title": issue.get("title", issue_id),
            "severity": issue.get("severity"),
            "fix_owner": issue.get("fix_owner"),
            "low_confidence": low_confidence,
            "count": count,
            "examples": examples,
        })
    
    manual_review = [
        {
            "id": issue["id"],
            "title": issue.get("title", issue["id"]),
            "severity": issue.get("severity"),
            "fix_owner": issue.get("fix_owner"),
        }
        for issue in issues_by_id.values()
        if issue["id"] not in detected_ids
    ]
    
    return {
        "findings": findings,
        "manual_review": manual_review,
        "high_confidence_total": high_confidence_total,
        "clean": high_confidence_total == 0,
    }


def scan_document(file_path, source_path=None, issues_path=None):
    source_bytes = Path(source_path).read_bytes() if source_path else None
    return scan_document_bytes(Path(file_path).read_bytes(), source_bytes, issues_path)


def format_scan_report(result):
    lines = ["Translation QA scan", ""]
    state = "CLEAN (no high-confidence detectable issues)" if result["clean"] else "ISSUES FOUND"
    lines.append(f"Status: {state}")
    lines.append(f"High-confidence detectable count: {result['high_confidence_total']}")
    lines.append("")
    lines.append("Detectable issues:")
    for finding in result["findings"]:
        flag = " (low confidence)" if finding["low_confidence"] else ""
        lines.append(
            f"  [{finding['count']:>4}] {finding['id']} - {finding['title']}{flag}"
        )
        for example in finding["examples"]:
            lines.append(f"           e.g. {example}")
    if result["manual_review"]:
        lines.append("")
        lines.append("Not auto-detected - require LLM/manual review:")
        for issue in result["manual_review"]:
            lines.append(f"  - {issue['id']} - {issue['title']}")
    return "\n".join(lines) + "\n"


# --- Glossary catch-rate -----------------------------------------------------
#
# Measures how reliably the proofreader applied the substitutions the glossary
# prescribed. For each glossary hit the source triggers (source_term ->
# target_term), the source_term is English and the target is French, so an
# English source_term still present in the target means the substitution was
# NOT applied. The headline metric is the fraction of prescribed terms whose
# English form no longer survives in the target.


def _term_pattern(term, case_sensitive):
    flags = 0 if case_sensitive else re.IGNORECASE
    return re.compile(r"(?<![0-9A-Za-zÀ-ÿ])" + re.escape(term) + r"(?![0-9A-Za-zÀ-ÿ])", flags)


def measure_glossary_catch_rate(source_bytes, target_bytes, db_path=None,
                                source_lang=None, hits=None):
    target_text = "\n".join(_extract(target_bytes)[0])
    
    if hits is None:
        from src.lexical import find_hits
        from src.nlp import detect_language
        source_paragraphs = _extract(source_bytes)[0]
        if source_lang is None:
            source_lang = detect_language("\n".join(source_paragraphs))
        hits = find_hits(source_paragraphs, source_lang, str(db_path))
    
    findings = []
    caught = 0
    confirmed = 0
    for hit in hits:
        # Only terms the glossary actually changes are measurable.
        if not hit.target_term or hit.source_term == hit.target_term:
            continue
        case_sensitive = hit.category == "acronym"
        source_in_target = len(_term_pattern(hit.source_term, case_sensitive).findall(target_text))
        target_in_target = len(_term_pattern(hit.target_term, case_sensitive).findall(target_text))
        if source_in_target:
            status = "missed"
        elif target_in_target:
            status = "confirmed"
            caught += 1
            confirmed += 1
        else:
            # English term gone but the prescribed French form isn't found either —
            # rephrased or cut. Counts as caught (the English term did not survive).
            status = "rephrased"
            caught += 1
        findings.append({
            "category": hit.category,
            "source_term": hit.source_term,
            "target_term": hit.target_term,
            "source_in_target": source_in_target,
            "target_in_target": target_in_target,
            "status": status,
        })
    
    total = len(findings)
    return {
        "source_lang": source_lang,
        "total_prescribed": total,
        "caught": caught,
        "missed": total - caught,
        "confirmed": confirmed,
        "rephrased": caught - confirmed,
        "catch_rate": (caught / total) if total else None,
        "findings": findings,
    }


def format_catch_rate_report(result, translate=translator("en")):
    lines = [translate("proofread.log.catch_rate_heading"), ""]
    rate = result["catch_rate"]
    rate_text = f"{rate:.0%}" if rate is not None else translate("proofread.log.catch_rate_none")
    lines.append(translate(
        "proofread.log.catch_rate", rate=rate_text, caught=result["caught"], total=result["total_prescribed"],
    ))
    lines.append("  " + translate(
        "proofread.log.catch_rate_counts",
        confirmed=result["confirmed"], rephrased=result["rephrased"], missed=result["missed"],
    ))
    missed = [f for f in result["findings"] if f["status"] == "missed"]
    if missed:
        lines.append("")
        lines.append(translate("proofread.log.missed_heading"))
        for f in sorted(missed, key=lambda f: -f["source_in_target"]):
            still = translate("proofread.log.missed_still", count=f["source_in_target"])
            also = translate("proofread.log.missed_also", count=f["target_in_target"]) if f["target_in_target"] else ""
            lines.append(f"  [{f['category']}] {f['source_term']!r} -> {f['target_term']!r} ({still}{also})")
    return "\n".join(lines) + "\n"


# --- Deterministic acronym enforcement ---------------------------------------
#
# Unambiguous glossary acronyms are applied directly at the text-node level
# across every story root (body, tables, the reference list, headers and
# footers) the way doc_localizer applies its spacing rules. This reaches the
# regions the LLM proofreader never edits, so the substitution lands reliably
# regardless of the model. "Unambiguous" is the safe subset: all-caps,
# length >= 3, and never when the acronym is immediately followed by a "-<digit>"
# code. That admits DFO/COSEWIC but excludes the known-bad master entry CO->OC
# (length 2) that would otherwise corrupt the CO-5 conservation-unit codes.
# Per-node replacement cannot reach an acronym split across formatting runs;
# those survivors are detected at the paragraph level and routed to the LLM.

_ACRONYM_MIN_LENGTH = 3


def _is_unambiguous_acronym(source_term):
    return (
            len(source_term) >= _ACRONYM_MIN_LENGTH
            and source_term.isupper()
            and any("A" <= ch <= "Z" for ch in source_term)
    )


def unambiguous_acronym_map(db_path, source_lang):
    # {source_term: target_term} for the unambiguous acronyms only, oriented by
    # translation direction (en source term searched in an fr target, or vice
    # versa). No-op entries (source == target) are dropped.
    if db_path is None or source_lang not in ("en", "fr"):
        return {}
    from src.repositories import TERM_REPOS
    repo_cls = TERM_REPOS.get("acronym")
    if repo_cls is None:
        return {}
    source_attr = "en_term" if source_lang == "en" else "fr_term"
    target_attr = "fr_term" if source_lang == "en" else "en_term"
    mapping = {}
    for entry in repo_cls(str(db_path)).entries():
        source_term = getattr(entry, source_attr)
        target_term = getattr(entry, target_attr)
        if not source_term or not target_term or source_term == target_term:
            continue
        if _is_unambiguous_acronym(source_term):
            mapping[source_term] = target_term
    return mapping


def _acronym_pattern(source_term):
    # Case-sensitive (DFO, not dfo), with the same accent-aware boundary the
    # catch-rate scanner uses, and never when a "-<digit>" code follows (so a
    # unit code like XYZ-5 is left intact). The hyphen guard covers both the
    # ASCII hyphen and the non-breaking hyphen (U+2011).
    return re.compile(
        r"(?<![0-9A-Za-zÀ-ÿ])" + re.escape(source_term)
        + r"(?![0-9A-Za-zÀ-ÿ])" + "(?![-‑]\\d)"
    )


def enforce_acronyms(docx_bytes, mapping):
    summary = {"terms": len(mapping), "replacements": 0}
    if not mapping:
        return docx_bytes, summary
    patterns = [(_acronym_pattern(term), target) for term, target in mapping.items()]
    doc = Document(io.BytesIO(docx_bytes))
    for root in iter_story_roots(doc):
        for text_node in root.iter(_T):
            original = text_node.text or ""
            if not original or _in_deletion(text_node):
                continue
            updated = original
            for pattern, target in patterns:
                updated, count = pattern.subn(target, updated)
                summary["replacements"] += count
            if updated != original:
                text_node.text = updated
                text_node.set(_SPACE, "preserve")
    logger.info(
        f"[translation_qa] acronyms enforced: {summary['replacements']} "
        f"replacement(s) across {summary['terms']} term(s)"
    )
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue(), summary


def locate_acronym_survivors(paragraphs, mapping):
    # Paragraph-level scan (runs already joined) for source terms that survived
    # enforce_acronyms — i.e. acronyms split across runs that per-node
    # replacement could not reach. Each survivor is a located checklist item the
    # LLM proofreader can act on.
    if not mapping:
        return []
    patterns = [(_acronym_pattern(term), term, target) for term, target in mapping.items()]
    survivors = []
    for text in paragraphs:
        for pattern, source_term, target_term in patterns:
            match = pattern.search(text)
            if match is None:
                continue
            survivors.append({
                "source_term": source_term,
                "target_term": target_term,
                "snippet": _snippet(text, match.start(), match.end()),
            })
    return survivors


def build_acronym_miss_block(survivors):
    if not survivors:
        return ""
    lines = [
        "ACRONYMS ALREADY ENFORCED",
        "Unambiguous acronyms were already replaced automatically throughout the "
        "document, so almost all are done. A few instances could not be replaced "
        "automatically (the acronym is split across formatting runs) and still "
        "show the source-language form. Fix each one you find in the text above:",
    ]
    for survivor in survivors:
        lines.append(
            f'- "{survivor["source_term"]}" -> "{survivor["target_term"]}": '
            f'{survivor["snippet"]}'
        )
    return "\n".join(lines)


def main():
    # French accents and snippets in the reports are UTF-8; force the stream so
    # a Windows console (cp1252 by default) does not mangle them.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    
    parser = argparse.ArgumentParser(
        description="Procedurally repair Azure-translated .docx formatting, and/or "
                    "print the LLM post-edit prompt block from the issue catalog."
    )
    parser.add_argument("target", nargs="?", help="Path to the .docx to repair or scan.")
    parser.add_argument(
        "--print-prompt", action="store_true",
        help="Print the post-edit prompt block (built from the issue catalog) and exit.",
    )
    parser.add_argument(
        "--scan", action="store_true",
        help="Scan the target for detectable issues and print a report (no changes written).",
    )
    parser.add_argument(
        "--issues", default=None, help="Override path to TRANSLATION_ISSUES.json.",
    )
    args = parser.parse_args()
    
    if args.print_prompt:
        print(build_postedit_prompt_block(load_issues(args.issues)))
        return
    
    if not args.target:
        parser.error("a target .docx is required unless --print-prompt is given")
    if Path(args.target).suffix.lower() != ".docx":
        parser.error(f"target must be a .docx file: {args.target}")
    
    if args.scan:
        print(format_scan_report(scan_document(args.target, issues_path=args.issues)))
        return
    
    output_path = repair_document(args.target)
    print(f"Repaired: {output_path}")


if __name__ == "__main__":
    main()
