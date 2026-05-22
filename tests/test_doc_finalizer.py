import io
from pathlib import Path

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from src.doc_finalizer import (
    detect_language,
    finalize_document,
    finalize_document_bytes,
)

FIXTURE_DIR = Path(__file__).parent / "fixtures"

_ENGLISH = "The assessment of the fish stocks in the region is described in this document."
_FRENCH = "Le présent document décrit les résultats de l'évaluation des stocks dans la région."


def _default_language(docx_bytes):
    rPr = (
        Document(io.BytesIO(docx_bytes)).styles.element
        .find(qn("w:docDefaults"))
        .find(qn("w:rPrDefault"))
        .find(qn("w:rPr"))
    )
    return rPr.find(qn("w:lang")).get(qn("w:val"))


def _update_fields(docx_bytes):
    element = Document(io.BytesIO(docx_bytes)).settings.element.find(qn("w:updateFields"))
    return element is not None and element.get(qn("w:val")) in ("true", "1", "on")


def _docx_with_run_language(text, lang_val):
    doc = Document()
    run = doc.add_paragraph().add_run(text)
    rPr = run._element.get_or_add_rPr()
    lang = OxmlElement("w:lang")
    lang.set(qn("w:val"), lang_val)
    rPr.append(lang)
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


class TestDetectLanguage:
    def test_english_text_is_english(self):
        assert detect_language(_ENGLISH)[0] == "en"
    
    def test_french_text_is_french(self):
        assert detect_language(_FRENCH)[0] == "fr"
    
    def test_empty_text_falls_back_to_english(self):
        assert detect_language("")[0] == "en"
    
    def test_numbers_only_falls_back_to_english(self):
        assert detect_language("2024 12.5 100 -- 3")[0] == "en"
    
    def test_counts_are_reported(self):
        _, counts = detect_language(_FRENCH)
        assert counts["french"] > counts["english"]


class TestProofingLanguage:
    def test_english_document_gets_en_ca(self, make_docx):
        out, summary = finalize_document_bytes(make_docx([_ENGLISH]))
        assert summary["proofing_language"] == "en-CA"
        assert _default_language(out) == "en-CA"
    
    def test_french_document_gets_fr_ca(self, make_docx):
        out, summary = finalize_document_bytes(make_docx([_FRENCH]))
        assert summary["proofing_language"] == "fr-CA"
        assert _default_language(out) == "fr-CA"
    
    def test_stale_run_override_is_rewritten(self):
        out, summary = finalize_document_bytes(_docx_with_run_language(_ENGLISH, "en-US"))
        doc = Document(io.BytesIO(out))
        run_langs = {lang.get(qn("w:val")) for lang in doc.element.body.iter(qn("w:lang"))}
        assert run_langs == {"en-CA"}
        assert summary["languages_set"] >= 1
    
    def test_already_canadian_document_needs_no_change(self, make_docx):
        once, _ = finalize_document_bytes(make_docx([_ENGLISH]))
        _, summary = finalize_document_bytes(once)
        assert summary["languages_set"] == 0


class TestFieldRefresh:
    def test_update_fields_flag_is_set(self, make_docx):
        out, summary = finalize_document_bytes(make_docx([_ENGLISH]))
        assert summary["fields_flagged"] is True
        assert _update_fields(out) is True
    
    def test_output_reopens(self, make_docx):
        out, _ = finalize_document_bytes(make_docx([_ENGLISH]))
        Document(io.BytesIO(out))


class TestFinalizeDocument:
    def test_writes_a_finalized_file_and_report(self, tmp_path, make_docx):
        path = tmp_path / "doc.docx"
        path.write_bytes(make_docx([_FRENCH]))
        output_path = finalize_document(path)
        assert output_path == tmp_path / "doc_finalized.docx"
        assert output_path.exists()
        assert _default_language(output_path.read_bytes()) == "fr-CA"
        report_path = tmp_path / "doc_finalized_report.txt"
        assert report_path.exists()
        assert "fr-CA" in report_path.read_text(encoding="utf-8")


class TestStructureFixtures:
    @pytest.mark.parametrize("lang", ["en", "fr"])
    def test_real_document_language_is_detected(self, lang):
        doc = Document(FIXTURE_DIR / f"test_document_structure_{lang}.docx")
        text = " ".join(node.text or "" for node in doc.element.body.iter(qn("w:t")))
        assert detect_language(text)[0] == lang
