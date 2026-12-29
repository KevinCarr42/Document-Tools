import io

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from scripts.seed_prompts import SYSTEM_PROMPT_TARGET_ONLY, SYSTEM_PROMPT_TRANSLATION
from src.formatting.report import translator
from src import proofreader
from src.translation_qa import normalize_citation_punctuation
from src.proofreader import (
    _batch_checklist_paragraphs,
    _chunk_target_paragraphs,
    _paragraph_is_complex,
    _proofread_chunk,
    _render_changes_text,
    _rewrite_change_lines_global,
    _rewrite_simple_paragraph,
    _slice_source_for_chunk,
    _total_chars,
    apply_corrections,
    build_checklist_message,
    build_user_message,
    apply_table_cell_corrections,
    parse_checklist_response,
    parse_response,
    proofread_bytes,
    read_docx_paragraph_modes,
    read_docx_paragraphs,
    read_docx_table_cell_paragraphs,
)


def _table_docx(cell_texts):
    # A one-row table with one cell per text.
    doc = Document()
    table = doc.add_table(rows=1, cols=len(cell_texts))
    for cell, text in zip(table.rows[0].cells, cell_texts):
        cell.text = text
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def _build_complex_docx():
    # A paragraph carrying a complex (fldChar) field — the kind apply_corrections
    # refuses to rewrite (it cannot be tokenized as an island).
    doc = Document()
    paragraph = doc.add_paragraph("complex paragraph")
    run = paragraph.add_run()
    fld_char = OxmlElement("w:fldChar")
    fld_char.set(qn("w:fldCharType"), "begin")
    run._r.append(fld_char)
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def _sentence_with_hyperlink(pre, link_text, post):
    # A paragraph: manual run + hyperlink island + manual run.
    doc = Document()
    paragraph = doc.add_paragraph()
    paragraph.add_run(pre)
    hyperlink = OxmlElement("w:hyperlink")
    run = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = link_text
    run.append(t)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)
    paragraph.add_run(post)
    return doc, paragraph


def _build_citation_docx():
    # A paragraph whose runs carry Azure's injected-newline citation whitespace,
    # i.e. "Holt (2009)" split into four corrupted runs.
    doc = Document()
    paragraph = doc.add_paragraph()
    for text in ["\n  Holt \n", "\n  (\n", "\n  2009\n", "\n  )\n"]:
        run = paragraph.add_run()
        t = OxmlElement("w:t")
        t.set(qn("xml:space"), "preserve")
        t.text = text
        run._r.append(t)
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def _sentence_with_citation(pre, citation, post):
    # A paragraph: manual run + citation content control + manual run, i.e.
    # "<pre>(citation)<post>" with the citation as a <w:sdt>.
    doc = Document()
    paragraph = doc.add_paragraph()
    paragraph.add_run(pre)
    sdt = OxmlElement("w:sdt")
    sdt_pr = OxmlElement("w:sdtPr")
    tag = OxmlElement("w:tag")
    tag.set(qn("w:val"), "MENDELEY_CITATION_v3_test")
    sdt_pr.append(tag)
    sdt.append(sdt_pr)
    content = OxmlElement("w:sdtContent")
    run = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = citation
    run.append(t)
    content.append(run)
    sdt.append(content)
    paragraph._p.append(sdt)
    paragraph.add_run(post)
    return doc, paragraph


def _docx_bytes(doc):
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def _raw_first_paragraph(docx_bytes):
    from docx.oxml.ns import qn as _qn
    doc = Document(io.BytesIO(docx_bytes))
    p = doc.paragraphs[0]._p
    return "".join(t.text or "" for t in p.iter(_qn("w:t")))


class FakeLLM:
    def __init__(self, response):
        # `response` may be a string (returned every call) or a list of strings
        # (each call yields the next, indexed by call count — useful for testing
        # multi-iteration loops).
        self.response = response
        self.calls = []
    
    def __call__(self, name, msg, system=None, max_output_tokens=None, **kwargs):
        self.calls.append({"name": name, "msg": msg, "system": system})
        if isinstance(self.response, (list, tuple)):
            return self.response[len(self.calls) - 1]
        return self.response


class TestParseChecklistResponse:
    def test_parses_dispositions_and_diff(self):
        response = (
            "CHECKLIST\n"
            "item 5: fixed\n"
            "- item 9: confirmed\n"
            "item 12: keep\n"
            "CHANGED\n"
            "[1] corrected text\n"
            'CHANGES\n1. [1] "x" -> "y" - item 5\n'
        )
        dispositions, changed, changes = parse_checklist_response(response, 1)
        assert dispositions == {5: "fixed", 9: "confirmed", 12: "keep"}
        assert changed == {1: "corrected text"}
        assert len(changes) == 1
    
    def test_missing_checklist_section_yields_no_dispositions(self):
        response = "CHANGED\nNONE\nCHANGES\nNONE\n"
        dispositions, changed, changes = parse_checklist_response(response, 2)
        assert dispositions == {}
        assert changed == {}
        assert changes == []


class TestBuildChecklistMessage:
    def test_aligns_source_target_and_lists_items(self):
        from src.lexical import Hit, LocatedInstance
        
        hit = Hit(
            category="species", source_term="Lobster", target_term="Homard",
            alternate=None, french_to_avoid=None, scientific_name=None,
            detail_en=None, detail_fr=None, guidance_type=None,
        )
        instance = LocatedInstance(7, 2, hit, "…Lobster…")
        message = build_checklist_message(
            [2], {2: [instance]},
            source_paragraphs=["s0", "s1", "The Lobster swims."],
            target_paragraphs=["t0", "t1", "Le lobster nage."],
            source_lang="en",
        )
        assert "[s1] The Lobster swims." in message
        assert "[1] Le lobster nage." in message
        assert "- item 7 [1]:" in message
        assert '"Lobster" -> "Homard"' in message


class TestBatchChecklistParagraphs:
    def test_groups_under_budget_and_splits_over(self, monkeypatch):
        monkeypatch.setattr(proofreader, "CHUNK_CHAR_BUDGET", 10)
        paragraphs = {0: "12345", 3: "12345", 7: "1234567890123"}
        # 0 and 3 fit together (10); 7 alone exceeds the budget -> its own batch.
        batches = _batch_checklist_paragraphs([0, 3, 7], paragraphs)
        assert batches == [[0, 3], [7]]


class TestReadDocxParagraphModes:
    def test_classifies_simple_and_complex(self):
        complex_bytes = _build_complex_docx()
        modes = read_docx_paragraph_modes(complex_bytes)
        assert "complex" in modes


class TestReadDocxParagraphs:
    def test_reads_paragraphs_from_bytes(self, make_docx):
        data = make_docx(["first", "second"])
        assert read_docx_paragraphs(data) == ["first", "second"]
    
    def test_reads_paragraphs_from_file_like(self, make_docx):
        data = make_docx(["first", "second"])
        assert read_docx_paragraphs(io.BytesIO(data)) == ["first", "second"]
    
    def test_reads_paragraphs_from_path(self, make_docx, tmp_path):
        path = tmp_path / "doc.docx"
        path.write_bytes(make_docx(["alpha", "beta"]))
        assert read_docx_paragraphs(path) == ["alpha", "beta"]
    
    def test_preserves_empty_paragraphs(self, make_docx):
        data = make_docx(["a", "", "b"])
        assert read_docx_paragraphs(data) == ["a", "", "b"]


class TestBuildUserMessage:
    def test_target_only(self):
        message = build_user_message(["one", "two"])
        assert message == "TARGET\n[1] one\n[2] two"
    
    def test_with_source(self):
        message = build_user_message(["one"], ["src one", "src two"])
        assert message == "SOURCE\n[s1] src one\n[s2] src two\n\nTARGET\n[1] one"
    
    def test_newlines_collapsed_to_spaces(self):
        message = build_user_message(["line one\nline two"])
        assert message == "TARGET\n[1] line one line two"


class TestParseResponse:
    def test_parses_changed_and_changes(self):
        response = (
            "CHANGED\n"
            "[1] First corrected.\n"
            "[3] Third corrected.\n"
            "CHANGES\n"
            '1. [1] "first" -> "First corrected" - capitalisation\n'
            '2. [3] "third" -> "Third corrected" - capitalisation\n'
        )
        changed, changes = parse_response(response, expected_paragraph_count=3)
        assert changed == {1: "First corrected.", 3: "Third corrected."}
        assert len(changes) == 2
    
    def test_none_response_yields_empty_results(self):
        response = "CHANGED\nNONE\nCHANGES\nNONE\n"
        assert parse_response(response, expected_paragraph_count=3) == ({}, [])
    
    def test_missing_changes_section_raises(self):
        with pytest.raises(ValueError):
            parse_response("CHANGED\n[1] x", expected_paragraph_count=1)
    
    def test_missing_changed_section_raises(self):
        with pytest.raises(ValueError):
            parse_response("CHANGES\nNONE", expected_paragraph_count=1)
    
    def test_out_of_range_index_raises(self):
        response = "CHANGED\n[5] out of range\nCHANGES\nNONE\n"
        with pytest.raises(ValueError):
            parse_response(response, expected_paragraph_count=3)
    
    def test_unparseable_lines_are_skipped(self):
        response = (
            "CHANGED\n"
            "[1] kept\n"
            "stray line with no index\n"
            "[2] also kept\n"
            "CHANGES\nNONE\n"
        )
        changed, _ = parse_response(response, expected_paragraph_count=2)
        assert changed == {1: "kept", 2: "also kept"}


class TestParagraphIsComplex:
    def test_plain_paragraph_is_simple(self):
        doc = Document()
        paragraph = doc.add_paragraph("just text")
        assert _paragraph_is_complex(paragraph) is False
    
    def test_paragraph_with_hyperlink_is_not_complex(self):
        # A hyperlink is now a tokenizable island, not complex.
        doc, paragraph = _sentence_with_hyperlink("see ", "the Act", " here.")
        assert _paragraph_is_complex(paragraph) is False
        assert proofreader._paragraph_mode(paragraph) == "sdt"
    
    def test_paragraph_with_complex_field_is_complex(self):
        doc = Document()
        paragraph = doc.add_paragraph("ref ")
        run = paragraph.add_run()
        fld_char = OxmlElement("w:fldChar")
        fld_char.set(qn("w:fldCharType"), "begin")
        run._r.append(fld_char)
        assert _paragraph_is_complex(paragraph) is True


class TestRewriteSimpleParagraph:
    def test_rewrites_first_run_and_clears_the_rest(self):
        doc = Document()
        paragraph = doc.add_paragraph()
        paragraph.add_run("foo")
        paragraph.add_run("bar")
        _rewrite_simple_paragraph(paragraph, "replacement")
        assert paragraph.runs[0].text == "replacement"
        assert paragraph.runs[1].text == ""
        assert paragraph.text == "replacement"
    
    def test_adds_a_run_when_paragraph_has_none(self):
        doc = Document()
        paragraph = doc.add_paragraph()
        _rewrite_simple_paragraph(paragraph, "added text")
        assert paragraph.text == "added text"

    def test_unchanged_subscript_keeps_its_run(self):
        doc = Document()
        paragraph = doc.add_paragraph()
        paragraph.add_run("Catch at 85% S")
        paragraph.add_run("MSY").font.subscript = True
        paragraph.add_run(" was low.")
        crossed = _rewrite_simple_paragraph(paragraph, "Prises à 85 % SMSY était faible.")
        assert paragraph.text == "Prises à 85 % SMSY était faible."
        assert [(run.text, bool(run.font.subscript)) for run in paragraph.runs] == [
            ("Prises à 85 % S", False), ("MSY", True), (" était faible.", False),
        ]
        assert crossed == []

    def test_italic_species_name_survives_an_edit_elsewhere(self):
        doc = Document()
        paragraph = doc.add_paragraph()
        paragraph.add_run("La ")
        paragraph.add_run("Gadus morhua").font.italic = True
        paragraph.add_run(" est abondante.")
        _rewrite_simple_paragraph(paragraph, "La Gadus morhua est très abondante.")
        assert [(run.text, bool(run.font.italic)) for run in paragraph.runs] == [
            ("La ", False), ("Gadus morhua", True), (" est très abondante.", False),
        ]

    def test_edit_across_formatting_is_reported(self):
        doc = Document()
        paragraph = doc.add_paragraph()
        paragraph.add_run("85 % S")
        paragraph.add_run("MSY").font.subscript = True
        crossed = _rewrite_simple_paragraph(paragraph, "85 % GRMD")
        assert paragraph.text == "85 % GRMD"
        assert crossed == [("SMSY", "GRMD")]

    def test_edit_across_identically_formatted_runs_is_not_reported(self):
        doc = Document()
        paragraph = doc.add_paragraph()
        paragraph.add_run("foo")
        paragraph.add_run("bar")
        assert _rewrite_simple_paragraph(paragraph, "replacement") == []


class TestApplyCorrections:
    def test_applies_changed_paragraphs(self, make_docx):
        data = make_docx(["one", "two"])
        output = io.BytesIO()
        warnings = apply_corrections(data, ["one", "two corrected"], output)
        assert warnings == []
        output.seek(0)
        assert read_docx_paragraphs(output) == ["one", "two corrected"]
    
    def test_paragraph_count_mismatch_raises(self, make_docx):
        data = make_docx(["one", "two"])
        with pytest.raises(ValueError):
            apply_corrections(data, ["only one"], io.BytesIO())
    
    def test_complex_paragraph_is_skipped_with_a_warning(self):
        data = _build_complex_docx()
        output = io.BytesIO()
        warnings = apply_corrections(data, ["a different value"], output)
        assert len(warnings) == 1
        assert "skipped" in warnings[0]
        output.seek(0)
        assert read_docx_paragraphs(output) != ["a different value"]

    def test_edit_across_formatting_adds_a_warning(self):
        doc = Document()
        paragraph = doc.add_paragraph()
        paragraph.add_run("85 % S")
        paragraph.add_run("MSY").font.subscript = True
        output = io.BytesIO()
        warnings = apply_corrections(_docx_bytes(doc), ["85 % GRMD"], output)
        assert len(warnings) == 1
        assert '"SMSY" was rewritten as "GRMD"' in warnings[0]


class TestHyperlinkIsland:
    def test_hyperlink_renders_as_placeholder(self):
        doc, _ = _sentence_with_hyperlink("see ", "the Act", " for details.")
        assert read_docx_paragraphs(_docx_bytes(doc)) == ["see [[C1]] for details."]
    
    def test_rewrite_keeps_hyperlink_verbatim(self):
        # The prose around the link is rewritten; the link text/target is untouched.
        doc, _ = _sentence_with_hyperlink("see ", "the Act", " for details.")
        output = io.BytesIO()
        warnings = apply_corrections(
            _docx_bytes(doc), ["consultez [[C1]] pour plus de détails."], output,
        )
        assert warnings == []
        output.seek(0)
        result = output.getvalue()
        assert _raw_first_paragraph(result) == "consultez the Act pour plus de détails."
        assert Document(io.BytesIO(result)).paragraphs[0]._p.find(qn("w:hyperlink")) is not None
    
    def test_dropped_placeholder_keeps_original(self):
        doc, _ = _sentence_with_hyperlink("see ", "the Act", " for details.")
        output = io.BytesIO()
        warnings = apply_corrections(
            _docx_bytes(doc), ["consultez pour plus de détails."], output,
        )
        assert len(warnings) == 1
        assert "placeholders" in warnings[0]
        output.seek(0)
        assert _raw_first_paragraph(output.getvalue()) == "see the Act for details."

    def test_rewrite_keeps_italic_run_beside_hyperlink(self):
        doc, paragraph = _sentence_with_hyperlink("see ", "the Act", " for ")
        paragraph.add_run("Salmo salar").font.italic = True
        paragraph.add_run(".")
        output = io.BytesIO()
        warnings = apply_corrections(
            _docx_bytes(doc), ["consultez [[C1]] pour Salmo salar."], output,
        )
        assert warnings == []
        runs = Document(io.BytesIO(output.getvalue())).paragraphs[0].runs
        assert [(run.text, bool(run.font.italic)) for run in runs if run.text] == [
            ("consultez ", False), (" pour ", False), ("Salmo salar", True), (".", False),
        ]


class TestSdtAwareRewrite:
    def test_citation_paragraph_reads_with_placeholder(self):
        doc, _ = _sentence_with_citation("Threatened ", "(COSEWIC 2017)", ".")
        assert read_docx_paragraphs(_docx_bytes(doc)) == ["Threatened [[C1]]."]
    
    def test_rewrite_keeps_citation_before_the_period(self):
        # The bug: the citation used to be shoved after the sentence period. The
        # model edits the prose and keeps the placeholder in place.
        doc, _ = _sentence_with_citation("menacee ", "(COSEPAC, 2017)", ".")
        output = io.BytesIO()
        warnings = apply_corrections(_docx_bytes(doc), ["menacee [[C1]] de plus."], output)
        assert warnings == []
        output.seek(0)
        assert _raw_first_paragraph(output.getvalue()) == "menacee (COSEPAC, 2017) de plus."
    
    def test_unchanged_citation_paragraph_is_left_alone(self):
        doc, _ = _sentence_with_citation("texte ", "(Cite 2020)", ".")
        data = _docx_bytes(doc)
        output = io.BytesIO()
        warnings = apply_corrections(data, ["texte [[C1]]."], output)
        assert warnings == []
        output.seek(0)
        assert _raw_first_paragraph(output.getvalue()) == "texte (Cite 2020)."
    
    def test_dropped_placeholder_skips_paragraph_with_warning(self):
        doc, _ = _sentence_with_citation("texte ", "(Cite 2020)", ".")
        output = io.BytesIO()
        warnings = apply_corrections(_docx_bytes(doc), ["texte sans citation."], output)
        assert len(warnings) == 1
        assert "placeholders" in warnings[0]
        output.seek(0)
        # Untouched: the citation survives in its original position.
        assert _raw_first_paragraph(output.getvalue()) == "texte (Cite 2020)."


def _parens_balanced(text):
    depth = 0
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _citation_core(docx_bytes):
    # The rendered text held inside the first paragraph's citation SDT.
    doc = Document(io.BytesIO(docx_bytes))
    sdt = doc.paragraphs[0]._p.find(qn("w:sdt"))
    content = sdt.find(qn("w:sdtContent"))
    return "".join(t.text or "" for t in content.iter(qn("w:t")))


class TestCitationPunctuationNormalization:
    # A Mendeley citation SDT often carries one half of a bracket pair: the
    # opening "(" sits in the manual run before it and the matching ")" lives
    # *inside* the citation (e.g. "(Lower Thompson and North Thompson; DFO
    # 2015a)" = run "(...; " + citation "DFO 2015a)"). The model only sees the
    # citation as an opaque [[C#]] placeholder, so the hidden bracket reads as
    # unbalanced and it adds a duplicate. Normalization moves edge punctuation
    # out of the SDT and into the prose so the visible text is balanced.
    
    def test_trailing_bracket_moved_out(self):
        # p8 of 1301_en: the ")" lived inside "DFO 2015a)".
        doc, _ = _sentence_with_citation(
            "(Lower Thompson et North Thompson ; ", "MPO 2015a)", "."
        )
        cleaned, summary = normalize_citation_punctuation(_docx_bytes(doc))
        assert summary["citations_normalized"] == 1
        assert _citation_core(cleaned) == "MPO 2015a"
        assert read_docx_paragraphs(cleaned) == [
            "(Lower Thompson et North Thompson ; [[C1]])."
        ]
    
    def test_leading_and_trailing_brackets_moved_out(self):
        doc, _ = _sentence_with_citation("Threatened ", "(COSEWIC 2017)", ".")
        cleaned, _ = normalize_citation_punctuation(_docx_bytes(doc))
        assert _citation_core(cleaned) == "COSEWIC 2017"
        assert read_docx_paragraphs(cleaned) == ["Threatened ([[C1]])."]
    
    def test_inner_punctuation_preserved(self):
        # A grouped citation keeps its internal ";" and "," separators.
        doc, _ = _sentence_with_citation("texte ", "(Holt 2009 ; MPO 2013, 2024a)", ".")
        cleaned, _ = normalize_citation_punctuation(_docx_bytes(doc))
        assert _citation_core(cleaned) == "Holt 2009 ; MPO 2013, 2024a"
        assert read_docx_paragraphs(cleaned) == ["texte ([[C1]])."]
    
    def test_trailing_period_and_bracket_moved_out(self):
        doc, _ = _sentence_with_citation("Information : ", "(Arbeider 2020).", "")
        cleaned, _ = normalize_citation_punctuation(_docx_bytes(doc))
        assert _citation_core(cleaned) == "Arbeider 2020"
        assert read_docx_paragraphs(cleaned) == ["Information : ([[C1]])."]
    
    def test_core_without_edge_punctuation_is_untouched(self):
        doc, _ = _sentence_with_citation("voir ", "Holt et coll. 2023b", " plus loin.")
        cleaned, summary = normalize_citation_punctuation(_docx_bytes(doc))
        assert summary["citations_normalized"] == 0
        assert _citation_core(cleaned) == "Holt et coll. 2023b"
    
    def test_cell_level_citation_is_skipped(self):
        # A citation control whose parent is a table cell (not a paragraph)
        # cannot host a sibling run; relocating its trailing ")" there would
        # produce OOXML Word refuses to open. Such SDTs must be left untouched.
        doc = Document()
        cell = doc.add_table(rows=1, cols=1).cell(0, 0)
        sdt = OxmlElement("w:sdt")
        sdt_pr = OxmlElement("w:sdtPr")
        tag = OxmlElement("w:tag")
        tag.set(qn("w:val"), "MENDELEY_CITATION_v3_test")
        sdt_pr.append(tag)
        sdt.append(sdt_pr)
        content = OxmlElement("w:sdtContent")
        run = OxmlElement("w:r")
        t = OxmlElement("w:t")
        t.text = "Holt (2023a, 2023b); MPO (2024a)"
        run.append(t)
        content.append(run)
        sdt.append(content)
        cell._tc.append(sdt)
        
        cleaned, summary = normalize_citation_punctuation(_docx_bytes(doc))
        assert summary["citations_normalized"] == 0
        # No run was inserted directly inside the cell.
        clean_doc = Document(io.BytesIO(cleaned))
        tc = clean_doc.tables[0].cell(0, 0)._tc
        assert tc.find(qn("w:r")) is None
    
    def test_normalized_placeholder_round_trips_with_single_bracket(self):
        # End-to-end: after normalization the model sees balanced parens, echoes
        # the placeholder unchanged, and apply_corrections yields a single ")".
        doc, _ = _sentence_with_citation(
            "(Lower Thompson et North Thompson ; ", "MPO 2015a)", "."
        )
        cleaned, _ = normalize_citation_punctuation(_docx_bytes(doc))
        placeholder = read_docx_paragraphs(cleaned)[0]
        assert _parens_balanced(placeholder)
        output = io.BytesIO()
        warnings = apply_corrections(cleaned, [placeholder], output)
        assert warnings == []
        output.seek(0)
        result = _raw_first_paragraph(output.getvalue())
        assert _parens_balanced(result)
        assert result == "(Lower Thompson et North Thompson ; MPO 2015a)."


class TestRenderChangesText:
    def test_no_blocks_and_no_warnings(self):
        assert _render_changes_text([], []) == "No changes.\n"
    
    def test_renders_iteration_changes(self):
        rendered = _render_changes_text([("Iteration 1", ["a change"])], [])
        assert "=== Iteration 1 ===" in rendered
        assert "1. a change" in rendered
    
    def test_renders_warnings_section(self):
        rendered = _render_changes_text([], ["something was skipped"])
        assert "=== Warnings ===" in rendered
        assert "- something was skipped" in rendered
    
    def test_iteration_with_no_changes_reports_no_changes(self):
        assert _render_changes_text([("Iteration 1", [])], []) == "No changes.\n"


class TestTotalChars:
    def test_target_only(self):
        assert _total_chars(["ab", "cde"], None) == 5
    
    def test_target_and_source(self):
        assert _total_chars(["ab"], ["xyz"]) == 5


class TestChunkTargetParagraphs:
    def test_small_input_is_a_single_chunk(self):
        chunks = _chunk_target_paragraphs(["a", "b"])
        assert chunks == [(0, ["a", "b"])]
    
    def test_empty_input_yields_one_empty_chunk(self):
        assert _chunk_target_paragraphs([]) == [(0, [])]
    
    def test_large_input_splits_into_multiple_chunks(self):
        # Each paragraph is ~40% of the budget, so two fit per chunk and the
        # third forces a new chunk — budget-relative so it survives retuning.
        from src.proofreader import CHUNK_CHAR_BUDGET
        paragraphs = ["x" * int(CHUNK_CHAR_BUDGET * 0.4)] * 4
        chunks = _chunk_target_paragraphs(paragraphs)
        assert len(chunks) == 2
        assert chunks[0][0] == 0
        assert chunks[1][0] == 2


class TestSliceSourceForChunk:
    def test_none_source_returns_none(self):
        assert _slice_source_for_chunk(None, 0, 5, 10) is None
    
    def test_zero_target_total_returns_full_source(self):
        source = ["a", "b"]
        assert _slice_source_for_chunk(source, 0, 1, 0) == source
    
    def test_slices_around_the_chunk_anchor(self):
        source = [f"p{i}" for i in range(30)]
        assert _slice_source_for_chunk(source, 10, 20, 30) == source[5:25]


class TestRewriteChangeLinesGlobal:
    def test_zero_offset_leaves_lines_unchanged(self):
        lines = ['1. [2] "a" -> "b" - reason']
        assert _rewrite_change_lines_global(lines, 0) == lines
    
    def test_offset_shifts_the_paragraph_index(self):
        lines = ['1. [2] "a" -> "b" - reason']
        assert _rewrite_change_lines_global(lines, 5) == ['1. [7] "a" -> "b" - reason']
    
    def test_lines_without_an_index_are_left_alone(self):
        lines = ["no index in this line"]
        assert _rewrite_change_lines_global(lines, 5) == lines


class TestProofreadBytes:
    def test_no_changes_returns_original_document(self, make_docx, monkeypatch, seeded_db):
        fake = FakeLLM("CHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        
        data = make_docx(["Hello world.", "Second."])
        out_bytes, changes_text = proofread_bytes(
            data, workflow_slug="target_only", max_iterations=1, db_path=seeded_db,
        )
        
        assert read_docx_paragraphs(out_bytes) == ["Hello world.", "Second."]
        assert changes_text == "No changes.\n"
    
    def test_manual_review_section_appended_when_source_given(self, make_docx, monkeypatch, seeded_db):
        monkeypatch.setattr(proofreader, "chat_with", FakeLLM("CHANGED\nNONE\nCHANGES\nNONE\n"))
        monkeypatch.setattr(proofreader, "measure_glossary_catch_rate", lambda *a, **k: {
            "catch_rate": 0.5, "caught": 1, "total_prescribed": 2,
            "confirmed": 1, "rephrased": 0, "missed": 1,
            "findings": [{"category": "acronym", "source_term": "WSP", "target_term": "PSS",
                          "source_in_target": 3, "target_in_target": 0, "status": "missed"}],
        })
        out_bytes, changes_text = proofread_bytes(
            make_docx(["Bonjour."]), workflow_slug="target_only",
            source_bytes=make_docx(["Hello."]), max_iterations=1, db_path=seeded_db,
        )
        assert "=== Manual review ===" in changes_text
        assert "Glossary catch-rate" in changes_text
        assert "WSP" in changes_text
    
    def test_manual_review_failure_does_not_abort(self, make_docx, monkeypatch, seeded_db):
        monkeypatch.setattr(proofreader, "chat_with", FakeLLM("CHANGED\nNONE\nCHANGES\nNONE\n"))
        
        def boom(*args, **kwargs):
            raise RuntimeError("nope")
        
        monkeypatch.setattr(proofreader, "measure_glossary_catch_rate", boom)
        out_bytes, changes_text = proofread_bytes(
            make_docx(["Bonjour."]), workflow_slug="target_only",
            source_bytes=make_docx(["Hello."]), max_iterations=1, db_path=seeded_db,
        )
        assert read_docx_paragraphs(out_bytes) == ["Bonjour."]
        assert "Manual review" in changes_text and "unavailable" in changes_text
    
    def test_content_filter_does_not_abort_the_whole_run(self, make_docx, monkeypatch, seeded_db):
        from src.helpers import LLMTruncatedError
        
        def blocked(*args, **kwargs):
            raise LLMTruncatedError("blocked", reason="content_filter")
        
        monkeypatch.setattr(proofreader, "chat_with", blocked)
        data = make_docx(["Hello world.", "Second."])
        out_bytes, changes_text = proofread_bytes(
            data, workflow_slug="target_only", max_iterations=1, db_path=seeded_db,
        )
        # The document is returned (not aborted) and the skipped span is reported.
        assert read_docx_paragraphs(out_bytes) == ["Hello world.", "Second."]
        assert "content filter" in changes_text.lower()

    def test_model_name_reaches_every_call(self, make_docx, monkeypatch, seeded_db):
        fake = FakeLLM("CHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        proofread_bytes(
            make_docx(["Hello world."]), workflow_slug="target_only", max_iterations=1,
            db_path=seeded_db, model_name="gpt-6.1-sol-medium",
        )
        assert fake.calls
        assert {call["name"] for call in fake.calls} == {"gpt-6.1-sol-medium"}

    def test_without_model_name_uses_the_task_assignment(self, make_docx, monkeypatch, seeded_db):
        from src.repositories import ModelAssignmentRepository
        
        ModelAssignmentRepository(seeded_db).set("proofread_target_only", "gpt-6.1-terra-low", "gpt-6.1-sol-low")
        fake = FakeLLM("CHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        proofread_bytes(
            make_docx(["Hello world."]), workflow_slug="target_only", max_iterations=1,
            db_path=seeded_db,
        )
        assert {call["name"] for call in fake.calls} == {"gpt-6.1-terra-low"}
    
    def test_model_mode_picks_each_task_model(self, seeded_db):
        from src.repositories import ModelAssignmentRepository, WorkflowRepository
        
        assignments = ModelAssignmentRepository(seeded_db)
        assignments.set("proofread_translation", "gpt-6.1-terra-low", "gpt-6.1-sol-medium")
        assignments.set("lexical_checklist", "gpt-6-luna-low", "gpt-6.1-sol-low")
        workflow = WorkflowRepository(seeded_db).get("translation")
        assert proofreader._step_models(None, workflow, seeded_db) == {
            "prompt": "gpt-6.1-terra-low", "lexical": "gpt-6-luna-low",
        }
        assert proofreader._step_models(None, workflow, seeded_db, "high") == {
            "prompt": "gpt-6.1-sol-medium", "lexical": "gpt-6.1-sol-low",
        }
    
    def test_step_models_split_prompt_task_by_source_requirement(self, seeded_db):
        from src.repositories import ModelAssignmentRepository, WorkflowRepository
        
        assignments = ModelAssignmentRepository(seeded_db)
        assignments.set("proofread_translation", "gpt-6.1-terra-low", "gpt-6.1-sol-medium", "high")
        assignments.set("lexical_checklist", "gpt-6-astra-medium", "gpt-6.1-sol-low")
        workflows = WorkflowRepository(seeded_db)
        assert proofreader._step_models(None, workflows.get("translation"), seeded_db) == {
            "prompt": "gpt-6.1-sol-medium", "lexical": "gpt-6-astra-medium",
        }
        assert proofreader._step_models(None, workflows.get("target_only"), seeded_db) == {
            "prompt": "gpt-6.1-terra-low", "lexical": "gpt-6-astra-medium",
        }
        assert proofreader._step_models("gpt-6.1-sol-low", workflows.get("translation"), seeded_db) == {
            "prompt": "gpt-6.1-sol-low", "lexical": "gpt-6.1-sol-low",
        }
    
    def test_no_llm_baseline_makes_no_calls_but_runs_deterministic_passes(self, make_docx, monkeypatch, seeded_db):
        fake = FakeLLM("CHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        out_bytes, _ = proofread_bytes(
            make_docx(["Les pêches et les océans du Canada sont importants. Le taux de mortalité "
                       "est de 5 % : voir le tableau ci-dessous pour les détails."]),
            workflow_slug="translation",
            source_bytes=make_docx(["Canada's fisheries and oceans are important. The mortality "
                                    "rate is 5%: see the table below for details."]),
            max_iterations=1, db_path=seeded_db, model_name="none",
        )
        assert fake.calls == []
        # French localization still ran: the space before ":" became non-breaking.
        assert " :" in read_docx_paragraphs(out_bytes)[0]

    def test_unknown_model_raises_before_any_call(self, make_docx, monkeypatch, seeded_db):
        fake = FakeLLM("CHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        with pytest.raises(ValueError, match="unknown model"):
            proofread_bytes(
                make_docx(["Hello."]), workflow_slug="target_only",
                db_path=seeded_db, model_name="gpt-99",
            )
        assert fake.calls == []
    
    def test_repairs_citation_whitespace(self, monkeypatch, seeded_db):
        # Even when the LLM changes nothing, the procedural pre-pass must strip
        # Azure's injected citation whitespace from the final document.
        fake = FakeLLM("CHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        
        data = _build_citation_docx()
        assert "\n" in read_docx_paragraphs(data)[0]
        out_bytes, _ = proofread_bytes(
            data, workflow_slug="target_only", max_iterations=1, db_path=seeded_db,
        )
        
        assert read_docx_paragraphs(out_bytes)[0] == "Holt (2009)"
    
    def test_applies_a_suggested_change(self, make_docx, monkeypatch, seeded_db):
        response = (
            "CHANGED\n"
            "[1] Hello, world!\n"
            "CHANGES\n"
            '1. [1] "Hello world." -> "Hello, world!" - added comma\n'
        )
        fake = FakeLLM(response)
        monkeypatch.setattr(proofreader, "chat_with", fake)
        
        data = make_docx(["Hello world.", "Second."])
        out_bytes, changes_text = proofread_bytes(
            data, workflow_slug="target_only", max_iterations=1, db_path=seeded_db,
        )
        
        assert read_docx_paragraphs(out_bytes) == ["Hello, world!", "Second."]
        assert "Hello, world!" in changes_text
    
    def test_target_only_uses_the_target_only_prompt(self, make_docx, monkeypatch, seeded_db):
        fake = FakeLLM("CHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        
        proofread_bytes(
            make_docx(["text"]), workflow_slug="target_only",
            max_iterations=1, db_path=seeded_db,
        )
        assert fake.calls[0]["system"] == SYSTEM_PROMPT_TARGET_ONLY
    
    def test_with_source_uses_the_translation_prompt(self, make_docx, monkeypatch, seeded_db):
        fake = FakeLLM("CHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        
        proofread_bytes(
            make_docx(["text"]),
            workflow_slug="translation",
            source_bytes=make_docx(["texte"]),
            max_iterations=1,
            db_path=seeded_db,
        )
        assert fake.calls[0]["system"] == SYSTEM_PROMPT_TRANSLATION
    
    def test_progress_callback_is_invoked(self, make_docx, monkeypatch, seeded_db):
        fake = FakeLLM("CHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        
        progress = []
        proofread_bytes(
            make_docx(["text"]),
            workflow_slug="target_only",
            max_iterations=1,
            progress_callback=lambda done, total: progress.append((done, total)),
            db_path=seeded_db,
        )
        assert progress == [(0, 1), (1, 1)]
    
    def test_progress_moves_with_each_pass_of_a_short_document(self, make_docx, monkeypatch, seeded_db):
        replies = iter(["CHANGED\n[1] one\nCHANGES\n- [1] a\n", "CHANGED\n[1] two\nCHANGES\n- [1] b\n", "CHANGED\nNONE\nCHANGES\nNONE\n"])
        monkeypatch.setattr(proofreader, "chat_with", lambda *args, **kwargs: next(replies))
        
        progress = []
        proofread_bytes(
            make_docx(["text"]),
            workflow_slug="target_only",
            max_iterations=3,
            progress_callback=lambda done, total: progress.append((done, total)),
            db_path=seeded_db,
        )
        assert progress == [(0, 3), (1, 3), (2, 3), (3, 3)]
    
    def test_progress_does_not_start_over_at_the_next_step(self):
        progress = []
        for step_index in range(2):
            step_progress = proofreader._step_progress(lambda done, total: progress.append(done / total), step_index, 2)
            step_progress(0, 4)
            step_progress(4, 4)
        assert progress == [0, 0.5, 0.5, 1]
        assert proofreader._step_progress(None, 0, 2) is None
    
    def test_oversized_document_is_rejected(self, make_docx, monkeypatch, seeded_db):
        fake = FakeLLM("CHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        monkeypatch.setattr(proofreader, "MAX_ABSOLUTE_CHARS", 5)
        
        with pytest.raises(ValueError):
            proofread_bytes(
                make_docx(["this is well over five chars"]),
                workflow_slug="target_only", max_iterations=1, db_path=seeded_db,
            )
    
    def test_rejects_prompt_step_after_lexical(self, make_docx, monkeypatch, tmp_path):
        from scripts.seed_prompts import SYSTEM_PROMPT_TARGET_ONLY
        from src.repositories import PromptRepository, WorkflowRepository
        
        db = str(tmp_path / "bad.db")
        PromptRepository(db).save_version("p", SYSTEM_PROMPT_TARGET_ONLY, author="t")
        wf_repo = WorkflowRepository(db)
        wf = wf_repo.create("bad", "Bad", requires_source=False, locked=False)
        wf_repo.add_step(wf.id, 100, "prompt", prompt_name="p")
        wf_repo.add_step(wf.id, 200, "lexical", prompt_name="p")
        wf_repo.add_step(wf.id, 300, "prompt", prompt_name="p")
        
        fake = FakeLLM("CHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        with pytest.raises(ValueError, match="lexical must be last"):
            proofread_bytes(
                make_docx(["text"]), workflow_slug="bad",
                max_iterations=1, db_path=db,
            )
        assert fake.calls == []


class TestTableCellCoverage:
    def test_read_and_apply_round_trip(self):
        data = _table_docx(["The lobster.", "Other."])
        assert read_docx_table_cell_paragraphs(data) == ["The lobster.", "Other."]
        out, warnings = apply_table_cell_corrections(data, ["Le homard.", "Other."])
        assert warnings == []
        assert read_docx_table_cell_paragraphs(out) == ["Le homard.", "Other."]
    
    def test_apply_count_mismatch_raises(self):
        data = _table_docx(["a", "b"])
        with pytest.raises(ValueError):
            apply_table_cell_corrections(data, ["only one"])


class _StubStep:
    def __init__(self, prompt_name):
        self.step_kind = "lexical"
        self.prompt_name = prompt_name


def _located(item_id, paragraph_index, source_term, target_term, category="species"):
    from src.lexical import Hit, LocatedInstance
    hit = Hit(
        category=category, source_term=source_term, target_term=target_term,
        alternate=None, french_to_avoid=None, scientific_name=None,
        detail_en=None, detail_fr=None, guidance_type=None,
    )
    return LocatedInstance(item_id, paragraph_index, hit, f"…{source_term}…")


class TestHandleLexicalStep:
    def _state(self, paragraphs, source_paragraphs, db_path, modes=None):
        return {
            "paragraphs": list(paragraphs),
            "source_paragraphs": source_paragraphs,
            "target_modes": modes if modes is not None else ["simple"] * len(paragraphs),
            "iteration_blocks": [],
            "warnings": [],
            "db_path": db_path,
            "checklist_unresolved": [],
            "models": {"prompt": "gpt-6.1-sol-low", "lexical": "gpt-6.1-sol-low"},
            "notes_language": None,
            "translate": translator("en"),
        }

    def test_table_cell_survivor_is_sent_and_corrected(self, monkeypatch, seeded_db):
        from src.repositories import PromptRepository
        
        # The glossary term lives in a table cell, not the body — the body track
        # finds nothing, the table track locates it, routes it to the LLM, and the
        # correction lands in state["table_cell_corrections"] for write-back.
        def fake_locate(paragraphs, lang, db):
            if any("lobster" in (p or "").lower() for p in paragraphs):
                return [_located(1, 0, "Lobster", "Homard")]
            return []
        
        monkeypatch.setattr(proofreader, "find_located_instances", fake_locate)
        monkeypatch.setattr(proofreader, "detect_language", lambda text: "en")
        fake = FakeLLM(
            "CHECKLIST\nitem 1: fixed\nCHANGED\n[1] Le homard est ici.\n"
            'CHANGES\n1. [1] "lobster" -> "homard" - item 1\n'
        )
        monkeypatch.setattr(proofreader, "chat_with", fake)
        state = self._state(["Intro."], ["Intro."], seeded_db)
        state["source_bytes"] = _table_docx(["The lobster is here."])
        state["target_bytes"] = _table_docx(["Le lobster est ici."])
        state["table_cell_corrections"] = None
        proofreader._handle_lexical_step(
            state, _StubStep("lexical_default"),
            PromptRepository(seeded_db), 1, None,
        )
        assert len(fake.calls) == 1
        assert state["table_cell_corrections"] == ["Le homard est ici."]
        assert state["checklist_unresolved"] == []
    
    def test_table_cell_count_mismatch_routes_to_manual(self, monkeypatch, seeded_db):
        from src.repositories import PromptRepository
        
        # Source and target tables have different cell counts, so the index map is
        # untrustworthy: the located table item goes to manual review with a
        # warning, and no LLM call is made for the table track.
        def fake_locate(paragraphs, lang, db):
            if any("lobster" in (p or "").lower() for p in paragraphs):
                return [_located(1, 0, "Lobster", "Homard")]
            return []
        
        monkeypatch.setattr(proofreader, "find_located_instances", fake_locate)
        monkeypatch.setattr(proofreader, "detect_language", lambda text: "en")
        fake = FakeLLM("CHECKLIST\nCHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        state = self._state(["Intro."], ["Intro."], seeded_db)
        state["source_bytes"] = _table_docx(["The lobster is here."])
        state["target_bytes"] = _table_docx(["Le lobster est ici.", "Extra cell."])
        state["table_cell_corrections"] = None
        proofreader._handle_lexical_step(
            state, _StubStep("lexical_default"),
            PromptRepository(seeded_db), 1, None,
        )
        assert fake.calls == []
        assert state["table_cell_corrections"] is None
        assert len(state["checklist_unresolved"]) == 1
        assert any("table-cell paragraph counts differ" in w for w in state["warnings"])
    
    def test_returns_immediately_when_no_source(self, monkeypatch, seeded_db):
        from src.repositories import PromptRepository
        
        fake = FakeLLM("CHECKLIST\nCHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        state = self._state(["text"], None, seeded_db)
        proofreader._handle_lexical_step(
            state, _StubStep("lexical_default"),
            PromptRepository(seeded_db), 1, None,
        )
        assert fake.calls == []
        assert state["iteration_blocks"] == []
    
    def test_noop_when_no_located_instances(self, monkeypatch, seeded_db):
        from src.repositories import PromptRepository
        
        monkeypatch.setattr(proofreader, "find_located_instances", lambda *a, **kw: [])
        monkeypatch.setattr(proofreader, "detect_language", lambda text: "en")
        fake = FakeLLM("CHECKLIST\nCHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        state = self._state(["text"], ["source"], seeded_db)
        proofreader._handle_lexical_step(
            state, _StubStep("lexical_default"),
            PromptRepository(seeded_db), 1, None,
        )
        assert fake.calls == []
    
    def test_satisfied_item_is_eliminated_without_llm(self, monkeypatch, seeded_db):
        from src.repositories import PromptRepository
        
        # Target paragraph already contains the prescribed term, so the
        # deterministic elimination clears it and the LLM is never called.
        monkeypatch.setattr(
            proofreader, "find_located_instances",
            lambda *a, **kw: [_located(1, 0, "Lobster", "Homard")],
        )
        monkeypatch.setattr(proofreader, "detect_language", lambda text: "en")
        fake = FakeLLM("CHECKLIST\nCHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        state = self._state(["Le Homard est délicieux."], ["The lobster is tasty."], seeded_db)
        proofreader._handle_lexical_step(
            state, _StubStep("lexical_default"),
            PromptRepository(seeded_db), 1, None,
        )
        assert fake.calls == []
        assert state["checklist_unresolved"] == []
    
    def test_sends_checklist_for_a_survivor(self, monkeypatch, seeded_db):
        from src.repositories import PromptRepository
        
        monkeypatch.setattr(
            proofreader, "find_located_instances",
            lambda *a, **kw: [_located(1, 0, "Lobster", "Homard")],
        )
        monkeypatch.setattr(proofreader, "detect_language", lambda text: "en")
        fake = FakeLLM("CHECKLIST\nitem 1: confirmed\nCHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        state = self._state(["Le lobster est ici."], ["The lobster is here."], seeded_db)
        proofreader._handle_lexical_step(
            state, _StubStep("lexical_default"),
            PromptRepository(seeded_db), 1, None,
        )
        assert len(fake.calls) == 1
        msg = fake.calls[0]["msg"]
        assert "CHECKLIST" in msg
        assert "item 1 [1]" in msg
        assert "Lobster" in msg and "Homard" in msg
        # The LLM confirmed it, so nothing is left for manual review.
        assert state["checklist_unresolved"] == []
    
    def test_applies_fix_and_records_iteration_block(self, monkeypatch, seeded_db):
        from src.repositories import PromptRepository
        
        monkeypatch.setattr(
            proofreader, "find_located_instances",
            lambda *a, **kw: [_located(1, 0, "Lobster", "Homard")],
        )
        monkeypatch.setattr(proofreader, "detect_language", lambda text: "en")
        response = (
            "CHECKLIST\nitem 1: fixed\n"
            "CHANGED\n[1] Le homard est délicieux.\n"
            'CHANGES\n1. [1] "lobster" -> "homard" - item 1\n'
        )
        fake = FakeLLM(response)
        monkeypatch.setattr(proofreader, "chat_with", fake)
        state = self._state(["Le lobster est délicieux."], ["The lobster is tasty."], seeded_db)
        proofreader._handle_lexical_step(
            state, _StubStep("lexical_default"),
            PromptRepository(seeded_db), 2, None,
        )
        assert state["paragraphs"] == ["Le homard est délicieux."]
        # Fixed (target term now present) -> only one call, nothing pending.
        assert len(fake.calls) == 1
        assert state["iteration_blocks"][0][0] == "lexical checklist - Iteration 1"
        assert state["checklist_unresolved"] == []
    
    def test_unproductive_response_stops_and_routes_to_manual(self, monkeypatch, seeded_db):
        from src.repositories import PromptRepository
        
        instance = _located(1, 0, "Lobster", "Homard")
        monkeypatch.setattr(proofreader, "find_located_instances", lambda *a, **kw: [instance])
        monkeypatch.setattr(proofreader, "detect_language", lambda text: "en")
        # No disposition and no change: no progress -> loop stops after one call.
        fake = FakeLLM("CHECKLIST\nCHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        state = self._state(["Le lobster est ici."], ["The lobster is here."], seeded_db)
        proofreader._handle_lexical_step(
            state, _StubStep("lexical_default"),
            PromptRepository(seeded_db), 3, None,
        )
        assert len(fake.calls) == 1
        assert [i.item_id for i in state["checklist_unresolved"]] == [1]
    
    def test_complex_paragraph_item_skips_llm_and_goes_to_manual(self, monkeypatch, seeded_db):
        from src.repositories import PromptRepository
        
        monkeypatch.setattr(
            proofreader, "find_located_instances",
            lambda *a, **kw: [_located(1, 0, "Lobster", "Homard")],
        )
        monkeypatch.setattr(proofreader, "detect_language", lambda text: "en")
        fake = FakeLLM("CHECKLIST\nCHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        # The paragraph is complex (hyperlink/field): no LLM write-back path.
        state = self._state(["Le lobster est ici."], ["The lobster is here."],
                            seeded_db, modes=["complex"])
        proofreader._handle_lexical_step(
            state, _StubStep("lexical_default"),
            PromptRepository(seeded_db), 3, None,
        )
        assert fake.calls == []
        assert [i.item_id for i in state["checklist_unresolved"]] == [1]
    
    def test_mismatched_counts_route_all_to_manual(self, monkeypatch, seeded_db):
        from src.repositories import PromptRepository
        
        # Source has 2 paragraphs, target 1 -> structural mismatch: the index map
        # is untrustworthy, so nothing is sent to the LLM and everything is
        # routed to manual review.
        monkeypatch.setattr(
            proofreader, "find_located_instances",
            lambda *a, **kw: [_located(1, 0, "Lobster", "Homard")],
        )
        monkeypatch.setattr(proofreader, "detect_language", lambda text: "en")
        fake = FakeLLM("CHECKLIST\nitem 1: confirmed\nCHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        state = self._state(["The lobster is here.", "Extra."], ["Le Homard est ici."], seeded_db)
        proofreader._handle_lexical_step(
            state, _StubStep("lexical_default"),
            PromptRepository(seeded_db), 1, None,
        )
        assert fake.calls == []
        assert [i.item_id for i in state["checklist_unresolved"]] == [1]
        assert any("counts differ" in w for w in state["warnings"])


class TestProofreadChunk:
    # Direct tests for the per-chunk loop's three exit conditions —
    # convergence (LLM says NONE), oscillation (two identical change sets),
    # max_iterations cap — plus a check that each iteration sees the prior
    # iteration's edits. proofread_bytes integration covers the easy path;
    # these pin the loop logic that FakeLLM-with-a-single-response cannot.
    
    def test_stops_after_one_call_when_llm_says_none(self, monkeypatch):
        fake = FakeLLM("CHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        
        result, changes_per_iter, _ = _proofread_chunk(
            ["first paragraph", "second paragraph"],
            source_slice=None,
            system_prompt="sys",
            max_iterations=3,
        )
        
        assert result == ["first paragraph", "second paragraph"]
        assert changes_per_iter == []
        assert len(fake.calls) == 1
    
    def test_content_filter_marks_chunk_filtered_and_keeps_text(self, monkeypatch):
        from src.helpers import LLMTruncatedError
        
        def blocked(*args, **kwargs):
            raise LLMTruncatedError("blocked", reason="content_filter")
        
        monkeypatch.setattr(proofreader, "chat_with", blocked)
        result, changes_per_iter, filtered = _proofread_chunk(
            ["para one", "para two"], source_slice=None, system_prompt="sys", max_iterations=3,
        )
        assert filtered is True
        assert result == ["para one", "para two"]
        assert changes_per_iter == []
    
    def test_non_content_filter_truncation_propagates(self, monkeypatch):
        from src.helpers import LLMTruncatedError
        
        def too_long(*args, **kwargs):
            raise LLMTruncatedError("too long", reason="length")
        
        monkeypatch.setattr(proofreader, "chat_with", too_long)
        with pytest.raises(LLMTruncatedError):
            _proofread_chunk(["para"], source_slice=None, system_prompt="sys", max_iterations=3)
    
    def test_stops_after_convergence_following_a_change(self, monkeypatch):
        fake = FakeLLM([
            'CHANGED\n[1] First fixed.\nCHANGES\n1. [1] "first" -> "First fixed." - capitalization',
            "CHANGED\nNONE\nCHANGES\nNONE\n",
        ])
        monkeypatch.setattr(proofreader, "chat_with", fake)
        
        result, changes_per_iter, _ = _proofread_chunk(
            ["first", "second"],
            source_slice=None,
            system_prompt="sys",
            max_iterations=3,
        )
        
        assert result == ["First fixed.", "second"]
        assert len(changes_per_iter) == 1
        assert len(fake.calls) == 2
    
    def test_breaks_when_two_iterations_produce_identical_changes(self, monkeypatch):
        # Same change suggested twice in a row → oscillation guard fires.
        # The second iteration is still recorded because the break runs AFTER
        # the append (this is the loop's actual observable behavior).
        identical = 'CHANGED\n[1] toggled.\nCHANGES\n1. [1] "x" -> "toggled." - r'
        fake = FakeLLM([identical, identical])
        monkeypatch.setattr(proofreader, "chat_with", fake)
        
        result, changes_per_iter, _ = _proofread_chunk(
            ["start"],
            source_slice=None,
            system_prompt="sys",
            max_iterations=5,
        )
        
        assert result == ["toggled."]
        assert len(changes_per_iter) == 2
        assert len(fake.calls) == 2
    
    def test_loop_caps_at_max_iterations_when_no_convergence(self, monkeypatch):
        # Distinct, never-converging responses. With max_iterations=2 the loop
        # must stop after exactly 2 calls.
        fake = FakeLLM([
            'CHANGED\n[1] step-a\nCHANGES\n1. [1] "x" -> "step-a" - r',
            'CHANGED\n[1] step-b\nCHANGES\n1. [1] "step-a" -> "step-b" - r',
        ])
        monkeypatch.setattr(proofreader, "chat_with", fake)
        
        result, changes_per_iter, _ = _proofread_chunk(
            ["start"],
            source_slice=None,
            system_prompt="sys",
            max_iterations=2,
        )
        
        assert result == ["step-b"]
        assert len(changes_per_iter) == 2
        assert len(fake.calls) == 2
    
    def test_second_iteration_sees_first_iterations_edits(self, monkeypatch):
        # The chunk is mutated in place between iterations; the second LLM
        # call's user_msg must reflect the first iteration's new text.
        fake = FakeLLM([
            'CHANGED\n[1] updated\nCHANGES\n1. [1] "original" -> "updated" - r',
            "CHANGED\nNONE\nCHANGES\nNONE\n",
        ])
        monkeypatch.setattr(proofreader, "chat_with", fake)
        
        _proofread_chunk(
            ["original"],
            source_slice=None,
            system_prompt="sys",
            max_iterations=3,
        )
        
        assert "original" in fake.calls[0]["msg"]
        assert "updated" in fake.calls[1]["msg"]
        assert "original" not in fake.calls[1]["msg"]


class TestNotesLanguage:
    REPLY = 'CHANGED\n[1] Hello, world!\nCHANGES\n1. [1] "Hello" -> "Hello," - virgule\n'

    def _run(self, monkeypatch, make_docx, seeded_db, **options):
        fake = FakeLLM([self.REPLY, "CHANGED\nNONE\nCHANGES\nNONE\n"])
        monkeypatch.setattr(proofreader, "chat_with", fake)
        changes_text = proofread_bytes(make_docx(["Hello world!"]), "target_only", db_path=seeded_db, **options)[1]
        return fake.calls[0]["msg"], changes_text

    def test_the_model_is_told_the_language(self, monkeypatch, make_docx, seeded_db):
        message, changes_text = self._run(monkeypatch, make_docx, seeded_db, notes_language="fr")
        assert "in Canadian French, whatever the language of the document" in message
        assert "target_only_default - Passe 1" in changes_text

    def test_without_a_choice_nothing_is_added(self, monkeypatch, make_docx, seeded_db):
        message, changes_text = self._run(monkeypatch, make_docx, seeded_db)
        assert "whatever the language" not in message
        assert "target_only_default - Iteration 1" in changes_text

    def test_a_refinement_uses_it_too(self, monkeypatch, make_docx, seeded_db):
        fake = FakeLLM([self.REPLY, "CHANGED\nNONE\nCHANGES\nNONE\n"])
        monkeypatch.setattr(proofreader, "chat_with", fake)
        changes_text = proofreader.refine_bytes(
            make_docx(["Hello world!"]), "target_only", "Fix it", [0], db_path=seeded_db, notes_language="fr",
        )[1]
        assert "in Canadian French" in fake.calls[0]["msg"]
        assert "=== Affinement ===" in changes_text and "Consigne : Fix it" in changes_text
