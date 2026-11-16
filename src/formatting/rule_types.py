import copy
import difflib
import io
import re
import string
from collections import namedtuple

from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from src.doc_finalizer import finalize_document_bytes
from src.doc_formatter import format_document_bytes
from src.doc_localizer import localize_document_bytes
from src.doc_styler import apply_format_spec_bytes
from src.formatting.methods import heading_key, is_heading_like
from src.formatting.snapshot import clean

# key      — stable id stored in workflow definitions
# modes    — which of "fix" | "check" | "ai" | "manual" this type can run as
# settings — list of Setting; drives validation now and the Settings form later
# needs    — subset of {"second_document", "template", "metadata", "network"}
# run      — check and manual types: callable(context, settings) -> RuleResult
#            fix types: callable(context, settings) -> (RuleResult, docx_bytes).
#            A fix that edits context.snapshot.document in place returns None
#            for the bytes and the runner saves the document.
RuleType = namedtuple("RuleType", ["key", "modes", "settings", "needs", "run"])

# widget names the kind of value, for the Settings form: "region", "fact",
# "facts", "regions", "reference_list", "list_column", "column_matches",
# "text", "texts", "pattern", "choice", "number", "yes_no".
Setting = namedtuple("Setting", ["key", "widget", "required", "default"])

# message is an i18n key and params its values, so a result can be shown in
# either language after the run. A param that is a {"en", "fr"} dict is
# resolved to the reader's language by the report.
Finding = namedtuple("Finding", ["message", "params", "excerpt"])

# status — "pass" | "fail" | "check_this" | "fixed" | "manual" | "skipped".
# The runner turns "fail" into the rule's own severity.
RuleResult = namedtuple("RuleResult", ["status", "findings"])

# labels — region key -> {"en", "fr"} label, for messages.
Context = namedtuple("Context", ["snapshot", "regions", "facts", "lists", "labels", "docx_bytes"])

MAX_FINDINGS = 10
_PLACEHOLDER = re.compile(r"\{(\w+)\}")
_PUNCTUATION = str.maketrans("", "", string.punctuation + "«»“”‘’–—")
_HYPERLINK = qn("w:hyperlink")
_R = qn("w:r")
_RPR = qn("w:rPr")
_PPR = qn("w:pPr")
_SECT_PR = qn("w:sectPr")
_INSTR_TEXT = qn("w:instrText")
_T = qn("w:t")
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_ROMAN_FORMATS = ("lowerRoman", "upperRoman")
_DOI = re.compile(r"^https://doi\.org/10\.\d{4,9}/[^\s]*[A-Za-z0-9]$")


# ---- Shared helpers ----

def _passed():
    return RuleResult("pass", [])


def _failed(findings):
    return RuleResult("fail", findings[:MAX_FINDINGS])


def _unsure(message, **params):
    return RuleResult("check_this", [Finding(message, params, None)])


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _tidy(text):
    return " ".join(clean(str(text)).split())


def _normalise(text, settings):
    text = _tidy(text)
    if settings.get("ignore_case"):
        text = text.casefold()
    if settings.get("ignore_punctuation"):
        text = _tidy(text.translate(_PUNCTUATION))
    if settings.get("ignore_spaces"):
        text = text.replace(" ", "")
    return text


def _region_label(context, key):
    return context.labels.get(key) or {"en": key, "fr": key}


def _fact_label(key):
    return (key or "").replace("_", " ")


def _region(context, key):
    region = context.regions.get(key)
    if region is None or not region.found:
        return None
    return region


def _region_missing(context, key):
    return _unsure("formatting.region_not_found", region=_region_label(context, key))


def _fact_value(context, key):
    fact = context.facts.get(key)
    if fact is None or not fact.found:
        return None
    return str(fact.value)


def _facts_missing(keys):
    return _unsure("formatting.fact_not_found", fact=", ".join(_fact_label(key) for key in keys))


def _language(context):
    return _fact_value(context, "language") or "en"


# "{report_number}" in a text is replaced by that fact's value.
def _fill(text, context):
    missing = [key for key in _PLACEHOLDER.findall(text) if _fact_value(context, key) is None]
    filled = _PLACEHOLDER.sub(lambda match: _fact_value(context, match.group(1)) or match.group(0), text)
    return filled, missing


def _lookup_row(context, settings):
    reference_list = context.lists.get(settings.get("list")) or {}
    where = settings.get("where") or {}
    missing = [fact for fact in where.values() if _fact_value(context, fact) is None]
    if missing:
        return None, missing
    for row in reference_list.get("rows") or []:
        if all(_tidy(row.get(column, "")).casefold() == _tidy(_fact_value(context, fact)).casefold() for column, fact in where.items()):
            return row, []
    return None, []


# The expected text comes from the rule itself ("text": a string, a list, or
# one per language) or from a reference list row ("list", "where", "column").
def _expected_texts(context, settings):
    if settings.get("list"):
        row, missing = _lookup_row(context, settings)
        if missing:
            return None, _facts_missing(missing)
        if row is None or row.get(settings.get("column")) in (None, ""):
            return None, _unsure("formatting.no_list_row", list=settings.get("list"))
        raw = [str(row[settings["column"]])]
    else:
        text = settings.get("text")
        if isinstance(text, dict):
            text = text.get(_language(context))
        raw = [str(item) for item in _as_list(text)]
    texts = []
    for item in raw:
        filled, missing = _fill(item, context)
        if missing:
            return None, _facts_missing(missing)
        texts.append(filled)
    return texts, None


def _text_pattern(settings):
    flags = re.IGNORECASE if settings.get("ignore_case") else 0
    if settings.get("pattern"):
        source = settings["pattern"]
    else:
        parts = [re.escape(str(text)) for text in _as_list(settings.get("text"))]
        if settings.get("whole_word"):
            parts = [rf"(?<!\w){part}(?!\w)" for part in parts]
        source = "|".join(parts)
    if not source:
        return None
    try:
        return re.compile(source, flags | re.MULTILINE)
    except re.error:
        return None


def _excerpt(text, width=160):
    text = _tidy(text)
    if len(text) > width:
        return text[:width - 1] + "…"
    return text


def _region_lines(region):
    blocks = ([region.heading] if region.heading else []) + region.blocks
    return [(block, clean(block.text)) for block in blocks if block.text.strip()]


# ---- Checks ----

def run_manual(context, settings):
    return RuleResult("manual", [])


def check_text_present(context, settings):
    region = _region(context, settings.get("region"))
    if region is None:
        return _region_missing(context, settings.get("region"))
    texts, problem = _expected_texts(context, settings)
    if problem:
        return problem
    lines = [text for _, text in _region_lines(region)]
    haystack = _normalise(" ".join(lines), settings)
    absent = [text for text in texts if _normalise(text, settings) not in haystack]
    if not absent or (settings.get("require") == "any" and len(absent) < len(texts)):
        return _passed()
    findings = []
    for text in absent:
        # Show the nearest line, so a small difference is easy to spot.
        closest = difflib.get_close_matches(_tidy(text), [_tidy(line) for line in lines], n=1, cutoff=0.6)
        findings.append(Finding(
            "formatting.text_missing_closest" if closest else "formatting.text_missing",
            {"expected": _excerpt(text, 300), "region": _region_label(context, settings.get("region"))},
            _excerpt(closest[0], 300) if closest else None,
        ))
    return _failed(findings)


def check_text_absent(context, settings):
    pattern = _text_pattern(settings)
    if pattern is None:
        return RuleResult("skipped", [Finding("formatting.rule_incomplete", {"setting": "text"}, None)])
    if settings.get("value"):
        value = _fact_value(context, settings["value"])
        if value is None:
            return _facts_missing([settings["value"]])
        candidates = [value]
    else:
        region = _region(context, settings.get("region"))
        if region is None:
            return _region_missing(context, settings.get("region"))
        candidates = [text for _, text in _region_lines(region)]
    findings = []
    for text in candidates:
        match = pattern.search(text)
        if match:
            findings.append(Finding("formatting.text_unwanted", {"found": match.group(0)}, _excerpt(text)))
    if findings:
        return _failed(findings)
    return _passed()


def check_values_equal(context, settings):
    keys = _as_list(settings.get("values"))
    missing = [key for key in keys if _fact_value(context, key) is None]
    if missing:
        return _facts_missing(missing)
    values = {key: _fact_value(context, key) for key in keys}
    if len({_normalise(value, settings) for value in values.values()}) == 1:
        return _passed()
    return _failed([
        Finding("formatting.value_shown", {"fact": _fact_label(key)}, _excerpt(value, 300))
        for key, value in values.items()
    ])


def _isbn_is_valid(text):
    digits = text.replace("-", "").replace(" ", "").upper()
    if len(digits) == 13 and digits.isdigit():
        total = sum(int(digit) * (1 if position % 2 == 0 else 3) for position, digit in enumerate(digits))
        return total % 10 == 0
    if len(digits) == 10 and digits[:9].isdigit() and (digits[9].isdigit() or digits[9] == "X"):
        total = sum((10 - position) * (10 if digit == "X" else int(digit)) for position, digit in enumerate(digits))
        return total % 11 == 0
    return False


_FORMATS = {
    "isbn": _isbn_is_valid,
    "doi": lambda text: bool(_DOI.match(text)),
    "year": lambda text: bool(re.fullmatch(r"(?:19|20)\d{2}", text)),
    "number": lambda text: text.isdigit(),
}


def check_value_is(context, settings):
    key = settings.get("value")
    value = _fact_value(context, key)
    if value is None:
        when_missing = settings.get("when_missing", "check_this")
        if when_missing == "pass":
            return _passed()
        if when_missing == "problem":
            return _failed([Finding("formatting.fact_not_found", {"fact": _fact_label(key)}, None)])
        return _facts_missing([key])

    if settings.get("equals") is not None:
        expected, missing = _fill(str(settings["equals"]), context)
        if missing:
            return _facts_missing(missing)
        if _normalise(value, settings) != _normalise(expected, settings):
            return _failed([Finding("formatting.value_expected", {"fact": _fact_label(key), "expected": expected, "found": value}, None)])
    if settings.get("pattern"):
        pattern = _text_pattern({"pattern": settings["pattern"], "ignore_case": settings.get("ignore_case")})
        if pattern is None or not pattern.search(value):
            return _failed([Finding("formatting.value_wrong_form", {"fact": _fact_label(key)}, _excerpt(value, 300))])
    if settings.get("format") and not _FORMATS[settings["format"]](_tidy(value)):
        return _failed([Finding("formatting.value_wrong_form", {"fact": _fact_label(key)}, _excerpt(value, 300))])
    return _passed()


def check_lookup_match(context, settings):
    key = settings.get("value")
    value = _fact_value(context, key)
    if value is None:
        return _facts_missing([key])
    texts, problem = _expected_texts(context, settings)
    if problem:
        return problem
    if _normalise(value, settings) == _normalise(texts[0], settings):
        return _passed()
    return _failed([Finding("formatting.value_expected", {"fact": _fact_label(key), "expected": texts[0], "found": value}, None)])


def _region_pages(region):
    blocks = ([region.heading] if region.heading else []) + region.blocks
    return {block.page for block in blocks if block.text.strip()}


def check_region_present(context, settings):
    key = settings.get("region")
    region = _region(context, key)
    if region is None:
        return _failed([Finding("formatting.region_not_found", {"region": _region_label(context, key)}, None)])
    findings = []
    for other_key in _as_list(settings.get("separate_from")):
        other = _region(context, other_key)
        if other is not None and _region_pages(region) & _region_pages(other):
            findings.append(Finding(
                "formatting.region_shares_page",
                {"region": _region_label(context, key), "other": _region_label(context, other_key)}, None,
            ))
    if findings:
        return _failed(findings)
    return _passed()


def _position(context, kind, key):
    if kind == "regions":
        region = _region(context, key)
        if region is None:
            return None
        return ((region.heading or region.blocks[0]).index, 0)
    fact = context.facts.get(key)
    if fact is None or not fact.found or fact.block is None:
        return None
    # Several values can share a line (catalogue number, ISBN, ISSN).
    return (fact.block.index, fact.block.text.find(str(fact.value)))


def check_order(context, settings):
    kind = "regions" if settings.get("regions") else "facts"
    keys = _as_list(settings.get(kind))
    positions = [(key, _position(context, kind, key)) for key in keys]
    missing = [key for key, position in positions if position is None]
    if missing and not settings.get("skip_missing", True):
        if kind == "regions":
            return _region_missing(context, missing[0])
        return _facts_missing(missing)
    present = [(key, position) for key, position in positions if position is not None]
    for (first, first_position), (second, second_position) in zip(present, present[1:]):
        if second_position < first_position:
            label = _region_label if kind == "regions" else lambda _, key: _fact_label(key)
            return _failed([Finding(
                "formatting.wrong_order",
                {"first": label(context, first), "second": label(context, second)}, None,
            )])
    return _passed()


def check_page_numbering(context, settings):
    key = settings.get("region")
    region = _region(context, key)
    if region is None:
        return _region_missing(context, key)
    pages = context.snapshot.pages
    page = pages[min(_region_pages(region) or {1}) - 1]
    section = context.snapshot.sections[min(page.section, len(context.snapshot.sections) - 1)]
    label = _region_label(context, key)
    findings = []
    if settings.get("shown") is True and not page.shown:
        findings.append(Finding("formatting.page_number_hidden", {"region": label}, None))
    if settings.get("shown") is False and page.shown:
        findings.append(Finding("formatting.page_number_shown", {"region": label, "found": page.label}, None))
    if page.shown or not settings.get("only_if_shown"):
        if settings.get("label") and page.label != settings["label"]:
            findings.append(Finding("formatting.page_number_wrong", {"region": label, "expected": settings["label"], "found": page.label}, None))
        if settings.get("format") == "roman" and section.number_format not in _ROMAN_FORMATS:
            findings.append(Finding("formatting.page_number_not_roman", {"region": label, "found": page.label}, None))
        if settings.get("format") == "arabic" and section.number_format in _ROMAN_FORMATS:
            findings.append(Finding("formatting.page_number_not_arabic", {"region": label, "found": page.label}, None))
        if settings.get("continues") and page.number > 1 and page.value != pages[page.number - 2].value + 1:
            findings.append(Finding("formatting.page_number_restarts", {"region": label, "found": page.label}, None))
    if settings.get("through_end"):
        hidden = [later for later in pages[page.number - 1:] if not later.shown]
        if hidden:
            findings.append(Finding("formatting.pages_without_number", {"count": len(hidden), "region": label}, None))
    if findings:
        return _failed(findings)
    return _passed()


def check_word_count(context, settings):
    key = settings.get("region")
    region = _region(context, key)
    if region is None:
        return _region_missing(context, key)
    paragraphs = [block for block in region.blocks if block.text.strip()][settings.get("skip_paragraphs") or 0:]
    count = sum(len(block.text.split()) for block in paragraphs)
    minimum = settings.get("min")
    maximum = settings.get("max")
    if (minimum is not None and count < minimum) or (maximum is not None and count > maximum):
        return _failed([Finding(
            "formatting.word_count",
            {"region": _region_label(context, key), "count": count, "min": minimum or 0, "max": maximum or "∞"}, None,
        )])
    return _passed()


def check_toc(context, settings):
    key = settings.get("region")
    region = _region(context, key)
    if region is None:
        return RuleResult("skipped", [Finding("formatting.region_not_found", {"region": _region_label(context, key)}, None)])
    entries = [block for block in region.blocks if block.text.strip()]
    if not entries:
        return _unsure("formatting.toc_empty")
    entry_keys = [heading_key(block.text.split("\t")[0]) for block in entries]
    levels = settings.get("levels") or 3
    findings = []
    for region_key in _as_list(settings.get("headings_in")):
        content = _region(context, region_key)
        if content is None:
            continue
        headings = ([content.heading] if content.heading else []) + [block for block in content.blocks if is_heading_like(block)]
        for heading in headings:
            wanted = heading_key(heading.text)
            if (heading.heading_level or 1) <= levels and not any(entry == wanted or entry.endswith(" " + wanted) for entry in entry_keys):
                findings.append(Finding("formatting.toc_heading_missing", {}, _excerpt(heading.text)))
    if settings.get("linked"):
        # Word builds links either as hyperlinks or with the TOC field's \h switch.
        instructions = " ".join(node.text or "" for block in region.blocks for node in block.element.iter(_INSTR_TEXT))
        field_links = "TOC" in instructions and "\\h" in instructions
        unlinked = [block for block in entries if next(block.element.iter(_HYPERLINK), None) is None]
        if unlinked and not field_links:
            findings.append(Finding("formatting.toc_not_linked", {"count": len(unlinked)}, _excerpt(unlinked[0].text)))
    if findings:
        return _failed(findings)
    return _passed()


def check_matches_reference(context, settings):
    key = settings.get("region")
    region = _region(context, key)
    if region is None:
        return _region_missing(context, key)
    texts, problem = _expected_texts(context, settings)
    if problem:
        return problem
    ignored = [pattern for pattern in (_text_pattern({"pattern": source}) for source in _as_list(settings.get("ignore"))) if pattern]
    strictness = {"ignore_case": settings.get("strictness") == "ignore_case"}

    expected = [line for text in texts for line in clean(text).split("\n") if line.strip()]
    actual = [line for _, text in _region_lines(region) for line in text.split("\n") if line.strip()]
    actual = [line for line in actual if not any(pattern.search(line) for pattern in ignored)]
    if settings.get("strictness") == "exact":
        expected_keys, actual_keys = expected, actual
    else:
        expected_keys = [_normalise(line, strictness) for line in expected]
        actual_keys = [_normalise(line, strictness) for line in actual]

    findings = []
    matcher = difflib.SequenceMatcher(None, expected_keys, actual_keys, autojunk=False)
    for tag, expected_start, expected_end, actual_start, actual_end in matcher.get_opcodes():
        if tag == "replace":
            for offset in range(max(expected_end - expected_start, actual_end - actual_start)):
                wanted = expected[expected_start + offset] if expected_start + offset < expected_end else None
                found = actual[actual_start + offset] if actual_start + offset < actual_end else None
                if wanted and found:
                    findings.append(Finding("formatting.reference_differs", {"expected": _excerpt(wanted, 300)}, _excerpt(found, 300)))
                elif wanted:
                    findings.append(Finding("formatting.reference_missing", {"expected": _excerpt(wanted, 300)}, None))
                elif not settings.get("allow_extra"):
                    findings.append(Finding("formatting.reference_extra", {}, _excerpt(found, 300)))
        elif tag == "delete":
            for wanted in expected[expected_start:expected_end]:
                findings.append(Finding("formatting.reference_missing", {"expected": _excerpt(wanted, 300)}, None))
        elif tag == "insert" and not settings.get("allow_extra"):
            for found in actual[actual_start:actual_end]:
                findings.append(Finding("formatting.reference_extra", {}, _excerpt(found, 300)))
    if findings:
        return _failed(findings)
    return _passed()


# ---- Fixes ----

def _replace_in_paragraph(paragraph, pattern, replacement):
    # A match can straddle several runs. The replacement goes where the match
    # starts and the rest of the match is cut from the runs that follow, so
    # formatting outside the match is untouched.
    nodes = list(paragraph.iter(_T))
    text = "".join(node.text or "" for node in nodes)
    matches = [match for match in pattern.finditer(text) if match.group(0) not in ("", replacement)]
    # Right to left, so earlier matches keep their positions.
    for match in reversed(matches):
        node_start = 0
        placed = False
        for node in nodes:
            node_text = node.text or ""
            start = max(match.start() - node_start, 0)
            end = min(match.end() - node_start, len(node_text))
            node_start += len(node_text)
            if start >= end:
                continue
            node.text = node_text[:start] + ("" if placed else replacement) + node_text[end:]
            node.set(_XML_SPACE, "preserve")
            placed = True
    return len(matches)


def fix_replace_text(context, settings):
    key = settings.get("region")
    region = _region(context, key)
    if region is None:
        return _region_missing(context, key), None
    pattern = _text_pattern({
        "text": settings.get("find"), "pattern": settings.get("pattern"),
        "whole_word": settings.get("whole_word", True), "ignore_case": settings.get("ignore_case"),
    })
    if pattern is None:
        return RuleResult("skipped", [Finding("formatting.rule_incomplete", {"setting": "find"}, None)]), None
    where = settings.get("in", "both")
    blocks = []
    if where in ("heading", "both") and region.heading is not None:
        blocks.append(region.heading)
    if where in ("blocks", "both"):
        blocks.extend(region.blocks)
    replacement = str(settings.get("replace") or "")
    count = sum(_replace_in_paragraph(block.element, pattern, replacement) for block in blocks)
    if count == 0:
        return _passed(), None
    finding = Finding(
        "formatting.replaced",
        {"count": count, "replace": replacement, "region": _region_label(context, key)}, None,
    )
    return RuleResult("fixed", [finding]), None


def _pass_cleanup(context, settings):
    docx_bytes, summary = format_document_bytes(context.docx_bytes)
    return docx_bytes, sum(summary["fixes"].values())


# A setting can name what the user chose ("{template}") in place of a value.
def _chosen(context, settings, key):
    value = settings.get(key)
    if not value:
        return value
    return _fill(value, context)[0]


def _pass_template_styles(context, settings):
    docx_bytes, summary = apply_format_spec_bytes(context.docx_bytes, _chosen(context, settings, "template"))
    return docx_bytes, summary["styles_created"] + summary["styles_updated"] + summary["sections_adjusted"]


def _pass_localize(context, settings):
    docx_bytes, summary = localize_document_bytes(
        context.docx_bytes, _chosen(context, settings, "language") or _language(context),
    )
    return docx_bytes, sum(summary["fixes"].values())


def _pass_finalize(context, settings):
    docx_bytes, summary = finalize_document_bytes(context.docx_bytes)
    return docx_bytes, summary["languages_set"] + int(bool(summary["fields_flagged"]))


PASSES = {
    "cleanup": _pass_cleanup,
    "template_styles": _pass_template_styles,
    "localize": _pass_localize,
    "finalize": _pass_finalize,
}


def fix_run_pass(context, settings):
    run = PASSES.get(settings.get("pass"))
    if run is None:
        return RuleResult("skipped", [Finding("formatting.rule_incomplete", {"setting": "pass"}, None)]), None
    docx_bytes, changes = run(context, settings)
    if changes == 0:
        return _passed(), None
    return RuleResult("fixed", [Finding("formatting.pass_changes", {"count": changes}, None)]), docx_bytes


def _set_paragraph_text(paragraph, text):
    nodes = list(paragraph.iter(_T))
    nodes[0].text = text
    nodes[0].set(_XML_SPACE, "preserve")
    for node in nodes[1:]:
        node.text = ""


def _text_run(text, like=None):
    # A new run holding only text, with the character formatting of "like".
    run = copy.deepcopy(like) if like is not None else OxmlElement("w:r")
    for child in list(run):
        if child.tag != _RPR:
            run.remove(child)
    node = OxmlElement("w:t")
    node.text = text
    node.set(_XML_SPACE, "preserve")
    run.append(node)
    return run


def _append_to_paragraph(paragraph, text):
    nodes = list(paragraph.iter(_T))
    if nodes:
        nodes[-1].text = (nodes[-1].text or "") + text
        nodes[-1].set(_XML_SPACE, "preserve")
        return
    paragraph.append(_text_run(text.strip()))


def _add_paragraph_after(paragraph, text):
    # Same paragraph formatting as the line above it. A section break lives in
    # paragraph properties and must not be copied with them.
    new = copy.deepcopy(paragraph)
    first_run = next((child for child in new if child.tag == _R), None)
    for child in list(new):
        if child.tag != _PPR:
            new.remove(child)
    for properties in new.iter(_PPR):
        for section in properties.findall(_SECT_PR):
            properties.remove(section)
    new.append(_text_run(text, first_run))
    paragraph.addnext(new)


# Writes a value at an anchor: the paragraph in the region that matches
# "anchor". "placement" is "append" (at the end of that paragraph) or
# "line_after" (as the next line). A "placeholder" left over from the template
# is replaced; a different value already there ("conflict") is never touched,
# and a value that is not in the expected "format" is never written.
def fix_insert_value(context, settings):
    key = settings.get("region")
    region = _region(context, key)
    if region is None:
        return _region_missing(context, key), None
    value, missing = _fill(str(settings.get("text") or ""), context)
    if missing:
        return _facts_missing(missing), None
    if settings.get("format") in _FORMATS and not _FORMATS[settings["format"]](_tidy(value)):
        return _unsure("formatting.insert_wrong_form", value=value), None
    anchor = _text_pattern({"pattern": settings.get("anchor")})
    if anchor is None:
        return RuleResult("skipped", [Finding("formatting.rule_incomplete", {"setting": "anchor"}, None)]), None
    label = _region_label(context, key)
    blocks = [block for block in region.blocks if block.text.strip()]
    position = next((index for index, block in enumerate(blocks) if anchor.search(clean(block.text))), None)
    if position is None:
        return _unsure("formatting.anchor_not_found", region=label, value=value), None

    line_after = settings.get("placement") == "line_after"
    target = blocks[position]
    if line_after:
        target = blocks[position + 1] if position + 1 < len(blocks) else None
    placeholder = str(settings.get("placeholder") or "")
    conflict = _text_pattern({"pattern": settings.get("conflict")})
    target_text = _tidy(target.text) if target is not None else ""

    if value in target_text:
        return _passed(), None
    if conflict is not None and conflict.search(target_text):
        return RuleResult("check_this", [
            Finding("formatting.insert_conflict", {"value": value, "region": label}, _excerpt(target_text, 300)),
        ]), None

    if line_after and placeholder and target_text == placeholder:
        _set_paragraph_text(target.element, value)
    elif line_after:
        _add_paragraph_after(blocks[position].element, value)
    elif placeholder and re.search(rf"(?<!\w){re.escape(placeholder)}\s*$", target_text):
        _replace_in_paragraph(target.element, re.compile(rf"(?<!\w){re.escape(placeholder)}(?=\s*$)"), value)
    else:
        _append_to_paragraph(target.element, " " + value)
    return RuleResult("fixed", [Finding("formatting.inserted", {"value": value, "region": label}, None)]), None


# ---- Manual items that show values, and includes ----

# A tick box with values to copy beneath it. Each item has a label and a text
# that may contain facts ("{first_author_surname} {current_year}").
def run_show_facts(context, settings):
    findings = []
    for item in settings.get("items") or []:
        text, missing = _fill(str(item.get("text") or ""), context)
        if missing:
            findings.append(Finding("formatting.copy_missing", {"label": item.get("label") or ""}, None))
        else:
            findings.append(Finding("formatting.copy_value", {"label": item.get("label") or ""}, _tidy(text)))
    return RuleResult("manual", findings)


# An include is replaced by the other workflow's stages before the run
# (definitions.expand_includes). One that is still here names a workflow that
# is missing, unpublished, or itself included from somewhere.
def run_include(context, settings):
    return RuleResult("skipped", [Finding("formatting.include_missing", {"workflow": settings.get("workflow")}, None)])


def save_document(context):
    buffer = io.BytesIO()
    context.snapshot.document.save(buffer)
    return buffer.getvalue()


RULE_TYPES = {
    "manual": RuleType("manual", ("manual",), [], set(), run_manual),
    "text_present": RuleType(
        "text_present", ("check",),
        [
            Setting("region", "region", True, None),
            Setting("text", "texts", False, None),
            Setting("list", "reference_list", False, None),
            Setting("where", "column_matches", False, None),
            Setting("column", "list_column", False, None),
            Setting("require", "choice", False, "all"),
            Setting("ignore_case", "yes_no", False, False),
        ],
        set(), check_text_present,
    ),
    "text_absent": RuleType(
        "text_absent", ("check",),
        [
            Setting("region", "region", False, None),
            Setting("value", "fact", False, None),
            Setting("text", "texts", False, None),
            Setting("pattern", "pattern", False, None),
            Setting("whole_word", "yes_no", False, False),
            Setting("ignore_case", "yes_no", False, False),
        ],
        set(), check_text_absent,
    ),
    "values_equal": RuleType(
        "values_equal", ("check",),
        [
            Setting("values", "facts", True, None),
            Setting("ignore_case", "yes_no", False, False),
            Setting("ignore_punctuation", "yes_no", False, False),
            Setting("ignore_spaces", "yes_no", False, False),
        ],
        set(), check_values_equal,
    ),
    "value_is": RuleType(
        "value_is", ("check",),
        [
            Setting("value", "fact", True, None),
            Setting("equals", "text", False, None),
            Setting("pattern", "pattern", False, None),
            Setting("format", "choice", False, None),
            Setting("when_missing", "choice", False, "check_this"),
            Setting("ignore_case", "yes_no", False, False),
        ],
        set(), check_value_is,
    ),
    "lookup_match": RuleType(
        "lookup_match", ("check",),
        [
            Setting("value", "fact", True, None),
            Setting("list", "reference_list", True, None),
            Setting("where", "column_matches", True, None),
            Setting("column", "list_column", True, None),
            Setting("ignore_spaces", "yes_no", False, False),
            Setting("ignore_case", "yes_no", False, False),
        ],
        set(), check_lookup_match,
    ),
    "region_present": RuleType(
        "region_present", ("check",),
        [Setting("region", "region", True, None), Setting("separate_from", "regions", False, None)],
        set(), check_region_present,
    ),
    "order": RuleType(
        "order", ("check",),
        [
            Setting("regions", "regions", False, None),
            Setting("facts", "facts", False, None),
            Setting("skip_missing", "yes_no", False, True),
        ],
        set(), check_order,
    ),
    "page_numbering": RuleType(
        "page_numbering", ("check",),
        [
            Setting("region", "region", True, None),
            Setting("shown", "yes_no", False, None),
            Setting("only_if_shown", "yes_no", False, False),
            Setting("label", "text", False, None),
            Setting("format", "choice", False, None),
            Setting("continues", "yes_no", False, False),
            Setting("through_end", "yes_no", False, False),
        ],
        set(), check_page_numbering,
    ),
    "word_count": RuleType(
        "word_count", ("check",),
        [
            Setting("region", "region", True, None),
            Setting("min", "number", False, None),
            Setting("max", "number", False, None),
            Setting("skip_paragraphs", "number", False, 0),
        ],
        set(), check_word_count,
    ),
    "toc": RuleType(
        "toc", ("check",),
        [
            Setting("region", "region", True, None),
            Setting("headings_in", "regions", False, None),
            Setting("levels", "number", False, 3),
            Setting("linked", "yes_no", False, False),
        ],
        set(), check_toc,
    ),
    "matches_reference": RuleType(
        "matches_reference", ("check",),
        [
            Setting("region", "region", True, None),
            Setting("text", "texts", False, None),
            Setting("list", "reference_list", False, None),
            Setting("where", "column_matches", False, None),
            Setting("column", "list_column", False, None),
            Setting("ignore", "pattern", False, None),
            Setting("strictness", "choice", False, "ignore_spacing"),
            Setting("allow_extra", "yes_no", False, False),
        ],
        set(), check_matches_reference,
    ),
    "replace_text": RuleType(
        "replace_text", ("fix",),
        [
            Setting("region", "region", True, None),
            Setting("find", "texts", False, None),
            Setting("pattern", "pattern", False, None),
            Setting("replace", "text", True, None),
            Setting("in", "choice", False, "both"),
            Setting("whole_word", "yes_no", False, True),
            Setting("ignore_case", "yes_no", False, False),
        ],
        set(), fix_replace_text,
    ),
    "run_pass": RuleType(
        "run_pass", ("fix",),
        [
            Setting("pass", "choice", True, None),
            Setting("template", "choice", False, None),
            Setting("language", "choice", False, None),
        ],
        set(), fix_run_pass,
    ),
    "insert_value": RuleType(
        "insert_value", ("fix",),
        [
            Setting("region", "region", True, None),
            Setting("text", "text", True, None),
            Setting("anchor", "pattern", True, None),
            Setting("placement", "choice", False, "append"),
            Setting("placeholder", "text", False, None),
            Setting("conflict", "pattern", False, None),
            Setting("format", "choice", False, None),
        ],
        set(), fix_insert_value,
    ),
    "show_facts": RuleType(
        "show_facts", ("manual",),
        [Setting("items", "labelled_texts", True, None)],
        set(), run_show_facts,
    ),
    "include": RuleType(
        "include", ("check",),
        [Setting("workflow", "workflow", True, None)],
        set(), run_include,
    ),
}


# What a "choice" setting can be set to, by rule type and setting. The
# templates a run_pass can apply are read from the template folder instead.
SETTING_CHOICES = {
    ("text_present", "require"): ("all", "any"),
    ("value_is", "format"): tuple(_FORMATS),
    ("value_is", "when_missing"): ("check_this", "problem", "pass"),
    ("page_numbering", "format"): ("roman", "arabic"),
    ("matches_reference", "strictness"): ("ignore_spacing", "ignore_case", "exact"),
    ("replace_text", "in"): ("both", "heading", "blocks"),
    ("run_pass", "pass"): tuple(PASSES),
    ("run_pass", "language"): ("en", "fr"),
    ("insert_value", "placement"): ("append", "line_after"),
    ("insert_value", "format"): tuple(_FORMATS),
}


# Plain-language problems with one rule's type, mode, and required settings.
# Shared by validation (before publishing) and the runner (a definition can go
# stale when the app changes underneath it).
def rule_problems(rule):
    rule_type = RULE_TYPES.get(rule.get("type"))
    if rule_type is None:
        return [("formatting.rule_unknown_type", {"type": rule.get("type")})]
    if rule.get("mode") not in rule_type.modes:
        return [("formatting.rule_wrong_mode", {"type": rule_type.key})]
    settings = rule.get("settings") or {}
    return [
        ("formatting.rule_incomplete", {"setting": setting.key})
        for setting in rule_type.settings
        if setting.required and settings.get(setting.key) in (None, "", [], {})
    ]
