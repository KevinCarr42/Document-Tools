import io

from docx import Document
from docx.oxml.ns import qn

from src.ooxml import iter_header_footer_roots, iter_story_roots

_HDR = qn("w:hdr")
_FTR = qn("w:ftr")


def _doc_with_header(text):
    doc = Document()
    doc.sections[0].header.paragraphs[0].add_run(text)
    buffer = io.BytesIO()
    doc.save(buffer)
    return Document(buffer)


class TestIterStoryRoots:
    def test_body_is_yielded_first(self):
        doc = Document()
        assert list(iter_story_roots(doc))[0] is doc.element.body
    
    def test_header_root_is_included(self):
        doc = _doc_with_header("running head")
        tags = {root.tag for root in iter_story_roots(doc)}
        assert _HDR in tags


class TestIterHeaderFooterRoots:
    def test_body_is_excluded(self):
        doc = _doc_with_header("running head")
        roots = list(iter_header_footer_roots(doc))
        assert doc.element.body not in roots
        assert all(root.tag in (_HDR, _FTR) for root in roots)
    
    def test_header_is_found(self):
        doc = _doc_with_header("running head")
        tags = {root.tag for root in iter_header_footer_roots(doc)}
        assert _HDR in tags
