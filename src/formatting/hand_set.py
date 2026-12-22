import io

from docx.oxml.ns import qn
from docx.text.run import Run

from src.formatting.document_look import (
    is_symbol_font, run_values, style_formats, style_key, text_set_by_hand, theme_fonts,
)
from src.formatting.snapshot import build_snapshot, text_pieces

_RPR = qn("w:rPr")
_FONTS = qn("w:rFonts")
_SIZES = (qn("w:sz"), qn("w:szCs"))


def _clear(properties, theme, keep_size):
    fonts = properties.find(_FONTS)
    if fonts is not None and not is_symbol_font(run_values(properties, theme).get("font")):
        properties.remove(fonts)
    if keep_size:
        return
    for tag in _SIZES:
        size = properties.find(tag)
        if size is not None:
            properties.remove(size)


# Takes the fonts and sizes set on the text itself off the body of a document,
# so it shows those of its styles. Bold, italics, and symbols stay, and so do
# sizes in tables, where text is often made smaller to fit. Headers, footers,
# and text boxes are left alone. The summary's places are the paragraphs
# (Block.index) that look different afterwards.
def clear_hand_set_bytes(docx_bytes):
    snapshot = build_snapshot(docx_bytes)
    document = snapshot.document
    theme = theme_fonts(document)
    styles = style_formats(document)
    places = []
    for block in snapshot.blocks:
        style = styles.get(style_key(block.style))
        if style is not None:
            by_hand = text_set_by_hand(block, style["values"], theme)
            if any(what in ("font", "size") for what, _, _, _ in by_hand):
                places.append(block.index)
        in_table = block.table is not None
        for run in {id(run): run for _, run in text_pieces(block.element) if run is not None}.values():
            properties = run.find(_RPR)
            if properties is None:
                continue
            # The font "Arial Bold" is what makes its text bold.
            bold_font = run_values(properties, theme).get("bold") and properties.find(qn("w:b")) is None
            _clear(properties, theme, in_table)
            if bold_font:
                Run(run, None).bold = True
        # The paragraph mark sets how a list number looks.
        mark = block.element.find(f"{qn('w:pPr')}/{_RPR}")
        if mark is not None:
            _clear(mark, theme, in_table)
    output = io.BytesIO()
    document.save(output)
    return output.getvalue(), {"places": places}
