import pytest

from src import proofreader
from src.lexical import Hit, LocatedInstance
from src.proofreader import (
    format_paragraph_numbers,
    instruction_terms,
    parse_paragraph_numbers,
    read_docx_paragraphs,
    refine_bytes,
    select_refinement_paragraphs,
)

NO_CHANGES = "CHANGED\nNONE\nCHANGES\nNONE\n"


class FakeLLM:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def __call__(self, name, msg, system=None, max_output_tokens=None, **kwargs):
        self.calls.append({"name": name, "msg": msg, "system": system})
        if isinstance(self.responses, str):
            return self.responses
        return self.responses[len(self.calls) - 1]


class TestInstructionTerms:
    def test_finds_straight_curly_and_guillemet_quotes(self):
        instruction = 'Use "stock" not “stocks” and « évaluation des stocks »'
        assert instruction_terms(instruction) == ["stock", "stocks", "évaluation des stocks"]

    def test_no_quotes_means_no_terms(self):
        assert instruction_terms("Use the active voice") == []

    def test_duplicates_are_dropped(self):
        assert instruction_terms('"a" then "a"') == ["a"]


class TestParagraphNumbers:
    def test_numbers_and_ranges_become_sorted_zero_based_indices(self):
        assert parse_paragraph_numbers("7, 2-4; ¶9", 10) == [1, 2, 3, 6, 8]

    def test_reversed_range_is_accepted(self):
        assert parse_paragraph_numbers("4-2", 10) == [1, 2, 3]

    def test_out_of_range_raises(self):
        with pytest.raises(ValueError):
            parse_paragraph_numbers("11", 10)

    def test_garbage_raises(self):
        with pytest.raises(ValueError):
            parse_paragraph_numbers("twelve", 10)

    def test_format_joins_consecutive_runs(self):
        assert format_paragraph_numbers([0, 1, 2, 6, 9, 10]) == "1-3, 7, 10-11"


class TestSelectRefinementParagraphs:
    def test_matches_target_case_insensitively(self):
        paragraphs = ["The Stock is low.", "Nothing here.", "stock again"]
        assert select_refinement_paragraphs(paragraphs, None, ["stock"]) == [0, 2]

    def test_matches_the_aligned_source_paragraph(self):
        target = ["Le stock est bas.", "Rien ici."]
        source = ["The stock is low.", "Stock assessment."]
        assert select_refinement_paragraphs(target, source, ["stock assessment"]) == [1]

    def test_source_is_ignored_when_counts_differ(self):
        target = ["Rien.", "Rien encore."]
        source = ["Stock assessment."]
        assert select_refinement_paragraphs(target, source, ["stock assessment"]) == []


class TestRefineBytes:
    def test_only_selected_paragraphs_are_sent_and_rewritten(self, make_docx, monkeypatch, seeded_db):
        fake = FakeLLM([
            'CHANGED\n[2] Gamma fixed.\nCHANGES\n1. [2] "Gamma." -> "Gamma fixed." - instruction\n',
            NO_CHANGES,
        ])
        monkeypatch.setattr(proofreader, "chat_with", fake)
        data = make_docx(["Alpha.", "Beta.", "Gamma."])

        out_bytes, changes_text = refine_bytes(
            data, "target_only", 'Fix "Gamma"', [0, 2], db_path=seeded_db,
        )

        assert read_docx_paragraphs(out_bytes) == ["Alpha.", "Beta.", "Gamma fixed."]
        assert "Beta." not in fake.calls[0]["msg"]
        assert 'Fix "Gamma"' in fake.calls[0]["system"]
        assert "Paragraphs: 1, 3" in changes_text
        assert "[3]" in changes_text

    def test_no_changes_returns_the_document_untouched(self, make_docx, monkeypatch, seeded_db):
        monkeypatch.setattr(proofreader, "chat_with", FakeLLM(NO_CHANGES))
        data = make_docx(["Alpha.", "Beta."])
        out_bytes, changes_text = refine_bytes(data, "target_only", "anything", [1], db_path=seeded_db)
        assert out_bytes == data
        assert changes_text.endswith("No changes.\n")

    def test_defaults_to_the_task_assignment_in_the_requested_mode(self, make_docx, monkeypatch, seeded_db):
        fake = FakeLLM(NO_CHANGES)
        monkeypatch.setattr(proofreader, "chat_with", fake)
        refine_bytes(make_docx(["Alpha."]), "target_only", "x", [0], db_path=seeded_db, model_mode="high")
        assert fake.calls[0]["name"] == "gpt-6.1-sol-low"

    def test_explicit_model_is_used(self, make_docx, monkeypatch, seeded_db):
        fake = FakeLLM(NO_CHANGES)
        monkeypatch.setattr(proofreader, "chat_with", fake)
        refine_bytes(
            make_docx(["Alpha."]), "target_only", "x", [0], db_path=seeded_db,
            model_name="gpt-6-astra-medium",
        )
        assert fake.calls[0]["name"] == "gpt-6-astra-medium"

    def test_aligned_source_paragraphs_are_shown(self, make_docx, monkeypatch, seeded_db):
        fake = FakeLLM(NO_CHANGES)
        monkeypatch.setattr(proofreader, "chat_with", fake)
        target = make_docx(["Un.", "Deux.", "Trois."])
        source = make_docx(["One.", "Two.", "Three."])
        refine_bytes(target, "translation", "x", [2], source_bytes=source, db_path=seeded_db)
        assert "[s1] Three." in fake.calls[0]["msg"]
        assert "Two." not in fake.calls[0]["msg"]

    def test_warns_when_a_glossary_term_is_removed(self, make_docx, monkeypatch, seeded_db):
        monkeypatch.setattr(proofreader, "chat_with", FakeLLM([
            'CHANGED\n[1] Le stock est bas.\nCHANGES\n1. [1] "a" -> "b" - r\n',
            NO_CHANGES,
        ]))
        hit = Hit("technical", "stock assessment", "évaluation des stocks", None, None, None, None, None, None)
        monkeypatch.setattr(
            proofreader, "find_located_instances",
            lambda paragraphs, lang, db: [LocatedInstance(1, 0, hit, "stock assessment")] if paragraphs[0] else [],
        )
        target = make_docx(["L'évaluation des stocks est basse."])
        source = make_docx(["The stock assessment is low."])
        _, changes_text = refine_bytes(target, "translation", "x", [0], source_bytes=source, db_path=seeded_db)
        assert 'removed the glossary term "évaluation des stocks"' in changes_text

    def test_empty_instruction_raises(self, make_docx, seeded_db):
        with pytest.raises(ValueError):
            refine_bytes(make_docx(["Alpha."]), "target_only", "  ", [0], db_path=seeded_db)

    def test_only_empty_paragraphs_raises(self, make_docx, seeded_db):
        with pytest.raises(ValueError):
            refine_bytes(make_docx(["Alpha.", ""]), "target_only", "x", [1], db_path=seeded_db)

    def test_out_of_range_paragraph_raises(self, make_docx, seeded_db):
        with pytest.raises(ValueError):
            refine_bytes(make_docx(["Alpha."]), "target_only", "x", [5], db_path=seeded_db)
