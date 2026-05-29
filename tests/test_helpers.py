from pathlib import Path

import pytest

from src import helpers
from src.helpers import (
    SYNC_DOCUMENT_TRANSLATION_MAX_BYTES,
    chat,
    translate_document,
    translate_document_bytes,
)


class FakeTranslatorClient:
    def __init__(self):
        self.calls = []
    
    def translate(self, target_language, body):
        self.calls.append({"target_language": target_language, "body": body})
        return b"TRANSLATED-BYTES"


@pytest.fixture
def fake_translator(monkeypatch):
    client = FakeTranslatorClient()
    monkeypatch.setattr(helpers, "get_translator_client", lambda: client)
    return client


class FakeMessage:
    def __init__(self, content):
        self.content = content


class FakeChoice:
    def __init__(self, content, finish_reason="stop"):
        self.message = FakeMessage(content)
        self.finish_reason = finish_reason


class FakeCompletion:
    def __init__(self, text="answer", finish_reason="stop"):
        self.choices = [FakeChoice(text, finish_reason)]


class FakeIncompleteDetails:
    def __init__(self, reason):
        self.reason = reason


class FakeResponse:
    def __init__(self, text="answer", status=None, incomplete_reason=None):
        self.output_text = text
        if status is not None:
            self.status = status
        if incomplete_reason is not None:
            self.incomplete_details = FakeIncompleteDetails(incomplete_reason)


class FakeResponsesAPI:
    def __init__(self):
        self.calls = []
        self.next_response = FakeResponse()
    
    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.next_response


class FakeCompletionsAPI:
    def __init__(self):
        self.calls = []
        self.next_response = FakeCompletion()
    
    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.next_response


class FakeChatNamespace:
    def __init__(self):
        self.completions = FakeCompletionsAPI()


class FakeOpenAIClient:
    def __init__(self):
        self.responses = FakeResponsesAPI()
        self.chat = FakeChatNamespace()


@pytest.fixture
def fake_openai(monkeypatch):
    client = FakeOpenAIClient()
    monkeypatch.setattr(helpers, "get_azure_client", lambda: client)
    return client


class TestSizeLimit:
    def test_constant_is_ten_megabytes(self):
        assert SYNC_DOCUMENT_TRANSLATION_MAX_BYTES == 10 * 1024 * 1024
    
    def test_oversized_document_is_rejected(self):
        oversized = b"\x00" * (SYNC_DOCUMENT_TRANSLATION_MAX_BYTES + 1)
        with pytest.raises(NotImplementedError):
            translate_document_bytes(oversized, source_language="en")
    
    def test_document_at_the_limit_is_accepted(self, fake_translator):
        at_limit = b"\x00" * SYNC_DOCUMENT_TRANSLATION_MAX_BYTES
        translate_document_bytes(at_limit, source_language="en")
        assert len(fake_translator.calls) == 1


class TestLanguageDirection:
    def test_english_translates_to_french(self, fake_translator):
        translate_document_bytes(b"small", source_language="en")
        assert fake_translator.calls[0]["target_language"] == "fr"
    
    def test_french_translates_to_english(self, fake_translator):
        translate_document_bytes(b"small", source_language="fr")
        assert fake_translator.calls[0]["target_language"] == "en"
    
    def test_language_is_case_insensitive(self, fake_translator):
        translate_document_bytes(b"small", source_language="EN")
        assert fake_translator.calls[0]["target_language"] == "fr"
    
    def test_unsupported_language_raises(self, fake_translator):
        with pytest.raises(ValueError):
            translate_document_bytes(b"small", source_language="de")
    
    def test_returns_translated_bytes(self, fake_translator):
        result = translate_document_bytes(b"small", source_language="en")
        assert result == b"TRANSLATED-BYTES"
    
    def test_filename_and_content_type_passed_through(self, fake_translator):
        translate_document_bytes(b"small", source_language="en", filename="report.docx")
        filename, data, content_type = fake_translator.calls[0]["body"]["document"]
        assert filename == "report.docx"
        assert data == b"small"
        assert content_type == helpers.DOCX_MIME


class TestTranslateDocumentFile:
    def test_writes_translated_file_next_to_input(self, tmp_path, fake_translator):
        input_path = tmp_path / "input.docx"
        input_path.write_bytes(b"original")
        
        translate_document(input_path, input_language="en")
        
        output_path = tmp_path / "input_translated.docx"
        assert output_path.exists()
        assert output_path.read_bytes() == b"TRANSLATED-BYTES"
    
    def test_reads_input_bytes_from_disk(self, tmp_path, fake_translator):
        input_path = tmp_path / "doc.docx"
        input_path.write_bytes(b"the-source-bytes")
        
        translate_document(input_path, input_language="fr")
        
        _, data, _ = fake_translator.calls[0]["body"]["document"]
        assert data == b"the-source-bytes"


class TestChat:
    def test_completions_path_posts_user_message_and_returns_content(self, fake_openai):
        fake_openai.chat.completions.next_response = FakeCompletion(text="hi back")
        result = chat("hello", model="m")
        assert result == "hi back"
        call = fake_openai.chat.completions.calls[0]
        assert call["model"] == "m"
        assert call["messages"] == [{"role": "user", "content": "hello"}]
    
    def test_completions_path_prepends_system_message(self, fake_openai):
        chat("hello", model="m", system="be terse")
        messages = fake_openai.chat.completions.calls[0]["messages"]
        assert messages == [
            {"role": "system", "content": "be terse"},
            {"role": "user", "content": "hello"},
        ]
    
    def test_completions_path_maps_max_output_tokens_to_max_tokens(self, fake_openai):
        chat("hello", model="m", max_output_tokens=128)
        assert fake_openai.chat.completions.calls[0]["max_tokens"] == 128
    
    def test_completions_path_omits_max_tokens_when_unset(self, fake_openai):
        chat("hello", model="m")
        assert "max_tokens" not in fake_openai.chat.completions.calls[0]
    
    def test_completions_finish_reason_length_raises_truncated(self, fake_openai):
        fake_openai.chat.completions.next_response = FakeCompletion(finish_reason="length")
        with pytest.raises(helpers.LLMTruncatedError):
            chat("hello", model="m")
    
    def test_codex_path_posts_input_and_returns_output_text(self, fake_openai):
        fake_openai.responses.next_response = FakeResponse(text="codex answer")
        result = chat("hello", model="m", codex=True)
        assert result == "codex answer"
        call = fake_openai.responses.calls[0]
        assert call["model"] == "m"
        assert call["input"] == "hello"
    
    def test_codex_path_passes_system_as_instructions(self, fake_openai):
        chat("hello", model="m", codex=True, system="be terse")
        assert fake_openai.responses.calls[0]["instructions"] == "be terse"
    
    def test_codex_path_passes_max_output_tokens_unchanged(self, fake_openai):
        chat("hello", model="m", codex=True, max_output_tokens=128)
        assert fake_openai.responses.calls[0]["max_output_tokens"] == 128
    
    def test_codex_status_incomplete_raises_truncated(self, fake_openai):
        fake_openai.responses.next_response = FakeResponse(status="incomplete", incomplete_reason="max_output_tokens")
        with pytest.raises(helpers.LLMTruncatedError):
            chat("hello", model="m", codex=True)
    
    def test_codex_content_filter_message_does_not_blame_tokens(self, fake_openai):
        fake_openai.responses.next_response = FakeResponse(status="incomplete", incomplete_reason="content_filter")
        with pytest.raises(helpers.LLMTruncatedError) as excinfo:
            chat("hello", model="m", codex=True)
        message = str(excinfo.value)
        assert "content filter" in message.lower()
        assert "Increase max_output_tokens" not in message
        assert "will not help" in message
    
    def test_completions_content_filter_message_does_not_blame_tokens(self, fake_openai):
        fake_openai.chat.completions.next_response = FakeCompletion(finish_reason="content_filter")
        with pytest.raises(helpers.LLMTruncatedError) as excinfo:
            chat("hello", model="m")
        message = str(excinfo.value)
        assert "content filter" in message.lower()
        assert "Increase max_output_tokens" not in message
        assert "will not help" in message


class TestChatWith:
    # chat_with is the public entry point for named models; the registry maps
    # each name to its (model, codex) tuple. Pin gpt-4.1 (used by proofreader)
    # and one non-codex entry so the registry cannot silently redirect callers.
    def test_gpt_41_forwards_to_chat_with_codex_true(self, monkeypatch):
        captured = {}
        
        def fake_chat(msg, model, **kwargs):
            captured["msg"] = msg
            captured["model"] = model
            captured.update(kwargs)
            return "ok"
        
        monkeypatch.setattr(helpers, "chat", fake_chat)
        result = helpers.chat_with("gpt-4.1", "hello", system="sys", max_output_tokens=256)
        assert result == "ok"
        assert captured["msg"] == "hello"
        assert captured["model"] == "gpt-4.1"
        assert captured["codex"] is True
        assert captured["system"] == "sys"
        assert captured["max_output_tokens"] == 256
    
    def test_gpt_mini_forwards_to_chat_with_codex_false(self, monkeypatch):
        captured = {}
        
        def fake_chat(msg, model, **kwargs):
            captured["model"] = model
            captured.update(kwargs)
            return "ok"
        
        monkeypatch.setattr(helpers, "chat", fake_chat)
        helpers.chat_with("gpt-mini", "hello")
        assert captured["model"] == "gpt-4.1-mini"
        assert captured["codex"] is False
    
    def test_unknown_name_raises_key_error(self):
        with pytest.raises(KeyError):
            helpers.chat_with("not-a-model", "hello")
