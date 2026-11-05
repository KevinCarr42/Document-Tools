import pytest

from src import summarizer
from src.repositories import PromptRepository
from src.summarizer import (
    _build_refine_message,
    _chunk_paragraphs,
    summarize_bytes,
)

SUMMARY_BODY = "SUMMARY SYSTEM PROMPT"


class FakeChat:
    # Stands in for src.helpers.chat_with: records each call and returns the
    # next queued response (or a fallback so a missing queue entry is obvious).
    def __init__(self):
        self._responses = []
        self.calls = []
    
    def queue(self, *responses):
        self._responses = list(responses)
    
    def __call__(self, name, msg, system=None, max_output_tokens=None):
        self.calls.append({
            "name": name, "msg": msg, "system": system,
            "max_output_tokens": max_output_tokens,
        })
        if self._responses:
            return self._responses.pop(0)
        return "FALLBACK"


@pytest.fixture
def fake_chat(monkeypatch):
    chat = FakeChat()
    monkeypatch.setattr(summarizer, "chat_with", chat)
    return chat


@pytest.fixture
def summary_db(tmp_path):
    db_path = tmp_path / "summary.db"
    repo = PromptRepository(str(db_path))
    repo.save_version("summary_plain_language", SUMMARY_BODY, author="test", category="summary")
    return str(db_path)


class TestChunkParagraphs:
    def test_empty_input_yields_one_empty_chunk(self):
        assert _chunk_paragraphs([]) == [[]]
    
    def test_paragraphs_under_budget_stay_in_one_chunk(self, monkeypatch):
        monkeypatch.setattr(summarizer, "SUMMARY_CHUNK_CHAR_BUDGET", 100)
        assert _chunk_paragraphs(["aaa", "bbb"]) == [["aaa", "bbb"]]
    
    def test_splits_when_budget_exceeded(self, monkeypatch):
        monkeypatch.setattr(summarizer, "SUMMARY_CHUNK_CHAR_BUDGET", 50)
        chunks = _chunk_paragraphs(["A" * 40, "B" * 40])
        assert chunks == [["A" * 40], ["B" * 40]]
    
    def test_oversized_lone_paragraph_kept_then_next_starts_new_chunk(self, monkeypatch):
        # A single paragraph bigger than the budget can't be split, so it gets
        # its own chunk; the following paragraph must not be appended to it.
        monkeypatch.setattr(summarizer, "SUMMARY_CHUNK_CHAR_BUDGET", 50)
        chunks = _chunk_paragraphs(["X" * 120, "y"])
        assert chunks == [["X" * 120], ["y"]]


class TestBuildRefineMessage:
    def test_contains_draft_section_and_keep_instruction(self):
        msg = _build_refine_message("THE DRAFT", "THE SECTION")
        assert "THE DRAFT" in msg
        assert "THE SECTION" in msg
        assert "CURRENT DRAFT SUMMARY" in msg
        assert "NEXT SECTION OF THE DOCUMENT" in msg
        assert "ONLY if" in msg


class TestSummarizeBytes:
    def test_single_chunk_makes_one_call_and_strips_result(self, fake_chat, summary_db, make_docx):
        fake_chat.queue("  the summary  ")
        events = []
        result = summarize_bytes(
            make_docx(["Some text about northern cod."]),
            "summary_plain_language",
            db_path=summary_db,
            progress_callback=lambda done, total: events.append((done, total)),
        )
        assert result == "the summary"
        assert len(fake_chat.calls) == 1
        assert fake_chat.calls[0]["name"] == "gpt-6-astra-medium"
        assert fake_chat.calls[0]["system"] == SUMMARY_BODY
        assert events == [(1, 1)]
    
    def test_multi_chunk_refines_draft_across_sections(self, fake_chat, summary_db, make_docx, monkeypatch):
        monkeypatch.setattr(summarizer, "SUMMARY_CHUNK_CHAR_BUDGET", 50)
        fake_chat.queue("draft one", "refined two")
        events = []
        result = summarize_bytes(
            make_docx(["A" * 40, "B" * 40]),
            "summary_plain_language",
            db_path=summary_db,
            progress_callback=lambda done, total: events.append((done, total)),
        )
        assert result == "refined two"
        assert len(fake_chat.calls) == 2
        # First call summarises chunk 0 verbatim; second is a refine over the draft.
        assert fake_chat.calls[0]["msg"] == "A" * 40
        refine_msg = fake_chat.calls[1]["msg"]
        assert "draft one" in refine_msg
        assert "B" * 40 in refine_msg
        assert "CURRENT DRAFT SUMMARY" in refine_msg
        assert events == [(1, 2), (2, 2)]
    
    def test_model_name_reaches_every_call(self, fake_chat, summary_db, make_docx, monkeypatch):
        monkeypatch.setattr(summarizer, "SUMMARY_CHUNK_CHAR_BUDGET", 50)
        fake_chat.queue("draft one", "refined two")
        summarize_bytes(
            make_docx(["A" * 40, "B" * 40]),
            "summary_plain_language",
            db_path=summary_db,
            model_name="gpt-6.1-terra-low",
        )
        assert [call["name"] for call in fake_chat.calls] == ["gpt-6.1-terra-low"] * 2

    def test_without_model_name_uses_the_summary_assignment(self, fake_chat, summary_db, make_docx):
        from src.repositories import ModelAssignmentRepository
        
        ModelAssignmentRepository(summary_db).set("summary", "gpt-6.1-sol-low", "gpt-6-astra-medium", "fast")
        summarize_bytes(make_docx(["text"]), "summary_plain_language", db_path=summary_db)
        assert [call["name"] for call in fake_chat.calls] == ["gpt-6.1-sol-low"]

    def test_model_mode_picks_the_summary_model(self, fake_chat, summary_db, make_docx):
        from src.repositories import ModelAssignmentRepository
        
        ModelAssignmentRepository(summary_db).set("summary", "gpt-6.1-sol-low", "gpt-6-astra-medium", "high")
        summarize_bytes(make_docx(["text"]), "summary_plain_language", db_path=summary_db, model_mode="fast")
        assert [call["name"] for call in fake_chat.calls] == ["gpt-6.1-sol-low"]

    def test_missing_prompt_raises_before_any_call(self, fake_chat, summary_db, make_docx):
        with pytest.raises(ValueError, match="not found"):
            summarize_bytes(make_docx(["text"]), "does_not_exist", db_path=summary_db)
        assert fake_chat.calls == []
    
    def test_empty_document_raises(self, fake_chat, summary_db, make_docx):
        with pytest.raises(ValueError, match="no text"):
            summarize_bytes(make_docx([""]), "summary_plain_language", db_path=summary_db)
        assert fake_chat.calls == []
    
    def test_oversized_document_raises(self, fake_chat, summary_db, make_docx, monkeypatch):
        monkeypatch.setattr(summarizer, "MAX_ABSOLUTE_CHARS", 5)
        with pytest.raises(ValueError, match="too large"):
            summarize_bytes(make_docx(["this is longer than five"]), "summary_plain_language", db_path=summary_db)
        assert fake_chat.calls == []
