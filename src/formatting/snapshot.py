import io
import itertools
import re
import unicodedata
import zipfile
from collections import namedtuple

from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import qn

# One paragraph of the document, in reading order. Table cells are flattened
# into the same list, with `table` and `row` saying where they came from.
# page    — the "hard" page, counted from explicit page and section breaks
#           only. Word does not store where text overflows onto a new page, so
#           this is exact for template front matter and approximate after it.
# section — index into Snapshot.sections
Block = namedtuple("Block", [
    "index", "text", "style", "heading_level", "alignment", "page", "section",
    "table", "row", "element",
])

# shows_number / first_shows_number — whether the section's header or footer
# carries a PAGE field, on running pages and on the section's first page.
Section = namedtuple("Section", [
    "index", "starts_new_page", "number_format", "number_start",
    "shows_number", "first_shows_number",
])

# value is the page number Word would print; label is that number in the
# section's format ("ii", "3"); shown is whether a PAGE field prints it.
Page = namedtuple("Page", ["number", "section", "value", "label", "shown"])

Snapshot = namedtuple("Snapshot", ["blocks", "sections", "pages", "document"])

_P = qn("w:p")
_PPR = qn("w:pPr")
_R = qn("w:r")
_T = qn("w:t")
_TAB = qn("w:tab")
_BR = qn("w:br")
_CR = qn("w:cr")
_TYPE = qn("w:type")
_VAL = qn("w:val")
_TBL = qn("w:tbl")
_TR = qn("w:tr")
_TC = qn("w:tc")
_SDT = qn("w:sdt")
_SDT_CONTENT = qn("w:sdtContent")
_SECT_PR = qn("w:sectPr")
_PSTYLE = qn("w:pStyle")
_JC = qn("w:jc")
_OUTLINE_LEVEL = qn("w:outlineLvl")
_PAGE_BREAK_BEFORE = qn("w:pageBreakBefore")
_PG_NUM_TYPE = qn("w:pgNumType")
_TITLE_PG = qn("w:titlePg")
_INSTR_TEXT = qn("w:instrText")
_FLD_SIMPLE = qn("w:fldSimple")
_INSTR = qn("w:instr")

# Text boxes are floating text, not part of the paragraph that anchors them,
# and a Fallback repeats its sibling Choice.
_SKIPPED = (
    _PPR,
    qn("w:txbxContent"),
    "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback",
)

_PAGE_BREAK = object()
_HEADING_STYLE = re.compile(r"^(?:heading|titre)\s*(\d)$", re.IGNORECASE)
_PAGE_FIELD = re.compile(r"(?:^|\s)PAGE(?:\s|$)")
_SPACES = re.compile(r"[ \t  ]+")
_ROMAN = (
    (1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"),
    (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"),
)


# ---- Text tidying shared by the region and fact methods ----

def clean(text):
    lines = [_SPACES.sub(" ", line).strip() for line in text.split("\n")]
    return "\n".join(lines).strip()


def fold(text):
    return " ".join(clean(text).split()).casefold()


def unaccent(text):
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(character for character in decomposed if not unicodedata.combining(character))


def roman(value):
    parts = []
    for size, numeral in _ROMAN:
        while value >= size:
            parts.append(numeral)
            value -= size
    return "".join(parts)


def format_page_number(value, number_format):
    if number_format == "lowerRoman":
        return roman(value)
    if number_format == "upperRoman":
        return roman(value).upper()
    return str(value)


# ---- Building ----

def _is_on(element):
    return element is not None and element.get(_VAL) not in ("0", "false", "off")


def _pieces(node, run=None):
    pieces = []
    for child in node:
        if child.tag in _SKIPPED:
            continue
        if child.tag == _T:
            pieces.append((child.text or "", run))
        elif child.tag == _TAB:
            pieces.append(("\t", run))
        elif child.tag == _CR:
            pieces.append(("\n", run))
        elif child.tag == _BR:
            pieces.append((_PAGE_BREAK if child.get(_TYPE) == "page" else "\n", run))
        else:
            pieces.extend(_pieces(child, child if child.tag == _R else run))
    return pieces


def _tokens(node):
    return [token for token, _ in _pieces(node)]


# A paragraph's text in pieces, each with the run (w:r) it comes from, so the
# formatting of any stretch of Block.text can be read. Joined, the pieces are
# Block.text.
def text_pieces(paragraph):
    return [(token, run) for token, run in _pieces(paragraph) if token is not _PAGE_BREAK]


def _iter_paragraphs(parent, table_numbers, table=None, row=None):
    for child in parent:
        if child.tag == _P:
            yield child, table, row
        elif child.tag == _SDT:
            content = child.find(_SDT_CONTENT)
            if content is not None:
                yield from _iter_paragraphs(content, table_numbers, table, row)
        elif child.tag == _TBL:
            # A nested table keeps the outer table's number and row.
            number = next(table_numbers) if table is None else table
            for row_number, table_row in enumerate(child.findall(_TR), start=1):
                for cell in table_row.findall(_TC):
                    yield from _iter_paragraphs(cell, table_numbers, number, row_number if table is None else row)


def _style_lookup(document):
    lookup = {}
    for style in document.styles:
        level = None
        match = _HEADING_STYLE.match(style.name or "")
        outline = style.element.find(f"{_PPR}/{_OUTLINE_LEVEL}")
        if match:
            level = int(match.group(1))
        elif outline is not None:
            level = int(outline.get(_VAL)) + 1
        lookup[style.style_id] = (style.name, level)
    return lookup


def _has_page_field(part):
    if part is None:
        return False
    root = part._element
    instructions = [node.text or "" for node in root.iter(_INSTR_TEXT)]
    instructions.extend(node.get(_INSTR) or "" for node in root.iter(_FLD_SIMPLE))
    return any(_PAGE_FIELD.search(instruction) for instruction in instructions)


def _defined_part(document_sections, index, attribute):
    # A header or footer "linked to previous" is defined by an earlier section.
    for position in range(index, -1, -1):
        part = getattr(document_sections[position], attribute)
        if not part.is_linked_to_previous:
            return part
    return None


def _shows_number(document_sections, index, attributes):
    return any(_has_page_field(_defined_part(document_sections, index, attribute)) for attribute in attributes)


def _sections(document, section_properties):
    document_sections = list(document.sections)
    sections = []
    for index, properties in enumerate(section_properties):
        # w:type says how this section starts; absent means a new page.
        start_type = properties.find(_TYPE)
        numbering = properties.find(_PG_NUM_TYPE)
        number_start = numbering.get(qn("w:start")) if numbering is not None else None
        shows_number = _shows_number(document_sections, index, ("header", "footer"))
        first_shows_number = shows_number
        if _is_on(properties.find(_TITLE_PG)):
            first_shows_number = _shows_number(document_sections, index, ("first_page_header", "first_page_footer"))
        sections.append(Section(
            index,
            start_type is None or start_type.get(_VAL) not in ("continuous", "nextColumn"),
            numbering.get(qn("w:fmt")) if numbering is not None else None,
            int(number_start) if number_start is not None else None,
            shows_number,
            first_shows_number,
        ))
    return sections


def _pages(blocks, sections):
    section_by_page = {}
    for block in blocks:
        section_by_page.setdefault(block.page, block.section)
    pages = []
    value = 0
    previous_section = None
    last_page = blocks[-1].page if blocks else 0
    for number in range(1, last_page + 1):
        # A page with no blocks (two breaks in a row) stays in the section before it.
        section_index = section_by_page.get(number, previous_section or 0)
        section = sections[min(section_index, len(sections) - 1)]
        new_section = section_index != previous_section
        if new_section and section.number_start is not None:
            value = section.number_start
        else:
            value += 1
        shown = section.first_shows_number if new_section else section.shows_number
        pages.append(Page(number, section_index, value, format_page_number(value, section.number_format), shown))
        previous_section = section_index
    return pages


def _style_and_alignment(paragraph, styles):
    properties = paragraph.find(_PPR)
    style_name, alignment = None, None
    if properties is not None:
        style_element = properties.find(_PSTYLE)
        if style_element is not None:
            style_name = styles.get(style_element.get(_VAL), (style_element.get(_VAL), None))[0]
        alignment_element = properties.find(_JC)
        if alignment_element is not None:
            alignment = alignment_element.get(_VAL)
    return style_name, alignment


# Blocks for a story other than the body (a header or a footer). They are not
# among Snapshot.blocks, so their index is -1 and they carry no heading level.
def story_blocks(document, root, page=None, section=0):
    styles = _style_lookup(document)
    blocks = []
    for paragraph, table, row in _iter_paragraphs(root, itertools.count(1)):
        text = "".join(token for token in _tokens(paragraph) if token is not _PAGE_BREAK)
        style_name, alignment = _style_and_alignment(paragraph, styles)
        blocks.append(Block(-1, text, style_name, None, alignment, page, section, table, row, paragraph))
    return blocks


# The text of each paragraph, in the order of Snapshot.blocks. Reads only the
# body, so it stays cheap for a document full of images. source is a file-like
# object.
def body_texts(source):
    if not zipfile.is_zipfile(source):
        return []
    with zipfile.ZipFile(source) as archive:
        if "word/document.xml" not in archive.namelist():
            return []
        body = parse_xml(archive.read("word/document.xml")).body
    return [
        "".join(token for token, _ in text_pieces(paragraph))
        for paragraph, _, _ in _iter_paragraphs(body, itertools.count(1))
    ]


def build_snapshot(docx_bytes):
    document = Document(io.BytesIO(docx_bytes))
    body = document.element.body
    styles = _style_lookup(document)
    section_properties = list(body.iter(_SECT_PR))
    sections = _sections(document, section_properties)

    blocks = []
    page = 1
    section = 0
    for index, (paragraph, table, row) in enumerate(_iter_paragraphs(body, itertools.count(1))):
        tokens = _tokens(paragraph)
        breaks_before = 0
        breaks_after = 0
        seen_text = False
        for token in tokens:
            if token is _PAGE_BREAK and seen_text:
                breaks_after += 1
            elif token is _PAGE_BREAK:
                breaks_before += 1
            elif token.strip():
                seen_text = True

        properties = paragraph.find(_PPR)
        style_name, heading_level, alignment, ends_section = None, None, None, False
        if properties is not None:
            style_element = properties.find(_PSTYLE)
            if style_element is not None:
                style_name, heading_level = styles.get(style_element.get(_VAL), (style_element.get(_VAL), None))
            outline = properties.find(_OUTLINE_LEVEL)
            if outline is not None and int(outline.get(_VAL)) < 9:
                heading_level = int(outline.get(_VAL)) + 1
            alignment_element = properties.find(_JC)
            if alignment_element is not None:
                alignment = alignment_element.get(_VAL)
            if index > 0 and _is_on(properties.find(_PAGE_BREAK_BEFORE)):
                breaks_before += 1
            ends_section = properties.find(_SECT_PR) is not None

        page += breaks_before
        text = "".join(token for token in tokens if token is not _PAGE_BREAK)
        blocks.append(Block(index, text, style_name, heading_level, alignment, page, section, table, row, paragraph))
        page += breaks_after
        if ends_section:
            section += 1
            if section < len(sections) and sections[section].starts_new_page:
                page += 1

    return Snapshot(blocks, sections, _pages(blocks, sections), document)
