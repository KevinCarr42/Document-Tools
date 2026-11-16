import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from docx import Document

from scripts.seed_prompts import FORMAT_PROMPT_SEED
from src import format_cli, helpers
from src.formatting.ai import MAX_PART_CHARS, REPLY_FORMAT, build_message, make_asker, parse_reply
from src.formatting.creating import RULE_STARTS
from src.formatting.definitions import seed_bundle, validate
from src.formatting.rule_types import RULE_TYPES
from src.formatting.runner import run_workflow
from src.helpers import MODEL_TASKS, TASK_DEFAULTS
from src.i18n import TRANSLATIONS
from src.repositories import APP_SETTING_DEFAULTS, PromptRepository
from src.views.format_check import has_ai_items
from tests.test_formatting_csas import _save
from tests.test_formatting_rules import _rule, _workflow

ROOT = Path(__file__).resolve().parent.parent
SEEDS = {
    name: json.loads((ROOT / "data" / "format_seeds" / f"{name}.json").read_text(encoding="utf-8"))
    for name in ("secondary", "csas")
}
LAYOUT = {
    "regions": [
        {"key": "whole_document", "label": {"en": "Whole document", "fr": "Document entier"}, "method": "whole_document"},
        {"key": "appendix", "label": {"en": "Appendix", "fr": "Annexe"}, "method": "between_headings", "heading": ["APPENDIX"]},
    ],
    "facts": [
        {"key": "title", "method": "pattern", "pattern": "^Title: (.+)$"},
        {"key": "language", "method": "user_input", "input": "language"},
    ],
}
OK = '{"verdict": "ok", "findings": []}'
ISSUE = json.dumps({"verdict": "issue", "findings": [
    {"quote": "assessment of Cod", "en": "\"assessment\" should be capitalised.", "fr": "« assessment » doit prendre la majuscule."},
]})


def _document(title="Title: Stock assessment of Cod"):
    document = Document()
    document.add_paragraph(title)
    document.add_paragraph("Jane Doe and John Smith")
    return _save(document)


def _ai_rule(**settings):
    values = {"prompt": "format_title_case", "question": "The title is in title case.", "values": ["title"]}
    values.update(settings)
    return _rule("a", "ai_check", values, mode="ai")


def _run(reply, rule=None, docx_bytes=None, **options):
    asked = []

    def ask(prompt_name, message):
        asked.append((prompt_name, message))
        return reply

    _, outcomes, _ = run_workflow(_workflow([rule or _ai_rule()]), LAYOUT, docx_bytes or _document(), ai=ask, **options)
    return outcomes[0], asked


class TestReply:
    def test_ok(self):
        assert parse_reply(OK) == ("ok", [])

    def test_findings_in_both_languages(self):
        verdict, findings = parse_reply("```json\n" + ISSUE + "\n```")
        assert verdict == "issue"
        assert findings == [("assessment of Cod", {
            "en": "\"assessment\" should be capitalised.", "fr": "« assessment » doit prendre la majuscule.",
        })]

    def test_one_language_is_used_for_both(self):
        _, findings = parse_reply('{"verdict": "unsure", "findings": [{"en": "All capitals."}]}')
        assert findings == [(None, {"en": "All capitals.", "fr": "All capitals."})]

    @pytest.mark.parametrize("reply", [
        "", None, "The title looks fine.", "{not json}", '{"verdict": "maybe"}', '["ok"]', '{"findings": []}',
    ])
    def test_anything_else_is_unreadable(self, reply):
        assert parse_reply(reply) == (None, [])

    def test_findings_that_are_not_objects_are_dropped(self):
        assert parse_reply('{"verdict": "issue", "findings": ["wrong", {"quote": "x"}]}') == ("issue", [])


class TestMessage:
    def test_parts_are_labelled(self):
        message = build_message("The title is in title case.", "en", [("title", "A Title"), ("Cover page", "Line 1\nLine 2")])
        assert message == (
            "DOCUMENT LANGUAGE: en\nREQUIREMENT: The title is in title case.\n"
            "\n--- title ---\nA Title\n\n--- Cover page ---\nLine 1\nLine 2"
        )

    def test_long_parts_are_cut(self):
        message = build_message("", "fr", [("Page", "x" * (MAX_PART_CHARS + 500))])
        assert "REQUIREMENT" not in message
        assert message.endswith("x\n[cut]")
        assert len(message) < MAX_PART_CHARS + 100


class TestAiCheck:
    def test_what_is_sent(self):
        outcome, asked = _run(OK, _ai_rule(regions=["whole_document"]), inputs={"language": "fr"})
        assert outcome.status == "pass"
        prompt_name, message = asked[0]
        assert prompt_name == "format_title_case"
        assert message.startswith("DOCUMENT LANGUAGE: fr\nREQUIREMENT: The title is in title case.")
        assert "--- title ---\nStock assessment of Cod" in message
        assert "--- Whole document ---\nTitle: Stock assessment of Cod\nJane Doe and John Smith" in message

    def test_what_the_model_finds_is_something_to_check(self):
        outcome, _ = _run(ISSUE)
        assert outcome.status == "check_this"
        finding = outcome.findings[0]
        assert finding.message == "formatting.ai_finding"
        assert finding.excerpt == "assessment of Cod"
        assert finding.params["note"]["fr"].startswith("« assessment »")

    def test_severity_cannot_make_it_a_problem(self):
        outcome, _ = _run(ISSUE, dict(_ai_rule(), severity="problem"))
        assert outcome.status == "check_this"

    def test_unreadable_and_unsure_answers(self):
        outcome, _ = _run("I think it is fine.")
        assert (outcome.status, outcome.findings[0].message) == ("check_this", "formatting.ai_unreadable")
        outcome, _ = _run('{"verdict": "unsure", "findings": []}')
        assert (outcome.status, outcome.findings[0].message) == ("check_this", "formatting.ai_unsure")

    def test_nothing_is_asked_when_nothing_is_found(self):
        outcome, asked = _run(OK, _ai_rule(values=["title"], regions=["appendix"]), _document("No title here"))
        assert asked == []
        assert (outcome.status, outcome.findings[0].message) == ("check_this", "formatting.ai_nothing_to_send")

    def test_a_failed_call_is_reported_not_raised(self):
        def ask(prompt_name, message):
            raise RuntimeError("no network")

        _, outcomes, _ = run_workflow(_workflow([_ai_rule()]), LAYOUT, _document(), ai=ask)
        assert outcomes[0].status == "skipped"
        assert outcomes[0].findings[0].message == "formatting.rule_failed"

    def test_with_the_model_off_it_is_ticked_by_hand(self):
        _, outcomes, _ = run_workflow(_workflow([_ai_rule()]), LAYOUT, _document())
        assert outcomes[0].status == "manual"
        assert outcomes[0].findings == []

    def test_validation(self):
        assert validate("workflow", _workflow([_ai_rule()]), known_rule_types=set(RULE_TYPES)) == []
        incomplete = _workflow([_rule("a", "ai_check", {"prompt": "format_title_case"}, mode="ai")])
        assert validate("workflow", incomplete, known_rule_types=set(RULE_TYPES)) != []
        wrong_mode = _workflow([_rule("a", "ai_check", _ai_rule()["settings"], mode="check")])
        assert validate("workflow", wrong_mode, known_rule_types=set(RULE_TYPES)) != []


def _fake_client(reply):
    def create(**kwargs):
        create.calls.append(kwargs)
        usage = SimpleNamespace(
            input_tokens=200, output_tokens=20, prompt_tokens=200, completion_tokens=20,
            input_tokens_details=None, output_tokens_details=None,
            prompt_tokens_details=None, completion_tokens_details=None,
        )
        choice = SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=reply))
        return SimpleNamespace(usage=usage, status="completed", output_text=reply, choices=[choice])

    create.calls = []
    completions = SimpleNamespace(create=create)
    return SimpleNamespace(responses=SimpleNamespace(create=create), chat=SimpleNamespace(completions=completions)), create


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "ai.db")
    prompts = PromptRepository(path)
    for name, body in FORMAT_PROMPT_SEED:
        prompts.save_version(name, body, author="seed", category="format")
    return path


class TestModelCalls:
    def test_the_prompt_is_the_system_message(self, db_path, monkeypatch):
        client, create = _fake_client(OK)
        monkeypatch.setattr(helpers, "get_azure_client", lambda: client)
        assert make_asker(db_path)("format_title_case", "DOCUMENT LANGUAGE: en") == OK
        sent = json.dumps(create.calls[0], default=str)
        assert "You check the capitalisation of titles" in sent
        assert "DOCUMENT LANGUAGE: en" in sent

    def test_a_missing_prompt_is_an_error(self, db_path):
        with pytest.raises(ValueError):
            make_asker(db_path)("format_not_there", "x")

    def _cli(self, monkeypatch, tmp_path, db_path, extra):
        bundle = {
            "workflows": [{"slug": "test", "publication_type": "plain", "body": _workflow([_ai_rule()])}],
            "publication_types": [{"slug": "plain", "body": LAYOUT}], "reference_lists": [],
        }
        (tmp_path / "bundle.json").write_text(json.dumps(bundle), encoding="utf-8")
        (tmp_path / "in.docx").write_bytes(_document())
        arguments = [
            tmp_path / "in.docx", "--workflow", "test", "--bundle", tmp_path / "bundle.json", "--db", db_path,
            "--results-out", tmp_path / "results.json", "--report-out", tmp_path / "report.txt",
        ] + extra
        monkeypatch.setattr(sys, "argv", ["format_cli"] + [str(argument) for argument in arguments])
        monkeypatch.setattr(format_cli, "configure_logging", lambda: None)
        format_cli.main()
        return json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))["records"][0]

    def _runs(self, db_path):
        with sqlite3.connect(db_path) as connection:
            return connection.execute("SELECT task, calls, usage_id, status FROM runs").fetchall()

    def test_a_run_with_ai_is_recorded_with_its_cost(self, db_path, monkeypatch, tmp_path):
        client, create = _fake_client(ISSUE)
        monkeypatch.setattr(helpers, "get_azure_client", lambda: client)
        record = self._cli(monkeypatch, tmp_path, db_path, ["--ai", "--usage-id", "abc"])
        assert record["status"] == "check_this"
        assert len(create.calls) == 1
        assert self._runs(db_path) == [("format", 1, "abc", "ok")]

    def test_without_the_flag_nothing_is_sent_or_recorded(self, db_path, monkeypatch, tmp_path):
        client, create = _fake_client(OK)
        monkeypatch.setattr(helpers, "get_azure_client", lambda: client)
        record = self._cli(monkeypatch, tmp_path, db_path, [])
        assert record["status"] == "manual"
        assert create.calls == []
        assert self._runs(db_path) == []


class TestSetup:
    def test_format_is_a_model_task(self):
        assert "format" in MODEL_TASKS
        assert TASK_DEFAULTS["format"]["default_mode"] in ("fast", "high")
        for language in ("en", "fr"):
            assert "settings.models.task.format" in TRANSLATIONS[language]
            assert "cost.task.format" in TRANSLATIONS[language]

    def test_the_author_app_does_not_use_ai_unless_switched_on(self):
        assert APP_SETTING_DEFAULTS["author_ai_checks"] == "no"

    def test_every_prompt_ends_with_the_reply_format(self):
        assert [name for name, _ in FORMAT_PROMPT_SEED] == ["format_title_case", "format_author_format", "format_addresses"]
        for _, body in FORMAT_PROMPT_SEED:
            assert body.endswith(REPLY_FORMAT)

    def test_ai_check_is_offered(self):
        assert RULE_STARTS["ai"] == ["ai_check"]

    def test_has_ai_items(self):
        definition = _workflow([_ai_rule()])
        assert has_ai_items(definition, ["main"])
        assert not has_ai_items(definition, [])
        assert not has_ai_items(_workflow([dict(_ai_rule(), off=True)]), ["main"])
        assert not has_ai_items(_workflow([_rule("a", "manual", mode="manual")]), ["main"])


class TestSeeds:
    def _ai_rules(self, name):
        return {
            rule["key"]: rule
            for workflow in SEEDS[name]["workflows"] for stage in workflow["body"]["stages"] for rule in stage["rules"]
            if rule["type"] == "ai_check"
        }

    def test_the_ai_items(self):
        assert set(self._ai_rules("secondary")) == {"cover_one_address", "title_page_addresses", "title_page_issuing_first"}
        assert set(self._ai_rules("csas")) == {
            "rc_title_case", "rc_citation_case", "rc_author_commas", "rc_author_and",
            "rc_address_markers", "rc_citation_authors", "rc_citation_order",
        }

    @pytest.mark.parametrize("name", ["secondary", "csas"])
    def test_they_name_seeded_prompts_and_known_parts(self, name):
        layout = SEEDS[name]["publication_types"][0]["body"]
        regions = {region["key"] for region in layout["regions"]}
        facts = {fact["key"] for fact in layout["facts"]}
        prompts = {prompt_name for prompt_name, _ in FORMAT_PROMPT_SEED}
        for key, rule in self._ai_rules(name).items():
            settings = rule["settings"]
            assert rule["mode"] == "ai", key
            assert settings["prompt"] in prompts, key
            assert settings["question"].strip(), key
            assert set(settings.get("regions") or []) <= regions, key
            assert set(settings.get("values") or []) <= facts, key
            assert settings.get("regions") or settings.get("values"), key

    @pytest.mark.parametrize("name", ["secondary", "csas"])
    def test_the_seed_still_loads(self, name, tmp_path):
        assert seed_bundle(str(tmp_path / "seed.db"), SEEDS[name])
