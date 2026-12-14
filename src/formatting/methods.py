import re
from collections import namedtuple
from datetime import date

from src.doc_finalizer import detect_language
from src.formatting.snapshot import clean, fold, story_blocks, unaccent

# heading — for a region found by its heading, the heading's Block (the
#           region's blocks are what follows it); otherwise None.
Region = namedtuple("Region", ["key", "found", "blocks", "heading", "note"])

# block — where the value was found, when it came from a single paragraph.
Fact = namedtuple("Fact", ["key", "value", "found", "block", "note"])

# facts — the facts found so far; a fact can build on those defined before it.
FactContext = namedtuple("FactContext", ["snapshot", "regions", "lists", "inputs", "metadata", "facts"])

_FIELD_PART = re.compile(r"\{(\w+)\}")
_TRAILING_BRACKETS = re.compile(r"\s*\([^)]*\)\s*$")


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def compile_pattern(pattern):
    try:
        return re.compile(pattern, re.IGNORECASE | re.MULTILINE)
    except (re.error, TypeError):
        return None


# Accents and a trailing "(optional)" are ignored so that a misspelt heading
# ("RESUME") or an untouched template still finds its region; rules can then
# report on the spelling.
def heading_key(text):
    return unaccent(fold(_TRAILING_BRACKETS.sub("", clean(text))))


def is_heading_like(block):
    # A table of contents entry is a heading's text, a tab, and a page number.
    if block.table is not None or "\t" in block.text or fold(block.style or "").startswith(("toc", "tm ")):
        return False
    if block.heading_level is not None:
        return True
    text = clean(block.text)
    letters = [character for character in text if character.isalpha()]
    return len(letters) >= 3 and len(text) <= 120 and text == text.upper() and not text.endswith(".")


def _page_blocks(snapshot, page):
    return [block for block in snapshot.blocks if block.page == page]


def _trim(blocks):
    # Drop the blank paragraphs at either end; they often carry the page break
    # that belongs to whatever comes next.
    filled = [position for position, block in enumerate(blocks) if block.text.strip()]
    if not filled:
        return []
    return blocks[filled[0]:filled[-1] + 1]


def _last_page(region):
    if region.blocks:
        return region.blocks[-1].page
    return region.heading.page


# ---- Region methods: (snapshot, definition, regions) -> (blocks, heading) ----

def region_whole_document(snapshot, definition, regions):
    return list(snapshot.blocks), None


def region_first_page(snapshot, definition, regions):
    return _page_blocks(snapshot, 1), None


def region_page_containing(snapshot, definition, regions):
    wanted = [fold(text) for text in _as_list(definition.get("text"))]
    after = regions.get(definition.get("after"))
    first_allowed_page = _last_page(after) + 1 if after is not None and after.found else 1
    for block in snapshot.blocks:
        if block.page < first_allowed_page:
            continue
        folded = fold(block.text)
        if any(text in folded for text in wanted):
            return _page_blocks(snapshot, block.page), None
    return [], None


def region_page_after(snapshot, definition, regions):
    previous = regions.get(definition.get("region"))
    if previous is None or not previous.found:
        return [], None
    return _page_blocks(snapshot, _last_page(previous) + 1), None


def region_between_headings(snapshot, definition, regions):
    headings = {heading_key(text) for text in _as_list(definition.get("heading"))}
    until = {heading_key(text) for text in _as_list(definition.get("until"))}
    heading = None
    blocks = []
    for block in snapshot.blocks:
        if heading is None:
            if block.table is None and block.text.strip() and heading_key(block.text) in headings:
                heading = block
            continue
        if until and heading_key(block.text) in until:
            break
        if not until and is_heading_like(block):
            break
        blocks.append(block)
    return _trim(blocks), heading


def region_after(snapshot, definition, regions):
    found = [regions[key] for key in _as_list(definition.get("regions")) if key in regions and regions[key].found]
    if not found:
        return [], None
    last_index = max((region.blocks[-1] if region.blocks else region.heading).index for region in found)
    return _trim([block for block in snapshot.blocks if block.index > last_index]), None


def region_paragraphs_with_style(snapshot, definition, regions):
    styles = {fold(style) for style in _as_list(definition.get("style"))}
    return [block for block in snapshot.blocks if block.style and fold(block.style) in styles], None


# Everything before the named region (the text of a report before its
# references).
def region_before(snapshot, definition, regions):
    other = regions.get(definition.get("region"))
    if other is None or not other.found:
        return [], None
    first = other.heading if other.heading is not None else other.blocks[0]
    return _trim([block for block in snapshot.blocks if block.index < first.index]), None


# A header or footer of the first or the last section: the one printed on the
# section's first page ("page": "first") or on its other pages ("running").
def _story_region(snapshot, definition, kind):
    sections = snapshot.document.sections
    position = len(sections) - 1 if definition.get("section") == "last" else 0
    section = sections[position]
    first_page = definition.get("page", "first") == "first"
    if first_page and section.different_first_page_header_footer:
        story = section.first_page_header if kind == "header" else section.first_page_footer
    else:
        story = section.header if kind == "header" else section.footer
    # Asking the first section for a story it doesn't have would create one.
    if story.is_linked_to_previous and position == 0:
        return [], None
    # Not trimmed: a logo sits in a paragraph with no text.
    return story_blocks(snapshot.document, story._element, 1 if first_page and position == 0 else None, position), None


def region_header(snapshot, definition, regions):
    return _story_region(snapshot, definition, "header")


def region_footer(snapshot, definition, regions):
    return _story_region(snapshot, definition, "footer")


REGION_METHODS = {
    "whole_document": region_whole_document,
    "header": region_header,
    "footer": region_footer,
    "first_page": region_first_page,
    "page_containing": region_page_containing,
    "page_after": region_page_after,
    "between_headings": region_between_headings,
    "after": region_after,
    "before": region_before,
    "paragraphs_with_style": region_paragraphs_with_style,
}


# A region may point at regions defined before it in the layout, so they are
# resolved in order.
def find_regions(snapshot, layout):
    regions = {}
    for definition in layout.get("regions") or []:
        key = definition.get("key")
        method = REGION_METHODS.get(definition.get("method"))
        if method is None:
            regions[key] = Region(key, False, [], None, f"This version of the app has no '{definition.get('method')}' method.")
            continue
        blocks, heading = method(snapshot, definition, regions)
        regions[key] = Region(key, bool(blocks) or heading is not None, blocks, heading, None)
    return regions


# ---- Fact methods: (context, definition, blocks) -> (value, block) ----
# blocks is the fact's region, or the whole document when it names none.

def _run_of_text(blocks, start, step):
    # The consecutive non-empty paragraphs nearest to `start`, skipping the
    # blank lines in between.
    position = start + step
    while 0 <= position < len(blocks) and not blocks[position].text.strip():
        position += step
    run = []
    while 0 <= position < len(blocks) and blocks[position].text.strip():
        run.append(blocks[position])
        position += step
    return run[::step]


def _label_position(blocks, labels):
    wanted = {fold(label).rstrip(" :") for label in labels}
    for position, block in enumerate(blocks):
        if fold(block.text).rstrip(" :") in wanted:
            return position
    return None


def _joined(run):
    if not run:
        return None, None
    return "\n".join(clean(block.text) for block in run), run[0]


# "value", when given, is what the fact holds if the pattern is found at all
# ("yes" when a fisheries heading is present).
def fact_pattern(context, definition, blocks):
    pattern = compile_pattern(definition.get("pattern"))
    if pattern is None:
        return None, None
    for block in blocks:
        match = pattern.search(clean(block.text))
        if match and definition.get("value"):
            return definition["value"], block
        if match:
            return (match.group(1) if match.groups() else match.group(0)).strip(), block
    return None, None


def fact_line_after(context, definition, blocks):
    position = _label_position(blocks, _as_list(definition.get("label")))
    if position is None:
        return None, None
    return _joined(_run_of_text(blocks, position, 1))


def fact_line_before(context, definition, blocks):
    position = _label_position(blocks, _as_list(definition.get("label")))
    if position is None:
        return None, None
    return _joined(_run_of_text(blocks, position, -1))


def fact_table_row(context, definition, blocks):
    tables = [block.table for block in blocks if block.table is not None]
    if not tables:
        return None, None
    row = [
        block for block in blocks
        if block.table == tables[0] and block.row == definition.get("row") and block.text.strip()
    ]
    return _joined(row)


# "after" names label paragraphs ("Correct citation for this publication:");
# when one is found, only the paragraphs after it are read, so a reference in
# the same style on the same page is not taken for the citation.
def fact_paragraph_with_style(context, definition, blocks):
    styles = {fold(style) for style in _as_list(definition.get("style"))}
    position = _label_position(blocks, _as_list(definition.get("after"))) if definition.get("after") else None
    if position is not None:
        blocks = blocks[position + 1:]
    for block in blocks:
        if block.style and fold(block.style) in styles and block.text.strip():
            return clean(block.text), block
    return None, None


def fact_heading_text(context, definition, blocks):
    region = context.regions.get(definition.get("region"))
    if region is None or region.heading is None:
        return None, None
    return clean(region.heading.text), region.heading


# Finds which row of a reference list is named in the region: the row whose
# text appears first, and the longest one when two start at the same place.
def fact_list_scan(context, definition, blocks):
    reference_list = context.lists.get(definition.get("list"))
    if reference_list is None:
        return None, None
    columns = _as_list(definition.get("columns") or definition.get("column"))
    text = fold(" ".join(block.text for block in blocks))
    # "followed_by" is a pattern that must come straight after the text: the
    # series name before a report number, and not inside the Secretariat's name.
    followed_by = compile_pattern(definition.get("followed_by"))
    best = None
    for row in reference_list.get("rows") or []:
        for column in columns:
            candidate = fold(str(row.get(column) or ""))
            position = text.find(candidate) if candidate else -1
            while position >= 0 and followed_by is not None and not followed_by.match(text, position + len(candidate)):
                position = text.find(candidate, position + 1)
            if position >= 0 and (best is None or (position, -len(candidate)) < best[0]):
                best = ((position, -len(candidate)), row)
    if best is None:
        return None, None
    return best[1].get(definition.get("returns") or columns[0]), None


# The row of a reference list whose columns match facts defined earlier in the
# layout ("where": column -> fact), and that row's value in "column". Unlike
# list_scan it follows a series or language the user has corrected.
def fact_lookup(context, definition, blocks):
    reference_list = context.lists.get(definition.get("list")) or {}
    wanted = {column: context.facts.get(key) for column, key in (definition.get("where") or {}).items()}
    if any(fact is None or not fact.found for fact in wanted.values()):
        return None, None
    for row in reference_list.get("rows") or []:
        if all(fold(str(row.get(column, ""))) == fold(str(fact.value)) for column, fact in wanted.items()):
            return row.get(definition.get("column")), None
    return None, None


def fact_detected_language(context, definition, blocks):
    language, _ = detect_language(" ".join(block.text for block in blocks))
    return language, None


# The name of a metadata field can use a value read earlier in the layout:
# "isbn_{language}" is isbn_en in an English document.
def _metadata_value(context, field):
    def earlier(match):
        fact = context.facts.get(match.group(1))
        return str(fact.value) if fact is not None and fact.found else ""
    return context.metadata.get(_FIELD_PART.sub(earlier, str(field or "")))


# What the user typed; "or_metadata" names the metadata field to use when the
# box was left empty, so what is typed always wins.
def fact_user_input(context, definition, blocks):
    value = context.inputs.get(definition.get("input") or definition.get("key"))
    if value in (None, "") and definition.get("or_metadata"):
        value = _metadata_value(context, definition["or_metadata"])
    return value, None


def fact_metadata(context, definition, blocks):
    return _metadata_value(context, definition.get("field") or definition.get("key")), None


def fact_today(context, definition, blocks):
    today = date.today()
    if definition.get("part") == "year":
        # format_cli puts the publication year from Settings here.
        return str(context.metadata.get("today_year") or today.year), None
    return today.isoformat(), None


FACT_METHODS = {
    "pattern": fact_pattern,
    "line_after": fact_line_after,
    "line_before": fact_line_before,
    "table_row": fact_table_row,
    "paragraph_with_style": fact_paragraph_with_style,
    "heading_text": fact_heading_text,
    "list_scan": fact_list_scan,
    "lookup": fact_lookup,
    "detected_language": fact_detected_language,
    "user_input": fact_user_input,
    "metadata": fact_metadata,
    "today": fact_today,
}


def _earlier_fact(facts, key):
    fact = facts.get(key)
    return str(fact.value) if fact is not None and fact.found else ""


def find_facts(snapshot, regions, layout, lists=None, inputs=None, metadata=None):
    facts = {}
    context = FactContext(snapshot, regions, lists or {}, inputs or {}, metadata or {}, facts)
    for definition in layout.get("facts") or []:
        key = definition.get("key")
        # A fact marked "confirm" is shown to the user, who can correct it;
        # the corrected value arrives with the inputs and wins.
        if definition.get("confirm") and context.inputs.get(key) not in (None, ""):
            facts[key] = Fact(key, context.inputs[key], True, None, None)
            continue
        method = FACT_METHODS.get(definition.get("method"))
        if method is None:
            facts[key] = Fact(key, None, False, None, f"This version of the app has no '{definition.get('method')}' method.")
            continue
        blocks = snapshot.blocks
        region_key = definition.get("region")
        if region_key:
            region = regions.get(region_key)
            if region is None or not region.found:
                facts[key] = Fact(key, None, False, None, f"Could not find the region '{region_key}'.")
                continue
            blocks = region.blocks
        value, block = method(context, definition, blocks)
        # "extract" keeps part of what the method found (the first author
        # from the line of authors).
        extract = compile_pattern(definition.get("extract"))
        if extract is not None and value not in (None, ""):
            match = extract.search(str(value))
            value = (match.group(1) if match.groups() else match.group(0)).strip() if match else None
        # "default" is used when nothing was found; it can use facts read
        # earlier, as "{document_type}".
        if value in (None, "") and definition.get("default"):
            value = _FIELD_PART.sub(lambda part: _earlier_fact(facts, part.group(1)), str(definition["default"]))
        facts[key] = Fact(key, value, value not in (None, ""), block, None)
    return facts
