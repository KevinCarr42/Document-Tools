import re
from collections import namedtuple

from docx.oxml.ns import qn

from src.formatting.snapshot import text_pieces

# How a document is formatted next to its template: page setups, what each
# style looks like, and formatting set by hand on top of a style. What is read
# from a template is kept as JSON, so everything here is plain values.

# places — the paragraphs (Block) a difference shows up in.
StyleDifference = namedtuple("StyleDifference", ["style", "values", "places"])

DEFAULT_STYLE = "Normal"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_VAL = qn("w:val")
_RPR = qn("w:rPr")
_PPR = qn("w:pPr")
_OFF = ("0", "false", "off", "none")
_JUSTIFICATION = {"start": "left", "end": "right"}
# Characters of these fonts are symbols, not text in another font.
_SYMBOL_FONTS = re.compile(r"symbol|dings|math|ms gothic", re.IGNORECASE)
_NEAR_BLACK = re.compile(r"^([0-3][0-9A-F]){3}$")
# In points: Word rounds measurements when it saves.
_TOLERANCE = 0.6
# Line spacing is a number of lines: 1.15 is not 1.
_LINE_TOLERANCE = 0.05
_PAGE_TOLERANCE = 2


def is_symbol_font(name):
    return bool(name and _SYMBOL_FONTS.search(name))


def _points(value, per_point):
    if value is None or not re.fullmatch(r"-?\d+(\.\d+)?", value):
        return None
    return round(float(value) / per_point, 1)


# "Body Text,bt" is the style "Body Text" with a second name, and the French
# templates write "Caption-Table" where the English ones write "Caption - Table".
def style_key(name):
    return re.sub(r"[\W_]+", "", (name or DEFAULT_STYLE).split(",")[0]).casefold()


# ---- Pages ----

def page_setups(document):
    setups = []
    for section in document.sections:
        size = (section.page_width, section.page_height)
        margins = (section.top_margin, section.bottom_margin, section.left_margin, section.right_margin)
        if None in size + margins:
            continue
        setups.append({
            "size": [round(length.pt) for length in size],
            "margins": [round(abs(length.pt), 1) for length in margins],
        })
    return setups


def _close(first, second, tolerance):
    return all(abs(one - other) <= tolerance for one, other in zip(first, second))


# Whether a section's pages have the paper size of the template. A landscape
# page is the same paper turned.
def size_matches(setup, template_setups):
    return any(_close(sorted(setup["size"]), sorted(other["size"]), _PAGE_TOLERANCE) for other in template_setups)


# The margins turn with the page, so on a landscape page they may be in another order.
def margins_match(setup, template_setups):
    landscape = setup["size"][0] > setup["size"][1]
    for other in template_setups:
        if _close(setup["margins"], other["margins"], _PAGE_TOLERANCE):
            return True
        if landscape and _close(sorted(setup["margins"]), sorted(other["margins"]), _PAGE_TOLERANCE):
            return True
    return False


# ---- Styles ----

# {"major": name, "minor": name}, the fonts of the document's theme.
def theme_fonts(document):
    for part in document.part.package.iter_parts():
        if re.search(r"/theme/theme\d+\.xml$", str(part.partname)):
            blob = part.blob.decode("utf-8", errors="replace")
            found = {}
            for kind in ("major", "minor"):
                match = re.search(rf"<a:{kind}Font>.*?<a:latin[^>]*typeface=\"([^\"]*)\"", blob, re.DOTALL)
                if match:
                    found[kind] = match.group(1)
            return found
    return {}


def run_values(properties, theme):
    values = {}
    if properties is None:
        return values
    fonts = properties.find(qn("w:rFonts"))
    if fonts is not None:
        theme_font = fonts.get(qn("w:asciiTheme"))
        name = theme.get(theme_font[:5]) if theme_font else fonts.get(qn("w:ascii"))
        # "ArialMT" and "Arial-BoldMT" are Arial as a PDF names it.
        if name:
            name = re.sub(r"(-\w+)?MT$", "", name)
        # "Arial Bold" is how some templates write Arial in bold.
        if name and name.casefold().endswith(" bold"):
            values["font"] = name[:-5]
            values["bold"] = True
        elif name:
            values["font"] = name
    size = properties.find(qn("w:sz"))
    if size is not None:
        values["size"] = _points(size.get(_VAL), 2)
    for key, tag in (("bold", "w:b"), ("italic", "w:i")):
        element = properties.find(qn(tag))
        if element is not None and not values.get(key):
            values[key] = element.get(_VAL) not in _OFF
    colour = properties.find(qn("w:color"))
    if colour is not None:
        value = (colour.get(_VAL) or "auto").upper()
        # Black, whichever way it is written, and the near-black of text pasted from a web page.
        dark = value == "AUTO" or _NEAR_BLACK.match(value) or colour.get(qn("w:themeColor")) in ("text1", "dark1")
        values["colour"] = "auto" if dark else value
    return values


def _paragraph_values(properties):
    values = {}
    if properties is None:
        return values
    justification = properties.find(qn("w:jc"))
    if justification is not None:
        values["alignment"] = _JUSTIFICATION.get(justification.get(_VAL), justification.get(_VAL))
    spacing = properties.find(qn("w:spacing"))
    if spacing is not None:
        for key, attribute in (("before", "w:before"), ("after", "w:after")):
            if spacing.get(qn(attribute)) is not None:
                values[key] = _points(spacing.get(qn(attribute)), 20)
        if spacing.get(qn("w:line")) is not None:
            exact = spacing.get(qn("w:lineRule")) in ("exact", "atLeast")
            values["line"] = _points(spacing.get(qn("w:line")), 20 if exact else 240)
    indent = properties.find(qn("w:ind"))
    if indent is not None:
        for key, names in (("left", ("w:left", "w:start")), ("right", ("w:right", "w:end"))):
            value = next((indent.get(qn(name)) for name in names if indent.get(qn(name)) is not None), None)
            if value is not None:
                values[key] = _points(value, 20)
        if indent.get(qn("w:hanging")) is not None:
            values["first_line"] = -(_points(indent.get(qn("w:hanging")), 20) or 0)
        elif indent.get(qn("w:firstLine")) is not None:
            values["first_line"] = _points(indent.get(qn("w:firstLine")), 20)
    return values


_DEFAULTS = {
    "font": "Times New Roman", "size": 10.0, "bold": False, "italic": False, "colour": "auto",
    "alignment": "left", "before": 0.0, "after": 0.0, "line": 1.0, "left": 0.0, "right": 0.0, "first_line": 0.0,
}


# What each paragraph style looks like once everything it is based on is
# counted: {style key: {"name", "values"}}.
def style_formats(document):
    theme = theme_fonts(document)
    base = dict(_DEFAULTS)
    defaults = document.styles.element.find(qn("w:docDefaults"))
    if defaults is not None:
        base.update(run_values(defaults.find(f"{qn('w:rPrDefault')}/{_RPR}"), theme))
        base.update(_paragraph_values(defaults.find(f"{qn('w:pPrDefault')}/{_PPR}")))
    elements = {element.get(qn("w:styleId")): element for element in document.styles.element.findall(qn("w:style"))}
    formats = {}
    for style_id, element in elements.items():
        if element.get(qn("w:type")) != "paragraph":
            continue
        chain = []
        while element is not None and element not in chain:
            chain.append(element)
            based_on = element.find(qn("w:basedOn"))
            element = elements.get(based_on.get(_VAL)) if based_on is not None else None
        values = dict(base)
        for ancestor in reversed(chain):
            values.update(run_values(ancestor.find(_RPR), theme))
            values.update(_paragraph_values(ancestor.find(_PPR)))
        name = chain[0].find(qn("w:name")).get(_VAL)
        formats[style_key(name)] = {"name": name.split(",")[0].strip(), "values": values}
    return formats


def read_template(document):
    return {"pages": page_setups(document), "styles": style_formats(document)}


# Black is never a difference: the templates colour some headings to mark them
# as text to replace.
def _differs(expected, found, what=None):
    if what == "colour" and found == "auto":
        return False
    if isinstance(expected, float) and isinstance(found, (int, float)):
        return abs(expected - found) > (_LINE_TOLERANCE if what == "line" else _TOLERANCE)
    if isinstance(expected, str) and isinstance(found, str):
        return expected.casefold() != found.casefold()
    return expected != found


# [(what, in the template, in the document)] for the values that are not the same.
def value_differences(expected, values):
    return [(what, expected[what], values[what]) for what in expected if _differs(expected[what], values[what], what)]


# The styles the text uses that the template has too, but with another look.
# values is [(what, in the template, in the document)].
def style_differences(blocks, document_styles, template_styles):
    used = {}
    for block in blocks:
        if block.text.strip():
            used.setdefault(style_key(block.style), []).append(block)
    found = []
    for key, places in used.items():
        if key not in document_styles or key not in template_styles:
            continue
        different = value_differences(template_styles[key]["values"], document_styles[key]["values"])
        if different:
            found.append(StyleDifference(template_styles[key]["name"], different, places))
    return found


# The paragraphs whose style the template does not have, by style. Normal is in
# every document but is not meant for text: the templates have Body Text.
def foreign_styles(blocks, template_styles):
    found = {}
    for block in blocks:
        key = style_key(block.style)
        plain = key == style_key(DEFAULT_STYLE) and block.table is None
        if block.text.strip() and (plain or key not in template_styles):
            found.setdefault(block.style or DEFAULT_STYLE, []).append(block)
    return found


# ---- Set by hand ----

# What the character styles set, {style id: values}. Text pasted from a web page
# or an email brings its own ("cf01").
def character_styles(document, theme):
    return {
        style.get(qn("w:styleId")): run_values(style.find(_RPR), theme)
        for style in document.styles.element.findall(qn("w:style")) if style.get(qn("w:type")) == "character"
    }


# Links are blue, or purple once visited; underlined text in another colour is not one.
def looks_like_a_link(properties, colour):
    if properties is None or properties.find(qn("w:u")) is None or not re.fullmatch(r"[0-9A-F]{6}", colour or ""):
        return False
    red, green, blue = (int(colour[start:start + 2], 16) for start in (0, 2, 4))
    return blue > red and blue > green


# The text of a paragraph whose font, size, or colour was set on the text
# itself and is not the expected one: [(what, expected, on the text, the
# text)]. Table text is often made smaller to fit, so only its font counts.
# styles is what character_styles returns.
def text_set_by_hand(block, expected, theme, styles=None):
    kinds = ("font",) if block.table is not None else ("font", "size", "colour")
    found = []
    for text, run in text_pieces(block.element):
        if run is None or not re.search(r"\w", text) or run.getparent().tag == qn("w:hyperlink"):
            continue
        properties = run.find(_RPR)
        style = properties.find(qn("w:rStyle")) if properties is not None else None
        styled = (styles or {}).get(style.get(_VAL), {}) if style is not None else {}
        # A character style's colour is meant (Hyperlink); its font and size are not.
        values = {kind: value for kind, value in styled.items() if kind != "colour"}
        values.update(run_values(properties, theme))
        for kind in kinds:
            if kind not in values or not _differs(expected[kind], values[kind], kind):
                continue
            if kind == "colour" and looks_like_a_link(properties, values["colour"]):
                continue
            if kind == "font" and is_symbol_font(values["font"]):
                continue
            if found and found[-1][0] == kind and found[-1][2] == values[kind]:
                found[-1] = (*found[-1][:3], found[-1][3] + text)
            else:
                found.append((kind, expected[kind], values[kind], text))
    return found


# The alignment, indents, and spacing set on a paragraph itself that are not
# the expected ones: [(what, expected, on the paragraph)].
def paragraph_set_by_hand(block, expected):
    if block.table is not None:
        return []
    values = _paragraph_values(block.element.find(_PPR))
    return [
        (what, expected[what], value) for what, value in values.items() if _differs(expected[what], value, what)
    ]
