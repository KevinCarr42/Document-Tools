import json
from pathlib import Path
from types import SimpleNamespace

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
    
    def test_content_filter_message_includes_flagged_categories(self, fake_openai):
        completion = FakeCompletion(finish_reason="content_filter")
        completion.choices[0].content_filter_results = {
            "violence": {"filtered": True, "severity": "high"},
            "hate": {"filtered": False, "severity": "safe"},
        }
        fake_openai.chat.completions.next_response = completion
        with pytest.raises(helpers.LLMTruncatedError) as excinfo:
            chat("hello", model="m")
        assert "violence=high" in str(excinfo.value)


class TestContentFilterDetail:
    def test_lists_only_flagged_categories_sorted(self):
        results = {
            "violence": {"filtered": True, "severity": "high"},
            "hate": {"filtered": False, "severity": "safe"},
            "self_harm": {"filtered": True, "severity": "medium"},
        }
        assert helpers._format_filter_results(results) == "self_harm=medium, violence=high"
    
    def test_empty_or_none_yields_empty_string(self):
        assert helpers._format_filter_results(None) == ""
        assert helpers._format_filter_results({}) == ""
    
    def test_badrequest_detail_and_code_from_body(self):
        class FakeBadRequest:
            body = {
                "error": {
                    "code": "content_filter",
                    "innererror": {
                        "content_filter_result": {
                            "sexual": {"filtered": True, "severity": "high"},
                        }
                    },
                }
            }
        
        error = FakeBadRequest()
        assert helpers._is_content_filter_error(error) is True
        assert helpers._badrequest_filter_detail(error) == "sexual=high"
    
    def test_deep_scan_finds_nested_categories(self):
        payload = {"output": [{"content_filter_results": {"self_harm": {"filtered": True, "severity": "medium"}}}]}
        assert helpers._deep_filter_detail(payload) == "self_harm=medium"
    
    def test_responses_block_deep_scans_and_dumps_payload(self, fake_openai, monkeypatch, tmp_path):
        # The Responses API path: categories are only reachable by deep-scanning
        # the serialized payload, and the raw response is saved for inspection.
        monkeypatch.setattr(helpers, "_DUMP_DIR", tmp_path)
        
        class RichResponse:
            status = "incomplete"
            incomplete_details = FakeIncompleteDetails("content_filter")
            
            def model_dump(self):
                return {
                    "status": "incomplete",
                    "output": [{"content_filter_results": {"self_harm": {"filtered": True, "severity": "medium"}}}],
                }
        
        fake_openai.responses.next_response = RichResponse()
        with pytest.raises(helpers.LLMTruncatedError) as excinfo:
            chat("trigger text", model="m", codex=True)
        
        message = str(excinfo.value)
        assert "self_harm=medium" in message
        assert "saved to" in message
        dumps = list(tmp_path.glob("content_filter_*.json"))
        assert len(dumps) == 1
        saved = json.loads(dumps[0].read_text(encoding="utf-8"))
        assert saved["input"] == "trigger text"
        assert saved["flagged_categories"] == "self_harm=medium"


class TestChatWith:
    # chat_with is the public entry point for named models; the registry maps
    # each name to its (model, codex) tuple. Pin the default model so the
    # registry cannot silently redirect callers.
    def test_default_model_forwards_to_chat_with_codex_true(self, monkeypatch):
        captured = {}

        def fake_chat(msg, model, **kwargs):
            captured["msg"] = msg
            captured["model"] = model
            captured.update(kwargs)
            return "ok"

        monkeypatch.setattr(helpers, "chat", fake_chat)
        result = helpers.chat_with("gpt-6-luna-low", "hello", system="sys", max_output_tokens=256)
        assert result == "ok"
        assert captured["msg"] == "hello"
        assert captured["model"] == helpers.MODELS["gpt-6-luna-low"]["model"]
        assert captured["codex"] is True
        assert captured["reasoning_effort"] == "low"
        assert captured["system"] == "sys"
        assert captured["max_output_tokens"] == 256

    def test_every_tier_maps_to_a_registry_entry(self):
        tiers = {config["tier"] for config in helpers.MODELS.values()}
        assert set(helpers.TIERS) <= tiers
        assert helpers.MODELS[helpers.DEFAULT_MODEL]["tier"] == "MINI"
    
    def test_task_defaults_are_registry_entries(self):
        for task in helpers.MODEL_TASKS:
            defaults = helpers.TASK_DEFAULTS[task]
            assert defaults["fast_model"] in helpers.MODELS
            assert defaults["high_model"] in helpers.MODELS
            assert defaults["default_mode"] in helpers.MODEL_MODES
    
    def test_task_model_defaults_until_assigned(self, tmp_path):
        from src.repositories import ModelAssignmentRepository
        
        db_path = str(tmp_path / "models.db")
        assert helpers.task_model("summary", db_path) == "gpt-6-astra-medium"
        assert helpers.task_model("summary", db_path, mode="fast") == "gpt-6.1-sol-low"
        assignments = ModelAssignmentRepository(db_path)
        assignments.set("summary", "gpt-6.1-terra-low", "gpt-6.1-sol-medium")
        assignments.set("summary", "gpt-6.1-sol-low", "gpt-6-astra-medium", "high")
        assert helpers.task_model("summary", db_path) == "gpt-6-astra-medium"
        assert helpers.task_model("summary", db_path, mode="fast") == "gpt-6.1-sol-low"
        # A stored model that has since left the registry falls back to the task default.
        assignments.set("summary", "retired-model", "gpt-6-astra-medium", "fast")
        assert helpers.task_model("summary", db_path) == "gpt-6.1-sol-low"
    
    def test_single_model_assignments_migrate_to_both_modes(self, tmp_path):
        import sqlite3
        
        from src.repositories import ModelAssignmentRepository
        
        db_path = str(tmp_path / "old.db")
        conn = sqlite3.connect(db_path)
        conn.execute(
            "CREATE TABLE model_assignments (task TEXT PRIMARY KEY, model_name TEXT NOT NULL, "
            "updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        conn.execute("INSERT INTO model_assignments (task, model_name) VALUES ('summary', 'gpt-6.1-terra-low')")
        conn.commit()
        conn.close()
        assert ModelAssignmentRepository(db_path).get("summary") == {
            "fast_model": "gpt-6.1-terra-low", "high_model": "gpt-6.1-terra-low", "default_mode": "fast",
        }
    
    def test_unknown_name_raises_key_error(self):
        with pytest.raises(KeyError):
            helpers.chat_with("not-a-model", "hello")

    def test_sol_low_and_medium_share_one_deployment(self, monkeypatch):
        captured = []

        def fake_chat(msg, model, **kwargs):
            captured.append((model, kwargs["codex"], kwargs["reasoning_effort"]))
            return "ok"

        monkeypatch.setattr(helpers, "chat", fake_chat)
        helpers.chat_with("gpt-6.1-sol-low", "hello")
        helpers.chat_with("gpt-6.1-sol-medium", "hello")
        assert captured[0][0] == captured[1][0]
        assert captured[0][1:] == (True, "low")
        assert captured[1][1:] == (True, "medium")


class TestReasoningEffort:
    def test_responses_path_sends_reasoning_block(self, fake_openai):
        chat("hi", model="m", codex=True, reasoning_effort="medium")
        assert fake_openai.responses.calls[0]["reasoning"] == {"effort": "medium"}

    def test_responses_path_omits_reasoning_when_unset(self, fake_openai):
        chat("hi", model="m", codex=True)
        assert "reasoning" not in fake_openai.responses.calls[0]

    def test_chat_path_sends_reasoning_effort(self, fake_openai):
        chat("hi", model="m", codex=False, reasoning_effort="low")
        assert fake_openai.chat.completions.calls[0]["reasoning_effort"] == "low"


class FakeUsage:
    input_tokens = 1200
    output_tokens = 300
    input_tokens_details = SimpleNamespace(cached_tokens=1000)
    output_tokens_details = SimpleNamespace(reasoning_tokens=120)


def _read_log(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class TestUsageLog:
    def test_disabled_without_env_setting(self, fake_openai, tmp_path, monkeypatch):
        monkeypatch.setattr(helpers, "_DUMP_DIR", tmp_path / "logs")
        chat("hi", model="m", codex=True)
        assert not (tmp_path / "logs").exists()

    def test_records_tokens_context_and_run_label(self, fake_openai, tmp_path, monkeypatch):
        log_path = tmp_path / "usage.jsonl"
        monkeypatch.setenv("LLM_USAGE_LOG", str(log_path))
        monkeypatch.setenv("LLM_LOG_RUN", "M4_A_doc07_r1")
        response = FakeResponse("answer")
        response.usage = FakeUsage()
        response.model = "gpt-6.1-sol-2026-10-01"
        fake_openai.responses.next_response = response

        with helpers.llm_log_context(document="abc123", step="prompt", chunk=2):
            chat("hi", model="sol-deployment", codex=True, reasoning_effort="medium")

        [entry] = _read_log(log_path)
        assert entry["run"] == "M4_A_doc07_r1"
        assert entry["document"] == "abc123"
        assert entry["step"] == "prompt"
        assert entry["chunk"] == 2
        assert entry["deployment"] == "sol-deployment"
        assert entry["response_model"] == "gpt-6.1-sol-2026-10-01"
        assert entry["reasoning_effort"] == "medium"
        assert entry["status"] == "ok"
        assert entry["input_tokens"] == 1200
        assert entry["cached_input_tokens"] == 1000
        assert entry["output_tokens"] == 300
        assert entry["reasoning_tokens"] == 120
        assert entry["latency_seconds"] >= 0

    def test_context_is_dropped_after_block(self, fake_openai, tmp_path, monkeypatch):
        log_path = tmp_path / "usage.jsonl"
        monkeypatch.setenv("LLM_USAGE_LOG", str(log_path))
        with helpers.llm_log_context(chunk=3):
            pass
        chat("hi", model="m", codex=True)
        [entry] = _read_log(log_path)
        assert "chunk" not in entry

    def test_truncation_is_logged_before_raising(self, fake_openai, tmp_path, monkeypatch):
        log_path = tmp_path / "usage.jsonl"
        monkeypatch.setenv("LLM_USAGE_LOG", str(log_path))
        fake_openai.responses.next_response = FakeResponse(
            status="incomplete", incomplete_reason="max_output_tokens",
        )
        with pytest.raises(helpers.LLMTruncatedError):
            chat("hi", model="m", codex=True)
        [entry] = _read_log(log_path)
        assert entry["status"] == "max_output_tokens"

    def test_parse_failure_event(self, tmp_path, monkeypatch):
        log_path = tmp_path / "usage.jsonl"
        monkeypatch.setenv("LLM_USAGE_LOG", str(log_path))
        helpers.log_llm_event("parse_failure", iteration=2)
        [entry] = _read_log(log_path)
        assert entry["status"] == "parse_failure"
        assert entry["iteration"] == 2


class TestCost:
    def test_call_cost_prices_uncached_cached_and_output_at_billed_rate(self):
        counts = {"input_tokens": 1_000_000, "cached_input_tokens": 400_000, "output_tokens": 100_000}
        expected = (600_000 * 1.42 + 400_000 * 0.07 + 100_000 * 7.08) / 1_000_000 * helpers.BILLED_PRICE_FACTOR
        assert helpers.call_cost("gpt-6.1-terra-low", counts) == pytest.approx(expected)

    def test_call_cost_is_zero_for_unknown_model(self):
        counts = {"input_tokens": 1000, "cached_input_tokens": 0, "output_tokens": 1000}
        assert helpers.call_cost(None, counts) == 0.0

    def test_every_model_has_prices(self):
        for config in helpers.MODELS.values():
            assert len(config["prices"]) == 3

    def test_estimate_scales_with_words(self):
        small = helpers.estimate_cost("proofread", "gpt-6.1-terra-low", 1000)
        large = helpers.estimate_cost("proofread", "gpt-6.1-terra-low", 10_000)
        assert large == pytest.approx(10 * small)

    def test_estimate_matches_measured_terra_rate(self):
        # Tier 2 measured Terra at about $0.05 per 1,000 counted words at list price.
        list_cost = helpers.estimate_cost("proofread", "gpt-6.1-terra-low", 1000) / helpers.BILLED_PRICE_FACTOR
        assert 0.04 <= list_cost <= 0.07


class TestCountDocxWords:
    def _docx(self, tmp_path, body_xml):
        import zipfile
        path = tmp_path / "doc.docx"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("word/document.xml", body_xml)
        return path

    def test_joins_runs_within_a_paragraph_and_splits_paragraphs(self, tmp_path):
        body = ("<w:document><w:body>"
                "<w:p><w:r><w:t>Hel</w:t></w:r><w:r><w:t>lo world</w:t></w:r></w:p>"
                "<w:p><w:r><w:t>again</w:t></w:r></w:p>"
                "</w:body></w:document>")
        assert helpers.count_docx_words(self._docx(tmp_path, body)) == 3

    def test_non_docx_returns_none(self, tmp_path):
        path = tmp_path / "doc.docx"
        path.write_bytes(b"not a zip")
        assert helpers.count_docx_words(path) is None


class TestTrackRun:
    def _respond_with_usage(self, fake_openai):
        response = FakeResponse("answer")
        response.usage = FakeUsage()
        fake_openai.responses.next_response = response

    def test_sums_calls_into_one_run_row(self, fake_openai, tmp_path, monkeypatch):
        from src.repositories import RunRepository
        monkeypatch.delenv("LLM_USAGE_LOG", raising=False)
        self._respond_with_usage(fake_openai)
        db_path = tmp_path / "runs.db"

        with helpers.track_run("summary", db_path, model_mode="high", usage_id="abc") as totals:
            helpers.chat_with("gpt-6.1-terra-low", "hi")
            helpers.chat_with("gpt-6.1-sol-low", "hi")

        assert totals["calls"] == 2
        assert totals["input_tokens"] == 2400
        assert totals["models"] == ["gpt-6.1-terra-low", "gpt-6.1-sol-low"]
        total = RunRepository(str(db_path)).total()
        assert total.runs == 1
        assert total.users == 1
        assert total.cost_cad == pytest.approx(totals["cost_cad"])

    def test_failed_run_is_recorded_as_failed(self, fake_openai, tmp_path, monkeypatch):
        import sqlite3
        monkeypatch.delenv("LLM_USAGE_LOG", raising=False)
        self._respond_with_usage(fake_openai)
        db_path = tmp_path / "runs.db"

        with pytest.raises(RuntimeError):
            with helpers.track_run("proofread", db_path):
                helpers.chat_with("gpt-6.1-terra-low", "hi")
                raise RuntimeError("boom")

        [status] = sqlite3.connect(db_path).execute("SELECT status FROM runs").fetchone()
        assert status == "failed"

    def test_refinement_instruction_is_recorded(self, fake_openai, tmp_path, monkeypatch):
        from src.repositories import RunRepository
        monkeypatch.delenv("LLM_USAGE_LOG", raising=False)
        self._respond_with_usage(fake_openai)
        db_path = tmp_path / "runs.db"

        with helpers.track_run("refine", db_path, instruction="always use X"):
            helpers.chat_with("gpt-6.1-sol-low", "hi")

        assert RunRepository(str(db_path)).refinements()[0].instruction == "always use X"

    def test_run_without_llm_calls_is_not_recorded(self, tmp_path):
        from src.repositories import RunRepository
        db_path = tmp_path / "runs.db"
        with helpers.track_run("proofread", db_path):
            pass
        assert RunRepository(str(db_path)).total().runs == 0

    def test_calls_outside_a_run_are_not_totalled(self, fake_openai, monkeypatch):
        monkeypatch.delenv("LLM_USAGE_LOG", raising=False)
        self._respond_with_usage(fake_openai)
        helpers.chat_with("gpt-6.1-terra-low", "hi")
        assert helpers._RUN_TOTALS.get() is None


class TestPassCostFactor:
    def test_measured_passes_use_measured_shares(self):
        assert helpers.pass_cost_factor(3) == 1.0
        assert helpers.pass_cost_factor(1) == helpers.PASS_COST_FACTORS[0]

    def test_more_passes_always_cost_more_but_less_each_time(self):
        factors = [helpers.pass_cost_factor(passes) for passes in range(1, 11)]
        increments = [later - earlier for earlier, later in zip(factors, factors[1:])]
        assert all(increment > 0 for increment in increments)
        assert all(later < earlier for earlier, later in zip(increments, increments[1:]))

    def test_estimate_without_passes_is_the_three_pass_cost(self):
        assert helpers.estimate_cost("proofread", "gpt-6.1-terra-low", 5000) == pytest.approx(
            helpers.estimate_cost("proofread", "gpt-6.1-terra-low", 5000, passes=3))
