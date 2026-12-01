import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest
from docx import Document

from src import dmapps, format_cli
from src.views import format_check
from src.dmapps import DmAppsError, as_values, fetch_publication_metadata
from src.formatting.definitions import load_workflow, seed_bundle, validate
from src.formatting.rule_types import RULE_TYPES
from src.formatting.runner import build_context, run_workflow
from src.i18n import TRANSLATIONS
from tests.test_formatting_csas import LAYOUT, LISTS, SEED, TEMPLATE_DIR, WORKFLOWS, needs_templates
from tests.test_formatting_rules import _rule, _workflow

URL = "https://dmapps.example/api/documents/{document_id}/publication-metadata"
PAYLOAD = {
    "document_id": 1407,
    "process_id": 512,
    "publication_number": "2026/012",
    "isbn_en": "978-0-660-77394-0",
    "isbn_fr": "978-0-660-77395-7",
    "catalog_number_en": "Fs70-6/2026-012E-PDF",
    "catalog_number_fr": "Fs70-6/2026-012F-PDF",
    "issn": "1919-5087",
    "publication_year": 2026,
    "anticipated_posting_date": "2026-06-15",
    "lead_region_en": "Pacific",
    "lead_region_fr": "Pacifique",
    "report_series": "Science Advisory Report",
    "document_type": "SAR",
    "title_en": "A Title",
    "title_fr": None,
}


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *arguments):
        return False


@pytest.fixture
def endpoint(monkeypatch):
    monkeypatch.setenv("DMAPPS_METADATA_URL", URL)
    monkeypatch.setenv("DMAPPS_API_TOKEN", "secret-token")
    requests = []

    def urlopen(request, timeout):
        requests.append((request, timeout))
        if isinstance(urlopen.answer, Exception):
            raise urlopen.answer
        return _Response(urlopen.answer)

    urlopen.answer = json.dumps(PAYLOAD).encode("utf-8")
    monkeypatch.setattr(dmapps.urllib.request, "urlopen", urlopen)
    urlopen.requests = requests
    return urlopen


def _reason(document_id):
    with pytest.raises(DmAppsError) as raised:
        fetch_publication_metadata(document_id)
    return raised.value.reason


class TestFetch:
    def test_the_request(self, endpoint):
        assert fetch_publication_metadata(" 1407 ") == PAYLOAD
        request, timeout = endpoint.requests[0]
        assert request.full_url == "https://dmapps.example/api/documents/1407/publication-metadata"
        assert request.get_header("Authorization") == "Token secret-token"
        assert timeout == dmapps.TIMEOUT_SECONDS

    def test_no_token_no_header(self, endpoint, monkeypatch):
        monkeypatch.delenv("DMAPPS_API_TOKEN")
        fetch_publication_metadata("1407")
        assert endpoint.requests[0][0].get_header("Authorization") is None

    def test_not_configured(self, monkeypatch):
        monkeypatch.delenv("DMAPPS_METADATA_URL", raising=False)
        assert not dmapps.is_configured()
        assert _reason("1407") == "not_configured"

    @pytest.mark.parametrize("document_id", ["", "abc", "12/../3", "1407?x=1", "-5", None])
    def test_only_a_number_is_sent(self, endpoint, document_id):
        assert _reason(document_id) == "bad_id"
        assert endpoint.requests == []

    def test_an_address_that_is_not_a_web_address_is_refused(self, endpoint, monkeypatch):
        monkeypatch.setenv("DMAPPS_METADATA_URL", "file:///etc/{document_id}")
        assert _reason("1407") == "not_configured"
        assert endpoint.requests == []

    def test_failures(self, endpoint):
        endpoint.answer = urllib.error.HTTPError(URL, 404, "Not Found", None, None)
        assert _reason("9") == "not_found"
        endpoint.answer = urllib.error.HTTPError(URL, 403, "Forbidden", None, None)
        assert _reason("9") == "refused"
        endpoint.answer = urllib.error.HTTPError(URL, 401, "Unauthorized", None, None)
        assert _reason("9") == "refused"
        endpoint.answer = urllib.error.HTTPError(URL, 500, "Server Error", None, None)
        assert _reason("9") == "unavailable"
        endpoint.answer = urllib.error.URLError("no route")
        assert _reason("9") == "unavailable"
        endpoint.answer = TimeoutError()
        assert _reason("9") == "unavailable"
        endpoint.answer = b"<html>Sign in</html>"
        assert _reason("9") == "unavailable"
        endpoint.answer = b"[1, 2]"
        assert _reason("9") == "unavailable"


class TestValues:
    def test_text_values_with_the_release_date_written_out(self):
        values = as_values(PAYLOAD)
        assert values["publication_number"] == "2026/012"
        assert values["publication_year"] == "2026"
        assert values["release_date_en"] == "June 2026"
        assert values["release_date_fr"] == "Juin 2026"
        assert "title_fr" not in values

    def test_a_date_that_cannot_be_read_is_left_out(self):
        values = as_values({"anticipated_posting_date": "next spring"})
        assert "release_date_en" not in values


class TestFacts:
    LAYOUT = {
        "regions": [],
        "facts": [
            {"key": "language", "method": "user_input", "input": "language"},
            {"key": "isbn_given", "method": "user_input", "input": "isbn", "or_metadata": "isbn_{language}"},
            {"key": "dm_region", "method": "metadata", "field": "lead_region_{language}"},
            {"key": "dm_number", "method": "metadata", "field": "publication_number"},
        ],
    }

    def _facts(self, inputs, metadata):
        buffer = io.BytesIO()
        Document().save(buffer)
        context = build_context(buffer.getvalue(), self.LAYOUT, inputs=inputs, metadata=metadata)
        return {key: fact.value if fact.found else None for key, fact in context.facts.items()}

    def test_fields_follow_the_document_language(self):
        facts = self._facts({"language": "fr"}, as_values(PAYLOAD))
        assert facts["isbn_given"] == "978-0-660-77395-7"
        assert facts["dm_region"] == "Pacifique"
        assert facts["dm_number"] == "2026/012"

    def test_what_is_typed_wins(self):
        facts = self._facts({"language": "en", "isbn": "978-1-23-456789-7"}, as_values(PAYLOAD))
        assert facts["isbn_given"] == "978-1-23-456789-7"

    def test_without_metadata_nothing_is_found(self):
        facts = self._facts({"language": "en"}, None)
        assert facts["isbn_given"] is None
        assert facts["dm_region"] is None


class TestSeed:
    def test_the_document_id_is_asked_for_only_when_dm_apps_is_set_up(self):
        for slug in ("csas_pre_translation", "csas_final"):
            body = WORKFLOWS[slug]
            assert body["options"]["metadata_source"] == "dmapps"
            item = next(item for item in body["inputs"] if item["key"] == "document_id")
            assert item["needs"] == "dmapps"
        assert "inputs" not in WORKFLOWS["csas_regional_copyedit"]

    def test_the_seed_validates(self, tmp_path):
        db_path = str(tmp_path / "csas.db")
        assert validate("publication_type", LAYOUT) == []
        seed_bundle(db_path, SEED)
        for slug in WORKFLOWS:
            definition, _, lists = load_workflow(db_path, slug)
            assert validate("workflow", definition, known_rule_types=set(RULE_TYPES), known_lists=set(lists)) == []

    def test_page_messages_exist(self):
        for status in ("ok", "not_found", "bad_id", "refused", "unavailable", "not_configured"):
            for language in ("en", "fr"):
                assert "{document_id}" in TRANSLATIONS[language][f"format.metadata_{status}"]

    def test_the_token_is_never_in_a_seed_or_the_template_file(self):
        root = Path(__file__).resolve().parent.parent
        assert "DMAPPS_API_TOKEN=\n" in (root / ".env.template").read_text(encoding="utf-8").replace("\r\n", "\n")
        assert "token" not in json.dumps(SEED).casefold()


def _statuses(tmp_path, slug, docx_bytes, **options):
    db_path = str(tmp_path / "csas.db")
    seed_bundle(db_path, SEED)
    definition, layout, lists = load_workflow(db_path, slug)
    checked, outcomes, context = run_workflow(definition, layout, docx_bytes, lists=lists, **options)
    return {outcome.rule["key"].split(".")[-1]: outcome.status for outcome in outcomes}, context


@needs_templates
class TestOnTheTemplate:
    def _template(self, language="eng"):
        return (TEMPLATE_DIR / f"SAR-AS2026-{language}.docx").read_bytes()

    def test_the_placeholders_are_filled_from_dm_apps(self, tmp_path):
        statuses, context = _statuses(
            tmp_path, "csas_final", self._template(), metadata=as_values(PAYLOAD), stage_keys=["metadata"],
        )
        for key in ("md_cover_number", "md_release_date", "md_isbn", "md_catalogue", "md_citation_number"):
            assert statuses[key] == "fixed", key
        assert context.facts["report_number"].value == "2026/012"
        assert context.facts["release_date"].value == "June 2026"
        assert context.facts["isbn"].value == "978-0-660-77394-0"
        assert context.facts["catalogue_number"].value == "Fs70-6/2026-012E-PDF"
        for key in ("md_dm_number", "md_dm_isbn", "md_dm_catalogue"):
            assert statuses[key] == "pass", key
        # The template's region is a placeholder, which is not the lead region.
        assert statuses["md_dm_region"] == "problem"

    def test_the_french_document_gets_the_french_values(self, tmp_path):
        _, context = _statuses(
            tmp_path, "csas_final", self._template("fra"), metadata=as_values(PAYLOAD), stage_keys=["metadata"],
        )
        assert context.facts["isbn"].value == "978-0-660-77395-7"
        assert context.facts["catalogue_number"].value == "Fs70-6/2026-012F-PDF"
        assert context.facts["release_date"].value == "Juin 2026"

    def test_a_typed_value_wins_and_the_difference_is_reported(self, tmp_path):
        statuses, context = _statuses(
            tmp_path, "csas_final", self._template(), metadata=as_values(PAYLOAD),
            inputs={"report_number": "2026/099"}, stage_keys=["metadata"],
        )
        assert context.facts["report_number"].value == "2026/099"
        assert statuses["md_dm_number"] == "problem"

    def test_without_dm_apps_the_checks_are_left_out(self, tmp_path):
        statuses, context = _statuses(tmp_path, "csas_final", self._template(), stage_keys=["metadata"])
        assert not [key for key in statuses if key.startswith("md_dm_")]
        assert context.facts["report_number"].value == "2026/nnn"
        statuses, _ = _statuses(tmp_path, "csas_pre_translation", self._template(), stage_keys=["cover"])
        assert "pt_lead_region_dm" not in statuses
        assert statuses["pt_lead_region"] == "manual"

    def test_the_lead_region_is_compared_before_translation(self, tmp_path):
        metadata = dict(as_values(PAYLOAD), lead_region_en="Name of the Region")
        statuses, _ = _statuses(tmp_path, "csas_pre_translation", self._template(), metadata=metadata, stage_keys=["cover"])
        assert statuses["pt_lead_region_dm"] == "pass"
        assert "pt_lead_region" not in statuses


class TestCommandLine:
    LAYOUT = {"regions": [], "facts": [{"key": "dm_number", "method": "metadata", "field": "publication_number"}]}

    def _run(self, monkeypatch, tmp_path, inputs, options, payload=None):
        rule = _rule("a", "value_is", {"value": "dm_number", "equals": "2026/012", "when_missing": "problem"})
        body = dict(_workflow([rule]), options=options)
        bundle = {
            "workflows": [{"slug": "test", "publication_type": "plain", "body": body}],
            "publication_types": [{"slug": "plain", "body": self.LAYOUT}], "reference_lists": [],
        }
        (tmp_path / "bundle.json").write_text(json.dumps(bundle), encoding="utf-8")
        Document().save(str(tmp_path / "in.docx"))
        arguments = [
            tmp_path / "in.docx", "--workflow", "test", "--bundle", tmp_path / "bundle.json",
            "--db", tmp_path / "none.db", "--results-out", tmp_path / "results.json",
            "--report-out", tmp_path / "report.txt", "--inputs", json.dumps(inputs),
        ]
        if payload is not None:
            (tmp_path / "metadata.json").write_text(json.dumps(payload), encoding="utf-8")
            arguments += ["--metadata", tmp_path / "metadata.json"]
        monkeypatch.setattr(sys, "argv", ["format_cli"] + [str(argument) for argument in arguments])
        monkeypatch.setattr(format_cli, "configure_logging", lambda: None)
        format_cli.main()
        results = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
        return results["records"][0]["status"], results["metadata"]

    def test_a_document_id_fills_the_metadata(self, endpoint, monkeypatch, tmp_path):
        status, looked_up = self._run(monkeypatch, tmp_path, {"document_id": "1407"}, {"metadata_source": "dmapps"})
        assert status == "pass"
        assert looked_up == {"status": "ok", "document_id": "1407"}

    def test_a_failed_lookup_does_not_stop_the_run(self, endpoint, monkeypatch, tmp_path):
        endpoint.answer = urllib.error.URLError("no route")
        status, looked_up = self._run(monkeypatch, tmp_path, {"document_id": "1407"}, {"metadata_source": "dmapps"})
        assert status == "problem"
        assert looked_up == {"status": "unavailable", "document_id": "1407"}

    def test_an_answer_from_the_page_is_used_without_a_call(self, endpoint, monkeypatch, tmp_path):
        status, looked_up = self._run(
            monkeypatch, tmp_path, {"document_id": "1407"}, {"metadata_source": "dmapps"}, payload=PAYLOAD,
        )
        assert status == "pass"
        assert looked_up == {"status": "ok", "document_id": "1407"}
        assert endpoint.requests == []

    def test_nothing_is_looked_up_without_an_id_or_for_another_workflow(self, endpoint, monkeypatch, tmp_path):
        assert self._run(monkeypatch, tmp_path, {}, {"metadata_source": "dmapps"})[1] is None
        assert self._run(monkeypatch, tmp_path, {"document_id": "1407"}, {})[1] is None
        assert endpoint.requests == []


class TestPageCache:
    WORKFLOW = format_check.OfferedWorkflow("test", {"options": {"metadata_source": "dmapps"}}, {}, {}, 1)

    @pytest.fixture(autouse=True)
    def empty_cache(self):
        format_check._publication_metadata.clear()
        yield
        format_check._publication_metadata.clear()

    def test_the_same_document_id_is_asked_once(self, endpoint):
        assert format_check._cached_metadata(self.WORKFLOW, {"document_id": "1407"}) == PAYLOAD
        assert format_check._cached_metadata(self.WORKFLOW, {"document_id": " 1407 "}) == PAYLOAD
        assert len(endpoint.requests) == 1

    def test_a_failure_is_not_kept(self, endpoint):
        endpoint.answer = urllib.error.URLError("no route")
        assert format_check._cached_metadata(self.WORKFLOW, {"document_id": "1407"}) is None
        endpoint.answer = json.dumps(PAYLOAD).encode("utf-8")
        assert format_check._cached_metadata(self.WORKFLOW, {"document_id": "1407"}) == PAYLOAD
        assert len(endpoint.requests) == 2

    def test_nothing_is_asked_for_another_workflow(self, endpoint):
        other = self.WORKFLOW._replace(definition={})
        assert format_check._cached_metadata(other, {"document_id": "1407"}) is None
        assert endpoint.requests == []
