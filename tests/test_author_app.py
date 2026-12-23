import io
import json

import pytest
from docx import Document
from streamlit.testing.v1 import AppTest

from src.formatting.definitions import DefinitionRepository, seed_bundle
from src.formatting.report import (
    confirm_choices, outcomes_from_records, render_text, to_records,
)
from src.formatting.runner import build_context, run_workflow
from src.formatting.templates import derive
from src.repositories import AppSettingRepository, FormatRunRepository, TemplateRepository, WorkflowRepository
from src.subprocess_helpers import run_format
from tests.test_formatting_layout import (
    CITATION_EN, FILL_EN, LAYOUT, LISTS, ROOT, SEED, _fill, _template,
)
from tests.test_formatting_seed import AUTHOR

PAGE = str(ROOT / "author_pages" / "check.py")
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
SERIES_FACT = next(fact for fact in LAYOUT["facts"] if fact["key"] == "series")
LANGUAGE_FACT = next(fact for fact in LAYOUT["facts"] if fact["key"] == "language")


@pytest.fixture(scope="module")
def filled_bytes():
    return _fill(_template("en"), FILL_EN, CITATION_EN)


@pytest.fixture(scope="module")
def unaccented_bytes():
    return _fill(_template("en"), [*FILL_EN, ("RÉSUMÉ (required)", "RESUME", True)], CITATION_EN)


@pytest.fixture
def author_db(tmp_path, monkeypatch):
    db_path = tmp_path / "author.db"
    seed_bundle(str(db_path), SEED)
    monkeypatch.setattr("src.proofreader.DEFAULT_DB_PATH", db_path)
    return str(db_path)


def _page(language="en"):
    page = AppTest.from_file(PAGE, default_timeout=120)
    page.session_state["lang"] = language
    return page.run()


def _button(page, label):
    return next(button for button in page.button if button.label == label)


# The series and language are chosen before the check.
def _choose(page, series="tech_fish", language="en"):
    boxes = {box.label: box for box in page.selectbox}
    boxes["Series"].select(series)
    boxes["Report language"].select(language)
    return page.run()


def _text(page):
    elements = list(page.markdown) + list(page.caption) + list(page.warning) + list(page.success) + list(page.info) + list(page.error)
    return "\n".join(element.value for element in elements)


class TestConfirmedFacts:
    def test_input_overrides_a_confirmed_fact(self):
        facts = build_context(_template("en"), LAYOUT, LISTS, inputs={"series": "data_fish"}).facts
        assert (facts["series"].value, facts["series"].found) == ("data_fish", True)
        assert facts["language"].value == "en"

    def test_input_does_not_override_other_facts(self):
        facts = build_context(_template("en"), LAYOUT, LISTS, inputs={"issn": "typed"}).facts
        assert facts["issn"].value == "1488-5379"

    def test_choices_are_labelled_in_the_readers_language(self):
        english = dict(confirm_choices(SERIES_FACT, LISTS, "en"))
        french = dict(confirm_choices(SERIES_FACT, LISTS, "fr"))
        assert len(english) == 7
        assert english["tech_fish"] == "Canadian Technical Report of Fisheries and Aquatic Sciences"
        assert french["tech_fish"] == "Rapport technique canadien des sciences halieutiques et aquatiques"
        assert confirm_choices(LANGUAGE_FACT, LISTS, "fr") == [("en", "en"), ("fr", "fr")]

    def test_wrong_series_can_be_corrected(self, filled_bytes):
        _, outcomes, context = run_workflow(AUTHOR, LAYOUT, filled_bytes, lists=LISTS, inputs={"series": "data_fish"})
        statuses = {outcome.rule["key"]: outcome.status for outcome in outcomes}
        assert context.facts["series"].value == "data_fish"
        assert statuses["issn_matches_series"] == "problem"


class TestRecords:
    @pytest.fixture(scope="class")
    def outcomes(self, filled_bytes):
        return run_workflow(AUTHOR, LAYOUT, filled_bytes, lists=LISTS)[1]

    def test_round_trip(self, outcomes):
        rebuilt = outcomes_from_records(AUTHOR, to_records(outcomes))
        assert [(outcome.rule["key"], outcome.status, outcome.findings) for outcome in rebuilt] == [
            (outcome.rule["key"], outcome.status, outcome.findings) for outcome in outcomes
        ]
        assert render_text(AUTHOR, rebuilt, "fr") == render_text(AUTHOR, outcomes, "fr")

    def test_records_for_rules_no_longer_in_the_workflow_are_dropped(self, outcomes):
        records = to_records(outcomes)
        records[0]["rule"] = "removed_since"
        assert len(outcomes_from_records(AUTHOR, records)) == len(outcomes) - 1

    def test_ticked_manual_items_are_marked(self, outcomes):
        report = render_text(AUTHOR, outcomes, "en", ticked={"isbn_unique"})
        assert "[x] The ISBN does not already exist in the DFO Library Catalogue" in report
        assert "[ ] The page count in the citation matches the pagination of the report" in report


class TestRunFormat:
    def test_returns_the_document_and_results(self, author_db, filled_bytes):
        docx_bytes, results = run_format(filled_bytes, "report.docx", "secondary_author", author_db)
        assert len(results["records"]) == 62
        assert Document(io.BytesIO(docx_bytes)).paragraphs

    def test_options_reach_the_run(self, author_db, filled_bytes):
        _, results = run_format(
            filled_bytes, "report.docx", "secondary_author", author_db,
            stage_keys=["colophon_page"], apply_fixes=False, inputs={"series": "data_fish"},
        )
        assert {record["stage"] for record in results["records"]} == {"colophon_page"}
        statuses = {record["rule"]: record["status"] for record in results["records"]}
        assert statuses["issn_matches_series"] == "problem"

    def test_failure_raises(self, author_db, filled_bytes):
        with pytest.raises(RuntimeError):
            run_format(filled_bytes, "report.docx", "no_such_workflow", author_db)


class TestMaxDocumentSetting:
    def test_default_and_saved_value(self, tmp_path):
        settings = AppSettingRepository(str(tmp_path / "settings.db"))
        assert settings.max_document_mb() == 10
        settings.set("max_document_mb", 25)
        assert settings.max_document_mb() == 25

    def test_unusable_value_falls_back_to_the_default(self, tmp_path):
        settings = AppSettingRepository(str(tmp_path / "settings.db"))
        settings.set("max_document_mb", "lots")
        assert settings.max_document_mb() == 10
        settings.set("max_document_mb", 0)
        assert settings.max_document_mb() == 10


class TestAuthorPage:
    def test_the_corner_button_switches_language(self, author_db):
        page = _page("en")
        assert page.button(key="lang_toggle").label == "Français"
        page.button(key="lang_toggle").click().run()
        assert not page.exception
        assert page.session_state["lang"] == "fr"
        assert page.button(key="lang_toggle").label == "English"

    def test_no_published_checklist(self, tmp_path, monkeypatch):
        monkeypatch.setattr("src.proofreader.DEFAULT_DB_PATH", tmp_path / "empty.db")
        page = _page()
        assert not page.exception
        assert "No checklist is available yet" in page.info[0].value
        assert len(page.file_uploader) == 0

    def test_starts_with_only_the_checklist_and_the_upload(self, author_db):
        page = _page()
        assert not page.exception
        assert page.title[0].value == "Check your publication's formatting"
        assert page.selectbox[0].options == ["Secondary publications: author formatting checklist"]
        assert [button.label for button in page.button] == ["Français"]

    def test_language_toggle(self, author_db):
        page = _page()
        _button(page, "Français").click().run()
        assert page.title[0].value == "Vérifier la mise en forme de votre publication"
        assert page.selectbox[0].options[0].startswith("Publications secondaires")

    def test_staff_only_workflows_are_not_offered(self, author_db):
        import sqlite3
        connection = sqlite3.connect(author_db)
        connection.execute("UPDATE workflows SET audience = 'staff' WHERE slug = 'secondary_author'")
        connection.commit()
        connection.close()
        page = _page()
        assert "No checklist is available yet" in page.info[0].value

    def test_checks_a_document_and_shows_the_report(self, author_db, filled_bytes):
        page = _page()
        page.file_uploader[0].upload("report.docx", filled_bytes, DOCX_MIME).run()
        assert not page.warning
        assert "MB or smaller" not in _text(page)
        _choose(page)
        _button(page, "Check my document").click().run()
        assert not page.exception
        text = _text(page)
        assert "45 passed · 4 to check · 1 problems · 12 to confirm by hand" in text
        assert "The ISBN is not a complete, valid number" in text
        assert "978-0-660-12345-6" in text
        assert "Colophon page" in text
        confirm = {box.label: box.value for box in page.selectbox}
        assert (confirm["Series"], confirm["Report language"]) == ("tech_fish", "en")
        assert "12 item(s) to confirm by hand are in the report" in "\n".join(note.value for note in page.info)
        assert not [box for box in page.checkbox if "_tick_" in (box.key or "")]
        assert _button(page, "Check again")

    def test_report_follows_the_language(self, author_db, filled_bytes):
        page = _page("fr")
        page.file_uploader[0].upload("rapport.docx", filled_bytes, DOCX_MIME).run()
        _button(page, "Vérifier mon document").click().run()
        text = _text(page)
        assert "Page colophon" in text
        assert "L'ISBN n'est pas un numéro complet et valide" in text

    def test_chosen_sections_only(self, author_db, filled_bytes):
        page = _page()
        page.file_uploader[0].upload("report.docx", filled_bytes, DOCX_MIME).run()
        for box in page.checkbox:
            if box.key and box.key.startswith("author_stage_") and not box.key.endswith("_colophon_page"):
                box.uncheck()
        page.run()
        _button(page, "Check my document").click().run()
        stages = {record["stage"] for record in page.session_state["author_result"]["records"]}
        assert stages == {"colophon_page"}

    def test_changing_the_series_and_checking_again(self, author_db, filled_bytes):
        page = _page()
        page.file_uploader[0].upload("report.docx", filled_bytes, DOCX_MIME).run()
        _choose(page)
        _button(page, "Check my document").click().run()
        series = next(box for box in page.selectbox if box.label == "Series")
        series.select("data_fish").run()
        _button(page, "Check again").click().run()
        result = page.session_state["author_result"]
        assert page.session_state["author_inputs"]["series"] == "data_fish"
        statuses = {record["rule"]: record["status"] for record in result["records"]}
        assert statuses["issn_matches_series"] == "problem"

    def test_the_check_waits_for_the_series_and_language(self, author_db, make_docx):
        page = _page()
        page.file_uploader[0].upload("memo.docx", make_docx(["Just a memo."]), DOCX_MIME).run()
        assert "Choose what kind of document this is" in _text(page)
        assert _button(page, "Check my document").disabled
        next(box for box in page.selectbox if box.label == "Series").select("tech_fish").run()
        assert _button(page, "Check my document").disabled
        _choose(page)
        assert not _button(page, "Check my document").disabled

    def test_new_upload_clears_the_previous_result(self, author_db, filled_bytes, make_docx):
        page = _page()
        page.file_uploader[0].upload("report.docx", filled_bytes, DOCX_MIME).run()
        _button(page, "Check my document").click().run()
        page.file_uploader[0].set_value(("memo.docx", make_docx(["Just a memo."]), DOCX_MIME)).run()
        assert page.session_state["author_result"] is None
        assert page.session_state["author_name"] == "memo.docx"

    def test_run_is_recorded_without_what_was_found(self, author_db, filled_bytes):
        page = _page()
        page.file_uploader[0].upload("report.docx", filled_bytes, DOCX_MIME).run()
        _button(page, "Check my document").click().run()
        run = FormatRunRepository(author_db).recent()[0]
        assert (run.workflow_slug, run.workflow_version, run.app, run.document_name) == ("secondary_author", 1, "author", "report.docx")
        assert len(run.stages) == 8
        isbn = next(record for record in run.results["records"] if record["rule"] == "isbn_valid")
        assert isbn["status"] == "problem"
        assert isbn["findings"] == [{"message": "formatting.value_wrong_form", "params": {}, "excerpt": None}]
        assert "978-0-660-12345-6" not in json.dumps(run.results)

    def test_run_keeps_what_was_found_when_the_setting_is_on(self, author_db, filled_bytes):
        AppSettingRepository(author_db).set("author_runs_keep_findings", "yes")
        page = _page()
        page.file_uploader[0].upload("report.docx", filled_bytes, DOCX_MIME).run()
        _button(page, "Check my document").click().run()
        run = FormatRunRepository(author_db).recent()[0]
        isbn = next(record for record in run.results["records"] if record["rule"] == "isbn_valid")
        assert isbn["findings"][0]["excerpt"] == "978-0-660-12345-6"

    def test_checklist_has_no_outcome_banner(self, author_db, filled_bytes):
        page = _page()
        page.file_uploader[0].upload("report.docx", filled_bytes, DOCX_MIME).run()
        _button(page, "Check my document").click().run()
        assert not page.success
        assert "Return to author" not in _text(page)


# The author checklist corrects one thing by itself: the accents of "RÉSUMÉ".
class TestCorrectedDocument:
    def _check(self, docx_bytes, **state):
        page = _page()
        page.file_uploader[0].upload("report.docx", docx_bytes, DOCX_MIME).run()
        _choose(page)
        _button(page, "Check my document").click().run()
        assert not page.exception
        return page

    def _downloads(self, page):
        return [button.proto.label for button in page.tabs[0].get("download_button")]

    def test_a_correction_gives_a_download(self, author_db, unaccented_bytes):
        page = self._check(unaccented_bytes)
        statuses = {record["rule"]: record["status"] for record in page.session_state["author_result"]["records"]}
        assert statuses["resume_accents_fix"] == "fixed"
        assert "No changes were made" not in _text(page)
        assert self._downloads(page)[0].endswith("with comments: report_checked_with_comments.docx")
        page.toggle(key="author_with_comments").set_value(False).run()
        assert self._downloads(page)[0].endswith("corrected document: report_checked.docx")
        assert "Completed in" in _text(page)
        assert "words" in _text(page)

    def test_no_correction_is_said(self, author_db, filled_bytes):
        page = self._check(filled_bytes)
        assert "No changes were made to your document" in _text(page)
        # What was found can still be read in the document itself.
        assert "comments on what to check: report_checked_with_comments.docx" in self._downloads(page)[0]
        page.toggle(key="author_with_comments").set_value(False).run()
        assert [label for label in self._downloads(page) if ".docx" in label] == []


@pytest.fixture
def author_cleanup_db(author_db):
    seed_bundle(author_db, json.loads((ROOT / "data" / "format_seeds" / "cleanup.json").read_text(encoding="utf-8")))
    return author_db


class TestApplyTemplate:
    def _toggle(self, page):
        return next((toggle for toggle in page.toggle if toggle.label == "Apply the template's formatting"), None)

    def _add_template(self, db_path, publication_type="secondary", key="tech_fish", language="en"):
        layout = DefinitionRepository(db_path).live("publication_type", publication_type).body
        docx_bytes = (ROOT / "tests" / "fixtures" / "secondary_template_en.docx").read_bytes()
        templates = TemplateRepository(db_path)
        template_id = templates.add(
            publication_type, key, language, f"{key}.docx", docx_bytes, derive(docx_bytes, layout), "user",
        )
        templates.set_active(template_id, True)

    def _uploaded(self, docx_bytes):
        page = _page()
        page.file_uploader[0].upload("report.docx", docx_bytes, DOCX_MIME).run()
        return page

    def test_the_clean_up_is_not_a_checklist(self, author_cleanup_db):
        assert _page().selectbox(key="author_workflow").options == [
            "Secondary publications: author formatting checklist",
        ]

    def test_secondary_starts_off_and_asks_for_a_template(self, author_cleanup_db, filled_bytes):
        self._add_template(author_cleanup_db)
        page = self._uploaded(filled_bytes)
        _choose(page)
        assert self._toggle(page).value is False
        self._toggle(page).set_value(True).run()
        assert _button(page, "Check my document").disabled
        box = next(box for box in page.selectbox if box.label == "Template to apply")
        assert len(box.options) == 1
        box.select("secondary/tech_fish").run()
        _button(page, "Check my document").click().run()
        assert not page.exception
        ran = {record["rule"]: record["status"] for record in page.session_state["author_result"]["records"]}
        assert ran["cleanup/template_styles_pass"] in ("fixed", "pass")
        assert "cleanup/tidy_text_pass" in ran
        assert "cleanup/localize_pass" not in ran and "cleanup/hand_set_pass" not in ran
        run = FormatRunRepository(author_cleanup_db).recent()[0]
        assert (run.app, run.parts) == ("author", [["cleanup", 1], ["secondary_author", 1]])

    def test_only_templates_in_the_documents_language_are_offered(self, author_cleanup_db, filled_bytes):
        self._add_template(author_cleanup_db, language="fr")
        page = self._uploaded(filled_bytes)
        _choose(page)
        assert self._toggle(page).disabled
        assert "No template is in use" in _text(page)

    def test_csas_starts_on_with_the_template_of_the_document_type(self, author_cleanup_db, filled_bytes):
        csas = json.loads((ROOT / "data" / "format_seeds" / "csas.json").read_text(encoding="utf-8"))
        seed_bundle(author_cleanup_db, csas)
        self._add_template(author_cleanup_db, "csas", "sar")
        page = _page()
        page.selectbox(key="author_workflow").select("csas_regional_copyedit").run()
        page.file_uploader[0].upload("report.docx", filled_bytes, DOCX_MIME).run()
        assert self._toggle(page).value is True
        boxes = {box.label: box for box in page.selectbox}
        boxes["Document type"].select("sar")
        boxes["Document language"].select("en")
        page.run()
        assert not [box for box in page.selectbox if box.label == "Template to apply"]
        _button(page, "Check my document").click().run()
        assert not page.exception
        ran = {record["rule"]: record["status"] for record in page.session_state["author_result"]["records"]}
        assert ran["cleanup/template_styles_pass"] == "fixed"
        next(box for box in page.selectbox if box.label == "Document type").select("res").run()
        assert self._toggle(page).disabled

    def test_it_is_not_offered_without_corrections(self, author_cleanup_db, filled_bytes):
        page = self._uploaded(filled_bytes)
        next(box for box in page.checkbox if box.label.startswith("Correct what")).uncheck().run()
        assert not page.exception
        assert self._toggle(page) is None

    def test_it_needs_the_clean_up_workflow(self, author_db, filled_bytes):
        page = self._uploaded(filled_bytes)
        assert not page.exception
        assert self._toggle(page) is None


class TestEntryPoint:
    def test_author_app_shows_the_page_and_no_navigation(self, author_db, monkeypatch):
        # The test harness has no browser cookies for the usage counter to read.
        monkeypatch.setattr("src.access.track_usage", lambda: None)
        app = AppTest.from_file(str(ROOT / "author_app.py"), default_timeout=120).run()
        assert not app.exception
        assert app.title[0].value == "Check your publication's formatting"
        assert len(app.file_uploader) == 1

    def test_author_app_imports_no_staff_pages_or_settings(self):
        sources = (ROOT / "author_app.py").read_text(encoding="utf-8") + (ROOT / "author_pages" / "check.py").read_text(encoding="utf-8")
        assert "src.views.settings" not in sources
        assert "pages/" not in sources.replace("author_pages/", "")


def _render_formatting_settings():
    from src.views import settings_formatting
    settings_formatting.render()


class TestFormattingSettings:
    def test_saving_the_size_limit(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "settings.db")
        monkeypatch.setattr("src.views.settings_formatting.DB_PATH", db_path)
        view = AppTest.from_function(_render_formatting_settings, default_timeout=60)
        view.session_state["fmt_section"] = "general"
        view.run()
        assert not view.exception
        assert view.number_input[0].value == 10
        view.number_input[0].set_value(25)
        _button(view, "Save").click().run()
        assert AppSettingRepository(db_path).max_document_mb() == 25
        assert view.success[0].value == "Saved."

    def test_keeping_what_authors_runs_found(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "settings.db")
        monkeypatch.setattr("src.views.settings_formatting.DB_PATH", db_path)
        view = AppTest.from_function(_render_formatting_settings, default_timeout=60)
        view.session_state["fmt_section"] = "general"
        view.run()
        assert view.checkbox[0].value is False
        view.checkbox[0].check()
        _button(view, "Save").click().run()
        assert AppSettingRepository(db_path).get("author_runs_keep_findings") == "yes"
        assert AppSettingRepository(db_path).max_document_mb() == 10
        # The next draw of the page shows the box ticked, as saved.
        view.run()
        assert view.checkbox[0].value is True
        view.checkbox[0].uncheck()
        _button(view, "Save").click().run()
        assert AppSettingRepository(db_path).get("author_runs_keep_findings") == "no"


class TestSizePrompt:
    @pytest.fixture
    def large_bytes(self, tmp_path, make_docx_with_image):
        return make_docx_with_image(tmp_path / "large.docx", width=2400, height=2400).read_bytes()

    def test_oversized_document_is_offered_shrinking(self, author_db, large_bytes):
        AppSettingRepository(author_db).set("max_document_mb", 1)
        assert len(large_bytes) > 1024 * 1024
        page = _page()
        page.file_uploader[0].upload("large.docx", large_bytes, DOCX_MIME).run()
        assert "Publications must be 1 MB or smaller" in page.warning[0].value
        assert _button(page, "Shrink images")
        assert _button(page, "Check my document")

    def test_limit_is_not_mentioned_under_it(self, author_db, large_bytes):
        page = _page()
        page.file_uploader[0].upload("large.docx", large_bytes, DOCX_MIME).run()
        assert not page.warning
        assert "Shrink images" not in [button.label for button in page.button]

    def test_shrunk_document_is_the_one_checked(self, author_db, large_bytes):
        AppSettingRepository(author_db).set("max_document_mb", 1)
        page = _page()
        page.file_uploader[0].upload("large.docx", large_bytes, DOCX_MIME).run()
        _button(page, "Shrink images").click().run()
        assert not page.exception
        shrunk = page.session_state["author_shrunk_bytes"]
        assert len(shrunk) < len(large_bytes)
        assert "The images were reduced" in _text(page)
        assert "Shrink images" not in [button.label for button in page.button]
        _button(page, "Check my document").click().run()
        assert not page.exception
        assert len(page.session_state["author_result"]["docx"]) < len(large_bytes)


class TestTemplateDownloads:
    def test_the_tab_says_when_there_are_none(self, author_db):
        page = _page()
        assert not page.exception
        assert "No templates are available yet" in page.tabs[1].info[0].value

    def test_the_templates_in_use_are_offered(self, author_db):
        from src.repositories import TemplateRepository
        templates = TemplateRepository(author_db)
        french = templates.add("secondary", "tech_fish", "fr", "tech-fra.docx", b"fr", {"regions": {}}, "user")
        english = templates.add("secondary", "tech_fish", "en", "tech-eng.docx", b"en", {"regions": {}}, "user")
        templates.set_active(french, True)
        templates.set_active(english, True)
        # A new upload is not offered until it is put into use.
        templates.add("secondary", "data_fish", "en", "data-eng.docx", b"new", {"regions": {}}, "user")
        page = _page()
        assert not page.exception
        assert ["Check my document" in tab.label for tab in page.tabs] == [True, False]
        assert not page.tabs[0].get("download_button")
        labels = [button.proto.label for button in page.tabs[1].get("download_button")]
        assert labels == ["English (tech-eng.docx)", "French (tech-fra.docx)"]

    # Streamlit reads the file when the button is clicked, in a thread other
    # than the page's.
    def test_a_template_is_read_when_clicked(self, author_db, monkeypatch):
        from streamlit.runtime.media_file_manager import MediaFileManager
        from src.repositories import TemplateRepository
        reads = []
        add_deferred = MediaFileManager.add_deferred

        def keep(manager, data, *args, **kwargs):
            reads.append(data)
            return add_deferred(manager, data, *args, **kwargs)

        monkeypatch.setattr(MediaFileManager, "add_deferred", keep)
        templates = TemplateRepository(author_db)
        templates.set_active(templates.add("secondary", "tech_fish", "en", "tech-eng.docx", b"en", {}, "user"), True)
        page = _page()
        assert not page.exception
        assert [read() for read in reads] == [b"en"]
