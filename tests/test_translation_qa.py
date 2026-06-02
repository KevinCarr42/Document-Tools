import base64
import io
import json

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from src.lexical import Hit
from src.repositories import AcronymRepository
from src.translation_qa import (
    build_acronym_miss_block,
    build_postedit_prompt_block,
    enforce_acronyms,
    format_catch_rate_report,
    format_scan_report,
    load_issues,
    locate_acronym_survivors,
    measure_glossary_catch_rate,
    repair_document_bytes,
    restore_citations_from_source,
    scan_document_bytes,
    unambiguous_acronym_map,
)


def _hit(category, source_term, target_term):
    return Hit(
        category=category, source_term=source_term, target_term=target_term,
        alternate=None, french_to_avoid=None, scientific_name=None,
        detail_en=None, detail_fr=None, guidance_type=None,
    )


NBSP = " "


def _finding(result, issue_id):
    return next(f for f in result["findings"] if f["id"] == issue_id)


def _citation_docx(citation_text, citation_id="MENDELEY_CITATION_abc"):
    # A paragraph holding a single Mendeley citation content control. A None
    # citation_id omits the field, forcing the order-based match fallback.
    payload = {"citationID": citation_id} if citation_id is not None else {}
    tag_val = "MENDELEY_CITATION_v3_" + base64.b64encode(
        json.dumps(payload).encode()
    ).decode()
    doc = Document()
    paragraph = doc.add_paragraph()
    sdt = OxmlElement("w:sdt")
    sdt_pr = OxmlElement("w:sdtPr")
    tag = OxmlElement("w:tag")
    tag.set(qn("w:val"), tag_val)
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
    paragraph._p.append(sdt)
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def _citation_text(docx_bytes):
    doc = Document(io.BytesIO(docx_bytes))
    return "".join(t.text or "" for t in doc.paragraphs[0]._p.iter(qn("w:t")))


class TestCitationRestore:
    def test_restores_name_and_localizes(self):
        source = _citation_docx("(Arbeider et al. 2020)", "ID1")
        target = _citation_docx("(Travailler unal. 2020)", "ID1")
        restored, summary = restore_citations_from_source(target, source)
        assert summary["citations_restored"] == 1
        assert _citation_text(restored) == "(Arbeider et coll. 2020)"
    
    def test_default_acronyms_applied(self):
        source = _citation_docx("(DFO 2015; COSEWIC 2017)", "ID2")
        target = _citation_docx("(DFO 2015; COSEWIC 2017)", "ID2")
        restored, _ = restore_citations_from_source(target, source)
        assert _citation_text(restored) == "(MPO 2015; COSEPAC 2017)"
    
    def test_and_becomes_et(self):
        source = _citation_docx("(Bradford and Irvine 2000)", "ID3")
        target = _citation_docx("(mangled)", "ID3")
        restored, _ = restore_citations_from_source(target, source)
        assert _citation_text(restored) == "(Bradford et Irvine 2000)"
    
    def test_matches_by_order_when_id_missing(self):
        # Tags without a decodable citationID fall back to document order.
        source = _citation_docx("(Holt et al. 2009)", None)
        target = _citation_docx("(garbled)", None)
        restored, summary = restore_citations_from_source(target, source)
        assert summary["citations_restored"] == 1
        assert _citation_text(restored) == "(Holt et coll. 2009)"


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


def _docx_with_deleted_run(text):
    # A run wrapped in <w:del> (tracked deletion); its text must never be
    # rewritten or the deleted content would be resurrected.
    doc = Document()
    paragraph = doc.add_paragraph()
    del_el = OxmlElement("w:del")
    run = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    run.append(t)
    del_el.append(run)
    paragraph._p.append(del_el)
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


class TestEnforceAcronyms:
    def test_single_run_is_replaced(self):
        out, summary = enforce_acronyms(_docx_with_runs(["Le DFO publie."]), {"DFO": "MPO"})
        assert _first_paragraph_text(out) == "Le MPO publie."
        assert summary["replacements"] == 1
    
    def test_split_run_is_left_for_the_llm(self):
        # "DFO" split across two runs: per-node replacement cannot see the whole
        # token, so it is left untouched (and surfaced via locate_acronym_survivors).
        out, summary = enforce_acronyms(_docx_with_runs(["DF", "O publie."]), {"DFO": "MPO"})
        assert _first_paragraph_text(out) == "DFO publie."
        assert summary["replacements"] == 0
    
    def test_word_boundary_protects_longer_tokens(self):
        out, _ = enforce_acronyms(_docx_with_runs(["DFOX et DFO"]), {"DFO": "MPO"})
        assert _first_paragraph_text(out) == "DFOX et MPO"
    
    def test_hyphen_digit_code_is_protected(self):
        out, _ = enforce_acronyms(_docx_with_runs(["Voir XYZ-5 ici."]), {"XYZ": "ZYX"})
        assert _first_paragraph_text(out) == "Voir XYZ-5 ici."
    
    def test_case_sensitive(self):
        out, _ = enforce_acronyms(_docx_with_runs(["le dfo et le DFO"]), {"DFO": "MPO"})
        assert _first_paragraph_text(out) == "le dfo et le MPO"
    
    def test_deleted_text_is_not_rewritten(self):
        out, summary = enforce_acronyms(_docx_with_deleted_run("DFO"), {"DFO": "MPO"})
        assert summary["replacements"] == 0
        # .text omits deleted runs, so read the w:t node directly.
        node_texts = [t.text for t in Document(io.BytesIO(out)).paragraphs[0]._p.iter(qn("w:t"))]
        assert node_texts == ["DFO"]
    
    def test_table_cell_is_reached(self):
        doc = Document()
        doc.add_table(rows=1, cols=1).cell(0, 0).paragraphs[0].add_run("DFO")
        buffer = io.BytesIO()
        doc.save(buffer)
        out, _ = enforce_acronyms(buffer.getvalue(), {"DFO": "MPO"})
        assert Document(io.BytesIO(out)).tables[0].cell(0, 0).text == "MPO"
    
    def test_header_is_reached(self):
        doc = Document()
        doc.sections[0].header.paragraphs[0].add_run("DFO report")
        buffer = io.BytesIO()
        doc.save(buffer)
        out, _ = enforce_acronyms(buffer.getvalue(), {"DFO": "MPO"})
        header = Document(io.BytesIO(out)).sections[0].header
        assert header.paragraphs[0].text == "MPO report"
    
    def test_empty_mapping_is_a_noop(self):
        out, summary = enforce_acronyms(_docx_with_runs(["Le DFO publie."]), {})
        assert _first_paragraph_text(out) == "Le DFO publie."
        assert summary["replacements"] == 0


class TestUnambiguousAcronymMap:
    def _db(self, tmp_path, rows):
        db_path = tmp_path / "acronyms.db"
        repo = AcronymRepository(str(db_path))
        for en_term, fr_term in rows:
            repo.add(en_term, fr_term)
        return str(db_path)
    
    def test_selects_safe_subset_only(self, tmp_path):
        db_path = self._db(tmp_path, [
            ("DFO", "MPO"),  # all-caps, len 3 -> included
            ("COSEWIC", "COSEPAC"),  # included
            ("CO", "OC"),  # len 2 -> excluded (the known-bad entry)
            ("IFC", "IFC"),  # no-op -> excluded
        ])
        mapping = unambiguous_acronym_map(db_path, "en")
        assert mapping == {"DFO": "MPO", "COSEWIC": "COSEPAC"}
    
    def test_direction_inverts_for_french_source(self, tmp_path):
        db_path = self._db(tmp_path, [("DFO", "MPO")])
        assert unambiguous_acronym_map(db_path, "fr") == {"MPO": "DFO"}
    
    def test_missing_language_yields_empty(self, tmp_path):
        db_path = self._db(tmp_path, [("DFO", "MPO")])
        assert unambiguous_acronym_map(db_path, None) == {}


class TestLocateAcronymSurvivors:
    def test_finds_split_run_survivor(self):
        survivors = locate_acronym_survivors(["Le DFO publie."], {"DFO": "MPO"})
        assert len(survivors) == 1
        assert survivors[0]["source_term"] == "DFO"
        assert survivors[0]["target_term"] == "MPO"
        assert "DFO" in survivors[0]["snippet"]
    
    def test_empty_when_nothing_survives(self):
        assert locate_acronym_survivors(["Le MPO publie."], {"DFO": "MPO"}) == []
    
    def test_miss_block_lists_each_survivor(self):
        block = build_acronym_miss_block(
            locate_acronym_survivors(["Le DFO publie."], {"DFO": "MPO"})
        )
        assert block.startswith("ACRONYMS ALREADY ENFORCED")
        assert '"DFO" -> "MPO"' in block
    
    def test_miss_block_empty_without_survivors(self):
        assert build_acronym_miss_block([]) == ""


class TestCatchRate:
    def test_classifies_applied_missed_and_skips_noop(self):
        target = _docx_with_runs(["Le MPO et la WSP. Le reproducteur abonde."])
        hits = [
            _hit("acronym", "DFO", "MPO"),  # MPO present, DFO gone -> confirmed
            _hit("acronym", "WSP", "PSS"),  # WSP still present -> missed
            _hit("technical", "spawner", "reproducteur"),  # reproducteur present -> confirmed
            _hit("acronym", "IFC", "IFC"),  # source == target -> skipped
        ]
        result = measure_glossary_catch_rate(None, target, hits=hits)
        assert result["total_prescribed"] == 3
        assert result["caught"] == 2
        assert result["missed"] == 1
        assert result["catch_rate"] == 2 / 3
        missed = [f for f in result["findings"] if f["status"] == "missed"]
        assert [f["source_term"] for f in missed] == ["WSP"]
    
    def test_rephrased_when_neither_form_present(self):
        target = _docx_with_runs(["Texte sans le terme."])
        result = measure_glossary_catch_rate(None, target, hits=[_hit("technical", "spawner", "reproducteur")])
        assert result["caught"] == 1
        assert result["confirmed"] == 0
        assert result["rephrased"] == 1
    
    def test_none_rate_when_nothing_prescribed(self):
        target = _docx_with_runs(["anything"])
        result = measure_glossary_catch_rate(None, target, hits=[_hit("acronym", "IFC", "IFC")])
        assert result["total_prescribed"] == 0
        assert result["catch_rate"] is None
    
    def test_report_lists_missed_terms(self):
        target = _docx_with_runs(["La WSP demeure."])
        report = format_catch_rate_report(
            measure_glossary_catch_rate(None, target, hits=[_hit("acronym", "WSP", "PSS")])
        )
        assert "Glossary catch-rate" in report
        assert "WSP" in report and "PSS" in report
