import hashlib
import re
from collections import namedtuple
from urllib.parse import urlsplit

from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from src.formatting.snapshot import clean, fold, text_pieces, unaccent
from src.ooxml import iter_header_footer_roots

# Reading and changing the things in a document that are not plain text:
# tables, figures, hyperlinks, lists, images, and document-wide properties.
# Rule types (rule_types.py) decide what to report; this module only looks.

_P = qn("w:p")
_PPR = qn("w:pPr")
_TBL = qn("w:tbl")
_TBL_PR = qn("w:tblPr")
_TBL_GRID = qn("w:tblGrid")
_GRID_COL = qn("w:gridCol")
_TBLP_PR = qn("w:tblpPr")
_TR = qn("w:tr")
_TR_PR = qn("w:trPr")
_TBL_HEADER = qn("w:tblHeader")
_TC = qn("w:tc")
_TC_PR = qn("w:tcPr")
_GRID_SPAN = qn("w:gridSpan")
_SDT = qn("w:sdt")
_SDT_CONTENT = qn("w:sdtContent")
_SECT_PR = qn("w:sectPr")
_JC = qn("w:jc")
_PG_SZ = qn("w:pgSz")
_PG_MAR = qn("w:pgMar")
_W = qn("w:w")
_LEFT = qn("w:left")
_RIGHT = qn("w:right")
_VAL = qn("w:val")
_T = qn("w:t")
_DRAWING = qn("w:drawing")
_PICT = qn("w:pict")
_INLINE = qn("wp:inline")
_ANCHOR = qn("wp:anchor")
_DOC_PR = qn("wp:docPr")
_BLIP = qn("a:blip")
_EMBED = qn("r:embed")
_RID = qn("r:id")
_HYPERLINK = qn("w:hyperlink")
_KEEP_NEXT = qn("w:keepNext")
_NUM_PR = qn("w:numPr")
_NUM_ID = qn("w:numId")
_ILVL = qn("w:ilvl")
_NUM = qn("w:num")
_ABSTRACT_NUM = qn("w:abstractNum")
_ABSTRACT_NUM_ID = qn("w:abstractNumId")
_LVL = qn("w:lvl")
_NUM_FMT = qn("w:numFmt")
_PSTYLE = qn("w:pStyle")
_BASED_ON = qn("w:basedOn")
_STYLE_ID = qn("w:styleId")
_VML = "urn:schemas-microsoft-com:vml"
_IMAGEDATA = f"{{{_VML}}}imagedata"
_TEXTPATH = f"{{{_VML}}}textpath"
_SHAPE = f"{{{_VML}}}shape"
_TEXT_BOXES = (
    "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}txbx",
    f"{{{_VML}}}textbox",
)
_GROUPS = (
    "{http://schemas.microsoft.com/office/word/2010/wordprocessingGroup}wgp",
    "{http://schemas.microsoft.com/office/word/2010/wordprocessingCanvas}wpc",
)
_TRACKED = (qn("w:ins"), qn("w:del"), qn("w:moveFrom"), qn("w:moveTo"))
_COMMENTS = (qn("w:commentRangeStart"), qn("w:commentReference"))
_R = qn("w:r")
_RPR = qn("w:rPr")
_RSTYLE = qn("w:rStyle")
_U = qn("w:u")
_SZ = qn("w:sz")
_CAPS = qn("w:caps")
_I = qn("w:i")
_VERT_ALIGN = qn("w:vertAlign")
_STYLE = qn("w:style")
_INSTR_TEXT = qn("w:instrText")
_FLD_CHAR = qn("w:fldChar")
_FLD_CHAR_TYPE = qn("w:fldCharType")

_CAPTION_STYLE = re.compile(r"caption|legende")
_CAPTION_TEXT = {
    "table": re.compile(r"^(?:table|tableau)\s*[a-z]?\.?\d", re.IGNORECASE),
    "figure": re.compile(r"^figure\s*[a-z]?\.?\d", re.IGNORECASE),
}
_FIGURE_NUMBER = re.compile(r"^(figure\s*[\w.-]*\d[\w-]*)", re.IGNORECASE)
_HEADING_STYLE = re.compile(r"^(?:heading|titre|annexe|appendix)")
_TYPED_BULLET = re.compile(r"^\s*[•▪◦●■□➢►–-]\s")
_ENUMERATION_MARKER = re.compile(r"\(([a-z]|[1-9]|i{1,3})\)")
_ENUMERATION_SEQUENCES = (("i", "ii", "iii"), ("a", "b", "c"), ("1", "2", "3"))
_EXTENT = qn("wp:extent")
# Pictures smaller than this (in EMU, three quarters of an inch) are logos.
_SMALLEST_FIGURE = 685800
_URL_TEXT = re.compile(r"^(?:https?://|www\.)\S+$", re.IGNORECASE)
_GOVERNMENT_HOST = re.compile(r"https?://[^/]*(?:gc\.ca|canada\.ca)(?:/|$)", re.IGNORECASE)
_LINK_LANGUAGE = {
    "en": re.compile(r"/eng?/|[-_]eng?\.|[?&]lang=eng?|/en$", re.IGNORECASE),
    "fr": re.compile(r"/fra?/|[-_]fra?\.|[?&]lang=fra?|/fr$", re.IGNORECASE),
}
# "Table 1.", "Tableau A2 :", "Figure 3:"; an appendix letter numbers its own
# sequence.
# The second group is what numbers restart under: an appendix letter, and any
# number before a dot ("Table A1.2" is the second table of appendix A1).
_CAPTION_NUMBER = re.compile(r"^(table|tableau|figure)\s+([a-z]?(?:\d+\.(?=\d))?)[.-]?(\d+)\s*([.:])?", re.IGNORECASE)
_CONTINUED = re.compile(r"\b(?:continued|suite)\b", re.IGNORECASE)
# Entries of a list of tables or figures, which repeat the captions.
_CAPTION_LIST_STYLE = re.compile(r"table of figures|toc|table des illustrations")
# Half-points: 7 pt.
_SMALLEST_TABLE_TEXT = 14
_TRUSTED_HOST = re.compile(
    r"(?:^|\.)(?:doi\.org|hdl\.handle\.net|gc\.ca|canada\.ca|gov|gouv|edu)(?:\.[a-z]{2,3}){0,2}$|(?:^|\.)ac\.[a-z]{2}$",
)
_CSAS_ARCHIVE = re.compile(r"waves-vagues\.dfo-mpo\.gc\.ca|publications\.gc\.ca/", re.IGNORECASE)
_CSAS_PDF = re.compile(r"/csas-sccs/.*\.pdf(?:$|[?#])", re.IGNORECASE)
# A genus and species (and subspecies), or the genus shortened to its initial.
_SPECIES_NAME = re.compile(r"^(?:[A-Z][a-z]{2,}|[A-Z]\.) [a-z]{3,}(?: [a-z]{3,})?$")
_NOT_EPITHETS = {"spp", "and", "the", "for", "with", "des", "les", "pour", "dans", "sur", "aux"}
# Digits or an asterisk straight after a name ("Ratelle1,*"), or at the start
# of an address ("1Fisheries and Oceans Canada"). Postal codes are left alone
# because their letters are capitals.
_ADDRESS_MARKER = re.compile(r"(?<=[a-zà-ÿ.])(?:\d{1,2}|\*)(?:,(?:\d{1,2}|\*))*(?=[\s,;]|$)|^(?:\d{1,2}|\*)(?=[^\W\d_])")
_CSAS_CITATION = re.compile(
    r"CSAS|SCCS|SCAS|Res\. Doc|Sci\. Advis|Sci\. Resp|Proceed\. Ser|Doc\. de rech|Avis sci|Rép\. des Sci|Compte rendu",
)

# blocks are the snapshot's blocks for the table, in order.
Table = namedtuple("Table", ["number", "element", "blocks"])
Figure = namedtuple("Figure", ["block"])
Link = namedtuple("Link", ["text", "target", "block"])
# kind is "table" or "figure"; expected is the number that would continue the
# sequence, and first_separator the punctuation of the first caption of its
# kind, so each caption can be judged on its own.
Caption = namedtuple("Caption", ["kind", "block", "number", "expected", "separator", "first_separator"])
Paragraph = namedtuple("Paragraph", ["block"])
Picture = namedtuple("Picture", ["block"])
# The paragraphs with text in one row of a table, in order.
TableRow = namedtuple("TableRow", ["blocks"])
# One place a scientific name appears; start is its position in block.text.
SpeciesName = namedtuple("SpeciesName", ["name", "block", "start", "italic"])
# How one character of Block.text is formatted.
Formatting = namedtuple("Formatting", ["italic", "underline", "superscript"])
_PLAIN = Formatting(False, False, False)


def _on(element):
    return element is not None and element.get(_VAL) not in ("0", "false", "off")


def _excerpt(text, width=80):
    text = " ".join(clean(text).split())
    return text if len(text) <= width else text[:width - 1].rstrip() + "…"


# ---- Finding the elements ----

def _top_level_tables(parent):
    for child in parent:
        if child.tag == _TBL:
            yield child
        elif child.tag == _SDT:
            content = child.find(_SDT_CONTENT)
            if content is not None:
                yield from _top_level_tables(content)


# The body's tables, numbered the way the snapshot numbers them. "blocks",
# when given, keeps only the tables that have a paragraph among them.
def tables(snapshot, blocks=None):
    wanted = None if blocks is None else {block.table for block in blocks if block.table is not None}
    by_table = {}
    for block in snapshot.blocks:
        if block.table is not None:
            by_table.setdefault(block.table, []).append(block)
    found = []
    for number, element in enumerate(_top_level_tables(snapshot.document.element.body), start=1):
        if wanted is None or number in wanted:
            found.append(Table(number, element, by_table.get(number, [])))
    return found


def has_image(element):
    return element.find(f".//{_DRAWING}") is not None or element.find(f".//{_PICT}") is not None


def _is_logo(element):
    extents = list(element.iter(_EXTENT))
    return bool(extents) and all(
        int(extent.get("cx") or 0) < _SMALLEST_FIGURE and int(extent.get("cy") or 0) < _SMALLEST_FIGURE
        for extent in extents
    )


# A figure is a paragraph of the body that holds a picture.
def figures(snapshot, blocks=None):
    return [
        Figure(block) for block in (snapshot.blocks if blocks is None else blocks)
        if has_image(block.element) and not _is_logo(block.element)
    ]


def hyperlinks(snapshot, blocks=None):
    relationships = snapshot.document.part.rels
    links = []
    for block in snapshot.blocks if blocks is None else blocks:
        for element in block.element.iter(_HYPERLINK):
            relationship = relationships.get(element.get(_RID))
            if relationship is None or not relationship.is_external:
                continue
            text = "".join(node.text or "" for node in element.iter(_T))
            links.append(Link(text, relationship.target_ref, block))
    return links


# Captions are paragraphs that start "Table 1" or "Figure 1" and either use a
# caption style or follow the number with a period or colon, so that "Table 1
# shows…" in the text is not taken for one.
def captions(snapshot, blocks=None):
    found = []
    last_numbers = {}
    first_separators = {}
    for block in snapshot.blocks if blocks is None else blocks:
        text = clean(block.text).strip()
        match = _CAPTION_NUMBER.match(text)
        style = unaccent(fold(block.style or ""))
        if match is None or _CAPTION_LIST_STYLE.search(style) or _CONTINUED.search(text):
            continue
        if not _CAPTION_STYLE.search(style) and match.group(4) is None:
            continue
        kind = "figure" if match.group(1).casefold() == "figure" else "table"
        sequence = (kind, match.group(2).upper())
        number = int(match.group(3))
        separator = match.group(4) or ""
        expected = last_numbers.get(sequence, 0) + 1
        # Sub-numbered sequences sometimes start at 0 (A2.0, A2.1, …).
        if sequence not in last_numbers and number == 0 and match.group(2)[-1:] == ".":
            expected = 0
        last_numbers[sequence] = number
        first_separators.setdefault(kind, separator)
        found.append(Caption(kind, block, number, expected, separator, first_separators[kind]))
    return found


def paragraphs(snapshot, blocks=None):
    return [Paragraph(block) for block in (snapshot.blocks if blocks is None else blocks) if block.text.strip()]


# Every paragraph holding a picture, logos included.
def pictures(snapshot, blocks=None):
    return [
        Picture(block) for block in (snapshot.blocks if blocks is None else blocks)
        if block.element.find(f".//{_DOC_PR}") is not None
    ]


def _neighbour(snapshot, index, step):
    position = index + step
    while 0 <= position < len(snapshot.blocks):
        if snapshot.blocks[position].text.strip():
            return snapshot.blocks[position]
        position += step
    return None


def is_caption(block, kind):
    if block is None:
        return False
    text = clean(block.text)
    if _CAPTION_TEXT[kind].match(text):
        return True
    other = "figure" if kind == "table" else "table"
    return bool(_CAPTION_STYLE.search(unaccent(fold(block.style or "")))) and not _CAPTION_TEXT[other].match(text)


def _table_label(table):
    for block in table.blocks:
        if block.text.strip():
            return _excerpt(block.text)
    return f"#{table.number}"


# ---- Table properties: each returns None when it holds, or a short excerpt
# of where it doesn't ----

def table_header_row_repeats(snapshot, table):
    first_row = table.element.find(_TR)
    if first_row is None or len(table.element.findall(_TR)) < 2:
        return None
    properties = first_row.find(_TR_PR)
    if properties is not None and _on(properties.find(_TBL_HEADER)):
        return None
    return _table_label(table)


def table_no_blank_cells(snapshot, table):
    for row in table.element.findall(_TR):
        cells = row.findall(_TC)
        texts = ["".join(node.text or "" for node in cell.iter(_T)).strip() for cell in cells]
        if any(not text and not has_image(cell) for text, cell in zip(texts, cells)):
            return _excerpt(" | ".join(text or "(blank)" for text in texts))
    return None


def table_wrapping_none(snapshot, table):
    properties = table.element.find(_TBL_PR)
    if properties is None or properties.find(_TBLP_PR) is None:
        return None
    return _table_label(table)


def _caption_blocks(snapshot, table):
    if not table.blocks:
        return None, None
    return _neighbour(snapshot, table.blocks[0].index, -1), _neighbour(snapshot, table.blocks[-1].index, 1)


def table_has_caption(snapshot, table):
    above, below = _caption_blocks(snapshot, table)
    if is_caption(above, "table") or is_caption(below, "table"):
        return None
    return _table_label(table)


def table_caption_above(snapshot, table):
    above, below = _caption_blocks(snapshot, table)
    # A table with no caption at all is table_has_caption's to report.
    if not is_caption(above, "table") and is_caption(below, "table"):
        return _excerpt(below.text)
    return None


def _text_width(body, element):
    # The section an element is in ends at the next section break after it.
    section = None
    seen = False
    for child in body.iter():
        if child is element:
            seen = True
        if seen and child.tag == _SECT_PR:
            section = child
            break
    if section is None:
        return None
    size = section.find(_PG_SZ)
    margins = section.find(_PG_MAR)
    if size is None or margins is None:
        return None
    return int(size.get(_W)) - int(margins.get(_LEFT) or 0) - int(margins.get(_RIGHT) or 0)


def table_fits_text_width(snapshot, table):
    grid = table.element.find(_TBL_GRID)
    available = _text_width(snapshot.document.element.body, table.element)
    if grid is None or available is None:
        return None
    width = sum(int(column.get(_W) or 0) for column in grid.findall(_GRID_COL))
    # A little over is how Word lays out most tables set to the full width.
    if width <= available * 1.03:
        return None
    return _table_label(table)


def table_no_footnote_row(snapshot, table):
    rows = table.element.findall(_TR)
    grid = table.element.find(_TBL_GRID)
    columns = len(grid.findall(_GRID_COL)) if grid is not None else 0
    if len(rows) < 3 or columns < 2:
        return None
    cells = rows[-1].findall(_TC)
    if len(cells) != 1:
        return None
    span = cells[0].find(f"{_TC_PR}/{_GRID_SPAN}")
    if span is None or int(span.get(_VAL)) < columns:
        return None
    return _excerpt("".join(node.text or "" for node in cells[0].iter(_T)))


def _styles_by_id(document):
    return {style.get(_STYLE_ID): style for style in document.styles.element.findall(_STYLE)}


# The first element at "path" in a style or the styles it is based on.
def _style_setting(styles, style_id, path):
    seen = set()
    while style_id in styles and style_id not in seen:
        seen.add(style_id)
        style = styles[style_id]
        found = style.find(path)
        if found is not None:
            return found
        based_on = style.find(_BASED_ON)
        style_id = based_on.get(_VAL) if based_on is not None else None
    return None


def _run_setting(styles, run, paragraph_style_id, tag):
    properties = run.find(_RPR)
    if properties is not None and properties.find(tag) is not None:
        return properties.find(tag)
    character_style = properties.find(_RSTYLE) if properties is not None else None
    if character_style is not None:
        found = _style_setting(styles, character_style.get(_VAL), f"{_RPR}/{tag}")
        if found is not None:
            return found
    return _style_setting(styles, paragraph_style_id, f"{_RPR}/{tag}")


def _paragraph_style_id(paragraph):
    properties = paragraph.find(_PPR)
    style = properties.find(_PSTYLE) if properties is not None else None
    return style.get(_VAL) if style is not None else None


# Only sizes set on the text or its styles are looked at; text that takes the
# document's default size passes.
def table_font_at_least_7(snapshot, table):
    styles = _styles_by_id(snapshot.document)
    for paragraph in table.element.iter(_P):
        style_id = _paragraph_style_id(paragraph)
        for run in paragraph.iter(_R):
            text = "".join(node.text or "" for node in run.iter(_T))
            size = _run_setting(styles, run, style_id, _SZ)
            if text.strip() and size is not None and int(size.get(_VAL)) < _SMALLEST_TABLE_TEXT:
                return f"{int(size.get(_VAL)) / 2:g} pt: {_excerpt(text)}"
    return None


# ---- Run formatting ----

def _run_formatting(styles, run, style_id):
    if run is None:
        return _PLAIN
    underline = _run_setting(styles, run, style_id, _U)
    position = _run_setting(styles, run, style_id, _VERT_ALIGN)
    return Formatting(
        _on(_run_setting(styles, run, style_id, _I)),
        underline is not None and underline.get(_VAL) not in (None, "none"),
        position is not None and position.get(_VAL) == "superscript",
    )


# One Formatting for each character of the block's text, from the text's own
# settings and its character and paragraph styles.
def character_formatting(document, block, styles=None):
    styles = _styles_by_id(document) if styles is None else styles
    style_id = _paragraph_style_id(block.element)
    formatting = []
    for text, run in text_pieces(block.element):
        formatting.extend([_run_formatting(styles, run, style_id)] * len(text))
    return formatting


# The block's text with <i>…</i> around italic text and <sup>…</sup> around
# superscript text, for a reader that only gets text. Spaces never open or
# close a mark.
def marked_text(document, block, styles=None):
    pieces = []
    italic, superscript = False, False
    for character, marks in zip(block.text, character_formatting(document, block, styles)):
        if character.strip() and (marks.italic, marks.superscript) != (italic, superscript):
            if superscript and (not marks.superscript or marks.italic != italic):
                pieces.append("</sup>")
            if marks.italic != italic:
                pieces.append("<i>" if marks.italic else "</i>")
            if marks.superscript and (not superscript or marks.italic != italic):
                pieces.append("<sup>")
            italic, superscript = marks.italic, marks.superscript
        pieces.append(character)
    if superscript:
        pieces.append("</sup>")
    if italic:
        pieces.append("</i>")
    return "".join(pieces)


# Stretches of italic text, with the spaces between italic words counted in.
def _italic_stretches(text, formatting):
    stretches = []
    start = None
    for position, (character, marks) in enumerate(zip(text + " ", formatting + [_PLAIN])):
        if marks.italic and character.strip():
            start = position if start is None else start
            end = position + 1
        elif start is not None and not character.isspace():
            stretches.append(text[start:end])
            start = None
        elif start is not None and position == len(text):
            stretches.append(text[start:end])
    return stretches


# The scientific names the document puts in italics somewhere, each with its
# genus alone and shortened ("Calanus finmarchicus", "Calanus",
# "C. finmarchicus"). Only an italic stretch that is a whole name counts, so
# italic titles and quotations are left out.
def _species_names_in_italics(snapshot, styles):
    names = set()
    for block in snapshot.blocks:
        formatting = character_formatting(snapshot.document, block, styles)
        if not any(marks.italic for marks in formatting):
            continue
        for stretch in _italic_stretches(block.text, formatting):
            name = " ".join(stretch.strip(" ,;:()").rstrip(".").split())
            if not _SPECIES_NAME.match(name) or set(name.split()[1:]) & _NOT_EPITHETS:
                continue
            names.add(name)
            genus, epithets = name.split(" ", 1)
            if not genus.endswith("."):
                names.add(genus)
                names.add(f"{genus[0]}. {epithets}")
    return names


# Every place a scientific name that is italic somewhere in the document
# appears, in the given blocks. Lists of contents and of figures are left out.
def species_names(snapshot, blocks=None):
    styles = _styles_by_id(snapshot.document)
    names = _species_names_in_italics(snapshot, styles)
    if not names:
        return []
    pattern = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True)) + r")(?!\w)")
    found = []
    for block in snapshot.blocks if blocks is None else blocks:
        if _CAPTION_LIST_STYLE.search(fold(block.style or "")):
            continue
        matches = list(pattern.finditer(block.text))
        if not matches:
            continue
        formatting = character_formatting(snapshot.document, block, styles)
        for match in matches:
            italic = all(formatting[position].italic for position in range(match.start(), match.end()) if match.string[position].isalpha())
            found.append(SpeciesName(match.group(0), block, match.start(), italic))
    return found


def species_name_italic(snapshot, species_name):
    if species_name.italic:
        return None
    text = species_name.block.text
    start = max(0, species_name.start - 30)
    end = species_name.start + len(species_name.name) + 30
    return _excerpt(("…" if start else "") + text[start:end] + ("…" if end < len(text) else ""), 120)


# ---- Caption properties ----

def caption_uses_style(snapshot, caption):
    if _CAPTION_STYLE.search(unaccent(fold(caption.block.style or ""))):
        return None
    return _excerpt(caption.block.text)


def caption_in_sequence(snapshot, caption):
    if caption.number == caption.expected:
        return None
    return _excerpt(caption.block.text)


def caption_punctuation_consistent(snapshot, caption):
    if caption.separator == caption.first_separator:
        return None
    return _excerpt(caption.block.text)


# ---- Paragraph properties ----

# The instruction of a field that started in an earlier paragraph and is still
# open at the start of this one, or None. Only a few paragraphs back are read.
def _instruction_from_earlier(element):
    instruction = ""
    for earlier in list(element.itersiblings(_P, preceding=True))[:3]:
        for run in reversed(list(earlier.iter(_R))):
            field_character = run.find(_FLD_CHAR)
            field_type = field_character.get(_FLD_CHAR_TYPE) if field_character is not None else None
            if field_type in ("separate", "end"):
                return None
            instruction = "".join(node.text or "" for node in run.iter(_INSTR_TEXT)) + instruction
            if field_type == "begin":
                return instruction
    return None


# The runs with underlining set on the text or its character style, outside a
# hyperlink (a hyperlink element, or a HYPERLINK field).
def underlined_outside_links(snapshot, block):
    styles = _styles_by_id(snapshot.document)
    style_id = _paragraph_style_id(block.element)
    # A field's instruction can be split over several runs, so it is read
    # whole, from the field's start to where its result begins.
    instruction = None
    in_field_link = False
    underlined = []
    for run in block.element.iter(_R):
        field_character = run.find(_FLD_CHAR)
        field_type = field_character.get(_FLD_CHAR_TYPE) if field_character is not None else None
        if field_type == "begin":
            instruction = ""
        if instruction is not None:
            instruction += "".join(node.text or "" for node in run.iter(_INSTR_TEXT))
        if field_type == "separate":
            if instruction is None:
                instruction = _instruction_from_earlier(block.element)
            in_field_link = "HYPERLINK" in (instruction or "")
            instruction = None
        if field_type == "end":
            in_field_link = False
            instruction = None
        if in_field_link or next(run.iterancestors(_HYPERLINK), None) is not None:
            continue
        underline = _run_setting(styles, run, style_id, _U)
        if underline is not None and underline.get(_VAL) not in (None, "none"):
            underlined.append(run)
    return underlined


def paragraph_underline_only_links(snapshot, paragraph):
    runs = underlined_outside_links(snapshot, paragraph.block)
    text = "".join(node.text or "" for run in runs for node in run.iter(_T)).strip()
    return _excerpt(text) if text else None


# Digits and asterisks that tie authors to addresses are superscript.
def paragraph_markers_superscript(snapshot, paragraph):
    text = paragraph.block.text
    formatting = character_formatting(snapshot.document, paragraph.block)
    for match in _ADDRESS_MARKER.finditer(text):
        if not all(formatting[position].superscript for position in range(match.start(), match.end()) if text[position] != ","):
            return _excerpt(text)
    return None


# A Canadian postal code, which ends a mailing address.
_POSTAL_CODE = re.compile(r"\b[A-Z]\d[A-Z] ?\d[A-Z]\d\b")


# The paragraph that ends a mailing address should hold the whole address,
# its lines ended by line breaks rather than paragraph marks.
def paragraph_address_breaks(snapshot, paragraph):
    text = paragraph.block.text.strip()
    if _POSTAL_CODE.search(text) and "\n" not in text:
        return _excerpt(text)
    return None


# Whether a paragraph's style shows it in capitals.
def style_has_caps(document, block):
    styles = _styles_by_id(document)
    return _on(_style_setting(styles, _paragraph_style_id(block.element), f"{_RPR}/{_CAPS}"))


# ---- Figure properties ----

def _figure_label(snapshot, figure):
    below = _neighbour(snapshot, figure.block.index, 1)
    if figure.block.text.strip():
        return _excerpt(figure.block.text)
    if below is not None:
        return _excerpt(below.text)
    return f"p. {figure.block.page}"


def figure_inline(snapshot, figure):
    element = figure.block.element
    if element.find(f".//{_ANCHOR}") is None and element.find(f".//{_PICT}") is None:
        return None
    return _figure_label(snapshot, figure)


def figure_single_image(snapshot, figure):
    element = figure.block.element
    pictures = len(element.findall(f".//{_DRAWING}")) + len(element.findall(f".//{_PICT}"))
    grouped = any(element.find(f".//{tag}") is not None for tag in _GROUPS)
    if pictures == 1 and not grouped:
        return None
    return _figure_label(snapshot, figure)


def figure_no_text_boxes(snapshot, figure):
    if all(figure.block.element.find(f".//{tag}") is None for tag in _TEXT_BOXES):
        return None
    return _figure_label(snapshot, figure)


def figure_caption_below(snapshot, figure):
    below = _neighbour(snapshot, figure.block.index, 1)
    if is_caption(below, "figure") or is_caption(figure.block, "figure"):
        return None
    return _figure_label(snapshot, figure)


# "Figure 3." from the caption under a figure, or None when it has none.
def figure_number_text(snapshot, figure):
    for block in (figure.block, _neighbour(snapshot, figure.block.index, 1)):
        match = _FIGURE_NUMBER.match(clean(block.text)) if block is not None else None
        if match:
            return match.group(1).rstrip(".") + "."
    return None


def _alt_texts(element):
    return [(properties.get("descr") or "").strip() for properties in element.iter(_DOC_PR)]


# "Figure 1" and "Figure 1." are both accepted: the two CSAS guides differ.
def figure_alt_text_is_number(snapshot, figure):
    expected = figure_number_text(snapshot, figure)
    alt_texts = _alt_texts(figure.block.element)
    if expected is None or not alt_texts:
        return None
    wanted = " ".join(expected.split()).casefold().rstrip(".")
    if all(" ".join(alt_text.split()).casefold().rstrip(".") == wanted for alt_text in alt_texts):
        return None
    return f"{expected} → {alt_texts[0] or '(none)'}"


# ---- Hyperlink properties ----

def link_meaningful_text(snapshot, link):
    text = link.text.strip()
    if link.target.startswith("mailto:") or not text:
        return None
    if _URL_TEXT.match(text) or text.rstrip("/") == link.target.rstrip("/"):
        return _excerpt(text)
    return None


# Only links to Government of Canada pages are looked at; a page with no
# language in its address passes.
def link_language_matches(snapshot, link, language):
    other = "fr" if language == "en" else "en"
    if not _GOVERNMENT_HOST.match(link.target):
        return None
    if _LINK_LANGUAGE[other].search(link.target) and not _LINK_LANGUAGE[language].search(link.target):
        return _excerpt(link.target)
    return None


# A DOI handle, or a government or academic site that can be told from its
# address (gc.ca, .gov, .edu, .ac.uk, and so on). Universities with an
# ordinary address, such as ubc.ca, are not recognised.
def link_doi_or_institution(snapshot, link):
    if link.target.startswith("mailto:"):
        return None
    host = (urlsplit(link.target).hostname or "").casefold()
    if _TRUSTED_HOST.search(host):
        return None
    return _excerpt(link.target)


# A CSAS publication is linked by its HTML page on the CSAS site, not a PDF
# there or a copy in the DFO Library or on publications.gc.ca.
def link_csas_html_page(snapshot, link):
    if _CSAS_PDF.search(link.target):
        return _excerpt(link.target)
    if _CSAS_ARCHIVE.search(link.target) and _CSAS_CITATION.search(clean(link.block.text)):
        return _excerpt(link.target)
    return None


# ---- Picture properties ----

def picture_no_alt_text(snapshot, picture):
    alt_texts = [alt_text for alt_text in _alt_texts(picture.block.element) if alt_text]
    return _excerpt(alt_texts[0]) if alt_texts else None


# Judged over all the pictures found, since a region can hold other pictures
# beside the logo: one of them must have the expected alt text.
def pictures_alt_text_is(found, expected):
    wanted = {" ".join(text.split()).casefold() for text in expected}
    alt_texts = [alt_text for picture in found for alt_text in _alt_texts(picture.block.element)]
    if any(" ".join(alt_text.split()).casefold() in wanted for alt_text in alt_texts):
        return None
    return _excerpt(" | ".join(alt_text or "(none)" for alt_text in alt_texts)) or "(no picture)"


# ---- Table rows ----

# The rows of the tables among the blocks. Unlike tables(), this reads the
# blocks it is given, so it also finds a table in a header or footer.
def table_rows(snapshot, blocks=None):
    rows = {}
    for block in snapshot.blocks if blocks is None else blocks:
        if block.table is not None and block.text.strip():
            rows.setdefault((block.table, block.row), []).append(block)
    return [TableRow(row_blocks) for row_blocks in rows.values()]


def _alignment(styles, block):
    if block.alignment:
        return block.alignment
    found = _style_setting(styles, _paragraph_style_id(block.element), f"{_PPR}/{_JC}")
    return found.get(_VAL) if found is not None else "left"


# A running header: the region on the left and the title on the right.
def row_left_then_right(snapshot, row):
    if len(row.blocks) < 2:
        return None
    styles = _styles_by_id(snapshot.document)
    first, last = row.blocks[0], row.blocks[-1]
    if _alignment(styles, first) not in ("left", "start", "both", "distribute"):
        return _excerpt(first.text)
    if _alignment(styles, last) not in ("right", "end"):
        return _excerpt(last.text)
    return None


# ---- Lists ----

def _numbering_root(document):
    for relationship in document.part.rels.values():
        if relationship.reltype == RT.NUMBERING:
            return relationship.target_part.element
    return None


def _style_num_pr(document, style_id):
    styles = {style.get(_STYLE_ID): style for style in document.styles.element}
    seen = set()
    while style_id in styles and style_id not in seen:
        seen.add(style_id)
        style = styles[style_id]
        num_pr = style.find(f"{_PPR}/{_NUM_PR}")
        if num_pr is not None:
            return num_pr
        based_on = style.find(_BASED_ON)
        style_id = based_on.get(_VAL) if based_on is not None else None
    return None


# (list id, level, "bullet" | "number") for a paragraph that is a list item,
# else None. Numbered headings are not list items.
def list_item(document, block):
    if block.heading_level is not None or _HEADING_STYLE.match(unaccent(fold(block.style or ""))):
        return None
    properties = block.element.find(_PPR)
    num_pr = properties.find(_NUM_PR) if properties is not None else None
    style = properties.find(_PSTYLE) if properties is not None else None
    style_num_pr = _style_num_pr(document, style.get(_VAL)) if style is not None else None
    num_id = None
    level = None
    for source in (num_pr, style_num_pr):
        if source is None:
            continue
        if num_id is None and source.find(_NUM_ID) is not None:
            num_id = source.find(_NUM_ID).get(_VAL)
        if level is None and source.find(_ILVL) is not None:
            level = int(source.find(_ILVL).get(_VAL))
    if num_id in (None, "0"):
        return None
    level = level or 0
    kind = "number"
    numbering = _numbering_root(document)
    if numbering is not None:
        number = next((item for item in numbering.findall(_NUM) if item.get(_NUM_ID) == num_id), None)
        abstract_id = number.find(_ABSTRACT_NUM_ID).get(_VAL) if number is not None else None
        abstract = next(
            (item for item in numbering.findall(_ABSTRACT_NUM) if item.get(_ABSTRACT_NUM_ID) == abstract_id), None,
        )
        levels = abstract.findall(_LVL) if abstract is not None else []
        definition = next((item for item in levels if item.get(_ILVL) == str(level)), None)
        number_format = definition.find(_NUM_FMT) if definition is not None else None
        if number_format is not None and number_format.get(_VAL) == "bullet":
            kind = "bullet"
    return num_id, level, kind


def typed_bullet(block):
    return bool(_TYPED_BULLET.match(block.text))


# Three markers of one kind in order, as in "(i) … (ii) … (iii)". Captions
# are left out: they name the panels of a figure as "(a) … (b) … (c)".
def inline_enumeration(block):
    if block.table is not None or is_caption(block, "table") or is_caption(block, "figure"):
        return False
    markers = set(_ENUMERATION_MARKER.findall(block.text.casefold()))
    return any(set(sequence) <= markers for sequence in _ENUMERATION_SEQUENCES)


# ---- Images ----

def _parts_by_root(document):
    parts = {id(document.part.element): document.part}
    for part in document.part.package.parts:
        element = getattr(part, "element", None)
        if element is not None:
            parts[id(element)] = part
    return parts


# The SHA-256 of each picture in the paragraphs, in the order they appear.
def image_fingerprints(document, elements):
    parts = _parts_by_root(document)
    fingerprints = []
    for element in elements:
        part = parts.get(id(element.getroottree().getroot()))
        if part is None:
            continue
        for node in element.iter(_BLIP, _IMAGEDATA):
            relationship = part.rels.get(node.get(_EMBED) or node.get(_RID))
            if relationship is not None and not relationship.is_external:
                fingerprints.append(hashlib.sha256(relationship.target_part.blob).hexdigest())
    return fingerprints


# ---- Document-wide properties ----

def has_comments(document):
    return any(True for _ in document.element.body.iter(*_COMMENTS))


def tracked_change_count(document):
    return sum(1 for _ in document.element.body.iter(*_TRACKED))


# The text of the header on the pages after the first of each section, from
# the section that defines it. Asking python-docx for the header of a linked
# first section would add one, so the definitions are found by hand.
def running_header_texts(document):
    texts = []
    defined = None
    for section in document.sections:
        if not section.header.is_linked_to_previous:
            defined = section.header._element
        if defined is not None:
            paragraphs = ["".join(node.text or "" for node in paragraph.iter(_T)) for paragraph in defined.iter(_P)]
            texts.append(" ".join(" ".join(paragraphs).split()))
    return texts


def has_watermark(document):
    for root in iter_header_footer_roots(document):
        if any(True for _ in root.iter(_TEXTPATH)):
            return True
        if any("watermark" in (shape.get("id") or "").casefold() for shape in root.iter(_SHAPE)):
            return True
        if any("watermark" in (properties.get("name") or "").casefold() for properties in root.iter(_DOC_PR)):
            return True
    return False


# ---- Changes ----

def set_header_row_repeats(table):
    first_row = table.element.find(_TR)
    properties = first_row.find(_TR_PR)
    if properties is None:
        properties = OxmlElement("w:trPr")
        first_row.insert(0, properties)
    for existing in properties.findall(_TBL_HEADER):
        properties.remove(existing)
    properties.append(OxmlElement("w:tblHeader"))


def set_wrapping_none(table):
    properties = table.element.find(_TBL_PR)
    properties.remove(properties.find(_TBLP_PR))


def set_alt_text(block, text):
    for properties in block.element.iter(_DOC_PR):
        properties.set("descr", text)


# Returns whether the paragraph was changed.
def set_keep_with_next(element):
    properties = element.find(_PPR)
    if properties is None:
        properties = OxmlElement("w:pPr")
        element.insert(0, properties)
    if _on(properties.find(_KEEP_NEXT)):
        return False
    for existing in properties.findall(_KEEP_NEXT):
        properties.remove(existing)
    # keepNext sits near the start of the paragraph properties.
    position = 1 if properties.find(_PSTYLE) is not None else 0
    properties.insert(position, OxmlElement("w:keepNext"))
    return True
