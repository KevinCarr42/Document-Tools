from docx.oxml.ns import qn

_HDR = qn("w:hdr")
_FTR = qn("w:ftr")


def iter_story_roots(doc):
    # The body plus every header/footer part — i.e. each section's stories.
    yield doc.element.body
    yield from iter_header_footer_roots(doc)


def iter_header_footer_roots(doc):
    for part in doc.part.package.parts:
        element = getattr(part, "element", None)
        if element is not None and element.tag in (_HDR, _FTR):
            yield element
