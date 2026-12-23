import io

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.styles.style import ParagraphStyle
from docx.text.run import Run

from src.doc_styler import apply_format_spec_bytes
from src.formatting import document_look
from src.formatting.elements import style_has_caps, underlined_outside_links
from src.formatting.snapshot import build_snapshot, clean, text_pieces

# Makes a document look like its template: the pages, the styles, and the text
# that was formatted by hand on top of its style. template is what
# document_look.read_template returns.

_RPR = qn("w:rPr")
_PPR = qn("w:pPr")
_VAL = qn("w:val")
_ALIGNMENTS = {
    "left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
    "right": WD_ALIGN_PARAGRAPH.RIGHT, "both": WD_ALIGN_PARAGRAPH.JUSTIFY,
}
_SPACING = {"before": ("w:before", "w:beforeAutospacing", "w:beforeLines"),
            "after": ("w:after", "w:afterAutospacing", "w:afterLines"), "line": ("w:line", "w:lineRule")}
_INDENTS = {"left": ("w:left", "w:start"), "right": ("w:right", "w:end"), "first_line": ("w:firstLine", "w:hanging")}
_PARAGRAPH_LENGTHS = {
    "before": "space_before", "after": "space_after", "left": "left_indent", "right": "right_indent",
    "first_line": "first_line_indent",
}
# Text in a table is often made smaller to fit, but the checklist asks for at least this.
_SMALLEST_TABLE_TEXT = 7


# ---- Pages and styles ----

def _set_pages(document, pages):
    count = 0
    setups = document_look.page_setups(document)
    sections = list(document.sections)
    # A section with no measurements of its own has no setup to compare.
    if len(setups) != len(sections):
        return count
    width, height = sorted(pages[0]["size"])
    top, bottom, left, right = pages[0]["margins"]
    for section, setup in zip(sections, setups):
        size_matches = document_look.size_matches(setup, pages)
        margins_match = document_look.margins_match(setup, pages)
        if not size_matches:
            landscape = setup["size"][0] > setup["size"][1]
            section.page_width = Pt(height if landscape else width)
            section.page_height = Pt(width if landscape else height)
        if not margins_match:
            section.top_margin, section.bottom_margin = Pt(top), Pt(bottom)
            section.left_margin, section.right_margin = Pt(left), Pt(right)
        count += int(not size_matches or not margins_match)
    return count


def _set_style_value(style, what, value):
    font = style.font
    if what == "font":
        font.name = value
        fonts = style.element.find(f"{_RPR}/{qn('w:rFonts')}")
        for attribute in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme"):
            fonts.attrib.pop(qn(attribute), None)
        fonts.set(qn("w:cs"), value)
    elif what == "size":
        font.size = Pt(value)
    elif what in ("bold", "italic"):
        setattr(font, what, value)
    elif what == "colour":
        # The templates colour some headings to mark them as text to replace.
        colour = style.element.get_or_add_rPr().get_or_add_color()
        for attribute in list(colour.attrib):
            del colour.attrib[attribute]
        colour.set(_VAL, "auto")
    elif what == "alignment" and value in _ALIGNMENTS:
        style.paragraph_format.alignment = _ALIGNMENTS[value]
    elif what == "line":
        style.paragraph_format.line_spacing = value
    elif what in _PARAGRAPH_LENGTHS:
        setattr(style.paragraph_format, _PARAGRAPH_LENGTHS[what], Pt(value))


def _set_styles(document, template_styles):
    changed = set()
    styles = [
        style for style in document.styles
        if isinstance(style, ParagraphStyle) and document_look.style_key(style.name) in template_styles
    ]
    # Changing a style changes those based on it, so what is left is looked at again.
    for _ in range(3):
        formats = document_look.style_formats(document)
        different = False
        for style in styles:
            key = document_look.style_key(style.name)
            for what, expected, found in document_look.value_differences(
                    template_styles[key]["values"], formats[key]["values"]):
                _set_style_value(style, what, expected)
                changed.add(key)
                different = True
        if not different:
            break
    return len(changed)


# ---- Set by hand ----

def _drop(properties, *tags):
    for tag in tags:
        element = properties.find(qn(tag))
        if element is not None:
            properties.remove(element)


def _clear_text(block, theme, character_styles):
    in_table = block.table is not None
    for run in {id(run): run for _, run in text_pieces(block.element) if run is not None}.values():
        properties = run.find(_RPR)
        if properties is None or run.getparent().tag == qn("w:hyperlink"):
            continue
        values = document_look.run_values(properties, theme)
        if document_look.is_symbol_font(values.get("font")):
            continue
        style = properties.find(qn("w:rStyle"))
        styled = character_styles.get(style.get(_VAL), {}) if style is not None else {}
        bold = values.get("bold", styled.get("bold"))
        italic = values.get("italic", styled.get("italic"))
        size = values.get("size", styled.get("size"))
        # A style that brings its own font or size goes too, but not its bold and italics.
        brings_look = "font" in styled or "size" in styled
        if brings_look and not document_look.is_symbol_font(styled.get("font")):
            properties.remove(style)
        _drop(properties, "w:rFonts")
        if not in_table or (size is not None and size < _SMALLEST_TABLE_TEXT):
            _drop(properties, "w:sz", "w:szCs")
        if not in_table and "colour" in values and not document_look.looks_like_a_link(properties, values["colour"]):
            _drop(properties, "w:color")
        # The font "Arial Bold" is what makes its text bold.
        if bold and properties.find(qn("w:b")) is None:
            Run(run, None).bold = True
        if italic and properties.find(qn("w:i")) is None:
            Run(run, None).italic = True


def _clear_mark(block):
    # The paragraph mark sets how a list number looks.
    mark = block.element.find(f"{_PPR}/{_RPR}")
    if mark is not None and block.table is None:
        _drop(mark, "w:rFonts", "w:sz", "w:szCs", "w:color")


def _clear_paragraph(block, different):
    properties = block.element.find(_PPR)
    for what in different:
        if what == "alignment":
            _drop(properties, "w:jc")
        for tag, attributes in (("w:spacing", _SPACING), ("w:ind", _INDENTS)):
            element = properties.find(qn(tag))
            if element is None or what not in attributes:
                continue
            for attribute in attributes[what]:
                element.attrib.pop(qn(attribute), None)
            if not element.attrib:
                properties.remove(element)


# A heading whose style is in capitals, with the capitals turned off on the text.
def _restore_capitals(document, block):
    if block.heading_level is None or not style_has_caps(document, block):
        return False
    text = clean(block.text)
    changed = False
    for run in block.element.iter(qn("w:r")):
        properties = run.find(_RPR)
        capitals = properties.find(qn("w:caps")) if properties is not None else None
        if capitals is not None and capitals.get(_VAL) in ("0", "false", "off"):
            properties.remove(capitals)
            changed = True
    return changed and text != text.upper()


def _too_small(block, theme):
    return block.table is not None and any(
        run is not None and text.strip()
        and (document_look.run_values(run.find(_RPR), theme).get("size") or _SMALLEST_TABLE_TEXT) < _SMALLEST_TABLE_TEXT
        for text, run in text_pieces(block.element)
    )


# A typed web address may be underlined as a link would be; it stays for the
# checklist to report.
def _clear_underlines(snapshot, block):
    count = 0
    for run in underlined_outside_links(snapshot, block):
        properties = run.find(_RPR)
        underline = properties.find(qn("w:u")) if properties is not None else None
        text = "".join(node.text or "" for node in run.iter(qn("w:t")))
        colour = document_look.run_values(properties, {}).get("colour")
        if underline is None or "://" in text or "www." in text or "@" in text:
            continue
        if document_look.looks_like_a_link(properties, colour):
            continue
        properties.remove(underline)
        count += int(bool(text.strip()))
    return count


# spec_id names one of the CSAS style sheets (doc_styler), which also sets what
# a comparison doesn't look at, such as borders and capitals. The summary's
# places are the paragraphs (Block.index) that were formatted by hand.
def apply_template_bytes(docx_bytes, template, spec_id=None):
    if spec_id is not None:
        docx_bytes, _ = apply_format_spec_bytes(docx_bytes, spec_id)
    snapshot = build_snapshot(docx_bytes)
    document = snapshot.document
    pages = _set_pages(document, template["pages"]) if template["pages"] else 0
    styles = _set_styles(document, template["styles"])
    theme = document_look.theme_fonts(document)
    character_styles = document_look.character_styles(document, theme)
    normal = document_look.style_key(document_look.DEFAULT_STYLE)
    places = []
    for block in snapshot.blocks:
        key = document_look.style_key(block.style)
        if not block.text.strip() or key not in template["styles"]:
            continue
        expected = template["styles"][key]["values"]
        by_hand = document_look.text_set_by_hand(block, expected, theme, character_styles)
        different = [] if key == normal else [what for what, _, _ in document_look.paragraph_set_by_hand(block, expected)]
        too_small = _too_small(block, theme)
        if by_hand or too_small:
            _clear_text(block, theme, character_styles)
            _clear_mark(block)
        if different:
            _clear_paragraph(block, different)
        underlines = _clear_underlines(snapshot, block)
        capitals = _restore_capitals(document, block)
        if by_hand or different or too_small or underlines or capitals:
            places.append(block.index)
    output = io.BytesIO()
    document.save(output)
    return output.getvalue(), {"pages": pages, "styles": styles, "places": places}
