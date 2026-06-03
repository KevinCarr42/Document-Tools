import base64
import io
import json

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from src.citation_tokens import flatten_citations


def _tag_value(citation_id, citeproc=None, override=None):
    blob = {"citationID": citation_id, "properties": {"noteIndex": 0}}
    if citeproc is not None or override is not None:
        blob["manualOverride"] = {
            "isManuallyOverridden": override is not None,
            "citeprocText": citeproc,
            "manualOverrideText": override,
        }
    # Compact separators match the real Mendeley blob the decoder expects.
    payload = json.dumps(blob, separators=(",", ":"))
    encoded = base64.b64encode(payload.encode("utf-8")).decode("ascii")
    return "MENDELEY_CITATION_v3_" + encoded


def _citation_sdt(citation_text, citation_id, citeproc=None, override=None):
    sdt = OxmlElement("w:sdt")
    sdt_pr = OxmlElement("w:sdtPr")
    tag = OxmlElement("w:tag")
    tag.set(qn("w:val"), _tag_value(citation_id, citeproc, override))
    sdt_pr.append(tag)
    sdt.append(sdt_pr)
    content = OxmlElement("w:sdtContent")
    run = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = citation_text
    run.append(t)
    content.append(run)
    sdt.append(content)
    return sdt


def _inline_doc(pre, citation_text, post, citation_id="C1", citeproc=None, override=None):
    doc = Document()
    paragraph = doc.add_paragraph()
    paragraph.add_run(pre)
    paragraph._p.append(_citation_sdt(citation_text, citation_id, citeproc, override))
    paragraph.add_run(post)
    return doc


def _docx_bytes(doc):
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def _para_text(docx_bytes, index=0):
    doc = Document(io.BytesIO(docx_bytes))
    p = doc.paragraphs[index]._p
    return "".join(t.text or "" for t in p.iter(qn("w:t")))


def _has_sdt(docx_bytes):
    doc = Document(io.BytesIO(docx_bytes))
    return doc.element.body.find(".//" + qn("w:sdt")) is not None


class TestFlattenInline:
    def test_trailing_bracket_moved_and_token_balanced(self):
        # p8 shape: prose carries "(", the SDT carries the matching ")".
        doc = _inline_doc("(Lower Thompson et North Thompson ; ", "DFO 2015a)", ".")
        flattened, backup = flatten_citations(_docx_bytes(doc))
        assert _para_text(flattened) == "(Lower Thompson et North Thompson ; [[1]])."
        assert not _has_sdt(flattened)
    
    def test_leading_and_trailing_brackets_moved(self):
        doc = _inline_doc("Threatened ", "(COSEWIC 2017)", ".")
        flattened, _ = flatten_citations(_docx_bytes(doc))
        assert _para_text(flattened) == "Threatened ([[1]])."
    
    def test_token_numbering_follows_document_order(self):
        doc = Document()
        p = doc.add_paragraph()
        p.add_run("a ")
        p._p.append(_citation_sdt("(X 2020)", "C1"))
        p.add_run(" b ")
        p._p.append(_citation_sdt("(Y 2021)", "C2"))
        p.add_run(" c.")
        flattened, backup = flatten_citations(_docx_bytes(doc))
        assert _para_text(flattened) == "a ([[1]]) b ([[2]]) c."
        assert [r["n"] for r in backup] == [1, 2]
        assert [r["citation_id"] for r in backup] == ["C1", "C2"]


class TestBackup:
    def test_backup_captures_blob_and_sdt_xml(self):
        doc = _inline_doc(
            "x ", "DFO 2015a)", ".",
            citation_id="abc-123",
            citeproc="(DFO 2015a)",
            override="DFO 2015a)",
        )
        _, backup = flatten_citations(_docx_bytes(doc))
        record = backup[0]
        assert record["citation_id"] == "abc-123"
        assert record["rendered_text"] == "DFO 2015a)"
        assert record["citeproc_text"] == "(DFO 2015a)"
        assert record["override_text"] == "DFO 2015a)"
        assert record["is_overridden"] is True
        # The verbatim SDT is what makes the citation reconstructable later.
        assert "MENDELEY_CITATION_v3_" in record["sdt_xml"]
        assert "w:sdt" in record["sdt_xml"]


class TestFlattenCellLevel:
    def test_cell_level_citation_becomes_paragraph_not_bare_run(self):
        # A citation whose parent is a table cell cannot host a sibling run
        # (that produced an unopenable file before); it must become a paragraph.
        doc = Document()
        cell = doc.add_table(rows=1, cols=1).cell(0, 0)
        cell._tc.append(_citation_sdt("Holt (2023a, 2023b); MPO (2024a)", "C9"))
        flattened, backup = flatten_citations(_docx_bytes(doc))
        
        clean = Document(io.BytesIO(flattened))
        tc = clean.tables[0].cell(0, 0)._tc
        assert tc.find(qn("w:r")) is None  # no invalid bare run in the cell
        assert tc.find(".//" + qn("w:sdt")) is None  # the SDT was flattened
        cell_text = "".join(
            t.text or "" for p in clean.tables[0].cell(0, 0).paragraphs for t in p._p.iter(qn("w:t"))
        )
        assert "[[1]]" in cell_text
        assert backup[0]["citation_id"] == "C9"
