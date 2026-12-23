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
from src.doc_styler import apply_format_spec_bytes, available_templates
from src.formatting import document_look, elements, stray
from src.formatting.ai import build_message, parse_reply
from src.formatting.elements import list_item
from src.formatting.hand_set import clear_hand_set_bytes
from src.formatting.methods import heading_key, is_heading_like
from src.formatting.snapshot import clean, fold, unaccent
from src.formatting.apply_template import apply_template_bytes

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
# "text", "texts", "pattern", "choice", "number", "yes_no", "prompt".
Setting = namedtuple("Setting", ["key", "widget", "required", "default"])

# message is an i18n key and params its values, so a result can be shown in
# either language after the run. A param that is a {"en", "fr"} dict is
# resolved to the reader's language by the report. places are the paragraphs
# (Block.index) it is about, when they are known.
Finding = namedtuple("Finding", ["message", "params", "excerpt", "places"], defaults=((),))

# status — "pass" | "fail" | "check_this" | "fixed" | "manual" | "skipped".
# The runner turns "fail" into the rule's own severity.
# places — for a fix that changes formatting and not text: the paragraphs
#          (Block.index) it is about.
RuleResult = namedtuple("RuleResult", ["status", "findings", "places"], defaults=((),))

# labels — region key -> {"en", "fr"} label, for messages.
# second is the Context of the same publication in the other language, or
# None; templates is {template key: {language: what was read from it}}.
# ai puts a question to the model, (prompt name, message) -> answer, and is
# None when the run may not use the model.
Context = namedtuple(
    "Context", ["snapshot", "regions", "facts", "lists", "labels", "docx_bytes", "second", "templates", "ai"],
    defaults=(None, None, None),
)

MAX_FINDINGS = 30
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
    if len(findings) > MAX_FINDINGS:
        more = Finding("formatting.more_findings", {"count": len(findings) - MAX_FINDINGS}, None)
        return RuleResult("fail", [*findings[:MAX_FINDINGS], more])
    return RuleResult("fail", findings)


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
    # The first value in full and the others shortened from it: words may be
    # left out, but none added or moved.
    if settings.get("shortened"):
        full, *others = [_words(value) for value in values.values()]
        if all(_is_shortened(full, other) for other in others):
            return _passed()
    return _failed([
        Finding("formatting.value_shown", {"fact": _fact_label(key)}, _excerpt(value, 300))
        for key, value in values.items()
    ])


def _words(text):
    return unaccent(fold(clean(text))).translate(_PUNCTUATION).split()


def _is_shortened(full, shortened):
    remaining = iter(full)
    return bool(shortened) and all(word in remaining for word in shortened)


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


def _sort_words(text):
    return unaccent(fold(clean(text))).translate(_PUNCTUATION).split()


_REFERENCE_AUTHORS = re.compile(r"^(.{1,300}?)[\s.,]+((?:1[6-9]|20)\d{2}[a-z]?|n\.d\.|in press|sous presse)\b", re.IGNORECASE)
# The last author's final period goes with the year ("Mate, B.R. 2005").
_INITIALS = re.compile(r"^(?:(?:[A-Z][a-z]?\.\s?-?)+[A-Z]?|[A-Z])$")
_CAPTION_START = re.compile(r"^(?:table|tableau|figure)\s+[a-z]?\d", re.IGNORECASE)
# A second author can be written "R.A. Myers" or "Myers, R.A."; both sort as Myers.
_LEADING_INITIALS = re.compile(r"^(?:[A-Z]\.\s?-?)+\s*")


# Where a reference sorts: by first author (surname and initials); then one
# author before two, and two before three or more; two authors by the second
# surname, and the rest by year. None when the text is not a reference.
def _reference_key(text):
    match = _REFERENCE_AUTHORS.match(re.sub(r"\([^)]*\)", " ", clean(text)))
    if match is None or _CAPTION_START.match(clean(text)):
        return None
    names = [part.strip() for part in re.split(r",|&|\band\b|\bet\b", match.group(1)) if part.strip()]
    surnames = [name for name in names if not _INITIALS.match(name)]
    if not surnames:
        return None
    first = _sort_words(names[0])
    if len(names) > 1 and _INITIALS.match(names[1]):
        first.append("".join(_sort_words(names[1])))
    year = match.group(2).casefold()
    if len(surnames) == 2:
        return first, 1, _sort_words(_LEADING_INITIALS.sub("", surnames[1])), year
    return first, 0 if len(surnames) == 1 else 2, [], year


# The references of a region in the CSAS order (see _reference_key).
# Headings, table cells, and paragraphs that are not references are left out.
def _check_alphabetical(context, key):
    region = _region(context, key)
    if region is None:
        return _region_missing(context, key)
    entries = []
    for block in region.blocks:
        if block.text.strip() and block.heading_level is None and block.table is None:
            sort_key = _reference_key(block.text)
            if sort_key is not None:
                entries.append((block, sort_key))
    findings = [
        Finding("formatting.not_alphabetical", {"previous": _excerpt(clean(previous.text), 60)}, _excerpt(clean(entry.text)))
        for (previous, previous_key), (entry, entry_key) in zip(entries, entries[1:])
        if entry_key < previous_key
    ]
    if findings:
        return _failed(findings)
    return _passed()


# How a reference writes the authors after the first: "initials_first"
# (R.A. Myers) or "surname_first" (Myers, R.A.); "mixed" when it uses both,
# None when it has one author or isn't a reference.
def _later_author_format(text):
    match = _REFERENCE_AUTHORS.match(re.sub(r"\([^)]*\)", " ", clean(text)))
    if match is None or _CAPTION_START.match(clean(text)):
        return None
    names = [part.strip() for part in re.split(r",|&|\band\b|\bet\b", match.group(1)) if part.strip()]
    # The first author is always surname first; skip their initials too.
    start = 2 if len(names) > 1 and _INITIALS.match(names[1]) else 1
    formats = set()
    for name in names[start:]:
        if _INITIALS.match(name):
            formats.add("surname_first")
        elif _LEADING_INITIALS.match(name):
            formats.add("initials_first")
    if not formats:
        return None
    if len(formats) > 1:
        return "mixed"
    return formats.pop()


_AUTHOR_FORMAT_MESSAGES = {
    "initials_first": "formatting.authors_initials_first",
    "surname_first": "formatting.authors_surname_first",
    "mixed": "formatting.authors_mixed",
}


# The references of a region all write their later authors the same way. The
# way most of them use is taken as the right one.
def check_reference_authors(context, settings):
    key = settings.get("region")
    region = _region(context, key)
    if region is None:
        return _region_missing(context, key)
    entries = []
    for block in region.blocks:
        if block.text.strip() and block.heading_level is None and block.table is None:
            author_format = _later_author_format(block.text)
            if author_format is not None:
                entries.append((block, author_format))
    counts = {
        author_format: sum(1 for _, found in entries if found == author_format)
        for author_format in ("surname_first", "initials_first")
    }
    usual = max(counts, key=counts.get)
    findings = [
        Finding(_AUTHOR_FORMAT_MESSAGES[author_format], {}, _excerpt(clean(block.text)))
        for block, author_format in entries
        if author_format != usual
    ]
    if findings:
        return _failed(findings)
    return _passed()


def check_order(context, settings):
    if settings.get("alphabetical"):
        result = _check_alphabetical(context, settings["alphabetical"])
        if result.status != "pass" or not (settings.get("regions") or settings.get("facts")):
            return result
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
    # Pages are counted from explicit breaks only, so a region with no break
    # before it is counted on page 1, where numbering cannot continue.
    if settings.get("continues") and page.number == 1:
        return _unsure("formatting.page_unknown", region=label)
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
        if settings.get("format") == "lower_roman" and section.number_format != "lowerRoman":
            findings.append(Finding("formatting.page_number_not_lower_roman", {"region": label, "found": page.label}, None))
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


# The text of the same part of the template in use for the document's type
# and language, or None when there is no such template or part.
def _template_text(context, settings):
    template_key = _fact_value(context, settings.get("template"))
    derived = (context.templates.get(template_key) or {}).get(_language(context)) if template_key else None
    return ((derived or {}).get("regions") or {}).get(settings.get("region"))


def check_matches_reference(context, settings):
    key = settings.get("region")
    region = _region(context, key)
    if region is None:
        return _region_missing(context, key)
    # A stored template wins; the text or list, when given, stands in until
    # one is uploaded.
    template_text = _template_text(context, settings) if settings.get("template") else None
    if template_text is not None:
        texts = [template_text]
    elif settings.get("template") and not settings.get("list") and not settings.get("text"):
        if _fact_value(context, settings["template"]) is None:
            return _facts_missing([settings["template"]])
        return _unsure("formatting.no_template_text", region=_region_label(context, key))
    else:
        texts, problem = _expected_texts(context, settings)
        if problem:
            return problem
    ignored = [pattern for pattern in (_text_pattern({"pattern": source}) for source in _as_list(settings.get("ignore"))) if pattern]
    strictness = {"ignore_case": settings.get("strictness") == "ignore_case"}

    expected = [line for text in texts for line in clean(text).split("\n") if line.strip()]
    # A template holds the lines this rule leaves to others (a year, a
    # number), so what is ignored is left out of both sides.
    expected = [line for line in expected if not any(pattern.search(line) for pattern in ignored)]
    lines = _region_lines(region)
    # A template's text leaves out the part's heading.
    if template_text is not None and region.heading is not None:
        lines = [(block, text) for block, text in lines if block is not region.heading]
    actual = [line for _, text in lines for line in text.split("\n") if line.strip()]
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
    # The replacement may hold values ("{report_number_input}").
    replacement, missing = _fill(str(settings.get("replace") or ""), context)
    if missing:
        return _facts_missing(missing), None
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


# The value that stands for the template of the document's own type and language.
OWN_TEMPLATE = "document_type"
# The style sheet (doc_styler) that goes with each CSAS template.
_TEMPLATE_SPECS = {
    "sar": "advisory_response_report", "srr": "advisory_response_report",
    "fsar": "advisory_response_report", "fsrr": "advisory_response_report",
    "res": "research_document",
}


# What to apply is a CSAS style sheet by name, OWN_TEMPLATE, or a template in
# use as "publication type/template key".
def _pass_template_styles(context, settings):
    chosen = _chosen(context, settings, "template")
    if chosen in available_templates():
        docx_bytes, summary = apply_format_spec_bytes(context.docx_bytes, chosen)
        return docx_bytes, summary["styles_created"] + summary["styles_updated"] + summary["sections_adjusted"]
    template_key = _fact_value(context, "template") if chosen == OWN_TEMPLATE else chosen
    template = _template_formatting(context, template_key)
    if template is None:
        return None
    docx_bytes, summary = apply_template_bytes(
        context.docx_bytes, template, _TEMPLATE_SPECS.get(template_key.removeprefix("csas/")),
    )
    return docx_bytes, summary["pages"] + summary["styles"] + len(summary["places"]), summary["places"]


def _pass_blank_paragraphs(context, settings):
    return stray.remove_blank_paragraphs_bytes(context.docx_bytes)


def _pass_tidy_text(context, settings):
    return stray.tidy_text_bytes(context.docx_bytes)


def _pass_hand_set(context, settings):
    docx_bytes, summary = clear_hand_set_bytes(context.docx_bytes)
    return docx_bytes, len(summary["places"]), summary["places"]


def _pass_localize(context, settings):
    docx_bytes, summary = localize_document_bytes(
        context.docx_bytes, _chosen(context, settings, "language") or _language(context),
    )
    return docx_bytes, sum(summary["fixes"].values())


def _pass_finalize(context, settings):
    docx_bytes, summary = finalize_document_bytes(context.docx_bytes)
    return docx_bytes, summary["languages_set"] + int(bool(summary["fields_flagged"]))


# pass -> function(context, settings) -> (docx_bytes, how many changes), and
# the paragraphs changed (see RuleResult.places) when the pass knows them.
PASSES = {
    "cleanup": _pass_cleanup,
    "blank_paragraphs": _pass_blank_paragraphs,
    "tidy_text": _pass_tidy_text,
    "template_styles": _pass_template_styles,
    "hand_set": _pass_hand_set,
    "localize": _pass_localize,
    "finalize": _pass_finalize,
}


def fix_run_pass(context, settings):
    run = PASSES.get(settings.get("pass"))
    if run is None:
        return RuleResult("skipped", [Finding("formatting.rule_incomplete", {"setting": "pass"}, None)]), None
    outcome = run(context, settings)
    if outcome is None:
        return RuleResult("skipped", [Finding("formatting.no_template_formatting", {}, None)]), None
    docx_bytes, changes, *places = outcome
    if changes == 0:
        return _passed(), None
    finding = Finding("formatting.pass_changes", {"count": changes}, None)
    return RuleResult("fixed", [finding], places[0] if places else ()), docx_bytes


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


# ---- Questions put to the model ----

# Sends the chosen values and parts of the document with the rule's question.
# The model's judgment is never a "problem": what it finds is for a person to
# look at.
def check_ai(context, settings):
    parts = []
    for key in _as_list(settings.get("values")):
        value = _fact_value(context, key)
        if value is not None:
            parts.append((_fact_label(key), value))
    show_formatting = bool(settings.get("show_formatting"))
    for key in _as_list(settings.get("regions")):
        region = _region(context, key)
        blocks = [block for block in region.blocks if block.text.strip()] if region is not None else []
        if show_formatting:
            text = "\n".join(clean(elements.marked_text(context.snapshot.document, block)) for block in blocks)
        else:
            text = "\n".join(clean(block.text) for block in blocks)
        if text:
            parts.append((_region_label(context, key)["en"], text))
    if not parts:
        return _unsure("formatting.ai_nothing_to_send")
    message = build_message(str(settings.get("question") or ""), _language(context), parts, show_formatting)
    verdict, findings = parse_reply(context.ai(settings.get("prompt"), message))
    if verdict is None:
        return _unsure("formatting.ai_unreadable")
    if verdict == "ok":
        return _passed()
    if not findings:
        return _unsure("formatting.ai_unsure")
    return RuleResult(
        "check_this", [Finding("formatting.ai_finding", {"note": note}, quote) for quote, note in findings][:MAX_FINDINGS],
    )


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


# ---- Structure of headings and lists ----

def _blocks_in(context, settings):
    key = settings.get("region")
    if not key:
        return context.snapshot.blocks, None
    region = _region(context, key)
    if region is None:
        return None, _region_missing(context, key)
    return region.blocks, None


# Where to say something about paragraphs with no text of their own: on the
# text before each, or after it at the start.
def _places_before(context, blocks):
    places = []
    for block in blocks:
        nearby = [*reversed(context.snapshot.blocks[:block.index]), *context.snapshot.blocks[block.index:]]
        filled = next((other.index for other in nearby if other.text.strip()), None)
        if filled is not None and filled not in places:
            places.append(filled)
    return tuple(places)


def _levels(text):
    return {int(level) for level in re.findall(r"\d", str(text or ""))}


def check_heading_structure(context, settings):
    blocks, problem = _blocks_in(context, settings)
    if problem is not None:
        return problem
    leave_out = _text_pattern({"pattern": settings.get("except"), "ignore_case": True})
    headings = [
        block for block in blocks
        if block.heading_level is not None and (leave_out is None or not leave_out.search(clean(block.text)))
    ]
    uppercase_levels = _levels(settings.get("uppercase_levels"))
    findings = []
    empty = [block for block in headings if not block.text.strip()]
    if settings.get("no_empty", True) and empty:
        findings.append(Finding(
            "formatting.heading_empty", {"count": len(empty)}, None, _places_before(context, empty),
        ))
    previous = None
    for block in headings:
        text = _tidy(block.text)
        if not text:
            continue
        if settings.get("no_skipped_levels", True) and previous is not None and block.heading_level > previous + 1:
            findings.append(Finding(
                "formatting.heading_skips_level", {"from": previous, "to": block.heading_level}, _excerpt(text),
                (block.index,),
            ))
        previous = block.heading_level
        if settings.get("no_closing_punctuation") and text.endswith((".", ":", ";", ",")):
            findings.append(Finding("formatting.heading_punctuation", {}, _excerpt(text), (block.index,)))
        if block.heading_level in uppercase_levels and text != text.upper():
            findings.append(Finding("formatting.heading_not_uppercase", {"level": block.heading_level}, _excerpt(text)))
        # A style in capitals shows lowercase text in capitals on the page, but
        # the bookmarks and the PDF show what was typed.
        if (
            settings.get("caps_match_style") and text != text.upper()
            and elements.style_has_caps(context.snapshot.document, block)
        ):
            findings.append(Finding("formatting.heading_caps_style", {}, _excerpt(text)))
    if findings:
        return _failed(findings)
    return _passed()


def check_list_structure(context, settings):
    blocks, problem = _blocks_in(context, settings)
    if problem is not None:
        return problem
    findings = []
    list_styles = {fold(style) for style in _as_list(settings.get("styles")) if str(style).strip()}
    starred = {block.index for block in stray.typed_bullets(context.snapshot)} if list_styles else set()
    # One list is a run of list items with no ordinary paragraph between them.
    previous_level = None
    kinds = {}
    for block in blocks:
        if not block.text.strip():
            continue
        item = list_item(context.snapshot.document, block)
        if settings.get("no_inline_enumerations") and item is None and elements.inline_enumeration(block):
            findings.append(Finding("formatting.list_inline", {}, _excerpt(block.text)))
        if list_styles and item is None and (
                (block.table is None and elements.typed_bullet(block)) or block.index in starred):
            findings.append(Finding("formatting.list_typed_bullet", {}, _excerpt(block.text), (block.index,)))
        if list_styles and item is not None and fold(block.style or "") not in list_styles:
            findings.append(Finding(
                "formatting.list_style", {"style": block.style or ""}, _excerpt(block.text), (block.index,),
            ))
        if item is None:
            previous_level = None
            kinds = {}
            continue
        _, level, kind = item
        if settings.get("no_skipped_levels", True) and level > (-1 if previous_level is None else previous_level) + 1:
            findings.append(Finding("formatting.list_skips_level", {}, _excerpt(block.text), (block.index,)))
        if settings.get("no_mixed", True) and kinds.setdefault(level, kind) != kind:
            findings.append(Finding("formatting.list_mixed", {}, _excerpt(block.text), (block.index,)))
        previous_level = level
    if findings:
        return _failed(findings)
    return _passed()


# ---- Tables, figures, and links ----

# check -> (kind of element, function(snapshot, element) -> None or excerpt,
# message when it doesn't hold).
ELEMENT_CHECKS = {
    "table.header_row_repeats": ("table", elements.table_header_row_repeats, "formatting.el_table_header_row"),
    "table.no_blank_cells": ("table", elements.table_no_blank_cells, "formatting.el_table_blank_cells"),
    "table.wrapping_none": ("table", elements.table_wrapping_none, "formatting.el_table_wrapping"),
    "table.has_caption": ("table", elements.table_has_caption, "formatting.el_table_no_caption"),
    "table.caption_above": ("table", elements.table_caption_above, "formatting.el_table_caption_below"),
    "table.fits_text_width": ("table", elements.table_fits_text_width, "formatting.el_table_too_wide"),
    "table.no_footnote_row": ("table", elements.table_no_footnote_row, "formatting.el_table_footnote_row"),
    "table.font_at_least_7": ("table", elements.table_font_at_least_7, "formatting.el_table_small_text"),
    "caption.uses_style": ("caption", elements.caption_uses_style, "formatting.el_caption_style"),
    "caption.in_sequence": ("caption", elements.caption_in_sequence, "formatting.el_caption_sequence"),
    "caption.punctuation_consistent": (
        "caption", elements.caption_punctuation_consistent, "formatting.el_caption_punctuation",
    ),
    "figure.inline": ("figure", elements.figure_inline, "formatting.el_figure_floating"),
    "figure.single_image": ("figure", elements.figure_single_image, "formatting.el_figure_several_images"),
    "figure.no_text_boxes": ("figure", elements.figure_no_text_boxes, "formatting.el_figure_text_box"),
    "figure.caption_below": ("figure", elements.figure_caption_below, "formatting.el_figure_no_caption"),
    "figure.alt_text_is_number": ("figure", elements.figure_alt_text_is_number, "formatting.el_figure_alt_text"),
    "link.meaningful_text": ("link", elements.link_meaningful_text, "formatting.el_link_url_text"),
    "link.language_matches": ("link", elements.link_language_matches, "formatting.el_link_language"),
    "link.doi_or_institution": ("link", elements.link_doi_or_institution, "formatting.el_link_source"),
    "link.csas_html_page": ("link", elements.link_csas_html_page, "formatting.el_link_csas_page"),
    "paragraph.underline_only_links": (
        "paragraph", elements.paragraph_underline_only_links, "formatting.el_paragraph_underline",
    ),
    "paragraph.address_breaks": (
        "paragraph", elements.paragraph_address_breaks, "formatting.el_paragraph_address_breaks",
    ),
    "paragraph.markers_superscript": (
        "paragraph", elements.paragraph_markers_superscript, "formatting.el_paragraph_markers",
    ),
    "species.italic": ("species", elements.species_name_italic, "formatting.el_species_italic"),
    "picture.no_alt_text": ("picture", elements.picture_no_alt_text, "formatting.el_picture_has_alt_text"),
    "picture.alt_text_is": ("picture", elements.pictures_alt_text_is, "formatting.el_picture_alt_text"),
    "row.left_then_right": ("row", elements.row_left_then_right, "formatting.el_row_alignment"),
}

_ELEMENT_FINDERS = {
    "table": elements.tables,
    "figure": elements.figures,
    "link": elements.hyperlinks,
    "caption": elements.captions,
    "paragraph": elements.paragraphs,
    "picture": elements.pictures,
    "species": elements.species_names,
    "row": elements.table_rows,
}


def _elements_of(context, settings, kind):
    blocks = None
    if settings.get("region"):
        blocks, problem = _blocks_in(context, settings)
        if problem is not None:
            return None, problem
    return _ELEMENT_FINDERS[kind](context.snapshot, blocks), None


def check_element_property(context, settings):
    check = settings.get("check")
    if check not in ELEMENT_CHECKS:
        return RuleResult("skipped", [Finding("formatting.rule_incomplete", {"setting": "check"}, None)])
    kind, holds, message = ELEMENT_CHECKS[check]
    expected = [text for text in _as_list(settings.get("text")) if str(text).strip()]
    if check == "picture.alt_text_is" and not expected:
        return RuleResult("skipped", [Finding("formatting.rule_incomplete", {"setting": "text"}, None)])
    found, problem = _elements_of(context, settings, kind)
    if problem is not None:
        return problem
    if check == "picture.alt_text_is":
        excerpt = holds(found, expected)
        return _passed() if excerpt is None else _failed([Finding(message, {}, excerpt)])
    findings = []
    for element in found:
        if check == "link.language_matches":
            excerpt = holds(context.snapshot, element, _language(context))
        else:
            excerpt = holds(context.snapshot, element)
        if excerpt is not None:
            findings.append(Finding(message, {}, excerpt, _element_places(element)))
    if findings:
        return _failed(findings)
    return _passed()


# The paragraph of an element, or the first one with text in a table. A
# paragraph of a header or a footer has no place in the body.
def _element_places(element):
    if hasattr(element, "blocks"):
        return tuple(_table_places([element]))
    block = getattr(element, "block", None)
    return (block.index,) if block is not None and block.index >= 0 else ()


# Where to say that a table was changed: its first paragraph that has text.
def _table_places(changed):
    places = []
    for table in changed:
        block = next((block for block in table.blocks if block.text.strip()), None)
        if block is not None:
            places.append(block.index)
    return places


def _set_header_rows(context, found):
    changed = [table for table in found if elements.table_header_row_repeats(context.snapshot, table) is not None]
    for table in changed:
        elements.set_header_row_repeats(table)
    return len(changed), _table_places(changed)


def _set_wrapping(context, found):
    changed = [table for table in found if elements.table_wrapping_none(context.snapshot, table) is not None]
    for table in changed:
        elements.set_wrapping_none(table)
    return len(changed), _table_places(changed)


def _set_alt_text(context, found):
    changed = [figure for figure in found if elements.figure_alt_text_is_number(context.snapshot, figure) is not None]
    for figure in changed:
        elements.set_alt_text(figure.block, elements.figure_number_text(context.snapshot, figure))
    return len(changed), [figure.block.index for figure in changed]


def _keep_figure_with_caption(context, found):
    blocks = context.snapshot.blocks
    count = 0
    for figure in found:
        following = next((block for block in blocks[figure.block.index + 1:] if block.text.strip()), None)
        if elements.is_caption(following, "figure"):
            # Every paragraph from the figure to its caption stays together.
            for block in blocks[figure.block.index:following.index]:
                count += int(elements.set_keep_with_next(block.element))
    return count, []


def _keep_table_with_caption(context, found):
    blocks = context.snapshot.blocks
    count = 0
    for table in found:
        if not table.blocks:
            continue
        first = table.blocks[0].index
        above = next((block for block in reversed(blocks[:first]) if block.text.strip()), None)
        if elements.is_caption(above, "table"):
            for block in blocks[above.index:first]:
                count += int(elements.set_keep_with_next(block.element))
    return count, []


# change -> (kind of element, function(context, elements) -> (number changed,
# places), message when something changed). Keeping a caption with its table or
# figure is reported for the document as a whole, so it has no places.
ELEMENT_CHANGES = {
    "table.header_row_repeats": ("table", _set_header_rows, "formatting.set_table_header_row"),
    "table.wrapping_none": ("table", _set_wrapping, "formatting.set_table_wrapping"),
    "table.keep_with_caption": ("table", _keep_table_with_caption, "formatting.set_table_keep"),
    "figure.alt_text_from_caption": ("figure", _set_alt_text, "formatting.set_figure_alt_text"),
    "figure.keep_with_caption": ("figure", _keep_figure_with_caption, "formatting.set_figure_keep"),
}


def fix_set_property(context, settings):
    change = settings.get("change")
    if change not in ELEMENT_CHANGES:
        return RuleResult("skipped", [Finding("formatting.rule_incomplete", {"setting": "change"}, None)]), None
    kind, apply, message = ELEMENT_CHANGES[change]
    found, problem = _elements_of(context, settings, kind)
    if problem is not None:
        return problem, None
    count, places = apply(context, found)
    if count == 0:
        return _passed(), None
    return RuleResult("fixed", [Finding(message, {"count": count}, None)], places), None


# ---- Images and document-wide properties ----

def check_image_matches(context, settings):
    key = settings.get("region")
    region = _region(context, key)
    if region is None:
        return _region_missing(context, key)
    template_key = _fact_value(context, settings.get("template"))
    if template_key is None:
        return _facts_missing([settings.get("template")])
    derived = (context.templates.get(template_key) or {}).get(_language(context))
    label = _region_label(context, key)
    if derived is None or key not in (derived.get("region_images") or {}):
        return _unsure("formatting.no_template", region=label)
    expected = derived["region_images"][key]
    found = elements.image_fingerprints(context.snapshot.document, [block.element for block in region.blocks])
    if not settings.get("order_matters", True):
        expected, found = sorted(expected), sorted(found)
    if expected == found:
        return _passed()
    message = "formatting.images_order" if sorted(expected) == sorted(found) else "formatting.images_differ"
    return _failed([Finding(message, {"region": label, "expected": len(expected), "found": len(found)}, None)])


# What the messages call each part of the formatting, and how they write it.
_FORMAT_NAMES = {
    "font": {"en": "font", "fr": "police"},
    "size": {"en": "size", "fr": "taille"},
    "bold": {"en": "bold", "fr": "gras"},
    "italic": {"en": "italic", "fr": "italique"},
    "colour": {"en": "colour", "fr": "couleur"},
    "alignment": {"en": "alignment", "fr": "alignement"},
    "before": {"en": "space before", "fr": "espace avant"},
    "after": {"en": "space after", "fr": "espace après"},
    "line": {"en": "line spacing", "fr": "interligne"},
    "left": {"en": "left indent", "fr": "retrait à gauche"},
    "right": {"en": "right indent", "fr": "retrait à droite"},
    "first_line": {"en": "first line indent", "fr": "retrait de première ligne"},
}
_FORMAT_WORDS = {
    True: {"en": "yes", "fr": "oui"},
    False: {"en": "no", "fr": "non"},
    "auto": {"en": "black", "fr": "noir"},
    "left": {"en": "left", "fr": "à gauche"},
    "right": {"en": "right", "fr": "à droite"},
    "center": {"en": "centred", "fr": "centré"},
    "both": {"en": "justified", "fr": "justifié"},
}


def _format_value(what, value, language):
    if isinstance(value, (bool, str)):
        words = _FORMAT_WORDS.get(value)
        if words is not None:
            return words[language]
        return f"#{value}" if what == "colour" else value
    number = f"{value:g}" if value is not None else "?"
    if language == "fr":
        number = number.replace(".", ",")
    return number if what == "line" else f"{number} pt"


# "font Calibri (template: Arial), size 9 pt (template: 11 pt)", in each
# language. different is [(what, in the template, in the document)].
def _format_details(different):
    words = {"en": "template: ", "fr": "modèle : "}
    return {
        language: ", ".join(
            f"{_FORMAT_NAMES[what][language]} {_format_value(what, found, language)} "
            f"({word}{_format_value(what, expected, language)})"
            for what, expected, found in different
        )
        for language, word in words.items()
    }


# One finding for each difference, the most common first, with the number of
# paragraphs that have it. found is [(what, in the template, in the document,
# text, the paragraph's Block.index)].
def _by_hand_findings(found):
    texts = {}
    for what, expected, value, text, place in found:
        texts.setdefault((what, expected, value), []).append((text, place))
    return [
        Finding("formatting.template_by_hand", {
            "count": len(places), "details": _format_details([difference]),
        }, _excerpt(places[0][0]), tuple(place for _, place in places))
        for difference, places in sorted(texts.items(), key=lambda item: -len(item[1]))
    ]


def _inches(points):
    return f"{points / 72:.3g}"


def _template_pages(context, template):
    expected = template["pages"][0]
    findings = []
    for number, setup in enumerate(document_look.page_setups(context.snapshot.document), start=1):
        if not document_look.size_matches(setup, template["pages"]):
            findings.append(Finding("formatting.template_page_size", {
                "section": number,
                "found": " × ".join(_inches(length) for length in setup["size"]),
                "expected": " × ".join(_inches(length) for length in expected["size"]),
            }, None))
        if not document_look.margins_match(setup, template["pages"]):
            findings.append(Finding("formatting.template_margins", {
                "section": number,
                "found": ", ".join(_inches(margin) for margin in setup["margins"]),
                "expected": ", ".join(_inches(margin) for margin in expected["margins"]),
            }, None))
    return findings


def _template_style_look(context, template):
    snapshot = context.snapshot
    differences = document_look.style_differences(
        snapshot.blocks, document_look.style_formats(snapshot.document), template["styles"],
    )
    return [
        Finding("formatting.template_style_differs", {
            "style": difference.style, "count": len(difference.places), "details": _format_details(difference.values),
        }, _excerpt(difference.places[0].text))
        for difference in differences
    ]


def _template_style_use(context, template):
    foreign = document_look.foreign_styles(context.snapshot.blocks, template["styles"])
    return [
        Finding(
            "formatting.template_style_unknown", {"style": style, "count": len(blocks)}, _excerpt(blocks[0].text),
            tuple(block.index for block in blocks),
        )
        for style, blocks in foreign.items()
    ]


# Text in a style the template doesn't have is left to _template_style_use.
def _template_text_by_hand(context, template):
    theme = document_look.theme_fonts(context.snapshot.document)
    character_styles = document_look.character_styles(context.snapshot.document, theme)
    found = []
    for block in context.snapshot.blocks:
        style = template["styles"].get(document_look.style_key(block.style))
        if style is not None:
            # Text with one font in several places counts once a paragraph.
            by_hand = document_look.text_set_by_hand(block, style["values"], theme, character_styles)
            found.extend({item[:3]: (*item, block.index) for item in reversed(by_hand)}.values())
    return _by_hand_findings(found)


def _template_paragraphs_by_hand(context, template):
    normal = document_look.style_key(document_look.DEFAULT_STYLE)
    found = []
    for block in context.snapshot.blocks:
        key = document_look.style_key(block.style)
        if block.text.strip() and key != normal and key in template["styles"]:
            differences = document_look.paragraph_set_by_hand(block, template["styles"][key]["values"])
            found.extend((*difference, block.text, block.index) for difference in differences)
    return _by_hand_findings(found)


TEMPLATE_CHECKS = {
    "template_pages": _template_pages,
    "template_style_look": _template_style_look,
    "template_style_use": _template_style_use,
    "template_text_by_hand": _template_text_by_hand,
    "template_paragraphs_by_hand": _template_paragraphs_by_hand,
}


# How the template looks, or None when there is no template in use to compare
# with.
def _template_formatting(context, template_key):
    languages = context.templates.get(template_key) or {}
    own = (languages.get(_language(context)) or {}).get("formatting")
    if own is None:
        return None
    # The two language versions name a few styles differently, and either is right.
    styles = {}
    for derived in languages.values():
        styles.update((derived.get("formatting") or {}).get("styles") or {})
    styles.update(own["styles"])
    return {"pages": own["pages"], "styles": styles}


def check_matches_template(context, settings):
    check = TEMPLATE_CHECKS.get(settings.get("check"))
    if check is None:
        return RuleResult("skipped", [Finding("formatting.rule_incomplete", {"setting": "check"}, None)])
    template_key = _fact_value(context, settings.get("template"))
    if template_key is None:
        return _facts_missing([settings.get("template")])
    template = _template_formatting(context, template_key)
    if template is None:
        return RuleResult("skipped", [Finding("formatting.no_template_formatting", {}, None)])
    findings = check(context, template)
    return _failed(findings) if findings else _passed()


# ---- Stray formatting ----

# check -> (function(snapshot) -> the paragraphs it is about, message).
STRAY_CHECKS = {
    "extra_spaces": (stray.extra_spaces, "formatting.stray_extra_spaces"),
    "highlighted": (stray.highlighted, "formatting.stray_highlighted"),
    "bold_headings": (stray.bold_headings, "formatting.stray_bold_heading"),
    "italic_paragraphs": (stray.italic_paragraphs, "formatting.stray_italic_paragraph"),
    "coloured_cells": (stray.coloured_cells, "formatting.stray_coloured_cells"),
}


def check_stray_formatting(context, settings):
    check = settings.get("check")
    if check == "blank_paragraphs":
        findings = [
            Finding("formatting.stray_blank_paragraphs", {"count": len(group)}, None, _places_before(context, group[:1]))
            for group in stray.blank_groups(context.snapshot)
        ]
    elif check in STRAY_CHECKS:
        find, message = STRAY_CHECKS[check]
        findings = [
            Finding(message, {}, _excerpt(block.text), (block.index,)) for block in find(context.snapshot)
        ]
    else:
        return RuleResult("skipped", [Finding("formatting.rule_incomplete", {"setting": "check"}, None)])
    return _failed(findings) if findings else _passed()


def _core_property_set(name):
    def holds(document):
        return bool((getattr(document.core_properties, name) or "").strip())
    return holds


def _title_set(document):
    title = (document.core_properties.title or "").strip()
    # A title left over from the template is not the document's title.
    return bool(title) and "template" not in title.casefold() and "modèle" not in title.casefold()


# check -> (function(document) -> whether it holds, message when it doesn't).
DOCUMENT_CHECKS = {
    "no_comments": (lambda document: not elements.has_comments(document), "formatting.doc_comments"),
    "no_tracked_changes": (lambda document: elements.tracked_change_count(document) == 0, "formatting.doc_tracked_changes"),
    "no_watermark": (lambda document: not elements.has_watermark(document), "formatting.doc_watermark"),
    "title_set": (_title_set, "formatting.doc_no_title"),
    "author_set": (_core_property_set("author"), "formatting.doc_no_author"),
    "keywords_set": (_core_property_set("keywords"), "formatting.doc_no_keywords"),
    "running_headers_same": (
        lambda document: len(set(elements.running_header_texts(document))) <= 1, "formatting.doc_running_headers",
    ),
}


# The Title, Author, and Keywords under File > Info > Properties, which
# Acrobat's PDFMaker carries into the PDF. The expected value comes from the
# rule's text or a reference list row, like any other expected text.
DOCUMENT_PROPERTIES = {
    "title": {"en": "title", "fr": "titre"},
    "author": {"en": "author", "fr": "auteur"},
    "keywords": {"en": "keywords", "fr": "mots-clés"},
}
_PROPERTY_MATCHES = {"title_matches": "title", "author_matches": "author", "keywords_matches": "keywords"}


# "a;b" and "a; b" are the same keywords.
def _property_text(text):
    return re.sub(r"\s*;\s*", "; ", _tidy(text or "")).strip()


def _expected_property(context, settings):
    expected, problem = _expected_texts(context, settings)
    if problem is not None:
        return None, problem
    expected = [_property_text(text) for text in expected if _property_text(text)]
    if not expected:
        return None, RuleResult("skipped", [Finding("formatting.rule_incomplete", {"setting": "text"}, None)])
    return expected, None


def _check_property_matches(context, settings, name):
    expected, problem = _expected_property(context, settings)
    if problem is not None:
        return problem
    found = _property_text(getattr(context.snapshot.document.core_properties, name))
    if found in expected:
        return _passed()
    params = {"property": DOCUMENT_PROPERTIES[name], "expected": _excerpt(expected[0], 300)}
    return _failed([Finding("formatting.doc_property_differs", params, _excerpt(found, 300) or None)])


def check_document_property(context, settings):
    check = settings.get("check")
    if check in _PROPERTY_MATCHES:
        return _check_property_matches(context, settings, _PROPERTY_MATCHES[check])
    if check not in DOCUMENT_CHECKS:
        return RuleResult("skipped", [Finding("formatting.rule_incomplete", {"setting": "check"}, None)])
    holds, message = DOCUMENT_CHECKS[check]
    if holds(context.snapshot.document):
        return _passed()
    return _failed([Finding(message, {}, None)])


def fix_set_document_property(context, settings):
    name = settings.get("property")
    if name not in DOCUMENT_PROPERTIES:
        return RuleResult("skipped", [Finding("formatting.rule_incomplete", {"setting": "property"}, None)]), None
    expected, problem = _expected_property(context, settings)
    if problem is not None:
        return problem, None
    properties = context.snapshot.document.core_properties
    if _property_text(getattr(properties, name)) in expected:
        return _passed(), None
    setattr(properties, name, expected[0])
    params = {"property": DOCUMENT_PROPERTIES[name], "value": _excerpt(expected[0], 300)}
    return RuleResult("fixed", [Finding("formatting.set_doc_property", params, None)]), None


# ---- Two documents ----

_COUNTS = {
    "tables": lambda snapshot: len(elements.tables(snapshot)),
    "figures": lambda snapshot: len(elements.figures(snapshot)),
    "headings": lambda snapshot: sum(1 for block in snapshot.blocks if block.heading_level is not None and block.text.strip()),
}


# Compares this document with the same publication in the other language: a
# value of this one with a value of the other ("other_value", the same value
# when not given), or how many tables, figures, or headings each has.
def check_cross_document(context, settings):
    other = context.second
    expect_same = settings.get("expect", "same") != "different"
    if settings.get("count") in _COUNTS:
        what = {"en": settings["count"], "fr": settings["count"]}
        this_value = str(_COUNTS[settings["count"]](context.snapshot))
        other_value = str(_COUNTS[settings["count"]](other.snapshot))
    else:
        key = settings.get("value")
        other_key = settings.get("other_value") or key
        this_value = _fact_value(context, key)
        other_value = _fact_value(other, other_key)
        if this_value is None:
            return _facts_missing([key])
        if other_value is None:
            return _unsure("formatting.fact_not_found_other", fact=_fact_label(other_key))
        what = {"en": _fact_label(key), "fr": _fact_label(key)}
    same = _normalise(this_value, settings) == _normalise(other_value, settings)
    if same == expect_same:
        return _passed()
    message = "formatting.cross_differs" if expect_same else "formatting.cross_same"
    return _failed([Finding(message, {"what": what, "this": _excerpt(this_value, 120), "other": _excerpt(other_value, 120)}, None)])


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
            Setting("shortened", "yes_no", False, False),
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
            Setting("alphabetical", "region", False, None),
        ],
        set(), check_order,
    ),
    "reference_authors": RuleType(
        "reference_authors", ("check",),
        [Setting("region", "region", True, None)],
        set(), check_reference_authors,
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
            Setting("template", "fact", False, None),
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
    "heading_structure": RuleType(
        "heading_structure", ("check",),
        [
            Setting("region", "region", False, None),
            Setting("no_skipped_levels", "yes_no", False, True),
            Setting("no_empty", "yes_no", False, True),
            Setting("no_closing_punctuation", "yes_no", False, False),
            Setting("uppercase_levels", "text", False, None),
            Setting("caps_match_style", "yes_no", False, False),
            Setting("except", "text", False, None),
        ],
        set(), check_heading_structure,
    ),
    "list_structure": RuleType(
        "list_structure", ("check",),
        [
            Setting("region", "region", False, None),
            Setting("no_skipped_levels", "yes_no", False, True),
            Setting("no_mixed", "yes_no", False, True),
            Setting("styles", "texts", False, None),
            Setting("no_inline_enumerations", "yes_no", False, False),
        ],
        set(), check_list_structure,
    ),
    "element_property": RuleType(
        "element_property", ("check",),
        [
            Setting("check", "choice", True, None),
            Setting("region", "region", False, None),
            Setting("text", "texts", False, None),
        ],
        set(), check_element_property,
    ),
    "set_property": RuleType(
        "set_property", ("fix",),
        [Setting("change", "choice", True, None), Setting("region", "region", False, None)],
        set(), fix_set_property,
    ),
    "image_matches": RuleType(
        "image_matches", ("check",),
        [
            Setting("region", "region", True, None),
            Setting("template", "fact", True, None),
            Setting("order_matters", "yes_no", False, True),
        ],
        {"template"}, check_image_matches,
    ),
    "matches_template": RuleType(
        "matches_template", ("check",),
        [Setting("check", "choice", True, None), Setting("template", "fact", True, None)],
        {"template"}, check_matches_template,
    ),
    "stray_formatting": RuleType(
        "stray_formatting", ("check",), [Setting("check", "choice", True, None)], set(), check_stray_formatting,
    ),
    "document_property": RuleType(
        "document_property", ("check",),
        [
            Setting("check", "choice", True, None),
            Setting("text", "text", False, None),
            Setting("list", "reference_list", False, None),
            Setting("where", "column_matches", False, None),
            Setting("column", "list_column", False, None),
        ],
        set(), check_document_property,
    ),
    "set_document_property": RuleType(
        "set_document_property", ("fix",),
        [
            Setting("property", "choice", True, None),
            Setting("text", "text", False, None),
            Setting("list", "reference_list", False, None),
            Setting("where", "column_matches", False, None),
            Setting("column", "list_column", False, None),
        ],
        set(), fix_set_document_property,
    ),
    "cross_document": RuleType(
        "cross_document", ("check",),
        [
            Setting("value", "fact", False, None),
            Setting("other_value", "fact", False, None),
            Setting("count", "choice", False, None),
            Setting("expect", "choice", False, "same"),
            Setting("ignore_case", "yes_no", False, False),
            Setting("ignore_punctuation", "yes_no", False, False),
            Setting("ignore_spaces", "yes_no", False, False),
        ],
        {"second_document"}, check_cross_document,
    ),
    "ai_check": RuleType(
        "ai_check", ("ai",),
        [
            Setting("prompt", "prompt", True, None),
            Setting("question", "text", True, None),
            Setting("values", "facts", False, None),
            Setting("regions", "regions", False, None),
            Setting("show_formatting", "yes_no", False, False),
        ],
        {"network"}, check_ai,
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
    ("page_numbering", "format"): ("roman", "lower_roman", "arabic"),
    ("matches_reference", "strictness"): ("ignore_spacing", "ignore_case", "exact"),
    ("replace_text", "in"): ("both", "heading", "blocks"),
    ("run_pass", "pass"): tuple(PASSES),
    ("run_pass", "language"): ("en", "fr"),
    ("insert_value", "placement"): ("append", "line_after"),
    ("insert_value", "format"): tuple(_FORMATS),
    ("element_property", "check"): tuple(ELEMENT_CHECKS),
    ("set_property", "change"): tuple(ELEMENT_CHANGES),
    ("matches_template", "check"): tuple(TEMPLATE_CHECKS),
    ("stray_formatting", "check"): ("blank_paragraphs", *STRAY_CHECKS),
    ("document_property", "check"): tuple(DOCUMENT_CHECKS) + tuple(_PROPERTY_MATCHES),
    ("set_document_property", "property"): tuple(DOCUMENT_PROPERTIES),
    ("cross_document", "count"): tuple(_COUNTS),
    ("cross_document", "expect"): ("same", "different"),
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
