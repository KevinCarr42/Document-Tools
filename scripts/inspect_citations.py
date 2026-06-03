import sys
import io
from pathlib import Path
from docx import Document
from docx.oxml.ns import qn

_T = qn("w:t")
_RUN = qn("w:r")
_SDT = qn("w:sdt")
_SDT_CONTENT = qn("w:sdtContent")
_TAG = qn("w:tag")
_VAL = qn("w:val")
_HYPERLINK = qn("w:hyperlink")

CITATION_TAG_PREFIX = "MENDELEY_CITATION_v3_"


def sdt_is_citation(sdt):
    tag = sdt.find(".//" + _TAG)
    return tag is not None and CITATION_TAG_PREFIX in (tag.get(_VAL) or "")


def render_paragraph(p_elem):
    # Render a paragraph as text, wrapping citation-SDT content in «...» and
    # other SDT content in ⟦...⟧, hyperlinks in ‹...›.
    parts = []
    has_citation = False
    for child in p_elem:
        if child.tag == _RUN:
            parts.append("".join(t.text or "" for t in child.findall(_T)))
        elif child.tag == _SDT:
            content = child.find(_SDT_CONTENT)
            inner = "".join(t.text or "" for t in content.iter(_T)) if content is not None else ""
            if sdt_is_citation(child):
                has_citation = True
                parts.append(f"«{inner}»")
            else:
                parts.append(f"⟦{inner}⟧")
        elif child.tag == _HYPERLINK:
            inner = "".join(t.text or "" for t in child.iter(_T))
            parts.append(f"‹{inner}›")
        else:
            # any other element that may carry text
            inner = "".join(t.text or "" for t in child.iter(_T))
            if inner:
                parts.append(f"⦃{inner}⦄")
    return "".join(parts), has_citation


def main(path, needle=None):
    doc = Document(path)
    print(f"==== {path} ====")
    for i, paragraph in enumerate(doc.paragraphs):
        rendered, has_citation = render_paragraph(paragraph._p)
        if not has_citation:
            continue
        if needle and needle.lower() not in rendered.lower():
            continue
        print(f"[p{i}] {rendered}")


if __name__ == "__main__":
    path = sys.argv[1]
    needle = sys.argv[2] if len(sys.argv) > 2 else None
    main(path, needle)
