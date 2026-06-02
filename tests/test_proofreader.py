import io

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from scripts.seed_prompts import SYSTEM_PROMPT_TARGET_ONLY, SYSTEM_PROMPT_TRANSLATION
from src import proofreader
from src.proofreader import (
    _chunk_target_paragraphs,
    _paragraph_is_complex,
    _proofread_chunk,
    _render_changes_text,
    _rewrite_change_lines_global,
    _rewrite_simple_paragraph,
    _slice_source_for_chunk,
    _total_chars,
    apply_corrections,
    build_user_message,
    parse_response,
    proofread_bytes,
    read_docx_paragraphs,
)


def _build_complex_docx():
    # A paragraph carrying a hyperlink element — the kind apply_corrections
    # refuses to rewrite.
    doc = Document()
    paragraph = doc.add_paragraph("complex paragraph")
    paragraph._p.append(OxmlElement("w:hyperlink"))
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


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
    
    def test_paragraph_with_hyperlink_is_complex(self):
        doc = Document()
        paragraph = doc.add_paragraph("link text")
        paragraph._p.append(OxmlElement("w:hyperlink"))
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
        assert progress == [(1, 1)]
    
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


class _StubStep:
    def __init__(self, prompt_name):
        self.step_kind = "lexical"
        self.prompt_name = prompt_name


class TestHandleLexicalStep:
    def _state(self, paragraphs, source_paragraphs, db_path,
               source_table_cell_texts=None):
        return {
            "paragraphs": list(paragraphs),
            "source_paragraphs": source_paragraphs,
            "source_table_cell_texts": source_table_cell_texts,
            "iteration_blocks": [],
            "warnings": [],
            "db_path": db_path,
        }
    
    def test_returns_immediately_when_no_source(self, monkeypatch, seeded_db):
        from src.repositories import PromptRepository
        
        fake = FakeLLM("CHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        state = self._state(["text"], None, seeded_db)
        proofreader._handle_lexical_step(
            state, _StubStep("lexical_default"),
            PromptRepository(seeded_db), 1, None,
        )
        assert fake.calls == []
        assert state["iteration_blocks"] == []
    
    def test_noop_when_no_hits(self, monkeypatch, seeded_db):
        from src.repositories import PromptRepository
        
        monkeypatch.setattr(proofreader, "find_hits", lambda *a, **kw: [])
        monkeypatch.setattr(proofreader, "detect_language", lambda text: "en")
        fake = FakeLLM("CHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        state = self._state(["text"], ["source"], seeded_db)
        proofreader._handle_lexical_step(
            state, _StubStep("lexical_default"),
            PromptRepository(seeded_db), 1, None,
        )
        assert fake.calls == []
    
    def test_sends_substitution_block_to_llm_when_hits_exist(
            self, monkeypatch, seeded_db):
        from src.lexical import Hit
        from src.repositories import PromptRepository
        
        fake_hit = Hit(
            category="species", source_term="Lobster", target_term="Homard",
            alternate=None, french_to_avoid=None, scientific_name=None,
            detail_en=None, detail_fr=None, guidance_type=None,
        )
        monkeypatch.setattr(proofreader, "find_hits", lambda *a, **kw: [fake_hit])
        monkeypatch.setattr(proofreader, "detect_language", lambda text: "en")
        fake = FakeLLM("CHANGED\nNONE\nCHANGES\nNONE\n")
        monkeypatch.setattr(proofreader, "chat_with", fake)
        state = self._state(["A lobster paragraph."], ["Source talks about lobsters."], seeded_db)
        proofreader._handle_lexical_step(
            state, _StubStep("lexical_default"),
            PromptRepository(seeded_db), 1, None,
        )
        assert len(fake.calls) == 1
        msg = fake.calls[0]["msg"]
        assert "MANDATORY SUBSTITUTIONS" in msg
        assert "Lobster" in msg and "Homard" in msg
    
    def test_applies_llm_change_to_state_paragraphs(self, monkeypatch, seeded_db):
        from src.lexical import Hit
        from src.repositories import PromptRepository
        
        fake_hit = Hit(
            category="species", source_term="Lobster", target_term="Homard",
            alternate=None, french_to_avoid=None, scientific_name=None,
            detail_en=None, detail_fr=None, guidance_type=None,
        )
        monkeypatch.setattr(proofreader, "find_hits", lambda *a, **kw: [fake_hit])
        monkeypatch.setattr(proofreader, "detect_language", lambda text: "en")
        response = (
            "CHANGED\n"
            "[1] Le homard est délicieux.\n"
            "CHANGES\n"
            '1. [1] "lobster" -> "homard" - applied glossary substitution\n'
        )
        fake = FakeLLM(response)
        monkeypatch.setattr(proofreader, "chat_with", fake)
        state = self._state(["Le lobster est délicieux."], ["The lobster is tasty."], seeded_db)
        proofreader._handle_lexical_step(
            state, _StubStep("lexical_default"),
            PromptRepository(seeded_db), 1, None,
        )
        assert state["paragraphs"] == ["Le homard est délicieux."]
        assert state["iteration_blocks"]
        assert state["iteration_blocks"][0][0] == "lexical - Iteration 1"
    
    def test_runs_multiple_iterations_until_convergence(self, monkeypatch, seeded_db):
        from src.lexical import Hit
        from src.repositories import PromptRepository
        
        fake_hit = Hit(
            category="species", source_term="Lobster", target_term="Homard",
            alternate=None, french_to_avoid=None, scientific_name=None,
            detail_en=None, detail_fr=None, guidance_type=None,
        )
        monkeypatch.setattr(proofreader, "find_hits", lambda *a, **kw: [fake_hit])
        monkeypatch.setattr(proofreader, "detect_language", lambda text: "en")
        # Iter 1 makes a change; iter 2 reports no further changes -> loop exits.
        responses = [
            "CHANGED\n[1] Le homard est délicieux.\nCHANGES\n1. [1] \"lobster\" -> \"homard\" - applied\n",
            "CHANGED\nNONE\nCHANGES\nNONE\n",
        ]
        fake = FakeLLM(responses)
        monkeypatch.setattr(proofreader, "chat_with", fake)
        state = self._state(["Le lobster est délicieux."], ["The lobster is tasty."], seeded_db)
        proofreader._handle_lexical_step(
            state, _StubStep("lexical_default"),
            PromptRepository(seeded_db), 3, None,
        )
        assert len(fake.calls) == 2
        assert state["paragraphs"] == ["Le homard est délicieux."]
        headers = [block[0] for block in state["iteration_blocks"]]
        assert headers == ["lexical - Iteration 1"]
    
    def test_substitution_block_is_appended_every_iteration(self, monkeypatch, seeded_db):
        from src.lexical import Hit
        from src.repositories import PromptRepository
        
        fake_hit = Hit(
            category="species", source_term="Lobster", target_term="Homard",
            alternate=None, french_to_avoid=None, scientific_name=None,
            detail_en=None, detail_fr=None, guidance_type=None,
        )
        monkeypatch.setattr(proofreader, "find_hits", lambda *a, **kw: [fake_hit])
        monkeypatch.setattr(proofreader, "detect_language", lambda text: "en")
        # Both iters return a change so we keep going until oscillation or cap.
        responses = [
            "CHANGED\n[1] Pass 1 result.\nCHANGES\n1. [1] \"x\" -> \"y\" - applied\n",
            "CHANGED\n[1] Pass 2 result.\nCHANGES\n1. [1] \"a\" -> \"b\" - applied\n",
            "CHANGED\nNONE\nCHANGES\nNONE\n",
        ]
        fake = FakeLLM(responses)
        monkeypatch.setattr(proofreader, "chat_with", fake)
        state = self._state(["paragraph"], ["source"], seeded_db)
        proofreader._handle_lexical_step(
            state, _StubStep("lexical_default"),
            PromptRepository(seeded_db), 3, None,
        )
        assert len(fake.calls) == 3
        for call in fake.calls:
            assert "MANDATORY SUBSTITUTIONS" in call["msg"]
            assert "Homard" in call["msg"]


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
