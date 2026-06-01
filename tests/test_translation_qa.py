import io

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from src.translation_qa import (
    build_postedit_prompt_block,
    format_scan_report,
    load_issues,
    repair_document_bytes,
    scan_document_bytes,
)

NBSP = " "


def _finding(result, issue_id):
    return next(f for f in result["findings"] if f["id"] == issue_id)


def _docx_with_runs(run_texts):
    # One paragraph, one run per supplied text. The w:t text is set at the XML
    # level (not via run.text, which would turn "\n" into <w:br/>) so a test can
    # reproduce Azure's literal-newline run content verbatim.
    doc = Document()
    paragraph = doc.add_paragraph()
    for text in run_texts:
        run = paragraph.add_run()
        t = OxmlElement("w:t")
        t.set(qn("xml:space"), "preserve")
        t.text = text
        run._r.append(t)
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def _first_paragraph_text(docx_bytes):
    return Document(io.BytesIO(docx_bytes)).paragraphs[0].text


class TestCitationWhitespace:
    def test_injected_fragments_are_trimmed_losslessly(self):
        # The exact run sequence Azure produces for "Holt (2009); Holt et al. (2009)".
        fragments = [
            "\n  Holt \n", "\n  (\n", "\n  2009\n", "\n  )\n",
            "\n  ; Holt et al. \n", "\n  (\n", "\n  2009\n", "\n  )\n",
        ]
        repaired, summary = repair_document_bytes(_docx_with_runs(fragments))
        assert summary["citation_runs_trimmed"] == 8
        assert _first_paragraph_text(repaired) == "Holt (2009); Holt et al. (2009)"
    
    def test_original_leading_space_is_preserved(self):
        # A fragment whose original text had a leading space arrives with a
        # 3-space indent; only the 2-space injector indent must be removed.
        repaired, _ = repair_document_bytes(_docx_with_runs(["\n   et \n"]))
        assert _first_paragraph_text(repaired) == " et "
    
    def test_plain_text_is_untouched(self):
        repaired, summary = repair_document_bytes(_docx_with_runs(["Ordinary text."]))
        assert summary["citation_runs_trimmed"] == 0
        assert _first_paragraph_text(repaired) == "Ordinary text."


class TestDoubleSpaces:
    def test_double_spaces_collapsed(self):
        repaired, summary = repair_document_bytes(_docx_with_runs(["le  seuil  superieur"]))
        assert summary["double_space_nodes_collapsed"] == 1
        assert _first_paragraph_text(repaired) == "le seuil superieur"
    
    def test_nbsp_is_not_collapsed(self):
        repaired, summary = repair_document_bytes(_docx_with_runs(["abondance ; suite"]))
        assert summary["double_space_nodes_collapsed"] == 0
        assert _first_paragraph_text(repaired) == "abondance ; suite"


class TestPromptBlock:
    def test_block_lists_only_llm_issues(self):
        block = build_postedit_prompt_block(load_issues())
        assert block.startswith("POST-EDIT INSTRUCTIONS")
        # An LLM-owned issue is present, a procedural-only one is not.
        assert "DFO->MPO" in block
        assert "Whitespace injected" not in block
    
    def test_empty_when_no_llm_issues(self):
        assert build_postedit_prompt_block([]) == ""
        procedural_only = [{"fix_owner": "procedural_new", "llm_instruction": None}]
        assert build_postedit_prompt_block(procedural_only) == ""


class TestScanner:
    def test_flags_known_issues(self):
        # One run, so the concatenated paragraph text keeps natural spacing:
        # double space (A2), tight semicolon (B1), untranslated acronym (C1).
        result = scan_document_bytes(_docx_with_runs(["le  seuil. DFO publie; suite"]))
        assert _finding(result, "A2_double_spaces")["count"] == 1
        assert _finding(result, "B1_nbsp_before_semicolon")["count"] == 1
        assert _finding(result, "C1_acronym_not_localized")["count"] == 1
        assert result["clean"] is False
    
    def test_correct_nbsp_is_not_flagged(self):
        result = scan_document_bytes(_docx_with_runs([f"voir{NBSP}; suite{NBSP}: fin"]))
        assert _finding(result, "B1_nbsp_before_semicolon")["count"] == 0
        assert _finding(result, "B2_nbsp_before_colon")["count"] == 0
    
    def test_repaired_document_is_clean_of_procedural_issues(self):
        docx = _docx_with_runs(["\n  Holt \n", "\n  (\n", "\n  2009\n", "\n  )\n"])
        assert _finding(scan_document_bytes(docx), "A1_citation_whitespace_injection")["count"] == 4
        repaired, _ = repair_document_bytes(docx)
        result = scan_document_bytes(repaired)
        assert _finding(result, "A1_citation_whitespace_injection")["count"] == 0
    
    def test_year_is_not_flagged_as_bare_thousand(self):
        result = scan_document_bytes(_docx_with_runs(["publié en 2024 ; voir page"]))
        assert _finding(result, "B4_number_grouping_bare_integers")["count"] == 0
    
    def test_manual_review_lists_undetected_issues(self):
        result = scan_document_bytes(_docx_with_runs(["texte"]))
        manual_ids = {issue["id"] for issue in result["manual_review"]}
        # A semantic issue with no deterministic detector must surface here.
        assert "D3_word_order_and_pos_errors" in manual_ids
    
    def test_report_renders(self):
        report = format_scan_report(scan_document_bytes(_docx_with_runs(["DFO"])))
        assert "Translation QA scan" in report
        assert "C1_acronym_not_localized" in report
