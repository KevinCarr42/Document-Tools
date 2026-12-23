import io
import re

from docx.oxml.ns import qn

from src.formatting.document_look import style_key
from src.formatting.elements import is_caption, list_item, typed_bullet
from src.formatting.snapshot import build_snapshot, clean, text_pieces

# Formatting that does a style's job by hand: blank paragraphs for spacing,
# typed bullets, extra spaces. The checks and the corrections both use what is
# found here, so they never disagree.

_R = qn("w:r")
_T = qn("w:t")
_TAB = qn("w:tab")
_RPR = qn("w:rPr")
_PPR = qn("w:pPr")
_TBL = qn("w:tbl")
_P = qn("w:p")
_SECT_PR = qn("w:sectPr")
_VAL = qn("w:val")
_BARE_TAGS = (_R, _RPR, _T, qn("w:proofErr"))
_BODY_STYLES = (style_key("Body Text"), style_key("Normal"))
_LIST_BULLET = style_key("List Bullet")
_MARKER = re.compile(r"^\s*[•▪◦●■□➢►*–-]\s+")
# More than one space inside a line, and spaces before a comma or a period.
_EXTRA_SPACES = re.compile(r"(?<=\S) ( +)(?=\S)|(?<=[\w)\]])( +)(?=[,.](?:\s|$))")
_HEADING_END = re.compile(r"[\s.,:;]+$")
_AFTER_COLON = re.compile(r"(?<=:)[\s.,:;]+$")
# The heading of the address block ends with a colon in the templates.
_COLON_HEADING = re.compile(r"AVAILABLE FROM THE|DISPONIBLE AUPR", re.IGNORECASE)
_LONGEST_BOLD_HEADING = 100
_SHORTEST_ITALIC_TEXT = 60


# ---- Finding ----

# A paragraph with nothing in it at all: no picture, break, field, bookmark,
# comment, or end of a section.
def _is_bare(block):
    if block.table is not None or block.text.strip():
        return False
    properties = block.element.find(_PPR)
    if properties is not None and (
            properties.find(_SECT_PR) is not None or properties.find(qn("w:pageBreakBefore")) is not None):
        return False
    inside = [node for child in block.element if child.tag != _PPR for node in child.iter()]
    formatting = {id(node) for run in inside if run.tag == _R for part in run.findall(_RPR) for node in part.iter()}
    return all(node.tag in _BARE_TAGS or id(node) in formatting for node in inside)


# Two or more blank paragraphs in a row, as lists of blocks. The pages before
# the first heading (a cover, a title page) are often laid out with them.
def blank_groups(snapshot):
    groups = []
    current = []
    after_heading = False
    for block in snapshot.blocks:
        if after_heading and block.heading_level is None and _is_bare(block):
            current.append(block)
            continue
        if len(current) > 1:
            groups.append(current)
        current = []
        after_heading = after_heading or (block.heading_level is not None and bool(block.text.strip()))
    if len(current) > 1:
        groups.append(current)
    return groups


def empty_headings(snapshot):
    return [block for block in snapshot.blocks if block.heading_level is not None and _is_bare(block)]


def _is_contents_entry(block):
    return style_key(block.style).startswith(("toc", "tm", "tableoffigures"))


def extra_spaces(snapshot):
    return [
        block for block in snapshot.blocks
        if block.table is None and not _is_contents_entry(block) and _EXTRA_SPACES.search(block.text)
    ]


# A typed asterisk is a bullet only beside other list items: under a table it
# is a note.
def _starred_item(snapshot, block):
    if not re.match(r"^\s*\*\s", block.text):
        return False
    for step in (-1, 1):
        position = block.index + step
        while 0 <= position < len(snapshot.blocks) and not snapshot.blocks[position].text.strip():
            position += step
        if not 0 <= position < len(snapshot.blocks):
            continue
        neighbour = snapshot.blocks[position]
        if neighbour.table is None and (list_item(snapshot.document, neighbour) is not None or typed_bullet(neighbour)):
            return True
    return False


def typed_bullets(snapshot):
    return [
        block for block in snapshot.blocks
        if block.table is None and block.heading_level is None and style_key(block.style) in _BODY_STYLES
        and (typed_bullet(block) or _starred_item(snapshot, block)) and list_item(snapshot.document, block) is None
    ]


def _has_property(run, tag):
    properties = run.find(_RPR)
    found = properties.find(tag) if properties is not None else None
    return found is not None and found.get(_VAL) not in ("0", "false", "off", "none")


def highlighted(snapshot):
    return [
        block for block in snapshot.blocks
        if any(text.strip() and run is not None and _has_property(run, qn("w:highlight"))
               for text, run in text_pieces(block.element))
    ]


# A short line of body text that is all in bold.
def bold_headings(snapshot):
    found = []
    for block in snapshot.blocks:
        text = clean(block.text)
        if (
                block.table is not None or block.heading_level is not None or not text
                or len(text) > _LONGEST_BOLD_HEADING or text.endswith((".", ",", ";"))
                or style_key(block.style) not in _BODY_STYLES
                or is_caption(block, "table") or is_caption(block, "figure")
        ):
            continue
        words = [run for piece, run in text_pieces(block.element) if piece.strip()]
        if all(run is not None and _has_property(run, qn("w:b")) for run in words):
            found.append(block)
    return found


# A caption or a paragraph of body text that is all in italics. A stray
# character or two that isn't doesn't change how it looks.
def italic_paragraphs(snapshot):
    found = []
    for block in snapshot.blocks:
        in_style = style_key(block.style) in _BODY_STYLES or is_caption(block, "table") or is_caption(block, "figure")
        if block.table is not None or block.heading_level is not None or not in_style:
            continue
        counts = {True: 0, False: 0}
        for text, run in text_pieces(block.element):
            italic = run is not None and _has_property(run, qn("w:i"))
            counts[italic] += len(text.strip())
        if counts[True] >= _SHORTEST_ITALIC_TEXT and counts[False] <= counts[True] * 0.05:
            found.append(block)
    return found


def _is_grey(fill):
    channels = [int(fill[start:start + 2], 16) for start in (0, 2, 4)]
    return max(channels) - min(channels) <= 16


# The first paragraph with text of each table that has a coloured cell.
def coloured_cells(snapshot):
    found = {}
    first_text = {}
    for block in snapshot.blocks:
        if block.table is None:
            continue
        if block.text.strip():
            first_text.setdefault(block.table, block)
        cell = next(block.element.iterancestors(qn("w:tc")), None)
        shading = cell.find(f"{qn('w:tcPr')}/{qn('w:shd')}") if cell is not None else None
        fill = (shading.get(qn("w:fill")) or "auto") if shading is not None else "auto"
        if re.fullmatch(r"[0-9A-Fa-f]{6}", fill) and not _is_grey(fill):
            found[block.table] = True
    return [first_text[table] for table in found if table in first_text]


# ---- Correcting ----

# The nodes that make up Block.text, each with where it starts in it.
def _text_nodes(element):
    nodes = []
    position = 0
    runs = {id(run): run for _, run in text_pieces(element) if run is not None}
    for run in runs.values():
        for node in run:
            if node.tag in (_T, _TAB, qn("w:br"), qn("w:cr")) and node.get(qn("w:type")) != "page":
                nodes.append((position, node))
                position += len(node.text or "") if node.tag == _T else 1
    return nodes


def _delete_text(element, spans):
    for position, node in _text_nodes(element):
        if node.tag != _T:
            if node.tag == _TAB and any(start <= position < end for start, end in spans):
                node.getparent().remove(node)
            continue
        text = node.text or ""
        kept = "".join(
            character for offset, character in enumerate(text)
            if not any(start <= position + offset < end for start, end in spans)
        )
        if kept != text:
            node.text = kept
            node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


# Whether the nodes really spell the block's text. A paragraph with an unusual
# structure is left as it is.
def _can_edit(block):
    spelled = "".join(
        (node.text or "") if node.tag == _T else "\t" if node.tag == _TAB else "\n"
        for _, node in _text_nodes(block.element)
    )
    return spelled == block.text


def _save(document):
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


# Two tables with no paragraph between them become one, and a table can't end
# a document or a cell.
def _must_keep_one(group):
    before = next(group[0].element.itersiblings(_P, _TBL, _SECT_PR, preceding=True), None)
    after = next(group[-1].element.itersiblings(_P, _TBL, _SECT_PR), None)
    return any(neighbour is None or neighbour.tag != _P for neighbour in (before, after))


# Takes out headings with no text, and blank paragraphs used as spacing.
def remove_blank_paragraphs_bytes(docx_bytes):
    snapshot = build_snapshot(docx_bytes)
    removed = 0
    headings = empty_headings(snapshot)
    for group in [[heading] for heading in headings] + blank_groups(snapshot):
        kept = 1 if _must_keep_one(group) else 0
        for block in group[kept:]:
            block.element.getparent().remove(block.element)
            removed += 1
    return _save(snapshot.document), removed


# Typed bullets become list items, extra spaces are taken out, and headings
# lose the punctuation at their end.
def tidy_text_bytes(docx_bytes):
    snapshot = build_snapshot(docx_bytes)
    document = snapshot.document
    bullet_style = next((style for style in document.styles if style_key(style.name) == _LIST_BULLET), None)
    bullets = {block.index for block in typed_bullets(snapshot)} if bullet_style is not None else set()
    spaced = {block.index for block in extra_spaces(snapshot)}
    changed = 0
    for block in snapshot.blocks:
        spans = []
        if block.index in bullets:
            spans.append((0, _MARKER.match(block.text).end()))
        if block.index in spaced:
            spans.extend(match.span(match.lastindex) for match in _EXTRA_SPACES.finditer(block.text))
        if block.heading_level is not None and block.table is None and block.text.strip():
            pattern = _AFTER_COLON if _COLON_HEADING.search(block.text) else _HEADING_END
            ending = pattern.search(block.text)
            if ending is not None and ending.group().strip():
                spans.append(ending.span())
        if not spans or not _can_edit(block):
            continue
        _delete_text(block.element, spans)
        if block.index in bullets:
            properties = block.element.get_or_add_pPr()
            properties.get_or_add_pStyle().set(_VAL, bullet_style.style_id)
        changed += 1
    return _save(document), changed
